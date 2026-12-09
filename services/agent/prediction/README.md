# 예측모델 입출력 명세 (스키마 1.0)

예측모델 **Jupeter-v1.1**에 넣는 입력과 받는 출력의 모양이다. 질문 파이프라인은 [docs/ai/agent-prediction.md](../../../docs/ai/agent-prediction.md). 기준은 [schema.py](schema.py)이고, 이 문서와 코드가 다르면 코드가 맞다.

- 모델: `skala3-telescope/Jupeter-v1.1` (revision `7d0b3fa1f550b147b6102a10a30c0a605090aa94`). 모델 코드(`jupeter_v1/`)도 같은 커밋에서 받는다
- 문장 임베더: `skala3-telescope/kf_deberta_ft-finale` (revision `7dbdb04d3160a185b40ddcce1ccffb9bb328d7aa`)

## 1. 범위

이 명세는 HTTP 경로가 아니라 파이썬 함수의 입출력이다. HTTP 경로와 작업 관리는 `libs/job-shell`과 `docs/backend/ai-contract.md`가 정한다.
모델은 모델 서빙(`services/model-server`)이 올려 두고, agent는 `MODEL_SERVER_URL`로 호출한다.

```python
from prediction.model_client import ModelServerClient

client = ModelServerClient.from_env()
output = client.predict(payload)      # dict 또는 PredictionInput → PredictionOutput
```

이 출력은 계약 2.14의 예측 결과(`questions`, `assumptions`)가 아니다. 질문 생성 단계가 쓰는 중간 신호다.

입력 조립·신호 보고서·질문 생성은 `pipeline.py`에 있다(docs/ai/agent-prediction.md 3장).

| 파일 | 하는 일 |
|---|---|
| `retrieval.py` | retrieval `/mcp` 클라이언트. 범위 헤더는 `JobContext`에서만 만든다 |
| `sources.py` | retrieval 응답 → 재무 수치(`FinRow`)·모델 문장(`DocChunk`, 학습 때 형태) |
| `embed.py` | 문서 검색 질의 임베딩(판의 임베딩 모델, 적재와 같은 방식). 벡터는 모델 서빙이 만든다 |
| `model_client.py` | 모델 서빙 호출(`/predict`, `/predict/levers`, `/embed`). `predict_levers`는 같은 입력에 레버만 바꾼 예측을 한 번에 받는다. 서버 오류는 재시도하고 4xx는 바로 실패한다 |
| `llm.py` | 질문·리포트 LLM(OpenAI) |
| `register.py` | job-shell 등록 함수(`PIPELINE_ENTRYPOINT=prediction.register:register`). 검토(`analysis.register`)도 함께 붙인다 |

## 2. 입력 (`PredictionInput`)

정의하지 않은 키가 있으면 거절한다. 금액은 모두 원 단위다.

### 2.1 최상위

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `schema_version` | `"1.0"` | | 생략하면 `"1.0"` |
| `stock_code` | string | ✓ | 종목 코드 |
| `stock_name` | string | ✓ | 문장에서 이 이름을 "동사"로 바꾼 뒤 임베딩한다 |
| `as_of_date` | date | ✓ | 기준 시점. 이 날짜 이후 자료는 받지 않는다 |
| `induty_code` | string | | 표준산업분류 코드. 앞 3자리만 쓴다 |
| `input_1_dashboard` | object | ✓ | 2.2 |
| `input_2_chunks` | array | | 2.3. 생략하면 문맥 없이 예측한다 |
| `lever` | object | | 2.4. 생략하면 모두 미지정 |
| `price_history` | object | | 2.5 |
| `prev_report` | object | | 2.6 |

### 2.2 `input_1_dashboard`

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `current_price` | number | | 직전 목표가와의 괴리율과 예상 목표가의 기준. 없으면 `price_history.stock`의 마지막 종가 |
| `quarters` | string[] | ✓ | `"YYYYQn"`, 1~12개, 중복 불가. 순서는 상관없다 |
| `is_ytd` | bool[] | ✓ | 분기당 하나. 그 분기의 손익·현금흐름 값이 연초부터의 누계인지 |
| `fin_grid` | object | ✓ | 아래 16계정이 모두 키로 있어야 한다. 값은 `quarters`와 같은 길이의 배열, 없으면 `null` |
| `prelim` | object | | 잠정실적 공시 한 건 |

