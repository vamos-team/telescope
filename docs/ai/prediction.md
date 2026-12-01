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

#### 문서 자료(AR·IR·뉴스·리포트)가 없을 때

- **돈다.** 꼭 필요한 입력은 재무 수치 1분기 이상뿐이다. 문장 조각이 0개여도 두 백엔드 모두 결과를 낸다(2026-12-01 로컬 확인).
  - 확인 조건: SKT 재무 격자, 허용 문서 0개, 주장 근거는 공시뿐(문장 0개), 가짜 LLM.
- 문장이 없으면 빠지는 신호:
  - `agenda`(의제 키워드)가 빈다. D7은 키워드 후보를 문장에서 뽑기 때문이다.
  - `focusChunks`가 빈다.
  - 신호 보고서는 재무 칸과 분류 확률만으로 만들어진다.
- 그래도 질문은 만들어진다. 근거는 검토 결과의 공시 근거·사실이다.
- 사업보고서(AR) 같은 공시 문서는 원래 문장으로 넣지 않는다. 공시 수치는 재무 격자로 들어가기 때문이다(3.1).

| 백엔드 | 시간(로드 포함) | 투자의견 | 목표가 방향 | 서프라이즈 | 근거 유형 1위 | 주목 칸 |
|---|---|---|---|---|---|---|
| D7 | 16초 | BUY 0.71 | KEEP 0.78 | INLINE 0.45 | 물량·가격·비용 0.37 | 2025Q4 영업이익·매출액 |
| htca(v0) | 23초 | BUY 0.42 | KEEP 0.73 | BEAT 0.41 | 주주환원 0.75 | 영업이익·매출액·감가상각비(분기 없음) |

- 실패하는 경우는 기준 시점 이전 재무 수치가 하나도 없을 때뿐이다(3.1).
- 문장이 없으면 문장 정보가 빠지므로 신호가 약해진다. Jupeter-v1.1 지표로 보면 외부 문장을 뺄 때 근거 유형 AUC가 0.74에서 0.68로 떨어진다. 빠진 사실은 `meta.signals.focusChunks`·`agenda`가 비어 있는 것으로 드러난다.

### 3.3 ③ 가정 (`pipeline.build_assumptions`)

- 태그마다 그 계정의 가장 최근 분기 공시값을 원 → 십억원(소수 첫째 자리)으로 바꾼다. 값·기간·cite·발행일이 모두 ①의 재무 수치에서 온다. LLM을 거치지 않는다.
- **그 칸의 cite가 검토 결과에 있을 때만 가정을 만든다(3.8).** 없으면 만들지 않고 `meta.warnings`에 "가정 '{태그}'의 근거 칸이 검토 결과에 없어 만들지 않았습니다"를 남긴다. 값은 공시 원본값(DuckDB)이다. 캔버스에서 고친 셀이어도 가정에는 원본값을 쓴다.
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
| `focusCells`, `focusChunks` | 가중치 0.05 이상, 상위 3개. 재무 칸의 cite는 그 칸이 검토 결과에 있을 때만 붙이고, 없으면 `cite: null`이다(3.8). 잠정실적 칸과 분기가 없는 칸도 `null`이다. 문장은 `chunk_id` 대신 cite |
| `expectedReturnPct` | 보고서에만 남긴다. LLM에 주지 않는다(2.2) |
| `missingInputs`, `warnings` | 모델에 들어가지 못한 입력과 모델 경고. LLM이 신호를 단정하지 않게 함께 준다 |

이 보고서는 결과 `meta.signals`로 나간다. 화면에서 "신호 보고서 → 질문" 순으로 보여 줄지는 research·frontend가 정한다.

### 3.5 ⑤ 질문 (`questions.generate_questions`)

