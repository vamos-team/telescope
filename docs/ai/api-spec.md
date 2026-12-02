# 분석·질문 AI API 명세 (초안)

> 이슈 #251. 설계와 결정 이유는 [agent-pipeline.md](agent-pipeline.md)에 있고, 이 문서는 호출 모양만 적는다.
>
> - 공통 규약(인증, 작업 상태 값, 오류 구분, 타임아웃)은 `docs/backend/ai-contract.md` 2.2 ~ 2.5, 2.10을 따른다.
> - 작업 요청 모양은 job-shell(`libs/job-shell/job_shell/jobs/router.py`)에 코드로 고정돼 있다(backend 담당, 계약 2.14). 이 문서는 그 요청을 옮겨 적고, ai가 돌려주는 **결과**와 **retrieval 조회 API**를 정한다.
> - 표시: **[현재]** 코드에 있음, **[제안]** 이 설계의 제안(합의 전), **[미정]** 정하지 않음.

## 1. 공통

| 항목 | 규칙 |
|---|---|
| 인증 | 모든 경로(`/health` 제외)에 `X-Internal-Api-Key` 헤더. 없거나 틀리면 `401` [현재] |
| 응답 포장 | 평평한 JSON. backend의 `ApiResponse`(`data`/`error`) 포장을 쓰지 않는다(계약 2.4) [현재] |
| 필드 이름 | agent(job-shell)는 camelCase [현재]. retrieval은 snake_case [현재]. 섞지 않고 서비스마다 지금 규칙을 따른다 |
| 날짜 | `yyyy-MM-dd` |
| 금액 | retrieval은 원 단위 원본값과 `unit`을 그대로 준다. agent 결과의 값은 코드가 바꾼 단위(`unit`, 기본 십억원)로 준다. 단위 변환은 코드가 한다(루트 `AGENTS.md` 4장) |
| 기준 시점 | `asOfDate`(`as_of_date`)보다 늦게 공시·발행된 자료는 어떤 응답에도 넣지 않는다. 걸러서 비어도 다른 범위로 되돌리지 않는다 |

### 1.1 근거 ID

결과의 `cite`는 아래 넷 중 하나다. research가 저장할 때 C6·C10으로 확인한다.

| 종류 | 형식 | 예 | 상태 |
|---|---|---|---|
| 공시 표 셀 | `[{tableId}#r{행}c{열}]` | `[20260318000532:D320000#r5c1]` | 형식 [현재], `tableId` 정의 [제안](agent-pipeline.md 3.5) |
| 문서 | `[doc:{documentVersionId}]` | `[doc:41]` | [현재] |
| 문서 수치 | `[doc:{documentVersionId}#f{번호}]` | `[doc:41#f2]` | [현재] |
| 대시보드 값 | `[dash:{panelId}#{행 이름}@{열}]` | — | 계약은 허용. agent는 MVP에서 만들지 않는다 [제안] |

- `tableId` = `{접수번호}:{묶음 키}`. 행 번호는 그 표 안에서 표시 순서로, 열 번호는 기간(끝 날짜, 시작 날짜) 순으로 0부터 매긴다 [제안].
- 모델 내부 조각 ID(`chunk_id`, 예: `c_01`)는 어떤 응답에도 나오지 않는다(A1).

## 2. agent (job-shell 경유)

| 호출 | 메서드·경로 | 성공 | 상태 |
|---|---|---|---|
| 검토 시작 | `POST /internal/v1/jobs/analysis` | `202 { "jobId" }` | 경로·요청 [현재], 파이프라인 없음(`501`) |
| 질문 시작 | `POST /internal/v1/jobs/prediction` | `202 { "jobId" }` | 경로·요청 [현재], 파이프라인 없음(`501`) |
| 상태 조회 | `GET /internal/v1/jobs/{jobId}` | `200 { "jobId", "status", "result", "errorMessage" }` | [현재] |

### 2.1 `POST /internal/v1/jobs/analysis` [현재]

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `analysisRunId` | string | ✓ | 멱등 키. 같은 값으로 다시 오면 처음 작업의 `jobId`를 돌려준다(C8) |
| `asOfDate` | date | ✓ | 기준 시점. 파이프라인은 `JobContext`로만 받는다 |
| `userInput` | string \| null | | 이번 실행의 검토 기준(C3) |
| `dataVersion` | `{ id, duckdbPath }` \| null | | 활성 재무 데이터 판. 없으면 `null`(C4) |
| `allowedDocuments[]` | `{ documentVersionId, role, company?, publishedDate }` | | 0개 허용(C5). `role`은 `BUDGET` \| `EVIDENCE` |
| `canvas` | `{ canvasId, lastSeq, quarter, cards[], links[] }` | ✓ | canvas 스냅샷 그대로(`docs/backend/api-spec.md` 4.1) |

