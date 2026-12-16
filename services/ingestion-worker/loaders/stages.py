"""적재 단계별 입력 지문과 건너뛰기 판단. 명세: docs/ai/document-loading.md 8장"""
from __future__ import annotations

import hashlib
import json
import logging
import shutil
from pathlib import Path

from collectors import dart_disclosure, naver_news, news_pages
from loaders import disclosures, ir_documents, market, news, repair, summaries
from loaders.dart_documents import RULE_VERSION
from loaders.ir_documents import CHUNK_RULE
from loaders.statements.store import LOADER_VERSION
from parsers import PARSER_VERSION
from parsers.encoder import ENCODER_VERSION

log = logging.getLogger(__name__)

STAGES = ("financials", "prelim", "market", "news", "disclosures", "documents")
# market-2(#904): 시세 단계가 판의 대상 회사 표(market.target_company)도 만든다
# financials-2(#985): 회사 개념에 판정 없는 후보(concept_match.relation = candidate)도 남긴다
# financials-3(#1005): 다른 회사 회사 개념도 후보(peer_top)로 남긴다
# financials-4(#1006): 재무제표 행 이름 벡터(name_vector)를 남긴다
RULES = {"financials": "financials-4", "prelim": "prelim-1", "market": "market-2", "news": "news-1",
         "disclosures": "disclosures-1", "documents": "documents-2"}
UNCLEAN = "!"
MARKERS = {"financials": "stmt.report", "prelim": "main.prelim_filing", "market": "market.company",
           "news": "news.article", "disclosures": "disc.filing", "documents": "doc.doc_table"}
CARRY = {"market": (market.SCHEMA, ("market.company", "market.price_daily", "market.target_company")),
         "news": (news.SCHEMA, ("news.article", "news.article_corp", "news.article_source", "news.article_alias")),
         "disclosures": (disclosures.SCHEMA, ("disc.filing", "disc.field"))}


def _sha(path: Path, cache: dict) -> str:
    key = str(path)
    if key not in cache:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
        cache[key] = h.hexdigest()
    return cache[key]


def _files(root: Path, patterns: list[str], cache: dict) -> list[list[str]]:
    return [[p.relative_to(root).as_posix(), _sha(p, cache)]
            for pattern in patterns for p in sorted(root.glob(pattern)) if p.is_file()]


def _repair_state(raw_dir: Path, kinds: tuple[str, ...]) -> list[list]:
    out = []
    for kind in kinds:
        for p in sorted((raw_dir / repair.STORE / kind).glob("*.json")):
            item = json.loads(p.read_text(encoding="utf-8"))
            out.append([kind, p.stem, item.get("status"), item.get("converter"), item.get("params"), item.get("note")])
    return out


def _digest(*parts) -> str:
    body = json.dumps(parts, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]


def fingerprints(raw_dir, corps: list[str], model: str, targets: list[dict] | None = None) -> dict[str, str]:
    """단계별 입력 지문. `targets`(판에 남길 대상 회사 목록, #904)는 시세 단계 입력에 넣어, 회사 이름·종목코드·검색어만
    바뀌어도 시세 단계를 다시 만들어 표가 갱신되게 한다."""
    raw_dir, cache = Path(raw_dir), {}
    embed = f"{model}@{ir_documents.revision_of(model)}" if model else ""
    code_taxonomy = _files(Path(__file__).parent / "statements", ["taxonomy*.json"], cache)
    financials = _digest(RULES["financials"], LOADER_VERSION, embed, corps, code_taxonomy,
                         _files(raw_dir, [p for c in corps for p in (f"dart_xbrl/{c}/*", f"dart_document/{c}/*.zip",
                                                                     f"dart_pdf/{c}/*.pdf")], cache),
                         _repair_state(raw_dir, ("statement",)))
    prelim = _digest(RULES["prelim"], PARSER_VERSION, financials, _files(raw_dir, ["dart_prelim/*/*"], cache),
                     _repair_state(raw_dir, ("prelim",)))
    market_fp = _digest(RULES["market"], PARSER_VERSION, corps, targets or [],
                        _files(raw_dir, ["dart_company/*/*", "stock_price/*/*"], cache))
    # 시드 회사 찾기에 더하는 종목코드(#913)는 수집 설정과 다를 때만 넣는다. 지금 회사만이면 지문이 예전과 같다
    news_stocks = _extra_stocks(targets)
    news_fp = _digest(RULES["news"], PARSER_VERSION, corps,
                      _files(raw_dir, [f"{naver_news.SOURCE}/*/*", f"{naver_news.LINK_SOURCE}/*/*", "google_news/*/*/*/*",
                                       f"{news_pages.PAGE_SOURCE}/*.meta.json"], cache),
                      *([sorted(news_stocks.items())] if news_stocks else []))
    # 수시공시(#512): 공시 목록·원문, 원문을 빌려 쓰는 잠정실적 zip, 분기 끝 날짜를 정하는 결산월(회사 정보)
    disclosures_fp = _digest(RULES["disclosures"], PARSER_VERSION, corps,
                             _files(raw_dir, [f"{dart_disclosure.SOURCE}/{c}/*" for c in corps]
                                    + ["dart_prelim/*/*", "dart_company/*/*"], cache))
    documents = _digest(RULES["documents"], PARSER_VERSION, ENCODER_VERSION, CHUNK_RULE, RULE_VERSION, embed, corps,
                        summaries.fingerprint(ir_documents.llm_settings()),
                        financials,
                        _files(raw_dir, [f"ir/{c}/*" for c in ir_documents.ir_corps(raw_dir, corps)]
                               + [f"dart_document/{c}/*" for c in corps] + ["dart_prelim/*/*"], cache),
                        _repair_state(raw_dir, repair.KINDS))
    return {"financials": financials, "prelim": prelim, "market": market_fp, "news": news_fp,
            "disclosures": disclosures_fp, "documents": documents}


