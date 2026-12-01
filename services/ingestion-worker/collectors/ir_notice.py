"""OpenDART "기업설명회(IR)개최(안내공시)" 수집. IR 자료의 발표일과 분기를 얻는 데 쓴다.

IR 공시에는 PDF가 없다. 개최 일시, 개최 목적(예: "2026년 3분기 실적발표"), IR 페이지 주소가 있다.
PDF는 collectors/ir_pdf.py가 회사 사이트에서 받는다.

저장 위치: data/raw/dart_ir_notice/<고유번호>/<접수번호>.zip    원문 (받은 바이트 그대로)
           data/raw/dart_ir_notice/<고유번호>/<접수번호>.json   공시 목록 정보 + 원문에서 읽은 개최일·개최 목적·분기
    분기(fiscal_period)는 실적발표 공시만 채운다(예: "2026Q3"). 실적발표가 아닌 IR은 null이다.

이미 받은 공시는 다시 받지 않는다.

실행 (services/ingestion-worker 폴더에서): python -m collectors.ir_notice <고유번호> ... [--from YYYYMMDD] [--to YYYYMMDD]
API 키: 환경변수 또는 저장소 루트 .env의 OPENDART_API_KEY
"""

from __future__ import annotations

import argparse
import html
import io
import json
import os
import re
import zipfile
from datetime import date
from pathlib import Path

from collectors.dart_xbrl import DartError, _get

SOURCE = "dart_ir_notice"
ROOT = Path(__file__).resolve().parents[3]          # 저장소 루트 (services/ingestion-worker/collectors/ 의 3단계 위)
RAW_DIR = ROOT / "data" / "raw"
_REPORT_NM = "기업설명회"
_EVENT_DATE = re.compile(r"일시\s*\|\s*(\d{4})-(\d{2})-(\d{2})")
_PURPOSE = re.compile(r"개최목적\s*\|\s*([^|]+)")
# "2021년 2분기 추정 결산실적 발표", "2025년 연간 및 4분기 경영실적 발표"
_QUARTER = re.compile(r"(20\d{2})\s*년\s*(?:도\s*)?(?:연간\s*및\s*)?([1-4])\s*분기")
_EARNINGS = ("실적", "결산")


def _api_key() -> str:
    if os.environ.get("OPENDART_API_KEY"):
        return os.environ["OPENDART_API_KEY"]
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("OPENDART_API_KEY="):
                return line.split("=", 1)[1].strip().strip("\"'")
    raise SystemExit("OPENDART_API_KEY가 없습니다 (환경변수 또는 .env)")


