"""통신 4사 IR 자료를 캔버스용 JSON과 ChromaDB 조각으로 적재한다. 명세: docs/ai/document-loading.md"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from loaders import repair
from parsers.align import MODEL_ENV, _embed, _setting, revision_of
from parsers.encoder import ENCODER_VERSION, apply_vision, encode_or_fallback, vision_tasks
from parsers.markdown import VISION_MARK, _split_text

ROOT = Path(__file__).resolve().parents[3]
COMPANIES = {"00159023": "SKT", "00190321": "KT", "00231363": "LGU+", "00243988": "SKB"}
IR_CORPS = ("00159023", "00190321", "00231363")
COLLECTION = "documents"
CHILD_CHARS = 250
CHUNK_RULE = "chunks-1"
UNITS = "document_units"
TABLE_MARK = "[공시 표 {}]"
DOC_TABLE_MARK = "[원문 표 {}]"
NUMERIC_SHARE = 0.3
_UNIT_ONLY = re.compile(r"^\(?\s*단위\s*[:：]?[^)]*\)?$")
_NOTE_LIKE = re.compile(r"^(\d+\)|\(\d+\)|\*|※|주\s*\d*\)|[①-⑳])")
_CLIENTS: dict = {}
_SKB = re.compile(r"SKB|SK브로드밴드|SK 브로드밴드")
_PERIOD = re.compile(r"(\d{4})Q([1-4])")
_INERT_EF_TYPES = {"legacy", "unknown"}


def ir_corps(raw_dir, corps) -> list[str]:
    return [c for c in corps if c in IR_CORPS or any((Path(raw_dir) / "ir" / c).glob("*.pdf"))]


def load(raw_dir=ROOT / "data/raw", out_dir=ROOT / "data/documents", chroma=None, corp_codes=IR_CORPS,
         model: str | None = None, log=print, use_vision: bool = True, names: dict[str, str] | None = None) -> dict:
    model = model or _env(MODEL_ENV)
    if not model:
        raise RuntimeError(f"{MODEL_ENV}가 없습니다")
    collection = _collection(chroma or str(ROOT / "data/chroma"))
    vision = _vision()
    done = {"documents": 0, "chunks": 0, "reused": 0, "reloaded": 0, "no_date": [], "failed_docs": [],
            "vision": {"done_now": 0, "attempted": 0, "done": 0, "pending": 0, "failed": 0, "api_down": False}}
    for corp in corp_codes:
        for pdf in sorted((Path(raw_dir) / "ir" / corp).glob("*.pdf")):
            try:
                _load_one(pdf, corp, out_dir, collection, vision if use_vision else None, model, done, log, names)
            except Exception as e:
                done["failed_docs"].append(f"{corp}:{pdf.stem}:{type(e).__name__}")
                done.setdefault("items", []).append(document_item(
                    {"document_key": f"ir:{corp}:{pdf.stem}", "source": {"corp_code": corp, "doc_type": "IR", "file": f"ir/{corp}/{pdf.name}"}},
                    False, f"load_failed:{type(e).__name__}"))
                log(f"{corp} {pdf.stem}: 적재 실패({type(e).__name__}) — 다음 문서로 넘어감")
    return done


def _load_one(pdf: Path, corp: str, out_dir, collection, vision, model: str, done: dict, log,
              names: dict[str, str] | None = None) -> None:
    meta = json.loads(pdf.with_suffix(".json").read_text(encoding="utf-8"))
    if not meta.get("published_date"):
        done["no_date"].append(f"{corp}:{pdf.stem}")
        done.setdefault("items", []).append(document_item(
            {"document_key": f"ir:{corp}:{pdf.stem}", "source": {"corp_code": corp, "doc_type": "IR", "file": f"ir/{corp}/{pdf.name}"}},
            False, "no_published_date"))
        log(f"{corp} {pdf.stem}: 발행일이 없어 적재하지 않음")
        return
    path = Path(out_dir) / "ir" / corp / f"{pdf.stem}.json"
    saved = repair.read_json(path)
    doc, reused = _document(pdf, meta, path, names)
    v = apply_vision(pdf, doc["vision"], None if done["vision"]["api_down"] else vision)
    doc.pop("parents", None)
    doc["units"], doc["chunks"], doc["figures"] = chunks(doc["document_key"], doc)
    if not reused or v["attempted"] or changed(saved, doc):
        _write(Path(out_dir) / "ir" / corp / f"{pdf.stem}.json", doc)
    for k in ("done_now", "attempted", "done", "pending", "failed"):
        done["vision"][k] += v[k]
    done["vision"]["api_down"] |= v["api_down"]
    store(collection, doc, model, done, out_dir, names)
    log(f"{doc['document_key']}: 조각 {len(doc['chunks'])}개, VLM 완료 {v['done']} 대기 {v['pending']} 실패 {v['failed']}")


def tally(done: dict, doc: dict) -> None:
    status = doc["source"].get("parse_status") or "parsed"
    tasks = doc.get("vision", [])
    done["raw_only"] = done.get("raw_only", 0) + (status == "raw_only") + sum(t["status"] == "failed" for t in tasks)
    done["parse_pending"] = done.get("parse_pending", 0) + (status == "llm_pending") + sum(t["status"] == "pending" for t in tasks)


def store(collection, doc: dict, model: str, done: dict, docs_dir=None, names: dict[str, str] | None = None) -> dict:
    doc["source"]["embed"] = f"{model}@{revision_of(model)}"
    tally(done, doc)
    dv = doc["doc_version"] = f"{doc['document_key']}@{_fingerprint(doc)}"
    chunks, units = doc["chunks"], doc.get("units") or []
    target = _units_collection(collection)
    have_c = set(collection.get(where={"doc_version": dv}, include=[])["ids"])
    have_u = set(target.get(where={"doc_version": dv}, include=[])["ids"])
    need_c = [c for c in chunks if f"{dv}|{c['id']}" not in have_c]
    need_u = [u for u in units if f"{dv}|{u['unit_id']}" not in have_u]
    if need_u:
        _store_units(target, doc, need_u, model, names)
    if need_c:
        vectors = _embed([c["embed_text"] for c in need_c], model)
        for i in range(0, len(need_c), 1000):
            part = need_c[i:i + 1000]
            collection.add(ids=[f"{dv}|{c['id']}" for c in part], embeddings=vectors[i:i + 1000].tolist(),
                           documents=[c["text"] for c in part], metadatas=[_metadata(doc, c, names) for c in part])
    _refresh(collection, {f"{dv}|{c['id']}": _metadata(doc, c, names) for c in chunks if f"{dv}|{c['id']}" in have_c})
    _refresh(target, {f"{dv}|{u['unit_id']}": _unit_metadata(doc, u, names) for u in units if f"{dv}|{u['unit_id']}" in have_u})
    done["reloaded" if need_c or need_u else "reused"] += 1
    done["documents"] += 1
    done["chunks"] += len(chunks)
    stored_c = len(collection.get(where={"doc_version": dv}, include=[])["ids"])
    stored_u = len(target.get(where={"doc_version": dv}, include=[])["ids"])
    item = document_item(doc, stored_c == len(chunks) and stored_u == len(units), None, _keep_version(doc, docs_dir))
    item.update(storedChunks=stored_c, storedUnits=stored_u)
    if not item["ready"]:
        item["reason"] = "stored_count_mismatch"
    done.setdefault("items", []).append(item)
    return item


def document_item(doc: dict, ready: bool, reason: str | None, doc_json: str | None = None) -> dict:
    src = doc.get("source") or {}
    return {"documentKey": doc["document_key"], "docVersion": doc.get("doc_version"), "corpCode": src.get("corp_code"),
            "docType": src.get("doc_type", "IR"), "title": (doc.get("card") or {}).get("title") or src.get("report_nm") or doc["document_key"],
            "publishedDate": src.get("published_date"), "validTo": src.get("valid_to"), "sourceFile": src.get("file"),
            "sha256": src.get("sha256"), "docJson": doc_json, "parseStatus": src.get("parse_status") or "parsed",
            "ready": ready, "reason": reason, "chunks": len(doc.get("chunks") or []), "units": len(doc.get("units") or []),
            "storedChunks": 0, "storedUnits": 0}


def _keep_version(doc: dict, docs_dir) -> str | None:
    if docs_dir is None:
        return None
    rel = f"versions/{doc['doc_version'].replace(':', '_')}.json"
    out = Path(docs_dir) / rel
    if not out.exists():
        _write(out, doc)
    return rel


def _collection(target: str):
    import chromadb
    if target.startswith("http"):
        host, _, port = target.split("://", 1)[1].partition(":")
        client = chromadb.HttpClient(host=host, port=int(port or 8000))
    else:
        client = chromadb.PersistentClient(path=target)
    collection = client.get_or_create_collection(COLLECTION, embedding_function=None,
                                                 configuration={"hnsw": {"space": "cosine"}})
    _reject_stored_embedding_function(collection)
    _CLIENTS[id(collection)] = client
    return collection


def _reject_stored_embedding_function(collection) -> None:
    """chromadb 클라이언트는 add 때 컬렉션에 저장된 임베딩 함수를 만든다. 우리는 쓰지 않으니 있으면 쓰기 전에 멈춘다."""
    stored = _stored_embedding_functions([collection.configuration_json, collection.get_model().serialized_schema])
    if stored:
        raise RuntimeError(f"Chroma 컬렉션 {collection.name}에 임베딩 함수 설정이 있어 쓰지 않습니다: {stored}")


def _stored_embedding_functions(node) -> list[str]:
    found = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "embedding_function" and isinstance(value, dict) and (
                    value.get("type") not in _INERT_EF_TYPES or value.get("name")):
                found.append(str(value.get("name") or value.get("type")))
            found += _stored_embedding_functions(value)
    elif isinstance(node, list):
        for value in node:
            found += _stored_embedding_functions(value)
    return found


def _env(name: str) -> str:
    if _setting(name):
        return _setting(name)
    env = ROOT / ".env"
    lines = env.read_text(encoding="utf-8").splitlines() if env.exists() else []
    return next((l.split("=", 1)[1].strip().strip("\"'") for l in lines if l.strip().startswith(name + "=")), "")


def _units_collection(collection):
    units = _CLIENTS[id(collection)].get_or_create_collection(UNITS, embedding_function=None,
                                                             configuration={"hnsw": {"space": "cosine"}})
    _reject_stored_embedding_function(units)
    return units


def _store_units(target, doc: dict, units: list[dict], model: str, names: dict[str, str] | None = None) -> None:
    dv = doc["doc_version"]
    vectors = _embed([u["title"] for u in units], model)
    target.add(ids=[f"{dv}|{u['unit_id']}" for u in units], embeddings=vectors.tolist(), documents=[u["text"] for u in units],
               metadatas=[_unit_metadata(doc, u, names) for u in units])


def _unit_metadata(doc: dict, u: dict, names: dict[str, str] | None = None) -> dict:
    meta = _metadata(doc, {"page": None, "section": "", "unit_id": "", "unit_title": "", "block_ids": [], "kind": "unit", "text": ""},
                     names)
    return {**meta, "unit_id": u["unit_id"], "unit_title": u["title"], "section": u["title"], "page": u["page"] or 0,
            "block_ids": ",".join(u["block_ids"]), "figure_ids": ",".join(u["figure_ids"]),
            "table_ids": ",".join(u.get("table_ids") or []), "text_hash": text_hash(u["text"])}


def _refresh(target, want: dict[str, dict]) -> None:
    ids = list(want)
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        got = target.get(ids=part, include=["metadatas"])
        stale = [k for k, m in zip(got["ids"], got["metadatas"]) if m != want[k]]
        if stale:
            target.update(ids=stale, metadatas=[want[k] for k in stale])


def _fingerprint(doc: dict) -> str:
    import hashlib
    src = doc["source"]
    tables = doc_tables(doc, doc.get("table_pointers"), doc.get("table_links")) if doc.get("blocks") else []
    body = json.dumps({"sha256": src.get("sha256"), "encoder": src.get("encoder"), "chunk_rule": CHUNK_RULE,
                       "embed": src.get("embed"), "parse": [src.get("parse_status"), src.get("parse_note")],
                       "chunks": [[c["id"], c["text"], c["embed_text"], c.get("parse_status"), c.get("table_ids") or []]
                                  for c in doc.get("chunks") or []],
                       "units": [[u["unit_id"], u["title"], u["text"], u.get("table_ids") or []] for u in doc.get("units") or []],
                       "figures": [[f["id"], f["value"], f.get("label"), f.get("column")] for f in doc.get("figures") or []],
                       "tables": [[t["table_id"], t["origin"], t["parse_status"], t["xbrl_table_id"], t["rows"],
                                   [[c.get("r"), c.get("c"), c.get("value")] for c in t["cells"]]] for t in tables]},
                      ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]


def changed(saved: dict | None, doc: dict) -> bool:
    if saved is None:
        return True
    dates = lambda d: (d["source"].get("published_date"), d["source"].get("valid_to"))
    company = lambda d: (d.get("card") or {}).get("company")
    return dates(saved) != dates(doc) or company(saved) != company(doc) or _fingerprint(saved) != _fingerprint(doc)


def _vision():
    """LLM_PROVIDER의 공급자로 VLM 처리기를 만든다(#983). 키가 없으면 None."""
    from vision import from_env
    return from_env(_env)


def llm_settings():
    """적재 배치의 LLM 설정(공급자·키·모델). 환경변수 다음 저장소 루트 .env를 읽는다. 키가 없으면 None."""
    from vision.llm import settings
    return settings(_env)


def _document(pdf: Path, meta: dict, out: Path, names: dict[str, str] | None = None) -> tuple[dict, bool]:
    corp, period = meta["corp_code"], meta["fiscal_period"]
    year, quarter = _PERIOD.fullmatch(period).groups()
    key = f"ir:{corp}:{period}"
    card = {"id": key, "kind": "ir", "company": company_name(corp, names, meta.get("short_name") or meta["corp_name"]), "title": f"{meta['corp_name']} {year}년 {quarter}분기 실적발표",
            "publisher": meta["corp_name"], "date": meta["published_date"], "summary": "", "figures": [],
            "url": meta["url"], "tags": [], "uploaded": False}
    from_meta = {"corp_code": corp, "period": period, "published_date": meta["published_date"],
                 "date_source": meta.get("date_source"), "file": f"ir/{corp}/{pdf.name}"}
    old = repair.read_json(out)
    same = bool(old) and old["source"]["encoder"] == ENCODER_VERSION and old["source"]["sha256"] == _sha256(pdf)
    again = repair.redo(pdf, old["source"]) if same else None
    if same and again is None:
        kept = {t["block_id"]: t for t in old.get("vision", [])}
        old["vision"] = [kept.get(t["block_id"], t) for t in vision_tasks(old)]
        old["card"] = card
        old["source"].update(from_meta)
        return old, True
    enc, state = again or encode_or_fallback(pdf)
    doc = {"document_key": key, "card": card,
           "source": {**from_meta, "sha256": enc["sha256"], "encoder": enc["encoder"], "page_count": enc["page_count"],
                      "pages": enc["pages"], "warnings": enc["warnings"], **state},
           "blocks": enc["blocks"], "tables": enc["tables"], "vision": vision_tasks(enc), "units": [], "chunks": [], "figures": []}
    if old and old["source"].get("sha256") == enc["sha256"]:
        kept = {(t["block_id"], t["task"], t["page"], tuple(t["bbox"] or ())): t for t in old.get("vision", []) if t["status"] == "done"}
        doc["vision"] = [kept.get((t["block_id"], t["task"], t["page"], tuple(t["bbox"] or ())), t) for t in doc["vision"]]
    return doc, False


def _write(out: Path, doc: dict) -> None:
    repair.write_json(out, doc)


def _sha256(path: Path) -> str:
    import hashlib
    return hashlib.sha256(path.read_bytes()).hexdigest()


_RANK = {t: i for i, t in enumerate(("parsed", "llm_parsed", "vlm_parsed", "vlm_pending", "llm_pending", "raw_only"))}


def _units(doc: dict, pointers: dict[str, dict] | None = None, links: dict[str, str] | None = None) -> list[dict]:
    units = []
    tasks = {t["block_id"]: t for t in doc.get("vision", [])}
    doc_status = doc["source"].get("parse_status") or "parsed"
    for u in _block_units(doc, pointers, links):
        t = tasks.get(u["block"]["id"])
        status = {"done": "vlm_parsed", "pending": "vlm_pending", "failed": "raw_only"}[t["status"]] if t else (
            doc_status if "fallback" in (u["block"]["flags"] or []) else "parsed")
        own = status == doc_status != "parsed"
        units.append({**u, "status": status,
                      "note": (t or {}).get("note") or (doc["source"].get("parse_note") if own else None),
                      "error": (t or {}).get("error") if t and t["status"] != "done" else (doc["source"].get("parse_error") if own else None)})
    return units


def _block_units(doc: dict, pointers: dict[str, dict] | None = None, links: dict[str, str] | None = None) -> list[dict]:
    tables = {t["table_no"]: t for t in doc["tables"]}
    slides = slide_titles(doc)
    read = {t["block_id"]: t["result"] for t in doc.get("vision", []) if t["status"] == "done"}
    noted = {t["block_id"]: t["note"] for t in doc.get("vision", []) if t["status"] == "failed" and t.get("note")}
    units = []
    for b in doc["blocks"]:
        flags = b["flags"] or []
        if pointers and b["id"] in pointers:
            p = pointers[b["id"]]
            text = f"{TABLE_MARK.format(p['table_id'])} {p['title']}".strip()
            units.append({"block": b, "lines": [text], "raw": [text], "kind": "text", "table_ids": [p["table_id"]]})
        elif b["id"] in read and (b["kind"] != "table" or read[b["id"]]["tables"]):
            units += _vision_units(doc, b, read[b["id"]], slides.get(b["page"]))
        elif b["id"] in noted and not b["text"].strip() and b["kind"] != "table":
            text = f"[LLM 주석] {noted[b['id']]}"
            units.append({"block": b, "lines": [text], "raw": [text], "kind": "text"})
        elif ("needs_vision" in flags or "empty_page" in flags or "decor_page" in flags) and "fallback" not in flags:
            continue
        elif b["kind"] == "table" and b["table_no"] in tables:
            if b["id"] in read:
                units += _vision_units(doc, b, read[b["id"]], slides.get(b["page"]))
            t, tid = tables[b["table_no"]], doc_table_id(doc["document_key"], b["table_no"])
            ids = [tid, *([links[b["id"]]] if links and b["id"] in links else [])]
            rows = _rows(t["rows"])
            if rows and numeric_table(t):
                text = f"{DOC_TABLE_MARK.format(tid)} {table_title(t, b, slides.get(b['page']))}".strip()
                units.append({"block": b, "lines": [text], "raw": [text], "kind": "text", "table_ids": ids})
            elif rows:
                units.append({"block": b, "lines": rows, "raw": rows, "kind": "table", "table_ids": ids})
        elif b["text"].strip():
            prefix = "[차트 안 글자] " if "chart" in flags or "picture_text" in flags else ""
            shown, raw = prefix + b["display_text"], prefix + b["text"]
            lines = _split_text(shown, CHILD_CHARS) if len(shown) > CHILD_CHARS else [shown]
            units.append({"block": b, "lines": lines, "raw": _align(lines, raw), "kind": "text"})
    return units


def _table_ids(group) -> list[str]:
    return list(dict.fromkeys(t for u, _ in group for t in u.get("table_ids") or []))


def doc_table_id(key: str, table_no: int) -> str:
    return f"{key}#t{table_no}"


def vlm_table_id(key: str, block_id: str, n: int) -> str:
    return f"{key}#v{block_id}-{n}"


def numeric_table(table: dict) -> bool:
    filled = sum(1 for r in table["rows"] for c in r if c and str(c).strip() and str(c).strip() not in ("-", "－"))
    numbers = sum(1 for c in table["cells"] if c.get("value") is not None)
    return filled > 0 and numbers / filled >= NUMERIC_SHARE


def slide_titles(doc: dict) -> dict:
    if not doc["source"].get("pages"):
        return {}
    out = {}
    for b in doc["blocks"]:
        if b["kind"] == "heading" and b["page"] not in out and _clean(b["display_text"]):
            out[b["page"]] = _clean(b["display_text"])
    return out


def table_title(table: dict | None, b: dict, slide: str | None = None) -> str:
    caption = _clean((table or {}).get("caption") or "")
    paged = slide is not None or bool(b.get("page"))
    usable = caption and not _UNIT_ONLY.match(caption) and not (paged and _NOTE_LIKE.match(caption))
    if paged:
        base = slide or next((_clean(p) for p in reversed(b.get("section_path") or []) if _clean(p) and not _NOTE_LIKE.match(_clean(p))), "")
        return f"{base} · {caption[:60]}" if usable and caption != base else base
    if usable:
        return caption
    path = [_clean(p) for p in (b.get("section_path") or []) if _clean(p)]
    return path[-1] if path else caption


def doc_tables(doc: dict, pointers: dict | None = None, links: dict | None = None) -> list[dict]:
    src, key = doc["source"], doc["document_key"]
    tables = {t["table_no"]: t for t in doc["tables"]}
    read = {t["block_id"]: t["result"] for t in doc.get("vision", []) if t["status"] == "done"}
    slides = slide_titles(doc)
    base = {"document_key": key, "doc_type": src.get("doc_type", "IR"), "corp_code": src["corp_code"], "encoder": src.get("encoder"),
            "rcept_no": src.get("rcept_no") or None, "period": src["period"], "published_date": src["published_date"],
            "valid_to": src.get("valid_to"), "parse_status": src.get("parse_status") or "parsed"}
    out = []
    for b in doc["blocks"]:
        if b["id"] in (pointers or {}):
            continue
        if b["id"] in read and (b["kind"] != "table" or read[b["id"]]["tables"]):
            for n, grid in enumerate(read[b["id"]]["tables"], 1):
                if _rows(grid):
                    out.append({**base, "table_id": vlm_table_id(key, b["id"], n), "block_id": b["id"], "table_no": None,
                                "page": b["page"], "section_path": b["section_path"] or [], "title": slides.get(b["page"]) or "", "unit": None,
                                "origin": "vlm", "xbrl_table_id": None, "rows": grid, "cells": []})
        elif b["kind"] == "table" and b["table_no"] in tables and _rows(tables[b["table_no"]]["rows"]):
            t, bad = tables[b["table_no"]], "column_misaligned" in (b["flags"] or [])
            out.append({**base, **({"parse_status": "column_misaligned"} if bad else {}),
                        "table_id": doc_table_id(key, b["table_no"]), "block_id": b["id"], "table_no": b["table_no"],
                        "page": b["page"], "section_path": b["section_path"] or [], "title": table_title(t, b, slides.get(b["page"])),
                        "unit": t.get("unit") or None, "origin": "code", "xbrl_table_id": (links or {}).get(b["id"]),
                        "rows": t["rows"], "cells": [] if bad else t["cells"]})
    return out


def _align(pieces: list[str], raw: str) -> list[str]:
    if len(pieces) == 1:
        return [raw]
    out, at = [], 0
    for piece in pieces:
        need, start = len(re.sub(r"\s", "", piece)), at
        while need and at < len(raw):
            need -= not raw[at].isspace()
            at += 1
        out.append(raw[start:at].strip())
    return out


def _rows(grid: list[list[str]]) -> list[str]:
    rows = [" | ".join(c.strip() for c in r if c and str(c).strip()) for r in grid]
    return [r for r in rows if r]


def _vision_units(doc: dict, b: dict, res: dict, slide: str | None = None) -> list[dict]:
    units = [{"block": b, "lines": [f"{VISION_MARK} {t}"], "raw": [f"{VISION_MARK} {t}"], "kind": "text", "vlm": True}
             for t in res["paragraphs"] if t.strip()]
    for n, grid in enumerate(res["tables"], 1):
        rows = _rows(grid)
        if rows:
            tid = vlm_table_id(doc["document_key"], b["id"], n)
            text = f"{VISION_MARK} {DOC_TABLE_MARK.format(tid)} {slide or ''} {rows[0][:60]}".replace("  ", " ")
            units.append({"block": b, "lines": [text], "raw": [text], "kind": "text", "vlm": True, "table_ids": [tid]})
    if res["description"].strip():
        text = f"{VISION_MARK} [그림 설명] {res['description'].strip()}"
        units.append({"block": b, "lines": [text], "raw": [text], "kind": "text", "vlm": True})
    return units


def chunks(key: str, doc: dict, pointers: dict[str, dict] | None = None,
           links: dict[str, str] | None = None) -> tuple[list[dict], list[dict], list[dict]]:
    units, chunks = [], []
    groups: dict = {}
    by_page = bool(doc["source"].get("pages"))
    for u in _units(doc, pointers, links):
        groups.setdefault((u["block"]["page"] or 0) if by_page else _section_key(u["block"]), []).append(u)
    figures = _figures(doc, pointers)
    by_block: dict[str, list[str]] = {}
    for f in figures:
        by_block.setdefault(f["block_id"], []).append(f["id"])
    for n, (where, members) in enumerate(groups.items(), 1):
        if not by_page and all(u["block"]["kind"] == "heading" for u in members):
            continue
        if by_page:
            uid = f"{key}#p{where}"
            title = next((_clean(u["block"]["display_text"]) for u in members if u["block"]["kind"] == "heading"), f"{where}쪽")
        else:
            uid, title = f"{key}#s{n}", " > ".join(where) or "표지"
        block_ids = _ids([(u, 0) for u in members])
        unit = {"unit_id": uid, "title": title, "page": where if by_page else None,
                "section_path": [] if by_page else list(where), "block_ids": block_ids,
                "figure_ids": [f for b in block_ids for f in by_block.get(b, [])],
                "table_ids": _table_ids([(u, 0) for u in members]),
                "text": "\n".join(_clean(l) for u in members for l in u["lines"])}
        units.append(unit)
        for segment in _segments(members):
            for part in _pack([(u, i) for u in segment for i in range(len(u["lines"]))], CHILD_CHARS):
                for text, raw in _texts(part):
                    status = max((u["status"] for u, _ in part), key=_RANK.get)
                    ids = _ids(part)
                    chunks.append({"id": f"{uid}:{len(chunks) + 1}", "unit_id": uid, "unit_title": title,
                                   "page": unit["page"], "section": title, "block_ids": ids,
                                   "figure_ids": [f for b in ids for f in by_block.get(b, [])],
                                   "table_ids": _table_ids(part),
                                   "kind": "table" if all(u["kind"] == "table" for u, _ in part) else "text",
                                   "vlm": any(u.get("vlm") for u, _ in part), "parse_status": status,
                                   "parse_note": next((u["note"] for u, _ in part if u.get("note")), None),
                                   "parse_error": next((u["error"] for u, _ in part if u.get("error")), None),
                                   "text": _clean(text), "embed_text": _clean(raw)})
    return units, chunks, figures


def _clean(text: str) -> str:
    return re.sub(r"[ \t]*&cr;[ \t]*", " ", text or "").strip()


def _section_key(b: dict) -> tuple:
    path = [_clean(p) for p in (b["section_path"] or [])]
    if b["kind"] == "heading" and len(path) < 2:
        path.append(_clean(b["text"]))
    return tuple(path[:2])


def _segments(members: list[dict]) -> list[list[dict]]:
    out, cur = [], []
    for u in members:
        heading = u["block"]["kind"] == "heading" and any(x["block"]["kind"] != "heading" for x in cur)
        if cur and (heading or (u["kind"] == "table") != (cur[-1]["kind"] == "table")
                    or (cur[-1]["kind"] == "table" and u["block"]["id"] != cur[-1]["block"]["id"])):
            out.append(cur)
            cur = []
        cur.append(u)
    return out + [cur] if cur else out


def _figures(doc: dict, pointers: dict[str, dict] | None = None) -> list[dict]:
    tables = {t["table_no"]: t for t in doc["tables"]}
    done = {t["block_id"] for t in doc.get("vision", []) if t["status"] == "done"}
    out, n = [], 0
    for b in doc["blocks"]:
        if b["kind"] != "table" or b["table_no"] not in tables or b["id"] in done or "column_misaligned" in (b["flags"] or []):
            continue
        for c in tables[b["table_no"]]["cells"]:
            if c.get("value") is None:
                continue
            n += 1
            if b["id"] in (pointers or {}):
                continue
            label = _clean(" > ".join(c.get("row_path") or [c.get("row_label") or ""]))
            out.append({"id": f"f{n}", "block_id": b["id"], "label": label[:80],
                        "column": _clean(" > ".join(c.get("col_path") or []))[:60], "value": c.get("text"),
                        "unit": c.get("unit") or tables[b["table_no"]].get("unit"), "period": c.get("period")})
    return out


def _line(x) -> str:
    u, i = x
    return u["lines"][i]


def _ids(group) -> list[str]:
    return list(dict.fromkeys(u["block"]["id"] for u, _ in group))


def _pack(items: list, limit: int) -> list[list]:
    groups, cur, size = [], [], 0
    for x in items:
        n = len(_line(x)) + 1
        if cur and size + n > limit:
            groups.append(cur)
            cur, size = [], 0
        if not cur:
            size = _head_size(x)
        cur.append(x)
        size += n
    return groups + [cur] if cur else groups


def _head_size(x) -> int:
    u, i = x
    return len(u["lines"][0]) + 1 if u["kind"] == "table" and i > 0 else 0


def _texts(part: list) -> list[tuple[str, str]]:
    u0, i0 = part[0]
    head = [(u0, 0)] if u0["kind"] == "table" and i0 > 0 else []
    text = "\n".join(_line(x) for x in head + part)
    raw = "\n".join(u["raw"][i] for u, i in head + part)
    if len(text) <= CHILD_CHARS or u0["kind"] == "table":
        return [(text, raw)]
    pieces = _split_text(text, CHILD_CHARS)
    return list(zip(pieces, _align(pieces, raw)))


def company_name(corp: str, names: dict[str, str] | None = None, fallback: str | None = None) -> str:
    name = COMPANIES.get(corp) or (names or {}).get(corp) or fallback
    if not name:
        raise ValueError(f"회사 이름을 모름: {corp}")
    return name


def _metadata(doc: dict, c: dict, names: dict[str, str] | None = None) -> dict:
    src = doc["source"]
    day = lambda d: int(d.replace("-", ""))
    return {"document_key": doc["document_key"], "doc_type": src.get("doc_type", "IR"), "corp_code": src["corp_code"],
            "company": company_name(src["corp_code"], names, (doc.get("card") or {}).get("company")), "period": src["period"], "rcept_no": src.get("rcept_no", ""),
            "report_code": src.get("report_code", ""), "published_date": day(src["published_date"]),
            "valid_to": day(src.get("valid_to") or "9999-12-31"), "page": c["page"] or 0, "section": c["section"],
            "unit_id": c["unit_id"], "unit_title": c["unit_title"], "figure_ids": ",".join(c.get("figure_ids") or []),
            "table_ids": ",".join(c.get("table_ids") or []),
            "block_ids": ",".join(c["block_ids"]), "kind": c["kind"], "vlm": c.get("vlm", False),
            "parse_status": c.get("parse_status", "parsed"), "parse_note": c.get("parse_note") or "",
            "parse_error": c.get("parse_error") or "", "about_skb": bool(_SKB.search(c["text"] + c["section"])),
            "source_file": src["file"], "sha256": src["sha256"], "encoder": src["encoder"], "embed": src.get("embed") or "",
            "text_hash": text_hash(c.get("embed_text", c.get("text"))), "doc_version": doc["doc_version"]}


def text_hash(text: str) -> str:
    import hashlib
    return hashlib.sha256(re.sub(r"\s+", " ", text or "").strip().encode("utf-8")).hexdigest()[:16]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("corp_codes", nargs="*", default=list(IR_CORPS))
    ap.add_argument("--raw", default=str(ROOT / "data/raw"))
    ap.add_argument("--out", default=str(ROOT / "data/documents"))
    ap.add_argument("--chroma", default=_env("CHROMA_URL") or str(ROOT / "data/chroma"))
    a = ap.parse_args()
    print(load(a.raw, a.out, a.chroma, a.corp_codes))


if __name__ == "__main__":
    main()
