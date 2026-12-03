"""Docling으로 고정한 문서 인코더. 명세: docs/ai/document-loading.md"""
from __future__ import annotations

import hashlib
import io
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import PARSER_VERSION, parse
from .vision import VisionRequest, VisionTask

ENCODER_VERSION = f"docling-2.145.0/{PARSER_VERSION}/enc-1"
_GAP = 0.06
_KEEP_TIGHT = re.compile(r"[0-9.,%()\[\]\-+~/·∙:'\"“”‘’]")
API_DOWN = {"AuthenticationError", "PermissionDeniedError", "APIConnectionError", "APITimeoutError",
            "RateLimitError", "InternalServerError"}
MAX_ATTEMPTS = 3
RENDER_SCALE = 2.0
MIN_REGION_PT = 24


def encode(path) -> dict:
    path = Path(path)
    res = parse(path)
    pages = _pdf_pages(path) if res["file_type"] == "pdf" else {}
    blocks, count, table_block = [], {}, {}
    for b in res["blocks"]:
        page = b["page"] or 0
        count[page] = count.get(page, 0) + 1
        bid = f"p{page}-{count[page]}"
        text = b["text"] or ""
        chars = pages.get(page, {}).get("chars")
        shown = _spaced(chars, b["bbox"], text) if chars and b["bbox"] and text else text
        if b["table_no"] is not None:
            table_block[b["table_no"]] = bid
        blocks.append({"id": bid, "kind": b["kind"], "level": b["level"], "page": b["page"], "bbox": b["bbox"],
                       "section_path": b["section_path"], "flags": b["flags"], "origin": b["origin"],
                       "table_no": b["table_no"], "text": text, "display_text": shown, "marks": b.get("marks") or {}})
    for t in res["tables"]:
        t["block_id"] = table_block.get(t["table_no"])
    return {"encoder": ENCODER_VERSION, "file": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "file_type": res["file_type"], "title": res["title"], "page_count": res["page_count"],
            "pages": [{"page": p, "width": v["width"], "height": v["height"]} for p, v in sorted(pages.items())],
            "warnings": res["warnings"], "blocks": blocks, "tables": res["tables"]}


def _pdf_pages(path: Path) -> dict:
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    out = {}
    pdf = pdfium.PdfDocument(str(path))
    try:
        for i in range(len(pdf)):
            page = pdf[i]
            w, h = page.get_size()
            tp = page.get_textpage()
            chars = []
            for k in range(tp.count_chars()):
                c = chr(raw.FPDFText_GetUnicode(tp.raw, k))
                left, bottom, right, top = tp.get_charbox(k, loose=True)
                chars.append((c, left, h - top, right, h - bottom))
            out[i + 1] = {"width": w, "height": h, "chars": chars}
    finally:
        pdf.close()
    return out


def _spaced(chars: list, bbox, text: str) -> str:
    x0, y0, x1, y1 = bbox
    inside = [c for c in chars if x0 - 1 <= (c[1] + c[3]) / 2 <= x1 + 1 and y0 - 1 <= (c[2] + c[4]) / 2 <= y1 + 1]
    out, prev = [], None
    for c, left, top, right, bottom in inside:
        if c.isspace() or c == "\ufffe" or right - left <= 0:
            out.append(" ")
            prev = None
            continue
        if prev is not None:
            p, p_right, p_top, p_bottom = prev
            height = max(bottom - top, p_bottom - p_top, 1e-6)
            new_line = abs((top + bottom) - (p_top + p_bottom)) / 2 > height / 2
            gap = left - p_right
            if new_line or (gap > _GAP * height and not _KEEP_TIGHT.match(p) and not _KEEP_TIGHT.match(c)):
                out.append(" ")
        out.append(c)
        prev = (c, right, top, bottom)
    return _merge(text, "".join(out))


def _merge(text: str, spaced: str) -> str:
    starts, n = set(), 0
    for i, c in enumerate(spaced):
        if c.isspace():
            continue
        if i and spaced[i - 1].isspace():
            starts.add(n)
        n += 1
    at = re.sub(r"\s", "", spaced).find(re.sub(r"\s", "", text))
    if at < 0:
        return text
    out, n = [], at
    for c in text:
        if not c.isspace():
            if n in starts and n > at and out and not out[-1].isspace():
                out.append(" ")
            n += 1
        out.append(c)
    return "".join(out)


def vision_tasks(enc: dict) -> list[dict]:
    tasks = []
    for b in enc["blocks"]:
        flags = set(b["flags"] or [])
        if {"image_page", "needs_vision"} <= flags:
            task = VisionTask.PAGE
        elif "chart" in flags or (b["kind"] == "table" and "column_misaligned" in flags):
            task = VisionTask.TO_TABLE
        elif {"picture", "needs_vision"} <= flags:
            task = VisionTask.DESCRIBE
        else:
            continue
        if task != VisionTask.PAGE and b["bbox"] and b["bbox"][3] - b["bbox"][1] < MIN_REGION_PT:
            continue
        cls = next((f.split(":", 1)[1] for f in flags if f.startswith("picture:")), "")
        tasks.append({"block_id": b["id"], "task": task.value, "page": b["page"], "bbox": b["bbox"],
                      "picture_class": cls, "status": "pending", "attempts": 0, "error": None, "result": None})
    return tasks


