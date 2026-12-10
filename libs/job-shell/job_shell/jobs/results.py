"""등록된 파이프라인의 반환 모양 확인(ai-contract 2.15).

ai 등록 함수가 붙인 함수를 감싸 반환이 계약 2.14 모양인지 본다. 근거 범위(C6·C10)와 발행일(C9)은
research가 저장할 때 확인하므로 여기서 보지 않는다.
"""

import logging
from typing import Any

from job_shell.jobs.models import JobType
from job_shell.jobs.pipeline import JobContext, PipelineError, PipelineFn

logger = logging.getLogger(__name__)

INVALID_RESULT_MESSAGE = "결과 형식이 올바르지 않습니다."
SUPPORTED_SCHEMA_VERSIONS = frozenset({1})
# 작업 종류별로 더 받는 버전. 정리 결과 v2(#660, #663)는 주장 목록(claims)이 없다. v3(#660 AI 인사이트, #718)는
# summary.insights가 더해진다. 예전 v1·v2도 계속 받는다
SCHEMA_VERSIONS_BY_TYPE: dict[JobType, frozenset[int]] = {JobType.SUMMARY: frozenset({1, 2, 3})}

# 작업 종류별 반환 필수 키와 타입. 자료 준비는 저장하면서 확인한다(`prepared.py`)
REQUIRED_FIELDS: dict[JobType, dict[str, type]] = {
    JobType.ANALYSIS: {"schemaVersion": int, "review": dict},
    # report(애널리스트 리포트 본문)는 PR #284에서 정식 결과 필드가 됐다(docs/ai/agent-prediction.md, #332)
    JobType.PREDICTION: {"schemaVersion": int, "report": dict, "questions": list, "assumptions": list},
    # 프롬프트 카드 구성(#527, docs/backend/card-plan.md 7.2). 카드별 범위·필드 값은 research가 저장할 때 확인한다
    JobType.CARD_PLAN: {"cards": list, "links": list},
    # 예측 평가(#289, docs/ai/agent-evaluation.md 5장). 리포트 기간·근거 셀 접수일은 research가 저장할 때 확인한다
    JobType.EVALUATION: {"schemaVersion": int, "target": dict, "matches": list, "checks": list},
    # 정리(#630, docs/ai/agent-summary.md 7.3). 칸별 확인과 cite 재확인은 research가 저장할 때 한다
    JobType.SUMMARY: {"schemaVersion": int, "summary": dict},
    # 애널리스트 의견(#657, ai-contract 2.19). 라벨·확률 범위와 cite 재확인은 research가 저장할 때 한다
    JobType.ANALYST_VIEW: {"schemaVersion": int, "opinion": dict, "targetDirection": dict, "summary": dict},
    # 둘러보기 연간 애널리스트 Agent(#669, ai-contract 2.20). 근거 범위·근거 표 셀은 research가 저장할 때 확인한다
    JobType.ANALYST_INSIGHT: {"schemaVersion": int, "opinion": dict, "targetDirection": dict, "summary": dict},
    # 보고서 생성(#830, ai-contract 2.21). 묶음 카드 범위는 research가 저장할 때 확인하고, 숫자는 agent가 확인한다
    JobType.REPORT: {"schemaVersion": int, "report": dict, "meta": dict},
}

# 카드 구성 결과 상한(card-plan.md 5장). 넘으면 작업을 실패로 둔다
CARD_PLAN_MAX_CARDS = 30
CARD_PLAN_MAX_LINKS = 60


def _check_card_plan(result: dict[str, Any]) -> str | None:
    """카드 구성 결과의 모양만 본다: 상한, 카드마다 비지 않은 `key`·`kind`, 임시 키 중복, 연결이 객체인지.
    종류별 필드·범위·`memo`·`reason`은 research가 확인한다(card-plan.md 3장)."""
    cards, links = result["cards"], result["links"]
    if len(cards) > CARD_PLAN_MAX_CARDS or len(links) > CARD_PLAN_MAX_LINKS:
        return "카드·연결 상한 초과"
    keys = []
    for card in cards:
        if not isinstance(card, dict):
            return "카드가 객체가 아님"
        key, kind = card.get("key"), card.get("kind")
        if not isinstance(key, str) or not key.strip() or not isinstance(kind, str) or not kind.strip():
            return "카드의 key·kind가 없음"
        keys.append(key)
    if len(set(keys)) != len(keys):
        return "임시 키 중복"
    if any(not isinstance(link, dict) for link in links):
        return "연결이 객체가 아님"
    return None


# 필수 키 확인 뒤 더 보는 모양 확인
# 정리(SUMMARY)는 더 보지 않는다. 차트 칸(summary.charts)의 모양·범위는 research가 저장할 때 확인하고 어긋난 차트만 빼서,
# 차트가 틀려도 주장·본문은 살린다(api-spec.md 7.9)
EXTRA_CHECKS = {JobType.CARD_PLAN: _check_card_plan}


def check_result(job_type: JobType, result: Any) -> str | None:
    """반환이 계약 모양이 아니면 그 이유를, 맞으면 None을 돌려준다. 이유에는 키·타입 이름만 담는다(내용 없음)."""
    if not isinstance(result, dict):
        return f"객체가 아님({type(result).__name__})"
    fields = REQUIRED_FIELDS.get(job_type, {})
    missing = [key for key in fields if key not in result]
    if missing:
        return "빠진 키: " + ", ".join(missing)
    # bool은 int의 하위 타입이라 True가 1로 통과하지 않게 type으로 비교한다
    wrong = [key for key, expected in fields.items() if type(result[key]) is not expected]
    if wrong:
        return "타입이 다른 키: " + ", ".join(wrong)
    versions = SCHEMA_VERSIONS_BY_TYPE.get(job_type, SUPPORTED_SCHEMA_VERSIONS)
    if "schemaVersion" in fields and result["schemaVersion"] not in versions:
        return "지원하지 않는 schemaVersion"
    extra = EXTRA_CHECKS.get(job_type)
    return extra(result) if extra else None


def with_result_check(fn: PipelineFn, job_type: JobType) -> PipelineFn:
    """파이프라인 뒤에서 반환 모양을 확인한다. 어긋나면 사용자에게는 일반 문구만 보이고 이유는 서버 로그에 남는다."""

    def checked(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
        result = fn(ctx, payload)
        reason = check_result(job_type, result)
        if reason is not None:
            logger.warning("파이프라인 결과 형식 오류: job_id=%s job_type=%s %s", ctx.job_id, job_type.value, reason)
            raise PipelineError(INVALID_RESULT_MESSAGE)
        return result

    return checked
