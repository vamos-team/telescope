"""적재 배치가 부르는 적재 묶음: 재무제표 판(#248 statements) → 잠정실적(추정) → 시세·뉴스 → 수시공시 → IR·정기공시 원문(ChromaDB)
→ 선(맨 뒤). 명세: docs/ai/document-loading.md, docs/ai/disclosure-loading.md"""
from __future__ import annotations

import json
import logging
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import partial
from pathlib import Path

from loaders import dart_documents, disclosures, doc_tables, ir_documents, links, market, news, prelim, repair, stages, summaries
from loaders.statements.store import load_zips
from parsers.align import begin_embed_route, embed_route_report

log = logging.getLogger(__name__)


@contextmanager
def _timed(timings: list[dict], step: str):
    """단계 하나의 시작·종료 시각과 걸린 시간을 남긴다. 적재 동작은 바꾸지 않고 예외도 그대로 올린다.

    항목: `{ step, startedAt, finishedAt(UTC ISO-8601), seconds, ok }`. `ok`는 예외가 이 블록 밖으로 나오지 않았다는
    뜻이다(안에서 잡아 `stats[단계]["error"]`로 남긴 실패는 true). 건너뛴 단계는 `skipped: true`를 더한다(없으면 false)."""
    started = datetime.now(timezone.utc)
    t0 = time.monotonic()
    ok = False
    try:
        yield
        ok = True
    finally:
        seconds = round(time.monotonic() - t0, 3)
        timings.append({"step": step, "startedAt": started.isoformat(timespec="seconds"),
                        "finishedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        "seconds": seconds, "ok": ok})
        log.info("적재 단계 시간: step=%s seconds=%.1f ok=%s", step, seconds, ok)


def load(out: str | Path, zips: list[Path], corp_codes: list[str] | None = None, previous: dict | None = None,
         companies: list[dict] | None = None) -> dict:
    """새 판을 만든다. `companies`(#902·#904)는 적재 요청의 대상 회사 목록이고, 판의 대상 회사 표(`market.target_company`)가
    된다. 없으면(예전 backend) 수집 설정의 회사로 채운다."""
    timings: list[dict] = []
    corps = sorted(set(corp_codes or ()) | {Path(z).parent.name for z in zips})
    targets = market.targets(companies, corps)
    raw_dir = Path(zips[0]).parents[2]
    data_dir = raw_dir.parent
    chroma = ir_documents._env("CHROMA_URL")
    chroma = str(data_dir / "chroma") if chroma == "local" else chroma
    model = ir_documents._env(ir_documents.MODEL_ENV)
    with _timed(timings, "fingerprint"):
        fps = stages.fingerprints(raw_dir, corps, model, targets)
    rebuild = stages.decide(fps, previous)
    if previous is not None and not any(rebuild.values()):
        log.info("모든 단계의 입력이 지난 판과 같아 적재를 건너뜀")
        stats = {"unchanged": True, "failedSteps": [], "embed": None, "documentList": None}
        return _finish(stats, raw_dir, fps, rebuild, previous, timings)
    base = stages.base_file(rebuild, previous) if previous is not None else None
    if not rebuild["financials"]:
        with _timed(timings, "reuse"):
            stages.copy_base(out, base)
            stats = {"filings": stages.filing_count(Path(out)), "replaced": 0}
    else:
        with _timed(timings, "financials"):
            stats = load_zips(out, zips, corp_codes)
    if rebuild["prelim"]:
        with _timed(timings, "prelim"):
            stats["prelim"] = _prelim(out, raw_dir, corps)
    load_market = partial(market.load, target_companies=targets)
    # 시드 기사의 회사 찾기에 대상 회사의 종목코드를 더한다(#913). 수집 설정의 회사와 같으면 결과가 지금과 같다
    load_news = partial(news.load, stock_codes={t["stock_code"]: t["corp_code"] for t in targets if t.get("stock_code")})
    for name, step in (("market", load_market), ("news", load_news), ("disclosures", disclosures.load)):
        if not rebuild[name] and rebuild["financials"]:
            try:
                with _timed(timings, f"reuse_{name}"):
                    stages.carry(out, base, name)
            except Exception:
                log.exception("%s를 지난 판에서 옮기지 못해 다시 만듦", name)
                rebuild[name] = True
        if not rebuild[name]:
            continue
        try:
            with _timed(timings, name):
                stats[name] = step(out, raw_dir, corps)
            log.info("%s 적재: %s", name, stats[name])
        except Exception as e:
            log.exception("%s 적재 실패", name)
            stats[name] = {"error": type(e).__name__}
    if rebuild["documents"]:
        _load_documents(stats, out, raw_dir, data_dir, chroma, model, corps, timings, _names(targets))
    else:
        stats["failedSteps"], stats["embed"], stats["documentList"] = [], None, None
    _links(stats, out, raw_dir, corps, timings)
    return _finish(stats, raw_dir, fps, rebuild, previous, timings)


def _links(stats: dict, out, raw_dir: Path, corps: list[str], timings: list[dict]) -> None:
    """선(`rel.link`)을 다시 만든다(#512). 재무 판·잠정실적·수시공시·뉴스·원문 표를 읽으므로 맨 뒤에 둔다.

    건너뛰기 단계가 아니다. 입력이 앞 단계 결과 전부라, 무언가 다시 만든 날에는 늘 다시 계산한다(종류별로 지우고 넣어
    지난 판에서 복사한 선이 있어도 겹치지 않는다). 판에 없는 표가 있으면 그 종류의 선만 건너뛴다. 실패해도 판은 쓴다."""
    try:
        with _timed(timings, "links"):
            stats["links"] = links.load(out, raw_dir, corps)
        log.info("선 적재: %s", stats["links"])
    except Exception as e:
        log.exception("선 적재 실패")
        stats["links"] = {"error": type(e).__name__}


def _finish(stats: dict, raw_dir: Path, fps: dict, rebuild: dict, previous: dict | None, timings: list[dict]) -> dict:
    stats["stageFingerprints"] = stages.stored(fps, rebuild, stats, previous)
    stats["stages"] = stages.results(rebuild)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    timings += [{"step": s, "startedAt": now, "finishedAt": now, "seconds": 0, "ok": True, "skipped": True}
                for s in stages.STAGES if not rebuild[s]]
    stats["timings"] = timings
    return _tally(stats, raw_dir)


def _names(targets: list[dict]) -> dict[str, str]:
    return {t["corp_code"]: t["short_name"] for t in targets if t.get("short_name") not in (None, "", t["corp_code"])}


def _load_documents(stats: dict, out, raw_dir: Path, data_dir: Path, chroma: str, model: str, corps: list[str],
                    timings: list[dict], names: dict[str, str] | None = None) -> None:
    if not chroma or not model:
        log.error("%s이 없어 문서 적재를 건너뜀(로컬 폴더는 CHROMA_URL=local일 때만)",
                  "CHROMA_URL" if not chroma else ir_documents.MODEL_ENV)
        try:
            with _timed(timings, "statements"):
                stats["statements"] = repair.sync_statements(raw_dir, out)
        except Exception:
            log.exception("재무제표 수리 목록 갱신 실패")
        stats["failedSteps"] = ["documents", "dart_documents", "repair"]
        stats["embed"], stats["documentList"] = None, []
        return
    begin_embed_route()
    with _timed(timings, "documents"):
        _documents(stats, out, raw_dir, data_dir, chroma, corps, names=names)
    try:
        with _timed(timings, "repair"):
            repair.sync_statements(raw_dir, out)
            settings = ir_documents.llm_settings()
            stats["repair"] = repair.run(raw_dir, data_dir / "documents", repair.Llm(settings) if settings else None,
                                         ir_documents._vision(), log=log.info)
            stats["statements"] = repair.sync_statements(raw_dir, out)
        log.info("대체 루프: %s", stats["repair"])
        if any(stats["repair"].get(k) for k in ("llm_parsed", "raw_only", "notes", "decided")):
            with _timed(timings, "prelim_again"):
                stats["prelim"] = _prelim(out, raw_dir, corps)
            with _timed(timings, "documents_again"):
                _documents(stats, out, raw_dir, data_dir, chroma, corps, again=True, names=names)
    except Exception as e:
        log.exception("대체 루프 실패")
        stats["repair"] = {"error": type(e).__name__}
    items = [i for k in ("documents", "dart_documents") for i in (stats.get(k) or {}).pop("items", [])]
    try:
        with _timed(timings, "doc_tables"):
            stats["doc_tables"] = doc_tables.write(out, data_dir / "documents", items)
        log.info("원문 표 적재: %s", stats["doc_tables"])
    except Exception as e:
        log.exception("원문 표 적재 실패")
        stats["doc_tables"] = {"error": type(e).__name__}
        for name in {"documents" if i.get("docType") == "IR" else "dart_documents" for i in items if i.get("docJson")} or {"dart_documents"}:
            stats[name] = {**(stats.get(name) or {}), "error": type(e).__name__}
        for i in items:
            if i.get("docJson"):
                i.update(ready=False, reason=f"doc_tables_failed:{type(e).__name__}")
    try:
        with _timed(timings, "prelim_documents"):
            stats["prelim_documents"] = _prelim_documents(raw_dir, data_dir / "documents", chroma, corps, names)
        items += stats["prelim_documents"].pop("items", [])
    except Exception as e:
        log.exception("읽지 못한 잠정실적 글 적재 실패")
        stats["prelim_documents"] = {"error": type(e).__name__}
    stats["failedSteps"] = [k for k in ("documents", "dart_documents", "repair", "prelim_documents")
                            if isinstance(stats.get(k), dict) and "error" in stats[k]]
    stats["embed"] = f"{model}@{ir_documents.revision_of(model)}"
    stats["embedRoute"] = embed_route_report()
    log.info("임베딩 장치: %s", stats["embedRoute"])
    stats["documentList"] = items


def _tally(stats: dict, raw_dir: Path) -> dict:
    items = [json.loads(p.read_text(encoding="utf-8")) for kind in repair.KINDS
             for p in (raw_dir / repair.STORE / kind).glob("*.json")]
    docs = [stats.get(k) or {} for k in ("documents", "dart_documents")]
    reports = stats.get("statements") or {}
    stats["rawOnly"] = (sum(d.get("raw_only", 0) for d in docs) + sum(i["status"] == "raw_only" for i in items)
                        + reports.get("no_source", 0))
    stats["parsePending"] = (sum(d.get("parse_pending", 0) for d in docs) + sum(i["status"] == "llm_pending" for i in items)
                             + reports.get("waiting_encoder", 0) + reports.get("waiting_load", 0))
    return stats


def _prelim(out, raw_dir: Path, corps: list[str]) -> dict:
    import duckdb
    con = duckdb.connect(str(out))
    try:
        con.execute("BEGIN")
        result = prelim.load_into(con, raw_dir, corps)
        con.execute("COMMIT")
        log.info("잠정실적 적재: %s", result)
        return result
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def _summarizer():
    settings = ir_documents.llm_settings()
    return summaries.Summarizer(settings) if settings else None


def _documents(stats: dict, out, raw_dir: Path, data_dir: Path, chroma: str, corps: list[str], again: bool = False,
               names: dict[str, str] | None = None) -> None:
    steps = (("documents", ir_documents.load, ir_documents.ir_corps(raw_dir, corps), {"use_vision": not again, "names": names}),
             ("dart_documents", dart_documents.load, corps,
              {"statements_db": out, "summarizer": _summarizer(), "names": names}))
    for name, step, codes, more in steps:
        try:
            stats[name] = step(raw_dir, data_dir / "documents", chroma, codes, log=log.info, **more)
            log.info("%s 적재: %s", name, stats[name])
        except Exception as e:
            log.exception("%s 적재 실패", name)
            stats[name] = {"error": type(e).__name__, "items": (stats.get(name) or {}).get("items", [])}


def _prelim_documents(raw_dir: Path, docs_dir: Path, chroma: str, corps: list[str], names: dict[str, str] | None = None) -> dict:
    collection = ir_documents._collection(chroma)
    model = ir_documents._env(ir_documents.MODEL_ENV)
    done = {"documents": 0, "chunks": 0, "reused": 0, "reloaded": 0, "items": []}
    for doc in repair.prelim_documents(raw_dir):
        if doc["source"]["corp_code"] in corps:
            try:
                doc["units"], doc["chunks"], doc["figures"] = ir_documents.chunks(doc["document_key"], doc)
                ir_documents.store(collection, doc, model, done, docs_dir, names)
            except Exception as e:
                log.exception("잠정실적 글 적재 실패: %s", doc["document_key"])
                done.setdefault("failed_docs", []).append(f"{doc['document_key']}:{type(e).__name__}")
                done["items"].append(ir_documents.document_item(doc, False, f"load_failed:{type(e).__name__}"))
    return done
