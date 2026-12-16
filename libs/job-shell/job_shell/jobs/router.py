import json
from datetime import date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from pydantic.alias_generators import to_camel

from job_shell.auth import verify_internal_api_key
from job_shell.jobs.models import JobStatus, JobType
from job_shell.jobs.pipeline import DataVersionScope
from job_shell.jobs.service import JobService

NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class AgentCompany(CamelModel):
    """에이전트 요청의 회사 한 곳(#917, ai-contract 2.14). research가 회사 표 전체(꺼진 회사 포함)를 싣는다."""

    corp_code: str = Field(pattern=r"^[0-9]{8}$")
    short_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    stock_code: str | None = Field(default=None, pattern=r"^[0-9]{6}$")
    industry: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
    industry_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
    enabled: bool = True


class LlmSettings(CamelModel):
    """작업이 쓸 LLM 설정(#986·#988, ai-contract 2.22). 관리자 AI 설정이 켜져 있을 때만 research가 싣는다. 키는 없다."""

    setting_version: int = Field(ge=1)
    provider: Literal["openai", "anthropic"]
    model: str = Field(pattern=r"^[A-Za-z0-9._:/-]{1,100}$")


class WithLlm(CamelModel):
    """`llm` 칸을 받는 요청. 없으면 ai는 env로 돈다. payload에는 값이 있을 때만 싣는다(없을 때 payload 모양이 예전과 같게)."""

    llm: LlmSettings | None = None


class WithCompanies(WithLlm):
    """회사 목록(#917)을 받는 에이전트 요청. 없으면(예전 research) agent가 지금 회사 표로 동작한다.
    payload에는 목록이 있을 때만 싣는다(없을 때 payload 모양이 예전과 같게)."""

    companies: list[AgentCompany] | None = Field(default=None, max_length=500)


class DocumentPreparationJobRequest(WithLlm):
    """자료 준비 요청(ai-contract 2.15). document_version_id는 준비 결과 파일 이름이 되므로 경로 문자를 받지 않는다."""

    document_id: NonEmptyStr
    document_version_id: str = Field(pattern=r"^[A-Za-z0-9_-]+$")
    file_storage_key: NonEmptyStr
    title: NonEmptyStr
    published_date: date


class DataVersionRef(CamelModel):
    """분석에 쓸 재무 데이터 판(research의 그 순간 활성 판). duckdb_path는 판 위치(운영은 S3 키).
    embed는 그 판의 공용 문서 조각을 만든 임베딩 모델 `모델@커밋`이다(#288). 문서 적재가 없던 판이면 비어 있다."""

    id: int = Field(ge=1)
    duckdb_path: NonEmptyStr
    embed: NonEmptyStr | None = None


class AllowedDocument(CamelModel):
    """research가 기준 시점으로 거른 허용 문서 한 건. 내용은 싣지 않고 ai가 retrieval로 이 목록 안에서만 읽는다.
    document_id는 캔버스 문서 카드(`docId`)와 이 허용 문서를 잇는 데 쓴다(ai 설계 G2).
    doc_version은 공용 문서(공시·IR)의 내용 버전 `문서 키@지문`이다(#288). retrieval이 ChromaDB·원문 표에서
    이 버전만 찾는다. 업로드 문서는 비어 있다."""

    document_id: NonEmptyStr
    document_version_id: NonEmptyStr
    role: Literal["BUDGET", "EVIDENCE"]
    company: str | None = None
    published_date: date
    doc_version: NonEmptyStr | None = None


class CanvasSnapshot(CamelModel):
    """분석한 캔버스 상태. cards·links는 캔버스 열기 응답 그대로이고, last_seq로 어느 상태를 분석했는지 남긴다."""

    canvas_id: int = Field(ge=1)
    last_seq: int = Field(ge=0)
    quarter: NonEmptyStr
    cards: list[dict[str, Any]] = Field(default_factory=list)
    links: list[dict[str, Any]] = Field(default_factory=list)


