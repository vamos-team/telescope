"""카드 구성(`CARD_PLAN`) 파이프라인: ① interpret → ② gather → ③ select → ④ build (설계 5장)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from job_shell.jobs.pipeline import JobContext, PipelineError

from card_plan.build import build
from card_plan.gather import CardPlanSources, gather
from card_plan.interpret import NoCompany, interpret
from card_plan.llm import LLM
from card_plan.select import select

# retrieval stores/duckdb/grid.py ACCOUNTS의 키. agent는 retrieval 코드를 불러오지 않으므로 옮겨 둔다. 그쪽이 바뀌면 함께 바꾼다.
ACCOUNTS = ["revenue", "op_income", "pretax_income", "net_income", "cogs", "sga", "depreciation", "interest_expense",
            "ppe_depreciation", "ocf", "investing_cf", "financing_cf", "capex", "total_assets", "total_liabilities",
            "total_equity", "current_assets", "current_liabilities", "cash", "ppe", "borrowings"]
NO_COMPANY = "문장에서 회사(SKT, KT, LG유플러스, SK브로드밴드)를 찾지 못했습니다."


def make_card_plan_pipeline(llm: LLM, sources: CardPlanSources,
                            accounts: list[str]) -> Callable[[JobContext, dict[str, Any]], dict[str, Any]]:
    def card_plan(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
        as_of = ctx.as_of_date
        if as_of is None:
            raise PipelineError("기준 시점이 없습니다.")
        prompt = (payload.get("prompt") or "").strip()
        try:
            interp = interpret(llm, prompt, as_of, accounts)
        except NoCompany:
            return {"cards": [], "links": [], "meta": {"warnings": [NO_COMPANY], "droppedPicks": 0, "skippedExisting": 0}}
        candidates, warnings = gather(ctx, payload, interp, prompt, sources)
        picks = select(llm, prompt, candidates)
        return build(candidates, picks, payload.get("canvas"), as_of, warnings)

    return card_plan