def _extra_stocks(targets: list[dict] | None) -> dict[str, str]:
    """대상 회사의 종목코드 중 수집 설정(`news_sources.json`)과 다른 것(종목코드 → 고유번호)."""
    from parsers.news import stock_to_corp

    fixed = stock_to_corp()
    return {t["stock_code"]: t["corp_code"] for t in targets or []
            if t.get("stock_code") and fixed.get(t["stock_code"]) != t["corp_code"]}


def decide(fps: dict[str, str], previous: dict | None) -> dict[str, bool]:
    stored = (previous or {}).get("stageFingerprints") or {}
    rebuild = {s: stored.get(s) != fps[s] for s in STAGES}
    if rebuild["financials"]:
        rebuild["prelim"] = rebuild["documents"] = True
    return rebuild


def _present(db_path: Path) -> set[str]:
    import duckdb
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        return {r[0] for r in con.execute("SELECT table_schema || '.' || table_name FROM information_schema.tables").fetchall()}
    finally:
        con.close()


def base_file(rebuild: dict[str, bool], previous: dict) -> Path | None:
    if all(rebuild.values()):
        return None
    try:
        base = Path(previous["fetchDuckdb"]())
        have = _present(base)
    except Exception:
        log.exception("지난 판을 받거나 읽지 못해 전체를 다시 만듦")
        rebuild.update({s: True for s in STAGES})
        return None
    missing = [s for s in STAGES if not rebuild[s] and MARKERS[s] not in have]
    if "financials" in missing:
        rebuild.update({s: True for s in STAGES})
        return None
    for s in missing:
        rebuild[s] = True
    return None if all(rebuild.values()) else base


def filing_count(db_path: Path) -> int | None:
    import duckdb
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        return con.execute("SELECT count(*) FROM main.filing").fetchone()[0]
    finally:
        con.close()


def copy_base(out: str | Path, base: Path) -> None:
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.unlink(missing_ok=True)
    shutil.copyfile(base, out)


def carry(out: str | Path, base: Path, stage: str) -> None:
    import duckdb
    schema_sql, tables = CARRY[stage]
    con = duckdb.connect(str(out))
    try:
        con.execute("ATTACH '%s' AS prev (READ_ONLY)" % str(base).replace("'", "''"))
        con.execute("BEGIN")
        try:
            con.execute(schema_sql)
            for t in tables:
                con.execute(f"INSERT INTO {t} SELECT * FROM prev.{t}")
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
    finally:
        con.close()


def _documents_clean(stats: dict) -> bool:
    if stats.get("failedSteps"):
        return False
    for key in ("documents", "dart_documents", "prelim_documents", "doc_tables", "repair"):
        d = stats.get(key)
        if not isinstance(d, dict):
            continue
        if d.get("error") or d.get("failed_docs") or d.get("parse_pending") or d.get("pending") or d.get("api_down"):
            return False
        if (d.get("vision") or {}).get("pending") or (d.get("vision") or {}).get("api_down"):
            return False
    return True


def clean(stage: str, stats: dict) -> bool:
    if stage in ("market", "news", "disclosures"):
        return "error" not in (stats.get(stage) or {})
    return _documents_clean(stats) if stage == "documents" else True


def stored(fps: dict[str, str], rebuild: dict[str, bool], stats: dict, previous: dict | None) -> dict[str, str]:
    prev = (previous or {}).get("stageFingerprints") or {}
    return {s: prev[s] if not rebuild[s] else fps[s] if clean(s, stats) else fps[s] + UNCLEAN for s in STAGES}


def results(rebuild: dict[str, bool]) -> dict[str, str]:
    return {s: "rebuilt" if rebuild[s] else "skipped" for s in STAGES}
