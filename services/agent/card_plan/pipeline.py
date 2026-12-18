"""카드 구성(`CARD_PLAN`) 파이프라인: ① interpret → ② 도구 호출 루프 → ③ verify (설계 5장, #615)."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from typing import Any

from job_shell.jobs.pipeline import JobContext, PipelineError

from analysis.retrieval import RetrievalClient
from card_plan.interpret import AboutProduct, NoCompany, interpret
from card_plan.llm import LLM, ToolLLM, system_prompt
from card_plan.loop import run_loop
from card_plan.telemetry import begin_llm_usage, end_llm_usage
from card_plan.tools import Search, Toolbox
from card_plan.verify import verify

# retrieval stores/duckdb/grid.py ACCOUNTS의 키. agent는 retrieval 코드를 불러오지 않으므로 옮겨 둔다. 그쪽이 바뀌면 함께 바꾼다.
ACCOUNTS = ["revenue", "op_income", "pretax_income", "net_income", "cogs", "sga", "depreciation", "interest_expense",
            "ppe_depreciation", "ocf", "investing_cf", "financing_cf", "capex", "total_assets", "total_liabilities",
            "total_equity", "current_assets", "current_liabilities", "cash", "ppe", "borrowings"]
NO_COMPANY = "문장에서 회사(SKT, KT, LG유플러스, SK브로드밴드)를 찾지 못했습니다."
# 서비스·Stella·캔버스를 묻는 문장의 답(#1036). 제작 주체와 팀원 이름이 빠지거나 바뀌지 않게 LLM이 쓰지 않고 코드가 그대로 낸다
TEAM = "team VAMOS(김준영, 성민기, 윤혜정, 주윤겸, 안중범, 임진섭)"
# 이 답을 낼 때는 자료를 찾지 않는다. 한 문장에 자료 요청이 섞여 있었으면 조용히 버려지므로 다시 입력하라고 알린다
ASK_AGAIN = " 자료 요청은 따로 입력해 주세요."
ABOUT_ANSWERS = {
    "service": f"TELESCOPE는 {TEAM}가 제작한 서비스입니다. "
               f"Stella는 TELESCOPE 캔버스에서 문장에 맞는 공시 표·문서·뉴스를 찾아 카드로 놓는 AI 에이전트입니다.{ASK_AGAIN}",
    "canvas": f"캔버스와 캔버스 협업 기능은 고객사 SKT의 기획안이 아니라, TELESCOPE를 제작한 {TEAM}가 직접 기획하고 개발한 기능입니다.{ASK_AGAIN}",
}
NO_DATA_VERSION = "활성 데이터 판이 없어 공시 표·시각화를 찾지 않았습니다."
log = logging.getLogger(__name__)


def _canvas_cards(canvas: dict[str, Any] | None) -> list[dict[str, Any]]:
    keep = ("kind", "tableId", "docId", "documentId", "panel")
    return [{k: c[k] for k in keep if k in c} for c in (canvas or {}).get("cards") or [] if isinstance(c, dict)]


def make_card_plan_pipeline(llm: LLM, tool_llm: ToolLLM, client: RetrievalClient, accounts: list[str],
                            search: Search | None = None,
                            live_news: bool = False) -> Callable[[JobContext, dict[str, Any]], dict[str, Any]]:
    """live_news: 네이버 뉴스 검색 도구(search_news_live)를 줄지(#765). research가 네이버 기사 카드를 고르기로 저장할 때 켠다."""
    def card_plan(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
        usage, usage_token = begin_llm_usage(ctx.job_id)
        try:
            return _run_card_plan(ctx, payload)
        finally:
            end_llm_usage(usage_token)
            log.info(
                "CARD_PLAN LLM_USAGE job_id=%s calls=%d seconds=%.3f input_tokens=%d output_tokens=%d",
                ctx.job_id, usage.calls, usage.seconds, usage.input_tokens, usage.output_tokens,
            )

    def _run_card_plan(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
        started = time.perf_counter()
        as_of = ctx.as_of_date
        if as_of is None:
            raise PipelineError("기준 시점이 없습니다.")
        prompt = (payload.get("prompt") or "").strip()
        interpret_started = time.perf_counter()
        try:
            interp = interpret(llm, prompt, as_of, accounts)
        except AboutProduct as e:
            log.info("CARD_PLAN job_id=%s status=about_%s total_seconds=%.3f", ctx.job_id, e.topic, time.perf_counter() - started)
            return {"cards": [], "links": [], "meta": {"warnings": [ABOUT_ANSWERS[e.topic]], "droppedPicks": 0,
                                                       "skippedExisting": 0, "toolCalls": 0}}
        except NoCompany:
            interpret_seconds = time.perf_counter() - interpret_started
            log.info("CARD_PLAN job_id=%s status=no_company interpret_seconds=%.3f total_seconds=%.3f",
                     ctx.job_id, interpret_seconds, time.perf_counter() - started)
            return {"cards": [], "links": [], "meta": {"warnings": [NO_COMPANY], "droppedPicks": 0,
                                                       "skippedExisting": 0, "toolCalls": 0}}
        interpret_seconds = time.perf_counter() - interpret_started
        warnings = [] if ctx.data_version is not None else [NO_DATA_VERSION]
        toolbox = Toolbox(ctx, payload, client, interp, search, live_news)
        user = json.dumps({"prompt": prompt, "as_of_date": as_of.isoformat(), "companies": interp.companies,
                           "periods": interp.periods, "accounts": interp.accounts, "keywords": interp.keywords,
                           "canvas_cards": _canvas_cards(payload.get("canvas"))}, ensure_ascii=False)
        loop_started = time.perf_counter()
        result = run_loop(tool_llm, system_prompt("agent"), user, toolbox)
        loop_seconds = time.perf_counter() - loop_started
        verify_started = time.perf_counter()
        verified = verify(result.plan, toolbox.ledger, payload, interp, as_of, ctx.data_version is not None, warnings)
        verify_seconds = time.perf_counter() - verify_started
        tool_stats = {name: {"calls": toolbox.tool_counts[name], "seconds": round(toolbox.tool_seconds[name], 3)}
                      for name in sorted(toolbox.tool_counts)}
        log.info(
            "CARD_PLAN job_id=%s status=completed interpret_seconds=%.3f loop_seconds=%.3f "
            "tool_calls=%d tool_stats=%s verify_seconds=%.3f "
            "total_seconds=%.3f forced=%s",
            ctx.job_id, interpret_seconds, loop_seconds, result.calls, tool_stats, verify_seconds, time.perf_counter() - started, result.forced,
        )
        return verified

    return card_plan