def _check_allowed_documents(as_of_date: date, documents: list[AllowedDocument]) -> None:
    """허용 문서를 한 번 더 확인한다(ai-contract 2.14 C5·C9). research가 거르지만 기준 시점은 서버가 강제하는 값이라
    작업 쪽에서도 막는다: 기준 시점 이후 발행 문서, 예산서 둘 이상, 같은 문서 중복."""
    if any(d.published_date > as_of_date for d in documents):
        raise ValueError("기준 시점 이후에 발행된 문서는 허용 문서에 넣을 수 없습니다.")
    if sum(d.role == "BUDGET" for d in documents) > 1:
        raise ValueError("예산서(BUDGET)는 하나까지입니다.")
    ids = [d.document_version_id for d in documents]
    if len(set(ids)) != len(ids):
        raise ValueError("같은 문서가 두 번 들어 있습니다.")


def _check_public_scope(data_version: "DataVersionRef | None", documents: list[AllowedDocument]) -> None:
    """공용 문서(내용 버전 있음)를 허용하면 그 판과 임베딩 모델이 있어야 한다(#288·#332).

    research는 공용 문서를 보낼 판의 목록에서만 고르므로 이 둘은 늘 함께 온다. 어긋나면 retrieval이 문서를 찾을 수
    없으니 시작하지 않는다."""
    if any(d.doc_version for d in documents) and (data_version is None or not data_version.embed):
        raise ValueError("공용 문서를 허용하려면 데이터 판과 임베딩 모델(embed)이 필요합니다.")


def _scope(data_version: "DataVersionRef | None", documents: list[AllowedDocument]) -> dict[str, Any]:
    """요청에서 ctx에 고정할 판과 공용 문서 내용 버전을 꺼낸다."""
    return {
        "data_version": None if data_version is None else DataVersionScope(
            id=data_version.id, duckdb_path=data_version.duckdb_path, embed=data_version.embed),
        "allowed_document_keys": {d.document_version_id: d.doc_version for d in documents if d.doc_version},
    }


class AnalysisJobRequest(WithCompanies):
    """검토(ANALYSIS) 요청. 계약은 docs/backend/ai-contract.md 2.14.

    as_of_date와 허용 문서 ID는 JobContext로 고정해 넘긴다(파이프라인이 바꾸지 못함). 허용 문서는 0개여도 된다(C5).
    """

    analysis_run_id: NonEmptyStr
    as_of_date: date
    user_input: str | None = None
    data_version: DataVersionRef | None = None
    allowed_documents: list[AllowedDocument] = Field(default_factory=list)
    canvas: CanvasSnapshot

    @model_validator(mode="after")
    def _check(self) -> "AnalysisJobRequest":
        """허용 문서를 기준 시점·예산서 규칙으로 확인한다."""
        _check_allowed_documents(self.as_of_date, self.allowed_documents)
        _check_public_scope(self.data_version, self.allowed_documents)
        return self


class PredictionJobRequest(WithLlm):
    """예상 질문(PREDICTION) 요청. 분석 결과(review)를 실어 보내 agent가 따로 찾지 않게 한다(ai-contract 2.14)."""

    prediction_run_id: NonEmptyStr
    analysis_run_id: NonEmptyStr
    as_of_date: date
    data_version: DataVersionRef | None = None
    allowed_documents: list[AllowedDocument] = Field(default_factory=list)
    review: dict[str, Any]

    @model_validator(mode="after")
    def _check(self) -> "PredictionJobRequest":
        """허용 문서를 기준 시점·예산서 규칙으로 확인한다."""
        _check_allowed_documents(self.as_of_date, self.allowed_documents)
        _check_public_scope(self.data_version, self.allowed_documents)
        return self


# 카드 구성 문장 상한(card-plan.md 4장). research가 먼저 400으로 거르고, 여기서 한 번 더 막는다
CARD_PLAN_PROMPT_MAX = 500