def write_bytes(dest: Path, raw: bytes) -> None:
    """임시 파일에 쓰고 바꾼다. 중간에 멈춰도 반쯤 쓴 파일이 남지 않는다."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    tmp.write_bytes(raw)
    tmp.replace(dest)


def write_json(dest: Path, obj: dict) -> None:
    write_bytes(dest, json.dumps(obj, ensure_ascii=False, indent=2).encode())


def notices(corp_code: str, start: str, end: str, key: str) -> list[dict]:
    """기간 안의 IR 개최 공시 목록(정정공시 포함). 공시 목록 API는 1년씩 나눠 부른다."""
    rows: list[dict] = []
    for year in range(int(start[:4]), int(end[:4]) + 1):
        bgn, fin = max(start, f"{year}0101"), min(end, f"{year}1231")
        page = 1
        while True:
            params = {"corp_code": corp_code, "bgn_de": bgn, "end_de": fin, "pblntf_ty": "I",
                      "page_no": page, "page_count": 100}
            data = json.loads(_get("list.json", params, key))
            if data.get("status") == "013":             # 조회된 데이터 없음
                break
            if data.get("status") != "000":
                raise DartError(data.get("status", ""), data.get("message", ""))
            rows += [r for r in data["list"] if _REPORT_NM in r["report_nm"]]
            if page >= int(data.get("total_page", 1)):
                break
            page += 1
    return sorted(rows, key=lambda r: r["rcept_no"])


def notice_text(raw_zip: bytes) -> str:
    """원문 zip → 태그를 '|'로 바꾼 한 줄 텍스트. 오래된 공시는 EUC-KR이다."""
    with zipfile.ZipFile(io.BytesIO(raw_zip)) as z:
        body = z.read(z.namelist()[0])
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        text = body.decode("cp949", "replace")
    text = html.unescape(re.sub(r"<[^>]+>", " | ", text))
    return re.sub(r"\s+", " ", re.sub(r"(\|\s*)+", "| ", text))


def read_fields(text: str) -> dict:
    """개최일·개최 목적·분기. 실적발표가 아니면 분기는 None."""
    d = _EVENT_DATE.search(text)
    p = _PURPOSE.search(text)
    purpose = p.group(1).strip() if p else None
    period = None
    if purpose and any(w in purpose for w in _EARNINGS):
        q = _QUARTER.search(purpose)
        period = f"{q.group(1)}Q{q.group(2)}" if q else None
    return {"event_date": "-".join(d.groups()) if d else None, "purpose": purpose, "fiscal_period": period}


def download(rcept_no: str, key: str) -> bytes:
    raw = _get("document.xml", {"rcept_no": rcept_no}, key)
    if raw[:2] != b"PK":
        raise DartError("", raw[:200].decode("utf-8", "replace"))
    return raw


def collect(corp_code: str, start: str, end: str, raw_dir: Path = RAW_DIR) -> dict:
    """회사 하나의 IR 개최 공시를 받는다. 반환: {"saved", "exists"} 공시 수."""
    key = _api_key()
    out_dir = raw_dir / SOURCE / corp_code
    stats = {"saved": 0, "exists": 0}
    for row in notices(corp_code, start, end, key):
        dest = out_dir / f"{row['rcept_no']}.zip"
        if dest.exists():
            stats["exists"] += 1
            continue
        raw = download(row["rcept_no"], key)
        meta = {"corp_code": corp_code, "rcept_no": row["rcept_no"], "report_nm": row["report_nm"].strip(),
                "rcept_date": f"{row['rcept_dt'][:4]}-{row['rcept_dt'][4:6]}-{row['rcept_dt'][6:8]}",
                **read_fields(notice_text(raw)), "source": SOURCE}
        write_json(dest.with_suffix(".json"), meta)
        write_bytes(dest, raw)                          # zip을 마지막에 쓴다: zip이 있으면 .json도 있다
        stats["saved"] += 1
    return stats


def load_dates(corp_code: str, raw_dir: Path = RAW_DIR) -> dict[str, dict]:
    """받아 둔 공시에서 분기 → {"event_date", "rcept_no"}. 같은 분기는 접수번호가 늦은 것(정정)을 쓴다."""
    out: dict[str, dict] = {}
    for path in sorted((raw_dir / SOURCE / corp_code).glob("*.json")):
        meta = json.loads(path.read_text(encoding="utf-8"))
        if meta.get("fiscal_period") and meta.get("event_date"):
            out[meta["fiscal_period"]] = {"event_date": meta["event_date"], "rcept_no": meta["rcept_no"]}
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("corp_codes", nargs="+", help="OpenDART 고유번호(8자리)")
    parser.add_argument("--from", dest="start", default="20210101", help="접수일 시작 (YYYYMMDD)")
    parser.add_argument("--to", dest="end", default=date.today().strftime("%Y%m%d"), help="접수일 끝 (YYYYMMDD)")
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR, help=f"저장 루트 (기본: {RAW_DIR})")
    args = parser.parse_args()
    for corp_code in args.corp_codes:
        try:
            print(corp_code, collect(corp_code, args.start, args.end, args.raw_dir))
        except DartError as e:                          # 한 회사가 실패해도 다음 회사는 받는다
            print(corp_code, "실패:", e)


if __name__ == "__main__":
    main()
