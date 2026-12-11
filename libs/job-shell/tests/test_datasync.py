"""재무 데이터 적재 작업: 수집기·적재기를 가짜로 바꿔 순서·결과·실패 문구를 본다(실제 DART 호출 없음)."""

import os
import time
from pathlib import Path

import pytest

from conftest import HEADERS, wait_for
from job_shell.jobs.datasync import (
    API_KEY_MISSING_MESSAGE,
    COLLECT_FAILED_MESSAGE,
    LOAD_FAILED_MESSAGE,
    NOTHING_TO_LOAD_MESSAGE,
    UPLOAD_FAILED_MESSAGE,
    make_data_sync_pipeline,
    make_s3_downloader,
    make_s3_uploader,
)
from job_shell.jobs.pipeline import JobContext, PipelineError

CTX = JobContext(job_id="j1", as_of_date=None, allowed_document_version_ids=None)
PAYLOAD = {"data_sync_run_id": "7", "corp_codes": ["00159023", "00190321"], "start": "2021-01-01", "end": "2026-11-27"}


class Fakes:
    """수집기·적재기 대역. 부른 순서와 인자를 남긴다."""

    def __init__(self, tmp_path: Path):
        self.calls: list[tuple] = []
        self.tmp_path = tmp_path

    def collect(self, corp_code, start, end, raw_dir):
        self.calls.append(("collect", corp_code, start, end))
        zip_dir = raw_dir / "dart_xbrl" / corp_code
        zip_dir.mkdir(parents=True, exist_ok=True)
        (zip_dir / "20260515000123_11013.zip").write_bytes(b"zip")
        return {"saved": 1, "exists": 0}

    def load(self, out, zips, corp_codes):
        self.calls.append(("load", out.name, len(zips), corp_codes))
        out.write_bytes(b"duckdb")
        return {"filings": len(zips), "replaced": 0}


def test_collects_every_company_then_loads_into_a_new_file_per_run(tmp_path):
    f = Fakes(tmp_path)
    run = make_data_sync_pipeline(str(tmp_path), f.collect, f.load)

    result = run(CTX, PAYLOAD)

    assert f.calls == [
        ("collect", "00159023", "20210101", "20261127"),
        ("collect", "00190321", "20210101", "20261127"),
        ("load", "finance-7.duckdb", 2, PAYLOAD["corp_codes"]),
    ]
    assert result["duckdbPath"] == str(tmp_path / "duckdb" / "finance-7.duckdb")
    assert result["filings"] == 2
    assert set(result["collected"]) == {"00159023", "00190321"}
    assert Path(result["duckdbPath"]).exists()


def test_missing_api_key_is_reported_without_internal_details(tmp_path):
    def no_key(*args):
        raise SystemExit("OPENDART_API_KEY가 없습니다 (환경변수 또는 .env)")  # 수집기가 실제로 던지는 모양

    run = make_data_sync_pipeline(str(tmp_path), no_key, lambda raw: {}, lambda *a: {})
    with pytest.raises(PipelineError) as e:
        run(CTX, PAYLOAD)
    assert e.value.user_message == API_KEY_MISSING_MESSAGE


@pytest.mark.parametrize("stage, message", [("collect", COLLECT_FAILED_MESSAGE), ("load", LOAD_FAILED_MESSAGE)])
def test_collect_and_load_failures_use_generic_messages(tmp_path, stage, message):
    f = Fakes(tmp_path)

    def boom(*args):
        raise RuntimeError("/secret/path 내부 오류")

    run = make_data_sync_pipeline(str(tmp_path), boom if stage == "collect" else f.collect,
                                  boom if stage == "load" else f.load)
    with pytest.raises(PipelineError) as e:
        run(CTX, PAYLOAD)
    assert e.value.user_message == message


def test_nothing_collected_does_not_overwrite_anything(tmp_path):
    f = Fakes(tmp_path)
    run = make_data_sync_pipeline(str(tmp_path), lambda *a: {"saved": 0}, f.load)

    with pytest.raises(PipelineError, match=NOTHING_TO_LOAD_MESSAGE):
        run(CTX, PAYLOAD)
    assert not any(c[0] == "load" for c in f.calls)


def test_data_sync_route_validates_and_starts_a_job(make_client):
    seen = []
    client = make_client(lambda ctx, payload: seen.append(payload) or {"duckdbPath": "/x"})

    bad = client.post("/internal/v1/jobs/data-sync", headers=HEADERS,
                      json={"dataSyncRunId": "7", "corpCodes": ["0"], "start": "2026-02-01", "end": "2026-01-01"})
    assert bad.status_code == 422
    empty = client.post("/internal/v1/jobs/data-sync", headers=HEADERS,
                        json={"dataSyncRunId": "7", "corpCodes": [], "start": "2026-01-01", "end": "2026-02-01"})
    assert empty.status_code == 422

    res = client.post("/internal/v1/jobs/data-sync", headers=HEADERS,
                      json={"dataSyncRunId": "7", "corpCodes": ["00159023"], "start": "2021-01-01", "end": "2026-11-27"})
    assert res.status_code == 202
    body = wait_for(client, res.json()["jobId"], {"SUCCEEDED", "FAILED"})
    assert body["status"] == "SUCCEEDED"
    assert seen[0] == {"data_sync_run_id": "7", "corp_codes": ["00159023"], "start": "2021-01-01", "end": "2026-11-27",
                       "active_version": None, "force": False, "companies": None}  # 이전 backend는 세 값을 보내지 않는다(#487·#902)


def test_same_data_sync_run_returns_the_same_job_without_running_twice(make_client):
    seen = []
    client = make_client(lambda ctx, payload: seen.append(payload) or {"duckdbPath": "/x"})
    body = {"dataSyncRunId": "8", "corpCodes": ["00159023"], "start": "2021-01-01", "end": "2026-11-27"}

    first = client.post("/internal/v1/jobs/data-sync", headers=HEADERS, json=body)
    wait_for(client, first.json()["jobId"], {"SUCCEEDED"})
    again = client.post("/internal/v1/jobs/data-sync", headers=HEADERS, json={**body, "end": "2026-11-28"})
    other = client.post("/internal/v1/jobs/data-sync", headers=HEADERS, json={**body, "dataSyncRunId": "9"})

    assert again.status_code == 202
    assert again.json()["jobId"] == first.json()["jobId"]
    assert other.json()["jobId"] != first.json()["jobId"]
    wait_for(client, other.json()["jobId"], {"SUCCEEDED"})
    assert [p["data_sync_run_id"] for p in seen] == ["8", "9"]