class CardPlanJobRequest(WithCompanies):
    """프롬프트 카드 구성(CARD_PLAN) 요청(#527). 계약은 docs/backend/card-plan.md 7.1(분석 요청과 같은 모양에서
    `userInput` 대신 `prompt`).

    기준 시점·허용 문서·판은 JobContext로 고정한다. `prompt`는 payload에만 있고 범위를 바꾸지 못한다.
    캔버스 상태는 이미 있는 카드를 다시 제안하지 않게 넘긴다."""

    card_plan_run_id: NonEmptyStr
    as_of_date: date
    prompt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=CARD_PLAN_PROMPT_MAX)]
    data_version: DataVersionRef | None = None
    allowed_documents: list[AllowedDocument] = Field(default_factory=list)
    canvas: CanvasSnapshot

    @model_validator(mode="after")
    def _check(self) -> "CardPlanJobRequest":
        """허용 문서 규칙(기준 시점 이후 문서·중복 등)과 공용 문서 범위를 분석과 같게 확인한다."""
        _check_allowed_documents(self.as_of_date, self.allowed_documents)
        _check_public_scope(self.data_version, self.allowed_documents)
        return self


# 정리 입력 상한(docs/ai/agent-summary.md 7.2). research가 먼저 400으로 거르고, 여기서 한 번 더 막는다
SUMMARY_CARDS_MAX = 50


class SummaryJobRequest(WithCompanies):
    """정리(SUMMARY) 요청(#630). 계약은 docs/backend/ai-contract.md 2.18, 설계는 docs/ai/agent-summary.md 7장.

    기준 시점·허용 문서·판은 JobContext로 고정한다. `instruction`은 정리 Agent 재설계(#660, #663)로 받지 않는다.
    예전 요청이 보내도 거절하지 않고 payload에 그대로 두며 agent는 읽지 않는다.
    고른 카드는 모두 캔버스 스냅샷에 있어야 한다(agent가 고른 카드만 펼친다)."""

    summary_run_id: NonEmptyStr
    as_of_date: date
    instruction: str | None = None
    selected_card_ids: list[NonEmptyStr] = Field(min_length=1, max_length=SUMMARY_CARDS_MAX)
    data_version: DataVersionRef | None = None
    allowed_documents: list[AllowedDocument] = Field(default_factory=list)
    canvas: CanvasSnapshot

    @model_validator(mode="after")
    def _check(self) -> "SummaryJobRequest":
        """허용 문서 규칙과, 고른 카드가 중복 없이 모두 캔버스에 있는지 확인한다."""
        _check_allowed_documents(self.as_of_date, self.allowed_documents)
        _check_public_scope(self.data_version, self.allowed_documents)
        if len(set(self.selected_card_ids)) != len(self.selected_card_ids):
            raise ValueError("같은 카드를 두 번 고를 수 없습니다.")
        card_ids = {c.get("id") for c in self.canvas.cards}
        if any(card_id not in card_ids for card_id in self.selected_card_ids):
            raise ValueError("고른 카드가 캔버스에 없습니다.")
        return self


# 보고서 생성 입력 상한(ai-contract 2.21). research가 묶음을 다시 계산해 먼저 거르고, 여기서 한 번 더 막는다
REPORT_CARDS_MAX = 200
REPORT_NAME_MAX = 41


