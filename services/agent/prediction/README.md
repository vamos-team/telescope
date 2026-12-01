# 예측모델 입출력 명세 (스키마 1.0)

예측모델에 넣는 입력과 받는 출력의 모양이다. 같은 명세를 쓰는 백엔드가 둘이다: **D7**(`d7.py`, 기본)과 **htca**(`predictor.py`, 지금 Jupeter-v0). 고르는 법과 질문 파이프라인은 [docs/ai/prediction.md](../../../docs/ai/prediction.md). 기준은 [schema.py](schema.py)이고, 이 문서와 코드가 다르면 코드가 맞다.

- htca 모델: `skala3-telescope/Jupeter-v0` (revision `735a9342751ff64ee4cd30da5bfeeed75fc143f1`)
- D7 모델: `skala3-telescope/jupeter-kv-injection` `d7/` (revision `8fd5abc29a6626044e18c691146319a2b9a48dcd`)
- 문장 임베더: `skala3-telescope/kf_deberta_ft-finale` (revision `7dbdb04d3160a185b40ddcce1ccffb9bb328d7aa`)

## 1. 범위

이 명세는 HTTP 경로가 아니라 파이썬 함수의 입출력이다. HTTP 경로와 작업 관리는 `libs/job-shell`과 `docs/backend/ai-contract.md`가 정한다.

```python
from prediction.predictor import Predictor

predictor = Predictor.from_hub()      # 체크포인트와 임베더를 한 번 받아 둔다
output = predictor.predict(payload)   # dict 또는 PredictionInput → PredictionOutput
```

이 출력은 계약 2.14의 예측 결과(`questions`, `assumptions`)가 아니다. 질문 생성 단계가 쓰는 중간 신호다.

입력 조립·신호 보고서·질문 생성은 `pipeline.py`에 있다(docs/ai/prediction.md). 아직 없는 것: retrieval 공급원과 job-shell 등록.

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
| `current_price` | number | | 모델 입력으로 쓰지 않는다. 출력의 `base_current_price`로 그대로 나간다 |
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

모델에는 96개까지 들어간다. 넘으면 발행일이 최근인 순으로 고르고, `REPORT_OTHER`는 50일 더 오래된 것으로 친다.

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

기준일 전날까지의 값만 쓴다. 기준일 당일 종가는 넣어도 쓰지 않는다. 120일 수익률까지 채우려면 121거래일 이상이 필요하다.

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

입력을 텐서로 바꾸는 규칙은 [features.py](features.py)에 있다. 결과에 영향을 주는 것만 적는다.

- **누계 변환**: 학습 데이터의 손익·현금흐름 값은 전부 연초부터의 누계다. `is_ytd: false`인 분기는 같은 해 앞 분기를 더해 누계로 바꾼다. 앞 분기가 입력에 없으면 분기 값 그대로 넣고 경고를 남긴다.
- **같은 날 자료**: 발행일이 기준일과 같으면 하루 전 자료로 친다.
- **없는 값**: `null`이거나 생략한 값은 0이 아니라 "없음"으로 들어간다.
- **모르는 코드**: `induty_code`와 `broker_code`가 모델 사전에 없으면 "알 수 없음"으로 들어간다.

## 4. 출력 (`PredictionOutput`)

값이 `null`인 칸은 그 모델에 그 출력을 내는 헤드가 없다는 뜻이다. 0이나 "모름"이 아니다. 아래 표의 v0 열은 htca(Jupeter-v0) 기준이다. D7은 `analysis_type`만 `null`이고 나머지를 모두 채운다(prediction.md 2.2).

### 4.1 `tuple_prediction`

| 필드 | v0 | 설명 |
|---|---|---|
| `opinion.label` | `BUY` \| `NON_BUY` | 비매수 확률이 임계값(체크포인트의 0.9) 이상이면 `NON_BUY` |
| `opinion.probs` | `BUY`만 | `BUY` = 1 − 비매수 확률. `HOLD`·`SELL`은 `null` |
| `opinion.non_buy_prob` | 값 | 비매수(HOLD·SELL) 확률 |
| `target_price.predicted_price` | `null` | |
| `target_price.predicted_return_pct` | `null` | |
| `target_price.base_current_price` | 값 | 입력의 `current_price` 그대로 |
| `target_price.direction` | 값 | 직전 목표가 대비 `DOWN`/`KEEP`/`UP`. `label`과 합이 1인 `probs` |
| `analysis_type` | `null` | |
| `agenda_weights` | `null` | |
| `evidence_types` | 값 | 근거 유형 11개의 확률. 서로 독립이라 합이 1이 아니다 |
| `surprise` | 값 | `BEAT`/`INLINE`/`MISS`. `label`과 합이 1인 `probs` |

`evidence_types`의 키: `vs_expectation`, `segment`, `volume_price_cost`, `one_off`, `estimate`, `valuation`, `shareholder_return`, `orders_guidance_new`, `industry_macro`, `company_event`, `timing`

### 4.2 `grounding_pointers`

| 필드 | v0 | 설명 |
|---|---|---|
| `cell_pointer.top_cells[]` | 값 | 가중치 상위 5칸. `table`은 `fin_grid` 또는 `prelim` |
| `cell_pointer.top_cells[].period` | 일부 | `prelim` 칸은 잠정실적의 분기, `fin_grid` 칸은 `null`(포인터에 분기 축이 없다) |
| `cell_pointer.fin_heatmap_2d` | `null` | |
| `cell_pointer.account_weights` | 값 | 16계정 가중치 |
| `cell_pointer.prelim_weights` | 값 | 잠정 5지표 가중치. `account_weights`와 합쳐 1 |
| `context_pointer[]` | 값 | `{chunk_id, weight}`. 가중치 내림차순, 합이 1. 청크가 없으면 빈 배열 |

