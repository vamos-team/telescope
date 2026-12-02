"""정기공시(사업·반기·분기보고서) 원문 글을 캔버스용 JSON과 ChromaDB 조각으로 적재한다. 명세: docs/ai/document-loading.md"""
from __future__ import annotations

import argparse
import json
import re
import tempfile
import zipfile
from datetime import timedelta
from pathlib import Path

from loaders import repair
from loaders.ir_documents import (COMPANIES, MODEL_ENV, ROOT, _collection, _env, _sha256, _write, changed,
                                  chunks, document_item, store)
from parsers.encoder import ENCODER_VERSION, encode_or_fallback

SOURCE = "dart_document"
RULE_VERSION = "dart-2"
_QUARTER = {"03": 1, "06": 2, "09": 3, "12": 4}
_STATEMENT_GROUP = re.compile(r"\{XBRL\}(BS|IS|EF|CF)(?:_([CS]))?(\d?)$")
_NOTE_GROUP = re.compile(r"\{XBRL\}NT_[CS]_([A-Z]\d{6}[a-z]?)$")
_GROUP_KIND = {("BS", ""): "BS", ("IS", "2"): "IS", ("IS", "3"): "CIS", ("EF", ""): "SCE", ("CF", ""): "CF"}
_ROLE = re.compile(r"role-([A-Z]\d{6}[a-z]?)$")
_BLANK = {"", "-", "－", "―", "–", "—"}
_TABLE_ID = re.compile(r"D\d{6}")
_SERVED = re.compile(r"D[2-5]\d{4}[05]")
_STATEMENT_KO = {"2": "재무상태표", "3": "손익계산서", "4": "포괄손익계산서", "5": "현금흐름표"}
_SCOPE_AXIS = "ifrs-full_ConsolidatedAndSeparateFinancialStatementsAxis"
_CONSOLIDATED = "ifrs-full_ConsolidatedMember"
_SEPARATE = "ifrs-full_SeparateMember"
_STRUCTURAL = ("Table", "Axis", "Domain", "Member", "LineItems")


def load(raw_dir=ROOT / "data/raw", out_dir=ROOT / "data/documents", chroma=None, corp_codes=tuple(COMPANIES),
         model: str | None = None, log=print, statements_db=None) -> dict:
    model = model or _env(MODEL_ENV)
    if not model:
        raise RuntimeError(f"{MODEL_ENV}가 없습니다")
    collection = _collection(chroma or str(ROOT / "data/chroma"))
    done = {"documents": 0, "chunks": 0, "reused": 0, "reloaded": 0, "table_pointers": 0, "table_links": 0, "failed_docs": []}
    con = _open(statements_db)
    try:
        for corp in corp_codes:
            for meta, valid_to in _versions(Path(raw_dir) / SOURCE / corp):
                try:
                    have = known(con, meta["rcept_no"]) if con else None
                    doc = _document(Path(raw_dir) / SOURCE / corp, meta, valid_to, Path(out_dir) / "dart" / corp, have)
                    store(collection, doc, model, done, out_dir)
                    done["table_pointers"] += len(doc["table_pointers"])
                    done["table_links"] += len(doc["table_links"])
                    log(f"{doc['document_key']}: 조각 {len(doc['chunks'])}개, 공시 표로 바꾼 표 {len(doc['table_pointers'])}개, "
                        f"남기고 이은 표 {len(doc['table_links'])}개")
                except Exception as e:
                    done["failed_docs"].append(f"{corp}:{meta['rcept_no']}:{type(e).__name__}")
                    done.setdefault("items", []).append(document_item(
                        {"document_key": f"dart:{meta['rcept_no']}",
                         "source": {"corp_code": corp, "doc_type": "DART", "report_nm": meta.get("report_nm"),
                                    "file": f"{SOURCE}/{corp}/{meta['rcept_no']}_{meta['report_code']}.zip"}},
                        False, f"load_failed:{type(e).__name__}"))
                    log(f"{corp} {meta['rcept_no']}: 적재 실패({type(e).__name__}) — 다음 문서로 넘어감")
    finally:
        if con:
            con.close()
    return done


def _open(statements_db):
    if not statements_db:
        return None
    import duckdb
    return duckdb.connect(str(statements_db), read_only=True)


def known(con, rcept_no: str) -> dict:
    q = lambda sql: con.execute(sql, [rcept_no]).fetchall()
    statements = q("SELECT role_code, kind, scope, doc_table_no FROM stmt.statement WHERE rcept_no = ?")
    facts, values = served(con, rcept_no)
    return {"roles": {m.group(1) for (uri,) in q("SELECT role_uri FROM main.role WHERE rcept_no = ?")
                      if (m := _ROLE.search(uri))},
            "statements": {(kind, scope): code for code, kind, scope, _ in statements},
            "doc_tables": {no: code for code, _, _, no in statements if no is not None},
            "facts": facts, "values": values}


