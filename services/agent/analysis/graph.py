"""그래프 조립(설계 문서 5장).

expand → compute → extract_claims → search → judge(주장마다 Send) → decide
decide에서 다시 찾을 주장이 있으면 search로 간다. 없으면 부족 주장 중 숫자 근거 후보가 있는 것을
estimate(분해추정, 주장마다 Send, #497)로 보낸 뒤 write → verify로 간다. 추정할 주장이 없으면 바로 write로 간다.
"""

import time
from functools import partial
from typing import Any

from job_shell.jobs.pipeline import JobContext, PipelineError, PipelineFn
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from analysis.common import resolve_line
from analysis.llm import LLM
from analysis.nodes.claims import extract_claims
from analysis.nodes.compute import compute
from analysis.nodes.estimate import MAX_ESTIMATES, estimable, estimate
from analysis.nodes.expand import expand
from analysis.nodes.judge import DEADLINE_WARNING, judge
from analysis.nodes.search import near_cards, search
from analysis.nodes.verify import verify
from analysis.nodes.write import write
from analysis.sources import Sources
from analysis.state import MAX_RETRIES, AnalysisState

# 판정 회차의 동시 호출 수와 전체 실행 시간 상한은 [미정](설계 문서 11장). 상한은 기본으로 두지 않는다
DEFAULT_MAX_CONCURRENCY = 4


def retry_ids(state: AnalysisState) -> list[str]:
    """다시 찾을 주장(5.5): 부족 + 다시 찾은 횟수 3 미만 + 아직 쓰지 않은 새 검색어."""
    out = []
    for cid in state.get("order") or []:
        c = state["claims"][cid]
        if c["verdict"] == "부족" and c["retries"] < MAX_RETRIES and c["nextQuery"] and c["nextQuery"] not in c["queries"]:
            out.append(cid)
    return out


def _decide(state: AnalysisState, deadline_seconds: float | None) -> dict[str, Any]:
    pending = retry_ids(state)
    if pending and deadline_seconds is not None and time.monotonic() - state["started"] > deadline_seconds:
        return {"pending": [], "warnings": [DEADLINE_WARNING]}
    return {"pending": pending}


def _to_judges(state: AnalysisState, deadline_seconds: float | None = None) -> list[Send] | str:
    pending = state.get("pending") or []
    if not pending:
        return "write"
    user_input = state["payload"].get("user_input")
    links = (state["payload"].get("canvas") or {}).get("links") or []
    lines = state.get("lines") or {}
    # 판정 노드가 시작할 때 상한을 다시 본다. 한 회차가 동시 호출 수보다 많아 여러 묶음으로 나뉘어도 뒤 묶음은 멈춘다
    deadline_at = None if deadline_seconds is None else state["started"] + deadline_seconds
    sends: list[Send] = []
    for cid in pending:
        claim = state["claims"][cid]
        near = near_cards(claim, links)
        chunk_texts = claim.get("chunkTexts") or {}
        claim_lines: dict[str, dict[str, Any]] = {}
        for c in claim["candidates"]:
            resolved = resolve_line(lines[c], card_id=claim.get("cardId"), near=near, lines=lines)
            if c in chunk_texts:
                resolved = {**resolved, "text": chunk_texts[c]}
            claim_lines[c] = resolved
        sends.append(Send("judge", {"claim": claim, "lines": claim_lines, "userInput": user_input,
                                    "deadlineAt": deadline_at}))
    return sends


def _claim_lines(state: AnalysisState, claim: dict[str, Any]) -> dict[str, dict[str, Any]]:
    links = (state["payload"].get("canvas") or {}).get("links") or []
    lines = state.get("lines") or {}
    near = near_cards(claim, links)
    return {c: resolve_line(lines[c], card_id=claim.get("cardId"), near=near, lines=lines)
            for c in claim["candidates"] if c in lines}


def _after_decide(state: AnalysisState, deadline_seconds: float | None = None) -> str | list[Send]:
    """다시 찾을 주장이 있으면 search. 없으면 분해추정할 주장마다 estimate, 그것도 없으면 write."""
    if state.get("pending"):
        return "search"
    deadline_at = None if deadline_seconds is None else state["started"] + deadline_seconds
    sends: list[Send] = []
    for cid in state.get("order") or []:
        claim = state["claims"][cid]
        lines = _claim_lines(state, claim)
        if estimable(claim, lines) and len(sends) < MAX_ESTIMATES:
            sends.append(Send("estimate", {"claim": claim, "lines": lines, "userInput": state["payload"].get("user_input"),
                                           "deadlineAt": deadline_at}))
    return sends or "write"


def build_graph(llm: LLM, sources: Sources, deadline_seconds: float | None = None):
    g = StateGraph(AnalysisState)
    g.add_node("expand", partial(expand, sources=sources))
    g.add_node("compute", compute)
    g.add_node("extract_claims", partial(extract_claims, llm=llm, sources=sources))
    g.add_node("search", partial(search, sources=sources, deadline_seconds=deadline_seconds))
    g.add_node("judge", partial(judge, llm=llm))
    g.add_node("decide", partial(_decide, deadline_seconds=deadline_seconds))
    g.add_node("estimate", partial(estimate, llm=llm))
    g.add_node("write", partial(write, llm=llm))
    g.add_node("verify", verify)

    g.add_edge(START, "expand")
    g.add_edge("expand", "compute")
    g.add_edge("compute", "extract_claims")
    g.add_conditional_edges("extract_claims", lambda s: "search" if s.get("pending") else "write", ["search", "write"])
    g.add_conditional_edges("search", partial(_to_judges, deadline_seconds=deadline_seconds), ["judge", "write"])
    g.add_edge("judge", "decide")
    g.add_conditional_edges("decide", partial(_after_decide, deadline_seconds=deadline_seconds),
                            ["search", "estimate", "write"])
    g.add_edge("estimate", "write")
    g.add_edge("write", "verify")
    g.add_edge("verify", END)
    return g.compile()


def make_analysis_pipeline(
    llm: LLM,
    sources: Sources,
    max_concurrency: int = DEFAULT_MAX_CONCURRENCY,
    deadline_seconds: float | None = None,
) -> PipelineFn:
    """job-shell에 등록할 ANALYSIS 파이프라인 함수를 만든다. 등록(PIPELINE_ENTRYPOINT)은 LLM 공급자가 정해진 뒤 한다."""
    graph = build_graph(llm, sources, deadline_seconds)
    # 단계 수: 앞 3 + 회차마다 (search, judge, decide) × (첫 회차 + 다시 찾기 3번) + estimate·write·verify, 여유를 둔다
    recursion_limit = 3 + 3 * (MAX_RETRIES + 1) + 3 + 10

    def run(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
        if ctx.as_of_date is None:
            raise PipelineError("기준 시점이 없습니다.")
        if not isinstance(payload.get("canvas"), dict):
            raise PipelineError("캔버스 상태가 없습니다.")
        state = graph.invoke(
            {"ctx": ctx, "payload": payload, "started": time.monotonic()},
            config={"max_concurrency": max_concurrency, "recursion_limit": recursion_limit},
        )
        return state["result"]

    return run