def test_runs_sharing_the_raw_folder_do_not_overlap(tmp_path):
    import threading
    import time

    active, overlaps = [0], []
    guard = threading.Lock()

    def collect(corp_code, start, end, raw_dir):
        with guard:
            active[0] += 1
            overlaps.append(active[0])
        time.sleep(0.05)
        zip_dir = raw_dir / "dart_xbrl" / corp_code
        zip_dir.mkdir(parents=True, exist_ok=True)
        (zip_dir / "a.zip").write_bytes(b"zip")
        with guard:
            active[0] -= 1
        return {}

    run = make_data_sync_pipeline(str(tmp_path), collect=collect,
                                  load=lambda out, zips, corps: {"filings": len(zips)})
    threads = [threading.Thread(target=run, args=(CTX, {**PAYLOAD, "data_sync_run_id": str(i)})) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert max(overlaps) == 1


def test_next_run_fails_fast_when_a_stuck_run_holds_the_lock(tmp_path):
    """멈춘 적재가 잠금을 쥐고 있으면 다음 적재는 기한까지만 기다리고 실패해 실행 자리를 놓는다(#874)."""
    import threading

    release, entered = threading.Event(), threading.Event()

    def collect(corp_code, start, end, raw_dir):
        entered.set()
        release.wait(5)   # 멈춘 적재를 흉내 낸다
        zip_dir = raw_dir / "dart_xbrl" / corp_code
        zip_dir.mkdir(parents=True, exist_ok=True)
        (zip_dir / "a.zip").write_bytes(b"zip")
        return {}

    run = make_data_sync_pipeline(str(tmp_path), collect=collect,
                                  load=lambda out, zips, corps: {"filings": len(zips)}, lock_wait_seconds=0.05)
    stuck = threading.Thread(target=run, args=(CTX, {**PAYLOAD, "data_sync_run_id": "1"}))
    stuck.start()
    assert entered.wait(5)
    try:
        with pytest.raises(PipelineError, match="이전 적재가 아직 끝나지 않아"):
            run(CTX, {**PAYLOAD, "data_sync_run_id": "2"})
    finally:
        release.set()
        stuck.join()
    run(CTX, {**PAYLOAD, "data_sync_run_id": "3"})   # 앞 적재가 끝나면 잠금이 풀려 다시 돈다


def test_uploads_the_new_version_to_s3_and_returns_its_key(tmp_path):
    f = Fakes(tmp_path)
    uploaded = []

    def upload(path, key):
        uploaded.append((path.name, path.read_bytes(), key))

    run = make_data_sync_pipeline(str(tmp_path), f.collect, f.load, upload=upload)
    result = run(CTX, PAYLOAD)

    assert uploaded == [("finance-7.duckdb", b"duckdb", "duckdb/finance-7.duckdb")]
    assert result["duckdbPath"] == "duckdb/finance-7.duckdb"  # 판 위치는 S3 키(retrieval이 이 키로 연다)
    assert not (tmp_path / "duckdb" / "finance-7.duckdb").exists()  # S3가 원본이라 파드 안 판 파일은 지운다
    assert (tmp_path / "raw" / "dart_xbrl").exists()  # 원본은 다음 적재를 위해 남긴다


def test_separate_duckdb_dir_builds_the_version_there_and_keeps_raw_in_the_data_dir(tmp_path):
    # 판만 빠른 로컬 디스크에서 만들고, 원본은 작업 폴더(EFS)에 남는다
    f = Fakes(tmp_path)
    data_dir, scratch = tmp_path / "work", tmp_path / "scratch" / "duckdb"
    built = []

    def upload(path, key):
        built.append(path.parent)

    run = make_data_sync_pipeline(str(data_dir), f.collect, f.load, upload=upload,
                                  duckdb_dir=str(scratch))
    result = run(CTX, PAYLOAD)

    assert built == [scratch]
    assert result["duckdbPath"] == "duckdb/finance-7.duckdb"
    assert not (scratch / "finance-7.duckdb").exists()  # 올린 뒤 지운다
    assert not (data_dir / "duckdb").exists()  # 작업 폴더에는 판을 만들지 않는다
    assert (data_dir / "raw" / "dart_xbrl").exists()


def test_separate_duckdb_dir_without_upload_returns_the_local_path(tmp_path):
    f = Fakes(tmp_path)
    scratch = tmp_path / "scratch"
    run = make_data_sync_pipeline(str(tmp_path / "work"), f.collect, f.load, duckdb_dir=str(scratch))

    assert run(CTX, PAYLOAD)["duckdbPath"] == str(scratch / "finance-7.duckdb")


def test_upload_failure_fails_the_job_and_keeps_the_local_file(tmp_path):
    f = Fakes(tmp_path)

    def upload(path, key):
        raise RuntimeError("AccessDenied s3://secret-bucket/duckdb")

    run = make_data_sync_pipeline(str(tmp_path), f.collect, f.load, upload=upload)
    with pytest.raises(PipelineError) as raised:
        run(CTX, PAYLOAD)

    assert str(raised.value) == UPLOAD_FAILED_MESSAGE  # 버킷·원문을 드러내지 않는다
    assert (tmp_path / "duckdb" / "finance-7.duckdb").exists()  # 원인을 볼 수 있게 남긴다


def test_rerun_of_the_same_run_uploads_to_the_same_key(tmp_path):
    f = Fakes(tmp_path)
    keys = []
    run = make_data_sync_pipeline(str(tmp_path), f.collect, f.load, upload=lambda p, k: keys.append(k))

    run(CTX, PAYLOAD)
    run(CTX, PAYLOAD)

    assert keys == ["duckdb/finance-7.duckdb", "duckdb/finance-7.duckdb"]


def test_s3_uploader_puts_the_file_into_the_bucket(tmp_path):
    calls = []

    class Client:
        def upload_file(self, filename, bucket, key):
            calls.append((filename, bucket, key))

    path = tmp_path / "finance-7.duckdb"
    make_s3_uploader(Client(), "telescope-bucket")(path, "duckdb/finance-7.duckdb")

    assert calls == [(str(path), "telescope-bucket", "duckdb/finance-7.duckdb")]


def test_failing_to_delete_the_local_file_after_upload_still_succeeds(tmp_path, monkeypatch, caplog):
    f = Fakes(tmp_path)
    run = make_data_sync_pipeline(str(tmp_path), f.collect, f.load, upload=lambda p, k: None)
    original_unlink = Path.unlink

    def unlink(self, missing_ok=False):
        if self.name == "finance-7.duckdb":
            raise PermissionError("read-only volume")
        return original_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", unlink)
    result = run(CTX, PAYLOAD)

    # S3에는 이미 새 판이 있으니 키를 돌려주고, 지우지 못한 것은 경고로만 남긴다
    assert result["duckdbPath"] == "duckdb/finance-7.duckdb"
    assert "로컬 파일을 지우지 못함" in caplog.text


def test_defaults_call_integrated_ai_functions_and_forward_company_codes(tmp_path, monkeypatch):
    import sys
    from types import ModuleType

    f = Fakes(tmp_path)
    # 실제 ai 라이브러리·네트워크 없이, 기본 연결이 통합 함수로 향하는지 확인한다.
    for package, function in (("collectors", f.collect), ("loaders", f.load)):
        parent = ModuleType(package)
        parent.__path__ = []
        module = ModuleType(f"{package}.sync")
        setattr(module, "collect" if package == "collectors" else "load", function)
        monkeypatch.setitem(sys.modules, package, parent)
        monkeypatch.setitem(sys.modules, f"{package}.sync", module)

    result = make_data_sync_pipeline(str(tmp_path))(CTX, PAYLOAD)

    assert f.calls[-1] == ("load", "finance-7.duckdb", 2, PAYLOAD["corp_codes"])
    assert [call[1] for call in f.calls if call[0] == "collect"] == PAYLOAD["corp_codes"]
    assert result["failedSteps"] == []
    assert result["rawOnly"] == result["parsePending"] == 0


def test_document_failures_keep_financial_version_and_return_safe_warnings(tmp_path):
    f = Fakes(tmp_path)
    keys = []

    def load(*args):
        return {**f.load(*args), "failedSteps": ["repair"], "rawOnly": 2, "parsePending": 3,
                "documents": {"failed_docs": ["/private/source.pdf:SecretError"]}}

    run = make_data_sync_pipeline(str(tmp_path), f.collect, load,
                                  upload=lambda path, key: keys.append(key))
    result = run(CTX, PAYLOAD)

    assert keys == ["duckdb/finance-7.duckdb"]
    assert result["duckdbPath"] == keys[0]
    assert result["failedSteps"] == ["documents", "repair"]
    assert result["rawOnly"] == 2
    assert result["parsePending"] == 3
    assert "private/source" not in str(result)
    assert "SecretError" not in str(result)


def test_news_and_market_failures_are_warnings_and_keep_the_financial_version(tmp_path):
    """뉴스·시세 판 적재가 예외로 끝나면 적재기는 error만 남긴다. 재무 판은 올리고 경고로 보여 준다(#506)."""
    f = Fakes(tmp_path)
    keys = []

    def load(*args):
        return {**f.load(*args), "news": {"error": "HTTPError"}, "market": {"price_rows": 10}}

    result = make_data_sync_pipeline(str(tmp_path), f.collect, load,
                                     upload=lambda path, key: keys.append(key))(CTX, PAYLOAD)

    assert keys == ["duckdb/finance-7.duckdb"]
    assert result["failedSteps"] == ["news"]
    assert "HTTPError" not in str(result)


def test_news_and_market_in_failed_steps_are_accepted(tmp_path):
    """적재기가 failedSteps에 news·market을 직접 넣어도(#484) 계약 위반이 아니다."""
    f = Fakes(tmp_path)

    def load(*args):
        return {**f.load(*args), "failedSteps": ["market", "news"], "market": {"error": "ValueError"}}

    result = make_data_sync_pipeline(str(tmp_path), f.collect, load)(CTX, PAYLOAD)

    assert result["failedSteps"] == ["news", "market"]


def test_disclosure_and_link_failures_are_warnings_and_keep_the_financial_version(tmp_path):
    """수시공시·선 판 적재가 예외로 끝나도 재무 판은 올리고 경고로 보여 준다(#512). 직접 넣은 이름도 받는다."""
    f = Fakes(tmp_path)
    keys = []

    def load(*args):
        return {**f.load(*args), "failedSteps": ["links"], "disclosures": {"error": "BinderException"},
                "links": {"error": "CatalogException"}}

    result = make_data_sync_pipeline(str(tmp_path), f.collect, load,
                                     upload=lambda path, key: keys.append(key))(CTX, PAYLOAD)

    assert keys == ["duckdb/finance-7.duckdb"]
    assert result["failedSteps"] == ["disclosures", "links"]
    assert "BinderException" not in str(result)


@pytest.mark.parametrize("warnings", [
    {"failedSteps": "documents"},
    {"failedSteps": ["/secret/path"]},
    {"failedSteps": ["weather"]},
    {"news": "error"},
    {"rawOnly": -1},
    {"parsePending": True},
    {"parsePending": 1.5},
    {"rawOnly": 2**31},
])
def test_invalid_warning_contract_does_not_upload_a_version(tmp_path, warnings):
    f = Fakes(tmp_path)
    keys = []

    def load(*args):
        return {**f.load(*args), **warnings}

    run = make_data_sync_pipeline(str(tmp_path), f.collect, load,
                                  upload=lambda path, key: keys.append(key))

    with pytest.raises(PipelineError, match=LOAD_FAILED_MESSAGE):
        run(CTX, PAYLOAD)
    assert keys == []


def test_job_status_keeps_partial_document_warning_results(make_client, tmp_path):
    f = Fakes(tmp_path)

    def load(*args):
        return {**f.load(*args), "failedSteps": ["dart_documents"], "rawOnly": 1, "parsePending": 2}

    client = make_client(make_data_sync_pipeline(str(tmp_path), f.collect, load))
    res = client.post("/internal/v1/jobs/data-sync", headers=HEADERS,
                      json={"dataSyncRunId": "7", "corpCodes": PAYLOAD["corp_codes"],
                            "start": "2021-01-01", "end": "2026-11-27"})
    body = wait_for(client, res.json()["jobId"], {"SUCCEEDED", "FAILED"})

    assert body["status"] == "SUCCEEDED"
    assert body["result"]["failedSteps"] == ["dart_documents"]
    assert body["result"]["rawOnly"] == 1
    assert body["result"]["parsePending"] == 2


READY = {"documentKey": "dart:20260515000123", "docVersion": "dart:20260515000123@a1b2c3d4e5f6", "corpCode": "00159023",
         "docType": "DART", "title": "분기보고서", "publishedDate": "2026-05-15", "validTo": None, "sha256": "ab" * 32,
         "parseStatus": "parsed", "ready": True, "reason": None, "chunks": 3, "units": 1, "storedChunks": 3,
         "storedUnits": 1, "sourceFile": "dart/00159023/20260515000123_11013.zip", "docJson": "versions/dart_x.json",
         "summary": "요약", "summaryVersion": "s1", "units_detail": "not forwarded"}


def test_document_list_and_embed_are_forwarded_with_relative_locations(tmp_path):
    """판에 들어간 공용 문서 목록과 임베딩 모델을 넘긴다. 위치는 상대 경로만 넘긴다(#288·#325)."""
    f = Fakes(tmp_path)
    failed = {**READY, "documentKey": "IR:x", "docVersion": None, "ready": False, "reason": "load_failed:ValueError",
              "sourceFile": "/work/raw/ir/secret.pdf", "docJson": "../outside.json"}

    def load(*args):
        return {**f.load(*args), "embed": "m@c1", "documentList": [READY, failed]}

    result = make_data_sync_pipeline(str(tmp_path), f.collect, load)(CTX, PAYLOAD)

    assert result["embed"] == "m@c1"
    assert [d["docVersion"] for d in result["documentList"]] == [READY["docVersion"], None]
    assert result["documentList"][1]["reason"] == "load_failed:ValueError"
    assert result["documentList"][0]["sourceFile"] == READY["sourceFile"]
    assert result["documentList"][0]["docJson"] == "versions/dart_x.json"
    assert "units_detail" not in result["documentList"][0]
    assert (result["documentList"][0]["summary"], result["documentList"][0]["summaryVersion"]) == ("요약", "s1")
    # 절대 경로·상위 폴더는 넘기지 않는다
    assert result["documentList"][1]["sourceFile"] is None and result["documentList"][1]["docJson"] is None
    assert "/work/raw" not in str(result)


def test_previous_loader_result_without_documents_is_an_empty_list(tmp_path):
    """문서 목록이 없던 적재기 결과도 받는다(빈 목록, 모델 없음)."""
    f = Fakes(tmp_path)
    result = make_data_sync_pipeline(str(tmp_path), f.collect, f.load)(CTX, PAYLOAD)

    assert result["embed"] is None
    assert result["documentList"] == []


@pytest.mark.parametrize("documents", [
    {"embed": "m@c1", "documentList": "x"},
    {"embed": "m@c1", "documentList": ""},
    {"embed": "m@c1", "documentList": 0},
    {"embed": "m@c1", "documentList": False},
    {"embed": "m@c1", "documentList": {}},
    {"embed": "m@c1", "documentList": ["x"]},
    {"embed": "m@c1", "documentList": [{**READY, "ready": "yes"}]},
    {"embed": " ", "documentList": []},
    {"embed": None, "documentList": [READY]},
])
def test_invalid_document_contract_does_not_upload_a_version(tmp_path, documents):
    """문서 목록 계약이 어긋나면 판을 올리지 않는다. 쓸 수 있는 문서에 모델이 없으면 검색어 벡터를 맞출 수 없다."""
    f = Fakes(tmp_path)
    keys = []

    def load(*args):
        return {**f.load(*args), **documents}

    run = make_data_sync_pipeline(str(tmp_path), f.collect, load,
                                  upload=lambda path, key: keys.append(key))

    with pytest.raises(PipelineError, match=LOAD_FAILED_MESSAGE):
        run(CTX, PAYLOAD)
    assert keys == []


def _leftovers(tmp_path: Path) -> Path:
    """이전 실행이 남긴 파일들. 이틀 전 것과 방금 바뀐 것, 사람이 둔 파일이 섞여 있다."""
    folder = tmp_path / "duckdb"
    folder.mkdir()
    for name in ("finance-1.duckdb", "finance-2.duckdb.tmp", "finance-manual.duckdb", "finance-4.duckdb"):
        (folder / name).write_bytes(b"old")
    (folder / "finance-3.duckdb.tmp.tmp").mkdir()
    (folder / "finance-3.duckdb.tmp.tmp" / "spill").write_bytes(b"old")
    two_days_ago = time.time() - 2 * 24 * 60 * 60
    for path in folder.iterdir():
        if path.name != "finance-4.duckdb":
            os.utime(path, (two_days_ago, two_days_ago))
    return folder


def test_stale_files_of_failed_runs_are_removed_when_versions_live_in_s3(tmp_path):
    """하루 넘게 바뀌지 않은 실행 번호 파일만 지운다. 쓰는 중일 수 있는 파일과 사람이 둔 파일은 남긴다(#339)."""
    f = Fakes(tmp_path)
    folder = _leftovers(tmp_path)

    make_data_sync_pipeline(str(tmp_path), f.collect, f.load, upload=lambda path, key: None)(CTX, PAYLOAD)

    assert sorted(p.name for p in folder.iterdir()) == ["finance-4.duckdb", "finance-manual.duckdb"]


def test_local_versions_are_never_removed(tmp_path):
    """S3를 쓰지 않으면 이 폴더의 파일이 실제 판이다."""
    f = Fakes(tmp_path)
    folder = _leftovers(tmp_path)
    before = {p.name for p in folder.iterdir()}

    make_data_sync_pipeline(str(tmp_path), f.collect, f.load)(CTX, PAYLOAD)

    assert {p.name for p in folder.iterdir()} == before | {"finance-7.duckdb"}


def test_failing_to_remove_a_leftover_does_not_stop_the_load(tmp_path, monkeypatch):
    f = Fakes(tmp_path)
    _leftovers(tmp_path)
    original = Path.unlink

    def unlink(self, *args, **kwargs):
        if self.name == "finance-1.duckdb":
            raise PermissionError(self.name)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", unlink)
    result = make_data_sync_pipeline(str(tmp_path), f.collect, f.load,
                                     upload=lambda path, key: None)(CTX, PAYLOAD)

    assert result["duckdbPath"] == "duckdb/finance-7.duckdb"


def test_unreadable_version_folder_does_not_stop_the_load(tmp_path, monkeypatch):
    """남은 파일 목록을 읽지 못해도 적재는 계속한다(PR #342 리뷰)."""
    f = Fakes(tmp_path)
    folder = _leftovers(tmp_path)
    original = Path.iterdir

    def iterdir(self):
        if self == folder:
            raise PermissionError(str(self))
        return original(self)

    monkeypatch.setattr(Path, "iterdir", iterdir)
    result = make_data_sync_pipeline(str(tmp_path), f.collect, f.load,
                                     upload=lambda path, key: None)(CTX, PAYLOAD)

    assert result["duckdbPath"] == "duckdb/finance-7.duckdb"


def test_step_timings_are_returned_in_order_and_logged(tmp_path, caplog):
    """어디가 오래 걸리는지 보려고 단계별 시작·종료 시각과 걸린 시간을 결과와 로그에 남긴다(#487)."""
    f = Fakes(tmp_path)
    caplog.set_level("INFO", logger="job_shell.jobs.datasync")

    result = make_data_sync_pipeline(str(tmp_path), f.collect, f.load,
                                     upload=lambda path, key: None)(CTX, PAYLOAD)

    assert [t["step"] for t in result["timings"]] == ["collect", "load", "upload"]
    for t in result["timings"]:
        assert set(t) == {"step", "startedAt", "finishedAt", "seconds", "ok", "skipped"}
        assert t["ok"] is True and t["seconds"] >= 0 and t["skipped"] is False
        assert t["startedAt"] <= t["finishedAt"]
    assert any("적재 단계 시간 요약" in r.getMessage() and "upload=" in r.getMessage() for r in caplog.records)


def test_loader_step_timings_are_forwarded_under_load(tmp_path):
    f = Fakes(tmp_path)
    inner = [{"step": "financials", "startedAt": "2026-12-07T03:00:00+00:00", "finishedAt": "2026-12-07T03:20:00+00:00",
              "seconds": 1200.0, "ok": True},
             {"step": "news", "startedAt": "2026-12-07T03:20:00+00:00", "finishedAt": "2026-12-07T03:21:00+00:00",
              "seconds": 60, "ok": False, "extra": "버림"},
             {"step": "market", "startedAt": "2026-12-07T03:21:00+00:00", "finishedAt": "2026-12-07T03:21:00+00:00",
              "seconds": 0.01, "ok": True, "skipped": True}]

    def load(out, zips, corp_codes):
        out.write_bytes(b"duckdb")
        return {"filings": 1, "replaced": 0, "timings": inner}

    result = make_data_sync_pipeline(str(tmp_path), f.collect, load)(CTX, PAYLOAD)

    steps = {t["step"]: t for t in result["timings"]}
    assert list(steps) == ["collect", "load", "load.financials", "load.news", "load.market"]
    assert steps["load.financials"]["seconds"] == 1200.0
    assert steps["load.news"]["ok"] is False
    assert "extra" not in steps["load.news"]
    # 건너뛴 단계 표시는 그대로 넘기고, 적재기가 주지 않으면 false다
    assert steps["load.market"]["skipped"] is True
    assert steps["load.financials"]["skipped"] is False


@pytest.mark.parametrize("bad", ["x", [{"seconds": 1}], [{"step": "news", "seconds": -1}],
                                 [{"step": "news", "seconds": True}], [{"step": " ", "seconds": 1}],
                                 [{"step": "news", "seconds": 1, "skipped": "yes"}]])
def test_malformed_loader_timings_are_dropped_without_failing_the_load(tmp_path, bad):
    """시간은 진단용이라 모양이 틀려도 판 적재를 실패시키지 않는다."""
    f = Fakes(tmp_path)

    def load(out, zips, corp_codes):
        out.write_bytes(b"duckdb")
        return {"filings": 1, "replaced": 0, "timings": bad}

    result = make_data_sync_pipeline(str(tmp_path), f.collect, load)(CTX, PAYLOAD)

    assert [t["step"] for t in result["timings"]] == ["collect", "load"]
    assert result["duckdbPath"].endswith("finance-7.duckdb")


def test_failed_step_is_logged_with_its_time(tmp_path, caplog):
    f = Fakes(tmp_path)
    caplog.set_level("INFO", logger="job_shell.jobs.datasync")

    def load(out, zips, corp_codes):
        raise RuntimeError("boom")

    with pytest.raises(PipelineError):
        make_data_sync_pipeline(str(tmp_path), f.collect, load)(CTX, PAYLOAD)
    assert any("step=load" in r.getMessage() and "ok=False" in r.getMessage() for r in caplog.records)



# ---- 바뀌지 않은 단계 건너뛰기(#487) ----

ACTIVE = {"data_version_id": 3, "duckdb_path": "duckdb/finance-5.duckdb", "stage_fingerprints": {"financials": "f1"}}


def test_data_sync_route_forwards_active_version_and_force(make_client):
    seen = []
    client = make_client(lambda ctx, payload: seen.append(payload) or {"duckdbPath": "/x"})
    body = {"dataSyncRunId": "11", "corpCodes": ["00159023"], "start": "2021-01-01", "end": "2026-11-27",
            "activeVersion": {"dataVersionId": 3, "duckdbPath": "duckdb/finance-5.duckdb",
                              "stageFingerprints": {"financials": "f1"}},
            "force": True}

    res = client.post("/internal/v1/jobs/data-sync", headers=HEADERS, json=body)
    wait_for(client, res.json()["jobId"], {"SUCCEEDED"})
    assert seen[0]["active_version"] == ACTIVE
    assert seen[0]["force"] is True

    bad = client.post("/internal/v1/jobs/data-sync", headers=HEADERS,
                      json={**body, "dataSyncRunId": "12", "activeVersion": {"dataVersionId": 0, "duckdbPath": "x"}})
    assert bad.status_code == 422


class PreviousAwareLoader:
    """건너뛰기를 지원하는 적재기 대역. 받은 previous와 지난 판 파일 경로를 남기고, 정한 결과를 돌려준다."""

    def __init__(self, result=None, fetch=False):
        self.previous = "not called"
        self.fetched = None
        self.result = result or {"filings": 1, "replaced": 0, "stageFingerprints": {"financials": "f2"},
                                 "stages": {"financials": "rebuilt"}}
        self.fetch = fetch

    def __call__(self, out, zips, corp_codes, previous=None):
        self.previous = previous
        if previous is not None and self.fetch:
            self.fetched = previous["fetchDuckdb"]()
            assert self.fetched.exists()
        if not self.result.get("unchanged"):
            out.write_bytes(b"duckdb")
        return dict(self.result)


def test_previous_version_is_passed_to_a_loader_that_supports_it(tmp_path):
    f = Fakes(tmp_path)
    load = PreviousAwareLoader()

    result = make_data_sync_pipeline(str(tmp_path), f.collect, load)(
        CTX, {**PAYLOAD, "active_version": ACTIVE, "force": False})

    assert load.previous["dataVersionId"] == 3
    assert load.previous["stageFingerprints"] == {"financials": "f1"}
    assert callable(load.previous["fetchDuckdb"])
    assert result["stageFingerprints"] == {"financials": "f2"}
    assert result["stages"] == {"financials": "rebuilt"}
    assert result["duckdbPath"].endswith("finance-7.duckdb")


@pytest.mark.parametrize("payload", [
    {"active_version": ACTIVE, "force": True},                                  # 관리자 다시 만들기
    {"active_version": {**ACTIVE, "stage_fingerprints": None}, "force": False},  # 지문 없이 만든 판
    {"active_version": None, "force": False},                                   # 첫 적재
    {},                                                                         # 이전 backend
])
def test_no_previous_version_means_a_full_rebuild(tmp_path, payload):
    f = Fakes(tmp_path)
    load = PreviousAwareLoader()

    make_data_sync_pipeline(str(tmp_path), f.collect, load)(CTX, {**PAYLOAD, **payload})

    assert load.previous is None


def test_loader_without_skip_support_still_builds_everything(tmp_path):
    """건너뛰기를 붙이기 전의 적재기(previous 인자 없음)는 지금처럼 전체를 다시 만든다."""
    f = Fakes(tmp_path)

    result = make_data_sync_pipeline(str(tmp_path), f.collect, f.load)(
        CTX, {**PAYLOAD, "active_version": ACTIVE})

    assert result["duckdbPath"].endswith("finance-7.duckdb")
    assert result["stageFingerprints"] is None
    assert "unchanged" not in result


def test_previous_version_is_downloaded_only_when_the_loader_asks_and_removed_after(tmp_path):
    f = Fakes(tmp_path)
    downloads, uploads = [], []

    def download(key, path):
        downloads.append((key, path.name))
        path.write_bytes(b"old")

    lazy = PreviousAwareLoader(fetch=False)
    make_data_sync_pipeline(str(tmp_path), f.collect, lazy, upload=lambda p, k: uploads.append(k),
                            download=download)(CTX, {**PAYLOAD, "active_version": ACTIVE})
    assert downloads == []  # 지난 판이 필요 없으면 받지 않는다

    eager = PreviousAwareLoader(fetch=True)
    make_data_sync_pipeline(str(tmp_path), f.collect, eager, upload=lambda p, k: uploads.append(k),
                            download=download)(CTX, {**PAYLOAD, "active_version": ACTIVE})
    assert downloads == [("duckdb/finance-5.duckdb", "base-3.duckdb")]
    assert not eager.fetched.exists()  # 받은 지난 판은 적재가 끝나면 지운다


def test_local_previous_version_is_read_in_place(tmp_path):
    f = Fakes(tmp_path)
    old = tmp_path / "duckdb" / "finance-5.duckdb"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"old")
    load = PreviousAwareLoader(fetch=True)

    make_data_sync_pipeline(str(tmp_path), f.collect, load)(
        CTX, {**PAYLOAD, "active_version": {**ACTIVE, "duckdb_path": str(old)}})

    assert load.fetched == old
    assert old.exists()  # 로컬의 실제 판은 지우지 않는다