def apply_vision(path, tasks: list[dict], handler, workers: int = 4) -> dict:
    todo = [t for t in tasks if t["status"] == "pending"]
    stop = threading.Event()
    done, attempted = 0, []
    if handler is not None and todo:
        images = _crops(Path(path), todo)

        def run(t: dict) -> bool:
            if stop.is_set():
                return False
            req = VisionRequest(VisionTask(t["task"]), images[t["block_id"]], t["page"],
                                tuple(t["bbox"]) if t["bbox"] else None, t["picture_class"])
            attempted.append(t["block_id"])
            try:
                res = handler(req)
            except Exception as e:
                t["error"] = type(e).__name__
                if t["error"] in API_DOWN:
                    stop.set()
                    return False
                t["attempts"] += 1
                if t["attempts"] >= MAX_ATTEMPTS:
                    t["status"] = "failed"
                return False
            t.update(status="done", error=None,
                     result={"paragraphs": res.paragraphs, "tables": res.tables, "description": res.description})
            return True

        with ThreadPoolExecutor(workers) as ex:
            done = sum(ex.map(run, todo))
    count = lambda st: sum(t["status"] == st for t in tasks)
    return {"done_now": done, "attempted": len(attempted), "done": count("done"), "pending": count("pending"), "failed": count("failed"),
            "api_down": stop.is_set()}


def _crops(path: Path, tasks: list[dict]) -> dict[str, bytes]:
    import pypdfium2 as pdfium
    out, pages = {}, {}
    pdf = pdfium.PdfDocument(str(path))
    try:
        for t in tasks:
            if t["page"] not in pages:
                pages[t["page"]] = pdf[t["page"] - 1].render(scale=RENDER_SCALE).to_pil()
            img = pages[t["page"]]
            if t["bbox"]:
                x0, y0, x1, y1 = (v * RENDER_SCALE for v in t["bbox"])
                img = img.crop((max(0, int(x0)), max(0, int(y0)), min(img.width, int(x1) + 1), min(img.height, int(y1) + 1)))
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            out[t["block_id"]] = buf.getvalue()
    finally:
        pdf.close()
    return out


def encode_or_fallback(path, attempts: int = 0) -> tuple[dict, dict]:
    try:
        return encode(path), {"parse_status": "parsed", "parse_note": None, "parse_error": None, "encode_attempts": 0,
                              "repair": None}
    except Exception as e:
        status = "raw_only" if attempts + 1 >= MAX_ATTEMPTS else "llm_pending"
        note = f"인코딩 실패({type(e).__name__})"
        try:
            enc = fallback(path, type(e).__name__)
        except Exception as e2:
            note += f", 글 추출 실패({type(e2).__name__})"
            enc = blank(path, note)
        return enc, {"parse_status": status, "parse_note": note, "parse_error": type(e).__name__, "encode_attempts": attempts + 1,
                     "repair": None}


def blank(path, note: str) -> dict:
    path = Path(path)
    return {"encoder": ENCODER_VERSION, "file": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "file_type": path.suffix.lstrip("."), "title": "", "page_count": 0, "pages": [],
            "warnings": [note], "blocks": [], "tables": []}


def page_block(page: int, text: str, flags: list[str]) -> dict:
    return {"id": f"p{page}-1", "kind": "paragraph", "level": None, "page": page, "bbox": None, "section_path": [],
            "flags": flags, "origin": "plain_text", "table_no": None, "text": text, "display_text": text}


def fallback(path, error: str) -> dict:
    path = Path(path)
    blocks = []
    if path.suffix.lower() == ".pdf":
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(str(path))
        try:
            texts = [pdf[i].get_textpage().get_text_range() for i in range(len(pdf))]
        finally:
            pdf.close()
        items = [(i + 1, t) for i, t in enumerate(texts)]
    else:
        from lxml import etree
        root = etree.parse(str(path), etree.XMLParser(recover=True, huge_tree=True)).getroot()
        items = [(None, t) for t in re.split(r"\n\s*\n", "\n".join(root.itertext()))]
    count: dict = {}
    for page, text in items:
        text = re.sub(r"[ \t]+", " ", text).strip()
        if not text:
            continue
        count[page] = count.get(page, 0) + 1
        blocks.append({"id": f"p{page or 0}-{count[page]}", "kind": "paragraph", "level": None, "page": page, "bbox": None,
                       "section_path": [], "flags": ["fallback"], "origin": "plain_text", "table_no": None,
                       "text": text, "display_text": text})
    return {"encoder": ENCODER_VERSION, "file": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "file_type": path.suffix.lstrip("."), "title": "", "page_count": len(count),
            "pages": [{"page": p, "width": None, "height": None} for p in count if p],
            "warnings": [f"인코딩 실패({error}) — 글만 뽑아 적재"], "blocks": blocks, "tables": []}
