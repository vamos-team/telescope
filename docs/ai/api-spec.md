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
| 필드 이름 | agent(job-shell)는 camelCase [현재]. retrieval은 화면용 `/internal/v1`이 camelCase, agent용 `/mcp` 도구가 snake_case [현재](3장 표). 섞지 않고 입구마다 지금 규칙을 따른다 |
| 날짜 | `yyyy-MM-dd` |
| 금액 | retrieval은 원 단위 원본값과 `unit`을 그대로 준다. agent 결과의 값은 코드가 바꾼 단위(`unit`, 기본 십억원)로 준다. 단위 변환은 코드가 한다(루트 `AGENTS.md` 4장) |
| 기준 시점 | `asOfDate`(`as_of_date`)보다 늦게 공시·발행된 자료는 어떤 응답에도 넣지 않는다. 걸러서 비어도 다른 범위로 되돌리지 않는다 |

### 1.1 근거 ID

결과의 `cite`는 아래 넷 중 하나다. research가 저장할 때 C6·C10으로 확인한다.

| 종류 | 형식 | 예 | 상태 |
|---|---|---|---|
| 공시 표 셀 | `[{tableId}#r{행}c{열}]` | `[20260318000532:D320000#r5c1]` | 형식 [현재], `tableId` 정의 [제안](agent-pipeline.md 3.5) |
| 문서(문서 조각·원문 표 포함) | `[doc:{documentVersionId}]` | `[doc:41]` | [현재] |
| 문서 수치 | `[doc:{documentVersionId}#f{번호}]` | `[doc:41#f2]` | [현재] |
| 대시보드 값 | `[dash:{panelId}#{행 이름}@{기간 라벨}]` | `[dash:v2:perf_combo:SKT:y:consolidated:bil#%EB%A7%A4%EC%B6%9C@2025]` | 검토 Agent가 `build_chart` 계열 이름(인코딩)·`labels` 원문으로 만든다 [현재](agent-analysis.md 6장 ①, #454). 질문 생성은 만들지 않는다 |
| 뉴스 기사 | `[news:{articleId}]` | `[news:2226f8ed482eee86]` | [제안](3.9). research C6·C10에 형식 추가 필요 |

- `tableId` = `{접수번호}:{묶음 키}`. 행 번호는 그 표 안에서 표시 순서로, 열 번호는 기간(끝 날짜, 시작 날짜) 순으로 0부터 매긴다 [제안].
- 모델 내부 조각 ID(`chunk_id`, 예: `c_01`)는 어떤 응답에도 나오지 않는다(A1).

## 2. agent (job-shell 경유)

| 호출 | 메서드·경로 | 성공 | 상태 |
|---|---|---|---|
| 검토 시작 | `POST /internal/v1/jobs/analysis` | `202 { "jobId" }` | 경로·요청 [현재], 파이프라인 없음(`501`) |
| 질문 시작 | `POST /internal/v1/jobs/prediction` | `202 { "jobId" }` | 경로·요청 [현재], 파이프라인 없음(`501`) |
| 평가 시작 | `POST /internal/v1/jobs/evaluation` | `202 { "jobId" }` | [제안](2.8). job-shell에 경로가 생기기 전까지 agent는 등록하지 않는다 |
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
| `review` | object | ✓ | research가 고른 검토 결과(A10). agent는 `claims[]`와 그 `evidence[]`, `insights[].facts[]`를 쓴다. 근거마다 `publishedDate`가 있어야 인용할 수 있다(agent-prediction.md 3.8) |

- [제안] `userInput`(질문 기준, string \| null)을 더할지 정한다(agent-pipeline.md 2.6 G7).
- 대상 회사는 요청에 없다. agent 설정으로 고정한다(G5, 기본 SKT).
- 거절은 2.1과 같다.

### 2.3 `GET /internal/v1/jobs/{jobId}` [현재]

| 필드 | 타입 | 설명 |
|---|---|---|
| `jobId` | string | |
| `status` | `QUEUED` \| `RUNNING` \| `SUCCEEDED` \| `FAILED` | 계약 2.2 |
| `result` | object \| null | `SUCCEEDED`일 때만. 2.4, 2.5, 2.9 |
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
| `review.insights[]` | `{ id, title, facts[], ai }` | `facts[]`: `{ text, cite, publishedDate }` 모두 필수(2026-12-01, agent-prediction.md 3.8). 숫자와 cite·발행일은 코드가 붙인다. 여러 값을 합친 계산은 같은 표면 비교 열 셀, 다른 공시를 섞으면 발행일이 가장 늦은 근거를 cite로 단다. `ai`는 해석 글(숫자 검사에 걸리면 빈 문자열) | [목표] 계약. agent 검토 파이프라인은 아직 없다. 프론트 로컬 목업(`services/frontend/src/local/ai.ts`)은 `publishedDate`를 붙이지 않고 비교·연간 인사이트의 `cite`도 빠진다. 이런 사실은 질문 단계에서 인용할 수 없다(agent-prediction.md 3.8) |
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
| `questions[]` | `{ topic, tags[], q, why, level, cite[] }` | `level`: `높음` \| `보통`, `높음`이 먼저. `cite`는 검토 결과의 cite(주장 근거·사실)와 허용 문서 `doc:{id}`만(agent-prediction.md 3.8). research는 발행일을 이 둘에서 찾아 C9를 확인한다(제안) | [현재] 계약 |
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
| `signals` | object | 질문 | 신호 보고서(agent-prediction.md 3.4): 모델 `backend`·`name`·`revision`, 투자의견·목표가 방향·예상 상승률·서프라이즈·리포트 종류, 상위 근거 유형, 의제, 주목 칸·문장(cite), `missingInputs`(주가·직전 리포트·잠정실적) |

### 2.7 실패 문구 (`errorMessage`) [제안]

`PipelineError`로 내는 사용자용 문구다. 스택트레이스, 내부 경로, 문서 원문, 모델명·프롬프트를 넣지 않는다(계약 2.5).

| 상황 | 문구 |
|---|---|
| 검토: LLM 출력이 두 번 모두 스키마와 맞지 않음 | 분석 결과를 만들지 못했습니다. |
| retrieval 조회 실패(연결·5xx, `/mcp` 도구 오류 `INVALID_SCOPE`·`EMBED_MISMATCH` 등), 질문 임베딩 실패 | 근거 자료를 조회하지 못했습니다. [질문은 현재] |
| 질문: 기준 시점이 없음 | 기준 시점이 없어 질문을 만들 수 없습니다. [현재] |
| 질문: 기준 시점 이전 재무 수치가 없음 | 기준 시점 이전 재무 수치가 없어 질문을 만들 수 없습니다. [현재] |
| 질문: 기준 시점 이전 IR·뉴스 문장이 없음(표와 글 입력이 하나씩은 있어야 한다) | 기준 시점 이전 IR·뉴스 문장이 없어 질문을 만들 수 없습니다. [현재] |
| 질문: 예측모델을 받지 못하거나 추론 실패(G8 (a)) | 예측 모델을 실행하지 못했습니다. [현재] |
| 질문: LLM 출력이 두 번 모두 스키마와 맞지 않음 | 질문을 만들지 못했습니다. [현재] |
| 질문: 확인을 거치고 남은 질문이 없음 | 근거가 확인된 질문을 만들지 못했습니다. [현재] |
| 평가: 기준 시점이나 평가 기간이 없거나 맞지 않음 | 평가 기간이 올바르지 않아 평가할 수 없습니다. |
| 평가: 리포트 목록을 열지 못함·시간 초과·항목 0개 읽음 | 애널리스트 리포트를 읽지 못했습니다. |
| 평가: LLM 출력이 두 번 모두 스키마와 맞지 않음 | 평가 결과를 만들지 못했습니다. |
| 그 밖의 예외 | job-shell의 일반 문구 [현재] |

### 2.8 `POST /internal/v1/jobs/evaluation` [제안]

설계와 결정 이유는 [agent-evaluation.md](agent-evaluation.md) 6장. 요약:

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `evaluationRunId` | string | ✓ | 멱등 키(C8) |
| `predictionRunId` | string | ✓ | 평가할 질문 생성 |
| `asOfDate` | date | ✓ | 평가 기준 시점 = `min(window.to, 오늘)`. `JobContext`로만 받는다 |
| `predictionAsOfDate` | date | ✓ | 질문 생성의 기준 시점 |
| `window` | `{ quarter, from, to }` | ✓ | 평가 분기(캔버스 분기 + 1, `YYYYQn`)와 리포트 발행 기간(평가 분기 다음 날부터 한 분기). `predictionAsOfDate < from ≤ asOfDate ≤ to` |
| `dataVersion` | `{ id, duckdbPath, embed? }` \| null | | 평가 시점 활성 판 |
| `prediction` | object | ✓ | 저장된 질문 생성 결과(`questions[]`, `assumptions[]`, `meta`) |
| `review` | object | ✓ | 질문 생성에 넘긴 고른 검토 결과 |

### 2.9 평가 결과 (`EVALUATION`의 `result`) [제안]

모양과 예시는 [agent-evaluation.md](agent-evaluation.md) 5장.

| 필드 | 타입 | 설명 |
|---|---|---|
| `schemaVersion` | number | `1` |
| `target` | `{ quarter, label, company, from, to, asOfDate }` | 평가 분기와 기간 |
| `issueBasis` | `report` \| `self` \| null | 쟁점 대조를 무엇으로 했는지. 리포트가 없고 자체 평가도 없으면 `null` |
| `summary` | string | 총평 |
| `reports[]` | `{ id, nid, cite, broker, publishedDate, title, url, targetPrice, opinion, excerpt, hasPdf }` | 읽은 애널리스트 리포트. 근거 ID `[report:{nid}]` |
| `issues[]` | `{ id, title, reports[], cites[] }` | 쟁점 |
| `matches[]` | `{ questionId, question, issueId, verdict, reason }` | 질문별 판정. `verdict`: `hit` \| `off` |
| `missed[]` | `{ issueId, kind, claims[], reason }` | 놓친 쟁점. `kind`: `no_evidence` \| `not_asked` |
| `checks[]` | `{ assumptionId, tag, name, period, value, actualPeriod, actual, unit, diff, ok, cite, cites, assumptionCite, actualCite, actualCites }` | 가정 대조(3개월 값, 십억원, `\|diff\| ≤ 5`면 `ok`) |
| `precision`, `recall` | number \| null | % |
| `meta` | `{ warnings[], blankedTexts[], droppedIds, reportsRead, pdfRead, dataVersionId }` | |

### 2.10 근거 ID 추가 [제안]

| 종류 | 형식 | 예 |
|---|---|---|
| 애널리스트 리포트 | `[report:{nid}]` | `[report:95120]` |

평가 결과에만 나온다. research C6·C10이 `result.reports[]`에 있는 것만, 발행일이 평가 기간 안인 것만 받는다(agent-evaluation.md 7.3).

## 3. retrieval

retrieval에는 입구가 둘 있다. 같은 앱, 같은 조회 코드(`services/retrieval/stores/`)를 쓰고, 부르는 쪽과 범위를 싣는 곳이 다르다.

| | 화면용 `/internal/v1` | agent용 `/mcp` |
|---|---|---|
| 부르는 쪽 | backend(research) | agent 코드 |
| 호출 방식 | 일반 HTTP. 경로마다 JSON 본문 | MCP(streamable HTTP, stateless). 도구 이름과 인자로 호출 |
| 범위(기준 시점·데이터 판·허용 문서) | 요청 본문 | 연결 헤더 `X-Scope-*`. 도구 인자에는 없다 |
| 응답 필드 | camelCase(`docs/frontend/api-spec.md` 4.1·4.2·4.4) | snake_case(이 장) |

| 호출 | 상태 |
|---|---|
| `GET /health` | [현재] |
| 화면용 `/internal/v1/*` | [현재]. `docs/frontend/api-spec.md`를 따른다 |
| agent용 `/mcp` 도구 6개 | [현재] |

- 옛 `/mcp/v1/*` 경로는 없앴다.
- 동시에 처리하는 MCP 요청 수에 상한(`MCP_MAX_CONCURRENCY`, 기본 8)을 둬서 agent 요청이 몰려도 화면용 입구가 밀리지 않게 한다.

### 3.1 연결과 범위 헤더 [현재]

agent는 작업마다 아래 헤더를 붙인 MCP 클라이언트를 만든다. 값은 backend가 작업 요청에 실어 준 것만 쓰고, LLM이 정하지 않는다.

| 헤더 | 필수 | 설명 |
|---|---|---|
| `X-Internal-Api-Key` | ✓ | 틀리면 `401` |
| `X-Scope-Job-Id` | ✓ | 작업 ID. 기록용 |
| `X-Scope-As-Of-Date` | ✓ | `yyyy-MM-dd`. 이 날짜 뒤에 공시·발행된 자료는 어떤 도구에서도 나오지 않는다 |
| `X-Scope-Data-Version-Id`, `X-Scope-Duckdb-Path` | 함께 | 데이터 판 `{id, duckdbPath}`. 판이 없는 작업은 둘 다 빼고, DuckDB를 읽는 도구(`get_filing_table`, `query_financials`, `get_document_table`, `build_chart`)를 부르지 않는다(C4) |
| `X-Scope-Allowed-Document-Ids` | 문서 도구에 ✓ | 허용 문서 버전 번호(`document_version.id`)를 쉼표로. 빈 값은 허용 문서 0개 |
| `X-Scope-Allowed-Document-Keys` | 공용 문서가 있으면 ✓ | 공용 문서(공시 원문·IR 자료)만 `번호=doc_version`을 쉼표로. 번호는 허용 목록 안에 있어야 한다 |
| `X-Scope-Embed` | `search_documents`에 ✓ | 판의 임베딩 모델 `모델@커밋` |

- 헤더가 없거나 형식이 틀리면 `INVALID_SCOPE`다. 다른 범위(최신 판, 전체 문서)로 대신 찾지 않는다.
- `doc_version` = `{문서 키}@{내용 지문 12자}`. 적재가 만들고 바뀌지 않는다. 내용이 바뀌면 새 버전이 생긴다.
  판 하나에 어떤 버전이 들어가는지는 backend(PostgreSQL)가 관리하고, backend가 `발행일 ≤ 기준 시점 < validTo`로 고른다.
  예: `88=dart:20260318000532@3f9a1c2b7d4e`.
- 올린 자료(사내 예산서·근거 자료)는 `Allowed-Document-Ids`에만 넣고 `Allowed-Document-Keys`에는 넣지 않는다.

### 3.2 도구 [현재]

| 도구 | 하는 일 | 읽는 곳 |
|---|---|---|
| `get_filing_table` | 공시 재무제표 표 하나를 행·열 그대로 | 판 DuckDB |
| `query_financials` | 회사 하나의 계정 × 최근 분기 값 | 판 DuckDB |
| `search_documents` | 허용 공용 문서에서 질의 벡터와 가까운 조각 | Chroma |
| `search_documents_batch` | `search_documents`를 질의 여러 개에 대해 한 번에(3.5) | Chroma |
| `get_document_table` | 공용 문서 안의 원문 표 하나 | 판 DuckDB `doc` 스키마 |
| `read_uploaded_document` | 올린 자료의 준비 결과(요약·숫자·태그) | 파일 저장소 |
| `build_chart` | 회사 재무 차트 스펙(ChartSpec v1). 인자·응답은 [visualization.md](visualization.md) 3·5장 | 판 DuckDB |

- 모든 도구는 읽기 전용(`readOnlyHint`)이다.
- 오류는 MCP 도구 오류이고 본문은 화면용과 같은 `{ "code", "message", ... }` JSON이다(3.8).

### 3.3 `get_filing_table` 공시 표

| 인자 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `table_id` | string | ✓ | `{접수번호}:{묶음 코드}`, 예 `20260318000532:D320000` |
| `max_rows` | number | | 1 ~ 500. 앞에서부터 이만큼만. 비우면 전부 |

| 응답 | 타입 | 설명 |
|---|---|---|
| `table_id`, `rcept_no`, `corp_code`, `company`, `rcept_date`, `report_code`, `period` | string | 표 식별과 공시일 |
| `title`, `basis`, `unit` | string | 묶음 이름, `consolidated` \| `separate`, 원본 단위 |
| `cols[]` | `{ c, name, period_type, start_date, end_date }` | 기간 열. `period_type`은 `duration` \| `instant` |
| `rows[]` | `{ r, label, concept, std_concept, depth, path, values[] }` | `values[c]`는 원 단위 숫자 또는 `null` |
| `total_rows`, `truncated` | number, boolean | `max_rows`로 잘렸는지 |
| `cite_format` | string | `[{table_id}#r{r}c{c}]` |

- 기준 시점 뒤 공시이거나 없는 표는 `TABLE_NOT_FOUND`. 정정공시로 빠진 표는 `TABLE_GONE`이고 본문 `supersededBy`에 새 표 ID가 온다.

### 3.4 `query_financials` 재무 수치

| 인자 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `corp_code` | string | ✓ | DART 고유번호 또는 회사 이름 |
| `accounts[]` | string | | 계정 키(`revenue` … `borrowings`, 21개). 비우면 전부 |
| `basis` | `consolidated` \| `separate` | | 기본 `consolidated` |
| `max_quarters` | number | | 1 ~ 40, 기본 12. 기준 시점까지의 최근 분기 |
| `cumulative` | boolean | | 기본 `true`(손익·현금흐름은 연초부터 누적). `false`면 그 분기 3개월 값 |
| `compact` | boolean | | `true`면 행마다 `quarter`·`account`·`value`·`cite`만 |

| 응답 | 타입 | 설명 |
|---|---|---|
| `corp_code`, `company`, `basis`, `unit`, `as_of_date`, `data_version_id` | | |
| `quarters[]` | string | `YYYYQn` |
| `rows[]` | 아래 | 분기 × 계정 |

| `rows[]` | 타입 | 설명 |
|---|---|---|
| `quarter`, `account` | string | |
| `value` | number \| null | 원 단위. 찾지 못하면 `null` |
| `cite` | string \| null | 공시 표 셀 근거 ID |
| `period_end`, `period_type` | date, `ytd` \| `quarter` \| `instant` | |
| `concept`, `rcept_no`, `rcept_date` | string | 실제로 쓴 계정과 값을 낸 공시 |
| `derived` | `{ op, inputs[] }` \| null | 3개월 값을 따로 싣지 않은 분기(현금흐름표 2·3분기, 4분기)의 계산 값. `이번 분기 누적 − 직전 분기 누적`이고 `inputs`에 각 값의 cite. `role`은 이번 누적(`ytd_q2`·`ytd_q3`, 4분기는 `annual`)과 직전 누적(`ytd_q1`·`ytd_q2`·`ytd_q3`) |

- 계정 키 → 표준 계정 대응표는 retrieval이 가진다(`stores/duckdb/grid.py`, agent-pipeline.md 4.3).
- 모르는 회사·계정 키는 `INVALID_QUERY`다. 계정 키가 틀리면 본문 `accounts`에 쓸 수 있는 키가 나온다.

### 3.5 `search_documents` 문서 검색

벡터 검색이다. 질의 벡터(`query_embedding`)를 받는 도구라, agent 코드가 질의를 `X-Scope-Embed`의 모델로 임베딩해 넘긴다. 그래서 LLM이 아니라 agent 코드가 부른다. retrieval 이미지에는 임베딩 모델을 두지 않고, retrieval이 직접 임베딩할 때는 모델 서빙을 부른다(화면 문서 검색 #592, 공시 표 검색의 뜻 일치 #1006).

| 인자 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `query_embedding` | number[] | ✓ | 질의 벡터 |
| `top_k` | number | | 1 ~ 50, 기본 8 |
| `corp_code` | string | | 회사로 좁힐 때 |
| `period` | string | | 기간으로 좁힐 때. `2025Q3`, 연도 `2025`(그 해의 가장 최근 분기), 분기 `Q3`(가장 최근의 3분기) |

- 찾는 범위: `Allowed-Document-Keys`의 `doc_version` ∩ 발행일 ≤ 기준 시점 ∩ 파싱 오류 없는 조각. 같은 문서의 다른 버전은 나오지 않는다.
- 키가 0개면 결과 0건이다(폴백 없음).
- `period`를 주면 위 범위에서 조건에 맞는 가장 최근 분기의 문서만 찾는다. 맞는 문서가 없으면 결과 0건이다(폴백 없음).
- `search_documents_batch`는 `query_embedding` 대신 `query_embeddings`(1 ~ 32개)를 받는다. 범위와 조각 모양은 같고, 응답은 `hits` 대신 질의 순서의 `results`(조각 목록의 목록)다. 하나씩 부른 것과 결과가 같다.

| 응답 | 타입 | 설명 |
|---|---|---|
| `as_of_date` | date | |
| `hits[]` | 아래 | 가까운 순 |
| `missing_documents[]` | `{ document_version_id, doc_version }` | 허용됐지만 저장소에 조각이 없는 버전 |

| `hits[]` | 타입 | 설명 |
|---|---|---|
| `document_version_id`, `doc_version`, `document_key` | string | |
| `company`, `doc_type`, `period` | string \| null | |
| `published_date` | date | ≤ 기준 시점 |
| `unit_id`, `page`, `section` | string, number, string \| null | 조각 위치 |
| `table_ids[]` | string | 조각에 걸린 원문 표. `get_document_table`로 연다 |
| `text` | string | 조각 본문 |
| `score` | number | `1 − 코사인 거리` |
| `cite` | string | `[doc:{document_version_id}]` |

- 허용 버전의 조각이 다른 임베딩 모델로 적재돼 있으면 `EMBED_MISMATCH`. 본문 `embed`(요청 모델)와 `documents[]`(`document_version_id`, `doc_version`, `embed`)가 붙는다.
- 질의 벡터 차원이 적재본과 다르면 `INVALID_QUERY`.

#### 같은 글 묶기 [제안]

정기공시는 분기마다 같은 문단을 되풀이한다(회계정책, 회사 개요, 위험관리 등). 여러 기간의 버전이 허용되면 같은 글이 `top_k`를
채워 다른 근거가 밀려난다. 적재가 조각마다 `text_hash`를 남기므로(`document-loading.md` 5장) retrieval이 이 값으로 묶는다.

- 묶는 범위: 같은 `corp_code`의 같은 `text_hash`. 회사가 다르면 같은 글이라도 따로 둔다.
- 남길 조각: 묶음에서 `published_date`가 가장 늦은 것. 같으면 `score`가 높은 것.
- 개수: 묶은 뒤 `top_k`개를 돌려준다. Chroma에서는 `top_k`보다 넉넉히(예: `top_k × 4`, 최대 200) 받아 묶고 자른다.
  넉넉히 받아도 모자라면 모자란 채로 돌려준다(다시 찾지 않는다).
- 순서: 남긴 조각의 `score` 순.
- `text_hash`가 없거나 빈 조각(메타데이터 갱신 전 판)은 묶지 않고 각자 하나로 본다.
- 응답에 `hits[].also_in[]`(묶여서 빠진 조각의 `{ document_version_id, period, published_date }`)를 더한다. 근거를 보여 줄 때
  "2023Q1부터 같은 문장"처럼 쓸 수 있고, 인용(`cite`)은 남긴 조각 것을 쓴다.
- 인자 `dedupe`(boolean, 기본 `true`)를 둔다. `false`면 지금처럼 묶지 않는다(기간별 변화를 직접 비교할 때).

### 3.6 `get_document_table` 원문 표

공용 문서 안의 표를 글자 그대로 연다. 적재(#306)가 판 DuckDB의 `doc.doc_table`·`doc.doc_cell`에 넣은 표다.

| 인자 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `table_id` | string | ✓ | `{문서 키}#t{번호}`(코드가 읽은 표) 또는 `{문서 키}#v{블록}-{번호}`(VLM이 읽은 표) |
| `max_rows` | number | | 1 ~ 500 |

| 응답 | 타입 | 설명 |
|---|---|---|
| `table_id`, `document_version_id`, `doc_version`, `document_key` | string | |
| `doc_type`, `corp_code`, `rcept_no`, `period` | string \| null | |
| `published_date` | date | |
| `page`, `section_path[]`, `title`, `unit` | | 표 위치와 이름 |
| `origin` | `code` \| `vlm` | 표를 읽은 방법 |
| `n_rows`, `n_cols`, `rows[][]`, `row_labels[]` | | 글자 그대로의 격자 |
| `cells[]` | `{ r, c, row_label, row_path[], col_path[], text, value, value_base, unit, period }` | 칸. `value`는 표의 숫자, `value_base`는 단위를 푼 값 |
| `total_rows`, `truncated` | number, boolean | |
| `cite` | string | `[doc:{document_version_id}]` |

- 표의 `doc_version`이 허용 키에 없으면 `DOCUMENT_NOT_ALLOWED`. 없는 표, 기준 시점 뒤 발행이면 `TABLE_NOT_FOUND`.

### 3.7 `read_uploaded_document` 올린 자료

올린 사내 자료는 Chroma에 넣지 않는다(기획서 6.3). 자료 준비 작업(job-shell, #134)이 결과를 파일 저장소에 쓰고, retrieval은 읽기만 한다(backend와 합의).

| 인자 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `document_version_id` | string | ✓ | 허용 목록에 있는 올린 자료의 번호 |

| 응답 | 타입 | 설명 |
|---|---|---|
| `document_version_id`, `published_date` | string, date | |
| `summary` | string \| null | |
| `figures[]` | `{ label, value, unit, period, cite }` | `cite`는 `[doc:{id}#f{번호}]`, 번호는 0부터 |
| `tags[]` | string | |
| `cite` | string | `[doc:{id}]` |

- 처리 순서: 허용 목록 확인 → 파일 읽기 → 발행일 확인. 허용 목록에 없거나, 공용 문서(키 헤더에 있음)이거나, 발행일이 기준 시점 뒤면 `DOCUMENT_NOT_ALLOWED`.

준비 결과 파일 [현재, backend와 합의]

- 위치: 원본과 같은 버킷의 `prepared/{documentVersionId}.json`. 로컬은 `FILE_STORAGE_DIR/prepared/`.
- 필드는 camelCase, `schemaVersion`은 1만 받는다. 번호는 문자열로 비교한다.

```json
{"schemaVersion": 1, "documentVersionId": "51", "publishedDate": "2026-03-02", "summary": "…",
 "figures": [{"label": "설비투자", "value": 1200000000000, "unit": "원", "period": "2026"}], "tags": ["capex"]}
```

### 3.8 오류 [현재]

| `code` | 상황 |
|---|---|
| `INVALID_SCOPE` | 범위 헤더가 없거나 틀림, 필요한 헤더(판·허용 문서·임베딩 모델)가 없는 작업에서 도구를 부름 |
| `INVALID_DATA_VERSION` | 판 형식이 틀렸거나 허용 위치 밖 |
| `DATA_VERSION_NOT_FOUND` | 판 파일이 저장소에 없음 |
| `TABLE_NOT_FOUND` | 없는 표, 기준 시점 뒤 표 |
| `TABLE_GONE` | 정정공시로 빠진 표(`supersededBy`) |
| `INVALID_QUERY` | 모르는 회사·계정 키, 질의 벡터 차원이 다름 |
| `EMBED_MISMATCH` | 허용 문서의 임베딩 모델이 `X-Scope-Embed`와 다름 |
| `DOCUMENTS_UNAVAILABLE` | Chroma가 설정되지 않았거나 열리지 않음 |
| `DOCUMENT_NOT_ALLOWED` | 허용되지 않은 문서·버전, 기준 시점 뒤 발행 |
| `UPLOAD_NOT_READY` | 준비 결과 파일이 아직 없음 |
| `UPLOAD_STORE_UNAVAILABLE` | 파일 저장소 설정·권한·연결 실패 |
| `UPLOAD_INVALID` | 준비 결과 파일이 계약과 다름 |
| `NEWS_NOT_FOUND` · `NEWS_UNAVAILABLE` | 3.9 뉴스 |

- 오류 본문의 문서 정보에는 `document_version_id`와 `doc_version`을 함께 싣는다.

### 3.9 뉴스

적재(#322, `news-market-loading.md`)가 판 DuckDB의 `news` 스키마에 기사 원문까지 넣는다. 임베딩하지 않으므로 벡터 검색이 아니라
**발행 시점 + 낱말(ILIKE)** 조회다. 뉴스는 backend 문서 목록(`documentList`)에 등록하지 않으므로 허용 문서 헤더(`Allowed-Document-*`)를
쓰지 않고, 판과 기준 시점만으로 범위를 정한다.

공통 규칙:

화면용 조회(아래 두 경로, #611)의 규칙이다. agent용 `search_news`는 규칙이 달라 그 절에 따로 적는다.

- 범위: `published_date ≤ 기준 시점`. 기준 시점이 없는 화면 조회는 판 전체. `published_date`는 KST 발행일이라 UTC `publishedAt`보다 하루 늦을 수 있다.
- 회사: `news.article_corp.corp_code`. 회사 이름(`SKT`·`KT`·`LGU+`·`SKB`, `SK텔레콤`·`LG유플러스` 등, backend 공용 문서 목록과 같은 낱말)이 검색어에 있으면 회사 조건으로 바꾸고 낱말에서 뺀다. 본문 `company`와 검색어 회사가 둘 다 있으면 둘 다 만족해야 한다.
- 낱말: 남은 낱말을 공백으로 나눠 **모두** `title`·`description`·`body_text` 중 하나에 있어야 한다(대소문자 무시, **글자 그대로** `instr`. `ILIKE`와 달리 `%`·`_`가 와일드카드가 아니다). 10개까지, 넘으면 `INVALID_QUERY`. 낱말이 없으면 회사·기간 조건만.
- 순서: `published_at` 내림차순, 같으면 `article_id`.
- `why`: 검색어의 회사(`회사 KT`)와 낱말이 처음 걸린 곳(제목 → 요약 → 본문 순, `제목: 임원`, `본문: 임원`)을 ` · `로 잇는다. 검색어가 없으면 빈 값.
- `doc.company`: 걸린 회사가 하나면 그 회사, 여럿이면 검색한 회사(검색어·`company`) 중 첫 회사, 검색 회사가 없으면 `3사`.
- 기사 ID로 찾을 때 `news.article`에 없으면 `news.article_alias`(`alias_id` → `article_id`)로 한 번 더 찾는다. 원문 주소를 늦게 찾은
  기사는 ID가 바뀌기 때문에, 예전 판에서 받은 `[news:…]` 근거도 열리게 하려는 것이다. 응답의 ID는 새 ID다.

#### 화면용 `POST /internal/v1/news/search` [현재] (#611)

backend `GET /api/v1/documents?kind=news`가 부른다. 응답 `Doc`은 `docs/frontend/api-spec.md` 5.1 모양이다.

| 본문 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `dataVersion` | `{ id, duckdbPath }` | ✓ | 판 |
| `asOfDate` | date | | 기준 시점 |
| `q` | string | | 검색어. 200자까지 |
| `company` | string[] | | 판의 회사 이름: `SKT`·`KT`·`LGU+`·`SKB`와 판의 대상 회사 표(`market.target_company`)에만 있는 회사의 짧은 이름(#912). 최대 50개. 다른 값은 `422`(요청 검증 오류 본문 `{detail: [...]}`, 예전 고정 목록 검증과 같은 모양) |
| `from`, `to` | date | | 발행일(KST) 범위 |
| `publisherGroups` | string[] | | `daily`·`broadcast`·`cable`·`wire`·`economy`·`it` |
| `limit`, `offset` | number | | 1 ~ 100(기본 30), 0 ~ 10000 |

| 응답 `data[]` | 타입 | 설명 |
|---|---|---|
| `doc` | Doc | `id`=`news:{articleId}`, `kind`=`news`, `company`(위 공통 규칙), `title`, `publisher`, `date`=`published_date`, `summary`=`description`, `figures`=[], `url`(없으면 `googleLink`), `tags`=[], `uploaded`=false, `img`=`image_url` |
| `why` | string | |
| `publishedAt` | datetime | UTC ISO-8601 |
| `hasBody` | boolean | 본문을 받았는지 |

`total`(조건에 맞는 전체 건수)과 `dataset.dataVersionId`를 함께 준다.

#### 화면용 `POST /internal/v1/news/articles/{articleId}` [현재] (#611)

backend `GET /api/v1/documents/news:{articleId}`가 부른다(backend는 `doc`만 화면에 넘긴다). 본문 `{ dataVersion, asOfDate? }`. 기사 하나의 원문 필드 전체를 준다: `doc`(위와 같음), `bodyText`, `author`, `publishedAt`, `modifiedAt`,
`naverLink`, `googleLink`, `pageStatus`(`saved`·`unparsed`·`failed`·`disallowed`·`none`), `pageTitle`, `pageDescription`, `siteName`,
`canonicalUrl`, `finalUrl`, `corps[]`(`{ corpCode, queries[] }`), `sources[]`(`{ source, query, rawFile, rawIndex, titleRaw, pubRaw, collectedAt }`).
`dataset.dataVersionId`를 함께 준다. 기준 시점 뒤 기사, 없는 기사, 16자리 16진수가 아닌 ID는 `NEWS_NOT_FOUND`.

#### agent용 `search_news` [현재] (#526)

카드 구성(`docs/ai/agent-card-plan.md` 8장)이 쓴다. 화면용과 규칙이 다르다: 회사가 필수이고, 낱말이 **하나라도** 제목·요약에 있으면 나오며(본문은 찾지 않음), 맞은 낱말 수가 많은 순, 같으면 최근 순이다.

| 인자 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `corp_code` | string | ✓ | DART 고유번호 또는 회사 이름(`SKT`·`KT`·`LGU+`·`SK브로드밴드`) |
| `keywords` | string[] | ✓ | 낱말 1 ~ 10개. 글자 그대로 찾는다 |
| `date_from` | date | | 이 날짜 이후 발행. 끝은 `X-Scope-As-Of-Date` |
| `limit` | number | | 1 ~ 30, 기본 10 |

판 헤더(`X-Scope-Data-Version-Id`, `X-Scope-Duckdb-Path`)와 `X-Scope-As-Of-Date`가 필요하다.

| `articles[]` | 설명 |
|---|---|
| `article_id`, `title`, `publisher`, `published_date`, `url`, `image_url` | |
| `description` | 앞 300자 |
| `matched` | 맞은 낱말 수 |
| `cite` | `[news:{article_id}]` |

#### agent용 `get_news_articles` [현재] (#660·#673·#753)

기사 ID 여러 개를 한 번에 연다. 요약 에이전트가 뉴스 카드를 근거 줄로 펼칠 때 쓴다(`docs/ai/agent-summary.md` 6장 ①). 화면용 기사 열기(`news.screen_article`)와 같은 조회(`_resolve_article`)라 별칭으로 찾고, 기준 시점 뒤 기사는 없는 것으로 본다.

| 인자 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `article_ids` | string[] | ✓ | 1 ~ 50개. 옛 ID(별칭)면 새 ID의 기사를 준다. 같은 기사로 풀리는 ID는 한 번만 준다 |

판 헤더와 `X-Scope-As-Of-Date`가 필요하다. 응답: `data_version_id`, `articles[]`(`article_id`(새 ID), `title`, `publisher`, `published_date`, `url`, `description`, `body_text`, `corp_codes[]`, `cite`(`[news:{article_id}]`), `requested_ids[]`, `pending`), `missing[]`(없는 기사·기준 시점 뒤 기사의 요청 ID). 없는 기사는 오류가 아니라 `missing`으로 나온다.

판에 없는 ID는 사용자가 고른 기사(적재 전)에서 한 번 더 찾는다(#735 D5, #753). retrieval이 ingestion-worker 고른 기사 읽기
(`POST /internal/v1/news/pins/lookup`, `docs/backend/ai-contract.md`)를 판의 `missing` 중 고른 기사 ID 모양(16자리 16진수)인 ID만,
같은 기준 시점(`asOfDate`)으로 부른다. 다른 모양의 ID는 부르지 않고 `missing`에 남는다.
찾은 기사는 `pending: true`로 판 기사 뒤에 붙고 `missing`에서 빠진다. 발행일은 고를 때 고정한 시각이라 다음 적재 뒤 판에서도 같다.
요청한 ID만 같은 기준 시점으로 찾으므로 "필터가 비면 넓혀 찾는" 폴백이 아니다(#735 L4). ingestion-worker 주소가 없거나 부르기에
실패하면 이어 찾기만 건너뛰고 판 결과와 `missing`을 그대로 준다(판 기사 읽기를 실패시키지 않는다). 판 기사는 `pending: false`.

#### agent용 `search_news_live` [현재] (#756)

판에 없는 과거 기사를 네이버 뉴스에서 그 자리에서 찾는다(설계 #735 D1·D6, `docs/backend/news-live-agent.md`). retrieval이 ingestion-worker
내부 검색(`POST /internal/v1/news/live-search`, `docs/backend/ai-contract.md` 2.21)을 대신 부르고, 저장(고르기)은 하지 않는다.

| 인자 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `corp_code` | string | ✓ | DART 고유번호 또는 회사 이름. 뉴스 수집 대상이 아니면 `INVALID_QUERY` |
| `query` | string | ✓ | 네이버 검색어. 앞뒤 공백을 지운 뒤 1 ~ 100자(ingestion-worker와 같은 규칙, 공백만 있으면 `INVALID_QUERY`). 글자 검색이라 같은 사건도 낱말에 따라 결과가 다르다 |
| `sort` | `sim` \| `date` | | 기본 `sim`(관련도순). 과거 사건은 `sim`으로 찾는다 |
| `limit` | number | | 1 ~ 20, 기본 10 |

`X-Scope-As-Of-Date`만 필요하다(판 헤더는 없어도 된다). 기준 시점은 `asOfDate`로 넘겨 ingestion-worker가 거르고, retrieval도 돌아온 기사의
발행일을 한 번 더 본다. 네이버에서 50건을 받아 목록 언론사·기준 시점 이하·같은 기사 한 번만 남긴 뒤 `limit`에서 자른다.

| `articles[]` | 설명 |
|---|---|
| `article_id` | 기사 주소 키. 고른 뒤·적재 뒤 기사 ID와 같다 |
| `title`, `publisher`, `url`, `description` | `description`은 네이버 요약 |
| `published_date` | 네이버 시각의 KST 날짜. 고르기 응답이 정하는 발행일(원문 페이지 시각 우선, #753)과 다를 수 있어 임시 값이다 |
| `cite` | `[news:{article_id}]` |
| `item` | 네이버 원본 항목. 카드 구성 결과에 그대로 실어 research가 고르기에 쓴다(#735 D2) |

- 한 작업의 호출 수 상한(#735 L3)은 부르는 쪽(카드 구성 Agent)이 센다. retrieval은 여러 Pod로 돌고 요청마다 상태를 두지 않는다.
- 설정: `INGEST_SERVICE_BASE_URL`(research와 같은 값), `INGEST_TIMEOUT_SECONDS`. 키는 `INTERNAL_API_KEY`를 그대로 보낸다.

#### 오류

| `code` | 상황 |
|---|---|
| `NEWS_NOT_FOUND` (`404`) | 화면 기사 열기에서 없는 기사, 기준 시점 뒤 기사, 모양이 틀린 기사 ID(agent `get_news_articles`는 `missing`으로 준다) |
| `NEWS_UNAVAILABLE` (`422`) | 판에 `news` 스키마가 없음(#322 전 판). 다른 판으로 대신 찾지 않는다. backend는 목록이면 빈 결과, 기사 열기면 `C002`로 바꾼다 |
| `NEWS_LIVE_UNAVAILABLE` (`503`) | `search_news_live`를 할 수 없음: ingestion-worker 주소 없음·연결 실패·내부 키 불일치(`status: 401`, 설정 문제라 다시 불러도 같음)·네이버 키 없음·네이버 호출 실패. `status`에 ingestion-worker의 HTTP 상태가 붙을 수 있다. 판의 뉴스(`search_news`)는 그대로 쓴다 |

#### 정하지 않은 것 [미정]

- 실시간 검색(`collectors/news_live.search`)과 기사 고르기(`pin`)를 어디서 열지. 고른 기사 원본은 ingestion-worker의 원본 폴더(EFS
  `/work/raw`)에 써야 다음 배치가 판에 넣는다. retrieval은 그 폴더에 쓰지 않는다. 정해지면 넘길 모양:
  - 실시간 검색 응답: 카드 배열. 카드는 `Doc` 모양에 네이버 원본 항목 `raw`가 붙는다(`raw`는 화면에 쓰지 않고 고를 때 되돌려 보낸다).
  - 고르기 요청: `{ card, corpCode, query }`. `card`는 받은 카드 그대로. `corpCode`는 대상 4사 중 하나여야 한다.
  - 고르기 응답: `{ articleId, page }`. 판에는 다음 적재 배치에서 들어간다(그 전까지 3.9 조회에는 안 나온다).
- 시세·기업개황(`market` 스키마) 조회 도구. 예측모델 입력 변환과 함께 후속 이슈로 정한다.

## 4. 지금 코드에서 바뀌는 것

| 위치 | 변경 | 담당 |
|---|---|---|
| job-shell `AllowedDocument` | `documentId` 추가 | backend |
| job-shell `PredictionJobRequest` | `userInput` 추가 여부 | backend |
| research 결과 저장 | `meta` 저장 | backend |
| job-shell 작업 요청·`JobContext` | 데이터 판(`dataVersion`), 공용 문서의 `doc_version`, 판의 임베딩 모델을 실어 agent가 범위 헤더(3.1)로 넘길 수 있게 | backend |
| job-shell 자료 준비 | 준비 결과를 `prepared/{documentVersionId}.json`(3.7)에 저장, 요청에 `publishedDate` | backend |
| 적재(#306) | Chroma 조각에 `doc_version`·`embed` 메타데이터, `doc.doc_table`에 `doc_version` 칼럼 | ai |
| `services/agent` | 질의 임베딩을 만들어 `search_documents` 호출, 범위 헤더를 붙인 MCP 클라이언트 | ai |
| `services/agent` | 등록 함수(`register(registry)`)로 `ANALYSIS`·`PREDICTION` 붙이기 | ai |
| 적재(#322) | 판 DuckDB `news`·`market` 스키마 | ai |
| retrieval | 뉴스 조회(3.9): agent `search_news`(#526)·`get_news_articles`(#660·#673)·화면용 2개(#611) 완료, 네이버 실시간 검색 `search_news_live`(#756) | retrieval 담당 |
| backend `GET /api/v1/documents?kind=news`, `/documents/news:{articleId}` | 3.9 화면용 뉴스 조회를 불러 `Doc`으로 넘기기. 완료(#611) | backend |
| research C6·C10 | `[news:{articleId}]` 근거 형식 | backend |