`context_pointer`에는 모델에 들어간 청크만 나온다. 96개 제한으로 빠진 청크는 없다.

### 4.3 `model`

| 필드 | 설명 |
|---|---|
| `name`, `revision` | 체크포인트 저장소와 커밋 해시 |
| `embed_model`, `embed_revision` | 문장 임베더 |
| `warnings[]` | 입력이 학습 조건과 달라 결과 해석에 주의가 필요한 사유 |

경고가 나오는 경우:

- 누계로 바꿀 앞 분기가 없어 분기 값 그대로 넣었다
- 주가 입력이 없다
- 직전 목표가가 없다
- 청크가 96개를 넘어 일부만 넣었다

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
    "current_price": 78200,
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
      "probs": { "BUY": 1.0, "HOLD": null, "SELL": null },
      "non_buy_prob": 0.0
    },
    "target_price": {
      "predicted_price": null,
      "predicted_return_pct": null,
      "base_current_price": 78200.0,
      "direction": { "label": "KEEP", "probs": { "DOWN": 0.079, "KEEP": 0.908, "UP": 0.013 } }
    },
    "analysis_type": null,
    "agenda_weights": null,
    "evidence_types": {
      "vs_expectation": 0.824, "segment": 0.59, "volume_price_cost": 0.779, "one_off": 0.687,
      "estimate": 0.132, "valuation": 0.212, "shareholder_return": 0.547, "orders_guidance_new": 0.369,
      "industry_macro": 0.107, "company_event": 0.164, "timing": 0.318
    },
    "surprise": { "label": "BEAT", "probs": { "BEAT": 0.772, "INLINE": 0.164, "MISS": 0.063 } }
  },
  "grounding_pointers": {
    "cell_pointer": {
      "top_cells": [
        { "table": "prelim", "account": "op_income", "period": "2026Q3", "weight": 0.303 },
        { "table": "prelim", "account": "revenue", "period": "2026Q3", "weight": 0.265 },
        { "table": "fin_grid", "account": "op_income", "period": null, "weight": 0.15 },
        { "table": "fin_grid", "account": "depreciation", "period": null, "weight": 0.135 },
        { "table": "fin_grid", "account": "revenue", "period": null, "weight": 0.127 }
      ],
      "fin_heatmap_2d": null,
      "prelim_weights": {
        "revenue": 0.265, "op_income": 0.303, "pretax_income": 0.0,
        "net_income": 0.009, "net_income_controlling": 0.0
      },
      "account_weights": { "revenue": 0.127, "op_income": 0.15, "depreciation": 0.135, "…(16계정)…": 0.0 }
    },
    "context_pointer": [
      { "chunk_id": "c_01", "weight": 0.671 },
      { "chunk_id": "c_02", "weight": 0.329 }
    ]
  },
  "model": {
    "name": "skala3-telescope/Jupeter-v0",
    "revision": "735a9342751ff64ee4cd30da5bfeeed75fc143f1",
    "embed_model": "skala3-telescope/kf_deberta_ft-finale",
    "embed_revision": "7dbdb04d3160a185b40ddcce1ccffb9bb328d7aa",
    "warnings": []
  }
}
```

## 6. 설정

| 환경변수 | 기본값 |
|---|---|
| `PREDICTION_MODEL_REPO` | `skala3-telescope/Jupeter-v0` |
| `PREDICTION_MODEL_REVISION` | 코드에 고정된 커밋 해시 |
| `PREDICTION_EMBED_MODEL` | `skala3-telescope/kf_deberta_ft-finale` |
| `PREDICTION_EMBED_REVISION` | 코드에 고정된 커밋 해시 |

모델을 바꿀 때는 저장소와 revision을 함께 바꾼다. 출력의 `model`에 실제로 쓴 값이 실린다. 백엔드 선택(`PREDICTION_BACKEND`)과 D7 설정은 prediction.md 6장.

## 7. 알려진 한계

- **주가와 직전 리포트가 없으면 예측이 크게 달라진다.** 위 샘플에서 `price_history`와 `prev_report`를 빼고 `lever.mode`를 `AUTO`로 두면 KEEP 0.91 → 0.68, 비매수 확률 0.00 → 0.43이 된다.
- **기준 시점이 분기 말일이면 그 분기 잠정실적을 넣을 수 없다.** 학습 데이터의 54%는 잠정실적 직후 리포트(`EARN_REVIEW`)다.
- **문맥의 기여가 작다.** 학습 때 공개한 지표에서 IR이나 뉴스를 빼도 목표가 방향 정확도가 0.727로 거의 같았다.
- **D7**: 연구용 체크포인트다. 예상 수익률은 상수 예측보다 오차가 크고 목표가 방향 F1이 0.43이다(모델 카드). 의제 키워드는 문장 조각에서 후보를 뽑으므로 조각이 없으면 `null`이다.
- **정확도(v0)**: holdout 1,538건에서 목표가 방향 0.735(항상 같은 답을 낼 때 0.452), 서프라이즈 0.563(같은 기준 0.442).

## 8. 버전

`null`인 칸을 채우는 것은 같은 1.0 안에서 한다. 필드를 지우거나 뜻을 바꾸면 `schema_version`을 올린다.
