"""입력 스키마 → 모델 텐서. 학습 때 텐서를 만든 규칙을 한 건 단위로 옮긴 것이다.

규칙을 바꾸면 체크포인트와 어긋난다. tests/test_features.py가 학습 텐서와의 일치를 지킨다.
numpy만 쓴다(문장 임베딩은 predictor.py).
"""

from dataclasses import dataclass, field
from datetime import date

import numpy as np

from prediction.schema import (
    FIN_ACCOUNTS,
    MAX_QUARTERS,
    N_FLOW_ACCOUNTS,
    PRELIM_METRICS,
    Chunk,
    Dashboard,
    Lever,
    Prelim,
    PrevReport,
    PriceHistory,
)

N_ACC = len(FIN_ACCOUNTS)
TOTAL_ASSETS = FIN_ACCOUNTS.index("total_assets")
MAX_CTX_TOKENS = 96
EMB_DIM = 768

SRC_CODE = {"NEWS": 1, "IR": 2, "IR_TABLE": 3, "REPORT_SAME_BROKER": 4, "REPORT_OTHER": 5}
TRIG_ID = {"AUTO": 0, "EARN_REVIEW": 1, "EARN_PREVIEW": 2, "COMPANY_EVENT": 3, "INITIATION": 4, "STRATEGY_OTHER": 5}
PREV_OP_ID = {"BUY": 1, "HOLD": 2, "SELL": 3}
PRICE_FEATURES = (
    "prev_tp_gap", "ret_since_prev_rep", "log_days_since_prev",
    "ret_5d", "ret_20d", "ret_60d", "ret_120d", "vol_20d",
    "foreign_ratio", "kospi_ret_20d", "kospi_ret_60d", "has_prev_tp",
)

_NAN = float("nan")


def _f(v: float | None) -> float:
    return _NAN if v is None else float(v)


def sign_code(v: float, base: float) -> int:
    """0 없음, 1 양수, 2 영, 3 음수, 4 흑자 전환, 5 적자 전환(전년 동기 대비)."""
    if np.isnan(v):
        return 0
    if not np.isnan(base):
        if v > 0 and base < 0:
            return 4
        if v < 0 and base > 0:
            return 5
    return 1 if v > 0 else (3 if v < 0 else 2)


def _shift(period: str, kind: str) -> str:
    y, q = int(period[:4]), int(period[5])
    if kind == "yoy":
        return f"{y - 1}Q{q}"
    return f"{y - 1}Q4" if q == 1 else f"{y}Q{q - 1}"


@dataclass
class FinTensors:
    x: np.ndarray  # [12, 16, 6] float32
    mask: np.ndarray  # [12, 16, 6] float32
    sign: np.ndarray  # [12, 16] int64
    warnings: list[str] = field(default_factory=list)


def _to_ytd(dash: Dashboard) -> tuple[dict[str, tuple[np.ndarray, np.ndarray]], list[str]]:
    """분기 → (16계정 값, 계정별 누계 여부).

    학습 데이터의 손익·현금흐름 값은 전부 연초부터의 누계다. 분기 값으로 들어온 칸은 같은 해 앞 분기를
    더해 누계로 바꾼다. 앞 분기가 없어 바꿀 수 없으면 분기 값 그대로 두고 경고를 남긴다.
    """
    raw: dict[str, tuple[np.ndarray, bool]] = {}
    for i, q in enumerate(dash.quarters):
        vals = np.array([_f(dash.fin_grid[a][i]) for a in FIN_ACCOUNTS], np.float64)
        raw[q] = (vals, bool(dash.is_ytd[i]))

    cache: dict[str, tuple[np.ndarray, np.ndarray]] = {}

    def resolve(q: str) -> tuple[np.ndarray, np.ndarray]:
        if q in cache:
            return cache[q]
        vals, is_ytd = raw[q]
        out = vals.copy()
        flag = np.zeros(N_ACC, bool)
        if is_ytd or q[5] == "1":
            # 1분기는 분기 값과 누계가 같다
            flag[:N_FLOW_ACCOUNTS] = True
        else:
            prev_q = _shift(q, "qoq")
            if prev_q in raw:
                prev_vals, prev_flag = resolve(prev_q)
                ok = prev_flag[:N_FLOW_ACCOUNTS] & ~np.isnan(prev_vals[:N_FLOW_ACCOUNTS])
                summed = vals[:N_FLOW_ACCOUNTS] + prev_vals[:N_FLOW_ACCOUNTS]
                out[:N_FLOW_ACCOUNTS] = np.where(ok, summed, vals[:N_FLOW_ACCOUNTS])
                flag[:N_FLOW_ACCOUNTS] = ok
        cache[q] = (out, flag)
        return cache[q]

    warnings = []
    for q in dash.quarters:
        vals, flag = resolve(q)
        present = ~np.isnan(vals[:N_FLOW_ACCOUNTS])
        if (present & ~flag[:N_FLOW_ACCOUNTS]).any():
            warnings.append(f"{q}: 누계로 바꿀 앞 분기가 없어 분기 값 그대로 넣었습니다(학습 조건과 다름)")
    return cache, warnings