class ReportJobRequest(WithCompanies):
    """보고서 생성(REPORT) 요청(#830). 계약은 docs/backend/ai-contract.md 2.21, 설계는 docs/ai/agent-report.md.

    기준 시점·허용 문서·판은 JobContext로 고정한다. 판이 없어도(`dataVersion: null`) 받는다(참고 의견만 못 받는다).
    묶음 카드는 모두 캔버스 스냅샷에 있고 메모가 한 장 이상 있어야 한다."""

    report_run_id: NonEmptyStr
    as_of_date: date
    data_version: DataVersionRef | None = None
    allowed_documents: list[AllowedDocument] = Field(default_factory=list)
    canvas: CanvasSnapshot
    bundle_card_ids: list[NonEmptyStr] = Field(min_length=1, max_length=REPORT_CARDS_MAX)
    bundle_name: str = Field(min_length=1, max_length=REPORT_NAME_MAX)

    @model_validator(mode="after")
    def _check(self) -> "ReportJobRequest":
        """허용 문서 규칙과, 묶음 카드가 중복 없이 모두 캔버스에 있고 메모가 있는지 확인한다."""
        _check_allowed_documents(self.as_of_date, self.allowed_documents)
        _check_public_scope(self.data_version, self.allowed_documents)
        if len(set(self.bundle_card_ids)) != len(self.bundle_card_ids):
            raise ValueError("같은 카드를 두 번 넣을 수 없습니다.")
        cards = {c.get("id"): c for c in self.canvas.cards}
        if any(card_id not in cards for card_id in self.bundle_card_ids):
            raise ValueError("묶음 카드가 캔버스에 없습니다.")
        if not any(cards[card_id].get("kind") == "memo" for card_id in self.bundle_card_ids):
            raise ValueError("묶음에 메모 카드가 없습니다.")
        return self


# 애널리스트 의견 대상 회사(ai-contract 2.19). 예측모델이 한 회사만 받는다. 요청에 회사 목록(#917)이 있으면 그 목록의
# 켜진 상장사, 없으면(예전 research) 이 통신 3사다
ANALYST_VIEW_COMPANIES = ("SKT", "KT", "LGU+")
CompanyKey = Annotated[str, StringConstraints(min_length=1, max_length=20)]


def _check_analyst_company(company: str, companies: list[AgentCompany] | None) -> None:
    """애널리스트 의견을 낼 수 있는 회사인지(#917). 목록 밖이면 예전 고정 목록 검증과 같이 422가 된다."""
    allowed = ([c.short_name for c in companies if c.enabled and c.stock_code] if companies is not None
               else list(ANALYST_VIEW_COMPANIES))
    if company not in allowed:
        raise ValueError(f"애널리스트 의견을 낼 수 없는 회사입니다: {company}")
ANALYST_VIEW_CARDS_MAX = 50


class AnalystViewJobRequest(WithCompanies):
    """애널리스트 의견(ANALYST_VIEW) 요청(#657). 계약은 docs/backend/ai-contract.md 2.19.

    기준 시점·허용 문서·판은 JobContext로 고정한다. `company`·고른 카드·캔버스는 payload에만 있다.
    재무 격자가 필요해 판(`dataVersion`)이 없으면 받지 않는다(research가 먼저 409 P005로 막는다)."""

    analyst_view_run_id: NonEmptyStr
    as_of_date: date
    company: CompanyKey
    selected_card_ids: list[NonEmptyStr] = Field(min_length=1, max_length=ANALYST_VIEW_CARDS_MAX)
    data_version: DataVersionRef
    allowed_documents: list[AllowedDocument] = Field(default_factory=list)
    canvas: CanvasSnapshot

    @model_validator(mode="after")
    def _check(self) -> "AnalystViewJobRequest":
        """대상 회사, 허용 문서 규칙과, 고른 카드가 중복 없이 모두 캔버스에 있는지 확인한다(정리와 같은 규칙)."""
        _check_analyst_company(self.company, self.companies)
        _check_allowed_documents(self.as_of_date, self.allowed_documents)
        _check_public_scope(self.data_version, self.allowed_documents)
        if len(set(self.selected_card_ids)) != len(self.selected_card_ids):
            raise ValueError("같은 카드를 두 번 고를 수 없습니다.")
        card_ids = {c.get("id") for c in self.canvas.cards}
        if any(card_id not in card_ids for card_id in self.selected_card_ids):
            raise ValueError("고른 카드가 캔버스에 없습니다.")
        return self