def served(con, rcept_no: str) -> tuple[dict[str, set], dict[str, set]]:
    q = lambda sql, *args: con.execute(sql, [*args]).fetchall()
    roles = {m.group(1): uri for (uri,) in q("SELECT role_uri FROM main.role WHERE rcept_no = ?", rcept_no)
             if (m := _ROLE.search(uri)) and _SERVED.fullmatch(m.group(1))}
    if not roles:
        return {}, {}
    rows: dict[str, set] = {}
    for uri, parent, child, label in q("""SELECT role_uri, parent, child, preferred_label FROM main.presentation
                                          WHERE rcept_no = ?""", rcept_no):
        start = (label or "").rsplit("/", 1)[-1].startswith("periodStart")
        rows.setdefault(uri, set()).update({(parent, False), (child, start)})
    plain = """FROM main.fact_numeric n JOIN main.context x USING (rcept_no, context_id)
               LEFT JOIN main.context_dim s ON s.rcept_no = n.rcept_no AND s.context_id = n.context_id AND s.axis = ?
               WHERE n.rcept_no = ? AND n.value IS NOT NULL
                 AND NOT EXISTS (SELECT 1 FROM main.context_dim d WHERE d.rcept_no = n.rcept_no
                                 AND d.context_id = n.context_id AND d.axis <> ?)"""
    by_scope: dict[str, dict[str, dict[tuple, tuple]]] = {}
    for concept, context, ptype, start, end, value, scope in q(f"""
            SELECT n.concept, n.context_id, x.period_type, x.start_date, x.end_date, n.value, coalesce(s.member, ?)
            {plain} ORDER BY n.seq""", _CONSOLIDATED, _SCOPE_AXIS, rcept_no, _SCOPE_AXIS):
        key = (ptype, start if ptype == "duration" else None, end)
        by_scope.setdefault(scope, {}).setdefault(concept, {}).setdefault(key, (context, abs(float(value))))
    shown: dict[tuple, set] = {}
    for uri, ptype, start, end, scope in q(f"""
            SELECT DISTINCT a.role_uri, x.period_type, x.start_date, x.end_date, coalesce(s.member, ?)
            {plain.replace("FROM main.fact_numeric n", "FROM main.fact_annotation a JOIN main.fact_numeric n USING (rcept_no, seq)")}
              AND a.role_uri IS NOT NULL""", _CONSOLIDATED, _SCOPE_AXIS, rcept_no, _SCOPE_AXIS):
        shown.setdefault((uri, scope), set()).add((ptype, start if ptype == "duration" else None, end))
    facts: dict[str, set] = {}
    values: dict[str, set] = {}
    for code, uri in roles.items():
        scope = _SEPARATE if code.endswith("5") else _CONSOLIDATED
        have = by_scope.get(scope, {})
        items = [(c, start) for c, start in rows.get(uri, ()) if not c.endswith(_STRUCTURAL) and c in have]
        periods = shown.get((uri, scope)) or {k for c, _ in items for k in have[c]}
        columns = {k for k in periods if k[0] == "duration"} or periods
        for concept, start in items:
            for col in columns:
                hit = have[concept].get(col)
                if hit is None and col[0] == "duration":
                    hit = have[concept].get(("instant", None, col[1] - timedelta(days=1) if start else col[2]))
                if hit:
                    facts.setdefault(code, set()).add((concept, hit[0]))
                    values.setdefault(code, set()).add(hit[1])
    return facts, values


def pointers(doc: dict, have: dict | None) -> tuple[dict[str, dict], dict[str, str]]:
    replaced, linked = {}, {}
    if not have:
        return replaced, linked
    tables = {t["table_no"]: t for t in doc["tables"]}
    for b in doc["blocks"]:
        t = tables.get(b["table_no"]) if b["kind"] == "table" else None
        role = t and (have["doc_tables"].get(b["table_no"]) or _marked_role(t, have))
        if not role or role not in have["roles"] or not _TABLE_ID.fullmatch(role):
            continue
        table_id = f"{doc['source']['rcept_no']}:{role}"
        if _SERVED.fullmatch(role) and _covered(t, have, role):
            replaced[b["id"]] = {"table_id": table_id,
                                 "title": f"{'별도' if role.endswith('5') else '연결'} {_STATEMENT_KO[role[1]]}"}
        else:
            linked[b["id"]] = table_id
    return replaced, linked