`fin_grid`의 계정:

| 구분 | 계정 |
|---|---|
| 손익·현금흐름 (10개, `is_ytd` 적용) | `revenue`, `op_income`, `pretax_income`, `net_income`, `cogs`, `sga`, `depreciation`, `interest_expense`, `ocf`, `capex` |
| 재무상태표 (6개, 항상 시점 값) | `total_assets`, `total_liabilities`, `total_equity`, `cash`, `ppe`, `borrowings` |

분기 수에 따라 채워지는 칸이 다르다.

| 넣은 분기 | 전년 동기 대비(YoY) |
|---|---|
| 4분기 | 모두 빈다 |
| 8분기 | 최근 4분기만 채워진다 |
| 12분기 | 최근 8분기가 채워진다 |

`prelim`:

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `period` | string | ✓ | `"YYYYQn"` |
| `announced_date` | date | ✓ | 발표일 |
| `basis` | `"consolidated"` \| `"separate"` | | 연결·별도가 같은 날 나오면 연결을 넣는다 |
| `metrics` | object | ✓ | `revenue`, `op_income`, `pretax_income`, `net_income`, `net_income_controlling`. 분기 값, 없으면 `null` |
| `yoy_pct`, `qoq_pct` | object | | 공시에 적힌 증감률(%). 없으면 해당 칸이 빈다 |

### 2.3 `input_2_chunks[]`

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `chunk_id` | string | ✓ | 입력 안에서 유일. 출력의 `context_pointer`가 이 값으로 가리킨다 |
| `source_type` | enum | ✓ | `NEWS`(뉴스 제목), `IR`(IR 문장), `IR_TABLE`(IR 표의 행), `REPORT_SAME_BROKER`, `REPORT_OTHER`(이전 리포트 문장) |
| `published_date` | date | ✓ | 발행일 |
| `text` | string | ✓ | 문장 하나. `IR_TABLE`이면 행의 항목명 |
| `values` | string[] | | `IR_TABLE` 행의 셀 값. 숫자 추출에만 쓴다 |

모델에는 상한이 없다. 학습 때 상한이 160개였으므로 파이프라인(`pipeline.select_chunks`)이 160개로 자른다. 넘으면 발행일이 최근인 순으로 고르고, `REPORT_OTHER`는 50일 더 오래된 것으로 친다. 단, 문장 수가 `PREDICTION_BYPASS_MAX_CHUNKS`(기본 160)를 넘으면 자르지 않고 이 모델을 건너뛴다(docs/ai/agent-prediction.md 3.1).

### 2.4 `lever`

| 필드 | 타입 | 설명 |
|---|---|---|
| `mode` | enum | `AUTO`(기본), `EARN_REVIEW`, `EARN_PREVIEW`, `COMPANY_EVENT`, `INITIATION`, `STRATEGY_OTHER` |
| `angle_weights` | number[8] \| null | 순서: `numbers`, `segment`, `cause`, `outlook`, `valuation`, `stock_view`, `event`, `title_like` |
| `broker_code` | string \| null | 증권사 코드. 모델이 모르는 코드는 "알 수 없음"으로 들어간다 |

### 2.5 `price_history`

| 필드 | 타입 | 설명 |
|---|---|---|
| `stock[]` | `{date, close, foreign_ratio?}` | 일별 종가와 외국인 보유 비중(%) |
| `kospi[]` | `{date, close}` | KOSPI 일별 종가 |

넣은 값을 모두 쓴다(마지막 값이 최신 종가). 기준일 당일 종가를 넣을지는 호출하는 쪽이 정한다. 120일 수익률까지 채우려면 121거래일 이상이 필요하다.

### 2.6 `prev_report`

같은 증권사의 직전 리포트다. 목표가 변화 방향(`direction`)의 기준점이 된다.

| 필드 | 타입 | 설명 |
|---|---|---|
| `goal_price` | number \| null | 직전 목표가 |
| `opinion` | `BUY` \| `HOLD` \| `SELL` \| null | 직전 투자의견 |
| `published_date` | date \| null | 직전 리포트 발행일 |

### 2.7 거절 조건

아래에 해당하면 `pydantic.ValidationError`가 난다.