class AnalystInsightJobRequest(WithCompanies):
    """둘러보기 연간 애널리스트 Agent(ANALYST_INSIGHT) 요청(#669). 계약은 docs/backend/ai-contract.md 2.20.

    고른 카드·캔버스가 없다. 근거는 research가 정한 허용 문서(그 판의 그 회사 공용 문서, 기준 시점 이전)와 판의 재무 수치다.
    기준 시점은 그해 12월 31일이고 JobContext로 고정한다."""

    analyst_insight_run_id: NonEmptyStr
    as_of_date: date
    company: CompanyKey
    year: int = Field(ge=2000, le=2100)
    data_version: DataVersionRef
    allowed_documents: list[AllowedDocument] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check(self) -> "AnalystInsightJobRequest":
        """대상 회사, 기준 시점이 그해 12월 31일인지와 허용 문서 규칙을 확인한다."""
        _check_analyst_company(self.company, self.companies)
        if self.as_of_date != date(self.year, 12, 31):
            raise ValueError("기준 시점은 그해 12월 31일이어야 합니다.")
        _check_allowed_documents(self.as_of_date, self.allowed_documents)
        _check_public_scope(self.data_version, self.allowed_documents)
        return self


# 평가 분기 형식(agent-evaluation.md 2.2). 예: 2026Q2
EVALUATION_QUARTER = r"^\d{4}Q[1-4]$"


class EvaluationWindow(CamelModel):
    """평가 분기와 리포트 기간(agent-evaluation.md 2.2). JSON은 `from`·`to`이고, payload에는 `start`·`end`로 남는다
    (agent는 둘 다 읽는다)."""

    quarter: str = Field(pattern=EVALUATION_QUARTER)
    start: date = Field(alias="from")
    end: date = Field(alias="to")


class EvaluationJobRequest(WithLlm):
    """예측 평가(EVALUATION) 요청(#289). 계약은 docs/ai/agent-evaluation.md 6장, ai-contract 2.14.

    평가 기준 시점(`asOfDate`)은 JobContext로만, 판은 `_scope`로 고정한다. 평가는 공용 문서 조각을 쓰지 않아 허용 문서를
    받지 않는다(리포트는 agent가 읽고, 실적은 판에서 읽는다). 저장된 질문 생성 결과와 그때 넘긴 주장을 실어 보낸다."""

    evaluation_run_id: NonEmptyStr
    prediction_run_id: NonEmptyStr
    as_of_date: date
    prediction_as_of_date: date
    window: EvaluationWindow
    data_version: DataVersionRef | None = None
    prediction: dict[str, Any]
    review: dict[str, Any]

    @model_validator(mode="after")
    def _check(self) -> "EvaluationJobRequest":
        """평가 기간이 예측 기준 시점 뒤에 시작하고 평가 기준 시점을 담는지 확인한다(`from > predictionAsOfDate`,
        `from ≤ asOfDate ≤ to`). research가 계산하지만 기준 시점은 서버가 강제하는 값이라 여기서도 막는다."""
        w = self.window
        if not self.prediction_as_of_date < w.start <= self.as_of_date <= w.end:
            raise ValueError("평가 기간은 예측 기준 시점 뒤에 시작하고 평가 기준 시점을 담아야 합니다.")
        return self


class DataSyncActiveVersion(CamelModel):
    """적재의 비교 기준 판(#487). 워커는 이 판의 단계별 지문과 비교해 바뀐 단계만 다시 만든다."""

    data_version_id: int = Field(gt=0)
    duckdb_path: NonEmptyStr
    # 지문 없이 만든 판이면 null이고, 그때는 전체를 다시 만든다
    stage_fingerprints: dict[NonEmptyStr, NonEmptyStr] | None = None


class DataSyncIrLink(CamelModel):
    """관리자가 넣은 분기 IR 링크 하나(#914). 링크 수집기(#915)가 `company["ir_links"]`로 받는다."""

    fiscal_period: str = Field(pattern=r"^[0-9]{4}Q[1-4]$")
    url: str = Field(pattern=r"^https?://", max_length=2048)
    # 발표일. 수집기가 문서 발행일로 그대로 쓴다(기준 시점 필터)
    published_date: date