- LLM은 함수로 주입한다: `llm(messages, json_schema) → dict`. 공급자는 OpenAI(`OPENAI_API_KEY`)로 할 예정이다. 구현체와 SDK 버전은 등록(5장) 때 정한다.
- 입력(사용자 메시지, JSON): `claims`(id·text·tags·근거 cite·label), `signals`(`llm_view`: 모델 정보·예상 수익률·확률·가중치·내부 텐서 경고를 모두 빼고 `stanceGuide`, `focusAngles`, `keyThemes`(잡음 정제), `focusMetrics`, `focusEvidence`, `scopeNote`로 변환한 애널리스트 관점 지침), `assumptions`, `citable`(인용할 수 있는 cite와 내용).
- `citable` = 검토 결과의 cite(주장 근거·사실) + 허용 문서 `doc:` 중 ①에서 쓴 것(3.8). 이 밖의 cite는 ⑥에서 뺀다. 가정·주목 칸의 cite는 검토 결과에 있을 때만 붙으므로 이미 이 안에 있다.
- 출력:

```json
{ "report": { "title": "AI 데이터센터 성장에도 비용 부담 지속…매수 의견·목표가 유지",
              "summary": "2026년 1분기 매출액은 2,905.6십억원, 영업이익은 347.6십억원으로 실적은 시장 기대에 부합한 것으로 판단한다. 투자의견은 매수로 제시하고 목표가는 유지한다. … 주가·직전 리포트 등 일부 자료 없이 공시·IR 기준으로 작성했다.",
              "sections": [ { "heading": "매출 성장에도 영업이익 감소", "body": "…", "cite": ["[SKT_2026Q1:1:1#r10c1]", "[doc:news-skt-opi]"] } ] },
  "questions": [ { "topic": "AI DC 수익성", "tags": ["da"], "q": "…", "why": "…", "level": "높음", "cite": ["[20260318000532:D320000#r5c1]", "[doc:41]"] } ] }
```

- `report`는 **애널리스트 리포트**다: 제목, 투자 요지(3~4문장), 쟁점별 절(2~4개, 절마다 근거 cite). 기획서는 예측모델 신호를 "화면에 그대로 내지 않음"으로 정했으므로 신호를 나열하지 않고, 리포트의 관점으로 녹인다(2026-12-01 결정).
  - surprise → 실적 판단(상회·부합·하회), opinion·targetDirection → 투자의견·목표가 방향, evidenceTypes·agenda·focusCells·focusChunks → 절의 쟁점과 비중.
  - 글에 "모델·신호·확률·가중치"를 쓰지 않는다. 빠진 입력은 요지 끝에 한 구절로만 밝힌다.
- 질문과 같은 호출에서 쓰므로 호출 수는 그대로다. 출력은 리포트만큼 늘어 질문 포함 약 1,500~2,000토큰이다(luna 1회 약 1~2원).
- 예시 값은 로컬 개발 브리지로 예시 캔버스를 실제로 돌린 결과다(D7 + `gpt-6-luna`).

- 규칙(시스템 프롬프트): 질문 3~6개, `level`은 `높음`·`보통`, cite는 `citable`의 ID만, 글에 새 숫자를 쓰지 않고 모델 확률·가중치도 쓰지 않는다, `missingInputs`가 있으면 신호만으로 단정하지 않는다, `tags`는 주장의 태그 중에서.
- pydantic으로 검증한다. 틀리면 오류를 알려 한 번 다시 부르고, 또 틀리면 "질문을 만들지 못했습니다."로 실패한다(agent-pipeline.md 2.4).

### 3.6 ⑥ 확인 (`pipeline.check_questions`)

1. `citable`에 없는 cite를 뺀다. 근거를 모두 잃은 질문은 뺀다. `citable`은 모두 발행일이 기준 시점 이하인 근거다(3.8).
2. `q`·`why`의 숫자를 인용한 근거 내용의 숫자와 견준다. 기간 표기(`2025년`, `2025Q4`, `4Q25`, `3분기`)는 검사하지 않는다.
   - `why`에 근거에 없는 숫자가 있으면 `why`를 비운다.
   - `q`에 있으면 질문을 뺀다(질문 문장 자체가 틀린 숫자를 전제하므로).
