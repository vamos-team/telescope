"""OpenDART 수시공시 목록과 원문 수집. 명세: docs/ai/disclosure-loading.md"""
from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from collectors import dart_prelim
from collectors.dart_document import _write, download
from collectors.dart_xbrl import RAW_DIR, DartError, _api_key, _json

SOURCE = "dart_disclosure"
TYPES = ("B", "D", "E", "F", "I", "J")
NO_FILE = {"013", "014"}


def filings(corp_code: str, start: str, end: str, key: str) -> list[dict]:
    out: dict[str, dict] = {}
    for ty in TYPES:
        page, total = 1, 1
        while page <= total:
            j = _json("list.json", {"corp_code": corp_code, "bgn_de": start, "end_de": end, "pblntf_ty": ty,
                                    "last_reprt_at": "N", "page_no": page, "page_count": 100}, key)
            total = int(j.get("total_page") or 1)
            for f in j.get("list") or []:
                if f.get("rcept_no"):
                    out.setdefault(f["rcept_no"], {**f, "pblntf_ty": ty})
            page += 1
    return sorted(out.values(), key=lambda f: f["rcept_no"])


def fetch(corp_code: str, f: dict, raw_dir: Path, key: str) -> bool:
    folder = Path(raw_dir) / SOURCE / corp_code
    row = folder / f"{f['rcept_no']}.json"
    if row.exists():
        return False
    held = Path(raw_dir) / dart_prelim.SOURCE / corp_code / f"{f['rcept_no']}.zip"
    if held.exists():
        file = f"{dart_prelim.SOURCE}/{corp_code}/{held.name}"
    else:
        try:
            raw = download(f["rcept_no"], key)
        except DartError as e:
            if e.status in NO_FILE:
                _save(row, f, None)
            raise
        _write(folder / f"{f['rcept_no']}.zip", raw)
        file = f"{SOURCE}/{corp_code}/{f['rcept_no']}.zip"
    _save(row, f, file)
    return True


def _save(row: Path, f: dict, file: str | None) -> None:
    _write(row, json.dumps({**f, "file": file}, ensure_ascii=False, indent=2).encode("utf-8"))


def collect(corp_code: str, start: str, end: str, raw_dir: Path = RAW_DIR) -> dict:
    key = _api_key()
    stats = {"saved": 0, "exists": 0, "no_file": 0}
    for f in filings(corp_code, start, end, key):
        try:
            stats["saved" if fetch(corp_code, f, raw_dir, key) else "exists"] += 1
        except DartError as e:
            if e.status not in NO_FILE:
                raise
            stats["no_file"] += 1
    return stats


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("corp_codes", nargs="+")
    ap.add_argument("--from", dest="start", default="20201201")
    ap.add_argument("--to", dest="end", default=date.today().strftime("%Y%m%d"))
    ap.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    a = ap.parse_args()
    for corp in a.corp_codes:
        try:
            print(corp, collect(corp, a.start, a.end, a.raw_dir))
        except DartError as e:
            print(corp, "실패:", e)


if __name__ == "__main__":
    main()