class DataSyncCompany(CamelModel):
    """적재 대상 회사 한 곳(#902). research 회사 표의 켜진 회사다. 수집기가 회사 하드코딩 대신 이 값을 쓴다(#904)."""

    corp_code: str = Field(pattern=r"^[0-9]{8}$")
    short_name: NonEmptyStr
    name: NonEmptyStr
    # 비상장이면 null(시세·애널리스트 리포트 수집 없음)
    stock_code: str | None = Field(default=None, pattern=r"^[0-9]{6}$")
    # 뉴스 검색어. 비면 수집기가 정식 이름을 쓴다
    news_queries: list[NonEmptyStr] = Field(default_factory=list)
    # 분기 IR 링크(#914). 없으면 빈 목록(지금 3사는 사이트 수집기)
    ir_links: list[DataSyncIrLink] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def _one_link_per_period(self) -> "DataSyncCompany":
        """회사·분기마다 링크 하나. research 표가 막지만 한 번 더 본다."""
        periods = [link.fiscal_period for link in self.ir_links]
        if len(set(periods)) != len(periods):
            raise ValueError("같은 분기의 IR 링크가 둘입니다.")
        return self


class DataSyncJobRequest(WithLlm):
    """재무 데이터 적재 요청(#135). 대상 회사(회사 표, #899)와 기간은 backend가 정해 보낸다.

    `activeVersion`·`force`(#487)는 없어도 된다(이전 backend). 없으면 전체를 다시 만든다."""

    data_sync_run_id: NonEmptyStr
    corp_codes: list[NonEmptyStr] = Field(min_length=1)
    start: date
    end: date
    active_version: DataSyncActiveVersion | None = None
    force: bool = False
    # 대상 회사 목록(#902). 없으면(이전 backend) 고유번호만으로 수집한다. 수집기·적재기가 받을 때만 넘긴다
    companies: list[DataSyncCompany] | None = None


class JobStartResponse(CamelModel):
    job_id: str


class JobStatusResponse(CamelModel):
    """작업 상태. started_at·finished_at은 이 셸이 실제로 실행을 시작·종료한 시각(UTC, 시간대 표기)이다(#580).

    backend는 조회한 시각이 아니라 이 값을 작업 시각으로 남긴다. 아직 시작·종료 전이면 None이다.
    """

    job_id: str
    status: JobStatus
    result: Any | None
    error_message: str | None
    started_at: datetime | None = None
    finished_at: datetime | None = None


# 기준 시점은 JobContext로만 넘긴다. 허용 문서는 ID를 JobContext로 고정하고, 역할·발행일 같은 정보는 payload에도 남긴다
CONTEXT_FIELDS = {"as_of_date"}

router = APIRouter(prefix="/internal/v1/jobs", dependencies=[Depends(verify_internal_api_key)])


def get_job_service(request: Request) -> JobService:
    return request.app.state.job_service


ServiceDep = Annotated[JobService, Depends(get_job_service)]


def _payload(body: BaseModel) -> dict[str, Any]:
    """작업 payload. 회사 목록(#917)·LLM 설정(#988)이 없는 요청은 그 칸을 빼서 예전 payload와 같게 둔다."""
    payload = body.model_dump(mode="json", exclude=CONTEXT_FIELDS)
    if isinstance(body, WithCompanies) and payload.get("companies") is None:
        payload.pop("companies", None)
    if isinstance(body, WithLlm) and payload.get("llm") is None:
        payload.pop("llm", None)
    return payload


@router.post("/document-preparation", status_code=status.HTTP_202_ACCEPTED, response_model=JobStartResponse)
def start_document_preparation(body: DocumentPreparationJobRequest, service: ServiceDep) -> JobStartResponse:
    """자료 준비를 시작한다. 같은 documentVersionId로 다시 오면 처음 작업의 jobId를 돌려준다(멱등, #64).
    다시 올린 파일은 새 문서 버전이라 키가 달라 새로 준비한다."""
    job_id = service.create_job(
        JobType.DOCUMENT_PREPARATION, _payload(body), idempotency_key=body.document_version_id
    )
    return JobStartResponse(job_id=job_id)