def _marked_role(t: dict, have: dict) -> str | None:
    group = (t.get("marks") or {}).get("group") or ""
    note, statement = _NOTE_GROUP.match(group), _STATEMENT_GROUP.match(group)
    if note:
        return note.group(1) if note.group(1) in have["roles"] else None
    if statement:
        name, scope, digit = statement.groups()
        return have["statements"].get((_GROUP_KIND.get((name, digit)), "separate" if scope == "S" else "consolidated"))
    return None


def _covered(t: dict, have: dict, role: str) -> bool:
    facts, values = have["facts"].get(role, ()), have["values"].get(role, ())
    cells = [c for c in t["cells"] if c["value"] is not None and c["text"].strip() not in _BLANK]
    for c in cells:
        if c.get("context"):
            if (c["code"], c["context"]) not in facts:
                return False
        elif c.get("value_base") is None or abs(float(c["value_base"])) not in values:
            return False
    return bool(cells)


def _versions(folder: Path) -> list[tuple[dict, str | None]]:
    metas = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json"))
             if p.with_suffix(".zip").exists()]
    by_report: dict[tuple, list[dict]] = {}
    for m in metas:
        by_report.setdefault((m["report_code"], m["period"]), []).append(m)
    out = []
    for versions in by_report.values():
        versions.sort(key=lambda m: m["rcept_no"])
        for m, nxt in zip(versions, versions[1:] + [None]):
            out.append((m, _date(nxt["rcept_no"]) if nxt else None))
    return sorted(out, key=lambda x: x[0]["rcept_no"])


def _document(folder: Path, meta: dict, valid_to: str | None, out_dir: Path, have: dict | None = None) -> dict:
    rcept_no, zp = meta["rcept_no"], folder / f"{meta['rcept_no']}_{meta['report_code']}.zip"
    out = out_dir / f"{rcept_no}.json"
    year, month = meta["period"].split(".")
    source = {"doc_type": "DART", "corp_code": meta["corp_code"], "period": f"{year}Q{_QUARTER[month]}",
              "rcept_no": rcept_no, "report_code": meta["report_code"], "report_nm": meta.get("report_nm", ""),
              "published_date": _date(rcept_no), "valid_to": valid_to, "file": f"{SOURCE}/{meta['corp_code']}/{zp.name}"}
    saved = json.loads(out.read_text(encoding="utf-8")) if out.exists() else None
    sha = _sha256(zp)
    same = (bool(saved) and saved["source"]["encoder"] == ENCODER_VERSION and saved["source"]["sha256"] == sha
            and saved["source"].get("rule_version", saved["source"].get("doc_version")) == RULE_VERSION)
    decided = same and saved["source"].get("parse_status") == "llm_pending" and saved["source"].get("repair")
    encoded = False
    if same and not decided:
        doc = {**saved, "source": {**saved["source"], **source}}
    else:
        with zipfile.ZipFile(zp) as z, tempfile.TemporaryDirectory() as tmp:
            z.extract(f"{rcept_no}.xml", tmp)
            path = Path(tmp) / f"{rcept_no}.xml"
            enc, state = (repair.redo(path, saved["source"]) if decided else None) or encode_or_fallback(path)
        doc = {"document_key": f"dart:{rcept_no}", "card": None,
               "source": {**source, "sha256": sha, "encoder": enc["encoder"], "rule_version": RULE_VERSION, "pages": [],
                          "warnings": enc["warnings"], **state},
               "blocks": enc["blocks"], "tables": enc["tables"], "vision": []}
        encoded = True
    doc.pop("parents", None)
    doc["table_pointers"], doc["table_links"] = pointers(doc, have)
    doc["units"], doc["chunks"], doc["figures"] = chunks(doc["document_key"], doc, doc["table_pointers"], doc["table_links"])
    if encoded or changed(saved, doc):
        _write(out, doc)
    return doc


def _date(rcept_no: str) -> str:
    return f"{rcept_no[:4]}-{rcept_no[4:6]}-{rcept_no[6:8]}"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("corp_codes", nargs="*", default=list(COMPANIES))
    ap.add_argument("--raw", default=str(ROOT / "data/raw"))
    ap.add_argument("--out", default=str(ROOT / "data/documents"))
    ap.add_argument("--chroma", default=_env("CHROMA_URL") or str(ROOT / "data/chroma"))
    a = ap.parse_args()
    print(load(a.raw, a.out, a.chroma, a.corp_codes))


if __name__ == "__main__":
    main()
