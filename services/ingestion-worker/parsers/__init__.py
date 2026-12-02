"""범용 문서 파서 — 회사·형식과 무관하게 문서를 "제목·문단·표 셀"로 읽는다.

    from universal_parser import parse
    result = parse("report.pdf")
    for t in result["tables"]:
        for c in t["cells"]:
            print(c["row_path"], c["col_path"], c["value"], c["unit"], c["period"], c["src_ref"])

지원 형식: HTML, DART XML, PDF, Excel(.xlsx/.xlsm), CSV, PowerPoint(.pptx), TXT/MD, JSON.
설정 파일 없이 동작한다. 코드가 단위를 못 읽은 표는 단위 미상(value_base=None)으로 둔다.
"""
from pathlib import Path
from typing import Optional

from .align import align
from .loaders import load
from .markdown import split_markdown, to_markdown
from .tables import analyze
from .vision import VisionHandler, VisionRequest, VisionResult, VisionTask

PARSER_VERSION = "ingest-1.4"   # 1.4: 표 묶음 제목 범위, 어긋난 PDF 표 표시. 1.3: tables에 원문 격자(rows) 추가, 마크다운 변환. 1.2: PDF를 Docling으로 읽고 쪽·그림 라우팅
__all__ = ["parse", "load", "analyze", "align", "to_markdown", "split_markdown", "PARSER_VERSION",
           "VisionHandler", "VisionRequest", "VisionResult", "VisionTask"]


def parse(path, vision: Optional[VisionHandler] = None) -> dict:
    """파일 하나 → {"file_type", "title", "page_count", "warnings", "blocks", "tables"}.

    vision(VisionRequest) → VisionResult 처리기를 주면, PDF에서 코드가 고른 영역만 그 함수로 읽는다
    (글자 없는 쪽, 글자 없는 차트·표 이미지, 사진·도식). 그 값에는 origin="vision_llm"이 붙는다.
    처리기가 없으면 그 영역 블록에 flags=["needs_vision"]만 남는다. 라우팅 규칙은 vision.py.
    """
    path = Path(path)
    doc = load(path, vision=vision)
    blocks, tables = [], []
    for b in doc.blocks:
        tno = None
        if b.kind == "table":
            tno = len(tables)
            ta = analyze(b.grid, b.context)
            raw = {c.ref: c for row in b.grid for c in row}
            mark = lambda ref, name: getattr(raw.get(ref), name, "")
            tables.append({
                "table_no": tno, "section_path": b.section_path, "page": b.page, "sheet": b.sheet, "marks": b.marks,
                "caption": ta.caption, "context": b.context,
                "unit": ta.unit, "unit_source": ta.unit_source, "period_hint": ta.period_hint,
                "period_source": ta.period_source, "header_rows": ta.header_rows,
                "label_cols": ta.label_cols, "header_paths": ta.header_paths,
                "warnings": ta.warnings, "origin": b.origin,
                "rows": [[c.text for c in row] for row in b.grid],   # 원문 격자(머리글·행 이름 포함). 마크다운 변환용
                "cells": [{
                    "r": c.r, "c": c.c, "row_path": c.row_path, "row_label": c.row_label,
                    "col_path": c.col_path, "text": c.text, "value": c.value,
                    "value_base": c.value_base, "unit": c.unit, "period": c.period,
                    "is_total": c.is_total, "src_ref": c.src_ref,
                    "number_format": c.number_format, "display_scale": c.display_scale,
                    "origin": c.origin, "code": mark(c.src_ref, "code"), "context": mark(c.src_ref, "context"),
                    "note": c.note or ""}
                    for c in ta.cells],
            })
        blocks.append({"kind": b.kind, "level": b.level, "section_path": b.section_path,
                       "text": b.text, "page": b.page, "sheet": b.sheet, "table_no": tno,
                       "flags": b.flags, "origin": b.origin, "bbox": b.bbox, "marks": b.marks})
    return {"file": str(path), "file_type": doc.file_type, "title": doc.title,
            "page_count": doc.page_count, "warnings": doc.warnings,
            "blocks": blocks, "tables": tables}
