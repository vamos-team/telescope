"""보고서 블록 채우기(ai-contract 2.21 블록 표, docs/ai/agent-report.md 7장 1~5).

LLM은 블록의 자리(카드·행·열·구절·차트·식)만 고른다. 숫자와 원문은 코드가 채운다(`filled`).
허용 목록 밖 카드, 표에 없는 행·열, 원문에 없는 구절, 목록에 없는 차트, 묶음 표 셀이 아닌 계산 값은 틀린 곳으로 돌려준다.
근거 블록(table·quote·chart·calc)에는 나온 차례대로 `evidenceNo`(1부터)를 붙인다.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from job_shell.jobs.pipeline import JobContext

from analysis.retrieval import RetrievalClient
from analysis.sources import ChartSource
from report.calc import MONEY, compute_calc, eok_text
from report.loop import Draft
from summary.documents import public_title
from report.scope import Scope
from report.tools import cell_line
from summary.charts import build_charts
from summary.expand import to_eok

log = logging.getLogger(__name__)

EVIDENCE_TYPES = ("table", "quote", "chart", "calc")
TEXT_TYPES = ("text", "note")
TABLE_ROWS = 500
UNIT_PARTS = 10
CONTEXT_CHARS = 120
_SPACE = re.compile(r"\s+")


def value_text(value: float, unit: str) -> str:
    """값 표기. 억원은 조·억, 그 밖은 값과 단위."""
    if unit == MONEY:
        return eok_text(value)
    return f"{round(value, 1):,g}{unit}"


class _Filler:
    def __init__(self, ctx: JobContext, scope: Scope, client: RetrievalClient, charts: ChartSource | None) -> None:
        self.ctx = ctx
        self.scope = scope
        self.client = client
        self.charts = charts
        self.tables: dict[str, dict[str, Any]] = {}
        self.units: dict[tuple[str, str], str] = {}
        self.version_of = {cid: v for v, cid in scope.doc_versions.items()}

    def card(self, card_id: Any) -> dict[str, Any] | None:
        return self.scope.cards.get(str(card_id)) if str(card_id) in self.scope.bundle.card_ids else None

    # ---- table ----

    def table(self, b: dict[str, Any]) -> dict[str, Any]:
        card = self.card(b.get("cardId"))
        if card is None or card.get("kind") != "table" or not card.get("tableId"):
            raise _Problem(f"묶음의 표 카드가 아닙니다: {b.get('cardId')}")
        t = self._read_table(str(card["tableId"]))
        by_row = {int(r["r"]): r for r in t.get("rows") or []}
        cols = {int(c["c"]): c for c in t.get("cols") or []}
        rows_pick = [int(r) for r in (b.get("rows") or card.get("rows") or [])]
        cols_pick = [int(c) for c in (b.get("cols") or card.get("cols") or [])]
        if not rows_pick or not cols_pick:
            raise _Problem("표의 행과 열을 고르지 않았습니다")
        for r in rows_pick:
            if r not in by_row:
                raise _Problem(f"표에 행 {r}가 없습니다")
        for c in cols_pick:
            if c not in cols:
                raise _Problem(f"표에 열 {c}가 없습니다")
        unit = t.get("unit") or ""
        out_unit = to_eok(0.0, unit)[1]
        rows = []
        for r in rows_pick:
            values: list[float | None] = []
            for c in cols_pick:
                line = cell_line(self.scope, str(card["id"]), r, c)
                if line is not None:  # 펼친 값(수정값 반영, 억원)을 먼저 쓴다
                    values.append(line.get("value"))
                    out_unit = line.get("unit") or out_unit
                    continue
                raw = (by_row[r].get("values") or [])
                values.append(to_eok(raw[c], unit)[0] if c < len(raw) and raw[c] is not None else None)
            rows.append({"r": r, "label": by_row[r].get("label"), "values": values})
        for h in b.get("highlight") or []:
            if int(h.get("r", -1)) not in rows_pick or int(h.get("c", -1)) not in cols_pick:
                raise _Problem(f"강조한 칸(행 {h.get('r')}·열 {h.get('c')})이 고른 행·열에 없습니다")
        return {"tableId": t.get("table_id") or card["tableId"], "unit": out_unit,
                "header": [cols[c].get("name") for c in cols_pick], "rows": rows, "rceptDate": t.get("rcept_date")}

    def _read_table(self, table_id: str) -> dict[str, Any]:
        if table_id not in self.tables:
            try:
                self.tables[table_id] = self.client.call(self.ctx, "get_filing_table",
                                                         {"table_id": table_id, "max_rows": TABLE_ROWS})
            except Exception as e:  # 읽지 못한 표는 그 블록만 틀린 곳으로 둔다
                log.info("보고서 표 %s를 읽지 못했습니다(작업 %s): %s", table_id, self.ctx.job_id, type(e).__name__)
                raise _Problem(f"표를 읽지 못했습니다: {table_id}") from None
        return self.tables[table_id]

    # ---- quote ----

    def quote(self, b: dict[str, Any]) -> dict[str, Any]:
        card = self.card(b.get("cardId"))
        if card is not None and str(card.get("docId") or "").startswith("news:"):
            raise _Problem("뉴스 카드는 원문 인용을 할 수 없습니다")
        version = self.version_of.get(str(b.get("cardId"))) if card is not None else None
        if version is None:
            raise _Problem(f"묶음의 공용 문서 카드가 아닙니다: {b.get('cardId')}")
        phrase = _fold(str(b.get("phrase") or ""))
        if not phrase or not b.get("unitId"):
            raise _Problem("인용할 쪽(unitId)과 구절(phrase)이 필요합니다")
        text = _fold(self._read_unit(version, str(b["unitId"])))
        at = text.find(phrase)
        if at < 0:
            raise _Problem(f"원문에 그 구절이 없습니다: {b.get('phrase')}")
        doc = self.scope.documents.get(version, {})
        return {"documentVersionId": version, "title": doc.get("title") or public_title(card, doc),
                "publishedDate": doc.get("published_date"), "before": text[max(0, at - CONTEXT_CHARS):at],
                "match": phrase, "after": text[at + len(phrase):at + len(phrase) + CONTEXT_CHARS]}

    def _read_unit(self, version: str, unit_id: str) -> str:
        key = (version, unit_id)
        if key not in self.units:
            parts: list[str] = []
            start = 0
            try:
                for _ in range(UNIT_PARTS):
                    args: dict[str, Any] = {"document_version_id": version, "unit_id": unit_id}
                    if start:
                        args["start_char"] = start
                    part = self.client.call(self.ctx, "get_document_unit", args)
                    parts.append(part.get("text") or "")
                    if not part.get("truncated") or part.get("next_start_char") is None:
                        break
                    start = int(part["next_start_char"])
            except Exception as e:
                log.info("보고서 원문 %s/%s를 읽지 못했습니다(작업 %s): %s", version, unit_id, self.ctx.job_id,
                         type(e).__name__)
                raise _Problem(f"원문 쪽 {unit_id}를 읽지 못했습니다") from None
            self.units[key] = "".join(parts)
        return self.units[key]

    # ---- chart ----

    def chart(self, b: dict[str, Any]) -> dict[str, Any]:
        chart_id = str(b.get("chartId") or "")
        if chart_id not in {o["id"] for o in self.scope.chart_options}:
            raise _Problem(f"차트 목록에 없는 차트입니다: {chart_id}")
        built, _ = build_charts(self.ctx, [chart_id], self.scope.chart_options, self.charts)
        if not built:
            raise _Problem(f"차트를 만들지 못했습니다: {chart_id}")
        return {k: built[0][k] for k in ("panel", "args", "spec", "cites")}

    # ---- calc ----

    def calc(self, b: dict[str, Any]) -> dict[str, Any]:
        inputs, values, units = [], [], set()
        for cell in b.get("inputs") or []:
            line = cell_line(self.scope, str(cell.get("cardId")), int(cell.get("r", -1)), int(cell.get("c", -1)))
            if line is None or line.get("value") is None:
                raise _Problem(f"계산 값은 묶음 표 카드의 셀이어야 합니다: {cell.get('cardId')} 행 {cell.get('r')} "
                               f"열 {cell.get('c')}")
            unit = line.get("unit") or ""
            values.append(float(line["value"]))
            units.add(unit)
            inputs.append({"label": line.get("label"), "period": line.get("period"), "value": line["value"],
                           "display": value_text(float(line["value"]), unit)})
        if len(units) > 1:
            raise _Problem("단위가 다른 값끼리 계산할 수 없습니다")
        try:
            value, display = compute_calc(str(b.get("op")), values, unit=units.pop() if units else MONEY)
        except ValueError as e:
            raise _Problem(f"계산할 수 없습니다: {e}") from None
        return {"value": value, "display": display, "inputs": inputs}


class _Problem(Exception):
    pass


def _fold(text: str) -> str:
    return _SPACE.sub(" ", text).strip()


def fill_blocks(ctx: JobContext, draft: Draft, scope: Scope, client: RetrievalClient,
                charts: ChartSource | None) -> tuple[list[dict[str, Any]], list[str]]:
    """(채운 장 목록, 틀린 곳). 장은 {heading, blocks}이고 블록은 LLM 칸에 `filled`·`evidenceNo`를 더한 것이다."""
    filler = _Filler(ctx, scope, client, charts)
    problems: list[str] = []
    seen: set[str] = set()
    evidence_no = 0
    sections: list[dict[str, Any]] = []
    for si, section in enumerate(draft.sections):
        blocks = []
        for bi, raw in enumerate(section.blocks):
            b = {k: v for k, v in raw.items() if k not in ("filled", "evidenceNo")}
            bid = str(b.get("id") or f"장{si + 1}-블록{bi + 1}")
            if not b.get("id"):
                problems.append(f"{bid}: 블록에 id가 없습니다")
            elif bid in seen:
                problems.append(f"{bid}: 블록 id가 겹칩니다")
            seen.add(bid)
            kind = b.get("type")
            if kind in EVIDENCE_TYPES:
                try:
                    b["filled"] = getattr(filler, kind)(b)
                except _Problem as e:
                    problems.append(f"{bid}: {e}")
                except (TypeError, ValueError, KeyError) as e:
                    problems.append(f"{bid}: 블록 칸이 맞지 않습니다: {e}")
                else:
                    evidence_no += 1
                    b["evidenceNo"] = evidence_no
            elif kind not in TEXT_TYPES:
                problems.append(f"{bid}: 모르는 블록 종류입니다: {kind}")
            blocks.append(b)
        sections.append({"heading": section.heading, "blocks": blocks})
    return sections, problems