def test_unchanged_returns_no_version_and_uploads_nothing(tmp_path):
    f = Fakes(tmp_path)
    uploads = []
    load = PreviousAwareLoader(result={"unchanged": True, "filings": 0, "replaced": 0,
                                       "stageFingerprints": {"financials": "f1"},
                                       "stages": {"financials": "skipped"}, "failedSteps": []})

    result = make_data_sync_pipeline(str(tmp_path), f.collect, load,
                                     upload=lambda p, k: uploads.append(k))(CTX, {**PAYLOAD, "active_version": ACTIVE})

    assert uploads == []
    assert result["unchanged"] is True
    assert result["basedOnDataVersionId"] == 3
    assert "duckdbPath" not in result
    assert result["stages"] == {"financials": "skipped"}
    assert [t["step"] for t in result["timings"]] == ["collect", "load"]
    assert not (tmp_path / "duckdb" / "finance-7.duckdb").exists()


def test_unchanged_without_a_previous_version_fails_the_load(tmp_path):
    """비교할 판을 주지 않았는데 변경 없음이면 계약 위반이다(다른 판을 유지하지 않게)."""
    f = Fakes(tmp_path)

    def load(out, zips, corp_codes):
        return {"unchanged": True}

    with pytest.raises(PipelineError) as e:
        make_data_sync_pipeline(str(tmp_path), f.collect, load)(CTX, PAYLOAD)
    assert str(e.value) == LOAD_FAILED_MESSAGE


