"""적재 계획 — 보고서마다 기본 공시, 읽는 길, 정정공시를 받아 둔 파일로 정한다. 명세: docs/ai/statement-loading.md 5.1

    python -m loaders.statements.plan <고유번호>... [--raw-dir 폴더]
"""
from __future__ import annotations

import argparse
import calendar
import json
import re
from functools import lru_cache
from pathlib import Path

from collectors.dart_xbrl import no_xbrl
from parsers.xbrl_reader import filing_key

ROOT = Path(__file__).resolve().parents[4]
RAW_DIR = ROOT / "data" / "raw"
PERIOD_FROM, PERIOD_TO = "2020.12", "2026.09"
REPORT_KO = {"11011": "사업보고서", "11012": "반기보고서", "11013": "1분기보고서", "11014": "3분기보고서"}
MONTHS = {"11011": 12, "11012": 6, "11013": 3, "11014": 9}
_NAME = re.compile(r"(\d{14})_(\d{5})$")


def period_end(period: str) -> str:
    y, m = (int(v) for v in period.split("."))
    return f"{y:04d}-{m:02d}-{calendar.monthrange(y, m)[1]:02d}"


@lru_cache(maxsize=None)
def _xbrl_period(path: str, mtime: float) -> str:
    end = filing_key(path)[1]
    if not end:
        raise ValueError(f"XBRL에서 보고 기간을 읽지 못했습니다: {path}")
    return end[:7].replace("-", ".")


def plan(corp_code: str, raw_dir: Path = RAW_DIR, period_from: str = PERIOD_FROM, period_to: str = PERIOD_TO) -> list[dict]:
    raw_dir = Path(raw_dir)
    groups: dict[tuple, dict] = {}

    def entry(rcept: str, code: str, period: str | None, name: str = "") -> dict | None:
        if not period or code not in REPORT_KO:
            return None
        e = groups.setdefault((code, period), {}).setdefault(rcept, {"xbrl": None, "doc": None, "report_nm": ""})
        e["report_nm"] = e["report_nm"] or name
        return e

    for p in sorted((raw_dir / "dart_xbrl" / corp_code).glob("*")):
        m = _NAME.match(p.stem)
        if not m:
            continue
        if p.suffix == ".zip":
            e = entry(m.group(1), m.group(2), _xbrl_period(str(p), p.stat().st_mtime))
            if e is not None:
                e["xbrl"] = p
        elif p.suffix == ".noxbrl":
            info = no_xbrl(p)
            if info:
                entry(m.group(1), m.group(2), info["period"], info.get("report_nm", ""))
    for p in sorted((raw_dir / "dart_document" / corp_code).glob("*.zip")):
        m, meta = _NAME.match(p.stem), p.with_suffix(".json")
        if not m or not meta.exists():
            continue
        info = json.loads(meta.read_text(encoding="utf-8"))
        e = entry(m.group(1), m.group(2), info.get("period"), info.get("report_nm", ""))
        if e is not None:
            e["doc"] = p
    pdfs = sorted((raw_dir / "dart_pdf" / corp_code).glob("*.pdf"))
    out = []
    for (code, period), group in groups.items():
        if not period_from <= period <= period_to:
            continue
        rcepts = sorted(group)
        xbrl = next((r for r in rcepts if group[r]["xbrl"]), None)
        doc = next((r for r in rcepts if group[r]["doc"]), None)
        pdf_of = {r: next((p for p in pdfs if p.name.startswith(r)), None) for r in rcepts}
        pdf = next((r for r in rcepts if pdf_of[r]), None)
        route = "xbrl" if xbrl else "xml" if doc else "pdf" if pdf else "none"
        base = xbrl or doc or pdf or rcepts[0]
        out.append({
            "corp_code": corp_code, "report_code": code, "report": REPORT_KO[code], "period": period,
            "period_end": period_end(period), "rcept_no": base, "filings": rcepts,
            "report_nm": next((group[r]["report_nm"] for r in rcepts if group[r]["report_nm"]), ""),
            "expected": True, "has_xbrl": bool(xbrl), "has_xml": bool(doc), "has_pdf": bool(pdf),
            "xbrl_rcept_no": xbrl, "xbrl_file": str(group[xbrl]["xbrl"]) if xbrl else None,
            "doc_rcept_no": doc, "doc_file": str(group[doc]["doc"]) if doc else None,
            "pdf_file": str(pdf_of[pdf]) if pdf else None, "route": route,
            "amendments": [{"rcept_no": r, "xbrl_file": str(group[r]["xbrl"]) if group[r]["xbrl"] else None}
                           for r in rcepts if r > base],
            "earlier": [r for r in rcepts if r < base],
        })
    out.sort(key=lambda r: (r["period_end"], r["rcept_no"]), reverse=True)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("corp_codes", nargs="+", help="OpenDART 고유번호(8자리)")
    ap.add_argument("--raw-dir", type=Path, default=RAW_DIR, help=f"원본 폴더 (기본: {RAW_DIR})")
    a = ap.parse_args()
    for corp in a.corp_codes:
        rows = plan(corp, a.raw_dir)
        by: dict[str, int] = {}
        for r in rows:
            by[r["route"]] = by.get(r["route"], 0) + 1
        print(corp, f"보고서 {len(rows)}건", by)
        for r in rows:
            amended = [a["rcept_no"] + ("" if a["xbrl_file"] else "(연결만)") for a in r["amendments"]]
            print("  ", r["period"], r["report"], r["route"], r["rcept_no"],
                  f"정정 {', '.join(amended)}" if amended else "",
                  f"앞선 공시(원본 없음) {', '.join(r['earlier'])}" if r["earlier"] else "")