[제안] `allowedDocuments[]`에 `documentId`(문서 번호)를 더한다. 문서 카드(`docId`)와 허용 문서를 잇는 데 필요하다(agent-pipeline.md 3.4 G2, 5.1 K3).

**거절**

| HTTP | 상황 |
|---|---|
| `401` | 내부 키 없음·틀림 |
| `422` | 필수 필드 없음, 형식 틀림, 기준 시점 이후 발행 문서, 예산서 둘 이상, 같은 문서 중복 |
| `501` | 이 작업 종류에 파이프라인이 붙지 않음(실제 모드) |

### 2.2 `POST /internal/v1/jobs/prediction` [현재]

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `predictionRunId` | string | ✓ | 멱등 키(C8) |
| `analysisRunId` | string | ✓ | 어느 검토에서 왔는지 |
| `asOfDate` | date | ✓ | 검토와 같은 값 |
| `dataVersion` | `{ id, duckdbPath }` \| null | | 검토와 같은 판 |
| `allowedDocuments[]` | 2.1과 같음 | | 검토와 같은 목록 |
| `review` | object | ✓ | research가 고른 검토 결과(A10). agent는 `claims[]`와 그 `evidence[]`, `insights[].facts[]`를 쓴다. 근거마다 `publishedDate`가 있어야 인용할 수 있다(prediction-agent.md 3.8) |

- [제안] `userInput`(질문 기준, string \| null)을 더할지 정한다(agent-pipeline.md 2.6 G7).
- 대상 회사는 요청에 없다. agent 설정으로 고정한다(G5, 기본 SKT).
- 거절은 2.1과 같다.

### 2.3 `GET /internal/v1/jobs/{jobId}` [현재]

| 필드 | 타입 | 설명 |
|---|---|---|
| `jobId` | string | |
| `status` | `QUEUED` \| `RUNNING` \| `SUCCEEDED` \| `FAILED` | 계약 2.2 |
| `result` | object \| null | `SUCCEEDED`일 때만. 2.4, 2.5 |
| `errorMessage` | string \| null | `FAILED`일 때만. 2.7 |

| HTTP | 상황 |
|---|---|
| `404` | 모르는 `jobId`일 때만(계약 2.5) |

### 2.4 검토 결과 (`ANALYSIS`의 `result`)

| 필드 | 타입 | 설명 | 상태 |
|---|---|---|---|
| `schemaVersion` | number | 지금 `1` | [현재] 계약 |
| `review.overall` | `{ verdict, text }` | 전체 판정(`충분` \| `보통` \| `부족`)과 총평 | [현재] 계약 |
| `review.memos[]` | `{ key, kind, text, where, cardId?, linkId?, author? }` | 메모 문장별 분류. `kind`: `지시` \| `근거` \| `의견`. `where`는 화면에 보일 위치 문장(`메모 카드`, `카드 메모 · {카드 제목}`, `선 메모 · {연결}`). `author`는 사용자 ID | [현재] 화면 명세 7.2 |
| `review.claims[]` | `{ id, text, from, source, cardId?, tags[], company?, verdict, need?, evidence[] }` | 주장과 판정. 근거를 모두 잃은 주장은 `부족` | [현재] 계약 |
| `review.claims[].evidence[]` | `{ cite, label, source, publishedDate, fit, ok }` | 최대 4개. `label`·`source`·`publishedDate`는 코드가 근거 줄에서 붙인다 | [현재] 계약 |
| `review.findings[]` | `{ cardId, level, text, ref? }` | 캔버스 지적. `level`: `bad` \| `warn` | [현재] 계약 |
| `review.insights[]` | `{ id, title, facts[], ai }` | `facts[]`: `{ text, cite, publishedDate }` 모두 필수(2026-12-01, prediction-agent.md 3.8). 숫자와 cite·발행일은 코드가 붙인다. 여러 값을 합친 계산은 같은 표면 비교 열 셀, 다른 공시를 섞으면 발행일이 가장 늦은 근거를 cite로 단다. `ai`는 해석 글(숫자 검사에 걸리면 빈 문자열) | [목표] 계약. agent 검토 파이프라인은 아직 없다. 프론트 로컬 목업(`services/frontend/src/local/ai.ts`)은 `publishedDate`를 붙이지 않고 비교·연간 인사이트의 `cite`도 빠진다. 이런 사실은 질문 단계에서 인용할 수 없다(prediction-agent.md 3.8) |
| `review.note` | string | 정리 글(Markdown, 근거 ID 포함) | [현재] 계약 |
| `meta` | object | 2.6 | [제안] |

