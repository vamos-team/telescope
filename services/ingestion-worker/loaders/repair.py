"""파싱하지 못한 자료의 대체 루프: LLM이 원본을 보고 원인을 가른 뒤 변환기를 고르고, 코드가 실행·검산한다. 명세: docs/ai/document-loading.md 4.2"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
from pathlib import Path

from parsers.encoder import API_DOWN, MAX_ATTEMPTS

logger = logging.getLogger(__name__)

TAGS = ("parsed", "vlm_parsed", "vlm_pending", "llm_pending", "llm_parsed", "raw_only")
STORE = "_repair"
KINDS = ("prelim", "statement")
DIAGNOSES = ("parse_error", "format_mismatch", "not_target")
CONVERTERS = {
    "prelim_form": {"for": ("prelim",), "code": "loaders.prelim.read",
                    "params": "layout(turn|amount|plain), unit(원·천원·백만원·억원·십억원·조원), labels(지표→행 이름)"},
    "doc_as_xbrl": {"for": ("statement",), "code": "loaders.statements.from_doc.convert",
                    "params": "tables(재무제표 종류:연결/별도 → 원문의 표 번호, 없으면 -1)"},
    "encode": {"for": ("document",), "code": "parsers.encoder.encode", "params": "없음(같은 인코더로 다시 읽음)"},
    "vlm_page": {"for": ("document",), "only": "pdf", "code": "vision.openai_handler PAGE",
                 "params": "없음(PDF 쪽마다 VLM이 글과 표로 옮김)"},
    "vlm_to_table": {"for": ("region",), "code": "vision.openai_handler TO_TABLE", "params": "없음(그림을 표로 옮김)"},
    "vlm_describe": {"for": ("region",), "code": "vision.openai_handler DESCRIBE", "params": "없음(그림을 글로 설명)"},
    "plain_text": {"for": ("prelim", "statement", "document"), "code": "parsers.encoder.fallback",
                   "params": "없음(구조를 포기하고 원본 글 그대로 둠)"},
}
_UNITS = ["원", "천원", "백만원", "억원", "십억원", "조원"]
_METRICS = ["revenue", "op_income", "pretax_income", "net_income", "net_income_controlling"]
_STATEMENTS = [f"{kind}:{scope}" for scope in ("consolidated", "separate") for kind in ("BS", "IS", "CIS", "SCE", "CF")]
_PARAMS = {
    "prelim": {"type": "object", "additionalProperties": False, "required": ["layout", "unit", "labels"], "properties": {
        "layout": {"type": "string", "enum": ["turn", "amount", "plain"]},
        "unit": {"type": "string", "enum": _UNITS},
        "labels": {"type": "object", "additionalProperties": False, "required": _METRICS,
                   "properties": {m: {"type": "string"} for m in _METRICS}}}},
    "statement": {"type": "object", "additionalProperties": False, "required": ["tables"], "properties": {
        "tables": {"type": "object", "additionalProperties": False, "required": _STATEMENTS,
                   "properties": {k: {"type": "integer"} for k in _STATEMENTS}}}},
}
_NOTE_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["note"],
                "properties": {"note": {"type": "string"}}}
_PROMPT = """다음 자료를 코드 파서가 읽지 못했다. 원본을 보고 원인을 가르고, 아래 변환기 중 하나를 골라라.
숫자는 네가 읽지 않는다. 네가 고른 변환기와 설정으로 코드가 읽고 검산한다.
- 자료 종류: {kind} / 파서 오류: {error}
- 이미 해 본 것: {tried}
- diagnosis: parse_error = 변환기가 다루는 형식인데 파서가 잘못 읽었다 / format_mismatch = 자료의 모양이 변환기가 아는 모양과 다르다 /
  not_target = 이 변환기로 읽을 자료가 아니다
