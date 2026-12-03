"""OpenDART 영업(잠정)실적 공정공시 수집. 명세: docs/ai/document-loading.md"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from collectors.dart_document import _write, download
from collectors.dart_xbrl import RAW_DIR, _api_key, _json

SOURCE = "dart_prelim"
NAME_KEY = "영업(잠정)실적"


def fiscal_period(rcept_no: str) -> str:
    year, month = int(rcept_no[:4]), int(rcept_no[4:6])
    return f"{year - 1}Q4" if month <= 3 else f"{year}Q{(month - 1) // 3}"


def first_dates(corp_code: str, raw_dir: Path = RAW_DIR) -> dict[str, str]:
    out: dict[str, str] = {}
    for p in sorted((Path(raw_dir) / SOURCE / corp_code).glob("*.json")):
        period, day = fiscal_period(p.stem), f"{p.stem[:4]}-{p.stem[4:6]}-{p.stem[6:8]}"
        out[period] = min(out.get(period, day), day)
    return out


def filings(corp_code: str, start: str, end: str, key: str) -> list[dict]:
    out, page, total = [], 1, 1
    while page <= total:
        j = _json("list.json", {"corp_code": corp_code, "bgn_de": start, "end_de": end, "pblntf_detail_ty": "I002",
                                "last_reprt_at": "N", "page_no": page, "page_count": 100}, key)
        total = int(j.get("total_page") or 1)
        out += [f for f in j.get("list") or [] if NAME_KEY in (f.get("report_nm") or "")]
        page += 1
    return sorted(out, key=lambda f: f["rcept_no"])


def fetch(corp_code: str, f: dict, raw_dir: Path, key: str) -> bool:
    dest = raw_dir / SOURCE / corp_code / f"{f['rcept_no']}.json"
    if dest.exists():
        return False
    _write(dest.with_suffix(".zip"), download(f["rcept_no"], key))
    _write(dest, json.dumps(f, ensure_ascii=False).encode("utf-8"))
    return True


def collect(corp_code: str, start: str, end: str, raw_dir: Path = RAW_DIR) -> dict:
    key = _api_key()
    stats = {"saved": 0, "exists": 0, "new": []}
    for f in filings(corp_code, start, end, key):
        if fetch(corp_code, f, raw_dir, key):
            stats["saved"] += 1
            stats["new"].append(f["rcept_no"])
        else:
            stats["exists"] += 1
    return stats


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("corp_codes", nargs="+")
    ap.add_argument("--from", dest="start", default="20200101")
    ap.add_argument("--to", dest="end", default=None)
    ap.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    a = ap.parse_args()
    from datetime import date
    for corp in a.corp_codes:
        print(corp, collect(corp, a.start, a.end or date.today().strftime("%Y%m%d"), a.raw_dir))


if __name__ == "__main__":
    main()