```json
{
  "schemaVersion": 1,
  "review": {
    "overall": { "verdict": "보통", "text": "…" },
    "memos": [ { "key": "m3.1", "kind": "의견", "text": "…", "where": "메모 카드", "cardId": "a12…", "author": 7 } ],
    "claims": [ { "id": "c1", "text": "…", "from": "사용자 주장", "source": "사용자 주장", "cardId": "a12…",
                  "tags": ["da"], "company": "SKT", "verdict": "보통", "need": "…",
                  "evidence": [ { "cite": "[20260318000532:D320000#r5c1]", "label": "SKT 감가상각비 …십억원", "source": "공시",
                                  "publishedDate": "2026-03-18", "fit": "같은 계정의 공시 값, 직접 근거", "ok": true } ] } ],
    "findings": [ { "cardId": "a12…", "level": "warn", "text": "…", "ref": "c1" } ],
    "insights": [ { "id": "moves", "title": "크게 움직인 계정",
                    "facts": [ { "text": "…", "cite": "[20260318000532:D320000#r5c1]", "publishedDate": "2026-03-18" } ], "ai": "…" } ],
    "note": "…"
  },
  "meta": { "…": "2.6" }
}
```

### 2.5 질문 결과 (`PREDICTION`의 `result`)

| 필드 | 타입 | 설명 | 상태 |
|---|---|---|---|
| `schemaVersion` | number | 지금 `1` | [현재] 계약 |
| `report` | `{ title, summary, sections[] }` | 애널리스트 리포트 본문. `title`은 공백 포함 28자 이내. `sections[]`: `{ heading, body, cite[] }`. 숫자와 `cite`는 질문과 같은 규칙으로 확인(어긴 제목·요지는 빈 문자열, 어긴 절은 제외) | [제안] 정식 필드. job-shell 반환 확인(`results.py`)은 아직 이 키를 보지 않는다 |
| `questions[]` | `{ topic, tags[], q, why, level, cite[] }` | `level`: `높음` \| `보통`, `높음`이 먼저. `cite`는 검토 결과의 cite(주장 근거·사실)와 허용 문서 `doc:{id}`만(prediction-agent.md 3.8). research는 발행일을 이 둘에서 찾아 C9를 확인한다(제안) | [현재] 계약 |
| `assumptions[]` | `{ tag, name, value, cite, period, publishedDate }` | 대상 회사 기준 분기 공시 원본값. LLM을 거치지 않는다. 사용자 수정값은 쓰지 않는다 | [현재] 계약 |
| `meta` | object | 2.6. `signals` 포함 | [제안] |

```json
{
  "schemaVersion": 1,
  "report": {
    "title": "수수료 부담 속 AI 투자 검증",
    "summary": "…",
    "sections": [ { "heading": "AI DC 감가상각 부담", "body": "…", "cite": ["[20260318000532:D320000#r5c1]", "[doc:41]"] } ]
  },
  "questions": [ { "topic": "AI DC 수익성", "tags": ["da", "capex"], "q": "…", "why": "…", "level": "높음",
                   "cite": ["[20260318000532:D320000#r5c1]", "[doc:41]"] } ],
  "assumptions": [ { "tag": "da", "name": "감가상각비", "value": 0, "cite": "[20260318000532:D320000#r5c1]",
                     "period": "2025Q4", "publishedDate": "2026-03-18" } ],
  "meta": { "…": "2.6" }
}
```

예시의 숫자와 문장은 모양을 보이려는 것이다.

### 2.6 `meta` [제안]