@pytest.mark.parametrize("bad", [{}, {"financials": ""}, {"": "f"}, {"financials": 1}, ["f"], "f"])
def test_malformed_fingerprints_are_dropped_so_the_next_run_rebuilds(tmp_path, bad):
    f = Fakes(tmp_path)
    load = PreviousAwareLoader(result={"filings": 1, "replaced": 0, "stageFingerprints": bad,
                                       "stages": {"financials": "maybe"}})

    result = make_data_sync_pipeline(str(tmp_path), f.collect, load)(CTX, PAYLOAD)

    assert result["stageFingerprints"] is None
    assert result["stages"] is None
    assert result["duckdbPath"].endswith("finance-7.duckdb")


def test_s3_downloader_gets_the_key_into_the_path(tmp_path):
    calls = []

    class Client:
        def download_file(self, bucket, key, filename):
            calls.append((bucket, key, filename))

    path = tmp_path / "base-3.duckdb"
    make_s3_downloader(Client(), "telescope-bucket")("duckdb/finance-5.duckdb", path)

    assert calls == [("telescope-bucket", "duckdb/finance-5.duckdb", str(path))]


# ---- PR #501 리뷰 회귀 ----

@pytest.mark.parametrize("bad_stages", [{"financials": []}, {"financials": {}}, {"financials": 1}])
def test_unhashable_stage_results_are_dropped_without_failing_the_load(tmp_path, bad_stages):
    """단계 결과 값이 목록·객체여도 예외로 작업을 실패시키지 않고 버린다(지문은 그대로 넘긴다)."""
    f = Fakes(tmp_path)
    load = PreviousAwareLoader(result={"filings": 1, "replaced": 0, "stageFingerprints": {"financials": "f2"},
                                       "stages": bad_stages})

    result = make_data_sync_pipeline(str(tmp_path), f.collect, load)(CTX, PAYLOAD)

    assert result["stages"] is None
    assert result["stageFingerprints"] == {"financials": "f2"}
    assert result["duckdbPath"].endswith("finance-7.duckdb")


