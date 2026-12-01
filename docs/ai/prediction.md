# 애널리스트 질문 예측(`PREDICTION`) 파이프라인

> 전체 흐름과 검토(`ANALYSIS`)는 [agent-pipeline.md](agent-pipeline.md)를 따른다. 이 문서는 질문 단계만 자세히 정한다.
> 예측모델 입출력 명세(스키마 1.0)는 [services/agent/prediction/README.md](../../services/agent/prediction/README.md)다.
> 코드: `services/agent/prediction/`(`pipeline.py`, `signals.py`, `questions.py`, `d7.py`, `predictor.py`).

## 1. 한눈에 보기

예측모델은 질문 문장을 만들지 않는다. 모델이 내는 것은 "애널리스트가 무엇을 다룰지"에 대한 **신호**다. 이 신호를 사람이 읽는 **신호 보고서**로 바꾸고, 그 아래에 LLM이 **질문**을 붙인다.

```mermaid
flowchart TB
  classDef code fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef model fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef llm fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  classDef ext fill:#f3f4f6,stroke:#6b7280,color:#111827
  classDef out fill:#dcfce7,stroke:#16a34a,color:#14532d

  subgraph IN["입력"]
    direction LR
    REQ["요청<br/>asOfDate · 허용 문서 · 고른 주장"]:::ext
    RT["retrieval<br/>재무 수치 · 문서 조각"]:::ext
    CFG["설정<br/>대상 회사 · 가정 태그"]:::ext
  end

  S1["① 입력 조립<br/>기준 시점 이후 제외 · 폴백 없음"]:::code
  subgraph M["② 예측모델 (PREDICTION_BACKEND)"]
    direction LR
    D7["d7 (기본)<br/>Kanana 2.1B + LoRA"]:::model
    HT["htca<br/>Jupeter-v0, v1.1 예정"]:::model
  end
  S3["③ 가정<br/>최근 분기 공시값(십억원)"]:::code
  S4["④ 신호 보고서<br/>chunk_id → cite"]:::code
  S5["⑤ 질문<br/>topic · q · why · level · cite"]:::llm
  S6["⑥ 확인<br/>cite · 숫자 검사"]:::code
  RES["result<br/>questions · assumptions · meta.signals"]:::out

  IN --> S1
  S1 -->|PredictionInput| M
  M -->|PredictionOutput| S4
  S1 -->|재무 수치| S3
  S4 --> S5
  S3 --> S5
  S5 --> S6 --> RES
```

| 색 | 맡는 것 |
|---|---|
| 파랑 | 코드 |
| 노랑 | 예측모델 |
| 보라 | LLM |
| 초록 | 결과 |

```
JobContext(asOfDate, 허용 문서) + payload(review: 고른 주장, dataVersion, allowedDocuments)
  │
  ▼
① 입력 조립 ··········· 코드 + retrieval   재무 수치·문서 조각 → PredictionInput(명세 1.0), chunk_id ↔ cite 대응표
  ▼
② 예측 ················ 모델(D7 | htca)     PredictionOutput(명세 1.0)
  ▼
③ 가정 ················ 코드               대상 회사 최근 분기 공시값(십억원)
  ▼
④ 신호 보고서 ········· 코드               이름·cite로 바꾼 신호. chunk_id는 여기서 사라진다
  ▼
⑤ 질문 ················ LLM                topic · q · why · level · cite
  ▼
⑥ 확인 ················ 코드               없는 cite 제거, 근거에 없는 숫자가 든 글 비우기
  ▼
result = { schemaVersion, questions, assumptions, meta: { signals(신호 보고서), droppedCites, … } }
```

| 단계 | 맡는 것 | 하지 않는 것 |
|---|---|---|
| ① ③ ④ ⑥ | 코드. 숫자 계산·단위 변환·기준 시점 필터·cite 확인 | LLM 호출 |
| ② | 예측모델. 분류 확률·가중치·키워드 순위 | 문장 생성 |
| ⑤ | LLM. 질문 문장과 이유, 근거 고르기(cite) | 숫자 계산, 근거 ID 만들기, 발행일 쓰기 |