3. 리포트(`check_report`): 절의 cite는 질문과 같은 규칙으로 거르고, 절 본문의 숫자는 그 절이 인용한 근거에 있어야 한다. 어기거나 근거를 모두 잃은 절은 뺀다. 제목·요지의 숫자는 인용 가능한 근거 어디에든 있어야 하고, 어기면 비운다. 뺀 곳은 `blankedTexts`(`report.summary`, `report.sections[i]` 등)에 남긴다.
4. `높음`을 앞에 둔다. 남은 질문이 없으면 "근거가 확인된 질문을 만들지 못했습니다."로 실패한다.

### 3.7 결과

```json
{
  "schemaVersion": 1,
  "report": { "title": "…", "summary": "…", "sections": [ { "heading": "…", "body": "…", "cite": ["…"] } ] },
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

- `report`·`questions`·`assumptions`가 정식 결과 필드다. `report`는 화면용 애널리스트 리포트(제목·요지·쟁점별 절)로, 기획서의 산출물 "애널리스트 예상 질문 리포트"에 맞춘 정식 필드로 올렸다. `meta`는 제안 칸이다(agent-pipeline.md 2.5, K4).
- 결과에 모델 내부 `chunk_id`가 나오지 않는다(agent-pipeline.md A1). LLM 입력에도 없다.

### 3.8 근거(cite) 범위와 발행일

research는 저장할 때 근거마다 두 가지를 확인하고, 통과하지 못한 근거는 빼고 저장한다(계약 C6·C9·C10).
- **범위(C10)**: 이번 분석 캔버스의 표 카드 셀인지, 허용 문서의 `doc:{documentVersionId}`인지, 대시보드 카드인지.
- **기준 시점(C9)**: `publishedDate`가 `asOfDate` 이하인지.

질문 요청에는 캔버스가 없다. 그래서 질문 단계가 만든 cite가 research 확인을 통과하려면, 이미 확인을 통과한 근거이거나 허용 문서여야 한다.

#### 결정: 질문·가정의 cite는 두 종류뿐이다

1. **검토 결과에 있는 cite**: `review.claims[].evidence[].cite`와 `review.insights[].facts[].cite`. research가 검토를 저장할 때 범위·기준 시점을 이미 확인했고, 발행일도 함께 있다.
2. **허용 문서**: `[doc:{documentVersionId}]`. id가 `JobContext`의 허용 문서 목록에 있어야 한다. 발행일은 `allowedDocuments[].publishedDate`다.

| 근거 종류 | 어디서 | 질문 cite | 가정 cite | 이유 |
|---|---|---|---|---|
| 주장 근거 `claims[].evidence[]` | 검토 결과 | ✓ | 재무 칸이면 ✓ | 범위·발행일 확인을 이미 통과 |
| 사실 `insights[].facts[]` | 검토 결과(코드 계산) | ✓ | 재무 칸이면 ✓ | 위와 같다. 사실은 cite 필수다(아래 "검토 쪽 사실의 cite") |
| 허용 문서 `doc:{id}` | `allowedDocuments`, 문서 조각(retrieval) | ✓ | ✗ | 허용 문서 안이면 범위 통과. 가정은 공시 원본값이라 문서를 쓰지 않는다 |
| DuckDB 재무 칸(① 재무 격자) | retrieval | 같은 cite가 검토 결과에 있을 때만 | 같은 조건 | 캔버스에 없는 셀이면 research가 범위(C10)에서 뺀다 |
| 잠정실적 칸, 분기가 없는 칸 | 예측모델 | ✗ | ✗ | 근거 ID가 없다 |
| 대시보드 `dash:` | — | ✗ | ✗ | MVP에서 agent는 대시보드 카드를 펼치지 않는다(agent-pipeline.md K6) |

- DuckDB 재무 칸은 **모델 입력(재무 격자 12분기)으로는 모두 쓴다.** 다만 질문·가정의 근거로는 검토 결과에 같은 셀이 있을 때만 쓴다. 같은 셀인지는 cite 문자열이 같은지로 본다. 그래서 retrieval이 재무 칸에 붙이는 cite가 캔버스 표 셀과 같은 규칙(`[{tableId}#r{행}c{열}]`, agent-pipeline.md K5)이어야 한다. 이 규칙이 정해지기 전에는 재무 칸이 질문·가정의 근거가 되지 않는다.
- 이 범위는 research의 미정 항목 "질문 근거 범위"(`docs/backend/analysis.md` 4장)에 대한 ai 제안이다. 고른 주장의 근거로만 좁히면, 모델이 가리킨 허용 문서 문장(`focusChunks`)을 근거로 쓰지 못한다. 그러면 예측모델 문장 포인터를 쓰는 의미가 없어진다. 허용 문서 전체는 이미 기준 시점으로 거른 목록이라 범위를 넓혀도 C9가 지켜진다.

#### 질문 cite의 발행일

- 계약의 `questions[].cite`는 근거 ID 문자열뿐이고 발행일 칸이 없다.
- 위 결정대로면 모든 질문 cite의 발행일을 research가 이미 알고 있다. 검토 결과의 근거·사실에는 `publishedDate`가 있고, 허용 문서에는 `allowedDocuments[].publishedDate`가 있다. **research는 이 둘에서 발행일을 찾아 C9를 확인하면 된다(제안).** 계약 모양은 바꾸지 않는다.
- 버린 안: 질문마다 `evidence: [{cite, publishedDate}]`를 더하는 것. research가 이미 가진 값을 한 번 더 보내는 것이고, 두 값이 다를 때 무엇을 믿을지 규칙이 또 필요하다.
- 가정(`assumptions[]`)은 계약대로 `publishedDate`를 싣는다. 값은 그 cite의 검토 결과 근거와 같은 공시의 공시일이다.

#### agent가 먼저 거르는 것 (⑥, agent-pipeline.md F3)

- 문서 조각의 cite가 `[doc:{id}]` 모양이 아니거나 id가 허용 문서 밖이면 모델 입력에서 뺀다.
- 검토 결과 근거라도 `publishedDate`가 없거나 기준 시점 뒤면 `citable`에서 뺀다. research가 이미 거른 값이므로 보통은 없다. 그래도 들어오면 그대로 믿지 않는다.
- 뺀 개수는 `meta.droppedCites`, 이유는 `meta.warnings`에 남긴다.

#### 검토 쪽 사실(`insights[].facts[]`)의 cite (research 질문에 대한 답, 2026-12-01)

질문 단계는 검토 결과의 사실을 근거로 쓰므로, 사실의 cite 규칙도 여기 적는다. `docs/ai/api-spec.md` 2.4를 이 내용대로 고친다.

- **cite 없는 사실은 나오지 않게 한다.** 사실은 LLM이 아니라 검토의 ② 계산(코드)이 만든다. 계산의 입력은 캔버스 카드를 펼친 근거 줄뿐이고, 근거 줄마다 cite가 있다.
- 여러 값을 합친 계산(변화율 등)에도 cite를 붙인다.
  - 같은 공시 표 안의 값끼리 계산하면 **비교 열 셀**(예: `#r5c1`)을 cite로 붙인다. 발행일은 같다.
  - 다른 공시의 값을 섞어 계산하면 **발행일이 가장 늦은 근거**를 cite로 붙인다. research의 기준 시점(C9) 확인이 가장 엄격한 쪽으로 걸리게 하려는 것이다.
- **cite는 있는데 `publishedDate`가 없는 사실도 나오지 않는다.** 공시일·발행일을 모르는 값은 펼치기 단계에서 근거 줄로 만들지 않는다. `publishedDate`는 LLM이 아니라 코드가 근거 줄에서 붙인다.
- 따라서 `facts[]`는 `{ text, cite, publishedDate }` 모두 필수다. research는 모든 사실을 범위·기준 시점으로 확인할 수 있다.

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