- converter: {converters} / none = 맞는 변환기가 없다
{guide}- note: 무엇이 담긴 자료이고 왜 그렇게 골랐는지 한국어 1~2문장. 자료에 없는 숫자나 이름은 쓰지 않는다.
원본:
"""
_GUIDE = {
    "prelim": """- prelim_form의 params.layout: 지표 행의 값 칸 순서. turn = 당기, 전기, 전기대비 증감률, 흑자적자전환, 전년동기,
  전년동기대비 증감률, 흑자적자전환 / amount = 당기, 전기, '증감액(증감률)', 전년동기, '증감액(증감률)' / plain = 당기, 전기, 증감률, 전년동기, 증감률
- params.unit: 표에 적힌 금액 단위
- params.labels: 지표마다 표에 적힌 행 이름을 그대로(없으면 빈 문자열). revenue=매출액·영업수익, op_income=영업이익,
  pretax_income=법인세비용차감전, net_income=당기순이익, net_income_controlling=지배기업 소유주지분 순이익
- 다른 변환기를 고르면 params는 아무 값이나 채운다(쓰지 않는다).
""",
    "statement": """- doc_as_xbrl의 params.tables: 재무제표마다 그 표가 들어 있는 후보 표의 번호. 없으면 -1.
  BS=재무상태표, IS=손익계산서, CIS=포괄손익계산서, SCE=자본변동표, CF=현금흐름표, consolidated=연결, separate=별도
