"""파싱하지 못한 자료의 대체 루프: 변환기 후보를 LLM이 고르고 코드가 실행·검산한다. 명세: docs/ai/document-loading.md 4.2"""
from __future__ import annotations

import json
import re
from pathlib import Path

from parsers.encoder import API_DOWN, MAX_ATTEMPTS

TAGS = ("parsed", "vlm_parsed", "vlm_pending", "llm_pending", "llm_parsed", "raw_only")
STORE = "_repair"
CONVERTERS = {
    "prelim_form": {"for": "prelim", "code": "loaders.prelim.read",
                    "params": "layout(turn|amount|plain), unit(원·천원·백만원·억원·십억원·조원), labels(지표→행 이름)"},
    "encode": {"for": "document", "code": "parsers.encoder.encode", "params": "없음(Docling PDF, DART XML 파서)"},
    "plain_text": {"for": "document", "code": "parsers.encoder.fallback", "params": "없음(PDF 쪽 글, XML 태그 제거 글)"},
    "vlm_to_table": {"for": "region", "code": "vision.openai_handler TO_TABLE", "params": "영역"},
    "vlm_describe": {"for": "region", "code": "vision.openai_handler DESCRIBE", "params": "영역"},
    "doc_as_xbrl": {"for": "statement", "code": "loaders.statements.from_doc.convert", "params": "#248 stmt.report.status가 관리"},
}
_UNITS = ["원", "천원", "백만원", "억원", "십억원", "조원"]
_METRICS = ["revenue", "op_income", "pretax_income", "net_income", "net_income_controlling"]
_PRELIM_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["converter", "layout", "unit", "labels", "note"],
    "properties": {
        "converter": {"type": "string", "enum": ["prelim_form", "none"]},
        "layout": {"type": "string", "enum": ["turn", "amount", "plain"]},
        "unit": {"type": "string", "enum": _UNITS},
        "labels": {"type": "object", "additionalProperties": False, "required": _METRICS,
                   "properties": {m: {"type": "string"} for m in _METRICS}},
        "note": {"type": "string"}}}
_NOTE_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["note"],
                "properties": {"note": {"type": "string"}}}
_PRELIM_PROMPT = """다음은 DART 영업(잠정)실적 공정공시의 표를 행마다 ' | '로 이은 것이다. 코드 파서가 읽지 못했다.
변환기 prelim_form의 설정을 골라라. 숫자는 네가 읽지 말고 설정만 정한다.
- layout: 지표 행의 값 칸 순서. turn = 당기, 전기, 전기대비 증감률, 흑자적자전환, 전년동기, 전년동기대비 증감률, 흑자적자전환 /
  amount = 당기, 전기, '증감액(증감률)', 전년동기, '증감액(증감률)' / plain = 당기, 전기, 증감률, 전년동기, 증감률
- unit: 표에 적힌 금액 단위
- labels: 지표마다 표에 적힌 행 이름을 그대로(없으면 빈 문자열). revenue=매출액·영업수익, op_income=영업이익,
  pretax_income=법인세비용차감전, net_income=당기순이익, net_income_controlling=지배기업 소유주지분 순이익
- 실적 표가 아니면 converter를 none으로 하고 note에 이유를 적는다.
표:
"""
_NOTE_PROMPT = """다음 자료를 코드와 변환기({tried})로 읽지 못했다(오류: {error}). 무엇이 담긴 자료이고 왜 읽지 못했는지
한국어 1~2문장으로 적어라. 자료에 없는 숫자나 이름은 쓰지 않는다.
자료:
"""


class Llm:
    def __init__(self, api_key: str, model: str | None = None):
        from openai import OpenAI
        from vision.openai_handler import DEFAULT_MODEL
        self.client, self.model = OpenAI(api_key=api_key, timeout=60, max_retries=3), model or DEFAULT_MODEL

    def ask(self, prompt: str, schema: dict, name: str) -> dict:
        resp = self.client.responses.create(model=self.model, store=False, max_output_tokens=2000,
                                            input=[{"role": "user", "content": [{"type": "input_text", "text": prompt}]}],
                                            text={"format": {"type": "json_schema", "name": name, "strict": True,
                                                             "schema": schema}})
        return json.loads(resp.output_text or "{}")


