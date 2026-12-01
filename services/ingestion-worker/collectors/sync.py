"""적재 배치가 부르는 수집 묶음: 정기공시 XBRL·원문, 잠정실적 공정공시, 공정공시가 나온 분기의 IR. 명세: docs/ai/document-loading.md"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from collectors import dart_document, dart_prelim, dart_xbrl, ir_notice, ir_pdf

log = logging.getLogger(__name__)


_NO_FILE = {"013", "014"}


def collect(corp_code: str, start: str, end: str, raw_dir: Path = dart_xbrl.RAW_DIR) -> dict:
    stats = dart_xbrl.collect(corp_code, start, end, raw_dir)
    key = dart_xbrl._api_key()
    pending_path = raw_dir / "_pending" / f"{corp_code}.json"
    pending = json.loads(pending_path.read_text(encoding="utf-8")) if pending_path.exists() else {}
    left = {}
    for name, listing, fetch, skip in (
            ("document", lambda: dart_xbrl.filings(corp_code, start, end, key), dart_document.fetch, _no_document),
            ("prelim", lambda: dart_prelim.filings(corp_code, start, end, key), dart_prelim.fetch, lambda *_: False)):
        stats[name], left[name] = _each(corp_code, raw_dir, key, listing, pending.get(name, []), fetch, skip)
    if corp_code in ir_pdf.CORPS:
        stats["ir"] = _collect_ir(corp_code, start, end, raw_dir)
    stats["pending"] = {k: len(v) for k, v in left.items()} | {"ir": len(stats.get("ir", {}).get("missing", []))}
    if any(left.values()):
        dart_document._write(pending_path, json.dumps(left, ensure_ascii=False).encode("utf-8"))
    elif pending_path.exists():
        pending_path.unlink()
    return stats


def _each(corp_code: str, raw_dir: Path, key: str, listing, waiting: list[dict], fetch, skip) -> tuple[dict, list[dict]]:
    stats = {"saved": 0, "exists": 0, "missing_on_dart": 0, "pending": 0}
    try:
        items = listing()
    except (dart_xbrl.DartError, OSError) as e:
        log.warning("공시 목록 받기 실패: corp=%s (%s)", corp_code, type(e).__name__)
        stats["list_error"] = type(e).__name__
        items = []
    todo = list({f["rcept_no"]: f for f in waiting + items}.values())
    left = []
    for f in todo:
        if skip(corp_code, f, raw_dir):
            stats["missing_on_dart"] += 1
            continue
        try:
            stats["saved" if fetch(corp_code, f, raw_dir, key) else "exists"] += 1
        except dart_xbrl.DartError as e:
            if e.status in _NO_FILE:
                _mark_missing(corp_code, f, raw_dir)
                stats["missing_on_dart"] += 1
            else:
                left.append(f)
        except OSError:
            left.append(f)
    stats["pending"] = len(left)
    return stats, left


def _missing_marker(corp_code: str, f: dict, raw_dir: Path) -> Path:
    return raw_dir / dart_document.SOURCE / corp_code / f"{f['rcept_no']}_{f.get('report_code', '')}.nodoc"


def _no_document(corp_code: str, f: dict, raw_dir: Path) -> bool:
    return _missing_marker(corp_code, f, raw_dir).exists()


def _mark_missing(corp_code: str, f: dict, raw_dir: Path) -> None:
    if "report_code" in f:
        dart_document._write(_missing_marker(corp_code, f, raw_dir), json.dumps(f, ensure_ascii=False).encode("utf-8"))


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
        log.warning("IR 수집 실패, 다음 실행에서 다시 받음: corp=%s periods=%s (%s)", corp_code, missing, type(e).__name__)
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