- 다른 변환기를 고르면 tables는 모두 -1로 채운다.
""",
    "document": "",
    "region": "- 그림이 숫자가 줄지어 있는 표나 차트면 vlm_to_table, 사진·도식이면 vlm_describe, 꾸밈 그림이면 none\n",
}
_NOTE_PROMPT = """다음 자료를 코드와 변환기({tried})로 읽지 못했다(오류: {error}). 무엇이 담긴 자료이고 왜 읽지 못했는지
한국어 1~2문장으로 적어라. 자료에 없는 숫자나 이름은 쓰지 않는다.
자료:
"""


def candidates(kind: str, file_type: str = "") -> list[str]:
    return [name for name, c in CONVERTERS.items() if kind in c["for"] and c.get("only", file_type) == file_type]


def choice_schema(kind: str, names: list[str]) -> dict:
    props = {"diagnosis": {"type": "string", "enum": list(DIAGNOSES)},
             "converter": {"type": "string", "enum": [*names, "none"]}, "note": {"type": "string"}}
    if kind in _PARAMS:
        props["params"] = _PARAMS[kind]
    return {"type": "object", "additionalProperties": False, "required": list(props), "properties": props}


def choice_prompt(kind: str, names: list[str], error: str, tried: list[dict], evidence: str) -> str:
    listed = " / ".join(f"{n} = {CONVERTERS[n]['code']}, {CONVERTERS[n]['params']}" for n in names)
    done = "; ".join(f"{t.get('converter')} → {t.get('error')}" for t in tried) or "없음"
    return _PROMPT.format(kind=kind, error=error, tried=done, converters=listed, guide=_GUIDE[kind]) + evidence


class Llm:
    def __init__(self, api_key: str, model: str | None = None):
        from openai import OpenAI
        from vision.openai_handler import DEFAULT_MODEL
        self.client, self.model = OpenAI(api_key=api_key, timeout=60, max_retries=3), model or DEFAULT_MODEL

    def ask(self, prompt: str, schema: dict, name: str, image: bytes | None = None) -> dict:
        content = [{"type": "input_text", "text": prompt}]
        if image:
            content.append({"type": "input_image", "detail": "high",
                            "image_url": "data:image/png;base64," + base64.b64encode(image).decode("ascii")})
        resp = self.client.responses.create(model=self.model, store=False, max_output_tokens=2000,
                                            input=[{"role": "user", "content": content}],
                                            text={"format": {"type": "json_schema", "name": name, "strict": True,
                                                             "schema": schema}})
        return json.loads(resp.output_text or "{}")


def record(raw_dir, kind: str, item_id: str) -> dict | None:
    path = Path(raw_dir) / STORE / kind / f"{item_id}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def open_item(raw_dir, kind: str, item_id: str, corp_code: str, source: str | None, error: str, **more) -> dict:
    item = {"kind": kind, "id": item_id, "corp_code": corp_code, "source": source, "status": "llm_pending",
            "attempts": 0, "error": error, "diagnosis": None, "converter": None, "params": None, "note": None,
            "tried": [], **more}
    _save(raw_dir, item)
    return item


def close_item(raw_dir, item: dict) -> None:
    item.update(status="parsed", error=None)
    _save(raw_dir, item)


def reopen_item(raw_dir, item: dict, error: str) -> dict:
    item.setdefault("tried", []).append({"converter": item.get("converter"), "error": error})
    item["attempts"] += 1
    item.update(status="raw_only" if item["attempts"] >= MAX_ATTEMPTS else "llm_pending", error=error,
                converter=None, params=None)
    _save(raw_dir, item)
    return item


def note_text(item: dict) -> str | None:
    if item["status"] == "raw_only" and item.get("note"):
        return f"[LLM 주석] {item['note']}"
    return f"코드로 읽지 못함({item['error']})" if item.get("error") else None


class ApiDown(Exception):
    pass


def _save(raw_dir, item: dict) -> None:
    write_json(Path(raw_dir) / STORE / item["kind"] / f"{item['id']}.json", item, indent=1)


def write_json(path: Path, obj: dict, indent: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.part")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=indent), encoding="utf-8")
    tmp.replace(path)


def read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except ValueError:
        logger.warning("읽지 못한 JSON은 없는 것으로 보고 다시 만듦: %s", path)
        return None


def run(raw_dir, docs_dir, llm: Llm | None, vision, log=print) -> dict:
    stats = {"llm_parsed": 0, "raw_only": 0, "pending": 0, "notes": 0, "decided": 0, "api_down": False}
    for kind in KINDS:
        for path in sorted((Path(raw_dir) / STORE / kind).glob("*.json")):
            item = json.loads(path.read_text(encoding="utf-8"))
            if item["status"] != "llm_pending":
                continue
            if llm is None or stats["api_down"]:
                stats["pending"] += 1
                continue
            try:
                _repair(Path(raw_dir), item, llm)
            except ApiDown:
                stats["api_down"] = True
                stats["pending"] += 1
                continue
            _save(raw_dir, item)
            stats[item["status"]] = stats.get(item["status"], 0) + 1
            log(f"{kind} {item['id']}: {item['status']} ({item.get('diagnosis')}, {item.get('converter')}, 시도 {item['attempts']})")
    try:
        if llm is not None and not stats["api_down"]:
            stats["decided"] += _decide_documents(Path(raw_dir), Path(docs_dir), llm, log)
            stats["notes"] += _repair_regions(Path(raw_dir), Path(docs_dir), llm, vision, log)
            stats["notes"] += _note_documents(Path(docs_dir), llm, log)
    except ApiDown:
        stats["api_down"] = True
    return stats


def _repair(raw_dir: Path, item: dict, llm: Llm) -> None:
    kind, names, picked, evidence = item["kind"], candidates(item["kind"]), None, ""
    try:
        evidence = _EVIDENCE[kind](raw_dir, item)
        choice = llm.ask(choice_prompt(kind, names, item["error"], item.get("tried") or [], evidence),
                         choice_schema(kind, names), f"{kind}_repair")
        picked = choice["converter"]
        item["diagnosis"] = choice["diagnosis"]
        if picked in ("plain_text", "none"):
            item.update(status="raw_only", converter="plain_text", params=None, note=choice["note"] or None)
            return
        params = _APPLY[kind](raw_dir, item, choice["params"])
        item.update(status="llm_parsed", converter=picked, params=params, error=None, note=choice["note"] or None)
    except Exception as e:
        if type(e).__name__ in API_DOWN:
            raise ApiDown from e
        item["attempts"] += 1
        item["error"] = type(e).__name__
        item.setdefault("tried", []).append({"converter": picked, "error": f"{type(e).__name__}: {e}"[:200]})
        if item["attempts"] >= MAX_ATTEMPTS:
            item["note"] = _note(llm, evidence, ", ".join(names), item["error"])
            item["status"] = "raw_only"


def _apply_prelim(raw_dir: Path, item: dict, params: dict) -> dict:
    from loaders import prelim
    zp = raw_dir / item["source"]
    meta = json.loads(zp.with_suffix(".json").read_text(encoding="utf-8"))
    check(prelim.read(zp, meta, params))
    return params


def _apply_statement(raw_dir: Path, item: dict, params: dict) -> dict:
    from loaders.statements import from_doc
    from parsers import PARSER_VERSION
    path = raw_dir / item["source"]
    picks = {key: no for key, no in params["tables"].items() if no >= 0}
    res = from_doc.open_doc(path)
    shown = {t["table_no"] for t in statement_candidates(res, item)}
    if not picks:
        raise ValueError("고른 표가 없음")
    if len(set(picks.values())) < len(picks) or not set(picks.values()) <= shown:
        raise ValueError("후보에 없는 표 번호이거나 같은 표를 두 번 고름")
    for st in from_doc.find_statements(res, picks):
        rows, warnings = from_doc.read_table(st, item["report_code"], item["period_end"])
        if st["table"]["unit"] not in from_doc._DECIMALS or not rows:
            raise ValueError(f"{st['scope']} {st['kind']}: 표 {st['table']['table_no']}을 재무제표로 읽지 못함({'; '.join(warnings) or '단위 없음'})")
    return {"tables": picks, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "parser": PARSER_VERSION}


def statement_candidates(res: dict, item: dict) -> list[dict]:
    from loaders.statements import from_doc
    inside = [t for t in res["tables"] if (t.get("marks") or {}).get("section_code") in from_doc.SECTION_SCOPE]
    if inside:
        return inside

    def readable(t: dict) -> bool:
        if t["unit"] not in from_doc._DECIMALS:
            return False
        try:
            return any(from_doc.read_table({"kind": kind, "table": t}, item["report_code"], item["period_end"])[0]
                       for kind in ("BS", "SCE"))
        except Exception:
            return False
    return [t for t in res["tables"] if readable(t)]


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


def _statement_text(raw_dir: Path, item: dict) -> str:
    from loaders.statements import from_doc
    res = from_doc.open_doc(raw_dir / item["source"])
    lines, limit = [], 24000
    for t in statement_candidates(res, item):
        where = " > ".join(t["section_path"][-2:])
        entry = [f"[표 {t['table_no']}] 위치: {where} / 앞 문단: {' / '.join(t['context'][:3])} / 단위: {t['unit'] or '?'}"]
        entry += ["  " + " | ".join(c for c in row if c.strip())[:140] for row in t["rows"][:4]]
        if sum(len(l) + 1 for l in lines + entry) > limit:
            lines.append("(후보 표가 더 있지만 길이 때문에 싣지 못했다. 보이는 표에 없는 재무제표는 -1로 둔다.)")
            break
        lines += entry
    return "\n".join(lines)


_EVIDENCE = {"prelim": _prelim_text, "statement": _statement_text}
_APPLY = {"prelim": _apply_prelim, "statement": _apply_statement}


def sync_statements(raw_dir, db_path) -> dict:
    import duckdb
    raw_dir = Path(raw_dir)
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        reports = con.execute("""SELECT corp_code, report_code, period, period_end, filings, route, status, note
                                 FROM stmt.report""").fetchall()
    finally:
        con.close()
    counts = {"llm_pending": 0, "llm_parsed": 0, "raw_only": 0, "waiting_load": 0, "waiting_encoder": 0, "no_source": 0}
    for corp, code, period, period_end, filings, route, status, note in reports:
        key = f"{corp}_{code}_{period}"
        item = record(raw_dir, "statement", key)
        if status == "loaded":
            if item and item["status"] not in ("parsed", "llm_parsed"):
                close_item(raw_dir, item)
        elif status == "pdf_encoder_pending":
            counts["waiting_encoder"] += 1
        elif status == "no_source":
            counts["no_source"] += 1
        elif item is None or item["status"] == "parsed":
            doc = next((p for r in filings or [] for p in [raw_dir / "dart_document" / corp / f"{r}_{code}.zip"] if p.exists()), None)
            item = open_item(raw_dir, "statement", key, corp, str(doc.relative_to(raw_dir)) if doc else None, status,
                             report_code=code, period=period, period_end=str(period_end), route=route,
                             tried=(item or {}).get("tried") or [])
            if route != "xml" or doc is None:
                item.update(status="raw_only", note=f"코드로 재무제표를 읽지 못함({note or status}). 원문 표는 그대로 적재됨")
                _save(raw_dir, item)
        elif item["status"] == "llm_parsed":
            counts["waiting_load"] += 1
        item = record(raw_dir, "statement", key)
        if item and item["status"] in ("llm_pending", "llm_parsed", "raw_only"):
            counts[item["status"]] += 1
    return counts


def _decide_documents(raw_dir: Path, docs_dir: Path, llm: Llm, log) -> int:
    done = 0
    for path in sorted(docs_dir.glob("*/*/*.json")):
        doc = read_json(path)
        if doc is None:
            continue
        src = doc["source"]
        if src.get("parse_status") != "llm_pending" or src.get("repair"):
            continue
        file_type = Path(src["file"]).suffix.lstrip(".").replace("zip", "xml")
        names = candidates("document", file_type)
        text = "\n".join(b["text"] for b in doc["blocks"])[:6000]
        try:
            choice = llm.ask(choice_prompt("document", names, src.get("parse_error") or "", src.get("repair_tried") or [],
                                           f"(파일 형식 {file_type}, 글만 뽑은 결과)\n{text}"),
                             choice_schema("document", names), "document_repair")
            decision = {"diagnosis": choice["diagnosis"], "note": choice["note"],
                        "converter": "plain_text" if choice["converter"] == "none" else choice["converter"]}
        except Exception as e:
            if type(e).__name__ in API_DOWN:
                raise ApiDown from e
            src["repair_failures"] = src.get("repair_failures", 0) + 1
            decision = {"diagnosis": None, "note": f"변환기를 고르지 못함({type(e).__name__})", "converter": "plain_text"}
            if src["repair_failures"] < MAX_ATTEMPTS:
                write_json(path, doc)
                continue
        src["repair"] = decision
        write_json(path, doc)
        log(f"{doc['document_key']}: {decision['diagnosis']} → {decision['converter']}")
        done += 1
    return done


def redo(path, source: dict) -> tuple[dict, dict] | None:
    from parsers.encoder import blank, encode_or_fallback, fallback, page_block
    decision = source.get("repair")
    if source.get("parse_status") != "llm_pending" or not decision:
        return None
    tried = [*(source.get("repair_tried") or []), {"converter": decision["converter"], "error": source.get("parse_error")}]
    if decision["converter"] == "encode":
        enc, state = encode_or_fallback(path, source.get("encode_attempts", 0))
        return enc, {**state, "repair": None, "repair_tried": tried}
    note, status = f"{decision['converter']} [LLM 주석] {decision.get('note') or ''}".strip(), "raw_only"
    try:
        enc = fallback(path, source.get("parse_error") or "")
    except Exception as e:
        note += f" 글 추출 실패({type(e).__name__})"
        enc = blank(path, note)
    if decision["converter"] == "vlm_page":
        have = {b["page"] for b in enc["blocks"]}
        enc["blocks"] += [page_block(p, "", ["fallback"]) for p in range(1, _page_count(path) + 1) if p not in have]
        enc["blocks"].sort(key=lambda b: b["page"] or 0)
        for b in enc["blocks"]:
            b["flags"] = [*b["flags"], "image_page", "needs_vision"]
        enc["page_count"] = len({b["page"] for b in enc["blocks"]})
        enc["pages"] = [{"page": p, "width": None, "height": None} for p in sorted({b["page"] for b in enc["blocks"]})]
        status = "llm_parsed" if enc["blocks"] else "raw_only"
    return enc, {"parse_status": status, "parse_note": note, "parse_error": source.get("parse_error"),
                 "encode_attempts": source.get("encode_attempts", 0), "repair": {**decision, "applied": True},
                 "repair_tried": tried}


def _page_count(path) -> int:
    try:
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(str(path))
        try:
            return len(pdf)
        finally:
            pdf.close()
    except Exception:
        return 0


def _note_documents(docs_dir: Path, llm: Llm, log) -> int:
    done = 0
    for path in sorted(docs_dir.glob("*/*/*.json")):
        doc = read_json(path)
        if doc is None:
            continue
        src = doc["source"]
        if src.get("parse_status") != "raw_only" or "[LLM 주석]" in (src.get("parse_note") or ""):
            continue
        text = "\n".join(b["text"] for b in doc["blocks"])[:6000]
        src["parse_note"] = f"{src.get('parse_note') or ''} [LLM 주석] {_note(llm, text, 'encode, plain_text', src.get('parse_note') or '')}".strip()
        write_json(path, doc)
        log(f"{doc['document_key']}: 원본 그대로 적재, LLM 주석")
        done += 1
    return done


def _note(llm: Llm, text: str, tried: str, error: str) -> str:
    try:
        return llm.ask(_NOTE_PROMPT.format(tried=tried, error=error) + text[:6000], _NOTE_SCHEMA, "parse_note")["note"]
    except Exception as e:
        if type(e).__name__ in API_DOWN:
            raise ApiDown from e
        return f"주석을 만들지 못함({type(e).__name__}). 오류: {error}"


def _repair_regions(raw_dir: Path, docs_dir: Path, llm: Llm, vision, log) -> int:
    from parsers.encoder import _crops
    from parsers.vision import VisionRequest, VisionTask
    tasks = {"vlm_to_table": VisionTask.TO_TABLE, "vlm_describe": VisionTask.DESCRIBE}
    names, done = candidates("region"), 0
    for path in sorted(docs_dir.glob("ir/*/*.json")):
        doc = read_json(path)
        if doc is None:
            continue
        todo = [t for t in doc.get("vision", []) if t["status"] == "failed" and not t.get("note")]
        if not todo:
            continue
        images = _crops(raw_dir / doc["source"]["file"], todo)
        for t in todo:
            picked = None
            try:
                choice = llm.ask(choice_prompt("region", names, t.get("error") or "", [{"converter": f"vlm {t['task']}", "error": t.get("error")}],
                                               "(첨부한 그림)"), choice_schema("region", names), "region_repair", images[t["block_id"]])
                picked = choice["converter"]
                t["repair"] = {"diagnosis": choice["diagnosis"], "converter": picked}
                if picked in tasks and vision is not None:
                    res = vision(VisionRequest(tasks[picked], images[t["block_id"]], t["page"],
                                               tuple(t["bbox"]) if t["bbox"] else None, t["picture_class"]))
                    t.update(status="done", error=None, task=tasks[picked].value,
                             result={"paragraphs": res.paragraphs, "tables": res.tables, "description": res.description})
                else:
                    t["note"] = re.sub(r"\s+", " ", choice["note"]).strip() or "맞는 변환기가 없음"
            except Exception as e:
                if type(e).__name__ in API_DOWN:
                    write_json(path, doc)
                    raise ApiDown from e
                t["note"] = f"{picked or '변환기 선택'} 실패({type(e).__name__})"
            done += 1
        write_json(path, doc)
        log(f"{doc['document_key']}: VLM 실패 영역 {len(todo)}개를 다시 판단")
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