def test_relative_local_version_path_is_read_as_returned(tmp_path, monkeypatch):
    """작업 폴더가 상대 경로면 판 위치도 상대 경로로 돌려준다. 다음 적재는 그 경로를 그대로 읽고 작업 폴더를 다시 붙이지 않는다."""
    monkeypatch.chdir(tmp_path)
    f = Fakes(tmp_path)
    first = make_data_sync_pipeline("data", f.collect, f.load)(CTX, PAYLOAD)
    assert first["duckdbPath"] == str(Path("data") / "duckdb" / "finance-7.duckdb")

    load = PreviousAwareLoader(fetch=True)
    make_data_sync_pipeline("data", f.collect, load)(
        CTX, {**PAYLOAD, "data_sync_run_id": "8", "active_version": {**ACTIVE, "duckdb_path": first["duckdbPath"]}})

    assert load.fetched == Path("data") / "duckdb" / "finance-7.duckdb"
    assert load.fetched.exists()


def test_downloaded_previous_versions_left_by_a_crash_are_removed_later(tmp_path):
    """받은 지난 판(base-<판 번호>)이 강제 종료로 남아도 하루가 지나면 다음 적재가 지운다(S3 모드)."""
    f = Fakes(tmp_path)
    folder = _leftovers(tmp_path)
    stale = folder / "base-3.duckdb"
    stale.write_bytes(b"old")
    two_days_ago = time.time() - 2 * 24 * 60 * 60
    os.utime(stale, (two_days_ago, two_days_ago))

    make_data_sync_pipeline(str(tmp_path), f.collect, f.load, upload=lambda path, key: None)(CTX, PAYLOAD)

    assert not stale.exists()