@router.post("/analysis", status_code=status.HTTP_202_ACCEPTED, response_model=JobStartResponse)
def start_analysis(body: AnalysisJobRequest, service: ServiceDep) -> JobStartResponse:
    """검토를 시작한다. 같은 analysisRunId로 다시 오면 처음 작업의 jobId를 돌려준다(멱등, C8)."""
    job_id = service.create_job(
        JobType.ANALYSIS,
        _payload(body),
        as_of_date=body.as_of_date,
        allowed_document_version_ids=[d.document_version_id for d in body.allowed_documents],
        idempotency_key=body.analysis_run_id,
        **_scope(body.data_version, body.allowed_documents),
    )
    return JobStartResponse(job_id=job_id)


@router.post("/card-plan", status_code=status.HTTP_202_ACCEPTED, response_model=JobStartResponse)
def start_card_plan(body: CardPlanJobRequest, service: ServiceDep) -> JobStartResponse:
    """프롬프트 카드 구성을 시작한다(#527). 같은 cardPlanRunId로 다시 오면 처음 작업의 jobId를 돌려준다(멱등, C8)."""
    job_id = service.create_job(
        JobType.CARD_PLAN,
        _payload(body),
        as_of_date=body.as_of_date,
        allowed_document_version_ids=[d.document_version_id for d in body.allowed_documents],
        idempotency_key=body.card_plan_run_id,
        **_scope(body.data_version, body.allowed_documents),
    )
    return JobStartResponse(job_id=job_id)


@router.post("/summary", status_code=status.HTTP_202_ACCEPTED, response_model=JobStartResponse)
def start_summary(body: SummaryJobRequest, service: ServiceDep) -> JobStartResponse:
    """정리를 시작한다(#630). 같은 summaryRunId로 다시 오면 처음 작업의 jobId를 돌려준다(멱등, C8)."""
    job_id = service.create_job(
        JobType.SUMMARY,
        _payload(body),
        as_of_date=body.as_of_date,
        allowed_document_version_ids=[d.document_version_id for d in body.allowed_documents],
        idempotency_key=body.summary_run_id,
        **_scope(body.data_version, body.allowed_documents),
    )
    return JobStartResponse(job_id=job_id)


@router.post("/report", status_code=status.HTTP_202_ACCEPTED, response_model=JobStartResponse)
def start_report(body: ReportJobRequest, service: ServiceDep) -> JobStartResponse:
    """보고서 생성을 시작한다(#830). 같은 reportRunId로 다시 오면 처음 작업의 jobId를 돌려준다(멱등, C8)."""
    job_id = service.create_job(
        JobType.REPORT,
        _payload(body),
        as_of_date=body.as_of_date,
        allowed_document_version_ids=[d.document_version_id for d in body.allowed_documents],
        idempotency_key=body.report_run_id,
        **_scope(body.data_version, body.allowed_documents),
    )
    return JobStartResponse(job_id=job_id)


@router.post("/analyst-view", status_code=status.HTTP_202_ACCEPTED, response_model=JobStartResponse)
def start_analyst_view(body: AnalystViewJobRequest, service: ServiceDep) -> JobStartResponse:
    """애널리스트 의견을 시작한다(#657). 같은 analystViewRunId로 다시 오면 처음 작업의 jobId를 돌려준다(멱등, C8)."""
    job_id = service.create_job(
        JobType.ANALYST_VIEW,
        _payload(body),
        as_of_date=body.as_of_date,
        allowed_document_version_ids=[d.document_version_id for d in body.allowed_documents],
        idempotency_key=body.analyst_view_run_id,
        **_scope(body.data_version, body.allowed_documents),
    )
    return JobStartResponse(job_id=job_id)


