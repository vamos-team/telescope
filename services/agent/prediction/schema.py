"""예측모델 입출력 스키마 1.0.

입력은 사람이 검증할 수 있는 원천 값(원 단위 금액, 날짜, 문장)이다. 텐서 변환은 모델 저장소의 jupeter_v1/inference.py가 한다.
Jupeter-v1.1은 출력 칸을 모두 채운다. None은 입력이 없어 계산할 수 없는 칸(예: 현재가가 없을 때 목표가)이다.
"""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SCHEMA_VERSION = "1.0"

# 순서가 곧 텐서의 계정 축이다. 바꾸면 체크포인트와 어긋난다.
FIN_ACCOUNTS: tuple[str, ...] = (
    "revenue", "op_income", "pretax_income", "net_income", "cogs", "sga", "depreciation", "interest_expense",
    "ocf", "capex",
    "total_assets", "total_liabilities", "total_equity", "cash", "ppe", "borrowings",
)
# 앞 10개는 기간 값(손익·현금흐름), 뒤 6개는 시점 값(재무상태표)
N_FLOW_ACCOUNTS = 10
PRELIM_METRICS: tuple[str, ...] = ("revenue", "op_income", "pretax_income", "net_income", "net_income_controlling")
EVIDENCE_TYPES: tuple[str, ...] = (
    "vs_expectation", "segment", "volume_price_cost", "one_off", "estimate", "valuation",
    "shareholder_return", "orders_guidance_new", "industry_macro", "company_event", "timing",
)
# lever.angle_weights의 순서
ANGLE_NAMES: tuple[str, ...] = (
    "numbers", "segment", "cause", "outlook", "valuation", "stock_view", "event", "title_like",
)
MAX_QUARTERS = 12