def test_valid_document_skip_survives_a_malformed_other_stage(tmp_path):
    """다른 단계 값이 틀려도 `documents: skipped`는 남아 research가 문서를 승계한다(PR #501 리뷰)."""
    f = Fakes(tmp_path)
    load = PreviousAwareLoader(result={"filings": 1, "replaced": 0, "stageFingerprints": {"financials": "f2"},
                                       "stages": {"documents": "skipped", "financials": [], "news": "maybe"}})

    result = make_data_sync_pipeline(str(tmp_path), f.collect, load)(CTX, PAYLOAD)

    assert result["stages"] == {"documents": "skipped"}
    assert result["stageFingerprints"] == {"financials": "f2"}


def test_loaded_counts_keep_only_non_negative_integers_per_step(tmp_path):
    f = Fakes(tmp_path)

    def load(out, zips, corp_codes):
        out.write_bytes(b"duckdb")
        return {"filings": 1, "replaced": 0,
                "news": {"articles": 3812, "with_body": 3100, "pages": 9, "error": "x"},
                "market": {"companies": 4, "symbols": 12, "price_rows": True, "bad_files": 0},
                "disclosures": {"filings": -1, "fields": "7"},
                "prelim": "not-a-dict"}

    result = make_data_sync_pipeline(str(tmp_path), f.collect, load)(CTX, PAYLOAD)

    assert result["loaded"] == {"news": {"articles": 3812, "with_body": 3100}, "market": {"companies": 4, "symbols": 12}}