def record(raw_dir, kind: str, item_id: str) -> dict | None:
    path = Path(raw_dir) / STORE / kind / f"{item_id}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def open_item(raw_dir, kind: str, item_id: str, corp_code: str, source: str, error: str) -> dict:
    item = {"kind": kind, "id": item_id, "corp_code": corp_code, "source": source, "status": "llm_pending",
            "attempts": 0, "error": error, "converter": None, "params": None, "note": None}
    _save(raw_dir, item)
    return item


def close_item(raw_dir, item: dict) -> None:
    item.update(status="parsed", error=None)
    _save(raw_dir, item)


def reopen_item(raw_dir, item: dict, error: str) -> dict:
    item.update(status="llm_pending", error=error, converter=None, params=None)
    _save(raw_dir, item)
    return item


def note_text(item: dict) -> str | None:
    if item["status"] == "raw_only" and item.get("note"):
        return f"[LLM 주석] {item['note']}"
    return f"코드로 읽지 못함({item['error']})" if item.get("error") else None


class ApiDown(Exception):
    pass


def _save(raw_dir, item: dict) -> None:
    path = Path(raw_dir) / STORE / item["kind"] / f"{item['id']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.part")
    tmp.write_text(json.dumps(item, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def run(raw_dir, docs_dir, llm: Llm | None, vision, log=print) -> dict:
    stats = {"llm_parsed": 0, "raw_only": 0, "pending": 0, "notes": 0, "api_down": False}
    for path in sorted((Path(raw_dir) / STORE / "prelim").glob("*.json")):
        item = json.loads(path.read_text(encoding="utf-8"))
        if item["status"] != "llm_pending":
            continue
        if llm is None or stats["api_down"]:
            stats["pending"] += 1
            continue
        try:
            try:
                _repair_prelim(Path(raw_dir), item, llm)
            except Exception as e:
                if type(e).__name__ in API_DOWN:
                    raise ApiDown from e
                item["attempts"] += 1
                item["error"] = type(e).__name__
                if item["attempts"] >= MAX_ATTEMPTS:
                    item["note"] = _note(llm, _prelim_text(Path(raw_dir), item), "prelim_form", item["error"])
                    item["status"] = "raw_only"
        except ApiDown:
            stats["api_down"] = True
            stats["pending"] += 1
            continue
        _save(raw_dir, item)
        stats[item["status"]] = stats.get(item["status"], 0) + 1
        log(f"prelim {item['id']}: {item['status']} (시도 {item['attempts']})")
    try:
        if vision is not None and not stats["api_down"]:
            stats["notes"] += _note_failed_regions(Path(raw_dir), Path(docs_dir), vision, log)
        if llm is not None and not stats["api_down"]:
            stats["notes"] += _note_documents(Path(docs_dir), llm, log)
    except ApiDown:
        stats["api_down"] = True
    return stats


def _note_documents(docs_dir: Path, llm: Llm, log) -> int:
    done = 0
    for path in sorted(docs_dir.glob("*/*/*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        src = doc["source"]
        if src.get("parse_status") != "raw_only" or "[LLM 주석]" in (src.get("parse_note") or ""):
            continue
        text = "\n".join(b["text"] for b in doc["blocks"])[:6000]
        src["parse_note"] = f"{src.get('parse_note') or ''} [LLM 주석] {_note(llm, text, 'encode, plain_text', src.get('parse_note') or '')}".strip()
        path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        log(f"{doc['document_key']}: 원본 그대로 적재, LLM 주석")
        done += 1
    return done


def _repair_prelim(raw_dir: Path, item: dict, llm: Llm) -> None:
    from loaders import prelim
    zp = raw_dir / item["source"]
    meta = json.loads(zp.with_suffix(".json").read_text(encoding="utf-8"))
    choice = llm.ask(_PRELIM_PROMPT + _prelim_text(raw_dir, item), _PRELIM_SCHEMA, "prelim_converter")
    if choice["converter"] != "prelim_form":
        raise ValueError(choice["note"] or "실적 표가 아님")
    params = {"layout": choice["layout"], "unit": choice["unit"], "labels": choice["labels"]}
    rec = prelim.read(zp, meta, params)
    check(rec)
    item.update(status="llm_parsed", converter="prelim_form", params=params, error=None, note=choice["note"] or None)


def check(rec: dict) -> None:
    quarter = {m: v for m, span, *v in rec["values"] if span == "quarter"}
    if "revenue" not in quarter or quarter["revenue"][0] is None:
        raise ValueError("매출액 없음")
    tested = 0
    for cur, prev, base, qoq, yoy, *_ in quarter.values():
        for now, before, pct in ((cur, base, yoy), (cur, prev, qoq)):
            if now and before and pct is not None and now > 0 and before > 0:
                calc = float(now / before - 1) * 100
                if abs(calc - pct) > max(1.0, abs(calc) * 0.02):
                    raise ValueError(f"증감률 검산 불일치({calc:.1f} vs {pct})")
                tested += 1
    if not tested:
        raise ValueError("검산할 증감률 없음")


def _prelim_text(raw_dir: Path, item: dict) -> str:
    from loaders import prelim
    return "\n".join(prelim.plain_lines(raw_dir / item["source"])[:60])[:6000]


def _note(llm: Llm, text: str, tried: str, error: str) -> str:
    try:
        return llm.ask(_NOTE_PROMPT.format(tried=tried, error=error) + text[:6000], _NOTE_SCHEMA, "parse_note")["note"]
    except Exception as e:
        if type(e).__name__ in API_DOWN:
            raise ApiDown from e
        return f"주석을 만들지 못함({type(e).__name__}). 오류: {error}"


def _note_failed_regions(raw_dir: Path, docs_dir: Path, vision, log) -> int:
    from parsers.encoder import _crops
    from parsers.vision import VisionRequest, VisionTask
    done = 0
    for path in sorted(docs_dir.glob("ir/*/*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        todo = [t for t in doc.get("vision", []) if t["status"] == "failed" and not t.get("note")]
        if not todo:
            continue
        images = _crops(raw_dir / doc["source"]["file"], todo)
        for t in todo:
            try:
                res = vision(VisionRequest(VisionTask.DESCRIBE, images[t["block_id"]], t["page"],
                                           tuple(t["bbox"]) if t["bbox"] else None, t["picture_class"]))
                t["note"] = re.sub(r"\s+", " ", res.description).strip() or None
            except Exception as e:
                if type(e).__name__ in API_DOWN:
                    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
                    raise ApiDown from e
                t["note"] = f"주석을 만들지 못함({type(e).__name__})"
            done += 1
        path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        log(f"{doc['document_key']}: VLM 실패 영역 {len(todo)}개에 LLM 주석")
    return done


def prelim_documents(raw_dir) -> list[dict]:
    from loaders import prelim
    docs = []
    for path in sorted((Path(raw_dir) / STORE / "prelim").glob("*.json")):
        item = json.loads(path.read_text(encoding="utf-8"))
        if item["status"] in ("llm_parsed", "parsed"):
            continue
        zp = Path(raw_dir) / item["source"]
        meta = json.loads(zp.with_suffix(".json").read_text(encoding="utf-8"))
        rows = prelim.plain_lines(zp)
        note = note_text(item)
        blocks = [{"id": f"r{i + 1}", "kind": "paragraph", "level": None, "page": None, "bbox": None,
                   "section_path": ["영업(잠정)실적"], "flags": ["fallback"], "origin": "raw", "table_no": None,
                   "text": r, "display_text": r} for i, r in enumerate(rows)]
        if note and note.startswith("[LLM 주석]"):
            blocks.append({"id": "note", "kind": "paragraph", "level": None, "page": None, "bbox": None,
                           "section_path": ["영업(잠정)실적"], "flags": ["fallback"], "origin": "llm", "table_no": None,
                           "text": note, "display_text": note})
        docs.append({"document_key": f"prelim:{item['id']}", "card": None,
                     "source": {"doc_type": "PRELIM", "corp_code": item["corp_code"], "period": "",
                                "rcept_no": item["id"], "report_code": "", "published_date": prelim._day(meta["rcept_dt"]),
                                "valid_to": None, "file": item["source"], "sha256": "", "encoder": "raw", "pages": [],
                                "parse_status": item["status"], "parse_note": note, "parse_error": item.get("error")},
                     "blocks": blocks, "tables": [], "vision": []})
    return docs