| 필드 | 타입 | 작업 | 설명 |
|---|---|---|---|
| `skippedCards[]` | `{ cardId, reason }` | 검토 | 펼치지 못한 카드. `reason`: `DASH_NOT_SUPPORTED`, `DOC_NOT_ALLOWED`, `AFTER_AS_OF`, `SOURCE_MISSING`, `NO_DATA_VERSION` |
| `droppedCites` | number | 둘 다 | agent가 뺀 근거 수(근거 후보에 없는 cite). research가 뺀 수와 따로 남긴다 |
| `blankedTexts[]` | string | 둘 다 | 숫자 검사로 비운 글의 위치(예: `insights.moves.ai`) |
| `dataVersionId` | number \| null | 둘 다 | 실제로 읽은 판 |
| `warnings[]` | string | 둘 다 | 사용자에게 보여도 되는 문장(예: "재무 데이터 판이 없어 공시 표 카드를 펼치지 않았습니다.") |
| `signals` | object | 질문 | 신호 보고서(prediction-agent.md 3.4): 모델 `backend`·`name`·`revision`, 투자의견·목표가 방향·예상 상승률·서프라이즈·리포트 종류, 상위 근거 유형, 의제, 주목 칸·문장(cite), `missingInputs`(주가·직전 리포트·잠정실적) |

### 2.7 실패 문구 (`errorMessage`) [제안]

`PipelineError`로 내는 사용자용 문구다. 스택트레이스, 내부 경로, 문서 원문, 모델명·프롬프트를 넣지 않는다(계약 2.5).

| 상황 | 문구 |
|---|---|
| 검토: LLM 출력이 두 번 모두 스키마와 맞지 않음 | 분석 결과를 만들지 못했습니다. |
| retrieval 조회 실패(연결·5xx) | 근거 자료를 조회하지 못했습니다. |
| 질문: 기준 시점이 없음 | 기준 시점이 없어 질문을 만들 수 없습니다. [현재] |
| 질문: 기준 시점 이전 재무 수치가 없음 | 기준 시점 이전 재무 수치가 없어 질문을 만들 수 없습니다. [현재] |
| 질문: 예측모델을 받지 못하거나 추론 실패(G8 (a)) | 예측 모델을 실행하지 못했습니다. [현재] |
| 질문: LLM 출력이 두 번 모두 스키마와 맞지 않음 | 질문을 만들지 못했습니다. [현재] |
| 질문: 확인을 거치고 남은 질문이 없음 | 근거가 확인된 질문을 만들지 못했습니다. [현재] |
| 그 밖의 예외 | job-shell의 일반 문구 [현재] |

## 3. retrieval

| 호출 | 메서드·경로 | 상태 |
|---|---|---|
| 상태 | `GET /health` | [현재] |
| 문서 검색 | `POST /mcp/v1/documents/search` | 경로·요청 일부 [현재], 조회 `501` |
| 재무 수치 조회 | `POST /mcp/v1/financial/query` | 경로·요청 일부 [현재], 조회 `501` |
| 표 원본 조회 | `POST /mcp/v1/filings/tables` | [제안] |
| 업로드 자료 결과 | — | [미정] |

공통 [제안]

- `data_version`(`{ id, duckdb_path }`)이 DuckDB를 읽는 모든 호출에 필수다. 없으면 `422`. "가장 최근 판"으로 대신하지 않는다. agent는 요청의 `dataVersion`이 `null`이면 이 호출들을 하지 않는다(C4).
- `duckdb_path`는 운영에서 S3 키다. retrieval이 받아 두고(판마다 한 번) 읽기 전용(`read_only=True`)으로 연다.
- 공시 필터는 `filing.rcept_date ≤ as_of_date`. 정정공시는 `as_of_date` 이전 것 중 마지막만 쓴다.
- 기준 시점은 요청 인자로 받지만, 부르는 쪽(agent)은 `JobContext`의 값만 싣는다. LLM이 이 값을 정하지 않는다.

### 3.1 `POST /mcp/v1/filings/tables` 표 원본 조회 [제안]

화면의 공시 표 조회(`GET /api/v1/filings/tables/{tableId}`, 화면 명세 4.2)와 agent의 카드 펼치기가 같은 함수를 쓴다.

| 요청 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `table_id` | string | ✓ | `{접수번호}:{묶음 키}` |
| `as_of_date` | date | ✓ | |
| `data_version` | object | ✓ | |

