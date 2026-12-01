"""적재 배치가 부르는 수집 묶음: 정기공시 XBRL, 잠정실적 공정공시, 공정공시가 나온 분기의 IR. 명세: docs/ai/document-loading.md"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from collectors import dart_prelim, dart_xbrl, ir_notice, ir_pdf

log = logging.getLogger(__name__)


def collect(corp_code: str, start: str, end: str, raw_dir: Path = dart_xbrl.RAW_DIR) -> dict:
    stats = dart_xbrl.collect(corp_code, start, end, raw_dir)
    stats["prelim"] = dart_prelim.collect(corp_code, start, end, raw_dir)
    if corp_code in ir_pdf.CORPS:
        stats["ir"] = _collect_ir(corp_code, start, end, raw_dir)
    return stats


def _collect_ir(corp_code: str, start: str, end: str, raw_dir: Path) -> dict:
    wanted = sorted({_period(p.stem) for p in (raw_dir / dart_prelim.SOURCE / corp_code).glob("*.json")
                     if start <= p.stem[:8] <= end})
    missing = [p for p in wanted if not (raw_dir / ir_pdf.SOURCE / corp_code / f"{p}.pdf").exists()]
    if not missing:
        return {"wanted": len(wanted), "missing": []}
    try:
        ir_notice.collect(corp_code, start, end, raw_dir)
        got = ir_pdf.collect(corp_code, missing[0], missing[-1], raw_dir)
    except Exception as e:
        log.warning("IR 수집 실패: corp=%s periods=%s (%s)", corp_code, missing, type(e).__name__)
        return {"wanted": len(wanted), "missing": missing, "error": type(e).__name__}
    return {"wanted": len(wanted), "saved": got["saved"], "missing": got["missing"]}


def _period(rcept_no: str) -> str:
    year, month = int(rcept_no[:4]), int(rcept_no[4:6])
    return f"{year - 1}Q4" if month <= 3 else f"{year}Q{(month - 1) // 3}"


def main() -> None:
    import argparse
    from datetime import date
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("corp_codes", nargs="+")
    ap.add_argument("--from", dest="start", default="20201201")
    ap.add_argument("--to", dest="end", default=date.today().strftime("%Y%m%d"))
    a = ap.parse_args()
    for corp in a.corp_codes:
        print(corp, json.dumps(collect(corp, a.start, a.end), ensure_ascii=False))


if __name__ == "__main__":
    main()
