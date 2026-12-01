"""정기공시(사업·반기·분기보고서) 원문 글을 캔버스용 JSON과 ChromaDB 조각으로 적재한다. 명세: docs/ai/document-loading.md"""
from __future__ import annotations

import argparse
import json
import re
import tempfile
import zipfile
from pathlib import Path

from loaders.ir_documents import (COMPANIES, MODEL_ENV, ROOT, _collection, _env, _fingerprint, _sha256, _write,
                                  chunks, store)
from parsers.encoder import ENCODER_VERSION, encode_or_fallback

SOURCE = "dart_document"
_KEEP_III_TABLES = re.compile(r"배당에 관한 사항|증권의 발행|자금조달|기타 재무에 관한 사항|발행실적")
_QUARTER = {"03": 1, "06": 2, "09": 3, "12": 4}


def load(raw_dir=ROOT / "data/raw", out_dir=ROOT / "data/documents", chroma=None, corp_codes=tuple(COMPANIES),
         model: str | None = None, log=print, retry_encode: bool = True) -> dict:
    model = model or _env(MODEL_ENV)
    if not model:
        raise RuntimeError(f"{MODEL_ENV}가 없습니다")
    collection = _collection(chroma or str(ROOT / "data/chroma"))
    done = {"documents": 0, "chunks": 0, "reused": 0, "reloaded": 0, "failed_docs": []}
    for corp in corp_codes:
        for meta, valid_to in _versions(Path(raw_dir) / SOURCE / corp):
            try:
                doc = _document(Path(raw_dir) / SOURCE / corp, meta, valid_to, Path(out_dir) / "dart" / corp, retry_encode)
                store(collection, doc, model, done)
                log(f"{doc['document_key']}: 조각 {len(doc['chunks'])}개")
            except Exception as e:
                done["failed_docs"].append(f"{corp}:{meta['rcept_no']}:{type(e).__name__}")
                log(f"{corp} {meta['rcept_no']}: 적재 실패({type(e).__name__}) — 다음 문서로 넘어감")
    return done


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


def _document(folder: Path, meta: dict, valid_to: str | None, out_dir: Path, retry_encode: bool = True) -> dict:
    rcept_no, zp = meta["rcept_no"], folder / f"{meta['rcept_no']}_{meta['report_code']}.zip"
    out = out_dir / f"{rcept_no}.json"
    year, month = meta["period"].split(".")
    source = {"doc_type": "DART", "corp_code": meta["corp_code"], "period": f"{year}Q{_QUARTER[month]}",
              "rcept_no": rcept_no, "report_code": meta["report_code"], "report_nm": meta.get("report_nm", ""),
              "published_date": _date(rcept_no), "valid_to": valid_to, "file": f"{SOURCE}/{meta['corp_code']}/{zp.name}"}
    saved = json.loads(out.read_text(encoding="utf-8")) if out.exists() else None
    sha = _sha256(zp)
    encoded = False
    if (saved and saved["source"]["encoder"] == ENCODER_VERSION and saved["source"]["sha256"] == sha
            and (saved["source"].get("parse_status") != "llm_pending" or not retry_encode)):
        doc = {**saved, "source": {**saved["source"], **source}}
    else:
        with zipfile.ZipFile(zp) as z, tempfile.TemporaryDirectory() as tmp:
            z.extract(f"{rcept_no}.xml", tmp)
            enc, state = encode_or_fallback(Path(tmp) / f"{rcept_no}.xml", (saved or {}).get("source", {}).get("encode_attempts", 0))
        doc = {"document_key": f"dart:{rcept_no}", "card": None,
               "source": {**source, "sha256": sha, "encoder": enc["encoder"], "pages": [], "warnings": enc["warnings"], **state},
               "blocks": enc["blocks"], "tables": enc["tables"], "vision": []}
        encoded = True
    doc.pop("parents", None)
    doc["units"], doc["chunks"], doc["figures"] = chunks(doc["document_key"], doc, _keep)
    if saved is None or encoded or _fingerprint(saved) != _fingerprint(doc):
        _write(out, doc)
    return doc


def _keep(b: dict) -> bool:
    path = b["section_path"] or []
    if b["kind"] != "table" or not path or not path[0].startswith("III"):
        return True
    return any(_KEEP_III_TABLES.search(p) for p in path[1:2])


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