| 응답 | 타입 | 설명 |
|---|---|---|
| `table_id`, `rcept_no`, `corp_code`, `rcept_date` | string, date | 표 식별과 공시일 |
| `title`, `basis` | string | 묶음 이름(예: 손익계산서), `consolidated` \| `separate` |
| `cols[]` | `{ c, start_date, end_date }` | 기간 열. `end_date > as_of_date`인 열은 뺀다(번호는 그대로 둔다) |
| `rows[]` | `{ r, label, concept, std_concept, depth, values[] }` | `values[c]`는 원 단위 숫자 또는 `null`. 같은 칸에 값이 둘이면 `null` |
| `unit` | string | 원본 단위(예: `KRW`) |
| `warnings[]` | string | 비운 칸 등 |

| HTTP | 상황 |
|---|---|
| `404` | 없는 표, 또는 `rcept_date > as_of_date`(기준 시점 이후 공시는 없는 것으로 본다) |
| `422` | `data_version` 없음, 형식 틀림 |

### 3.2 `POST /mcp/v1/financial/query` 재무 수치 조회

[현재] 요청은 `{ as_of_date, company }`, 응답은 `{ rows }`이고 조회는 `501`이다. [제안] Jupeter 재무 격자(agent-pipeline.md 4.3)를 만들 수 있게 아래로 바꾼다.

| 요청 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `corp_code` | string | ✓ | DART 고유번호(지금 `company`를 바꿈) |
| `as_of_date` | date | ✓ | |
| `data_version` | object | ✓ | |
| `accounts[]` | string | ✓ | Jupeter 계정 키(`revenue` … `borrowings`, 16개 중 일부 또는 전부) |
| `basis` | `consolidated` \| `separate` | | 기본 `consolidated` |
| `max_quarters` | number | | 기본 12 |

| 응답 `rows[]` | 타입 | 설명 |
|---|---|---|
| `quarter` | string | `YYYYQn` |
| `period_end` | date | 분기 말 |
| `rcept_no`, `rcept_date` | string, date | 값을 낸 공시 |
| `account` | string | 요청한 계정 키 |
| `value` | number \| null | 원 단위. 손익·현금흐름은 연초부터의 누적, 재무상태표는 분기 말 시점 값. 찾지 못하면 `null` |
| `concept` | string \| null | 실제로 쓴 표준 계정 |

- 계정 키 → 표준 계정 대응표는 retrieval이 가진다(agent-pipeline.md 4.3 표).

### 3.3 `POST /mcp/v1/documents/search` 문서 검색

| 요청 | 타입 | 필수 | 설명 | 상태 |
|---|---|---|---|---|
| `query` | string | ✓ | 주장 문장 등 | [현재] |
| `as_of_date` | date | ✓ | | [현재] |
| `allowed_document_ids[]` | string | ✓ | 문서 버전 번호. 1개 이상 | [현재] |
| `top_k` | number | | 기본 5 | [제안] |

- 허용 문서가 0개면(C5) agent는 이 호출을 하지 않는다. retrieval은 빈 목록을 `422`로 거절한다 [현재].

| 응답 `results[]` [제안] | 타입 | 설명 |
|---|---|---|
| `document_version_id` | string | 근거 ID `doc:{id}`가 된다 |
| `text` | string | 조각 본문 |
| `published_date` | date | 발행일(≤ `as_of_date`) |
| `source` | `IR` \| `AR` \| `뉴스` \| `공시` | 문서 종류 |
| `score` | number | 검색 점수 |

### 3.4 업로드 자료 결과 [미정]

업로드한 사내 자료는 Chroma에 넣지 않는다(기획서 6.3). 자료 준비 결과(#134, 파일 저장소)를 retrieval이 읽을지 agent가 읽을지 정하지 않았다(agent-pipeline.md 1.2 ④).

## 4. 지금 코드에서 바뀌는 것

| 위치 | 변경 | 담당 |
|---|---|---|
| job-shell `AllowedDocument` | `documentId` 추가 | backend |
| job-shell `PredictionJobRequest` | `userInput` 추가 여부 | backend |
| research 결과 저장 | `meta` 저장 | backend |
| `services/retrieval/main.py` | 표 원본 조회 경로 추가, 재무 수치 조회 요청·응답 변경, 문서 검색 `top_k`·응답 모양, 모든 DuckDB 조회에 `data_version` | ai |
| `services/retrieval/stores.py` | DuckDB·Chroma 조회 구현(지금 `501`) | ai |
| `services/agent` | 등록 함수(`register(registry)`)로 `ANALYSIS`·`PREDICTION` 붙이기 | ai |