def build_fin(dash: Dashboard) -> FinTensors:
    """재무 격자 → x_fin. 칸: asinh(값/1억), YoY, QoQ, 비중, 비중 차이, 유효(누계 0.5 / 분기 1.0)."""
    x = np.full((MAX_QUARTERS, N_ACC, 6), np.nan, np.float32)
    x[:, :, 5] = 0.0
    sign = np.zeros((MAX_QUARTERS, N_ACC), np.int64)
    pm, warnings = _to_ytd(dash)
    periods = sorted(pm)[-MAX_QUARTERS:]
    for pos, per in enumerate(periods):
        qs = MAX_QUARTERS - len(periods) + pos  # 최근 분기가 맨 뒤
        vals, ytd = pm[per]
        yo, qo = pm.get(_shift(per, "yoy")), pm.get(_shift(per, "qoq"))
        for a in range(N_ACC):
            v = vals[a]
            if np.isnan(v):
                continue
            x[qs, a, 0] = np.clip(np.arcsinh(v / 1e8), -20, 20)
            x[qs, a, 5] = 0.5 if ytd[a] else 1.0
            # 비중의 분모: 기간 값은 매출, 시점 값은 자산총계
            den = vals[0] if a < N_FLOW_ACCOUNTS else vals[TOTAL_ASSETS]
            share = _NAN
            if not np.isnan(den) and abs(den) > 1e6:
                share = float(np.clip(v / den, -2, 3))
                x[qs, a, 3] = share
            base_y = _NAN
            if yo is not None and yo[1][a] == ytd[a]:
                base_y = yo[0][a]
                if not np.isnan(base_y) and abs(base_y) > 1e6:
                    x[qs, a, 1] = np.clip((v - base_y) / abs(base_y), -2, 5)
                den_y = yo[0][0] if a < N_FLOW_ACCOUNTS else yo[0][TOTAL_ASSETS]
                if not np.isnan(share) and not np.isnan(base_y) and not np.isnan(den_y) and abs(den_y) > 1e6:
                    x[qs, a, 4] = np.clip(share - np.clip(base_y / den_y, -2, 3), -1, 1)
            # QoQ는 시점 값과 분기 값끼리만 계산한다(누계끼리는 비교하지 않는다)
            if qo is not None and (a >= N_FLOW_ACCOUNTS or (not ytd[a] and not qo[1][a])):
                base_q = qo[0][a]
                if not np.isnan(base_q) and abs(base_q) > 1e6:
                    x[qs, a, 2] = np.clip((v - base_q) / abs(base_q), -2, 5)
            sign[qs, a] = sign_code(v, base_y)
    mask = (~np.isnan(x)).astype(np.float32)
    return FinTensors(np.nan_to_num(x), mask, sign, warnings)


def days_before(as_of: date, d: date) -> int:
    """기준 시점까지 남은 일수. 학습 데이터는 1일 이상만 썼으므로 같은 날 자료는 1로 둔다."""
    return max(1, (as_of - d).days)


