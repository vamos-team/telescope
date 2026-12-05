"""자료 준비 결과를 확인하고 파일 저장소에 남긴다(#431).

retrieval이 `prepared/{documentVersionId}.json`을 읽어 분석 에이전트에 준다. 파일 형식은 docs/ai/api-spec.md 3.7,
파이프라인 반환 모양은 ai-contract 2.15다. research는 작업 결과(`{summary, figures, tags}`)를 따로 받아 문서 카드에 쓴다.
"""

import logging
from datetime import date
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from pydantic.alias_generators import to_camel

from job_shell.jobs.files import FileSource
from job_shell.jobs.pipeline import JobContext, PipelineError, PipelineFn
from job_shell.jobs.results import INVALID_RESULT_MESSAGE

logger = logging.getLogger(__name__)

PREPARED_PREFIX = "prepared/"
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Figure(BaseModel):
    """문서의 수치 하나. 기간은 연도(`2026`) 또는 분기(`2026Q1`)다."""

    label: Text
    value: float = Field(strict=True, allow_inf_nan=False)
    unit: Text
    period: str = Field(pattern=r"^\d{4}(Q[1-4])?$")


class PreparedResult(BaseModel):
    """파이프라인 반환. 요약은 없으면 null로 준다."""

    summary: str | None
    figures: list[Figure]
    tags: list[str]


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
        return result

    return saved
