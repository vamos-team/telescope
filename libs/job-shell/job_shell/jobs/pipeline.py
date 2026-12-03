"""파이프라인(ai 담당 코드)이 따르는 인터페이스.

파이프라인 함수는 `(ctx, payload) -> result` 모양의 동기 함수다.
- ctx: 서버가 요청에서 꺼내 고정한 값(기준 시점, 허용 문서, 데이터 판·임베딩 모델, 공용 문서 내용 버전). 수정할 수 없다.
  retrieval에 범위 헤더(`X-Scope-*`)를 보낼 때는 `ctx.retrieval_scope_headers()`로 만든다(#332).
- payload: 작업별 요청에서 기준 시점만 뺀 나머지(snake_case 키). 기준 시점은 ctx로만 받는다.
  허용 문서는 ID를 ctx에 고정하고, 역할·발행일·문서 번호 같은 정보는 payload의 `allowed_documents`에도 남는다.
  자료 준비는 서버가 원본을 로컬로 준비해 `file_path`(로컬 경로 문자열)를 더해 준다.
  저장소(S3·로컬) 구분 없이 이 경로만 읽고, 경로는 작업이 끝나면 지워질 수 있으므로 밖에 보관하지 않는다.
- result: JSON으로 직렬화 가능한 dict. 작업별 모양은 작업별 입출력 이슈에서 정한다.

실패 사유를 backend(와 사용자)에게 보여주려면 PipelineError를 던진다. 그 밖의 예외는
내부 정보 노출을 막기 위해 일반 문구로 바뀌고, 상세 내용은 서버 로그에만 남는다.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date
from types import MappingProxyType
from typing import Any


@dataclass(frozen=True)
class DataVersionScope:
    """작업에 고정한 재무 데이터 판(#288·#332). 같은 배치가 만든 DuckDB 판과 공용 문서 목록의 짝이다.

    embed는 그 판의 공용 문서 조각을 만든 임베딩 모델 `모델@커밋`이다. 문서 적재가 없던 판이면 None이다.
    """

    id: int
    duckdb_path: str
    embed: str | None = None


def _empty_keys() -> Mapping[str, str]:
    return MappingProxyType({})


@dataclass(frozen=True)
class JobContext:
    job_id: str
    # 기준 시점. 이 시점 이후 발행된 자료는 쓰지 않는다. 자료 준비 작업은 None
    as_of_date: date | None
    # 허용 문서 버전 ID. None이면 이 작업 종류에 허용 목록이 없다는 뜻이다(전체 허용이 아니다)
    allowed_document_version_ids: frozenset[str] | None
    # 데이터 판. 분석·질문 생성에서 판이 없으면 None(표·재무 도구를 부르지 않는다)
    data_version: DataVersionScope | None = None
    # 허용 공용 문서의 내용 버전: 문서 버전 ID → `문서 키@지문`. 업로드 문서는 없다. 읽기 전용
    allowed_document_keys: Mapping[str, str] = field(default_factory=_empty_keys, hash=False)

    def retrieval_scope_headers(self) -> dict[str, str]:
        """retrieval MCP에 보낼 범위 헤더를 이 ctx의 고정 값으로 만든다(`services/retrieval/README.md`).

        LLM이나 payload가 아니라 서버가 고정한 값만 쓴다. 판이 없으면 판 헤더를, 허용 목록이 없으면 허용 문서 헤더를,
        모델이 없으면 모델 헤더를 뺀다. 내부 API 키(`X-Internal-Api-Key`)는 여기 넣지 않는다.

        Raises:
            ValueError: 기준 시점이 없는 작업(자료 준비 등). retrieval은 기준 시점이 필수다.
        """
        if self.as_of_date is None:
            raise ValueError("기준 시점이 없는 작업은 retrieval 범위를 만들 수 없습니다.")
        headers = {"X-Scope-Job-Id": self.job_id, "X-Scope-As-Of-Date": self.as_of_date.isoformat()}
        if self.data_version is not None:
            headers["X-Scope-Data-Version-Id"] = str(self.data_version.id)
            headers["X-Scope-Duckdb-Path"] = self.data_version.duckdb_path
            if self.data_version.embed:
                headers["X-Scope-Embed"] = self.data_version.embed
        if self.allowed_document_version_ids is not None:
            headers["X-Scope-Allowed-Document-Ids"] = ",".join(sorted(self.allowed_document_version_ids))
        if self.allowed_document_keys:
            headers["X-Scope-Allowed-Document-Keys"] = ",".join(
                f"{doc_id}={version}" for doc_id, version in sorted(self.allowed_document_keys.items()))
        return headers


class PipelineError(Exception):
    """사용자에게 보여도 되는 실패 사유를 담는 예외.

    user_message에는 스택트레이스, 내부 경로, 문서 원문, 모델명·프롬프트를 넣지 않는다.
    """

    def __init__(self, user_message: str) -> None:
        super().__init__(user_message)
        self.user_message = user_message


# ai 담당 등록 함수(PIPELINE_ENTRYPOINT가 가리킴)는 `register(registry: PipelineRegistry) -> None` 모양이고,
# 구현한 작업 종류만 registry.register(JobType.X, fn)으로 붙인다. 붙이지 않은 종류는 시작 요청이 거절된다.
PipelineFn = Callable[[JobContext, dict[str, Any]], dict[str, Any]]
