"""보고서 에이전트 도구(docs/ai/agent-report.md 6.3).

- 조회 도구는 묶음 카드가 가리키는 자료만 연다. 허용 목록(`Scope`) 밖 ID는 retrieval을 부르지 않고 `OUT_OF_BUNDLE`을 돌려준다.
  범위(기준 시점·판·허용 문서)는 연결 헤더(`RetrievalClient.call`의 ctx)로도 한 번 더 막힌다.
- 뉴스는 제목·요약만 준다(본문은 외부 LLM에 보내지 않는다). 요약·애널리스트 카드의 글은 주지 않는다.
- `calculate`는 묶음 표 카드의 셀 값(억원으로 펼친 값)으로 코드가 계산한다.
- 도구 오류는 작업을 실패시키지 않고 `{"error": ...}`로 LLM에 돌려준다.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from job_shell.jobs.pipeline import JobContext

from analysis.retrieval import RetrievalClient, RetrievalError
from card_plan.tools import _clip, _fn
from report.calc import OPS, compute_calc
from report.scope import Scope, bundle_cards_view

log = logging.getLogger(__name__)

SUBMIT = "submit_report"
OUT_OF_BUNDLE = {"error": "OUT_OF_BUNDLE", "message": "묶음 카드가 가리키는 자료만 열 수 있습니다. list_bundle_cards를 보세요."}
DEFAULT_TABLE_ROWS = 120

_STR = {"type": "string"}
_INT = {"type": "integer"}
_DOC_ID = {"type": "string", "description": "list_bundle_cards의 documentVersionId"}
_CELL = {"type": "object", "properties": {"cardId": _STR, "r": _INT, "c": _INT}, "required": ["cardId", "r", "c"]}

BLOCK = {"type": "object", "description": (
    "블록. 모든 블록에 id(보고서 안에서 유일, 예 b1)와 type. "
    "text: text(문단, 숫자는 근거 블록에 있는 값만, 근거는 [[블록 id]]로 가리킨다). "
    "table: cardId(표 카드), rows, cols(보일 행·열 번호), highlight[{r,c}], caption. "
    "quote: cardId(공용 문서 카드), unitId, phrase(원문 그대로의 구절), caption. "
    "chart: chartId(차트 목록의 id), caption. "
    "calc: op(ratio·diff·growth·sum), inputs[{cardId,r,c}], caption. "
    "note: text(확인하지 못한 것).")}

SUBMIT_SPEC = _fn(SUBMIT, (
    "보고서를 내고 작업을 마칩니다. 확인에서 틀린 곳이 나오면 그 목록을 돌려받고 고쳐서 다시 냅니다(2번까지). "
    "장은 6개, 블록은 모두 24개까지입니다. 숫자는 근거 블록(table·calc·chart)에서만 나옵니다."),
    {"title": {"type": "string", "description": "보고서 결론을 요약한 제목, 45자 이내, 메모를 옮기지 않는다"},
     "lead": {"type": "string", "description": "결론 요약 두세 문장"},
     "sections": {"type": "array", "items": {"type": "object", "properties": {
         "heading": _STR, "blocks": {"type": "array", "items": BLOCK}}, "required": ["heading", "blocks"]}},
     "notes": {"type": "array", "items": _STR}},
    ["title", "lead", "sections"])

SPECS = [
    _fn("list_bundle_cards", "이 보고서의 묶음 카드를 봅니다. 메모 글이 주제와 장 구성을 정합니다. 표·문서·뉴스 카드의 ID로 "
        "자료를 엽니다. 요약·애널리스트 카드는 종류만 보입니다.", {}, []),
    _fn("get_filing_table", "묶음 표 카드의 공시 표를 읽습니다. 값은 원 단위 원본이고 단위는 unit에 있습니다.",
        {"table_id": {"type": "string", "description": "표 카드의 tableId"}, "max_rows": _INT}, ["table_id"]),
    _fn("get_document_table", "묶음 문서 카드의 원문 표 하나를 읽습니다.",
        {"table_id": {"type": "string", "description": "'{문서 키}#t{번호}' 모양"}, "max_rows": _INT}, ["table_id"]),
    _fn("list_document_units", "묶음 문서 카드의 본문 단위 목차를 봅니다(IR은 쪽 p3, 공시는 절 s12).",
        {"document_version_id": _DOC_ID}, ["document_version_id"]),
    _fn("get_document_unit", "본문 단위 하나를 읽습니다. 길면 next_start_char를 start_char에 넣어 이어 읽습니다. quote 블록의 "
        "phrase는 여기서 읽은 글을 그대로 옮깁니다.",
        {"document_version_id": _DOC_ID, "unit_id": _STR, "start_char": _INT}, ["document_version_id", "unit_id"]),
    _fn("find_in_document", "묶음 문서 카드의 본문에서 낱말이 나오는 곳을 찾습니다.",
        {"document_version_id": _DOC_ID, "keywords": {"type": "array", "items": _STR}},
        ["document_version_id", "keywords"]),
    _fn("get_news_articles", "묶음 뉴스 카드의 기사 제목과 요약을 봅니다. 뉴스는 원문 인용(quote)을 할 수 없습니다.",
        {"article_ids": {"type": "array", "items": {"type": "string", "description": "뉴스 카드의 articleId"}}},
        ["article_ids"]),
    _fn("calculate", "묶음 표 카드의 셀로 계산합니다. ratio a/b×100, diff a−b, growth (a−b)/|b|×100, sum 합. "
        "결과 display를 글에 그대로 씁니다.",
        {"op": {"type": "string", "enum": list(OPS)}, "inputs": {"type": "array", "items": _CELL}}, ["op", "inputs"]),
]


class ReportToolbox:
    """도구 하나를 실행하고 결과 글을 돌려준다. 조회 도구 호출 수(`calls`)를 센다."""

    def __init__(self, ctx: JobContext, scope: Scope, client: RetrievalClient) -> None:
        self.ctx = ctx
        self.scope = scope
        self.client = client
        self.calls = 0
        self.tool_counts: dict[str, int] = {}

    def specs(self) -> list[dict[str, Any]]:
        return [*SPECS, SUBMIT_SPEC]

    def run(self, name: str, raw_args: str) -> str:
        try:
            args = json.loads(raw_args or "{}")
            if not isinstance(args, dict):
                raise ValueError
        except ValueError:
            return _clip({"error": "BAD_ARGUMENTS", "message": "인자가 JSON 객체가 아닙니다."})
        handler = getattr(self, f"_t_{name}", None)
        if handler is None or name == SUBMIT:
            return _clip({"error": "UNKNOWN_TOOL", "message": f"쓸 수 없는 도구입니다: {name}"})
        self.calls += 1
        self.tool_counts[name] = self.tool_counts.get(name, 0) + 1
        try:
            return _clip(handler(args))
        except RetrievalError as e:
            return _clip({"error": e.code, "message": e.body.get("message")})
        except (KeyError, TypeError, ValueError) as e:
            return _clip({"error": "BAD_ARGUMENTS", "message": f"인자가 맞지 않습니다: {e}"})
        except Exception as e:  # 시간 초과·연결 오류: 작업을 멈추지 않고 LLM에 알린다
            log.warning("보고서 도구 %s 실패(작업 %s): %s", name, self.ctx.job_id, type(e).__name__)
            return _clip({"error": "UNAVAILABLE", "message": "조회하지 못했습니다. 다른 도구나 인자로 이어 가세요."})

    def _call(self, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        return self.client.call(self.ctx, tool, args)

    def _t_list_bundle_cards(self, a: dict[str, Any]) -> Any:
        return {"cards": bundle_cards_view(self.scope), "companies": self.scope.companies}

    def _t_get_filing_table(self, a: dict[str, Any]) -> Any:
        table_id = str(a["table_id"])
        if table_id not in self.scope.table_ids:
            return OUT_OF_BUNDLE
        t = self._call("get_filing_table", {"table_id": table_id,
                                            "max_rows": int(a.get("max_rows") or DEFAULT_TABLE_ROWS)})
        return {"table_id": t.get("table_id"), "company": t.get("company"), "title": t.get("title"),
                "rcept_date": t.get("rcept_date"), "period": t.get("period"), "unit": t.get("unit"),
                "cols": [{"c": c["c"], "name": c["name"]} for c in t.get("cols") or []],
                "rows": [{"r": r["r"], "label": r["label"], "values": r.get("values")} for r in t.get("rows") or []],
                "total_rows": t.get("total_rows"), "truncated": t.get("truncated")}

    def _version_ok(self, version_id: Any) -> bool:
        return str(version_id) in self.scope.doc_versions

    def _t_get_document_table(self, a: dict[str, Any]) -> Any:
        args: dict[str, Any] = {"table_id": str(a["table_id"])}
        if a.get("max_rows"):
            args["max_rows"] = int(a["max_rows"])
        t = self._call("get_document_table", args)
        # 원문 표 번호에는 문서 버전이 없어 결과로 확인한다. 묶음 밖 문서의 표는 돌려주지 않는다
        if not self._version_ok(t.get("document_version_id")):
            return OUT_OF_BUNDLE
        return {k: t.get(k) for k in ("table_id", "document_version_id", "period", "published_date", "page", "title",
                                      "unit", "rows", "total_rows", "truncated")}

    def _t_list_document_units(self, a: dict[str, Any]) -> Any:
        if not self._version_ok(a["document_version_id"]):
            return OUT_OF_BUNDLE
        return self._call("list_document_units", {"document_version_id": str(a["document_version_id"])})

    def _t_get_document_unit(self, a: dict[str, Any]) -> Any:
        if not self._version_ok(a["document_version_id"]):
            return OUT_OF_BUNDLE
        args = {"document_version_id": str(a["document_version_id"]), "unit_id": str(a["unit_id"])}
        if a.get("start_char"):
            args["start_char"] = int(a["start_char"])
        return self._call("get_document_unit", args)

    def _t_find_in_document(self, a: dict[str, Any]) -> Any:
        if not self._version_ok(a["document_version_id"]):
            return OUT_OF_BUNDLE
        return self._call("find_in_document", {"document_version_id": str(a["document_version_id"]),
                                               "keywords": [str(k) for k in a["keywords"]]})

    def _t_get_news_articles(self, a: dict[str, Any]) -> Any:
        ids = [str(i) for i in a["article_ids"]]
        if not ids or any(i not in self.scope.news_ids for i in ids):
            return OUT_OF_BUNDLE
        got = self._call("get_news_articles", {"article_ids": ids})
        # 본문(body_text)은 받아도 넘기지 않는다
        return {"articles": [{"article_id": art.get("article_id"), "title": art.get("title"),
                              "summary": art.get("description"), "published_date": art.get("published_date")}
                             for art in got.get("articles") or []]}

    def _t_calculate(self, a: dict[str, Any]) -> Any:
        values, units = [], set()
        for cell in a["inputs"]:
            line = cell_line(self.scope, str(cell["cardId"]), int(cell["r"]), int(cell["c"]))
            if line is None or line.get("value") is None:
                return {"error": "NO_CELL", "message": f"묶음 표 카드 {cell['cardId']}에 행 {cell['r']}·열 {cell['c']} 값이 없습니다."}
            values.append(float(line["value"]))
            units.add(line.get("unit") or "")
        if len(units) > 1:
            return {"error": "UNIT_MISMATCH", "message": "단위가 다른 값끼리 계산할 수 없습니다."}
        try:
            value, display = compute_calc(str(a["op"]), values, unit=units.pop() if units else "억원")
        except ValueError as e:
            return {"error": "BAD_CALC", "message": str(e)}
        return {"value": value, "display": display}


def cell_line(scope: Scope, card_id: str, row: int, col: int) -> dict[str, Any] | None:
    """묶음 표 카드의 셀 근거 줄(억원으로 펼친 값). 없으면 None."""
    for line in scope.lines.values():
        if line.get("cardId") == card_id and line.get("row") == row and line.get("col") == col:
            return line
    return None
