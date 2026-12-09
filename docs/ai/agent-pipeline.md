# 분석·질문 Agent 파이프라인 설계 (초안)

> 이슈 #251. **상태: 초안(전체).** 합의 전 제안이 섞여 있다. 결정과 제안은 각 표에 구분해 적었다.
>
> 이 문서는 ai 쪽(파이프라인 함수 안쪽)을 다룬다. 호출 모양(요청·결과·retrieval 조회)은 [api-spec.md](api-spec.md)에 따로 적는다. 요청·결과의 바깥 모양은 backend가 정한
> `docs/backend/ai-contract.md` 2.14(호출 계약)와 `docs/backend/analysis.md`(research 결정 A1~A12)를 따르고,
> 다른 점은 5장에 모은다.
>
> 질문(`PREDICTION`) 단계의 자세한 설계와 예측모델(Jupeter-v1.1)은 [agent-prediction.md](agent-prediction.md)(#273)에 있다. 이 문서와 다르면 그 문서가 맞다.
>
> 같은 agent 서버에 붙는 다른 작업 종류는 문서가 따로 있다: 카드 구성(`CARD_PLAN`)은 [agent-card-plan.md](agent-card-plan.md), 예측 평가(`EVALUATION`)는 [agent-evaluation.md](agent-evaluation.md), 정리 에이전트(`SUMMARY`, #627)는 [agent-summary.md](agent-summary.md). 정리 에이전트는 캔버스에서 고른 근거 카드와 사용자 지시로 주장 목록과 정리 본문(AI 정리 카드)을 만들고, 이 문서의 검토·질문 흐름과는 독립이다. 등록은 모두 `prediction.register:register` 하나가 한다(실제 모드 등록 목록과 순서는 [agent-prediction.md](agent-prediction.md) 5장 끝, 정리 에이전트의 실제 모드 조건은 [agent-summary.md](agent-summary.md) 14장).
>
> 지켜야 할 원칙(루트 `AGENTS.md` 4장): 기준 시점 이전 자료만 쓴다. 필터 결과가 비어도 전체로 되돌아가지 않는다.
> 숫자는 코드로 계산하고 LLM이 새 숫자를 만들지 않는다.

## 1. 전체 흐름

### 1.1 한눈에 보기

색: 초록 = 구현됨, 노랑 = 뼈대·일부, 빨강 = 없음, 회색 = 외부. 점선은 경로가 정해지지 않은 것.

전체 구성:

```mermaid
flowchart LR
  classDef done fill:#dcfce7,stroke:#16a34a,color:#14532d
  classDef part fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef todo fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef ext fill:#f3f4f6,stroke:#6b7280,color:#111827
  FE["frontend<br/>분석하기 · 질문하기"]:::part
  CV["canvas<br/>스냅샷 내부 API"]:::done
  RS["research<br/>요청 만들기 · 결과 저장"]:::todo
  JS["job-shell<br/>작업 접수 · JobContext"]:::done
  AG["agent<br/>ANALYSIS · PREDICTION"]:::todo
  JP["예측모델<br/>Jupeter-v1.1"]:::done
  LLM["LLM API"]:::ext
  RT["retrieval<br/>읽기 전용 조회"]:::part
  ST[("DuckDB · Chroma<br/>파일 저장소")]:::part
  PG[("PostgreSQL")]:::done
  IW["ingestion-worker<br/>수집 · 파싱 · 적재"]:::part
  FE --> RS
  CV --> RS
  RS --> JS --> AG
  AG --> JP
  AG --> LLM
  AG --> RT --> ST
  RS --> PG
  IW --> ST
```

#### research (backend, #218·#219)

```mermaid
flowchart TB
  classDef done fill:#dcfce7,stroke:#16a34a,color:#14532d
  classDef part fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef todo fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef ext fill:#f3f4f6,stroke:#6b7280,color:#111827
  A0(["분석 시작<br/>POST /api/v1/analyses"]) --> a1["권한 확인<br/>소유자·편집 (A4)"] --> a2["캔버스 스냅샷 받기<br/>canvas 내부 API (#237)"] --> a3["asOfDate 계산<br/>캔버스 분기 말일 (C2, A12)"] --> a4["허용 문서 · 활성 판<br/>기준 시점 이전·자료 준비 끝 (C5)<br/>판 없으면 null (C4)"] --> a5["Job 생성 → POST<br/>/internal/v1/jobs/analysis"]
  Q0(["질문 시작<br/>POST /api/v1/analyses/{id}/questions"]) --> q1["근거 충분 + 근거 남은<br/>주장만 고름 (A10)"] --> q2{"하나 이상?"}
  q2 -->|아니요| q3["409<br/>근거가 충분한 주장이 없습니다"]
  q2 -->|예| q4["Job 생성 → POST<br/>/internal/v1/jobs/prediction"]
  R0(["결과 저장<br/>폴링 GET /api/v1/jobs/{id}"]) --> r1["ai 작업 상태 조회"] --> r2["근거 필터<br/>범위 C6·C10, 발행일 C9<br/>뺀 개수 기록"] --> r3["JSONB + schemaVersion<br/>(C7, A11), q1·a1 ID"]
  class A0,Q0,R0,a1,a3,a4,a5,q1,q2,q3,q4,r1,r2,r3 todo
  class a2 done
```

#### job-shell (`libs/job-shell`)

```mermaid
flowchart TB
  classDef done fill:#dcfce7,stroke:#16a34a,color:#14532d
  classDef part fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef todo fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef ext fill:#f3f4f6,stroke:#6b7280,color:#111827
  j1["요청 검증<br/>AnalysisJobRequest · PredictionJobRequest"] --> j2["허용 문서 확인<br/>기준 시점 이후·예산서 둘 이상·중복 거절"] --> j3["멱등 키: analysisRunId · predictionRunId (C8)"] --> j4["JobContext 고정<br/>as_of_date · 허용 문서 ID"] --> j5["SQLite 저장 · 워커 큐"] --> j6["registry.get(job_type)<br/>agent register()로 붙음"] --> j7["pipeline(ctx, payload) → result"]
  j7 --> j8["성공: result 저장"]
  j7 --> j9["PipelineError: 사용자 문구만 저장"]
  class j1,j2,j3,j4,j5,j8,j9 done
  class j6,j7 todo
```

#### agent (`services/agent`)

```mermaid
flowchart TB
  classDef done fill:#dcfce7,stroke:#16a34a,color:#14532d
  classDef part fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef todo fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef ext fill:#f3f4f6,stroke:#6b7280,color:#111827
  subgraph AN["ANALYSIS 검토"]
    A1["① 펼치기<br/>카드 → 근거 줄 · 메모 · 연결<br/>건너뛴 카드 기록"] --> A2["② 계산<br/>단위 변환 · 변화율 · moves<br/>연결/별도 섞임 · 수정값 · 연결 없음"] --> A3["③ LLM 1차<br/>메모 분류 · 주장 · 태그 · 회사"] --> A4["④ 근거 찾기<br/>주장 문장 → 문서 조각"] --> A5["⑤ LLM 2차<br/>cite 고르기 · fit · 판정<br/>insights.ai · overall · note"] --> A6["⑥ 확인<br/>없는 cite 제거 · 발행일 부착<br/>근거 잃은 주장 → 부족<br/>글 속 숫자 검사"]
  end
  subgraph PR["PREDICTION 질문"]
    P1["① 입력 조립<br/>fin_grid 12분기 · 조각 · lever<br/>chunkMap"] --> P2["② 예측모델 추론(Jupeter-v1.1)<br/>surprise · 방향 · 근거 유형 · 의제"] --> P3["③ 가정<br/>대상 회사 공시 원본값"] --> P4["④ 신호 보고서 + LLM<br/>topic · q · why · level · cite"] --> P5["⑤ 확인<br/>chunk_id → 근거 ID · 없는 cite 제거<br/>meta.signals"]
  end
  RT1["retrieval 표 원본"]:::part
  RT2["retrieval 문서 검색"]:::part
  RT3["retrieval 재무 수치"]:::part
  LLM["LLM API"]:::ext
  CFG["설정: 대상 회사 SKT · 가정 계정"]:::todo
  A1 --> RT1
  A4 --> RT2
  A3 & A5 & P4 --> LLM
  P1 --> RT3
  P1 --> RT2
  CFG --> P1
  CFG --> P3
  class A1,A2,A3,A4,A5,A6 todo
  class P1 part
  class P2,P3,P4,P5 done
```

#### retrieval (`services/retrieval`)

```mermaid
flowchart LR
  classDef done fill:#dcfce7,stroke:#16a34a,color:#14532d
  classDef part fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef todo fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef ext fill:#f3f4f6,stroke:#6b7280,color:#111827
  T1["표 원본 조회<br/>tableId · dataVersion · asOfDate<br/>→ 행·열·값·공시일"] --> DK[("DuckDB 판<br/>filing.rcept_date ≤ asOfDate")]
  T2["재무 수치 조회<br/>회사 · 계정 · dataVersion · asOfDate"] --> DK
  T3["문서 검색<br/>질의 · 허용 문서 · asOfDate<br/>빈 결과 폴백 없음"] --> CH[("ChromaDB")]
  T4["업로드 자료 결과 읽기"] -.-> FS[("파일 저장소")]
  class T1 todo
  class T2,T3 part
  class T4 todo
  class DK done
  class CH todo
  class FS part
```

#### ingestion-worker (`services/ingestion-worker`)

```mermaid
flowchart LR
  classDef done fill:#dcfce7,stroke:#16a34a,color:#14532d
  classDef part fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef todo fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef ext fill:#f3f4f6,stroke:#6b7280,color:#111827
  C1["수집<br/>DART XBRL · 원문 XML · IR PDF"] --> P1["파싱 · 표 검산"] --> L1["XBRL → DuckDB 적재"]
  P1 --> L2["Chroma 적재 (#144)"]
  N0["아직 없음<br/>업로드 자료 준비 (#134)<br/>주가 · 리포트 목표가·투자의견·문장<br/>잠정실적 공시 · 뉴스"]
  class C1,P1,L1 done
  class L2,N0 todo
```

- 화면은 research만 부른다. agent는 research가 부르고, agent는 retrieval만 부른다.
- 두 작업은 따로 시작한다(C1, A9). 질문은 사용자가 검토 결과를 보고 `질문하기`로 시작한다.
- 기준 시점(`asOfDate`)과 허용 문서 ID는 job-shell이 `JobContext`로 고정해 넘긴다. 파이프라인은 이 값을 바꾸지 않고, retrieval을 부를 때 그대로 싣는다.

### 1.2 `ANALYSIS`(검토) 파이프라인

```
JobContext(asOfDate, 허용 문서 ID) + payload(canvas, dataVersion, userInput, allowedDocuments)
  │
  ▼
① 컨텍스트 펼치기 ······ 코드 + retrieval
  │   카드 → 근거 줄(cite·값·기간·발행일·출처). 표 카드는 retrieval로 표 원본을 읽어 rows·cols·vcol 값만 꺼낸다.
  │   기준 시점 이후 공시·열·문서는 여기서 뺀다(C9 읽을 때).
  ▼
② 수치 계산 ··········· 코드
  │   단위 변환(원 → 십억원), 변화율, 크게 움직인 계정(moves), 연결·별도 섞임, 사용자 수정값 표시
  │   → insights[].facts, findings 후보
  ▼
③ 메모 읽기 ··········· LLM (1차 호출)
  │   메모 문장 분류(지시·근거·의견), 주장 뽑기(의견 메모 문장 + 문서 카드 요약), 주장마다 개념 태그·회사.
  │   근거 판정은 하지 않는다(문서 근거를 아직 찾지 않았으므로)
  ▼
④ 문서 근거 찾기 ······ retrieval
  │   주장 문장으로 허용 문서 안에서만 찾는다. 결과에 문서 버전 번호와 발행일이 붙어 온다.
  │   - 공용 자료(공시·IR 등): Chroma 검색
  │   - 업로드한 사내 자료: Chroma에 넣지 않으므로(기획서 6.3) 자료 준비 결과(#134)를 읽는다. 읽는 경로는 미정
  │     외부 LLM에 보내는 범위는 MVP에서 원문까지 허용한다(#290, docs/planning/external-llm.md)
  ▼
⑤ 판정과 글 ··········· LLM (2차 호출)
  │   주장마다 근거 후보(①의 근거 줄 + ④의 문서 조각) 중 맞는 것을 cite로 고르고 적합도(fit)·판정(충분·보통·부족),
  │   insights[].ai 해석, overall, note. 근거는 cite로만 가리킨다
  ▼
⑥ 결과 확인 ··········· 코드
  │   cite가 ①·④에서 만든 근거 줄에 없으면 뺀다. publishedDate를 근거 줄에서 붙인다(LLM이 쓰지 않음).
  │   글 속 숫자가 근거 줄 값과 다르면 findings에 남긴다(2.4)
  ▼
result = { schemaVersion, review }   →  research가 C6·C9·C10으로 한 번 더 거른다
```

### 1.3 `PREDICTION`(질문) 파이프라인

```
JobContext(asOfDate, 허용 문서 ID) + payload(review(고른 주장, A10), dataVersion, allowedDocuments)
  │
  ▼
① Jupeter 입력 조립 ··· 코드 + retrieval
  │   fin_grid·prelim ← DuckDB 판(공시일 ≤ asOfDate), input_2_chunks ← 고른 주장의 근거 + 허용 문서 조각,
  │   price_history·prev_report ← 공급원 없음(지금은 생략, 경고)
  │   조각마다 chunk_id ↔ 근거 ID(doc:·표 셀) 대응표를 함께 만든다(A1)
  ▼
② 예측모델 추론 ········ 모델 (Jupeter-v1.1, agent-prediction.md 2장)
  │   surprise, 목표가 방향, 투자의견, evidence_types 확률, 칸·조각 가중치 (중간 신호, 결과에 그대로 내지 않음)
  ▼
③ 가정(assumptions) ···· 코드
  │   대상 회사 기준 분기 공시 원본값. 값·기간·cite·publishedDate 모두 근거 줄에서 가져온다
  ▼
④ 질문 문장 ··········· LLM
  │   입력: 고른 주장 + 중간 신호(높은 evidence_types, 가중치 상위 칸·조각) + 가정.
  │   쟁점(topic)·질문(q)·이유(why)·중요도(level)를 쓰고 근거는 cite로만 가리킨다
  ▼
⑤ 결과 확인 ··········· 코드
  │   chunk_id를 근거 ID로 바꾸고(모델 내부 ID는 결과에 남기지 않음), 근거 줄에 없는 cite는 뺀다
  ▼
result = { schemaVersion, questions, assumptions }   →  research가 한 번 더 거른다
```

### 1.4 이 흐름의 결정 (초안, 합의 전)

| # | 결정 | 이유 | 버린 안 |
|---|---|---|---|
| F1 | agent는 DuckDB·Chroma를 직접 열지 않고 retrieval만 부른다 | DuckDB 읽기는 retrieval만 한다(루트 `AGENTS.md` 3장). Chroma는 분석 서비스가 직접 읽어도 되지만, 기준 시점·허용 문서 필터를 한 곳(retrieval)에서만 강제하려고 같이 둔다. 화면용 공시 표 조회(research → retrieval)와도 같은 경로를 쓴다 | agent가 Chroma를 직접 읽음: 필터 코드가 두 곳에 생긴다 |
| F2 | LLM은 근거 줄 밖의 값을 받지 않고, 근거를 cite로만 가리킨다. 발행일·숫자는 코드가 붙인다 | 숫자를 LLM에 맡기지 않는다(루트 `AGENTS.md` 4장). C9의 `publishedDate`를 LLM이 쓰면 틀릴 수 있다 | LLM이 근거를 글로 인용: 서버가 확인할 수 없다 |
| F3 | agent도 결과를 내기 전에 cite를 확인한다(1.2 ⑥, 1.3 ⑤) | research 필터(C6)는 그대로 둔다. 다만 LLM이 지어낸 cite가 많으면 research에서 대부분 빠져 결과가 비게 되므로, agent에서 먼저 빼고 수를 남긴다 | research만 확인: 원인(LLM)을 ai 쪽 기록에서 볼 수 없다 |
| F4 | Jupeter는 질문 단계와 애널리스트 Agent(#659, #670)에서만 쓴다 | 모델 출력(서프라이즈·근거 유형)은 "애널리스트가 무엇을 물을지"의 신호다. 검토(근거가 충분한지)에는 쓸 곳이 없다. 애널리스트 Agent는 투자의견·목표가 방향·아젠다를 카드에 직접 보인다(`agent-analyst-view.md`) | 검토에도 사용: 검토 결과가 모델 신뢰도에 기대게 된다 |
| F5 | 컨텍스트 펼치기(1.2 ①)는 agent가 한다 (후보 비교는 3.2) | 스냅샷에는 카드 ID·행·열 번호만 있고, 값은 DuckDB 판에 있다. backend는 DuckDB를 열지 않는다 | — |
| F6 | Jupeter는 agent 안에서 함수로 부른다(`JupeterBackend`를 기동할 때 한 번 올려 둠) (제안) | 질문 단계의 정해진 자리에서 한 번 돈다. 입력이 커서 LLM 도구 인자로 넘기면 숫자를 LLM에 맡기게 된다. 별도 서버는 GPU 서빙이 필요할 때 검토한다 | 별도 서버(HTTP): 지금은 호출하는 곳이 하나라 배포만 늘어난다 |
| F7 | 검토의 LLM 호출을 둘로 나눈다(메모 읽기 → 근거 찾기 → 판정) | 문서 근거는 주장 문장으로 찾아야 하는데, 주장은 LLM이 메모를 읽어야 나온다. 호출 순서를 코드가 정하므로 결과를 단계마다 확인할 수 있다 | 한 번에 호출: 주장을 모른 채 메모 문장 전체로 검색해야 한다 / LLM이 검색 도구를 직접 부름: 호출 순서와 범위를 코드가 통제하지 못한다 |

## 2. 단계별 입출력

작업 단위의 요청·결과 모양은 계약 2.14와 job-shell(`libs/job-shell/job_shell/jobs/router.py`)을 따른다. 이 장은 그 안쪽, 단계마다 무엇을 받고 무엇을 내는지 정한다. 계약에 없는 칸을 더하자는 제안은 2.5에 모으고 5장에서 계약과 대조한다.

예시 JSON의 숫자와 문장은 모양을 보이려는 것이다. 근거 ID의 접수번호(`20260318000532`, SKT 2025년 사업보고서)와 공시일만 실제 값이다.

### 2.1 작업 단위 입출력

| 작업 | 입력 | 출력(`result`) |
|---|---|---|
| `ANALYSIS` | `JobContext`(`as_of_date`, 허용 문서 ID) + payload(`analysisRunId`, `userInput`, `dataVersion`, `allowedDocuments`, `canvas`) | `{ schemaVersion, review, meta }` |
| `PREDICTION` | `JobContext` + payload(`predictionRunId`, `analysisRunId`, `dataVersion`, `allowedDocuments`, `review`(고른 주장, A10)) | `{ schemaVersion, questions, assumptions, meta }` |

- `as_of_date`는 payload에 없다. 파이프라인은 `JobContext`에서만 읽는다(job-shell이 payload에서 뺀다).
- `meta`는 계약에 없는 칸이다(2.5).

### 2.2 `ANALYSIS` 단계별

| 단계 | 입력 | 출력 | 맡는 것 |
|---|---|---|---|
| ① 펼치기 | `canvas`, `allowedDocuments`, `dataVersion`, `JobContext` | `lines: EvidenceLine[]`(3.3), `memos: Memo[]`, `links[]`, `skipped: {cardId, reason}[]` | 코드 + retrieval |
| ② 계산 | `lines`, 표 카드의 고른 열 전체 값 | `facts[]`(`insights[].facts` 후보, `moves` 최대 5개. 사실마다 cite·발행일 필수, agent-prediction.md 3.8), `codeFindings[]`(연결·별도 섞임, 단위 환산, 사용자 수정값, 연결 없는 카드) | 코드 |
| ③ 메모 읽기 | `memos`, `links`, 문서 카드 요약 줄, `userInput` | `memoKinds[]`, `claims[]`(근거 없음) | LLM 1차 |
| ④ 근거 찾기 | `claims[].text`, `JobContext` | `docLines: EvidenceLine[]`(`source`가 IR·AR·뉴스·사내, `value` 없음) | retrieval |
| ⑤ 판정과 글 | `claims`, 근거 후보(`lines` + `docLines`, cite·라벨·값만), `facts`, `codeFindings`, `userInput` | 주장별 `{evidence: [{cite, fit, ok}], verdict, need}`, `insights[].ai`, `overall`, `note`, `llmFindings[]` | LLM 2차 |
| ⑥ 확인 | ⑤ 출력, `lines` + `docLines` | `review`, `meta` | 코드 |

**메모(`Memo`)**: 메모 카드·카드 메모·선 메모를 문장 단위로 나눈 것이다. 나누기는 코드가 한다.

```json
{ "key": "m3.1", "text": "AI DC 감가상각 증가분은 하반기부터 반영될 것 같음", "where": "메모 카드", "cardId": "a12…", "linkId": null, "author": 7 }
```

**③ LLM 1차 출력**: 분류와 주장만. 숫자·근거·판정이 없다.

```json
{
  "memoKinds": [ { "key": "m3.1", "kind": "의견" }, { "key": "m3.2", "kind": "지시" } ],
  "claims": [ { "id": "c1", "text": "AI DC 감가상각 증가분은 하반기부터 반영된다", "from": "m3.1", "tags": ["da"], "company": "SKT" } ]
}
```

**⑤ LLM 2차 출력**: 근거는 cite로만, 판정과 글.

```json
{
  "claims": [ { "id": "c1", "verdict": "보통", "need": "회수 기간을 보여 줄 IR 자료가 필요합니다",
                "evidence": [ { "cite": "[20260318000532:D320000#r5c1]", "fit": "같은 계정의 공시 값, 직접 근거", "ok": true } ] } ],
  "insights": [ { "id": "moves", "ai": "감가상각비가 …" } ],
  "overall": { "verdict": "보통", "text": "…" },
  "note": "## 정리\n- 감가상각비 … [20260318000532:D320000#r5c1]",
  "findings": [ { "cardId": "a12…", "level": "warn", "text": "주장의 근거가 연결되어 있지 않습니다" } ]
}
```

**⑥ 확인에서 코드가 하는 일**

1. cite가 근거 후보(`lines` + `docLines`)에 없으면 그 근거를 뺀다. 남은 근거로 `ok`를 다시 본다(사용자 수정값은 `ok: false`).
2. 근거마다 `label`, `source`, `publishedDate`를 근거 줄에서 붙인다(F2).
3. 근거를 모두 잃은 주장은 판정을 "부족"으로 바꾼다. LLM 판정이 "충분"이어도 근거가 실제로 없으면 따르지 않는다.
4. 글(`insights[].ai`, `overall.text`, `note`)의 숫자를 검사한다(2.4).
5. `findings`는 `codeFindings`와 `llmFindings`를 합친다. `cardId`가 스냅샷에 없으면 뺀다.

**최종 `review`**: 계약 2.14와 화면 명세 7.2의 모양이다.

```json
{
  "overall": { "verdict": "보통", "text": "…" },
  "memos": [ { "key": "m3.1", "kind": "의견", "text": "…", "where": "메모 카드", "cardId": "a12…" } ],
  "claims": [ { "id": "c1", "text": "…", "from": "사용자 주장", "source": "사용자 주장", "cardId": "a12…",
                "tags": ["da"], "company": "SKT", "verdict": "보통", "need": "…",
                "evidence": [ { "cite": "[20260318000532:D320000#r5c1]", "label": "SKT 감가상각비 590.7십억원", "source": "공시",
                                "publishedDate": "2026-03-18", "fit": "같은 계정의 공시 값, 직접 근거", "ok": true } ] } ],
  "findings": [ { "cardId": "a12…", "level": "warn", "text": "…", "ref": "c1" } ],
  "insights": [ { "id": "moves", "title": "크게 움직인 계정",
                  "facts": [ { "text": "SKT 감가상각비: 4Q24 560.1 → 4Q25 590.7십억원 (+5.5%)", "cite": "[20260318000532:D320000#r5c1]", "publishedDate": "2026-03-18" } ],
                  "ai": "…" } ],
  "note": "…"
}
```

### 2.3 `PREDICTION` 단계별

| 단계 | 입력 | 출력 | 맡는 것 |
|---|---|---|---|
| ① 입력 조립 | `review`(고른 주장), `dataVersion`, `allowedDocuments`, `JobContext`, 대상 회사(설정, 2.6 G5) | `PredictionInput`(Jupeter 스키마 1.0), `chunkMap: {chunk_id → cite, publishedDate}`, `lines: EvidenceLine[]` | 코드 + retrieval (4장) |
| ② 추론 | `PredictionInput` | `PredictionOutput`(README 4장) | 예측모델(Jupeter-v1.1, agent-prediction.md 2장) |
| ③ 가정 | `lines`(대상 회사·기준 분기·공시·원본값), 가정 대상 계정(2.6 G6) | `assumptions[]` | 코드 |
| ④ 질문 문장 | 고른 주장, 신호 요약(아래), `assumptions` | `questions[]` 초안 | LLM |
| ⑤ 확인 | ④ 출력, `lines`, `chunkMap` | `questions`, `assumptions`, `meta` | 코드 |

**④에 주는 신호 요약**: Jupeter 출력을 그대로 주지 않는다. 코드가 이름과 근거로 바꿔 준다.

```json
{
  "surprise": { "label": "BEAT", "prob": 0.77 },
  "targetDirection": { "label": "KEEP", "prob": 0.91 },
  "evidenceTypes": [ { "type": "vs_expectation", "name": "예상 대비 실적", "prob": 0.82 },
                     { "type": "volume_price_cost", "name": "물량·가격·비용", "prob": 0.78 } ],
  "focusCells": [ { "account": "op_income", "name": "영업이익", "table": "prelim", "period": "2026Q3", "cite": "[…]", "weight": 0.30 } ],
  "focusChunks": [ { "cite": "[doc:41]", "text": "SK브로드밴드 데이터센터 가동률 상승으로 …", "weight": 0.33 } ],
  "warnings": ["주가 입력이 없다"]
}
```

- `evidenceTypes`는 확률이 높은 것부터, 기준값 이상만 준다(기준값은 구현 때 정한다).
- `focusChunks`의 `cite`는 `chunkMap`으로 바꾼 값이다. 모델 내부 `chunk_id`는 LLM에도 결과에도 나가지 않는다(A1).
- `warnings`는 README 4.3의 경고다. 입력이 빠진 채 낸 신호임을 LLM이 질문 이유(`why`)에 과장하지 않도록 함께 준다.

**④ LLM 출력**

```json
{ "questions": [ { "topic": "AI DC 수익성", "tags": ["da", "capex"], "q": "…", "why": "…", "level": "높음",
                   "cite": ["[20260318000532:D320000#r5c1]", "[doc:41]"] } ] }
```

**최종 결과**: 계약 2.14와 화면 명세 7.4의 모양이다.

```json
{
  "schemaVersion": 1,
  "questions": [ { "topic": "AI DC 수익성", "tags": ["da", "capex"], "q": "…", "why": "…", "level": "높음",
                   "cite": ["[20260318000532:D320000#r5c1]", "[doc:41]"] } ],
  "assumptions": [ { "tag": "da", "name": "감가상각비", "value": 590.7, "cite": "[20260318000532:D320000#r5c1]",
                     "period": "2025Q4", "publishedDate": "2026-03-18" } ],
  "meta": { "…": "2.5" }
}
```

- 질문의 cite는 검토 결과의 cite(주장 근거·사실)와 허용 문서 `doc:{id}`만 인정한다. ①에서 읽은 DuckDB 재무 칸은 같은 cite가 검토 결과에 있을 때만 근거가 된다. 질문 근거 범위는 research 미정 항목(`analysis.md` 4장)이고, 이것이 ai 제안이다(agent-prediction.md 3.8).
- 가정은 LLM을 거치지 않는다. 값·기간·cite·발행일이 모두 근거 줄에서 온다.

### 2.4 LLM 호출 규칙

| 규칙 | 내용 |
|---|---|
| 출력 모양 | JSON 스키마를 주고 pydantic으로 검증한다. 맞지 않으면 한 번 다시 부르고, 또 틀리면 `PipelineError("분석 결과를 만들지 못했습니다.")` |
| 숫자 | 출력 스키마에 숫자 칸을 두지 않는다(`value`, `publishedDate` 없음). 값이 필요한 곳은 cite로 가리키고 코드가 채운다 |
| 글 속 숫자 | 글(`ai`, `overall.text`, `note`, `why`)에서 숫자를 뽑아 그 글이 인용한 근거 줄의 값·변화율과 다르면 그 칸을 비우고 `meta.blankedTexts`에 남긴다. 글을 고쳐 쓰지 않는다 |
| 숫자 뽑기 | 새로 만든다. `services/agent/prediction/text.py`의 `extract_text_scalars`는 모델 특징용으로 숫자 3개(변화율·금액·흑적자 전환)만 돌려줘 그대로 쓸 수 없다. 단위(조·억·%) 정규식은 그 파일의 것을 참고한다 |
| 입력 | 근거 줄과 메모만 준다. 사람 이름 대신 사용자 ID, 문서 원문 대신 요약·조각 |
| 오류 문구 | 모델명·프롬프트·원문을 `PipelineError`에 넣지 않는다(`pipeline.py`) |

- LLM 공급자와 모델은 정하지 않았다. 지금 agent 설정에는 `OPENAI_API_KEY`만 있다(`services/agent/.env.example`).

### 2.5 결과에 더할 `meta` (제안, 계약에 없음)

```json
{
  "meta": {
    "skippedCards": [ { "cardId": "d4…", "reason": "DASH_NOT_SUPPORTED" }, { "cardId": "e7…", "reason": "DOC_NOT_ALLOWED" } ],
    "droppedCites": 3,
    "blankedTexts": ["insights.moves.ai"],
    "dataVersionId": 3,
    "warnings": ["재무 데이터 판이 없어 공시 표 카드를 펼치지 않았습니다."],
    "signals": { "…": "신호 보고서 전체(agent-prediction.md 3.4)" }
  }
}
```

| 칸 | 이유 |
|---|---|
| `skippedCards` | 펼치지 못한 카드(3.4 G2·G3, 기준 시점 이후, 원본 없음). 사용자는 어떤 카드가 검토에서 빠졌는지 알아야 한다 |
| `droppedCites`, `blankedTexts` | agent가 뺀 근거 수와 비운 글(F3, 2.4). research가 뺀 개수(C6)와 따로 남겨 원인을 구분한다 |
| `dataVersionId`, `warnings` | 활성 판이 없을 때(C4) 그 사실을 결과에 남긴다 |
| `signals` | `PREDICTION`만. 질문을 만들 때 쓴 모델 revision과 신호. 평가 때 모델 신호가 맞았는지 볼 수 있다. 결과는 고치지 않고 쌓으므로 이때 남겨야 한다 |

### 2.6 정해야 할 것

| # | 항목 | 내용 | 후보 |
|---|---|---|---|
| G5 | **대상 회사** — 결정: 설정으로 고정 (2026-11-30). 기본값 SKT(4.1) | Jupeter는 종목 하나(`stock_code`)를 받고, 가정도 "대상 회사"의 값이다. 캔버스와 요청에는 대상 회사가 없다 | agent 설정에 대상 회사 하나(종목 코드, 종목 이름, DART 고유번호, 업종 코드)를 둔다. 값은 코드에 쓰지 않는다(기획서 3.3 원칙 7, F-12). 요청 칸을 늘리지 않아 계약은 바뀌지 않는다. 버린 안: 캔버스를 만들 때 입력(canvas·화면 변경이 필요), 주장의 회사로 추론(주장마다 회사가 달라 결과가 흔들린다) |
| G6 | **가정 대상 계정** | 어떤 계정을 가정으로 남길지. 데모는 `analysis.json` `deliverables[].assume` 합집합 | 설정으로 둔다(F-12). 위치는 ai 설정 또는 요청 칸. **구현(#273)**: 기본 `rev`·`opi`·`da`(합집합 중 재무 격자 16계정에 있는 것), agent-prediction.md 3.3 |
| G7 | **질문 기준 입력** | 기획서 3.2는 질문하기 입력에 "질문 기준 설정"을 두었지만 `PREDICTION` 요청에 `userInput`이 없다 | 요청에 `userInput` 추가(backend) 또는 검토의 `userInput`을 그대로 씀 |
| G8 | **Jupeter 실패** | 모델을 받지 못하거나 추론이 실패할 때 | (a) 작업 실패 (b) 신호 없이 질문 생성하고 `meta.warnings`에 남김. 제안은 (a): 신호 없는 질문이 같은 결과처럼 저장되는 것을 막는다. **구현(#273)**: (a) |

## 3. 캔버스 컨텍스트 전달 형태

분석 요청의 `canvas`는 canvas 내부 API(`GET /internal/v1/canvases/{id}/snapshot`, #237)의 응답을 그대로 담는다(`docs/backend/api-spec.md` 4.1). 이 장은 그 스냅샷을 누가, 어떤 형태로 펼쳐 검토·질문의 입력으로 만드는지 정한다.

### 3.1 스냅샷에 있는 것과 없는 것

스냅샷에는 카드의 **위치**(어느 표의 몇 행·몇 열)만 있고 **값**은 없다. 메모 글만 그대로 들어 있다.

| 카드 `kind` | 스냅샷에 있는 것 | 펼치려면 더 필요한 것 | 어디서 |
|---|---|---|---|
| `table` | `tableId`, `rows`, `cols`, `vcol`, `edits`(사용자 수정값), 카드 메모 | 셀 값·단위·계정 이름, 열의 기간, 그 표를 낸 공시의 공시일(C9) | DuckDB 판 (retrieval) |
| `compare`, `chart` | `sources`(원본 표 카드 ID) | 없음. 원본 표 카드의 값을 쓴다 | — |
| `doc` | `docId`(문서 번호) | 허용 문서의 버전 번호, 요약·수치·발행일 | 자료 준비 결과, Chroma (retrieval) |
| `dash` | `panel`(패널 ID) | 패널의 행·열 값 | DuckDB 판 + 비율 계산 |
| `memo` | `text`, `createdBy`(사용자 ID) | 없음 | — |
| 연결 | `source`, `target`, 선 메모 | 없음 | — |

- 사람은 사용자 ID 숫자로만 온다(canvas.md S2). 이름이 LLM으로 가지 않는다.
- `warnings`(원본 카드가 사라진 비교·시각화 카드)는 분석 요청에 싣지 않는다. 펼칠 때 원본을 찾지 못한 카드는 건너뛰고, 건너뛴 카드 ID를 결과에 남긴다.

### 3.2 누가 펼치나

| 후보 | 판단 |
|---|---|
| (a) research가 펼쳐 근거 줄을 요청에 싣는다 | backend는 DuckDB를 직접 열 수 없어 retrieval을 불러야 한다. 개념 태그 붙이기는 ai 일(화면 명세의 카드 태그는 "AI동기")이다. 근거 줄 모양이 backend ↔ ai 계약이 되어, 펼치는 규칙을 바꿀 때마다 두 영역을 함께 고쳐야 한다 |
| **(b) agent가 펼친다** (선택) | 값이 있는 DuckDB·Chroma·자료 준비 결과를 ai 쪽(retrieval)이 읽는다. C9의 "읽을 때 거르기"가 이미 ai 몫이다. 계약은 지금처럼 "스냅샷 그대로"로 두고, 펼치는 규칙은 ai 안에서 바꾼다 |
| (c) canvas가 펼친 결과를 내부 API로 준다 | canvas는 카드 배치·편집 담당이고 공시 값을 모른다. 담당 영역을 넘는다 |

- 1.4의 F5를 이 선택으로 확정 제안한다.

### 3.3 어떤 형태로

| 후보 | 판단 |
|---|---|
| (가) 근거 줄 JSON만 | 코드가 확인·계산하기 좋다. 메모 분류와 연결의 의미(근거·반박)는 줄 목록만으로 LLM에 전하기 어렵다 |
| (나) 컨텍스트 층(L0~L4) 글만 | LLM에는 좋다. 하지만 코드가 cite·값·발행일을 다시 꺼내려면 글을 파싱해야 한다 |
| **(다) 근거 줄을 기준 데이터로 만들고, LLM 입력은 그것을 층으로 그린다** (선택) | 근거 줄 하나에 cite·값·기간·발행일이 함께 있어 결과 확인(F3)과 `publishedDate` 붙이기(F2)를 한 곳에서 한다. 층은 근거 줄과 메모·연결을 글로 그린 것이라 앞 층이 같으면 prefix 캐시를 쓴다(화면 명세 7.3) |

흐름:

```
스냅샷 ──① 펼치기──▶ 근거 줄[] + 메모[] + 연결[] ──② 그리기──▶ L0~L4 글 ──▶ LLM
                         │
                         └──────────────▶ 결과 확인(cite 있음? publishedDate는?)
```

#### 근거 줄 한 개

화면 명세 7.6의 근거 줄에 발행일과 출처 식별자를 더한다.

```json
{
  "cite": "[SKT_2025Q4_is#r3c1]",
  "cardId": "0d9f…",
  "source": "공시",
  "company": "SKT",
  "tag": "op_income",
  "label": "영업이익",
  "period": "2025Q4",
  "basis": "consolidated",
  "value": 1234.5,
  "unit": "십억원",
  "edited": false,
  "original": null,
  "publishedDate": "2026-03-18",
  "origin": { "rceptNo": "20260318000532" }
}
```

| 필드 | 설명 |
|---|---|
| `cite` | 근거 ID. 결과의 근거는 이 값으로만 가리킨다(F2) |
| `value`, `unit` | 코드가 단위를 바꾼 값. 문서 요약 줄은 `null` |
| `edited`, `original` | 사용자 수정값이면 `true`, `original`에 공시 원본값. 가정(assumptions)은 원본값만 쓴다(기획서 3.3) |
| `publishedDate` | 공시는 공시일(접수일), 문서는 발행일. 결과의 `publishedDate`는 여기서 붙인다(C9) |
| `origin` | 공시는 `rceptNo`, 문서는 `documentVersionId`. 기준 시점 필터와 디버깅용 |

#### 카드별 펼치는 규칙

화면 데모(`services/frontend/src/local/server.ts` `evidence()`, 화면 명세 7장 기준 시점 필터)와 같게 둔다.

| 카드 | 근거 줄 | 기준 시점 필터(C9 읽을 때) |
|---|---|---|
| `table` | 고른 행마다 비교 열(`vcol`) 값 한 줄. 변화율 계산(1.2 ②)은 고른 열 전체를 쓴다 | 공시일 ≤ `asOfDate`이고 열의 기간 ≤ `asOfDate`인 값만. 공시일을 모르면 뺀다 |
| `compare`, `chart` | 만들지 않는다. 원본 표 카드의 줄을 가리킨다(C10) | 원본 표 카드와 같다 |
| `doc` | 요약 한 줄(`doc:{documentVersionId}`) + 수치마다 한 줄(`#f{번호}`) | 허용 문서에 있는 것만(이미 기준 시점으로 거른 목록). 수치는 각 기간으로 한 번 더 거른다 |
| `dash` | 행마다 남은 열 중 마지막 숫자 열 한 줄 | 기간 ≤ `asOfDate`인 열만 |
| `memo`, 카드 메모, 선 메모 | 근거 줄이 아니다. 메모 목록(작성자 ID, 붙은 카드·연결)으로 따로 넘겨 LLM이 지시·근거·의견으로 가린다 | 해당 없음 |

- 필터 결과가 비어도 다른 자료로 채우지 않는다. 근거 줄이 0개여도 메모만으로 검토를 진행하고, 주장은 "부족"으로 판정된다.

### 3.4 간극 (펼치기 전에 정해야 할 것)

| # | 간극 | 영향 | 제안 | 담당 |
|---|---|---|---|---|
| G1 | **`tableId` 체계가 DuckDB에 없다.** 표 카드의 `tableId`(예: `SKT_2026Q1_is`)와 행·열 번호는 화면 데모의 목업 표 기준이다. DuckDB에는 공시(`filing.rcept_no`)와 XBRL 묶음(`role`)·표시 순서(`presentation`)만 있고, `tableId`나 "몇 번째 행"이 정의돼 있지 않다 | 표 카드를 펼칠 수 없다. 근거 ID `[{tableId}#r{행}c{열}]`가 무엇을 가리키는지 정해지지 않아 C10 확인도 데모 데이터에서만 맞는다 | `tableId` = 공시 접수번호 + XBRL 묶음, 행 = 표시 순서, 열 = 기간으로 정의하고, 화면의 공시 표 조회(`GET /api/v1/filings/tables/{tableId}`)와 agent가 retrieval의 같은 함수를 쓴다. 한 번 정한 행 번호는 판이 바뀌어도 유지돼야 한다(근거 ID가 결과에 남으므로) | ai(retrieval) + frontend + backend |
| G2 | **문서 카드와 허용 문서를 이을 수 없다.** 문서 카드는 문서 번호(`docId`)를, 요청의 `allowedDocuments[]`는 문서 버전 번호(`documentVersionId`)만 갖는다 | 어느 허용 문서가 그 카드인지 모른다. `doc:{documentVersionId}` 근거를 붙일 수 없다 | `AllowedDocument`에 `documentId`를 더한다. agent는 문서 카드의 `docId`로 허용 문서를 찾고, 없으면(기준 시점 이후·자료 준비 전) 그 카드를 건너뛰고 남긴다 | backend(job-shell·research), 계약 2.14 |
| G3 | **대시보드 패널 값을 agent가 얻을 길이 없다.** 패널은 retrieval의 재무 수치 + backend 코드의 비율 계산으로 만든다(`docs/backend/api-spec.md` 담당표) | 대시보드 카드를 펼칠 수 없다 | 해결(#406·#454): 패널 계산을 retrieval `build_chart`로 모았고, 검토 Agent는 프리셋 9종 패널을 근거 줄로 펼친다(agent-analysis.md 6장 ①). 9종 밖 패널만 건너뛴다(카드 ID 남김) | ai + backend |
| G4 | **표 원본 조회가 retrieval에 없다.** 지금 경로는 재무 수치(`company`, `as_of_date`)와 문서 검색뿐이고, 판(`dataVersion`) 지정도 없다 | G1이 정해져도 읽을 곳이 없다 | retrieval에 표 원본 조회(`tableId`, `dataVersion`, `asOfDate`)를 더한다. 응답에 공시일을 싣는다 | ai(retrieval) |

- G1이 가장 먼저다. 근거 ID 모양이 검토·질문 결과, research의 C10 확인, 화면의 근거 추적(F-11)에 모두 쓰인다.

### 3.5 G1 확인: DuckDB 판으로 `tableId`를 정할 수 있나

로컬 판(`data/duckdb/finance-local.duckdb`, 적재기 `xbrl-1.0/ingest-1.3`)을 읽어 확인했다(2026-11-30). 공시 85건, 회사 고유번호 4개, 접수일 2021-03 ~ 2026-11.

**표 단위는 있다.** `fact_annotation`이 사실마다 XBRL 묶음(`role_uri`)·표시 순서(`display_order`)·축 순서(`member_order`)·계정 이름(`concept_label`)을 갖고, `context`가 기간(`start_date`, `end_date`)을 갖는다. 이 셋으로 화면의 표 한 장을 다시 만들 수 있다.

| 화면 표의 | DuckDB에서 | 확인한 것 |
|---|---|---|
| 표 | 공시(`rcept_no`) + 묶음 코드(`role_uri` 끝의 `D320000` 등) | 묶음 코드는 회사·연도가 달라도 같다(`D210000` 연결 재무상태표, `D320000` 연결 손익계산서, `D320005` 별도 손익계산서, `D520000` 연결 현금흐름표 …). 주석 표도 같은 방식(`D822300` 등) |
| 행 | 표시 순서 → 축 순서 | `display_order`는 공시 안에서 묶음마다 이어지는 번호다(예: `D210000` 2~70, `D320000` 146~172) |
| 열 | 기간(`start_date` ~ `end_date`) | `period_label`(`current`/`prior`)만으로는 열이 안 된다. 3분기 손익에는 "3개월"과 "누적"이 둘 다 `current`로 들어 있다 |
| 공시일(C9) | `filing.rcept_date` | 공시마다 하나 |

**제안**

- `tableId` = `{rcept_no}:{묶음 코드}`. 예: `20261116002081:D320000`(2026년 3분기보고서 연결 손익계산서).
- 행 번호 = 그 표 안에서 (`display_order`, `member_order`) 순으로 매긴 0부터의 번호. 열 번호 = 그 표의 기간을 (끝 날짜, 시작 날짜) 순으로 매긴 0부터의 번호.
- 근거 ID는 계약 모양 그대로 `[20261116002081:D320000#r1c3]`이다. 공시 원본은 바뀌지 않고(정정공시는 새 `rcept_no`, `filing.replaces`), 같은 공시라면 번호도 같다.
- 화면의 공시 표 조회(`/api/v1/filings/tables/{tableId}`)와 agent의 표 원본 조회가 retrieval의 같은 함수로 이 번호를 만든다(G4). 응답의 `cols[]`에 기간을, `rows[]`에 계정 이름과 표준 계정(`std_parent`)을 싣는다.

**확인 중 나온 문제**

| # | 문제 | 영향 | 제안 |
|---|---|---|---|
| G1-a | **행 번호가 annotation 층에 기댄다.** `fact_annotation`은 원본에서 다시 만드는 층이라 적재기 버전(`loader_version`)이 바뀌면 `display_order`가 바뀔 수 있다 | 이미 저장된 결과의 근거 ID가 다른 행을 가리킬 수 있다 | 행 순서를 원본 층(`presentation`의 `parent`·`child`·`ord`)으로 정하거나, 적재기를 바꿀 때 표시 순서를 바꾸지 않는다는 규칙을 둔다. ingestion-worker 담당과 정한다 |
| G1-b | **2021 ~ 2023년 상반기 공시 33건(3사 각 11건)은 묶음이 없다.** 사실(`fact_annotation`)은 있지만 `role_uri`가 모두 비어 있다 | 이 기간은 표 카드로 올릴 수 없다. Jupeter 재무 격자(12분기)는 표가 아니라 계정으로 읽으므로 영향이 없을 수 있다(4장) | 원인(원본 형식 차이, #248과 관련 여부)을 ingestion-worker 담당과 확인한다 |
| G1-c | **같은 칸에 같은 값이 두 번 있는 경우가 있다.** 표·행·기간·축이 같은 사실이 22만여 건 중 3만여 건 겹친다. 본 것은 모두 값이 같았다 | 셀 하나에 값이 둘 | 값이 같으면 하나로 합치고, 다르면 그 셀을 비우고 경고를 남긴다 |

## 4. Jupeter 입력 조립과 기준 시점

질문 단계 ①(1.3, 2.3)에서 Jupeter 입력(`services/agent/prediction/README.md` 2장, 스키마 1.0)을 만드는 규칙이다. 모든 값은 `JobContext.as_of_date`보다 늦게 공시·발행된 것을 쓰지 않는다. 값은 원 단위 그대로 넣는다(Jupeter가 원 단위를 받는다).

### 4.1 입력 칸별 공급원

| 칸 | 어디서 | 지금 | 규칙 |
|---|---|---|---|
| `stock_code`, `stock_name`, `induty_code` | agent 설정(2.6 G5) | 가능 | 기본값 SKT: `017670`, `SK텔레콤`, `61220`, DART 고유번호 `00159023` |
| `as_of_date` | `JobContext` | 가능 | 그대로 |
| `input_1_dashboard.quarters`, `is_ytd`, `fin_grid` | DuckDB 판(retrieval) | **가능**(4.3) | 공시일 ≤ `as_of_date`인 정기공시에서 최근 12분기. 같은 분기에 정정공시가 있으면 공시일 ≤ `as_of_date`인 것 중 마지막 |
| `input_1_dashboard.current_price` | 주가 | 없음 | `null`. 직전 목표가 괴리율과 예상 목표가의 기준이다. 없으면 `price_history`의 마지막 종가를 쓰고, 둘 다 없으면 예상 목표가(`predicted_price`)를 계산하지 못한다(명세 README 2.2) |
| `input_1_dashboard.prelim` | 잠정실적 공시 | **없음** | 수집기가 없다. 4.2와 함께 정한다 |
| `input_2_chunks` | 고른 주장의 문서 근거 + 허용 문서 검색(retrieval) | 일부(4.4) | 발행일 ≤ `as_of_date`, 허용 문서 안, 최대 160개(학습 때 상한. 넘으면 `select_chunks`가 최근 순으로 자른다) |
| `lever` | 코드 | 가능 | `mode`는 4.2 규칙, `angle_weights`·`broker_code`는 `null` |
| `price_history` | 주가 | **없음** | 생략하고 경고. 예측이 크게 달라진다(README 7장) |
| `prev_report` | 애널리스트 리포트 목표가·투자의견 | **없음** | 생략하고 경고 |

### 4.2 기준 시점 규칙 (C2 재정의)

계약 C2는 기준 시점을 캔버스 분기의 마지막 날로 둔다. 예: 2026년 1분기 → 2026-03-31. 이때 그 분기의 실적(잠정실적은 보통 분기 종료 한 달 남짓 뒤, SKT 1분기 분기보고서는 2026-05-15)은 아직 없다. Jupeter 학습 데이터의 상당 부분은 잠정실적 직후 리포트(`EARN_REVIEW`)라 조건이 어긋난다(Jupeter-v0 기준 54%, PR #235).

| 후보 | 기준 시점 | 장점 | 단점 |
|---|---|---|---|
| **(가) C2 유지 + 실적 전망 모드** (제안) | 분기 말일. `lever.mode = EARN_PREVIEW`, `prelim` 없음 | 계약·화면·평가 기준이 그대로다. 잠정실적 수집기가 없는 지금은 (나)로 바꿔도 넣을 값이 없다 | 학습 데이터의 다수(실적 리뷰)와 다른 조건이다. `EARN_PREVIEW` 학습 비중과 그 모드의 정확도를 모델 담당에게 확인해야 한다 |
| (나) 그 분기 잠정실적 공시일 | 예: 4월 말 ~ 5월 초 | 학습 조건(`EARN_REVIEW`)과 맞는다. 잠정실적을 근거로 쓸 수 있다 | 잠정실적 수집이 먼저 필요하다. 회사마다 기준 시점이 달라진다. 평가 기준(이후 자료)이 한 달 밀리고 화면 데모와 달라진다 |
| (다) 그 분기 분기보고서 공시일 | 예: 2026-05-15(SKT) | 그 분기 확정 실적이 DuckDB에 들어온다 | 애널리스트 리포트 대부분이 이미 나온 뒤라 "질문 예측"의 의미가 약해진다 |

- 제안은 (가)다. 잠정실적 수집기가 생기고 평가에서 (가)의 정확도가 낮게 나오면 (나)를 다시 본다. 기준 시점은 research 한 곳에서 계산하므로(A12) 바꿀 때도 한 곳만 고친다.
- (가)에서 `as_of_date` = 2026-03-31이면 재무 격자의 마지막 분기는 2025년 4분기다(SKT 사업보고서 공시일 2026-03-18). 1분기 분기보고서(2026-05-15)는 들어가지 않는다.
- Jupeter-v1.1 코드는 넣은 주가를 모두 쓴다(README 2.5). 기준일 당일 종가를 뺄지는 입력을 만드는 쪽(①)이 정한다. 같은 날 발행된 조각은 경과일 0으로 들어간다(README 3장).

### 4.3 재무 격자 확인 (로컬 판)

`data/duckdb/finance-local.duckdb`(공시 96건)에서 표준 계정으로 16계정을 찾았다(2026-11-30).

| 계정 | 표준 계정(XBRL concept) |
|---|---|
| `revenue` | `ifrs-full_Revenue` |
| `op_income` | `dart_OperatingIncomeLoss` |
| `pretax_income` | `ifrs-full_ProfitLossBeforeTax` |
| `net_income` | `ifrs-full_ProfitLoss` |
| `cogs` | `ifrs-full_CostOfSales` |
| `sga` | `dart_TotalSellingGeneralAdministrativeExpenses`, `ifrs-full_SellingGeneralAndAdministrativeExpense` |
| `depreciation` | `ifrs-full_DepreciationExpense`, `ifrs-full_DepreciationAndAmortisationExpense`, `ifrs-full_AdjustmentsForDepreciationExpense` |
| `interest_expense` | `ifrs-full_InterestExpense`, `ifrs-full_FinanceCosts` |
| `ocf` | `ifrs-full_CashFlowsFromUsedInOperatingActivities` |
| `capex` | `ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities`, `ifrs-full_PurchaseOfPropertyPlantAndEquipment` |
| `total_assets`, `total_liabilities`, `total_equity`, `cash`, `ppe` | `ifrs-full_Assets`, `_Liabilities`, `_Equity`, `_CashAndCashEquivalents`, `_PropertyPlantAndEquipment` |
| `borrowings` | `ifrs-full_Borrowings`만. 단기·장기 차입금 같은 구성 항목 하나를 전체로 쓰지 않고, 전체 차입금이 없는 분기는 `null` |

- 문맥: 연결(`ConsolidatedAndSeparateFinancialStatementsAxis` = `ConsolidatedMember`)만이고 다른 축이 없는 값. 손익·현금흐름은 누적 기간(연초 ~ 분기 말) 값을 써서 `is_ytd`를 모두 `true`로 둔다. 4분기는 사업보고서의 연간 값이 곧 누적이다. 재무상태표는 분기 말 시점 값이다.
- **SKT(`00159023`)**: 2023년 4분기 ~ 2026년 3분기는 16계정 중 14개가 채워진다. `cogs`, `sga`는 늘 비는데, SKT 손익계산서가 성격별 분류(`D320000`)라 매출원가·판관비 계정이 없기 때문이다. 2021년 4분기 ~ 2023년 3분기는 `depreciation`, `capex`도 빈다. 빈 칸은 `null`로 넣는다(0이 아니라 "없음", README 3장).
- 고유번호 `00159023`이 SKT인 것은 2026년 3분기 연결 매출(4조 4,972.8억 원)이 README 샘플의 잠정실적과 맞는 것으로 확인했다.
- 묶음이 없는 2021 ~ 2023년 상반기 공시(3.5 G1-b)도 수치는 표준 계정으로 들어 있어 재무 격자에는 쓸 수 있다. 표 카드와 달리 재무 격자는 묶음이 필요 없다.
- 다른 회사는 표준 계정 이름이 다를 수 있다(KT는 `capex`, LGU+는 `borrowings`, SKB는 `borrowings`가 위 이름으로 잡히지 않는다). 원문 XML로 적재한 SKB 2021 ~ 2023년은 표준 계정이 없다. 대상 회사가 SKT로 고정이라(G5) MVP에는 영향이 없고, 대상 회사를 늘릴 때 `concept_match`로 대응표를 넓힌다.

### 4.4 문맥 조각(`input_2_chunks`)

| 출처 | `source_type` | 지금 |
|---|---|---|
| 고른 주장의 문서 근거 중 IR | `IR`(문장), `IR_TABLE`(표의 행 + 셀 값) | 자료 준비·Chroma 적재 전이라 없음(#134, #144) |
| 뉴스 | `NEWS`(제목) | 수집기 없음 |
| 이전 애널리스트 리포트 문장 | `REPORT_OTHER`(증권사를 모르므로 `REPORT_SAME_BROKER`는 쓰지 않음) | 목록만 수집, 문장 없음 |
| 업로드한 사내 자료 | 넣지 않음 | Jupeter 학습에 없던 종류다. 질문 LLM(④)에만 근거로 준다(외부 LLM 전송 범위는 `docs/planning/external-llm.md`, #290) |
| 공시 표 근거 줄 | 넣지 않음 | 재무 격자에 이미 들어 있다 |

- 조각은 문장 하나다(README 2.3). 문서 근거를 문장으로 나누는 일은 코드가 한다.
- 조각마다 `chunk_id`를 붙이고 `chunkMap`에 근거 ID(`doc:{documentVersionId}`)와 발행일을 남긴다. 결과에는 근거 ID만 나간다(A1).
- 지금 공급원으로는 조각이 0개일 수 있다. 그래도 Jupeter는 돈다(README: 생략하면 문맥 없이 예측). 학습 때도 문맥의 기여는 작았다(README 7장).

### 4.5 지금 입력으로 돌렸을 때

지금 공급원만으로 만들 수 있는 입력은 재무 격자, 설정값, 기준 시점, `lever`뿐이다. 주가·직전 리포트·잠정실적이 모두 빠진다. README 7장의 실험(주가·직전 리포트를 빼면 KEEP 0.91 → 0.68, 비매수 확률 0.00 → 0.43)을 보면 **이 상태의 신호는 믿기 어렵다.** 그래서 질문 단계는 다음과 같이 다룬다.

- 신호 요약(2.3)의 `warnings`에 빠진 입력을 모두 싣고, LLM이 신호를 단정하는 이유로 쓰지 않게 한다.
- `meta.signals`에 빠진 입력 목록을 남겨 평가 때 구분한다.
- 주가와 리포트 수집(5.3)이 Jupeter 활용의 선행 조건이다.

## 5. 계약 대조와 후속 작업

### 5.1 계약 2.14와 다른 점

| # | 계약 2.14 | 이 설계 | 바꿀 곳 | 담당 |
|---|---|---|---|---|
| K1 | C1: "화면 진행 바(검토 → 질문)는 research가 두 작업을 이어 보여 준다" | 두 작업은 따로 시작한다. 질문은 `질문하기` 버튼(#250, A9) | C1 문구 | backend |
| K2 | `PREDICTION` 요청의 `review`는 "분석 결과 그대로" | research가 고른 `review`(A10). agent는 `claims`와 근거만 쓰고 `note`·`overall`은 쓰지 않는다 | 요청 설명 | backend |
| K3 | `AllowedDocument`는 `documentVersionId`, `role`, `company`, `publishedDate` | `documentId`가 더 필요하다(3.4 G2) | job-shell `AllowedDocument`, research 요청 | backend |
| K4 | 결과는 `schemaVersion`과 `review` 또는 `questions`·`assumptions` | `meta`를 더한다(2.5) | 결과 모양, research 저장 | backend + ai |
| K5 | 표 셀 근거 ID `[{tableId}#r{행}c{열}]`의 `tableId`가 정의되지 않음 | `{rcept_no}:{묶음 키}`, 행·열 번호 규칙(3.5) | C10 설명, 화면 명세 4.2 | ai + frontend + backend |
| K6 | 대시보드 근거 `dash:`를 허용 | 검토 Agent는 프리셋 9종 대시보드 카드를 펼쳐 `dash:` 근거를 만든다(#454, agent-analysis.md 6장 ①). 질문 생성은 만들지 않는다 | 없음(계약은 허용만 함) | — |
| K7 | `PREDICTION` 요청에 사용자 입력 없음 | 기획서는 "질문 기준 설정"을 입력으로 둔다(2.6 G7) | 요청에 `userInput` 추가 여부 | backend |
| K8 | C2: 기준 시점 = 캔버스 분기 말일 | 유지 제안. 다만 Jupeter 조건 때문에 다시 볼 수 있다(4.2) | 없음(제안이 유지) | backend + ai |

### 5.2 "ai에 확인받을 것"에 대한 답

| # | 질문(계약 2.14) | 답 |
|---|---|---|
| 1 | 결과 모양(`review`, `questions`, `assumptions`)을 파이프라인이 만들 수 있는가 | **만들 수 있다**(2.2, 2.3). 조건: 표 근거 ID 규칙이 정해져야 한다(K5). 결과에 `meta`를 더하자고 제안한다(K4). 대시보드 카드는 MVP에서 근거로 쓰지 않는다(K6) |
| 2 | 요청에 빠진 입력이 있는가 | `AllowedDocument.documentId`(K3). 질문 기준 입력은 선택(K7). 대상 회사·가정 대상 계정·개념 사전은 agent 설정이라 요청에 필요 없다(G5, G6). 뉴스는 수집기가 없어 요청에 실을 것이 없다 |
| 3 | retrieval이 허용 문서 안에서만, `dataVersion` 판으로, 공시일 ≤ `asOfDate`인 수치만 읽을 수 있는가 | **설계상 가능하다.** 공시일은 `filing.rcept_date`로 거른다(4.3에서 확인). 지금 retrieval은 조회가 501이고 요청에 `dataVersion`이 없어 구현이 필요하다(5.3) |
| 4 | 근거·가정마다 발행일을 붙여 돌려줄 수 있는가 | **가능하다.** 근거 줄에 공시일·발행일이 있고 코드가 붙인다(F2). LLM은 발행일을 쓰지 않는다 |

`docs/backend/analysis.md`의 ai 확인 항목에 대한 답:

- A1 "최종 결과의 근거 ID에 모델 내부 `chunk_id`가 나오지 않는가": 나오지 않는다. 질문 단계 ⑤에서 근거 ID로 바꾸고, LLM에도 `chunk_id`를 주지 않는다(2.3).
- A10 "정리 글이 빠진 `review`를 받아도 되는가": 된다. 질문 단계는 `claims[]`와 그 근거만 쓴다.

### 5.3 후속 작업 (이슈 초안 목록)

등록은 요청할 때만 한다. 순서는 선행 관계 순이다.

| 순서 | 영역 | 작업 | 근거 |
|---|---|---|---|
| 1 | ai(ingestion-worker) + frontend + backend | 표 근거 ID 규칙 확정: `tableId` 묶음 키, 행 순서(원본 층 또는 순서 고정 규칙), 칸 키(`context_dim`) | 3.5 G1-a·c, K5 |
| 2 | ai(ingestion-worker) | 3사 2021 ~ 2023년 상반기 정기공시를 원문 XML로 적재(#248과 범위 확인) | G1-b |
| 3 | ai(retrieval) | 표 원본 조회, 재무 수치 조회(`dataVersion`·`asOfDate`), 문서 검색 구현. 화면의 공시 표 조회와 같은 함수 | F1, G4, 5.2-3 |
| 4 | backend | `AllowedDocument.documentId` 추가, 계약 C1·`review` 문구 수정, 결과 `meta` 저장 | K1~K4 |
| 5 | ai(agent) | `ANALYSIS` 파이프라인: 펼치기·계산·LLM 2회·확인, 등록 함수, 이미지 | 1.2, 2.2, 3장 |
| 6 | ai(agent) | `PREDICTION` 파이프라인: Jupeter 입력 조립, 신호 요약, 가정, 질문 LLM, 설정(대상 회사·가정 계정) | 1.3, 2.3, 4장 |
| 7 | ai(ingestion-worker) | 주가 수집(종목·KOSPI 일별 종가, 외국인 보유 비중) | 4.1, 4.5 |
| 8 | ai(ingestion-worker) | 애널리스트 리포트 목표가·투자의견·문장 수집(직전 리포트, 리포트 조각, 평가 정답) | 4.1, 4.4 |
| 9 | ai(ingestion-worker) | 잠정실적 공시 수집. C2를 (나)로 바꿀 때 선행 | 4.2 |
| 10 | ai | LLM 공급자·모델 선정 | 2.4 |
| — | ai + backend | 대시보드 패널 계산 위치(MVP 밖) | G3, K6 |
| — | backend + ai | C2 재검토(평가 결과를 본 뒤) | 4.2, K8 |

- 7·8번은 Jupeter 신호를 믿을 수 있게 하는 선행 조건이다(4.5). 8번은 평가(#219)의 정답 자료이기도 하다.
- 이미 있는 이슈와 겹치는 것: 문서 조각 적재 #144, 업로드 자료 준비 #134, 질문 생성 #66, 호출 계약 #216, research API #218·#219.
