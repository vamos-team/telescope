"""적재 배치가 부르는 수집 묶음: 정기공시 XBRL·원문, 잠정실적 공정공시, 수시공시, 공정공시가 나온 분기의 IR.
명세: docs/ai/document-loading.md, docs/ai/disclosure-loading.md"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from collectors import (dart_company, dart_disclosure, dart_document, dart_prelim, dart_xbrl, ir_link, ir_notice, ir_pdf,
                        naver_news,
                        news_pages, stock_price)

log = logging.getLogger(__name__)


_NO_FILE = {"013", "014"}


def collect(corp_code: str, start: str, end: str, raw_dir: Path = dart_xbrl.RAW_DIR, company: dict | None = None) -> dict:
    """한 회사를 수집한다. `company`(#902·#904, 적재 요청의 회사 정보: `name`·`stock_code`·`news_queries`)가 있으면 뉴스
    검색어와 시세 종목코드를 그 값으로 정하고, 없으면(예전 backend) 수집 설정 `news_sources.json`을 쓴다."""
    stats = dart_xbrl.collect(corp_code, start, end, raw_dir)
    key = dart_xbrl._api_key()
    pending_path = raw_dir / "_pending" / f"{corp_code}.json"
    pending = json.loads(pending_path.read_text(encoding="utf-8")) if pending_path.exists() else {}
    left = {}
    for name, listing, fetch, source in (
            ("document", lambda: dart_xbrl.filings(corp_code, start, end, key), dart_document.fetch, dart_document.SOURCE),
            ("prelim", lambda: dart_prelim.filings(corp_code, start, end, key), dart_prelim.fetch, dart_prelim.SOURCE),
            # 수시공시는 잠정실적 뒤에 받는다. 잠정실적 원문을 이미 받았으면 그 zip을 가리켜 두 번 받지 않는다(#512)
            ("disclosure", lambda: dart_disclosure.filings(corp_code, start, end, key), dart_disclosure.fetch,
             dart_disclosure.SOURCE)):
        stats[name], left[name] = _each(corp_code, raw_dir, key, listing, pending.get(name, []), fetch, source)
    if corp_code in ir_pdf.CORPS or (company or {}).get("ir_links"):
        stats["ir"] = _collect_ir(corp_code, start, end, raw_dir, company)
    stats["pending"] = {k: len(v) for k, v in left.items()} | {"ir": len(stats.get("ir", {}).get("missing", []))}
    if any(left.values()):
        dart_document._write(pending_path, json.dumps(left, ensure_ascii=False).encode("utf-8"))
    elif pending_path.exists():
        pending_path.unlink()
    stats["market"] = _collect_market(corp_code, end, raw_dir, key, company)
    stats["news"] = _collect_news(corp_code, raw_dir, company)
    return stats


def _symbols(corp_code: str, company: dict | None) -> list[str]:
    """시세를 받을 종목코드. 요청의 회사 정보가 있으면 그 종목코드(비상장이면 없음), 없으면 수집 설정."""
    if company is None:
        return stock_price.symbols_for([corp_code])
    return [company["stock_code"]] if company.get("stock_code") else []


def _news_queries(corp_code: str, company: dict | None) -> list[str] | None:
    """네이버 뉴스 검색어. 요청의 회사 정보가 있으면 그 검색어(비면 정식 이름), 없으면 None(수집 설정을 쓴다)."""
    if company is None:
        return None
    queries = [q for q in (company.get("news_queries") or []) if q]
    return queries or ([company["name"]] if company.get("name") else None)


def _collect_market(corp_code: str, end: str, raw_dir: Path, key: str, company: dict | None = None) -> dict:
    out = {}
    for name, run in (("company", lambda: dart_company.fetch(corp_code, raw_dir, key)),
                      ("price", lambda: stock_price.collect([*_symbols(corp_code, company), *stock_price.INDICES],
                                                            end=end, raw_dir=raw_dir))):
        try:
            out[name] = run()
        except Exception as e:
            log.warning("%s 수집 실패, 다음 실행에서 다시 받음: corp=%s (%s)", name, corp_code, type(e).__name__)
            out[name] = {"error": type(e).__name__}
    return out


def _collect_news(corp_code: str, raw_dir: Path, company: dict | None = None) -> dict:
    out = {}
    queries = _news_queries(corp_code, company)
    # 시드 기사의 회사 찾기(종목코드 → 고유번호)에 요청의 회사를 더한다(#913). 없으면 수집 설정만(지금과 같음)
    stocks = {company["stock_code"]: corp_code} if company and company.get("stock_code") else None
    for name, run in (("naver", lambda: naver_news.collect_corp(corp_code, raw_dir, queries=queries)),
                      ("links", lambda: news_pages.resolve_links(corp_code, raw_dir, stock_codes=stocks)),
                      ("pages", lambda: news_pages.fetch_pages(corp_code, raw_dir, stock_codes=stocks))):
        try:
            out[name] = run()
        except Exception as e:
            log.warning("뉴스 %s 수집 실패, 다음 실행에서 이어 받음: corp=%s (%s)", name, corp_code, type(e).__name__)
            out[name] = {"error": type(e).__name__}
    return out


def _each(corp_code: str, raw_dir: Path, key: str, listing, waiting: list[dict], fetch, source: str) -> tuple[dict, list[dict]]:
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
        if _missing_marker(source, corp_code, f, raw_dir).exists():
            stats["missing_on_dart"] += 1
            continue
        try:
            stats["saved" if fetch(corp_code, f, raw_dir, key) else "exists"] += 1
        except dart_xbrl.DartError as e:
            if e.status in _NO_FILE:
                dart_document._write(_missing_marker(source, corp_code, f, raw_dir), json.dumps(f, ensure_ascii=False).encode("utf-8"))
                stats["missing_on_dart"] += 1
            else:
                left.append(f)
        except OSError:
            left.append(f)
    stats["pending"] = len(left)
    return stats, left


def _missing_marker(source: str, corp_code: str, f: dict, raw_dir: Path) -> Path:
    suffix = f"_{f['report_code']}" if f.get("report_code") else ""
    return raw_dir / source / corp_code / f"{f['rcept_no']}{suffix}.nodoc"


def _collect_ir(corp_code: str, start: str, end: str, raw_dir: Path, company: dict | None = None) -> dict:
    links = ir_link.collect(corp_code, company, raw_dir) if (company or {}).get("ir_links") else None
    failed = [f["fiscal_period"] for f in (links or {}).get("failed", []) if f["reason"].startswith(ir_link.RETRY)]
    out = _collect_site_ir(corp_code, start, end, raw_dir, ir_link.periods(company)) if corp_code in ir_pdf.CORPS else {"missing": []}
    if links is not None:
        out = {**out, "links": links, "saved": out.get("saved", 0) + links["saved"],
               "missing": out["missing"] + [p for p in failed if p not in out["missing"]]}
    return out


def _collect_site_ir(corp_code: str, start: str, end: str, raw_dir: Path, linked: set[str]) -> dict:
    wanted = sorted({dart_prelim.fiscal_period(p.stem) for p in (raw_dir / dart_prelim.SOURCE / corp_code).glob("*.json")
                     if start <= p.stem[:8] <= end})
    missing = [p for p in wanted if p not in linked and not ir_pdf.dated(raw_dir / ir_pdf.SOURCE / corp_code / f"{p}.pdf")]
    if not missing:
        return {"wanted": len(wanted), "missing": []}
    try:
        ir_notice.collect(corp_code, start, end, raw_dir)
        got = ir_pdf.collect(corp_code, missing[0], missing[-1], raw_dir, skip=linked)
    except Exception as e:
        log.warning("IR 수집 실패, 다음 실행에서 다시 받음: corp=%s periods=%s (%s)", corp_code, missing, type(e).__name__)
        return {"wanted": len(wanted), "missing": missing, "error": type(e).__name__}
    undated = [p for p in missing if p not in got["missing"] and not ir_pdf.dated(raw_dir / ir_pdf.SOURCE / corp_code / f"{p}.pdf")]
    return {"wanted": len(wanted), "saved": got["saved"], "redated": got.get("redated", []), "missing": got["missing"] + undated}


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