SourceType = Literal["NEWS", "IR", "IR_TABLE", "REPORT_SAME_BROKER", "REPORT_OTHER"]
LeverMode = Literal["AUTO", "EARN_REVIEW", "EARN_PREVIEW", "COMPANY_EVENT", "INITIATION", "STRATEGY_OTHER"]
Opinion = Literal["BUY", "HOLD", "SELL"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------- 입력


class Prelim(_Strict):
    """잠정실적 공시 한 건. 금액은 원 단위."""

    period: str = Field(pattern=r"^\d{4}Q[1-4]$")
    announced_date: date
    # 연결·별도가 같은 날 나오면 연결을 넣는다
    basis: Literal["consolidated", "separate"] | None = None
    metrics: dict[str, float | None]
    # 공시에 적힌 증감률(%). 없으면 해당 칸은 마스크된다
    yoy_pct: dict[str, float | None] | None = None
    qoq_pct: dict[str, float | None] | None = None

    @model_validator(mode="after")
    def _check_keys(self) -> "Prelim":
        for name, d in (("metrics", self.metrics), ("yoy_pct", self.yoy_pct), ("qoq_pct", self.qoq_pct)):
            unknown = set(d or {}) - set(PRELIM_METRICS)
            if unknown:
                raise ValueError(f"prelim.{name}에 알 수 없는 지표가 있습니다: {sorted(unknown)}")
        return self


class Dashboard(_Strict):
    current_price: float | None = None
    quarters: list[str] = Field(min_length=1, max_length=MAX_QUARTERS)
    # 분기당 하나. 손익·현금흐름 10계정이 연초부터의 누계인지. 재무상태표 6계정에는 적용하지 않는다
    is_ytd: list[bool]
    # 16계정 고정 키. 값은 원 단위, 없으면 null
    fin_grid: dict[str, list[float | None]]
    prelim: Prelim | None = None

    @model_validator(mode="after")
    def _check_grid(self) -> "Dashboard":
        n = len(self.quarters)
        for q in self.quarters:
            if len(q) != 6 or q[4] != "Q" or not q[:4].isdigit() or q[5] not in "1234":
                raise ValueError(f"분기 표기는 'YYYYQn'이어야 합니다: {q!r}")
        if len(set(self.quarters)) != n:
            raise ValueError("quarters에 같은 분기가 두 번 있습니다")
        if len(self.is_ytd) != n:
            raise ValueError("is_ytd 길이가 quarters와 다릅니다")
        if set(self.fin_grid) != set(FIN_ACCOUNTS):
            missing = sorted(set(FIN_ACCOUNTS) - set(self.fin_grid))
            unknown = sorted(set(self.fin_grid) - set(FIN_ACCOUNTS))
            raise ValueError(f"fin_grid는 16계정 고정 키여야 합니다. 빠짐={missing} 알 수 없음={unknown}")
        for account, values in self.fin_grid.items():
            if len(values) != n:
                raise ValueError(f"fin_grid.{account} 길이가 quarters와 다릅니다")
        return self


class Chunk(_Strict):
    chunk_id: str = Field(min_length=1)
    source_type: SourceType
    published_date: date
    # IR_TABLE이면 표 행의 항목명
    text: str = Field(min_length=1)
    # IR_TABLE 행의 셀 값(문자열 그대로). 숫자 추출에만 쓴다
    values: list[str] | None = None


class Lever(_Strict):
    mode: LeverMode = "AUTO"
    # ANGLE_NAMES 순서의 8개 비중. None이면 미지정
    angle_weights: list[float] | None = Field(default=None, min_length=8, max_length=8)
    broker_code: str | None = None


class PricePoint(_Strict):
    date: date
    close: float = Field(gt=0)
    foreign_ratio: float | None = None  # 외국인 보유 비중(%)


class IndexPoint(_Strict):
    date: date
    close: float = Field(gt=0)


class PriceHistory(_Strict):
    """일별 종가. 120일 수익률까지 채우려면 기준 시점 전 121거래일 이상이 필요하다."""

    stock: list[PricePoint] = Field(default_factory=list)
    kospi: list[IndexPoint] = Field(default_factory=list)


class PrevReport(_Strict):
    """같은 증권사의 직전 리포트. 목표가 변화 예측의 기준점이다."""

    goal_price: float | None = None
    opinion: Opinion | None = None
    published_date: date | None = None


class PredictionInput(_Strict):
    schema_version: Literal["1.0"] = SCHEMA_VERSION
    stock_code: str
    stock_name: str
    # 기준 시점. 이 날짜 이후 자료는 받지 않는다
    as_of_date: date
    induty_code: str | None = None
    input_1_dashboard: Dashboard
    input_2_chunks: list[Chunk] = Field(default_factory=list)
    lever: Lever = Field(default_factory=Lever)
    price_history: PriceHistory | None = None
    prev_report: PrevReport | None = None

    @model_validator(mode="after")
    def _check_dates(self) -> "PredictionInput":
        as_of = self.as_of_date
        ids = [c.chunk_id for c in self.input_2_chunks]
        if len(set(ids)) != len(ids):
            raise ValueError("chunk_id가 중복됩니다")
        late = [c.chunk_id for c in self.input_2_chunks if c.published_date > as_of]
        if late:
            raise ValueError(f"기준 시점 이후에 발행된 청크가 있습니다: {late[:5]}")
        prelim = self.input_1_dashboard.prelim
        if prelim is not None and prelim.announced_date > as_of:
            raise ValueError("잠정실적 발표일이 기준 시점 이후입니다")
        if self.prev_report is not None and self.prev_report.published_date is not None:
            if self.prev_report.published_date > as_of:
                raise ValueError("직전 리포트 발행일이 기준 시점 이후입니다")
        if self.price_history is not None:
            points = [*self.price_history.stock, *self.price_history.kospi]
            if any(p.date > as_of for p in points):
                raise ValueError("기준 시점 이후의 주가가 들어 있습니다")
        return self


# ---------- 출력


class OpinionPrediction(BaseModel):
    # BUY·HOLD·SELL 3분류. 비매수(HOLD+SELL) 확률이 임계값 이상이면 HOLD와 SELL 중 큰 쪽
    label: Literal["BUY", "HOLD", "SELL", "NON_BUY"] | None
    probs: dict[str, float | None]
    non_buy_prob: float | None = None


class Direction(BaseModel):
    """같은 증권사 직전 목표가 대비 변화 방향."""

    label: Literal["DOWN", "KEEP", "UP"]
    probs: dict[str, float]


class TargetPrice(BaseModel):
    predicted_price: float | None
    predicted_return_pct: float | None
    base_current_price: float | None
    direction: Direction | None = None


class LabelProbs(BaseModel):
    label: str | None
    probs: dict[str, float] | None


class AgendaWeight(BaseModel):
    keyword: str
    weight: float


class TuplePrediction(BaseModel):
    opinion: OpinionPrediction
    target_price: TargetPrice
    analysis_type: LabelProbs | None
    agenda_weights: list[AgendaWeight] | None
    # 근거 유형별 확률. 서로 독립이라 합이 1이 아니다
    evidence_types: dict[str, float] | None = None
    surprise: LabelProbs | None = None


class TopCell(BaseModel):
    table: Literal["fin_grid", "prelim"]
    account: str
    # fin_grid 칸은 그 칸의 분기, prelim 칸은 잠정실적의 분기
    period: str | None
    weight: float


class Heatmap(BaseModel):
    accounts: list[str]
    quarters: list[str]
    weights: list[list[float]]


class CellPointer(BaseModel):
    top_cells: list[TopCell]
    fin_heatmap_2d: Heatmap | None
    prelim_weights: dict[str, float]
    # 16계정 가중치. prelim_weights와 합쳐 1이다
    account_weights: dict[str, float] | None = None


class ContextPointerItem(BaseModel):
    chunk_id: str
    weight: float


class GroundingPointers(BaseModel):
    cell_pointer: CellPointer
    context_pointer: list[ContextPointerItem]


class ModelInfo(BaseModel):
    name: str
    revision: str | None
    embed_model: str | None
    embed_revision: str | None
    # 입력이 학습 조건과 달라 결과 해석에 주의가 필요한 사유
    warnings: list[str] = Field(default_factory=list)


class PredictionOutput(BaseModel):
    schema_version: Literal["1.0"] = SCHEMA_VERSION
    tuple_prediction: TuplePrediction
    grounding_pointers: GroundingPointers
    model: ModelInfo
