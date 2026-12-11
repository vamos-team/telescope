"""보고서 에이전트(`REPORT`) 파이프라인(docs/ai/agent-report.md 6장, ai-contract 2.21).

① 범위(`build_scope`) → ②·③ 도구 호출 반복(`run_report_loop`) → ④ 블록 채우기와 확인(`fill_blocks` + `verify`)
→ ⑤ 부록·바탕 묶음(`appendix_of`) → 계약 2.21 모양.
참고 의견(`opinions`)은 LLM이 보지 않고 루프 결과도 쓰지 않는다. 그래서 ① 뒤에 다른 스레드에서 ②~④와 함께 돌린다(#869).
"""

from __future__ import annotations

import contextvars
import json
import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from job_shell.jobs.pipeline import JobContext, PipelineError

from analysis import companies
from analysis.retrieval import RetrievalClient
from analyst.core import PredictLevers
from card_plan.llm import ToolLLM
from card_plan.telemetry import begin_llm_usage, end_llm_usage
from report.appendix import appendix_of
from report.fill import fill_blocks
from report.names import card_names
from report.loop import Draft, LoopResult, run_report_loop
from report.opinion import BuildInput, opinions
from report.scope import Scope, build_scope, bundle_cards_view
from report.tools import ReportToolbox
from report.verify import verify
from summary.expand import SummarySources

log = logging.getLogger(__name__)

SCHEMA_VERSION = 1
FAILED_MESSAGE = "보고서를 만들지 못했습니다. 잠시 뒤 다시 시도하세요."
FORCED_WARNING = "조회 상한에 닿아 그때까지 읽은 자료로 보고서를 썼습니다."
PROMPT_DIR = Path(__file__).parent / "prompts"

Pipeline = Callable[[JobContext, dict[str, Any]], dict[str, Any]]


def system_prompt() -> str:
    common = (PROMPT_DIR / "system.md").read_text(encoding="utf-8").strip()
    body = (PROMPT_DIR / "agent.md").read_text(encoding="utf-8").strip()
    return companies.fill_industry(f"{common}\n\n{body}\n")  # 업종 자리(#917)


def _user_message(ctx: JobContext, payload: dict[str, Any], scope: Scope) -> str:
    return json.dumps({
        "bundle_name": payload.get("bundle_name") or scope.bundle.name,
        "as_of_date": ctx.as_of_date.isoformat() if ctx.as_of_date else None,
        "quarter": (payload.get("canvas") or {}).get("quarter"),
        "cards": bundle_cards_view(scope),
        "chart_options": [{"id": o["id"], "name": o.get("name")} for o in scope.chart_options],
    }, ensure_ascii=False, default=str)


def make_report_pipeline(tool_llm: ToolLLM, client: RetrievalClient, sources: SummarySources, build_input: BuildInput,
                         predict_levers: PredictLevers) -> Pipeline:
    def report(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
        usage, usage_token = begin_llm_usage(ctx.job_id)
        try:
            return _run(ctx, payload)
        finally:
            end_llm_usage(usage_token)
            log.info("REPORT LLM_USAGE job_id=%s calls=%d seconds=%.3f input_tokens=%d output_tokens=%d",
                     ctx.job_id, usage.calls, usage.seconds, usage.input_tokens, usage.output_tokens)

    def _run(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
        as_of = ctx.as_of_date
        if as_of is None:
            raise PipelineError("기준 시점이 없습니다.")
        scope = build_scope(ctx, payload, sources)
        # 참고 의견은 모델 서버를 회사마다 불러 오래 걸린다. 루프와 동시에 돌리고 결과는 루프 뒤에 받는다.
        # 컨텍스트(LLM 사용량 집계 등)를 그대로 넘긴다. 루프가 실패하면 기다리지 않고 버린다
        pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="report-opinions")
        try:
            pending = pool.submit(contextvars.copy_context().run, opinions, ctx, payload, scope.companies,
                                  build_input, predict_levers)
            result, sections = _write(ctx, payload, scope)
            boxes, skipped = pending.result()
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        appendix, basis, ai_cards = appendix_of(scope, sections, card_names(ctx, scope, client, sources))
        warnings = list(scope.warnings) + ([FORCED_WARNING] if result.forced else [])
        log.info("보고서를 만들었습니다(작업 %s): 장 %d, 조회 %d회, 다시 제출 %d회", ctx.job_id, len(sections),
                 result.calls, result.resubmits)
        return {
            "schemaVersion": SCHEMA_VERSION,
            "report": {
                "title": result.draft.title,
                "lead": result.draft.lead,
                "bundle": {"name": payload.get("bundle_name") or scope.bundle.name,
                           "cardIds": list(scope.bundle.card_ids), "memoCardIds": list(scope.bundle.memo_ids)},
                "quarter": (payload.get("canvas") or {}).get("quarter"),
                "asOfDate": as_of.isoformat(),
                "sections": sections,
                "notes": list(result.draft.notes),
                "opinions": boxes,
                "opinionsSkippedReason": skipped,
                "aiCards": ai_cards,
                "appendix": appendix,
                "basis": basis,
            },
            "meta": {"warnings": warnings, "resubmits": result.resubmits, "toolCalls": result.calls,
                     "forced": result.forced},
        }

    def _write(ctx: JobContext, payload: dict[str, Any], scope: Scope) -> tuple[LoopResult, list[dict[str, Any]]]:
        """도구 호출 반복으로 초안을 받아 확인을 통과한 장 목록과 함께 돌려준다. 초안이 없으면 PipelineError."""
        as_of = ctx.as_of_date
        toolbox = ReportToolbox(ctx, scope, client)
        accepted: dict[str, list[dict[str, Any]]] = {}

        def check(draft: Draft) -> list[str]:
            sections, problems = fill_blocks(ctx, draft, scope, client, sources.charts)
            # 블록 자리가 틀렸으면 숫자 확인은 그 블록 값이 없어 헛걸리므로 다음 제출에서 본다
            if not problems:
                problems = verify(draft, sections, scope, as_of)
            accepted["sections"] = sections
            return problems

        try:
            result = run_report_loop(tool_llm, system_prompt(), _user_message(ctx, payload, scope), toolbox, check)
        except PipelineError:
            raise
        except Exception as e:  # 공급자 오류·시간 초과. 문구는 화면에 보이므로 정해진 글로 바꾼다
            log.warning("보고서 LLM 호출 실패(작업 %s): %s", ctx.job_id, type(e).__name__)
            raise PipelineError(FAILED_MESSAGE) from None
        if result.draft is None:
            raise PipelineError(FAILED_MESSAGE)
        return result, accepted["sections"]

    return report