## 2. 예측모델(② 단계)

### 2.1 백엔드 두 개

②는 `PredictionInput → PredictionOutput` 함수 하나다. 두 모델이 같은 명세 1.0을 쓰므로 뒤 단계는 어느 모델이 꽂혔는지 모른다. `PREDICTION_BACKEND`로 고른다.

| 값 | 모델 | 상태 |
|---|---|---|
| `d7` (기본) | [`skala3-telescope/jupeter-kv-injection`](https://huggingface.co/skala3-telescope/jupeter-kv-injection) `d7/`. Kanana 1.5 2.1B + LoRA + 표·글 KV 주입 | 동작. 코드가 공개돼 있다 |
| `htca` | `prediction/predictor.py`의 HTCA. 지금은 Jupeter-v0 | [Jupeter-v1.1](https://huggingface.co/skala3-telescope/Jupeter-v1.1)은 소스를 받으면 바꾼다(2.3) |

출력의 `model.name`·`model.revision`에 실제로 돈 모델이 남고, 결과 `meta.signals.model`에도 실린다. 평가 때 어느 모델의 신호였는지 구분한다.

### 2.2 D7

- **받는 방법**: 모델 코드(`code/`)는 저장소에 복사하지 않는다. 실행 때 가중치와 **같은 커밋**에서 받아 그대로 import한다(`prediction/d7.py`). 학습 코드와 서빙 코드가 어긋나지 않게 하려는 것이다. 커밋을 고정하므로 받는 코드도 바뀌지 않는다.

  | 받는 것 | 저장소 | revision |
  |---|---|---|
  | 코드·가중치(`code/`, `d7/`) | `skala3-telescope/jupeter-kv-injection` | `8fd5abc29a6626044e18c691146319a2b9a48dcd` |
  | 베이스 LLM | `kakaocorp/kanana-1.5-2.1b-base` | `83fdd4426138b2becb3b33197126de2e4f5dfcd3` |
  | 문장 임베더(v2.1) | `skala3-telescope/kf_deberta_ft-finale` | `7dbdb04d3160a185b40ddcce1ccffb9bb328d7aa` (htca와 같음) |

- **의존성**: D7 코드가 파일 맨 위에서 `pandas`를 import해 `pandas==3.1.1`을 더했다. README는 `transformers==4.57.1`, `numpy<2`를 적었지만 agent의 고정 버전(`transformers==5.23.0`, `numpy==2.5.4`)에서 동작을 확인했다.
- **transformers 5.x 설정 검사**: 5.x는 "hidden size가 헤드 수로 나눠져야 한다"고 검사해 Kanana(hidden 1792, 헤드 24, `head_dim` 128 명시)를 거절한다. `head_dim`이 설정에 있을 때 그 오류 하나만 넘긴다(`allow_explicit_head_dim`). 다른 검사 오류는 그대로 난다.
- **실행 비용**: CPU에서 처음 받기 약 4GB, 로드 15~50초, 한 건 추론 약 5초(로컬 확인). GPU가 있으면 bf16으로 돈다. 기동할 때 한 번 올려 둔다(agent-pipeline.md F6).
- **채우는 출력**: 투자의견 3분류, 목표가 방향, 예상 수익률, 근거 유형 11개, 서프라이즈, 의제 키워드 상위 5개, 재무 칸 히트맵(계정 × 분기), 문장 가중치. `analysis_type`은 `null`이다(라벨 정의 없음).
- **알려진 한계**(모델 카드): 연구용 체크포인트다. 예상 수익률은 늘 같은 값을 내는 기준보다 오차가 커서 **질문 근거로 쓰지 않는다**(LLM에 주지 않음, 보고서에만 남김). 목표가 방향 F1 0.43. 근거 가리키기(Hit@10 0.93)와 의제 키워드는 안정적이다.

### 2.3 Jupeter-v1.1 (HTCA)

- 저장소에는 `best_jupeter_v1.pt`(가중치)와 `metrics_jupeter_v1.json`만 있다. 체크포인트 설정(`model_cfg`: d_model 384, axial 2, fusion 2, decoder 5, task query 19)이 지금 `prediction/htca/model.py`(v0)와 달라 그대로는 읽히지 않는다.
- **파라미터만으로는 돌릴 수 없다.** state_dict는 이름 붙은 숫자 배열이고, 층 순서·잔차·정규화 위치·gate 입력·task query와 헤드의 대응·포인터 정규화 같은 계산은 코드에만 있다. 모양에 맞춰 다시 짜면 로드는 되지만 출력이 맞는지 확인할 수 없다.
- 모델 담당에게 받을 것:
  1. 모델 클래스(forward). 또는 계산까지 담은 파일(`torch.export`, TorchScript, ONNX). 이 경우 `model.py` 없이 그 파일만 읽는다.
  2. `atype` 5개 라벨 이름
  3. 목표가 수익률 정의가 D7(`log(목표가 / 기준일 전날 종가)`)과 같은지
  4. 같은 입력의 골든 출력 1건(`tests/fixtures/sample_97703.json`)
- 받으면 `prediction/htca/`와 `predictor.py`의 기본 repo·revision·파일명·헤드 매핑만 바꾼다. 출력 칸 채우는 규칙은 D7(`code/d7/predict.py`의 `assemble`)과 맞춘다: `non_buy_prob` = HOLD + SELL, 의제는 상위 5개를 softmax, 히트맵은 계정 × 분기.

## 3. 단계별 입출력

예시의 숫자와 문장은 모양을 보이려는 것이다. ②의 출력만 D7을 실제로 돌린 값이다(SKT sample 97703, 문장 2개).

### 3.1 ① 입력 조립 (`pipeline.assemble`)

| 입력 | 어디서 | 규칙 |
|---|---|---|
| 재무 수치 `FinRow{account, period, value(원), cite, published_date}` | retrieval(`FinSource`) | 공시일 ≤ `asOfDate`만. 같은 칸은 그중 마지막 공시(정정). 최근 12분기. 손익·현금흐름은 누계(`is_ytd` 모두 `true`) |
| 문서 조각 `DocChunk{cite, source_type, published_date, text}` | retrieval(`DocSource`) | 허용 문서 안, 발행일 ≤ `asOfDate` |
| 고른 주장의 근거 | `review.claims[].evidence[]` | 출처가 IR·뉴스·리포트인 근거의 `label`을 문장으로 넣는다. 공시 근거는 재무 격자에 이미 있고, 사내 자료는 모델 학습에 없던 종류라 넣지 않는다 |
| 대상 회사 | 설정 `PREDICTION_STOCK_*`(기본 SKT) | agent-pipeline.md 2.6 G5 |
| `lever` | 코드 | `mode = EARN_PREVIEW`(agent-pipeline.md 4.2 (가)) |

- 조각마다 `chunk_id`(`c_001`…)를 붙이고 `chunk_id → {cite, text}`를 남긴다. `chunk_id`는 ②의 입력·출력에만 있다.
- **기준 시점 이후 자료는 빼고, 빼고 나서 비어도 다른 자료로 채우지 않는다.** 재무 수치가 하나도 남지 않으면 작업을 실패시킨다("기준 시점 이전 재무 수치가 없어 질문을 만들 수 없습니다.").
- 주가·직전 리포트·잠정실적은 공급원이 없어 늘 빠진다. `meta.signals.missingInputs`에 남긴다(agent-pipeline.md 4.5).

### 3.2 ② 예측 (`PredictionOutput`)

```json
{
  "tuple_prediction": {
    "opinion": { "label": "BUY", "probs": { "BUY": 0.7481, "HOLD": 0.2497, "SELL": 0.0022 }, "non_buy_prob": 0.2519 },
    "target_price": { "predicted_price": 110998.0, "predicted_return_pct": 41.9409, "base_current_price": null,
                      "direction": { "label": "KEEP", "probs": { "DOWN": 0.1237, "KEEP": 0.7576, "UP": 0.1187 } } },
    "analysis_type": null,
    "agenda_weights": [ { "keyword": "데이터센터", "weight": 0.7501 }, { "keyword": "SK브로드밴드", "weight": 0.1816 },
                        { "keyword": "배로", "weight": 0.0683 } ],
    "evidence_types": { "vs_expectation": 0.5185, "volume_price_cost": 0.497, "shareholder_return": 0.3118, "segment": 0.2707, "…": "11개" },
    "surprise": { "label": "BEAT", "probs": { "BEAT": 0.5075, "INLINE": 0.3432, "MISS": 0.1493 } }
  },
  "grounding_pointers": {
    "cell_pointer": { "top_cells": [ { "table": "prelim", "account": "op_income", "period": "2026Q3", "weight": 0.6599 },
                                     { "table": "prelim", "account": "revenue", "period": "2026Q3", "weight": 0.339 } ],
                      "fin_heatmap_2d": { "accounts": ["…16계정"], "quarters": ["…"], "weights": [["…"]] }, "…": "…" },
    "context_pointer": [ { "chunk_id": "c_01", "weight": 0.7167 }, { "chunk_id": "c_02", "weight": 0.2833 } ]
  },
  "model": { "name": "skala3-telescope/jupeter-kv-injection", "revision": "8fd5abc29a6626044e18c691146319a2b9a48dcd",
             "embed_model": "skala3-telescope/kf_deberta_ft-finale", "embed_revision": "7dbdb04d3160a185b40ddcce1ccffb9bb328d7aa",
             "warnings": ["2024Q3: 누계 값을 분기 값으로 바꿀 앞 분기가 없어 손익·현금흐름 7칸을 쓰지 않았습니다"] }
}
```

- 의제 키워드는 문장 조각에서 후보를 뽑는다. 조각이 없으면 `agenda_weights`가 `null`이다. "배로"(← "2배로")처럼 후보 추출의 잡음이 섞일 수 있다.
- 모델이 실패하면 작업을 실패시킨다("예측 모델을 실행하지 못했습니다.", agent-pipeline.md G8 (a)). 신호 없는 질문을 같은 결과처럼 저장하지 않는다.

### 3.3 ③ 가정 (`pipeline.build_assumptions`)

- 태그마다 그 계정의 가장 최근 분기 공시값을 원 → 십억원(소수 첫째 자리)으로 바꾼다. 값·기간·cite·발행일이 모두 ①의 재무 수치에서 온다. LLM을 거치지 않는다.
- 가정 태그(G6): 기본 `rev`, `opi`, `da`. 데모 `deliverables[].assume` 합집합(`rev`, `opi`, `comm`, `opex`, `labor`, `da`) 중 재무 격자 16계정에 있는 것만이다. `comm`·`opex`·`labor`는 16계정에 없어 가정을 만들 수 없다(`meta.warnings`에 남김).

| 태그 | 계정 |
|---|---|
| `rev` | `revenue` 매출액 |
| `opi` | `op_income` 영업이익 |
| `ni` | `net_income` 당기순이익 |
| `da` | `depreciation` 감가상각비 |
| `capex` | `capex` 설비투자 |

- 손익 값은 누계(연초 ~ 분기 말)다. 기준 시점이 분기 말일(C2)이면 최근 분기는 대개 전년 4분기라 연간 값과 같다.

### 3.4 ④ 신호 보고서 (`signals.build_report`)

```json
{
  "model": { "backend": "d7", "name": "skala3-telescope/jupeter-kv-injection", "revision": "8fd5abc2…" },
  "opinion": { "label": "BUY", "prob": 0.748 },
  "targetDirection": { "label": "KEEP", "prob": 0.758 },
  "expectedReturnPct": 41.94,
  "surprise": { "label": "BEAT", "prob": 0.508 },
  "analysisType": null,
  "evidenceTypes": [ { "type": "vs_expectation", "name": "기대치 비교", "prob": 0.519 },
                     { "type": "volume_price_cost", "name": "물량·가격·비용", "prob": 0.497 },
                     { "type": "shareholder_return", "name": "주주환원", "prob": 0.312 } ],
  "agenda": [ { "keyword": "데이터센터", "weight": 0.75 }, { "keyword": "SK브로드밴드", "weight": 0.182 } ],
  "focusCells": [ { "table": "fin_grid", "account": "op_income", "name": "영업이익", "period": "2025Q4",
                    "cite": "[20260318000532:D310000#r3c1]", "weight": 0.66 } ],
  "focusChunks": [ { "cite": "[doc:41]", "text": "SK브로드밴드 데이터센터 가동률 상승으로 …", "weight": 0.717 } ],
  "missingInputs": ["주가", "직전 리포트", "잠정실적"],
  "warnings": ["…모델 경고"]
}
```

| 칸 | 규칙 |
|---|---|
| `evidenceTypes` | 확률 상위 3개. 근거 유형 11개는 서로 독립이라 합이 1이 아니다 |
| `focusCells`, `focusChunks` | 가중치 0.05 이상, 상위 3개. 재무 칸은 ①의 수치에서 cite를 붙인다(잠정실적 칸과 분기가 없는 칸은 `cite: null`). 문장은 `chunk_id` 대신 cite |
| `expectedReturnPct` | 보고서에만 남긴다. LLM에 주지 않는다(2.2) |
| `missingInputs`, `warnings` | 모델에 들어가지 못한 입력과 모델 경고. LLM이 신호를 단정하지 않게 함께 준다 |

이 보고서는 결과 `meta.signals`로 나간다. 화면에서 "신호 보고서 → 질문" 순으로 보여 줄지는 research·frontend가 정한다.

### 3.5 ⑤ 질문 (`questions.generate_questions`)

- LLM은 함수로 주입한다: `llm(messages, json_schema) → dict`. 공급자는 OpenAI(`OPENAI_API_KEY`)로 할 예정이다. 구현체와 SDK 버전은 등록(5장) 때 정한다.
- 입력(사용자 메시지, JSON): `claims`(id·text·tags·근거 cite·label), `signals`(보고서에서 `model`·`expectedReturnPct`를 뺀 것), `assumptions`, `citable`(인용할 수 있는 cite와 내용).
- `citable` = 고른 주장의 근거 + 가정의 재무 수치 + 주목 칸의 재무 수치 + 주목 문장. 이 밖의 cite는 ⑥에서 뺀다.
- 출력:

```json
{ "questions": [ { "topic": "AI DC 수익성", "tags": ["da"], "q": "…", "why": "…", "level": "높음", "cite": ["[20260318000532:D320000#r5c1]", "[doc:41]"] } ] }
```

- 규칙(시스템 프롬프트): 질문 3~6개, `level`은 `높음`·`보통`, cite는 `citable`의 ID만, 글에 새 숫자를 쓰지 않고 모델 확률·가중치도 쓰지 않는다, `missingInputs`가 있으면 신호만으로 단정하지 않는다, `tags`는 주장의 태그 중에서.
- pydantic으로 검증한다. 틀리면 오류를 알려 한 번 다시 부르고, 또 틀리면 "질문을 만들지 못했습니다."로 실패한다(agent-pipeline.md 2.4).

### 3.6 ⑥ 확인 (`pipeline.check_questions`)

1. `citable`에 없는 cite를 뺀다. 근거를 모두 잃은 질문은 뺀다.
2. `q`·`why`의 숫자를 인용한 근거 내용의 숫자와 견준다. 기간 표기(`2025년`, `2025Q4`, `4Q25`, `3분기`)는 검사하지 않는다.
   - `why`에 근거에 없는 숫자가 있으면 `why`를 비운다.
   - `q`에 있으면 질문을 뺀다(질문 문장 자체가 틀린 숫자를 전제하므로).
3. `높음`을 앞에 둔다. 남은 질문이 없으면 "근거가 확인된 질문을 만들지 못했습니다."로 실패한다.

### 3.7 결과

```json
{
  "schemaVersion": 1,
  "questions": [ { "topic": "AI DC 수익성", "tags": ["da"], "q": "…", "why": "…", "level": "높음",
                   "cite": ["[20260318000532:D320000#r5c1]", "[doc:41]"] } ],
  "assumptions": [ { "tag": "da", "name": "감가상각비", "value": 3467.1, "cite": "[20260318000532:D320000#r5c1]",
                     "period": "2025Q4", "publishedDate": "2026-03-18" } ],
  "meta": {
    "signals": { "…": "3.4 신호 보고서" },
    "droppedCites": 1, "blankedTexts": ["questions[2].why"], "droppedQuestions": 0,
    "dataVersionId": 3,
    "warnings": ["기준 시점 이후 공시된 재무 수치 4칸을 뺐습니다"]
  }
}
```

- `questions`·`assumptions`는 계약 2.14 모양이다. `meta`는 제안 칸이다(agent-pipeline.md 2.5, K4). `droppedQuestions`를 더했다.
- 결과에 모델 내부 `chunk_id`가 나오지 않는다(agent-pipeline.md A1). LLM 입력에도 없다.

## 4. 기준 시점 규칙

| 곳 | 규칙 |
|---|---|
| 기준 시점 | `JobContext.as_of_date`에서만 읽는다. payload·LLM이 정하지 않는다 |
| 재무 수치 | 공시일 ≤ 기준 시점. 정정공시는 그 안에서 마지막 것 |
| 문서 조각·주장 근거 | 발행일 ≤ 기준 시점. 같은 날은 하루 전 자료로 친다(명세 README 3장) |
| 빈 결과 | 전체 자료로 되돌리지 않는다. 재무 수치가 없으면 실패한다 |
| 예측모델 입력 | `PredictionInput`이 기준 시점 이후 날짜를 다시 거절한다(명세 README 2.7) |
| 저장 | research가 cite·발행일을 한 번 더 거른다(계약 C6·C9) |

## 5. 아직 하지 않은 것

| 항목 | 이유 | 다음 |
|---|---|---|
| job-shell 등록(`register`) | retrieval의 재무 수치·문서 조회가 아직 501이라 ①에 줄 공급원이 없다. 등록하면 모든 요청이 실패한다. 지금은 미등록이라 job-shell이 "아직 지원하지 않는 작업"(501)으로 거절한다 | retrieval 구현(agent-pipeline.md 5.3-3) 뒤 `FinSource`·`DocSource`와 OpenAI 구현체를 붙여 등록 |
| OpenAI 구현체 | SDK 버전 확인이 필요하다(루트 `AGENTS.md` 6장) | 등록과 함께 |
| Jupeter-v1.1 | 소스 없음(2.3) | 받으면 `htca` 백엔드 갱신 |
| D7 이미지 | GPU·4GB 모델 캐시 위치는 infra와 정한다 | infra 이슈 |

## 6. 설정

| 환경변수 | 기본값 |
|---|---|
| `PREDICTION_BACKEND` | `d7` |
| `PREDICTION_D7_REPO`, `PREDICTION_D7_REVISION` | 2.2 표 |
| `PREDICTION_D7_BASE_MODEL`, `PREDICTION_D7_BASE_REVISION` | 2.2 표 |
| `PREDICTION_MODEL_REPO`, `PREDICTION_MODEL_REVISION`, `PREDICTION_EMBED_MODEL`, `PREDICTION_EMBED_REVISION` | `htca` 백엔드. 명세 README 6장 |
| `PREDICTION_STOCK_CODE`, `PREDICTION_STOCK_NAME`, `PREDICTION_INDUTY_CODE` | `017670`, `SK텔레콤`, `61220` |

모델을 바꿀 때는 저장소와 revision을 함께 바꾼다.

## 7. 테스트

```bash
cd services/agent
pytest                                  # 가짜 모델·가짜 LLM. 네트워크 없음
PREDICTION_D7_TEST=1 pytest tests/test_d7.py   # D7 실제 가중치(약 4GB 받음)
```

| 파일 | 확인하는 것 |
|---|---|
| `tests/test_pipeline.py` | 결과 모양, `chunk_id` 비노출, 기준 시점 필터와 폴백 없음, 가정 값·단위, LLM 재시도와 실패, 모델 실패 문구, cite·숫자 확인 |
| `tests/test_d7.py` | D7이 명세 1.0 출력을 내는지, 의제·문장 가중치가 채워지는지, 모델 revision |
