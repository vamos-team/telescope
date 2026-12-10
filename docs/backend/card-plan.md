# 프롬프트 카드 구성 (#527)

> 캔버스 입력창의 문장으로 ai가 관련 카드·연결 배치안을 만들고(#526), 화면이 받아 캔버스에 올린다(#528).
> 이 문서는 backend(research·job-shell) 쪽 설계와 결정 기록이다. 결과의 카드 모양은 ai 계약(#526)을 따른다.
> 상태: **[구현]** — job-shell(PR #542)·research(이 문서의 4·6장, `api-spec.md` 7.7) 구현. 화면은 PR #534. ai 결과 모양(#526)은 7.2 스키마로 제안해 두었고, 답을 받으면 다시 맞춘다.

## 1. 흐름

```mermaid
sequenceDiagram
  participant F as 화면
  participant R as research
  participant J as job-shell(agent)
  participant C as canvas
  F->>R: POST /api/v1/card-plans { canvasId, prompt }
  R->>R: 편집 권한 확인, 기준 시점·판·허용 문서 계산, 캔버스 상태 저장
  R->>J: POST /internal/v1/jobs/card-plan
  R-->>F: 202 { jobId, planId }
  F->>R: GET /api/v1/jobs/{jobId} (폴링)
  R->>J: 상태 조회, SUCCEEDED면 결과 받음
  R->>R: 범위 다시 확인 후 저장(뺀 카드·연결 수 기록)
  F->>R: GET /api/v1/card-plans/{planId}
  F->>C: 사용자가 고른 카드를 기존 이벤트(add_card·add_doc·add_dash·create_compare·add_link)로 저장
```

- research는 작업을 만들고 결과를 전달하는 일만 한다. 캔버스에 직접 쓰지 않는다.
- 결과는 "제안"이다. 무엇을 실제로 올렸는지는 캔버스 이벤트 기록에 남고, 배치안에는 남기지 않는다.

## 2. 결정 기록

| # | 정할 것 | 후보 | 선택과 이유 | 버린 대안 |
|---|---|---|---|---|
| P1 | 기준 시점 | (a) 요청에서 받는다 (b) 캔버스 분기에서 서버가 계산 | **(b) [결정]** — 분석·질문 생성과 같은 규칙(`AsOfDate.fromQuarter`). 화면이 날짜를 보내면 캔버스 분기보다 늦은 자료가 들어올 수 있다. 기준 시점 필터는 서버가 강제한다(루트 `AGENTS.md` 4장) | (a): 이슈 첫 안. 서버 강제 원칙과 맞지 않는다 |
| P2 | job-shell 작업 종류 | (a) 이 이슈에 포함 (b) 별도 이슈 | **(a) [결정]** — job-shell은 backend 담당이고 research와 계약이 한 번에 바뀐다 | (b): 두 PR이 서로를 기다린다 |
| P3 | 저장 때 범위 재확인 | (a) agent 결과를 그대로 저장 (b) 카드마다 범위를 다시 확인 | **(b)** — 분석의 근거 재확인(C6·C9·C10)과 같은 원칙. 벗어난 카드와 그 카드에 닿는 연결을 빼고 뺀 수를 남긴다. 3장 | (a): agent가 범위를 넓혀도 막을 수 없다 |
| P4 | 결과 안 카드 ID | (a) agent가 UUID를 만든다 (b) 임시 키(`p1`…), 화면이 반영할 때 UUID | **(b)** — 화면이 일부만 골라 올릴 수 있어야 한다. 연결·비교 카드 원본은 임시 키로 가리킨다 | (a): 같은 배치안을 두 번 올리면 ID가 겹친다 |
| P5 | 작업 입력의 캔버스 | (a) 문장만 (b) 지금 캔버스의 카드 목록도 | **(b) [ai와 확인]** — 이미 있는 카드를 다시 제안하지 않게. 저장한 상태의 `lastSeq`도 남긴다 | (a): 같은 표를 또 제안한다 |
| P6 | 저장 | (a) 항목별 테이블 (b) 실행 하나에 JSONB | **(b)** — 분석·질문 생성과 같은 방식. 고치지 않고 쌓는다 | (a): 결과 모양이 바뀔 때마다 마이그레이션 |
| P7 | 같은 요청 중복 | (a) 끝나지 않은 실행이 있으면 그것을 돌려준다 (b) 매번 새로 | **(b)** — 문장이 매번 달라 같은 요청인지 가리기 어렵다. 다시 누르는 것은 사용자가 정한다 | (a): 질문 생성(A26)처럼 묶을 기준이 없다 |
| P9 | 뉴스 카드 (#611에서 바뀜, 아래 P9-1) | (a) 이번에 포함 (b) 뉴스 고정(pin) 경로가 정해질 때까지 뺀다 | **(b) [ai·frontend와 확인]** — 뉴스는 research 문서가 아니라 판(DuckDB)의 기사라 지금 캔버스에 올릴 카드 종류·이벤트가 없다(문서 카드 `docId`는 research 문서 번호). 실시간 검색·고정 위치는 팀 회의 안건이다. 뉴스는 결과 카드로도, 연결 이유(`links[].memo`)의 근거로도 쓰지 않는다. 연결 이유는 자유 글이라 research가 그 근거 기사의 발행일(C10 (a))을 확인할 수 없어, 기준 시점 이후 기사 내용이 섞여도 막지 못하기 때문이다. 뉴스 경로가 생기면 기사 ID·`publishedDate`를 결과에 함께 싣고 다시 정한다 | (a): 화면이 올릴 방법이 없어 배치안이 깨진다 |
| P9-1 | 뉴스 카드 (#611) | (a) 결과 카드로 낸다. research가 기사 ID 모양과 `publishedDate` ≤ 기준 시점을 본다 (b) (a) + research가 retrieval 기사 열기로 발행일을 다시 받아 본다 (c) 계속 뺀다 | **(a)** — 판의 기사를 화면에서 여는 길(`GET /api/v1/documents/news:{articleId}`, #611)이 생겨 화면이 문서 카드(`docId=news:{articleId}`)로 올릴 수 있다. 기사 ID·발행일은 LLM이 아니라 agent 코드가 retrieval 응답에서 옮기고, retrieval은 backend가 준 기준 시점 헤더로 이미 걸렀다. research는 그 값을 다시 확인한다(표 카드가 `tableId` 속 접수일로 보는 것과 같은 수준). `publishedDate`는 확인에만 쓰고 저장하지 않는다. 연결 `memo`에 뉴스를 쓰지 않는 규칙(P9)은 그대로다. agent는 뉴스 카드에 연결을 만들지 않는다 | (b): 결과 저장 중 카드마다 retrieval을 불러, retrieval이 멈추면 결과 저장이 실패한다(D4 한도까지 다시 시도). 기준 시점은 retrieval이 이미 강제했다. (c): 사건 경위를 뉴스로만 알 수 있는 경우가 빠진다 |
| P9-2 | 네이버에서 찾은 뉴스 카드(#759, #735 D2·D3) | (a) research가 결과 저장 때 고르기로 저장하고 고르기 응답의 발행일로 기준 시점을 다시 본다 (b) Agent·retrieval이 고르기까지 한다 | **(a)** — 판에 없는 기사는 원본을 저장해야 다음 적재에 들어가고 적재 전에도 열린다(#760). 쓰기는 backend 경로에만 두고(사용자 고르기와 같은 `NewsLiveClient.pin`, 언론사·주소·`item` 칸 타입 검사도 같다), 기준 시점은 Agent가 보낸 날짜가 아니라 고르기 응답의 발행일(고를 때 고정한 시각, #761)로 본다. 고르기는 ingestion-worker 호출(원문 페이지 받기 포함, 최대 30초)이라 **작업 행을 잠근 저장 트랜잭션 밖**의 준비 단계(`JobResultHandler.prepareResult`)에서 한다. 고르기는 같은 원본을 덮어쓰고 처음 시각을 유지해 두 번 불려도 같다. 한 결과에서 네이버 카드는 3장까지(L3), 넘거나 저장하지 못한 카드는 그 카드만 빼고, 저장 실패가 있으면 경고 한 줄을 남긴다 | (b): retrieval·agent에 쓰기 권한이 생기고 결과가 검증에서 버려져도 원본이 남는다 · 저장 트랜잭션 안에서 고르기: 원문 페이지를 받는 동안 행 잠금과 DB 연결을 붙잡는다 |
| P12 | 표 행·열 범위 확인 | (a) research가 retrieval로 표마다 행·열 수를 조회해 확인 (b) research는 표 모양·접수일만 보고, 범위는 화면이 올릴 때 확인 | **(b)** — backend는 DuckDB를 열지 않아(루트 `AGENTS.md` 3장) 확인하려면 표마다 retrieval을 불러야 한다(최대 30번). agent도 retrieval에서 읽은 행·열을 쓰므로 대부분 맞다. 화면은 올릴 때 원본 표를 조회해 범위 밖 행·열을 거르고, 남는 행·열이 없으면 그 카드와 종속 비교 카드·연결을 뺀다(PR #534 `resolveTableSlice`) | (a): 저장이 retrieval 장애·지연에 묶인다 |
| P11 | 연결 이유 저장 | (a) 선 메모(`set_link_memo`)로 저장 (b) 연결만 저장하고 이유는 결과 화면에만 보인다 | **(b) [결정, #528·PR #534]** — 선 메모는 사용자가 쓴 글이라 작성자(`memoBy`)가 올린 사람으로 남아 그 사람만 고칠 수 있고, 검토 에이전트도 메모를 사용자의 지시·근거·의견으로 읽는다. AI가 쓴 이유를 메모로 저장하면 사람이 쓴 것처럼 분석에 들어간다. 이유는 배치안 기록(`card_plan_run.result`)에 남는다 | (a): 처음 제안. AI 글이 사용자 글로 섞인다 |
| P10 | 빈 결과 | (a) 작업 실패 (b) 성공 + 빈 배치안 + 이유 | **(b)** — 화면이 "실패"와 "찾은 것 없음"을 나눠 알린다(#528). 이유는 `warnings`에 싣는다 | (a): 다시 시도하면 될 것처럼 보인다 |
| P8 | 반영 여부 표시 | (a) 배치안에 "올림" 표시 (b) 남기지 않음 | **(b)** — 결과는 고치지 않는 기록이다. 반영 기록은 캔버스 이벤트에 있다 | (a): 결과를 고쳐야 한다 |

## 3. 저장 때 범위 재확인 (P3)

시작할 때 고정한 기준 시점·허용 문서로 판단한다. 결과가 올 때의 캔버스가 아니다.

| 카드 종류 | 남기는 조건 |
|---|---|
| `table` | 활성 판이 있음(요청의 `dataVersion`이 `null`이면 뺀다). `tableId`가 `접수번호:표코드` 모양이고 접수번호 앞 8자리 날짜가 기준 시점 이하. 행·열은 비지 않은 0 이상 정수 |
| `doc` | `documentId`가 허용 문서이고 그 발행일이 기준 시점 이하. 화면에는 이 값을 `docId`로 올린다 |
| `news` | 활성 판이 있음. `articleId`가 16자리 16진수(적재가 만드는 기사 ID, `news:` 앞머리가 붙어 오면 뗀다)이고 `publishedDate`(`yyyy-MM-dd`) ≤ 기준 시점(P9-1, #509 C10 (a)와 같음). `publishedDate`는 저장하지 않는다. 화면에는 `docId: "news:{articleId}"`인 문서 카드로 올린다. **네이버에서 찾은 카드(`source: "live"`)**는 확인 전 준비 단계에서 고르기로 저장하고 `articleId`·`publishedDate`를 고르기 응답 값으로 바꾼 뒤 같은 규칙으로 본다. 저장하지 못했거나 4번째 이후 카드는 뺀다(P9-2) |
| `dash` | 활성 판이 있음(`dataVersion`이 `null`이면 뺀다). 패널 ID가 MVP 패널 목록(`docs/frontend/canvas-cards.md` D30, 예: `pl_opm`)에 있음. 값은 판에서 오므로 따로 확인하지 않는다(`analysis.md` A8) |
| `compare` | `sources`가 이 배치안에서 남은 `table` 카드의 임시 키. 남은 원본이 2개 미만이면 뺀다 |
| 연결 | `source`·`target`이 남은 카드의 임시 키이고 서로 다름. 한쪽이 빠지면 연결도 뺀다 |
| 연결 `memo` | 있으면 앞뒤 공백을 뺀 1~200자 문자열. 아니면(숫자·객체·빈 값·초과) **연결은 남기고 `memo`만 지운다**. 화면이 결과 안내에 그대로 보여 주므로 모양을 서버에서 맞춘다(P11, 캔버스에는 저장하지 않음) |
| 카드 `reason` | 있으면 앞뒤 공백을 뺀 1~200자 문자열. 아니면 `reason`만 지운다 |

- 모르는 카드 종류는 뺀다. 뺀 카드·연결과 지운 `memo`·`reason` 수를 합쳐 `droppedCount`로 남긴다.
- 이 확인은 research가 한다. job-shell은 모양(목록인지, `key`·`kind`, 상한)만 본다(5장).
- 표의 행·열이 실제 표 범위 안인지는 여기서 보지 않는다(P12, 화면이 올릴 때 확인).
- 재확인 뒤 카드가 하나도 남지 않으면 성공 + 빈 배치안으로 두고, `warnings`에 "기준 시점·범위 안의 자료를 찾지 못했습니다."를 더한다(P10). agent가 준 경고는 그대로 둔다.
- 숫자를 계산하지 않는 작업이라 숫자 대조는 하지 않는다(문장 속 숫자 판정은 검토 에이전트, #526 범위 밖).

## 4. API [구현]

**시작** `POST /api/v1/card-plans` `{ canvasId, prompt }` → `202 { jobId, planId }`

- 캔버스 편집 권한(소유자·편집). 보기 권한은 `403 K002`, 권한 없음 `403 K001`, 없는 캔버스 `404 C002`.
- `prompt`는 앞뒤 공백을 빼고 1~500자. 어기면 `400 C001`.
- 시작할 때 기준 시점(P1)·활성 판·허용 문서(분석과 같은 규칙)·캔버스 상태(`lastSeq`)를 고정한다. 필터 결과가 비어도 전체로 되돌리지 않는다.
- ai가 거절하면 작업 `FAILED`, 응답을 못 받으면 `QUEUED`로 두고 작업 조회 때 다시 보낸다(#64).

**하나** `GET /api/v1/card-plans/{id}` — `{ id, canvasId, jobId, status, errorMessage, asOfDate, prompt, requestedBy, canvasLastSeq, createdAt, droppedCount, plan }`. `plan`은 재확인 뒤 `{ cards: [...], links: [...] }`.

**목록** `GET /api/v1/card-plans?canvasId=` — 최근 순, `plan` 없이 요약만(`cardCount`: 남은 제안 카드 수).

- 조회는 캔버스 보기 권한 이상(`K001`). 작업 폴링 권한도 같다(`CardPlanJobAccessPolicy`).

## 5. job-shell [구현]

- 작업 종류 `CARD_PLAN`, 경로 `POST /internal/v1/jobs/card-plan`. 요청: `cardPlanRunId`, `asOfDate`, `prompt`, `dataVersion`, `allowedDocuments`, `canvas`(카드 목록, `lastSeq`).
- `JobContext`로 기준 시점·허용 문서·판을 고정한다(2.14와 같음). `prompt`는 범위를 바꾸지 못한다.
- 결과 모양 확인: `cards`·`links`가 목록인지, 카드마다 `key`·`kind`가 있는지만 본다. 범위와 필드 값(`memo`·`reason` 포함) 확인은 research가 한다(3장).
- 상한: 카드 30장, 연결 60개(넘으면 작업 실패). 시간 상한 임시 300초(`CARD_PLAN_TIMEOUT_SECONDS`), 운영 측정 뒤 정한다.
- 가짜 모드 결과: 캔버스 분기의 표 카드 하나와 연결 없는 배치안.

## 6. 저장 테이블 [구현]

`card_plan_run`(V27): `id`, `canvas_id`, `canvas_last_seq`, `canvas_snapshot`(JSONB), `as_of_date`, `data_version_id`(NULL 가능), `allowed_documents`(JSONB, `{documentId, documentVersionId, publishedDate}` 목록. 문서 카드 재확인에 발행일이 필요해 번호만이 아니라 함께 남긴다), `job_id`(UNIQUE), `requested_by`, `prompt`, `result`(JSONB, `{cards, links, warnings}`, NULL 가능), `dropped_count`(NULL 가능), 생성·수정 시각. 인덱스 `(canvas_id, id DESC)`.

## 7. 계약 스키마 [제안]

### 7.1 research → job-shell 요청 `POST /internal/v1/jobs/card-plan`

분석 요청(`ai-contract.md` 2.14)과 같은 모양에서 `userInput` 대신 `prompt`를 쓴다.

```json
{
  "cardPlanRunId": "12",
  "asOfDate": "2026-03-31",
  "prompt": "SKT 해킹 사태로 영업이익 3383억원으로 전년 동기 대비 37.07% 감소",
  "dataVersion": { "id": 7, "duckdbPath": "duckdb/finance-7.duckdb", "embed": "model@rev" },
  "allowedDocuments": [
    { "documentId": "41", "documentVersionId": "88", "role": "EVIDENCE", "company": "SKT",
      "publishedDate": "2026-02-05", "docVersion": "ir:00159023:2025Q4@a1b2c3" }
  ],
  "canvas": { "canvasId": 5, "lastSeq": 12, "quarter": "2026년 1분기",
              "cards": [ { "id": "0d9f…", "kind": "table", "tableId": "20260318000532:D310000", "rows": [3], "cols": [0] } ],
              "links": [] }
}
```

| 필드 | 형식 | 설명 |
|---|---|---|
| `cardPlanRunId` | string | research 실행 번호. 멱등 키 |
| `asOfDate` | `YYYY-MM-DD`, 필수 | 캔버스 분기 끝 날짜(서버 계산). `JobContext`로 고정 |
| `prompt` | string 1~500자 | 범위를 바꾸지 못한다 |
| `dataVersion` | 객체 또는 `null` | 활성 판. 없으면 `null`(재무표 후보 없음) |
| `allowedDocuments[]` | 목록 | 기준 시점 이하 허용 문서. 비어도 전체로 되돌리지 않는다 |
| `canvas` | 객체 | 지금 캔버스(이미 있는 카드를 다시 제안하지 않기 위해, P5) |

### 7.2 job-shell 결과 `result`

```json
{
  "cards": [
    { "key": "p1", "kind": "table", "tableId": "20260310000123:D310000", "rows": [3, 5], "cols": [0, 1],
      "reason": "영업이익이 있는 2025년 손익계산서" },
    { "key": "p2", "kind": "table", "tableId": "20250311000456:D310000", "rows": [3, 5], "cols": [0, 1] },
    { "key": "p3", "kind": "compare", "sources": ["p1", "p2"], "reason": "전년 비교" },
    { "key": "p4", "kind": "doc", "documentId": "41", "reason": "해킹 사태 비용을 설명한 IR" },
    { "key": "p5", "kind": "dash", "panel": "pl_opm" }
  ],
  "links": [
    { "source": "p4", "target": "p3", "memo": "영업이익 감소 원인(해킹 대응 비용)" }
  ],
  "meta": { "warnings": [] }
}
```

| 필드 | 형식 | 설명 |
|---|---|---|
| `cards[].key` | string, 배치안 안에서 유일 | 임시 키(P4). UUID가 아니다 |
| `cards[].kind` | `table` · `compare` · `doc` · `dash` · `news` | 뉴스는 #611부터(P9-1) |
| `table`: `tableId`, `rows`, `cols` | string, int[], int[] | 공시 표 카드 이벤트 `add_card`와 같은 필드. 행·열은 0 이상, 비지 않음 |
| `compare`: `sources` | string[] (임시 키) | 같은 배치안의 `table` 카드 2개 이상 |
| `doc`: `documentId` | string | 요청 `allowedDocuments[].documentId` 중 하나 |
| `news`: `articleId`, `publishedDate` | string, `yyyy-MM-dd` | 판의 기사 ID(`news:` 없이)와 발행일. research가 확인한 뒤 `publishedDate`는 빼고 저장한다(3장) |
| `news`(네이버에서 찾은 기사, #759): 위 칸 + `source`, `company`, `item` | `"live"`, string, object | `search_news_live`(#756)로 찾은 기사. `company`는 회사 짧은 이름(`SKT`·`KT`·`LGU+`·`SKB`), `item`은 도구 결과의 네이버 원본 항목을 **고치지 않고** 그대로. research가 고르기로 저장한 뒤 `articleId`·`publishedDate`를 서버 값으로 바꾸고 `source`·`company`·`item`은 저장하지 않는다(P9-2) |
| `dash`: `panel` | string | MVP 패널 ID |
| `cards[].reason` | string, 선택 | 화면이 카드 옆에 보여 줄 짧은 이유. 1~200자(research가 확인, 3장) |
| `links[]` | `{ source, target, memo? }` | 임시 키. `memo`는 연결 이유, 문자열 1~200자(research가 확인, 3장). 선 메모로 저장하지 않고 결과 화면에만 보인다(P11) |
| `meta.warnings[]` | string[] | 빈 배치안일 때 이유(P10) 등 사용자에게 보일 짧은 문장 |

- 상한: 카드 30장, 연결 60개. 넘거나 `key`가 겹치면 job-shell이 작업을 실패로 둔다.
- 찾은 것이 없으면 `cards: []`로 성공한다(P10).

### 7.3 research 응답 `GET /api/v1/card-plans/{id}`

```json
{ "data": {
  "id": 12, "canvasId": 5, "jobId": 301, "status": "SUCCEEDED", "errorMessage": null,
  "asOfDate": "2026-03-31", "prompt": "SKT 해킹 사태로 …", "requestedBy": 7, "canvasLastSeq": 12,
  "createdAt": "2026-12-07T17:00:00", "droppedCount": 0, "warnings": [],
  "plan": { "cards": [ … 7.2와 같은 모양(재확인 뒤) … ], "links": [ … ] }
} }
```

- `plan`은 작업이 끝나기 전에는 `null`. `droppedCount`는 재확인에서 뺀 카드·연결과 지운 `memo`·`reason` 수(7.2 예시는 모두 기준 시점 이전이라 0).
- 화면이 올릴 때: `table` → `add_card`, `doc` → `add_doc`(`docId` = `documentId`), `dash` → `add_dash`, `compare` → `create_compare`(`sources`를 새 UUID로 바꿈), 연결 → `add_link`만. 연결 이유(`memo`)는 선 메모로 저장하지 않고 배치 직후 결과 화면에만 보인다(P11).
- **고르지 않은 카드에 닿는 연결은 보내지 않는다.** canvas의 `add_link`는 양 끝 중 하나가 없으면 오류 없이 건너뛴다(`CanvasEventService.addLink`).
- 한 묶음(`requestId` 하나)은 요청이 오류(400·403·409)로 거절되면 아무것도 저장되지 않는다는 뜻이다. 오류 없이 건너뛰는 이벤트(대상이 없는 연결 등)가 있으면 나머지는 저장되므로, 보내기 전에 화면이 위 규칙으로 걸러야 한다.
- **비교 카드의 원본은 화면이 보장한다.** canvas의 `create_compare`는 없는 원본 표를 조용히 빼고 저장하므로(`CanvasEventService.addCompare`), 한 묶음이어도 원본 없는 비교 카드가 남을 수 있다.
  - 고르기: 비교 카드를 고르면 그 `sources`의 표 카드도 함께 고른 것으로 한다. 원본 표를 빼서 남은 원본이 2개 미만이 되면 비교 카드도 뺀다.
  - 순서: 묶음 안에서 표·문서·대시보드 카드(`add_card`·`add_doc`·`add_dash`) → 비교 카드(`create_compare`) → 연결(`add_link`) 순으로 넣는다.

## 8. 다른 담당과 맞출 것

- **ai (#526)**: 결과 카드 모양(임시 키 `key`, 종류별 필드, 문서는 `documentId`, 뉴스는 ID·`publishedDate`), 캔버스 카드 목록이 필요한지(P5), 카드·연결 상한.
- **frontend (#528)**: 임시 키를 UUID로 바꿔 고른 카드만 올리는 방식, 뉴스 카드를 어떤 이벤트·`docId`로 올릴지, 문장이 외부 LLM으로 간다는 안내(루트 `AGENTS.md` 4장, `docs/planning/external-llm.md`).
