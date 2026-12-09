"""RDS 덤프와 Chroma 디스크를 S3 backups/ 아래에 올리고, 종류마다 최근 KEEP개만 남긴다.

사용: backup.py rds <덤프 파일> | backup.py chroma <데이터 폴더>
실패하면 Alertmanager에 BackupFailed를 보내고 0이 아닌 코드로 끝난다.
"""
import json
import os
import sys
import tarfile
import threading
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

KEEP = int(os.environ.get("BACKUP_KEEP", "7"))
ALERTMANAGER = os.environ.get("ALERTMANAGER_URL", "http://alertmanager:9093")
KST = timezone(timedelta(hours=9))


def upload_rds(s3, bucket, dump, key):
    path = Path(dump)
    if not path.is_file() or path.stat().st_size == 0:
        raise RuntimeError("덤프 파일이 없거나 비었습니다. pg_dump 로그를 확인하세요.")
    s3.upload_file(str(path), bucket, key)
    return path.stat().st_size


def snapshot(root):
    return {str(p.relative_to(root)): (p.stat().st_size, p.stat().st_mtime_ns)
            for p in Path(root).rglob("*") if p.is_file() and "lost+found" not in p.parts}


def upload_chroma(s3, bucket, root, key):
    """디스크에 사본을 만들지 않고 묶으면서 올린다. 묶는 동안 파일이 바뀌면 올린 것을 지우고 실패한다."""
    before = snapshot(root)
    if "chroma.sqlite3" not in before:
        raise RuntimeError("chroma.sqlite3가 없습니다.")
    read_end, write_end = os.pipe()
    errors = []

    def pack():
        try:
            with os.fdopen(write_end, "wb") as out, tarfile.open(fileobj=out, mode="w|") as tar:
                for name in sorted(before):
                    tar.add(os.path.join(root, name), arcname=name)
        except Exception as e:
            errors.append(e)

    writer = threading.Thread(target=pack)
    writer.start()
    with os.fdopen(read_end, "rb") as stream:
        s3.upload_fileobj(stream, bucket, key)
    writer.join()
    if errors or snapshot(root) != before:
        s3.delete_object(Bucket=bucket, Key=key)
        raise RuntimeError(f"묶기 실패: {errors[0]}" if errors else "백업하는 동안 파일이 바뀌었습니다(적재 중일 수 있음).")
    return sum(size for size, _ in before.values())


def prune(s3, bucket, prefix):
    """이름이 시각이라 이름순이 곧 오래된 순이다. 새 백업을 올린 뒤에만 부른다."""
    keys = []
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
        keys += [o["Key"] for o in page.get("Contents", [])]
    old = sorted(keys)[:-KEEP] if KEEP > 0 else []
    for key in old:
        s3.delete_object(Bucket=bucket, Key=key)
    return old


def alert(kind, message):
    now = datetime.now(timezone.utc)
    body = [{"labels": {"alertname": "BackupFailed", "job": f"backup-{kind}", "severity": "warning"},
             "annotations": {"summary": f"{kind} 백업 실패: {message}"[:300]},
             "endsAt": (now + timedelta(hours=1)).isoformat()}]
    request = urllib.request.Request(f"{ALERTMANAGER}/api/v2/alerts", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(request, timeout=10)
    except Exception as e:
        print(f"알림 전송 실패: {e}", file=sys.stderr)


def run(s3, bucket, kind, source, now):
    upload, suffix = {"rds": (upload_rds, "dump"), "chroma": (upload_chroma, "tar")}[kind]
    prefix = f"backups/{kind}/"
    key = f"{prefix}{now:%Y%m%d-%H%M%S}.{suffix}"
    size = upload(s3, bucket, source, key)
    removed = prune(s3, bucket, prefix)
    print(f"백업 완료: s3://{bucket}/{key} ({size / 1_000_000:.1f}MB), 오래된 백업 {len(removed)}개 삭제")
    return key


def main(argv):
    kind, source = argv
    try:
        import boto3

        run(boto3.client("s3"), os.environ["S3_BUCKET"], kind, source, datetime.now(KST))
    except Exception as e:
        print(f"백업 실패: {type(e).__name__}: {e}", file=sys.stderr)
        alert(kind, f"{type(e).__name__}: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