def test_loaded_is_empty_when_the_loader_returns_no_step_counts(tmp_path):
    f = Fakes(tmp_path)

    result = make_data_sync_pipeline(str(tmp_path), f.collect, f.load)(CTX, PAYLOAD)

    assert result["loaded"] == {}


# --- 대상 회사 목록 전달 (#902) ---------------------------------------------------------------------------------

COMPANIES = [
    {"corp_code": "00159023", "short_name": "SKT", "name": "SK텔레콤", "stock_code": "017670", "news_queries": ["SK텔레콤"]},
    {"corp_code": "00190321", "short_name": "KT", "name": "KT", "stock_code": "030200", "news_queries": ["KT"]},
]


def test_company_info_is_passed_to_a_collector_and_loader_that_accept_it(tmp_path):
    """수집기가 `company`, 적재기가 `companies`를 받으면 넘긴다(#902). 회사마다 그 회사 정보다."""
    f = Fakes(tmp_path)
    seen = {"collect": [], "load": None}

    def collect(corp_code, start, end, raw_dir, company=None):
        seen["collect"].append((corp_code, company))
        return f.collect(corp_code, start, end, raw_dir)

    def load(out, zips, corp_codes, companies=None):
        seen["load"] = companies
        return f.load(out, zips, corp_codes)

    make_data_sync_pipeline(str(tmp_path), collect, load)(CTX, {**PAYLOAD, "companies": COMPANIES})

    assert seen["collect"] == [("00159023", COMPANIES[0]), ("00190321", COMPANIES[1])]
    assert seen["load"] == COMPANIES


