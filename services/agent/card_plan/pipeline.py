"""카드 구성(`CARD_PLAN`) 파이프라인: ① interpret → ② 도구 호출 루프 → ③ verify (설계 5장, #615)."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from job_shell.jobs.pipeline import JobContext, PipelineError

from analysis.retrieval import RetrievalClient
from card_plan.interpret import NoCompany, interpret
from card_plan.llm import LLM, ToolLLM, system_prompt
from card_plan.loop import run_loop
from card_plan.tools import Search, Toolbox
from card_plan.verify import verify

# retrieval stores/duckdb/grid.py ACCOUNTS의 키. agent는 retrieval 코드를 불러오지 않으므로 옮겨 둔다. 그쪽이 바뀌면 함께 바꾼다.
ACCOUNTS = ["revenue", "op_income", "pretax_income", "net_income", "cogs", "sga", "depreciation", "interest_expense",
            "ppe_depreciation", "ocf", "investing_cf", "financing_cf", "capex", "total_assets", "total_liabilities",
            "total_equity", "current_assets", "current_liabilities", "cash", "ppe", "borrowings"]
NO_COMPANY = "문장에서 회사(SKT, KT, LG유플러스, SK브로드밴드)를 찾지 못했습니다."
NO_DATA_VERSION = "활성 데이터 판이 없어 공시 표·시각화를 찾지 않았습니다."


def _canvas_cards(canvas: dict[str, Any] | None) -> list[dict[str, Any]]:
    keep = ("kind", "tableId", "docId", "documentId", "panel")
    return [{k: c[k] for k in keep if k in c} for c in (canvas or {}).get("cards") or [] if isinstance(c, dict)]


def make_card_plan_pipeline(llm: LLM, tool_llm: ToolLLM, client: RetrievalClient, accounts: list[str],
                            search: Search | None = None) -> Callable[[JobContext, dict[str, Any]], dict[str, Any]]:
    def card_plan(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
        as_of = ctx.as_of_date
        if as_of is None:
            raise PipelineError("기준 시점이 없습니다.")
        prompt = (payload.get("prompt") or "").strip()
        try:
            interp = interpret(llm, prompt, as_of, accounts)
        except NoCompany:
            return {"cards": [], "links": [], "meta": {"warnings": [NO_COMPANY], "droppedPicks": 0,
                                                       "skippedExisting": 0, "toolCalls": 0}}
        warnings = [] if ctx.data_version is not None else [NO_DATA_VERSION]
        toolbox = Toolbox(ctx, payload, client, interp, search)
        user = json.dumps({"prompt": prompt, "as_of_date": as_of.isoformat(), "companies": interp.companies,
                           "periods": interp.periods, "keywords": interp.keywords,
                           "canvas_cards": _canvas_cards(payload.get("canvas"))}, ensure_ascii=False)
        result = run_loop(tool_llm, system_prompt("agent"), user, toolbox)
        return verify(result.plan, toolbox.ledger, payload, interp, as_of, ctx.data_version is not None, warnings)

    return card_plan
