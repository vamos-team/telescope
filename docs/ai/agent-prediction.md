# 애널리스트 질문 예측(`PREDICTION`) 파이프라인

> 전체 흐름과 검토(`ANALYSIS`)는 [agent-pipeline.md](agent-pipeline.md)를 따른다. 이 문서는 질문 단계만 자세히 정한다.
> 예측모델 입출력 명세(스키마 1.0)는 [services/agent/prediction/README.md](../../services/agent/prediction/README.md)다.
> 코드: `services/agent/prediction/`(`pipeline.py`, `signals.py`, `questions.py`, `jupeter.py`).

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
  B{"문장 수 > 우회 기준?<br/>PREDICTION_BYPASS_MAX_CHUNKS"}:::code
  M["② 예측모델<br/>Jupeter-v1.1"]:::model
  S3["③ 가정<br/>최근 분기 공시값(십억원)"]:::code
  S4["④ 신호 보고서<br/>chunk_id → cite"]:::code
  S5["⑤ 질문<br/>topic · q · why · level · cite"]:::llm
  S6["⑥ 확인<br/>cite · 숫자 검사"]:::code
  RES["result<br/>questions · assumptions · meta.signals"]:::out

  IN --> S1
  S1 --> B
  B -->|아니오: PredictionInput| M
  B -->|예: 우회, 빈 신호 보고서| S4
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
② 예측 ················ 모델(Jupeter-v1.1) PredictionOutput(명세 1.0)
                          문장 수가 우회 기준을 넘으면 건너뛰고 ④는 빈 신호 보고서(bypass_report)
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

### 1.1 화면 예시

