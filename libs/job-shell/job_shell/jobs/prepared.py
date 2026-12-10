"""자료 준비 결과를 확인하고 파일 저장소에 남긴다(#431).

retrieval이 `prepared/{documentVersionId}.json`을 읽어 분석 에이전트에 준다. 파일 형식은 docs/ai/api-spec.md 3.7,
파이프라인 반환 모양은 ai-contract 2.15다. research는 작업 결과(`{summary, figures, tags}`)를 따로 받아 문서 카드에 쓴다.
"""

import logging
from datetime import date
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, field_validator, model_validator
from pydantic.alias_generators import to_camel

from job_shell.jobs.files import FileSource
from job_shell.jobs.pipeline import JobContext, PipelineError, PipelineFn
from job_shell.jobs.results import INVALID_RESULT_MESSAGE

logger = logging.getLogger(__name__)

PREPARED_PREFIX = "prepared/"
SUMMARY_VERSION_MAX = 100  # research document_summary.summary_version과 같은 상한
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Figure(BaseModel):
    """문서의 수치 하나. 기간은 연도(`2026`) 또는 분기(`2026Q1`)다."""

    label: Text
    value: float = Field(strict=True, allow_inf_nan=False)
    unit: Text
    period: str = Field(pattern=r"^\d{4}(Q[1-4])?$")


class PreparedResult(BaseModel):
    """파이프라인 반환. 요약은 없으면 null로 준다.

    `summaryVersion`(#785)은 요약을 만든 `프롬프트 버전:모델`이다. 화면의 "AI 요약" 표시용이라 빠지거나 어긋나도
    작업을 실패시키지 않고 버전만 버린다(공시 적재 요약과 같은 규칙). 요약이 없으면 버전도 버린다.
    """

    model_config = ConfigDict(populate_by_name=True)

    summary: str | None
    figures: list[Figure]
    tags: list[str]
    summary_version: str | None = Field(default=None, alias="summaryVersion")

    @field_validator("summary_version", mode="before")
    @classmethod
    def _drop_bad_version(cls, value: Any) -> str | None:
        """글자가 아니거나 비었거나 상한을 넘는 버전은 버린다."""
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > SUMMARY_VERSION_MAX:
            if value is not None:
                logger.warning("자료 준비 결과의 요약 버전을 버림: type=%s", type(value).__name__)
            return None
        return value.strip()

    @model_validator(mode="after")
    def _version_needs_summary(self) -> "PreparedResult":
        """요약이 없는데 버전만 있으면 버린다."""
        if self.summary is None:
            self.summary_version = None
        return self


class PreparedFile(PreparedResult):
    """저장하는 파일. 번호와 발행일은 파이프라인이 아니라 요청에서 온다."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    schema_version: Literal[1] = 1
    document_version_id: str
    published_date: date


def with_saved_result(fn: PipelineFn, storage: FileSource) -> PipelineFn:
    """파이프라인 뒤에서 결과를 확인하고 저장한다. 저장까지 끝나야 작업이 성공한다.

    형식이 어긋나면 사용자에게는 일반 문구만 보이고, 로그에는 틀린 위치와 종류만 남긴다(문서 내용 없음).
    """

    def saved(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
        result = fn(ctx, payload)
        try:
            prepared = PreparedResult.model_validate(result)
        except ValidationError as e:
            reason = ", ".join(f"{'.'.join(map(str, x['loc'])) or '결과'}({x['type']})" for x in e.errors()[:5])
            logger.warning("자료 준비 결과 형식 오류: job_id=%s %s", ctx.job_id, reason)
            raise PipelineError(INVALID_RESULT_MESSAGE) from None
        version_id = payload["document_version_id"]
        file = PreparedFile(document_version_id=version_id, published_date=payload["published_date"],
                            **prepared.model_dump())
        storage.save(f"{PREPARED_PREFIX}{version_id}.json", file.model_dump_json(by_alias=True).encode())
        if "summaryVersion" in result:
            # research가 저장하는 결과에도 정리한 버전만 넘긴다. 버전 칸이 없는 예전 결과는 그대로 둔다
            return {**result, "summaryVersion": prepared.summary_version}
        return result

    return saved