def build_prelim(prelim: Prelim | None, as_of: date) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """잠정실적 → x_prelim [5, 5]. 칸: asinh(값/1억), YoY, QoQ, log1p(일수), 유효."""
    x = np.full((len(PRELIM_METRICS), 5), np.nan, np.float32)
    x[:, 4] = 0.0
    sign = np.zeros(len(PRELIM_METRICS), np.int64)
    if prelim is not None:
        db = days_before(as_of, prelim.announced_date)
        for m, name in enumerate(PRELIM_METRICS):
            cur = _f(prelim.metrics.get(name))
            yoy = _f((prelim.yoy_pct or {}).get(name))
            qoq = _f((prelim.qoq_pct or {}).get(name))
            if np.isnan(cur) and np.isnan(yoy):
                continue
            if not np.isnan(cur):
                x[m, 0] = np.clip(np.arcsinh(cur / 1e8), -20, 20)
            if not np.isnan(yoy):
                x[m, 1] = np.clip(yoy / 100, -2, 5)
            if not np.isnan(qoq):
                x[m, 2] = np.clip(qoq / 100, -2, 5)
            x[m, 3] = np.log1p(db)
            x[m, 4] = 1.0
            sign[m] = sign_code(cur, _NAN)
    mask = (~np.isnan(x)).astype(np.float32)
    return np.nan_to_num(x), mask, sign


def _pct_change(closes: np.ndarray, n: int) -> float:
    return float(closes[-1] / closes[-1 - n] - 1) if len(closes) > n else _NAN


def build_price(
    history: PriceHistory | None, prev: PrevReport | None, as_of: date
) -> tuple[np.ndarray, np.ndarray, int]:
    """주가·직전 리포트 → x_price [12], mask, prev_op_id. 기준 시점 전날까지의 종가만 쓴다."""
    stock = sorted((p for p in (history.stock if history else []) if p.date < as_of), key=lambda p: p.date)
    kospi = sorted((p for p in (history.kospi if history else []) if p.date < as_of), key=lambda p: p.date)
    closes = np.array([p.close for p in stock], np.float64)
    kcloses = np.array([p.close for p in kospi], np.float64)
    f = dict.fromkeys(PRICE_FEATURES, _NAN)

    close = float(closes[-1]) if len(closes) else _NAN
    for n in (5, 20, 60, 120):
        f[f"ret_{n}d"] = _pct_change(closes, n)
    daily = closes[1:] / closes[:-1] - 1 if len(closes) > 1 else np.array([])
    window = daily[-20:]
    if len(window) >= 10:
        f["vol_20d"] = float(np.std(window, ddof=1))
    if stock and stock[-1].foreign_ratio is not None:
        f["foreign_ratio"] = stock[-1].foreign_ratio / 100.0
    f["kospi_ret_20d"] = _pct_change(kcloses, 20)
    f["kospi_ret_60d"] = _pct_change(kcloses, 60)

    if prev is not None and prev.goal_price is not None and not np.isnan(close):
        gap = (prev.goal_price - close) / close
        if -0.8 <= gap <= 5.0:
            f["prev_tp_gap"] = gap
    f["has_prev_tp"] = 0.0 if np.isnan(f["prev_tp_gap"]) else 1.0
    if prev is not None and prev.published_date is not None:
        f["log_days_since_prev"] = float(np.log1p(max(0, (as_of - prev.published_date).days)))
        before = [p.close for p in stock if p.date < prev.published_date]
        if before and not np.isnan(close):
            f["ret_since_prev_rep"] = float(np.clip((close - before[-1]) / before[-1], -0.9, 5.0))

    x = np.array([f[k] for k in PRICE_FEATURES], np.float32)
    mask = (~np.isnan(x)).astype(np.float32)
    prev_op = PREV_OP_ID.get(prev.opinion, 0) if prev is not None and prev.opinion else 0
    return np.nan_to_num(x), mask, prev_op


def build_lever(lever: Lever) -> tuple[int, np.ndarray]:
    """레버 → trig_id, angle_vec [9]. 마지막 칸은 '미지정' 표시다."""
    angle = np.zeros(9, np.float32)
    if lever.angle_weights is None:
        angle[8] = 1.0
    else:
        angle[:8] = np.asarray(lever.angle_weights, np.float32)
    return TRIG_ID[lever.mode], angle


def select_chunks(chunks: list[Chunk], as_of: date, max_tokens: int = MAX_CTX_TOKENS) -> list[Chunk]:
    """모델에 넣을 청크를 고른다. 상한을 넘으면 최근 순이고, 다른 증권사 리포트는 50일 뒤로 민다."""
    if len(chunks) <= max_tokens:
        return list(chunks)
    pri = np.array(
        [days_before(as_of, c.published_date) + (50 if c.source_type == "REPORT_OTHER" else 0) for c in chunks]
    )
    order = np.argsort(pri, kind="stable")[:max_tokens]
    return [chunks[i] for i in order]
