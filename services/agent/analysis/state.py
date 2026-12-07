"""그래프 상태(설계 문서 5.2). 노드는 자기 칸만 돌려주고, 합치는 방법은 칸마다 정한다."""

from typing import Annotated, Any, TypedDict

from job_shell.jobs.pipeline import JobContext

MAX_RETRIES = 3  # 주장마다 다시 찾는 최대 횟수(5.5). 첫 검색은 세지 않는다
MAX_EVIDENCE = 4
DEADLINE_WARNING = "실행 시간 상한을 넘어 남은 다시 찾기를 멈췄습니다."


def merge_dict(old: dict[str, Any] | None, new: dict[str, Any] | None) -> dict[str, Any]:
    return {**(old or {}), **(new or {})}


def merge_claims(old: dict[str, dict] | None, new: dict[str, dict] | None) -> dict[str, dict]:
    """주장마다 칸을 덮어쓴다. 같은 회차에 여러 판정 노드가 서로 다른 주장을 돌려줘도 합쳐진다."""
    out = dict(old or {})
    for cid, part in (new or {}).items():
        out[cid] = {**out.get(cid, {}), **part}
    return out


def add_list(old: list | None, new: list | None) -> list:
    return [*(old or []), *(new or [])]


class AnalysisState(TypedDict, total=False):
    ctx: JobContext
    payload: dict[str, Any]
    started: float  # 실행 시작 시각(time.monotonic)

    lines: Annotated[dict[str, dict[str, Any]], merge_dict]  # cite → 근거 줄(5.3)
    cards: dict[str, dict[str, Any]]  # cardId → {kind, title}
    memo_sentences: list[dict[str, Any]]
    doc_cards: list[dict[str, Any]]
    scope_cards: list[dict[str, Any]]  # 공용 문서 카드 {cardId, versionId}. 이어진 주장의 검색을 좁힌다
    skipped: list[dict[str, str]]

    facts: list[dict[str, Any]]
    code_findings: list[dict[str, Any]]

    memos: list[dict[str, Any]]
    claims: Annotated[dict[str, dict[str, Any]], merge_claims]  # id → 주장 상태(5.4)
    order: list[str]  # 결과에 낼 주장 순서
    pending: list[str]  # 이번 회차에 검색·판정할 주장

    texts: dict[str, Any]
    warnings: Annotated[list[str], add_list]
    result: dict[str, Any]