- `quarters`와 `is_ytd`, `fin_grid` 각 배열의 길이가 다르다
- `fin_grid`의 키가 16계정과 다르다(빠지거나 모르는 키)
- `quarters`에 같은 분기가 두 번 있거나 표기가 `"YYYYQn"`이 아니다
- `chunk_id`가 중복된다
- 청크, 잠정실적, 주가, 직전 리포트의 날짜가 `as_of_date`보다 뒤다(당일은 허용)
- `prelim`에 모르는 지표 이름이 있다

## 3. 변환 규칙

입력을 텐서로 바꾸는 규칙은 모델 저장소의 `jupeter_v1/inference.py`(`featurize_prediction_input`)에 있다. 결과에 영향을 주는 것만 적는다.

- **분기**: `quarters`를 시간순으로 정렬해 최근 12개만 쓴다.
- **누계 여부**: 값을 누계로 바꾸지 않는다. 손익·현금흐름 칸마다 `is_ytd` 표시를 함께 넣는다. 전년 동기 대비는 두 분기의 `is_ytd`가 같을 때만, 전 분기 대비는 두 분기가 모두 분기 값일 때만 계산한다(재무상태표는 항상).
- **날짜**: 경과일은 `as_of_date − 발행일`이다(당일은 0).
- **현재가**: `current_price`가 없으면 `price_history.stock`의 마지막 종가를 쓴다.
- **문장**: 임베딩 전에 `stock_name`을 "동사"로, 숫자를 "0"으로 바꾼다. 퍼센트·금액·흑자/적자 전환은 원문에서 따로 뽑아 넣는다.
- **없는 값**: `null`이거나 생략한 값은 0이 아니라 "없음"으로 들어간다.
- **모르는 코드**: `induty_code`와 `broker_code`가 모델 사전에 없으면 "알 수 없음"으로 들어간다. `broker_code`가 없으면 "미지정"이다.

## 4. 출력 (`PredictionOutput`)

Jupeter-v1.1은 모든 칸을 채운다. `null`은 입력이 없어 계산할 수 없는 칸뿐이다(현재가도 주가도 없을 때 `predicted_price`, `base_current_price`).

### 4.1 `tuple_prediction`

| 필드 | 설명 |
|---|---|
| `opinion.label` | `BUY` \| `HOLD` \| `SELL`. 비매수 확률이 임계값(체크포인트에 저장) 이상이면 `HOLD`·`SELL` 중 큰 쪽 |
| `opinion.probs` | `BUY`·`HOLD`·`SELL` 3분류 확률, 합이 1 |
| `opinion.non_buy_prob` | 1 − `BUY` |
| `target_price.predicted_return_pct` | 현재가 대비 예상 목표가 상승률(%) |
| `target_price.predicted_price` | 현재가 × (1 + 상승률/100) |
| `target_price.base_current_price` | 입력의 `current_price`, 없으면 마지막 종가 |
| `target_price.direction` | 직전 목표가 대비 `DOWN`/`KEEP`/`UP`. `label`과 합이 1인 `probs` |
| `analysis_type` | `EARN_REVIEW`/`EARN_PREVIEW`/`COMPANY_EVENT`/`INITIATION`/`STRATEGY_OTHER`. `label`과 합이 1인 `probs` |
| `agenda_weights` | 리포트가 다룰 의제 키워드 상위 8개. 8개 안에서 합이 1 |
| `evidence_types` | 근거 유형 11개의 확률. 서로 독립이라 합이 1이 아니다 |
| `surprise` | `BEAT`/`INLINE`/`MISS`. `label`과 합이 1인 `probs` |

`evidence_types`의 키: `vs_expectation`, `segment`, `volume_price_cost`, `one_off`, `estimate`, `valuation`, `shareholder_return`, `orders_guidance_new`, `industry_macro`, `company_event`, `timing`

### 4.2 `grounding_pointers`

| 필드 | 설명 |
|---|---|
| `cell_pointer.top_cells[]` | 가중치 상위 8칸. `table`은 `fin_grid` 또는 `prelim`, `period`는 그 칸의 분기(`prelim`은 잠정실적의 분기) |
| `cell_pointer.fin_heatmap_2d` | `{accounts[16], quarters[n], weights[16][n]}`. 계정 × 분기 가중치 |
| `cell_pointer.account_weights` | 16계정 가중치(히트맵을 분기로 합한 값) |
| `cell_pointer.prelim_weights` | 잠정 5지표 가중치. `account_weights`와 합쳐 1 |
| `context_pointer[]` | `{chunk_id, weight}`. 가중치 내림차순, 합이 1. 청크가 없으면 빈 배열 |

