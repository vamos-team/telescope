"""재무제표 적재 — 기존 테이블과 재무제표 층을 한 DuckDB 파일로 만든다. 명세: docs/ai/statement-loading.md

    python -m loaders.statements <새 DuckDB 경로> <고유번호>... [--raw-dir 폴더] [--no-embed] [--supplement-xml]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from loaders import repair
from parsers import PARSER_VERSION

from . import amend, checks, continuity, from_doc, name_vectors, pdf, schema, signs, taxonomy as tx
from .from_xbrl import extract, read
from .main_tables import doc_as_xbrl, filed_on, put_filing, role_info
from .plan import PERIOD_FROM, PERIOD_TO, RAW_DIR, plan

LOADER_VERSION = f"statements-0.2/{PARSER_VERSION}"
logger = logging.getLogger(__name__)


@dataclass
class _Run:
    con: Any
    std_ko: dict
    embed: bool
    supplement_xml: bool
    expected: dict = field(default_factory=dict)
    expected_main: dict = field(default_factory=dict)
    doc_stats: Counter = field(default_factory=Counter)
    main_stats: Counter = field(default_factory=Counter)
    raw_dir: Path | None = None


def load(out: str | Path, corp_codes: list[str], raw_dir: Path = RAW_DIR, embed: bool = True,
         supplement_xml: bool = False, log=print,
         period_from: str = PERIOD_FROM, period_to: str = PERIOD_TO) -> dict:
    import duckdb
    started = time.time()
    raw_dir = Path(raw_dir)
    taxonomy = tx.concepts()
    out = Path(out)
    tmp = out.with_name(out.name + ".tmp")
    tmp.unlink(missing_ok=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(tmp))
    try:
        result, problems = _build(con, corp_codes, raw_dir, taxonomy, embed, supplement_xml, log, period_from, period_to)
    finally:
        con.close()
    if problems:
        raise RuntimeError("검증 실패 — 기존 파일은 그대로 둔다:\n" + "\n".join(problems[:20]))
    os.replace(tmp, out)
    return {"path": str(out), **result, "seconds": round(time.time() - started, 1)}


def load_zips(out: str | Path, zips: list[Path], corp_codes: list[str] | None = None) -> dict:
    zips = [Path(z).resolve() for z in zips]
    roots = {z.parents[2] for z in zips if z.parent.parent.name == "dart_xbrl"}
    if len(roots) != 1 or any(z.parent.parent.name != "dart_xbrl" for z in zips):
        raise RuntimeError("적재할 XBRL zip이 수집기가 둔 자리(<원본 폴더>/dart_xbrl/<고유번호>/)에 없습니다 — 기존 파일은 그대로 둔다. "
                           f"받은 파일 {len(zips)}개: {[z.name for z in zips[:5]]}")
    missing = sorted(tx.versions_in(zips) - set(tx.concepts_file()["versions"]))
    if missing:
        logger.warning("저장소에 없는 택소노미 판을 쓰는 공시가 있음: %s — python -m loaders.statements.taxonomy concepts로 올리세요",
                       missing)
    stats = load(out, sorted(set(corp_codes or ()) | {z.parent.name for z in zips}), raw_dir=roots.pop(),
                 log=lambda *_: None, period_from="0000.00", period_to="9999.99")
    return {**stats, "filings": stats["main"]["filings"], "replaced": stats["main"].get("replaced", 0),
            "skipped_private": stats["main"].get("skipped_private", 0), "taxonomy_missing": missing}


def _build(con, corp_codes, raw_dir, taxonomy, embed, supplement_xml, log, period_from, period_to) -> tuple[dict, list[str]]:
    from loaders import xbrl
    con.execute(xbrl.SCHEMA)
    schema.create(con)
    std_ko = {k: v["labels"]["ko"] for k, v in taxonomy.items() if v["labels"].get("ko")}
    run = _Run(con, std_ko, embed, supplement_xml, raw_dir=Path(raw_dir))
    by_route: Counter = Counter()
    for corp in corp_codes:
        reports = plan(corp, raw_dir, period_from, period_to)
        state = {_key(r): {**r, "source_rcept_no": None, "status": "", "note": "", "supplement": ""} for r in reports}
        loaded = _load_xbrl(run, reports, state)
        _load_documents(run, corp, reports, state, loaded)
        _supplement(run, corp, reports, state)
        _record_amendments(run, corp, reports, state)
        schema.insert(con, "report", list(state.values()))
        routes = Counter(f"{s['route']}:{s['status']}" for s in state.values())
        by_route.update(routes)
        log(f"{corp}: 보고서 {len(reports)}건 {dict(routes)}")
    if not run.expected_main:
        raise RuntimeError(f"적재할 공시가 없습니다 — 기존 파일은 그대로 둔다. 회사 {corp_codes}, 원본 폴더 {raw_dir}")
    result = _annotate(run, taxonomy)
    problems = xbrl._validate(con, run.expected_main) + checks.validate(con, run.expected)
    return {**_summary(run, by_route), **result, "quality": checks.quality(con)}, problems


def _key(report: dict) -> tuple[str, str]:
    return report["report_code"], report["period"]


def _filing(report: dict, rcept_no: str, path, source: str, base: str = "", amends: str | None = None) -> dict:
    return {"rcept_no": rcept_no, "corp_code": report["corp_code"], "report_code": report["report_code"],
            "period": report["period"], "period_end": report["period_end"], "rcept_date": filed_on(rcept_no),
            "source": source, "source_file": Path(path).name,
            "source_sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest(), "base_taxonomy": base or None,
            "loaded_at": datetime.now(), "loader_version": LOADER_VERSION, "amends": amends}


def _load_xbrl(run: _Run, reports: list[dict], state: dict) -> list[dict]:
    loaded: list[dict] = []
    for r in reports:
        if r["route"] != "xbrl":
            continue
        group = [(r["xbrl_rcept_no"], r["xbrl_file"])] + [(a["rcept_no"], a["xbrl_file"])
                                                          for a in r["amendments"] if a["xbrl_file"]]
        parsed, notes = _read_group(group)
        _put_latest_in_main(run, r, group, parsed)
        base = _put_statements(run, r, group, parsed, notes, loaded)
        if base is None:
            status = "failed" if len(parsed) < len(group) else "no_statements"
            state[_key(r)].update(status=status, note="; ".join(notes))
        else:
            state[_key(r)].update(rcept_no=base, source_rcept_no=base, status="loaded", note="; ".join(notes))
    return loaded


def _read_group(group: list[tuple[str, str]]) -> tuple[dict[str, dict], list[str]]:
    parsed, notes = {}, []
    for rcept, path in group:
        try:
            parsed[rcept] = read(path)
        except KeyError as e:
            notes.append(f"{rcept}: {e}")
    return parsed, notes


def _put_latest_in_main(run: _Run, report: dict, group: list[tuple[str, str]], parsed: dict[str, dict]) -> None:
    from parsers.xbrl_reader import read_xbrl
    last, path = group[-1]
    x = parsed.get(last) or {**read_xbrl(path), "base_taxonomy": ""}
    replaces = sorted(rcept for rcept, _ in group[:-1])
    run.expected_main[last] = put_filing(run.con, last, x, report, path, replaces, run.std_ko, LOADER_VERSION)
    run.main_stats.update(xbrl=1, replaced=len(replaces), skipped_private=x.get("skipped", 0))


def _put_statements(run: _Run, report: dict, group: list[tuple[str, str]], parsed: dict[str, dict], notes: list[str],
                    loaded: list[dict]) -> str | None:
    base = None
    for rcept, path in group:
        if rcept not in parsed:
            continue
        e = extract(path, rcept, report["report_code"], report["period_end"], x=parsed[rcept])
        if not e["fact"]:
            notes.append(f"{rcept}: XBRL에서 재무제표 묶음을 찾지 못함")
            continue
        schema.insert(run.con, "filing", [_filing(report, rcept, path, "xbrl", e["stats"]["base_taxonomy"], amends=base)])
        schema.put(run.con, e)
        run.expected[rcept] = len(e["fact"])
        if base is None:
            base = rcept
            loaded.append({**report, "rcept_no": rcept, "x": e})
    return base


def _load_documents(run: _Run, corp: str, reports: list[dict], state: dict, loaded: list[dict]) -> None:
    known = from_doc.known_values(loaded)
    for r in reports:
        s = state[_key(r)]
        meta = {"rcept_no": r["doc_rcept_no"] or r["rcept_no"], "corp_code": corp, "report_code": r["report_code"],
                "period_end": r["period_end"]}
        opened = _open_document(r, meta, s)
        if opened is None:
            continue
        res, source, path = opened
        fix = _picked(run, corp, r, res, path)
        d = from_doc.convert(res, meta, from_doc.references(loaded, r["period_end"]), embed=run.embed, source=source,
                             picks=fix and fix["params"]["tables"])
        if not d["fact"]:
            s.update(status="no_statements", note="; ".join(d["warnings"]) or "문서에서 재무제표 표를 찾지 못함")
            if fix:
                repair.reopen_item(run.raw_dir, fix, "no_statements")
            continue
        if fix:
            d["warnings"].append(f"llm_parsed doc_as_xbrl {json.dumps(fix['params']['tables'], ensure_ascii=False)}")
        checked = from_doc.reconcile(d, known)
        wrong = fix and (from_doc.picked_problems(d) or (checked["different"] > checked["same"] and ["같은 회사 XBRL과 값이 맞지 않음"]))
        if wrong:
            s.update(status="no_statements", note="LLM이 고른 표를 재무제표로 확인하지 못함: " + "; ".join(wrong))
            repair.reopen_item(run.raw_dir, fix, "picked_tables_rejected")
            continue
        run.doc_stats.update(d["stats"])
        run.doc_stats.update({f"reconcile_{k}": v for k, v in checked.items()})
        rcept = meta["rcept_no"]
        schema.insert(run.con, "filing", [_filing(r, rcept, path, source)])
        schema.put(run.con, d)
        run.expected[rcept] = len(d["fact"])
        x, repeated = doc_as_xbrl(d, corp, role_info(loaded, r["period_end"]), run.std_ko)
        run.expected_main[rcept] = put_filing(run.con, rcept, x, r, path, [], run.std_ko, LOADER_VERSION)
        run.main_stats.update({source: 1, "doc_same_fact_again": repeated["same"],
                               "doc_same_fact_other_value": repeated["different"]})
        s.update(source_rcept_no=rcept, status="loaded", note="; ".join(d["warnings"]))


def _picked(run: _Run, corp: str, report: dict, res: dict, path) -> dict | None:
    item = repair.record(run.raw_dir, "statement", f"{corp}_{report['report_code']}_{report['period']}")
    if not item or item["status"] != "llm_parsed" or item["converter"] != "doc_as_xbrl":
        return None
    params = item["params"]
    same = (params.get("parser") == PARSER_VERSION and params.get("sha256") == hashlib.sha256(Path(path).read_bytes()).hexdigest()
            and all(0 <= no < len(res["tables"]) for no in params["tables"].values()))
    if not same:
        repair.reopen_item(run.raw_dir, item, "stale_picks")
        return None
    return item


def _open_document(report: dict, meta: dict, s: dict) -> tuple[dict, str, str] | None:
    if report["route"] == "xml":
        return from_doc.open_doc(report["doc_file"]), "xml", report["doc_file"]
    if report["route"] == "pdf":
        res = pdf.to_doc(report["pdf_file"], meta)
        if res is None:
            s.update(status="pdf_encoder_pending", note="PDF 인코더가 붙으면 적재된다")
            return None
        return res, "pdf", report["pdf_file"]
    if report["route"] == "none":
        s.update(status="no_source", note="XBRL·원문 XML·PDF가 모두 없음")
    return None


def _supplement(run: _Run, corp: str, reports: list[dict], state: dict) -> None:
    for r in reports:
        s = state[_key(r)]
        if s["status"] != "loaded" or r["route"] != "xbrl":
            continue
        meta = {"rcept_no": s["source_rcept_no"], "corp_code": corp, "report_code": r["report_code"],
                "period_end": r["period_end"]}
        res = src = None
        if r["has_pdf"] and pdf.available():
            res, src = pdf.to_doc(r["pdf_file"], meta), "pdf"
        elif run.supplement_xml and r["has_xml"]:
            res, src = from_doc.open_doc(r["doc_file"]), "xml"
        if res is None:
            s["supplement"] = "pdf_encoder_pending" if r["has_pdf"] else "no_pdf"
            continue
        rows = pdf.movement_rows(res, meta["rcept_no"], xbrl=[r["xbrl_file"]], source=src)
        schema.insert(run.con, "fact_movement", rows)
        s["supplement"] = f"loaded:{src}" if rows else f"none_found:{src}"


def _record_amendments(run: _Run, corp: str, reports: list[dict], state: dict) -> None:
    for r in reports:
        s = state[_key(r)]
        base = s["source_rcept_no"] or s["rcept_no"]
        has_xbrl = {a["rcept_no"] for a in r["amendments"] if a["xbrl_file"]}
        for rcept in r["filings"]:
            if rcept <= base:
                continue
            note = ("" if rcept in run.expected else "기본 공시가 적재되지 않아 연결만" if s["status"] != "loaded"
                    else "XBRL에서 재무제표를 읽지 못해 연결만" if rcept in has_xbrl else "XBRL이 없어 연결만")
            schema.insert(run.con, "amendment", [{
                "rcept_no": rcept, "amends": base, "corp_code": corp, "report_code": r["report_code"],
                "period": r["period"], "rcept_date": filed_on(rcept), "loaded": rcept in run.expected, "note": note}])
        earlier = [rcept for rcept in r["filings"] if rcept < base]
        if earlier and s["status"] == "loaded":
            s["note"] = "; ".join(filter(None, [
                s["note"], f"앞선 공시 {', '.join(earlier)}에는 읽을 원본이 없어 그 뒤 공시를 기본으로 씀"]))


def _annotate(run: _Run, taxonomy: dict) -> dict:
    from loaders import xbrl
    amended = amend.link(run.con)
    xbrl._fill_labels(run.con)
    if run.embed:
        xbrl._concept_match(run.con, taxonomy)
    candidates = attach_candidates(run.con)
    with schema.use(run.con):
        linked = continuity.annotate(run.con)
        marked = signs.annotate(run.con)
    vectors = name_vectors.build(run.con) if run.embed else None
    return {"amendments": amended, "candidates": candidates, "concepts_linked": linked, "sign_marked": marked,
            "name_vectors": vectors}


def attach_candidates(con) -> dict:
    rows = con.execute(r"""
      WITH c AS (
        SELECT concept, list(label ORDER BY rank, CASE WHEN rank >= 2 THEN score END DESC NULLS LAST, match_type, label)
               AS names FROM (
          SELECT concept, match_label AS label,
                 min(CASE WHEN relation = 'same' THEN 0 WHEN relation = 'narrower' THEN 1
                          WHEN match_type = 'peer_top' THEN 3 ELSE 2 END) AS rank, max(score) AS score, min(match_type) AS match_type
          FROM main.concept_match WHERE match_label <> '' GROUP BY concept, match_label) GROUP BY concept)
      SELECT a.rcept_no, a.seq, a.role_code, a.display_order, a.candidate_names, c.names
      FROM stmt.fact_annotation a JOIN stmt.fact f USING (rcept_no, seq)
      JOIN c ON c.concept = regexp_replace(f.concept, '^doc([0-9]{8})_', 'entity\1_doc_')""").fetchall()
    if rows:
        con.executemany("""UPDATE stmt.fact_annotation SET candidate_names = ?
                           WHERE rcept_no = ? AND seq = ? AND role_code = ? AND display_order = ?""",
                        [(list(dict.fromkeys([*(have or []), *names])), rcept, seq, code, order)
                         for rcept, seq, code, order, have, names in rows])
    return dict(con.execute("SELECT match_type, count(*) FROM main.concept_match GROUP BY ALL ORDER BY ALL").fetchall())


def _summary(run: _Run, by_route: Counter) -> dict:
    q = lambda sql: run.con.execute(sql).fetchall()
    main = {"filings": len(run.expected_main), **{k: int(v) for k, v in sorted(run.main_stats.items())},
            "facts_numeric": q("SELECT count(*) FROM main.fact_numeric")[0][0],
            "facts_text": q("SELECT count(*) FROM main.fact_text")[0][0],
            "filings_with_structure": q("SELECT count(DISTINCT rcept_no) FROM main.presentation")[0][0]}
    return {"reports": q("SELECT count(*) FROM stmt.report")[0][0], "by_route": dict(by_route), "main": main,
            "facts": dict(q("SELECT source, count(*) FROM stmt.fact GROUP BY source")), "doc": dict(run.doc_stats)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out", help="새 DuckDB 경로")
    ap.add_argument("corp_codes", nargs="+", help="OpenDART 고유번호(8자리)")
    ap.add_argument("--raw-dir", type=Path, default=RAW_DIR, help=f"원본 폴더 (기본: {RAW_DIR})")
    ap.add_argument("--no-embed", action="store_true", help="임베딩 모델 없이 (문서 줄은 같은 이름만 붙이고 후보 계정명 단계를 건너뛴다)")
    ap.add_argument("--supplement-xml", action="store_true", help="유형자산 증감표 보충을 DART 원문 XML에서 한다")
    a = ap.parse_args()
    print(json.dumps(load(a.out, a.corp_codes, a.raw_dir, embed=not a.no_embed, supplement_xml=a.supplement_xml),
                     ensure_ascii=False, indent=1, default=str))