def test_collector_and_loader_without_company_support_work_as_before(tmp_path):
    """회사 정보를 받지 않는 수집기·적재기(지금 ai 함수)는 예전처럼 고유번호만 받는다(#902)."""
    f = Fakes(tmp_path)

    result = make_data_sync_pipeline(str(tmp_path), f.collect, f.load)(CTX, {**PAYLOAD, "companies": COMPANIES})

    assert [c[1] for c in f.calls if c[0] == "collect"] == PAYLOAD["corp_codes"]
    assert result["duckdbPath"].endswith("finance-7.duckdb")


def test_company_missing_from_the_list_is_collected_by_code_only(tmp_path):
    """목록에 없는 고유번호(이전 backend가 보낸 요청 등)는 회사 정보 없이 수집한다."""
    f = Fakes(tmp_path)
    seen = []

    def collect(corp_code, start, end, raw_dir, company=None):
        seen.append((corp_code, company))
        return f.collect(corp_code, start, end, raw_dir)

    make_data_sync_pipeline(str(tmp_path), collect, f.load)(CTX, {**PAYLOAD, "companies": COMPANIES[:1]})

    assert seen == [("00159023", COMPANIES[0]), ("00190321", None)]


def test_data_sync_route_accepts_companies_and_rejects_bad_codes(make_client):
    seen = []
    client = make_client(lambda ctx, payload: seen.append(payload) or {"duckdbPath": "/x"})
    body = {"dataSyncRunId": "21", "corpCodes": ["00159023", "00243988"], "start": "2021-01-01", "end": "2026-11-27",
            "companies": [{"corpCode": "00159023", "shortName": "SKT", "name": "SK텔레콤", "stockCode": "017670",
                           "newsQueries": ["SK텔레콤"]},
                          {"corpCode": "00243988", "shortName": "SKB", "name": "SK브로드밴드", "stockCode": None,
                           "newsQueries": []}]}

    res = client.post("/internal/v1/jobs/data-sync", headers=HEADERS, json=body)
    wait_for(client, res.json()["jobId"], {"SUCCEEDED"})
    assert seen[0]["companies"][0] == {"corp_code": "00159023", "short_name": "SKT", "name": "SK텔레콤",
                                       "stock_code": "017670", "news_queries": ["SK텔레콤"], "ir_links": []}  # #914
    assert seen[0]["companies"][1]["stock_code"] is None

    without = client.post("/internal/v1/jobs/data-sync", headers=HEADERS,
                          json={k: v for k, v in body.items() if k != "companies"} | {"dataSyncRunId": "22"})
    assert without.status_code == 202  # 이전 backend는 회사 목록을 보내지 않는다

    bad = client.post("/internal/v1/jobs/data-sync", headers=HEADERS,
                      json={**body, "dataSyncRunId": "23",
                            "companies": [{**body["companies"][0], "stockCode": "17670"}]})
    assert bad.status_code == 422


def _sync_body(run_id, company):
    return {"dataSyncRunId": run_id, "corpCodes": ["00159023"], "start": "2021-01-01", "end": "2026-11-27",
            "companies": [{"corpCode": "00159023", "shortName": "SKT", "name": "SK텔레콤", "stockCode": "017670",
                           "newsQueries": ["SK텔레콤"], **company}]}


def test_ir_links_reach_the_collector_as_snake_case_with_iso_dates(make_client):
    """관리자 IR 링크(#914)는 회사마다 `ir_links`로 payload에 실린다(#915 수집기가 받는다). 없으면 빈 목록이다."""
    seen = []
    client = make_client(lambda ctx, payload: seen.append(payload) or {"duckdbPath": "/x"})
    link = {"fiscalPeriod": "2025Q3", "url": "https://ir.example.com/2025Q3.pdf", "publishedDate": "2025-11-05"}

    res = client.post("/internal/v1/jobs/data-sync", headers=HEADERS, json=_sync_body("31", {"irLinks": [link]}))
    wait_for(client, res.json()["jobId"], {"SUCCEEDED"})
    res = client.post("/internal/v1/jobs/data-sync", headers=HEADERS, json=_sync_body("32", {}))
    wait_for(client, res.json()["jobId"], {"SUCCEEDED"})

    assert seen[0]["companies"][0]["ir_links"] == [
        {"fiscal_period": "2025Q3", "url": "https://ir.example.com/2025Q3.pdf", "published_date": "2025-11-05"}]
    assert seen[1]["companies"][0]["ir_links"] == []


@pytest.mark.parametrize("links", [
    [{"fiscalPeriod": "2025Q5", "url": "https://a/x.pdf", "publishedDate": "2025-11-05"}],
    [{"fiscalPeriod": "2025Q3", "url": "ftp://a/x.pdf", "publishedDate": "2025-11-05"}],
    [{"fiscalPeriod": "2025Q3", "url": "https://a/x.pdf"}],
    [{"fiscalPeriod": "2025Q3", "url": "https://a/x.pdf", "publishedDate": "2025-11-05"},
     {"fiscalPeriod": "2025Q3", "url": "https://a/y.pdf", "publishedDate": "2025-11-06"}],
])
def test_bad_ir_links_are_rejected(make_client, links):
    client = make_client(lambda ctx, payload: {"duckdbPath": "/x"})
    assert client.post("/internal/v1/jobs/data-sync", headers=HEADERS,
                       json=_sync_body("33", {"irLinks": links})).status_code == 422