### 4.3 `model`

| 필드 | 설명 |
|---|---|
| `name`, `revision` | 체크포인트 저장소와 커밋 해시 |
| `embed_model`, `embed_revision` | 문장 임베더 |
| `warnings[]` | 입력이 학습 조건과 달라 결과 해석에 주의가 필요한 사유 |

경고가 나오는 경우:

- 주가 입력이 없다
- 청크가 없다

## 5. 예시

sample 97703(SK텔레콤, 기준일 2026-11-05)을 실제로 돌린 결과다. 입력의 재무 격자와 주가는 길어서 줄였다. 전체 입력은 [tests/fixtures/sample_97703.json](../tests/fixtures/sample_97703.json)에 있다.

입력:

```json
{
  "schema_version": "1.0",
  "stock_code": "017670",
  "stock_name": "SK텔레콤",
  "as_of_date": "2026-11-05",
  "induty_code": "61220",
  "input_1_dashboard": {
    "current_price": null,
    "quarters": ["2024Q3", "2024Q4", "2025Q1", "2025Q2", "2025Q3", "2025Q4"],
    "is_ytd": [true, true, true, true, true, true],
    "fin_grid": { "revenue": ["…6개"], "…(16계정)…": [] },
    "prelim": {
      "period": "2026Q3",
      "announced_date": "2026-11-04",
      "basis": "consolidated",
      "metrics": {
        "revenue": 4497300000000,
        "op_income": 552300000000,
        "pretax_income": 609200000000,
        "net_income": 411800000000,
        "net_income_controlling": 413300000000
      },
      "yoy_pct": { "revenue": 13.05, "op_income": 1040.28 },
      "qoq_pct": { "revenue": 3.17, "op_income": -2.43 }
    }
  },
  "input_2_chunks": [
    { "chunk_id": "c_01", "source_type": "NEWS", "published_date": "2026-11-04",
      "text": "SK텔레콤 3분기 영업이익 67% 증가…AI 데이터센터 매출 2배로" },
    { "chunk_id": "c_02", "source_type": "IR", "published_date": "2026-11-04",
      "text": "SK브로드밴드 데이터센터 가동률 상승으로 분기 최대 영업이익 달성" }
  ],
  "lever": { "mode": "EARN_REVIEW", "angle_weights": null, "broker_code": "18" },
  "price_history": { "stock": ["…126일"], "kospi": ["…66일"] },
  "prev_report": { "goal_price": 118000, "opinion": "BUY", "published_date": "2026-10-14" }
}
```

출력(소수 셋째 자리로 반올림):