@router.post("/analyst-insight", status_code=status.HTTP_202_ACCEPTED, response_model=JobStartResponse)
def start_analyst_insight(body: AnalystInsightJobRequest, service: ServiceDep) -> JobStartResponse:
    """둘러보기 연간 애널리스트 Agent를 시작한다(#669). 같은 analystInsightRunId면 처음 작업의 jobId를 돌려준다(멱등, C8)."""
    job_id = service.create_job(
        JobType.ANALYST_INSIGHT,
        _payload(body),
        as_of_date=body.as_of_date,
        allowed_document_version_ids=[d.document_version_id for d in body.allowed_documents],
        idempotency_key=body.analyst_insight_run_id,
        **_scope(body.data_version, body.allowed_documents),
    )
    return JobStartResponse(job_id=job_id)


@router.post("/prediction", status_code=status.HTTP_202_ACCEPTED, response_model=JobStartResponse)
def start_prediction(body: PredictionJobRequest, service: ServiceDep) -> JobStartResponse:
    """예상 질문을 시작한다. 같은 predictionRunId로 다시 오면 처음 작업의 jobId를 돌려준다(멱등, C8)."""
    job_id = service.create_job(
        JobType.PREDICTION,
        _payload(body),
        as_of_date=body.as_of_date,
        allowed_document_version_ids=[d.document_version_id for d in body.allowed_documents],
        idempotency_key=body.prediction_run_id,
        **_scope(body.data_version, body.allowed_documents),
    )
    return JobStartResponse(job_id=job_id)


@router.post("/evaluation", status_code=status.HTTP_202_ACCEPTED, response_model=JobStartResponse)
def start_evaluation(body: EvaluationJobRequest, service: ServiceDep) -> JobStartResponse:
    """예측 평가를 시작한다(#289). 같은 evaluationRunId로 다시 오면 처음 작업의 jobId를 돌려준다(멱등, C8)."""
    job_id = service.create_job(
        JobType.EVALUATION,
        _payload(body),
        as_of_date=body.as_of_date,
        allowed_document_version_ids=[],
        idempotency_key=body.evaluation_run_id,
        **_scope(body.data_version, []),
    )
    return JobStartResponse(job_id=job_id)


@router.post("/data-sync", status_code=status.HTTP_202_ACCEPTED, response_model=JobStartResponse)
def start_data_sync(body: DataSyncJobRequest, service: ServiceDep) -> JobStartResponse:
    """재무 데이터 적재를 시작한다. 시작일이 종료일보다 늦으면 422.

    같은 dataSyncRunId로 다시 오면 새로 만들지 않고 처음 만든 작업의 jobId를 돌려준다(멱등). backend가 시작 응답을
    받지 못했거나 받은 번호를 저장하지 못했을 때 다시 보내기 때문이다.
    """
    if body.start > body.end:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="start는 end보다 늦을 수 없습니다.")
    job_id = service.create_job(JobType.DATA_SYNC, _payload(body), idempotency_key=body.data_sync_run_id)
    return JobStartResponse(job_id=job_id)


@router.get("/{job_id}", response_model=JobStatusResponse)
def get_job(job_id: str, service: ServiceDep) -> JobStatusResponse:
    job = service.get_job(job_id)
    if job is None:
        # 404는 "모르는 jobId"일 때만 쓴다(ai-contract 2.5)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="작업을 찾을 수 없습니다.")
    result = json.loads(job.result_json) if job.status == JobStatus.SUCCEEDED and job.result_json else None
    return JobStatusResponse(
        job_id=job.job_id,
        status=job.status,
        result=result,
        error_message=job.error_message if job.status == JobStatus.FAILED else None,
        started_at=_time(job.started_at),
        finished_at=_time(job.finished_at),
    )


def _time(value: str | None) -> datetime | None:
    """저장한 ISO 시각(UTC, repository._now)을 응답용 datetime으로 읽는다. 없으면 None."""
    return datetime.fromisoformat(value) if value else None