로컬 개발 브리지로 예시 캔버스(SKT, 2026년 2분기)를 실제로 돌린 화면이다(Jupeter-v1.1 + `gpt-6-luna`, 2026-12-01). 프론트는 develop(PR #282 머지 뒤)이고, 검토 단계는 아직 프론트 로컬 목업이 만든다.

| 화면 | 보이는 것 |
|---|---|
| ![근거 캔버스 전체](assets/prediction-01-canvas.png) | 근거 캔버스. 공시 표 9개, IR·뉴스·사내 자료 카드, 비교·시각화 카드, 사용자 주장 메모 |
| ![근거 카드 확대](assets/prediction-02-canvas-evidence.png) | 질문의 근거가 되는 카드. IR(CapEx·AI DC 매출), 사내 예산안, 뉴스(영업이익 -12.9%), 사용자 주장 메모 |
| ![보고서 상단](assets/prediction-03-report-summary.png) | 리포트 제목(28자 이내), 투자 요지, 기준 재무 요약(공시 원본값, 근거 ID) |
| ![핵심 쟁점](assets/prediction-04-report-issues.png) | 쟁점별 절. 절마다 본문의 숫자가 인용한 근거에 있는지 코드가 확인한 것만 남는다 |
| ![예상 질문](assets/prediction-05-report-questions.png) | 예상 질문(중요도 높음이 먼저), 애널리스트 관점, 미리 준비할 근거 |

## 2. 예측모델(② 단계)

### 2.1 Jupeter-v1.1

②는 `PredictionInput → PredictionOutput` 함수 하나다(`prediction/jupeter.py`). 모델은 [`skala3-telescope/Jupeter-v1.1`](https://huggingface.co/skala3-telescope/Jupeter-v1.1) 하나다. 이전에 쓰던 D7(`jupeter-kv-injection`)과 Jupeter-v0(저장소 안 HTCA 사본)은 지웠다(2026-12-01 결정).

출력의 `model.name`·`model.revision`에 실제로 돈 모델이 남고, 결과 `meta.signals.model`에도 실린다. 평가 때 어느 모델의 신호였는지 구분한다.

- **모델**: 처음부터 학습한 PyTorch 다중 과제 모델(HTCA v2.0 large, 약 5,250만 파라미터)이다. 재무 격자·잠정실적·주가 입력과 문장 임베딩(768차원, 고정)을 함께 읽는다.
- **받는 방법**: 모델 코드(`jupeter_v1/`)는 저장소에 복사하지 않는다. 실행 때 가중치와 **같은 커밋**에서 받아 그대로 import한다. 학습 코드와 서빙 코드가 어긋나지 않게 하려는 것이다. 커밋을 고정하므로 받는 코드도 바뀌지 않는다.

  | 받는 것 | 저장소 | revision |
  |---|---|---|
  | 코드·가중치(`jupeter_v1/`, `best_jupeter_v1.pt`) | `skala3-telescope/Jupeter-v1.1` | `7d0b3fa1f550b147b6102a10a30c0a605090aa94` |
  | 문장 임베더 | `skala3-telescope/kf_deberta_ft-finale` | `7dbdb04d3160a185b40ddcce1ccffb9bb328d7aa` |

  **모델을 바꿀 때는 `services/agent/models.env`만 고친다**(코드는 고치지 않는다). 저장소와 커밋 해시 네 값이 들어 있고, 커밋은 40자리 해시여야 한다(브랜치 이름이면 거부). agent base 이미지(`services/agent/base.Dockerfile`)가 이 파일의 값으로 두 모델을 이미지에 미리 받아 두므로(`HF_HOME=/opt/hf`) 배포된 pod는 시작할 때 받지 않는다. 파일이 바뀌면 base 이미지가 다시 만들어진다. 환경변수로는 바꾸지 않는다(버전을 정하는 곳을 한 곳으로 둔다). 읽는 코드는 `prediction/model_pins.py`.

- **명세**: 모델 저장소의 `jupeter_v1/schema.py`는 우리 `prediction/schema.py`와 같은 명세 1.0이다. 우리 클래스로 검증한 뒤 dict로 넘기고, 출력도 우리 클래스로 다시 읽는다.
- **의존성**: 모델 코드(`jupeter_v1/dataset.py`)가 `pandas`를 import한다. agent의 고정 버전(`torch==2.15.0`, `sentence-transformers==6.3.0`)에서 동작을 확인했다.
- **체크포인트 로드**: 모델 코드는 `torch.load(weights_only=False)`로 읽는다. 팀 저장소의 고정 커밋만 받는 것으로 막는다.
- **실행 비용**: 처음 받기 약 213MB와 임베더. 로드 약 2~4초, 한 건 추론 약 0.1초(로컬 mps 확인). 장치는 cuda → mps → cpu 순으로 고른다. 기동할 때 한 번 올려 둔다(agent-pipeline.md F6).
- **채우는 출력**: 모든 칸. 투자의견 3분류, 목표가 방향, 예상 상승률·목표가, `analysis_type` 5분류, 의제 키워드 상위 8개(체크포인트의 고정 키워드 사전에서 고른다), 근거 유형 11개, 서프라이즈, 재무 칸 히트맵(계정 × 분기), 상위 8칸, 문장 가중치.
- **문장 상한**: 모델 코드에는 상한이 없다. 학습 때 상한(160개)에 맞춰 ①이 자른다(3.1).
- **알려진 한계**(모델 카드): 목표가 방향 F1 0.741(test)·0.690(holdout). 예상 상승률 MAE 18.0%p·21.5%p라 **질문 근거로 쓰지 않는다**(LLM에 주지 않음, 보고서에만 남김). 문장을 빼도 목표가 방향 F1은 0.016만 내려간다.

## 3. 단계별 입출력

예시의 숫자와 문장은 모양을 보이려는 것이다. ②의 출력만 Jupeter-v1.1을 실제로 돌린 값이다(SKT sample 97703, 문장 2개, 주가·직전 리포트 포함).

### 3.1 ① 입력 조립 (`pipeline.assemble`)

| 입력 | 어디서 | 규칙 |
|---|---|---|
| 재무 수치 `FinRow{account, period, value(원), cite, published_date}` | retrieval `query_financials`(`sources.make_fin_source`) | 공시일 ≤ `asOfDate`만. 같은 칸은 그중 마지막 공시(정정). 최근 12분기, 연결. 손익·현금흐름은 누계(`is_ytd` 모두 `true`). 값이 없는 칸은 빈칸. `cite`가 없는 칸(값은 있지만 재무제표 표에서 같은 칸을 못 찾음)은 모델 입력에만 쓰고 인용하지 않는다 |
| 문서 조각 `DocChunk{cite, source_type, published_date, text, values}` | retrieval `search_documents`·`get_document_table`(`sources.make_doc_source`) | 허용 문서 안, 발행일 ≤ `asOfDate`. 학습 때 형태로 바꾼다(아래 표) |
| 고른 주장의 근거 | `review.claims[].evidence[]` | 출처가 `IR`·`뉴스`·`AR`(애널리스트 리포트 → `REPORT_OTHER`)인 근거의 `label`을 문장으로 넣는다. 문서 근거의 `label`은 지금 문서 제목이다(3.9). 공시 근거는 재무 격자에 이미 있고, 사내 자료는 모델 학습에 없던 종류라 넣지 않는다 |
| 대상 회사 | 설정 `PREDICTION_STOCK_*`, `PREDICTION_CORP_CODE`(기본 SKT) | agent-pipeline.md 2.6 G5. retrieval은 DART 고유번호(`00159023`)로 부른다 |
| `lever` | 코드 | `mode = EARN_PREVIEW`(agent-pipeline.md 4.2 (가)) |

**문서 조각을 학습 때 형태로 바꾸기** (`docs/ai/tech-report` 2장·7장)

학습 입력은 원문을 그대로 넣지 않고 문장 하나, 표 행 하나, 헤드라인 한 줄 단위였다. 숫자와 단위는 그대로 둔다(모델이 안에서 숫자를 가리고 따로 뽑는다).

| 적재 문서 종류(`doc_type`) | 모델 문장 종류 | 바꾸는 방법 |
|---|---|---|
| `IR` 글 조각 | `IR` | 조각(250자 이하)을 문장으로 나눠 한 문장씩 |
| `IR` 조각에 걸린 원문 표 | `IR_TABLE` | `get_document_table`로 열어 행마다 `text`=항목명, `values`=그 행의 나머지 칸. LLM·`citable`에는 칸마다 열(분기)과 단위를 붙인 글(`cite_text`, 예: `영업이익 4Q24 2,400억원`)을 넘긴다. 열·단위는 retrieval `cells`(열 경로·칸 단위)가 먼저, 없으면 머리 행과 `(단위: …)` 표기에서 읽는다. 비율 열(YoY·% 등)에는 표 단위를 붙이지 않는다. **머리 행은 금액 근거가 아니다**: `cells`가 있으면 값(`value`)이 있는 칸만 금액으로 쓰고, 없으면 첫 행이 머리 행 모양(항목명이 비었거나 `구분`·`항목` 등이거나, 값이 모두 `2025`·`4Q24`·`YoY` 같은 열 이름)일 때 뺀다. 연도만 적힌 열 이름(`2025`)은 `2025년`으로 적어 금액이 아니라 기간으로 읽히게 한다. 같은 항목명이라도 값이 다르면 다른 문장으로 본다 |
| `NEWS` | `NEWS` | 첫 문장(헤드라인)만. 뉴스 적재는 아직 없다 |
| `DART`(공시 본문), `PRELIM`(잠정실적 글) | 넣지 않음 | 학습 때 문장 입력에 없었다. 공시 수치는 재무 격자로 들어간다. 개수만 `meta.warnings`에 남긴다 |

- 검색어는 고른 주장의 문장이다(같은 문장은 한 번). 판의 임베딩 모델(`dataVersion.embed`)로 agent가 벡터를 만든다. 적재와 같은 방식(최대 256토큰, 정규화)으로 만들어야 벡터가 맞는다(`prediction/embed.py`).
- 검색은 대상 회사(`corp_code`)의 허용 공용 문서 안에서만 한다. 허용 공용 문서나 임베딩 모델이 없으면 검색하지 않는다.
- 범위(기준 시점·판·허용 문서·임베딩 모델)는 `JobContext.retrieval_scope_headers()`의 헤더로만 보낸다. retrieval이 비어 있다고 답해도 다른 범위로 다시 찾지 않는다.
- retrieval 오류(연결 실패, `INVALID_SCOPE`, `EMBED_MISMATCH` 등)는 "근거 자료를 조회하지 못했습니다."로 실패한다.

- **예측모델 우회(#364)**: 문장 수 n이 우회 기준 T(`PREDICTION_BYPASS_MAX_CHUNKS`, 기본 160)를 넘으면 ②를 건너뛴다. 문장은 LLM 상한(`LLM_MAX_CHUNKS`, 400)까지 같은 규칙(`select_chunks`)으로 골라 `citable`에 넣고 LLM이 바로 질문을 만든다. ④는 `signals.bypass_report`로 같은 키에 값만 비운 보고서를 만들고, `missingInputs`에 "예측모델 신호"를, `bypass`에 `{reason, backend, chunks(자르기 전 후보 수), limit}`를 싣는다. "예측모델 신호"는 화면용이라 LLM 지침(`scopeNote`)에는 넣지 않는다(프롬프트가 금지한 시스템 용어). 우회 사실은 `meta.warnings`에도 남는다. 가정·확인 단계는 두 경로가 같다.
- 우회하지 않았는데 문장이 160개(학습 때 상한)를 넘으면(T를 160보다 크게 둔 경우) 최근 순으로 160개만 넣고 `meta.warnings`에 남긴다. 다른 증권사 리포트(`REPORT_OTHER`)는 50일 더 오래된 것으로 친다(`pipeline.select_chunks`, 학습 규칙과 같음).

```mermaid
flowchart LR
  N["후보 문장 n개"] --> D{"n > T?"}
  D -- 예 --> BY["② 건너뜀<br/>최근 400개 → citable<br/>bypass_report"]
  D -- 아니오 --> C{"n > 160?"}
  C -- 예 --> SEL["select_chunks 160개"] --> JP["② Jupeter"]
  C -- 아니오 --> JP
```
- 조각마다 `chunk_id`(`c_001`…)를 붙이고 `chunk_id → {cite, text}`를 남긴다. `chunk_id`는 ②의 입력·출력에만 있다.
- **기준 시점 이후 자료는 빼고, 빼고 나서 비어도 다른 자료로 채우지 않는다.**
- **최소 입력은 표 하나와 글 하나다**(모델 담당과 합의, 2026-12-03). 하나라도 없으면 작업을 실패시킨다.
  - 재무 수치가 하나도 없으면: "기준 시점 이전 재무 수치가 없어 질문을 만들 수 없습니다."
  - 문장(IR·IR 표·뉴스와 주장 근거 문장)이 하나도 없으면: "기준 시점 이전 IR·뉴스 문장이 없어 질문을 만들 수 없습니다."
- 주가·직전 리포트·잠정실적은 공급원이 없어 늘 빠진다. `meta.signals.missingInputs`에 남긴다(agent-pipeline.md 4.5).

### 3.2 ② 예측 (`PredictionOutput`)

```json
{
  "tuple_prediction": {
    "opinion": { "label": "BUY", "probs": { "BUY": 1.0, "HOLD": 0.0, "SELL": 0.0 }, "non_buy_prob": 0.0 },
    "target_price": { "predicted_price": 128901.5, "predicted_return_pct": 65.26, "base_current_price": 78000.0,
                      "direction": { "label": "KEEP", "probs": { "DOWN": 0.034, "KEEP": 0.963, "UP": 0.003 } } },
    "analysis_type": { "label": "EARN_REVIEW", "probs": { "EARN_REVIEW": 0.961, "EARN_PREVIEW": 0.01, "…": "5개" } },
    "agenda_weights": [ { "keyword": "감가상각비", "weight": 0.155 }, { "keyword": "B2B", "weight": 0.153 },
                        { "keyword": "비용", "weight": 0.144 }, { "…": "8개" } ],
    "evidence_types": { "volume_price_cost": 0.721, "segment": 0.691, "shareholder_return": 0.609, "one_off": 0.508, "…": "11개" },
    "surprise": { "label": "BEAT", "probs": { "BEAT": 0.947, "INLINE": 0.044, "MISS": 0.009 } }
  },
  "grounding_pointers": {
    "cell_pointer": { "top_cells": [ { "table": "prelim", "account": "op_income", "period": "2026Q3", "weight": 0.256 },
                                     { "table": "prelim", "account": "revenue", "period": "2026Q3", "weight": 0.235 },
                                     { "table": "fin_grid", "account": "revenue", "period": "2025Q4", "weight": 0.076 } ],
                      "fin_heatmap_2d": { "accounts": ["…16계정"], "quarters": ["2024Q3", "…", "2025Q4"], "weights": [["…"]] }, "…": "…" },
    "context_pointer": [ { "chunk_id": "c_02", "weight": 0.851 }, { "chunk_id": "c_01", "weight": 0.149 } ]
  },
  "model": { "name": "skala3-telescope/Jupeter-v1.1", "revision": "7d0b3fa1f550b147b6102a10a30c0a605090aa94",
             "embed_model": "skala3-telescope/kf_deberta_ft-finale", "embed_revision": "7dbdb04d3160a185b40ddcce1ccffb9bb328d7aa",
             "warnings": [] }
}
```

- 의제 키워드는 체크포인트의 고정 키워드 사전에서 고른다. 문장 조각이 없어도 채워진다.
- 모델이 실패하면 작업을 실패시킨다("예측 모델을 실행하지 못했습니다.", agent-pipeline.md G8 (a)). 신호 없는 질문을 같은 결과처럼 저장하지 않는다.

#### 문서 자료(AR·IR·뉴스·리포트)가 없을 때

- **모델은 돌지만 파이프라인은 실패시킨다(2026-12-03 결정, 3.1 최소 입력).** 아래는 그 결정의 근거가 된 모델 쪽 확인이다.
- 모델만 보면 꼭 필요한 입력은 재무 수치 1분기 이상뿐이다. 문장 조각이 0개여도 결과를 낸다(2026-12-01 로컬 확인).
  - 확인 조건: sample 97703에서 `input_2_chunks`를 뺐다. 모델 경고 "input_2_chunks가 비어 있어 재무 대시보드만으로 추론했습니다."가 남는다.
- 문장이 없으면 빠지는 신호:
  - `focusChunks`가 빈다.
  - 신호 보고서는 재무 칸·분류 확률·의제로 만들어진다.
- 그래도 질문은 만들어진다. 근거는 검토 결과의 공시 근거·사실이다.
- 사업보고서(AR) 같은 공시 문서는 원래 문장으로 넣지 않는다. 공시 수치는 재무 격자로 들어가기 때문이다(3.1).

| 문장 | 시간(로드 포함) | 투자의견 | 목표가 방향 | 서프라이즈 | 근거 유형 1위 | 주목 칸 |
|---|---|---|---|---|---|---|
| 2개 | 2.5초 | BUY 1.00 | KEEP 0.96 | BEAT 0.95 | 물량·가격·비용 0.72 | 2026Q3 잠정 영업이익·매출액 |
| 0개 | 4.3초 | BUY 1.00 | KEEP 0.96 | BEAT 0.95 | 물량·가격·비용 0.70 | 2026Q3 잠정 매출액·영업이익 |

- 문장이 없으면 문장 정보가 빠지므로 신호가 약해진다. Jupeter-v1.1 지표로 보면 외부 문장을 뺄 때 근거 유형 AUC가 0.74에서 0.68로 떨어진다. 빠진 사실은 `meta.signals.focusChunks`가 비어 있는 것으로 드러난다.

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
  "model": { "backend": "jupeter-v1.1", "name": "skala3-telescope/Jupeter-v1.1", "revision": "7d0b3fa1…" },
  "opinion": { "label": "BUY", "prob": 1.0 },
  "targetDirection": { "label": "KEEP", "prob": 0.963 },
  "expectedReturnPct": 65.26,
  "surprise": { "label": "BEAT", "prob": 0.947 },
  "analysisType": { "label": "EARN_REVIEW", "prob": 0.961 },
  "evidenceTypes": [ { "type": "volume_price_cost", "name": "물량·가격·비용", "prob": 0.721 },
                     { "type": "segment", "name": "사업부", "prob": 0.691 },
                     { "type": "shareholder_return", "name": "주주환원", "prob": 0.609 } ],
  "agenda": [ { "keyword": "감가상각비", "weight": 0.155 }, { "keyword": "B2B", "weight": 0.153 }, { "keyword": "비용", "weight": 0.144 }, "…8개" ],
  "focusCells": [ { "table": "prelim", "account": "op_income", "name": "영업이익", "period": "2026Q3", "cite": null, "weight": 0.256 },
                  { "table": "fin_grid", "account": "revenue", "name": "매출액", "period": "2025Q4",
                    "cite": "[20260318000532:D310000#r3c1]", "weight": 0.076 } ],
  "focusChunks": [ { "cite": "[doc:41]", "text": "SK브로드밴드 데이터센터 가동률 상승으로 분기 최대 영업이익 달성", "weight": 0.851 } ],
  "missingInputs": ["주가", "직전 리포트", "잠정실적"],
  "warnings": []
}
```

| 칸 | 규칙 |
|---|---|
| `targetDirection`, `surprise`, `analysisType` | `{label, prob}`. 라벨의 확률이 모델 출력에 없으면 라벨은 두고 `prob: null` |
| `evidenceTypes` | 확률 상위 3개. 근거 유형 11개는 서로 독립이라 합이 1이 아니다 |
| `focusCells`, `focusChunks` | 가중치 0.05 이상, 상위 3개. 재무 칸의 cite는 그 칸이 검토 결과에 있을 때만 붙이고, 없으면 `cite: null`이다(3.8). 잠정실적 칸과 분기가 없는 칸도 `null`이다. 문장은 `chunk_id` 대신 cite |
| `expectedReturnPct` | 보고서에만 남긴다. LLM에 주지 않는다(2.1 알려진 한계) |
| `missingInputs`, `warnings` | 모델에 들어가지 못한 입력과 모델 경고. LLM이 신호를 단정하지 않게 함께 준다 |

이 보고서는 결과 `meta.signals`로 나간다. 화면에서 "신호 보고서 → 질문" 순으로 보여 줄지는 research·frontend가 정한다.

### 3.5 ⑤ 질문 (`questions.generate_questions`)

- LLM은 함수로 주입한다: `llm(messages, json_schema) → dict`. 공급자는 OpenAI(`OPENAI_API_KEY`, `prediction/llm.py`)다. **모델은 `gpt-6-luna`로 정했다(2026-12-01). `PREDICTION_LLM_MODEL`로 바꿀 수 있다.** JSON 스키마 출력을 요청하고, 한 번 호출의 시간 제한은 150초(`PREDICTION_LLM_TIMEOUT_SECONDS`), 연결 오류·시간 초과·429·5xx는 SDK가 한 번 더 시도한다. 그래도 실패하면 "질문을 만들지 못했습니다."로 실패한다.
- 입력(사용자 메시지, JSON): `claims`(id·text·tags·근거 cite·label. 근거는 발행일 검사(3.8)를 통과한 것만), `signals`(`llm_view`: 모델 정보·예상 수익률·확률·가중치·내부 텐서 경고를 모두 빼고 `stanceGuide`, `focusAngles`, `keyThemes`(잡음 정제), `focusMetrics`, `focusEvidence`, `scopeNote`로 변환한 애널리스트 관점 지침), `assumptions`, `citable`(인용할 수 있는 cite와 내용).
- `citable` = 검토 결과의 cite(주장 근거·사실) + 허용 문서 `doc:` 중 ①에서 쓴 것(3.8). 같은 cite가 검토 결과에도 있으면 검토 label 뒤에 모델에 넣은 문서 조각의 본문을 합친다. 모델 신호가 가리킨 본문의 숫자(예: `가동률 80%`)도 숫자 확인에서 근거로 인정하기 위해서다. 검토 근거 문장과 **완전히 같은** 조각만 건너뛴다(부분 문자열로 비교하면 검토 문구 `180%` 안의 조각 `80%`가 빠진다). 이 밖의 cite는 ⑥에서 뺀다. 가정·주목 칸의 cite는 검토 결과에 있을 때만 붙으므로 이미 이 안에 있다.
- 출력:

```json
{ "report": { "title": "수수료 부담 속 AI 투자 검증",
              "summary": "2026년 1분기 매출액은 2,905.6십억원, 영업이익은 347.6십억원으로, 이익은 전년 동기보다 감소해 비용 부담을 점검할 필요가 있다. … 주가·직전 리포트·잠정실적 미반영(공시·캔버스 자료 기준)",
              "sections": [ { "heading": "수수료 증가와 이익 회복", "body": "2026년 1분기 영업이익은 347.6십억원으로 전년 동기보다 감소했다. …",
                              "cite": ["[SKT_2026Q1:1:1#r10c1]", "[doc:ir-skt-1q26]", "[doc:news-skt-opi]"] }, "…3개" ] },
  "questions": [ { "topic": "수수료 비용의 지속성과 이익 회복", "tags": ["opi"],
                   "q": "지급수수료와 판매수수료가 늘어난 구체적인 요인은 무엇이며, 이 증가분 중 구조적으로 이어질 항목과 일시적인 항목을 구분해 설명해 주실 수 있습니까?",
                   "why": "감가상각비 감소 추세에도 영업이익이 전년 동기보다 줄었다는 점에서 비용 증가의 지속성이 향후 경상 수익성 회복을 좌우할 수 있습니다.",
                   "level": "높음", "cite": ["[doc:news-skt-opi]", "[SKT_2026Q1:1:1#r10c1]", "[doc:ir-skt-1q26]"] }, "…3개" ] }
```

- `report`는 **애널리스트 리포트**다: 제목(공백 포함 28자 이내, 분석 화면 한 줄에 들어가는 길이. 넘으면 스키마 오류로 다시 쓰게 한다), 투자 요지(3~4문장), 쟁점별 절(2~4개, 절마다 근거 cite). 기획서는 예측모델 신호를 "화면에 그대로 내지 않음"으로 정했으므로 신호를 나열하지 않고, 리포트의 관점으로 녹인다(2026-12-01 결정).
  - surprise → 실적 판단(상회·부합·하회), opinion·targetDirection → 투자의견·목표가 방향, evidenceTypes·agenda·focusCells·focusChunks → 절의 쟁점과 비중.
  - 글에 "모델·신호·확률·가중치"를 쓰지 않는다. 빠진 입력은 요지 끝에 한 구절로만 밝힌다.
- 질문과 같은 호출에서 쓰므로 호출 수는 그대로다. 출력은 리포트만큼 늘어 질문 포함 약 1,500~2,000토큰이다(luna 1회 약 1~2원).
- 예시 값은 로컬 개발 브리지로 예시 캔버스(2026년 2분기)를 실제로 돌린 결과다(Jupeter-v1.1 + `gpt-6-luna`, 2026-12-01). 로컬 모드라 문서 ID가 번호가 아닌 이름(`doc:ir-skt-1q26`)이다. 실제로는 `doc:{documentVersionId}`다.

- 규칙(시스템 프롬프트): 질문 3~6개, `level`은 `높음`·`보통`, cite는 `citable`의 ID만, 글에 새 숫자를 쓰지 않고 모델 확률·가중치도 쓰지 않는다, `missingInputs`가 있으면 신호만으로 단정하지 않는다, `tags`는 주장의 태그 중에서.
- pydantic으로 검증한다. 틀리면 오류를 알려 한 번 다시 부르고, 또 틀리면 "질문을 만들지 못했습니다."로 실패한다(agent-pipeline.md 2.4).

### 3.6 ⑥ 확인 (`pipeline.check_questions`)

1. `citable`에 없는 cite를 뺀다. 근거를 모두 잃은 질문은 뺀다. `citable`은 모두 발행일이 기준 시점 이하인 근거다(3.8).
2. `topic`·`q`·`why`의 숫자를 인용한 근거 내용의 숫자와 견준다. 기간·날짜 표기(`2025년`, `2025Q4`, `4Q25`, `3분기`, `2026-03-18`) 자체는 숫자로 검사하지 않고, 뒤따르는 숫자의 기간으로 쓴다(아래 **기간**).
   - 숫자마다 **값·방향·단위**를 함께 본다(`pipeline.numbers`, `unsupported`). 질문의 `topic`·`q`·`why`와 리포트의 제목·요지·절이 모두 같은 검사를 쓴다.
   - **수치가 아닌 표현**: 예상 질문에서는 `3G`~`6G`, `통신 3사`·`3개사`, `1위`는 검사하지 않고, `FY26`·`1H25`는 그 해의 기간으로 읽는다. `5GW`, `3위안`, `3사업부`는 숫자로 검사한다. 단위에 붙은 말(`590.7십억원보다`)은 단위로 보지 않고, 비교 기준 기간(`2024년보다`, `2024년 대비`)과 뒤 숫자의 기간(`375.1십억원으로 2024년 1387.1십억원`)은 앞 숫자의 기간으로 읽지 않는다. `3Q24 7.8 → 3Q25 141.4십억원`은 두 값 모두 `십억원`이다. 검토와 평가에는 적용하지 않는다.
   - **값**: 근거의 숫자와 같아야 한다.
   - **방향**: 명시 부호(`+`, `-`, `△`)가 먼저다. 부호 바로 뒤 증감 표현이 반대면(`-12.9% 증가`) 어떤 근거와도 맞지 않는 것으로 보고 걸린다. 부호가 없으면 숫자 뒤(다음 숫자·문장부호 전, 12자), 없으면 같은 절 안 숫자 앞(20자, `증가해 12.9%를 기록`)의 증감 표현(`증가`·`상승`·`늘`·`확대`·`개선`·`성장` / `감소`·`하락`·`줄`·`축소`·`악화`·`역성장`)으로 정한다. 대조 연결어(`에도`·`지만`·`으나`·`반면`·`는데`·`면서`) 건너편은 다른 절로 보므로 `매출 증가에도 영업이익은 12.9% 줄었다`는 `-`다. 글과 근거 모두 방향이 있으면 같아야 한다. 근거 `-12.9%`에 `-12.9%`·`12.9% 감소`는 통과, `12.9% 증가`·`+12.9%`는 걸린다. 근거에 방향이 없는 값(`590.7십억원`)은 양수로 본다. 그래서 명시적 음수(`-590.7십억원`)는 걸리고, 증감 표현(`590.7십억원으로 줄었다`)은 막지 않는다.
   - **단위**: 글에 단위를 쓰면 근거의 단위와 같아야 한다. 아는 단위(`십억원`, `조원`, `억원`, `%`, `%p`, `bp`, `배` 등) 밖의, 숫자 뒤 낱말도 붙어 있든 띄었든 단위로 본다(`달러`, `개`, `GW`). 가로 공백(연속 공백, 탭, NBSP 등)은 한 칸으로 줄여서 읽는다. 단위는 조사 앞까지 **낱말 전체**로 비교한다. 아는 단위는 낱말이 그 단위(+조사)일 때만 인정하므로 `5배럴`은 `배`가 아니라 `배럴`이다. 숫자 앞에 붙은 통화 기호(`$`, `₩`, `€`, `£`, `¥`)도 단위다. 조사(`으로`, `가` 등), 증감 표현, 띄어 쓴 수량 표현(`수준`, `정도`, `이상` 등)은 단위가 아니다. 근거 `590.7십억원`에 `590.7십억원`·`590.7 십억원`은 통과, `590.7조원`·`590.7달러`·`590.7 달러`·`590.7  달러`·`$590.7`은 걸린다. 근거 `5배`에 `5배로 늘었다`는 통과, `5배럴`은 걸린다. 단위 없이 쓴 값은 값만 본다. 단위 환산은 하지 않으므로 프롬프트가 근거의 단위 그대로 쓰게 한다.
   - **기간**: 숫자 바로 앞(20자 안, 사이에 다른 숫자 없음)의 기간 표기를 그 숫자의 기간으로 읽는다(`4Q25`, `2025Q4`, `2025년 4분기`). 앞에 없으면 같은 절 안 숫자 뒤(20자 안, 쉼표·마침표·대조 연결어를 넘지 않음)의 기간을 읽는다(`2,400억원을 기록한 4Q25`, `2,400억원(4Q25)`). 글과 근거 모두 기간이 있으면 연도·분기 중 양쪽에 있는 칸이 같아야 한다. 근거 `영업이익 4Q24 2,400억원`에 `4Q25 영업이익 2,400억원`·`영업이익 2,400억원을 기록한 4Q25`는 걸리고, `영업이익 2,400억원`·`4분기 영업이익 2,400억원`·`영업이익 2,400억원, 4Q25 매출 …`은 통과한다. 한쪽에 기간이 없으면 기간은 보지 않는다. `citable`은 같은 cite의 근거를 줄을 바꿔 잇는다. 그래서 뒤 근거의 기간이 앞 근거의 숫자에 붙지 않는다.
   - `topic`·`why`에 근거에 없는 숫자가 있으면 그 칸을 비운다.
   - `q`에 있으면 질문을 뺀다(질문 문장 자체가 틀린 숫자를 전제하므로).
3. 리포트(`check_report`): 절의 cite는 질문과 같은 규칙으로 거르고, 절의 제목(`heading`)과 본문의 숫자는 그 절이 인용한 근거에 있어야 한다. 어기거나 근거를 모두 잃은 절은 뺀다. 제목·요지의 숫자는 인용 가능한 근거 어디에든 있어야 하고, 어기면 비운다. 뺀 곳은 `blankedTexts`(`report.summary`, `report.sections[i]` 등)에 남긴다.
4. **다시 쓰기**(`repair_draft`): 위 검사에 걸린 질문·절·제목·요지만 LLM에 한 번 돌려보내 고쳐 쓰게 하고, 같은 검사를 통과한 것만 바꿔 넣는다. 통과하지 못했거나 개수가 맞지 않거나 호출이 실패하면 원래 초안에 2·3번을 그대로 적용한다. 첫 생성이 150초를 넘으면 건너뛴다. 걸린 수, 살린 수, 지운 수는 로그에 남긴다.
5. `높음`을 앞에 둔다. 남은 질문이 없으면 "근거가 확인된 질문을 만들지 못했습니다."로 실패한다.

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
- 예측모델을 우회한 실행은 `meta.signals`의 모델 신호 칸이 비고(`null`·`[]`), `meta.signals.bypass`와 `missingInputs`의 "예측모델 신호"가 붙는다(3.1). research·화면은 `missingInputs`를 이미 읽으므로 계약 변경은 없다.

### 3.8 근거(cite) 범위와 발행일

research는 저장할 때 근거마다 두 가지를 확인하고, 통과하지 못한 근거는 빼고 저장한다(계약 C6·C9·C10).

agent도 질문 요청의 `review`를 **근거 항목마다** 발행일과 허용 문서 범위로 거른다(`pipeline.review_cites`). 발행일이 없거나 읽을 수 없거나 기준 시점 뒤인 항목은 빼고, 기준일 당일은 허용한다. 문서 cite(`doc:{id}`, 대괄호 유무 상관없음)는 `id`가 `JobContext`의 허용 문서에 있어야 한다. 허용 문서가 0개면 문서 근거는 하나도 통과하지 않는다(전체 문서로 되돌리지 않음). 범위 밖 문서의 문장은 모델에도 LLM에도 가지 않는다. 같은 cite를 쓰는 항목이 여러 개여도 항목마다 따로 본다. 그래서 정상 근거와 미래 근거가 같은 cite를 공유해도 미래 문장은 들어가지 않는다. 이렇게 거른 항목만 모델 입력(문장), LLM 입력(`claims[].evidence`), 인용 가능 목록(`citable`)에 쓰고, 주장 본문은 그대로 둔다. 뺀 개수는 `meta.warnings`에 발행일·허용 문서 이유별로 남긴다.
- **범위(C10)**: 이번 분석 캔버스의 표 카드 셀인지, 허용 문서의 `doc:{documentVersionId}`인지, 대시보드 카드인지.
- **기준 시점(C9)**: `publishedDate`가 `asOfDate` 이하인지.

질문 요청에는 캔버스가 없다. 그래서 질문 단계가 만든 cite가 research 확인을 통과하려면, 이미 확인을 통과한 근거이거나 허용 문서여야 한다.

#### 결정: 질문·가정의 cite는 두 종류뿐이다

1. **검토 결과에 있는 cite**: `review.claims[].evidence[].cite`와 `review.insights[].facts[].cite`. research가 검토를 저장할 때 범위·기준 시점을 이미 확인했고, 발행일도 함께 있다. 단, **research는 지금 `insights`를 질문 요청에 넣지 않는다**(`ClaimSelection`, #219 댓글 3·A20). agent는 받으면 쓰지만 실제로는 주장 근거만 들어온다(3.9).
2. **허용 문서**: `[doc:{documentVersionId}]`. id가 `JobContext`의 허용 문서 목록에 있어야 한다. 발행일은 `allowedDocuments[].publishedDate`다.

| 근거 종류 | 어디서 | 질문 cite | 가정 cite | 이유 |
|---|---|---|---|---|
| 주장 근거 `claims[].evidence[]` | 검토 결과 | ✓ | 재무 칸이면 ✓ | 범위·발행일 확인을 이미 통과 |
| 사실 `insights[].facts[]` | 검토 결과(코드 계산) | ✓ | 재무 칸이면 ✓ | 위와 같다. 사실은 cite 필수다(아래 "검토 쪽 사실의 cite"). 지금은 research가 넘기지 않아 들어오지 않는다 |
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

### 3.9 분석 결과를 받는 범위 (#364)

질문 단계의 입력은 검토(`ANALYSIS`) 결과다. 실제로 넘어오는 범위와 쓰는 곳은 다음과 같다.

**검토가 내는 것** (`analysis/nodes/verify.py`): `review = { overall, memos, claims, findings, insights, note }`. 주장(`claims[]`)은 `id, text, from, source, tags, verdict, evidence[], cardId?, company?, need?`, 근거(`evidence[]`)는 `cite, label, source(공시/IR/AR/뉴스/사내 자료), publishedDate, fit, ok`다. 근거는 주장당 최대 4개(`MAX_EVIDENCE`)이고 주장 수 상한은 없다. `충분` 판정은 공시 근거가 있고 근거 종류가 2가지 이상일 때만 남는다(`judge.recheck`).

**research가 넘기는 것** (`ClaimSelection.supportedClaims`): `review = { claims }`. `id`가 있고 `verdict = 충분`이며 근거가 1개 이상인 주장만 넘긴다. `보통`·`부족` 주장, `insights`, `findings`, `memos`, `note`, `overall`은 넘기지 않는다. 충분한 주장이 없으면 요청을 거절한다(`P001`).

**agent가 쓰는 곳**

| 단계 | 쓰는 필드 | 처리 |
|---|---|---|
| `review_cites` | `evidence[]`, `insights[].facts[]` | 근거마다 발행일·허용 문서로 거른다(3.8) |
| 문서 검색(`doc_source`) | `claims[].text` | 주장 문장이 검색어다(최대 12개 × 8조각, IR 표 최대 8개 × 40행). 모델 문장의 대부분은 분석 근거가 아니라 이 재검색 결과다 |
| ① 입력 조립 | `evidence[].label`, `source` | `IR`·`뉴스`·`AR` 근거를 문장으로 넣는다. 공시는 재무 격자로, 사내 자료는 넣지 않는다 |
| ③ 가정·④ 신호 | 공시 근거의 `cite` | 재무 칸 cite가 검토 결과에 있을 때만 근거로 인정 |
| ⑤ LLM | `id`, `text`, `tags`, `evidence[].cite·label` | `citable`과 함께 넘긴다 |

- 받지만 쓰지 않는 필드: `verdict`(모두 충분), `fit`, `ok`, `company`, `from`, `cardId`, 주장 `source`.
- 문서 근거의 `label`은 검색 조각의 문서 제목이다(`analysis/nodes/search.py`). 검토가 본 본문(`line.text`)은 `review`에 실리지 않아 모델에는 제목 한 줄로 들어간다(5장).

## 4. 기준 시점 규칙

| 곳 | 규칙 |
|---|---|
| 기준 시점 | `JobContext.as_of_date`에서만 읽는다. payload·LLM이 정하지 않는다 |
| 재무 수치 | 공시일 ≤ 기준 시점. 정정공시는 그 안에서 마지막 것 |
| 문서 조각·주장 근거 | 발행일 ≤ 기준 시점(당일 포함). 모델에는 경과일 `기준 시점 − 발행일`로 들어간다(명세 README 3장) |
| 빈 결과 | 전체 자료로 되돌리지 않는다. 재무 수치나 문장이 없으면 실패한다 |
| 예측모델 입력 | `PredictionInput`이 기준 시점 이후 날짜를 다시 거절한다(명세 README 2.7) |
| 저장 | research가 cite·발행일을 한 번 더 거른다(계약 C6·C9) |

## 5. 아직 하지 않은 것

| 항목 | 이유 | 다음 |
|---|---|---|
| 잠정실적(`prelim`) | 모델에 전용 칸이 있고 DuckDB에도 적재돼 있지만(`prelim_as_of`), retrieval에 조회 도구가 없다 | retrieval 도구 추가 후 연결 |
| 뉴스 | 뉴스 적재가 아직 없다. 지금은 캔버스에서 고른 뉴스 근거만 들어간다 | 뉴스 적재(`doc_type = NEWS`)가 생기면 검색에 바로 포함된다 |
| 문서 근거 본문 | 검토 결과의 문서 근거 `label`이 제목뿐이다(3.9) | 검토 결과 근거에 본문 발췌를 싣는다. 검토 결과 계약이 바뀌므로 research·frontend와 합의 |
| 인사이트 사실 전달 | research가 `insights`를 넘기지 않는다(A20) | research(`ClaimSelection`)와 논의 |
| 우회 때 LLM 입력 상한 | 지금은 문장 수 상한(400개)이다 | 문장 길이가 크게 늘어 응답 지연·토큰 초과가 보이면 글자 수 예산으로 바꾼다 |
| IR 문장 잡음 | 실제 배포 Chroma로 확인하니 `ㅣ AIX 매출` 같은 제목 조각, `기간`·`3Q24` 같은 표 머리·기간 행이 문장으로 들어간다 | 적재 쪽 조각 나누기·표 행 이름 정리와 함께 본다 |

등록은 `PIPELINE_ENTRYPOINT=prediction.register:register`다(#336). 서버를 켤 때 예측모델을 한 번 올리고 질문 생성(`PREDICTION`)을 붙인다. agent 서버의 등록 함수는 이 하나라, 같은 함수가 이어서 아래 작업 종류도 붙인다. 설정이 빠지면 서버가 켜지지 않는다.

| 순서 | 작업 종류 | 등록 코드 | 설계 |
|---|---|---|---|
| 1 | 질문 생성 `PREDICTION` | `prediction/register.py` | 이 문서 |
| 2 | 검토 `ANALYSIS` | `analysis/register.py` | [agent-analysis.md](agent-analysis.md) |
| 3 | 예측 평가 `EVALUATION` | `evaluation/register.py` | [agent-evaluation.md](agent-evaluation.md) |
| 4 | 카드 구성 `CARD_PLAN` | `card_plan/register.py` | [agent-card-plan.md](agent-card-plan.md) |
| 5 | 정리 `SUMMARY` | `summary/register.py`. job-shell의 `JobType`에 `SUMMARY`가 있을 때만 붙는다 | [agent-summary.md](agent-summary.md) 14장 |

## 6. 설정

| 환경변수 | 기본값 |
|---|---|
| `PREDICTION_STOCK_CODE`, `PREDICTION_STOCK_NAME`, `PREDICTION_INDUTY_CODE`, `PREDICTION_CORP_CODE` | `017670`, `SK텔레콤`, `61220`, `00159023` |
| `PIPELINE_MODE`, `PIPELINE_ENTRYPOINT` | `real`, `prediction.register:register` (job-shell) |
| `RETRIEVAL_SERVICE_BASE_URL` | 필수. 예: `http://retrieval:8000`. 내부 키는 `INTERNAL_API_KEY`를 같이 쓴다 |
| `RETRIEVAL_TIMEOUT_SECONDS` | 60 |
| `OPENAI_API_KEY` | 필수 |
| `PREDICTION_LLM_MODEL`, `PREDICTION_LLM_TIMEOUT_SECONDS` | `gpt-6-luna`, 150 |
| `PREDICTION_BYPASS_MAX_CHUNKS` | 160. 문장 수가 이 값을 넘으면 예측모델을 건너뛴다(3.1). 1 이상 정수 |

모델을 바꿀 때는 저장소와 revision을 함께 바꾼다.

## 7. 고정 평가 (#745)

질문 생성을 바꾸는 작업(토큰 절감, 프롬프트·모델 교체)이 품질을 그대로 두는지 같은 잣대로 재는 도구다. `prediction/eval.py`, 입력은 `prediction/golden/question_inputs.json`.

```bash
cd services/agent && PYTHONPATH=.:../../libs/job-shell python -m prediction.eval [N] [--after-prompt 파일] [--after-model 모델] [--judge]
```

- 고정 입력 3건: SKT 2025년 연간, 2026년 1분기, 2026년 상반기. DART 공시 연결 재무 숫자(6개 계정, 전년 동기 비교)와 손으로 쓴 신호로 만들었다. 리포트·뉴스 원문은 없다
- 생성 → 다시 쓰기 → 확인(⑤⑥)만 다시 돌린다. 모델 서빙과 retrieval이 필요 없다. `run_prediction`의 이 구간과 같은 순서이며, 그 구간을 바꾸면 `run_case`도 맞춘다
- 지표: `survived`(다시 쓰기 뒤 살아남은 질문 수), `cite_ok`·`number_ok`(첫 초안에서 근거 표기·숫자 검사를 통과한 항목 비율), `tokens_in`·`tokens_out`(한 실행의 합)
- `cite_ok`·`number_ok`는 다시 쓰기 전 초안으로 잰다. 뒤에서 고쳐지면 품질 하락이 가려지고 비용(토큰)으로만 드러난다
- 같은 입력을 N번 돌려 잡음(표준편차)을 낸다. 전후 차이가 두 쪽 잡음의 표준오차 두 배 이내면 "잡음 범위"로 판정한다. 잡음이 개선 폭보다 크면 이 방식으로는 그 개선을 확인할 수 없다
- `--judge`는 이름과 순서를 가린 전후 질문 묶음을 LLM이 비교한다. 사람이 일부를 직접 확인한다
- 실제 LLM을 쓰고 비용이 들며 결과가 달라 pytest에 넣지 않는다

### 7.1 시험 결과 (`gpt-6-luna`, 3건 × 6회)

| 비교 | survived | number_ok | tokens_in | tokens_out |
|---|---|---|---|---|
| 같은 설정 두 번 | 3.8 → 3.9 (잡음 범위) | 1.00 → 1.00 | 2,900 → 2,900 | 2,123 → 2,154 (잡음 범위) |
| 숫자 규칙을 일부러 뺀 프롬프트 | 3.8 → 4.0 (잡음 범위) | 1.00 → 0.39 (줄었다) | 2,900 → 8,329 (늘었다) | 2,159 → 3,609 (늘었다) |

- 같은 설정은 모든 지표가 잡음 범위로 나와 도구가 없는 차이를 만들지 않는다
- 숫자 규칙을 뺀 프롬프트는 숫자 통과율 하락과 다시 쓰기에 드는 토큰 증가가 함께 잡힌다. `survived`는 다시 쓰기가 가려 변하지 않았다
- 질문 생성 한 번은 입력 약 2,900토큰, 출력 약 2,100토큰으로 출력이 더 많다

### 7.2 한계

- 입력이 DART 숫자만이라 `cite_ok`가 1.00에 붙어 있다. 리포트·뉴스 근거를 인용하는 경로에서 생기는 근거 오류는 이 세트로 보지 못한다
- 신호(stanceGuide 등)를 손으로 썼다. 예측모델이 실제로 내는 신호와 다를 수 있다
- 입력 3건이라 `survived`처럼 값이 작은 지표는 잡음이 크다. 더 정밀한 비교는 N을 늘린다

## 8. 테스트

```bash
cd services/agent
pytest                                  # 가짜 모델·가짜 LLM. 네트워크 없음
PREDICTION_JUPETER_TEST=1 pytest tests/test_prediction_jupeter.py   # Jupeter-v1.1 실제 가중치(약 213MB 받음)
# 로컬 retrieval에 실제로 연결(DUCKDB_LOCAL_ROOT로 띄운 retrieval, 판 파일은 그 폴더 기준 상대 경로)
RETRIEVAL_TEST_URL=http://127.0.0.1:8765 RETRIEVAL_TEST_DUCKDB_PATH=finance-….duckdb pytest tests/test_prediction_sources.py -k live
# 문서 검색(Chroma)까지: 판의 임베딩 모델과 허용 문서(번호=doc_version)를 더 준다. 판에는 doc 스키마(IR 표)가 있어야 한다
RETRIEVAL_TEST_URL=http://127.0.0.1:8765 RETRIEVAL_TEST_DUCKDB_PATH=finance-….duckdb \
  RETRIEVAL_TEST_EMBED=skala3-telescope/kf_deberta_ft-finale@… RETRIEVAL_TEST_DOC_KEYS=901=ir:00159023:2025Q4@… \
  RETRIEVAL_TEST_AS_OF=2026-03-31 pytest tests/test_prediction_sources.py -k live
```

| 파일 | 확인하는 것 |
|---|---|
| `tests/test_prediction_pipeline.py` | 결과 모양, `chunk_id` 비노출, 기준 시점 필터와 폴백 없음, 최소 입력(표 + 글), 가정 값·단위, LLM 재시도와 실패, 모델 실패 문구, cite·숫자 확인 |
| `tests/test_prediction_sources.py` | retrieval 응답 → 모델 입력 변환(빈 값·cite 없는 칸, 문장 나누기, 표 행, 뉴스 헤드라인, 공시 본문 제외), 범위 헤더, 판·공용 문서가 없을 때 부르지 않기, 오류 문구, OpenAI 호출, 등록 |
| `tests/test_prediction_model_pins.py` | 모델 버전 파일(`models.env`) 읽기: 네 값 필수, 커밋은 40자리 해시 |
| `tests/test_prediction_jupeter.py` | Jupeter-v1.1이 명세 1.0의 모든 칸(의견 3분류·예상 상승률·analysis_type·의제·히트맵·분기 있는 상위 칸·문장 가중치)을 채우는지, 모델 revision |