```json
{
  "schema_version": "1.0",
  "tuple_prediction": {
    "opinion": {
      "label": "BUY",
      "probs": { "BUY": 1.0, "HOLD": 0.0, "SELL": 0.0 },
      "non_buy_prob": 0.0
    },
    "target_price": {
      "predicted_price": 128901.5,
      "predicted_return_pct": 65.26,
      "base_current_price": 78000.0,
      "direction": { "label": "KEEP", "probs": { "DOWN": 0.034, "KEEP": 0.963, "UP": 0.003 } }
    },
    "analysis_type": {
      "label": "EARN_REVIEW",
      "probs": { "EARN_REVIEW": 0.961, "EARN_PREVIEW": 0.01, "COMPANY_EVENT": 0.011, "INITIATION": 0.011, "STRATEGY_OTHER": 0.007 }
    },
    "agenda_weights": [
      { "keyword": "감가상각비", "weight": 0.155 }, { "keyword": "B2B", "weight": 0.153 },
      { "keyword": "비용", "weight": 0.144 }, { "keyword": "컨센서스", "weight": 0.118 },
      { "keyword": "CAPEX", "weight": 0.118 }, { "keyword": "수익", "weight": 0.11 },
      { "keyword": "AI", "weight": 0.104 }, { "keyword": "효율화", "weight": 0.098 }
    ],
    "evidence_types": {
      "vs_expectation": 0.476, "segment": 0.691, "volume_price_cost": 0.721, "one_off": 0.508,
      "estimate": 0.044, "valuation": 0.149, "shareholder_return": 0.609, "orders_guidance_new": 0.366,
      "industry_macro": 0.162, "company_event": 0.483, "timing": 0.315
    },
    "surprise": { "label": "BEAT", "probs": { "BEAT": 0.947, "INLINE": 0.044, "MISS": 0.009 } }
  },
  "grounding_pointers": {
    "cell_pointer": {
      "top_cells": [
        { "table": "prelim", "account": "op_income", "period": "2026Q3", "weight": 0.256 },
        { "table": "prelim", "account": "revenue", "period": "2026Q3", "weight": 0.235 },
        { "table": "fin_grid", "account": "revenue", "period": "2025Q4", "weight": 0.076 },
        { "table": "fin_grid", "account": "op_income", "period": "2025Q4", "weight": 0.074 },
        { "table": "fin_grid", "account": "depreciation", "period": "2025Q4", "weight": 0.061 },
        "…(8칸)…"
      ],
      "fin_heatmap_2d": { "accounts": ["revenue", "…16계정…"], "quarters": ["2024Q3", "…", "2025Q4"], "weights": ["…16 × 6…"] },
      "prelim_weights": {
        "revenue": 0.235, "op_income": 0.256, "pretax_income": 0.0,
        "net_income": 0.038, "net_income_controlling": 0.0
      },
      "account_weights": { "revenue": 0.154, "op_income": 0.154, "depreciation": 0.117, "…(16계정)…": 0.0 }
    },
    "context_pointer": [
      { "chunk_id": "c_02", "weight": 0.851 },
      { "chunk_id": "c_01", "weight": 0.149 }
    ]
  },
  "model": {
    "name": "skala3-telescope/Jupeter-v1.1",
    "revision": "7d0b3fa1f550b147b6102a10a30c0a605090aa94",
    "embed_model": "skala3-telescope/kf_deberta_ft-finale",
    "embed_revision": "7dbdb04d3160a185b40ddcce1ccffb9bb328d7aa",
    "warnings": []
  }
}
```

## 6. 설정

모델 버전은 환경변수가 아니라 `services/model-server/models.env` 한 파일에 둔다. agent의 설정은 `MODEL_SERVER_URL`(모델 서빙 주소)뿐이다.

| 키 | 값 |
|---|---|
| `PREDICTION_MODEL_REPO` | `skala3-telescope/Jupeter-v1.1` |
| `PREDICTION_MODEL_REVISION` | 40자리 커밋 해시 |
| `PREDICTION_EMBED_MODEL` | `skala3-telescope/kf_deberta_ft-finale` |
| `PREDICTION_EMBED_REVISION` | 40자리 커밋 해시 |

모델을 바꿀 때는 이 파일에서 저장소와 revision을 함께 바꾼다. 모델 코드도 그 커밋에서 받으므로 학습 코드와 서빙 코드가 어긋나지 않는다. 출력의 `model`에 실제로 쓴 값이 실린다. 장치는 모델 서빙이 cuda → mps → cpu 순으로 고른다.

## 7. 알려진 한계

- **주가와 직전 리포트가 없으면 예측이 크게 달라진다.** 위 샘플에서 `price_history`와 `prev_report`를 빼고 `lever.mode`를 `AUTO`로 두면 예상 상승률 65.3% → 36.5%, KEEP 0.96 → 0.85가 된다.
- **기준 시점이 분기 말일이면 그 분기 잠정실적을 넣을 수 없다.**
- **문맥의 기여가 작다.** 모델 카드에서 문장을 빼도 목표가 방향 F1이 0.016 내려간다(근거 유형 AUC는 0.058).
- **정확도(모델 카드)**: 목표가 방향 F1 0.741(test)·0.690(holdout), 예상 상승률 MAE 18.0%p·21.5%p, analysis_type 정확도 73.4%·80.8%.
- **체크포인트 로드**: 모델 코드가 `torch.load(weights_only=False)`로 읽는다. 팀 저장소의 고정 커밋만 받는다.

## 8. 버전

`null`인 칸을 채우는 것은 같은 1.0 안에서 한다. 필드를 지우거나 뜻을 바꾸면 `schema_version`을 올린다.
