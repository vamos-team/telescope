# AI 정리(`SUMMARY`) 에이전트 설계

> 이슈 #316(#323 합침). 캔버스에서 고른 근거 카드와 사용자 프롬프트로 정리 글을 만드는 에이전트의 흐름, 호출 계약 초안, 지침 md 구성을 정한다. 같은 에이전트로 최근 분기 인사이트를 골라 인사이트 탭에 띄우는 흐름은 12장이다.
> 검토는 [analysis-agent.md](analysis-agent.md), 질문 예측은 [prediction-agent.md](prediction-agent.md)를 따른다. 이 문서는 그 둘을 바꾸지 않는다.
>
> 표시: **[결정]** 이슈 담당자가 정함, **[제안]** 문서 작성 때 정한 것(검토 중 바꿀 수 있음), **[고정]** 다른 영역의 계약이나 루트 규칙으로 이미 정해짐, **[미정]** 정하지 않음, **[합의]** 다른 영역 담당과 정해야 함.

## 1. 목적

사용자가 캔버스에 모은 근거 중 일부를 골라, 원하는 방식으로 글을 정리하게 돕는다.

1. 캔버스에서 근거 카드를 여러 장 고른다.
2. 프롬프트에 "이 근거를 어떻게 쓸지"를 적는다. 예: "두 회사 영업이익 추이를 비교해 요점만", "예산 검토 회의용 보고서 초안", "회의에서 물을 질문 목록으로".
3. **정리하기**를 누르면 정리 글이 담긴 카드(AI 정리 카드)가 캔버스에 생긴다.
4. 고른 근거 카드가 나중에 바뀌면 AI 정리 카드에 "근거 바뀜"이 뜨고, **다시 정리**를 누르면 같은 프롬프트로 새로 만든다.

검토가 "캔버스 전체가 근거로 뒷받침되는가"를 판정한다면, 정리는 "사용자가 고른 근거로 사용자가 원하는 글을 쓴다". 판정하지 않고, 근거를 더 찾지 않는다.

인사이트 탭(12장)은 사람 대신 에이전트가 근거를 고른다. 최근 분기 3사 재무 지표에서 눈에 띄는 변화를 코드로 찾고, LLM이 그중 인사이트로 띄울 주제를 골라 이름을 붙인 뒤, 주제마다 같은 정리 단계(③·④)로 AI 정리 카드를 미리 만든다. 인사이트 탭은 이 카드를 보여 주고, 사용자가 캔버스로 끌어오면 AI 정리 카드로 올라간다.

## 2. 목표와 범위

### 2.1 목표

1. 고른 카드에서만 근거 줄을 만들고, 그 안에서만 글을 쓴다.
2. 글 형식(요점, 보고서 초안, 비교표, 질문 목록 등)은 프롬프트가 정한다. 형식을 코드로 고정하지 않는다 [제안].
3. 글 속 문장마다 근거 ID(cite)를 붙이고, cite와 숫자를 코드로 확인한다.
4. 실행마다 결과를 새로 쌓고, 입력한 프롬프트와 고른 카드도 함께 남긴다 [고정](이슈 #316, 루트 `AGENTS.md` 4장).

### 2.2 하지 않는 것

- **근거 검색(retrieval 문서 검색)**: 고른 카드 밖의 자료를 찾아 넣지 않는다 [제안]. 사용자가 캔버스에서 고른 범위가 곧 근거 범위다. 근거가 부족하면 글에 "고른 근거로는 알 수 없음"이라고 쓴다. 예외는 인사이트 추천(12장)뿐이다. 고를 사람이 없으므로 에이전트가 공용 문서 안에서 근거 뉴스를 찾는다.
- 주장 판정(충분·보통·부족), 질문 예측, 예측모델(Jupeter) 호출.
- `analysis/`·`prediction/` 코드, `/api/v1/analyses`, 분석 탭, `ANALYSIS`·`PREDICTION` 계약 변경.
- 실시간 갱신. 근거가 바뀌어도 자동으로 다시 만들지 않는다. 표시만 하고 사용자가 버튼으로 다시 만든다 [결정].
- 결과 글을 사람이 고치는 기능. 고치고 싶으면 메모 카드로 옮겨 쓴다 [제안].

### 2.3 실패로 보는 것

- 결과에 고른 카드 밖의 근거(cite)나 기준 시점 이후 자료가 들어간다.
- 결과의 숫자가 근거 줄·코드 계산 값에 없다(LLM이 만든 숫자).
- 사용자 프롬프트로 근거 범위·기준 시점·허용 문서가 바뀐다(예: "다른 공시도 찾아서 넣어줘"가 실제로 범위를 넓힌다).

## 3. 고정된 제약

| # | 제약 | 출처 | 상태 |
|---|---|---|---|
| K1 | 파이프라인 함수는 `(JobContext, payload) -> dict`. 기준 시점·허용 문서 ID는 `JobContext`에서만 읽는다. 사용자에게 보일 실패는 `PipelineError` | `libs/job-shell/job_shell/jobs/pipeline.py` | [고정] |
| K2 | 기준 시점은 캔버스 분기의 마지막 날이고 서버(research)가 계산한다. 걸러서 비어도 전체 문서로 되돌리지 않는다 | ai-contract 2.14 C2·C9, 루트 `AGENTS.md` 4장 | [고정] |
| K3 | 근거 ID는 표 셀 `[{tableId}#r{행}c{열}]`, 문서 `[doc:{documentVersionId}]`, 문서 수치 `[doc:{id}#f{번호}]` | api-spec.md 1.1, ai-contract C10 | [고정] |
| K4 | 숫자 계산과 단위 변환은 코드가 한다 | 루트 `AGENTS.md` 4장 | [고정] |
| K5 | agent는 DuckDB·ChromaDB를 직접 열지 않는다. retrieval을 거친다 | 루트 `AGENTS.md` 3장 | [고정] |
| K6 | 결과 저장·근거 범위 재확인(C6·C9·C10)은 research가 한다 | ai-contract 2.14, 2.15 | [고정] |
| K7 | 결과는 고치지 않고 새로 쌓는다 | 루트 `AGENTS.md` 4장 | [고정] |
| K8 | `ANALYSIS`·`PREDICTION`과 다른 새 작업 종류로 둔다 | 이슈 #316 | [결정] |

## 4. 방법 선택

| 방법 | 내용 | 장점 | 단점 |
|---|---|---|---|
| **A. 코드 → LLM 한 번 → 코드** | 근거 줄 만들기(코드) → 글 쓰기(LLM 1회) → 확인(코드) | 호출 1번이라 빠르고 싸다. 테스트가 쉽다. 되돌아가는 흐름이 없다 | 아주 긴 보고서는 한 번에 쓰기 어렵다 |
| B. LangGraph(검토와 같은 방식) | 단계를 노드로 | 검토와 방식이 같다 | 되돌아가는 흐름이 없어 그래프의 이점이 없다. 의존성만 늘어난다 |
| C. 도구 호출 에이전트 | LLM이 검색·계산 도구를 부른다 | 유연하다 | 근거 범위를 "고른 카드"로 묶기 어렵다(2.3). 결과가 매번 달라 테스트가 어렵다 |

**A를 쓴다 [제안].** 검색과 다시 찾기가 없으므로 일반 파이썬 함수 세 개로 충분하다. 긴 보고서(개요 → 절마다 쓰기)가 필요해지면 그때 ③을 두 단계로 나눈다.

## 5. 흐름

### 5.1 전체 모양

```mermaid
flowchart LR
  classDef io fill:#ffffff,stroke:#94a3b8,color:#334155
  classDef db fill:#fffbeb,stroke:#f59e0b,color:#b45309
  classDef code fill:#eff6ff,stroke:#3b82f6,color:#1d4ed8
  classDef llm fill:#f5f3ff,stroke:#8b5cf6,color:#6d28d9

  START([입력<br/>고른 카드 · 프롬프트]):::io
  EXPAND[(① expand<br/>고른 카드 펼치기<br/>retrieval → DuckDB)]:::db
  CALC[② compute<br/>숫자 계산]:::code
  WRITE[③ write<br/>정리 글 쓰기]:::llm
  CHECK[④ verify<br/>cite · 숫자 확인]:::code
  END([결과 JSON]):::io

  START --> EXPAND --> CALC --> WRITE --> CHECK --> END
```

- ①②④는 코드, ③만 LLM이다. LLM 호출은 실행마다 1번이다.
- ①은 검토의 ① expand와 같은 규칙으로 근거 줄을 만든다. 다른 점은 **고른 카드만** 펼친다는 것이다(6장).

### 5.2 근거 줄

검토의 근거 줄(analysis-agent.md 5.3)과 같은 모양을 쓴다 [제안]. 두 에이전트가 같은 cite·발행일 규칙을 갖게 하려는 것이다.

```json
{ "cite": "[20260318000532:D320000#r5c1]", "cardId": "0d9f…", "source": "공시", "company": "SKT",
  "label": "감가상각비", "period": "2025Q4", "value": 590.7, "unit": "십억원", "edited": false,
  "text": null, "publishedDate": "2026-03-18" }
```

LLM에는 `cite`, `cardId`, `source`, `company`, `label`, `period`, `value`, `unit`, `text`만 보인다. `publishedDate`는 코드만 쓴다.

## 6. 단계별 입출력

### ① expand — 고른 카드 펼치기 (코드 + retrieval)

| 입력 | 출력 |
|---|---|
| `payload.canvas`, `payload.selected_card_ids`, `payload.allowed_documents`, `payload.data_version`, `ctx` | `lines`, `memos`, `links`, `skipped` |

| 고른 카드 | 처리 |
|---|---|
| `table` | 고른 행·열의 셀마다 근거 줄. 공시일·열 기간이 기준 시점 이하인 값만(C9) |
| `compare`, `chart` | **원본 표 카드의 셀로 근거 줄을 만든다** [제안]. 원본 표 카드를 따로 고르지 않아도 된다. 원본이 사라졌으면 건너뛰고 `SOURCE_MISSING` |
| `doc` | 허용 문서에 있으면 요약 한 줄 + 수치마다 한 줄. 없으면 `DOC_NOT_ALLOWED` |
| `dash` | 건너뛰고 `DASH_NOT_SUPPORTED`(검토와 같음) |
| `memo`, 고른 카드의 카드 메모 | 근거 줄이 아니다. `memos`(사용자 메모)로 넘긴다. 글의 관점·맥락으로만 쓰고 cite 대상이 아니다 |
| 고른 카드끼리의 연결과 선 메모 | `links`로 넘긴다. 카드 사이 관계(비교, 원인 등)를 글에 반영할 때 쓴다 |
| 고르지 않은 카드 | 읽지 않는다. 고른 카드와 연결돼 있어도 넣지 않는다 [제안] |

- 근거 줄이 하나도 없고 메모도 없으면 `PipelineError("정리할 근거가 없습니다. 표·문서 카드를 골라 주세요.")` [제안].
- 근거 줄 수 상한을 둔다(예: 300줄) [미정]. 넘으면 `PipelineError("고른 근거가 너무 많습니다. 카드를 줄여 주세요.")`. 잘라서 쓰지 않는다(사용자가 모르는 채 근거가 빠지므로).

### ② compute — 숫자 계산 (코드)

| 입력 | 출력 |
|---|---|
| `lines` | `facts`(`text`, `cite`, `value`, `unit`, `publishedDate`) |

- 단위 변환, 같은 계정의 기간 간 증감·증감률, 같은 계정의 회사 간 차이를 계산한다.
- 프롬프트가 무엇을 물을지 모르므로, 고른 카드 안에서 만들 수 있는 기본 계산만 미리 만든다 [제안]. LLM은 이 `facts`와 `lines`에 있는 숫자만 쓴다.
- 여러 근거로 계산한 사실은 발행일이 가장 늦은 근거를 `cite`로 붙인다(ai-contract K6와 같음).

### ③ write — 정리 글 쓰기 (LLM 1회)

| 입력 | 출력 |
|---|---|
| `lines`, `facts`, `memos`, `links`, `user_prompt`, 캔버스 분기 | `title`, `body`(Markdown), `usedCites[]` |

- 사용자 프롬프트는 **정리 방식 지시로만** 쓴다(9장).
- 글 형식은 프롬프트를 따른다. 프롬프트가 형식을 말하지 않으면 "핵심 요점 3~5개 + 근거" 형식을 쓴다 [제안].
- 사실을 말하는 문장마다 끝에 cite를 붙인다(`… 증가했다 [20260318000532:D320000#r5c1]`). 메모에서 온 의견은 "(메모)"로 표시하고 cite를 붙이지 않는다 [제안].
- 숫자는 `lines`·`facts`에 있는 값만 쓴다. 새로 계산하지 않는다.
- 고른 근거로 답할 수 없는 요청(예: 고른 카드에 없는 회사)은 지어내지 않고 "고른 근거에 없음"이라고 쓴다.
- 지침: `prompts/system.md` + `prompts/write.md`.

### ④ verify — 결과 확인 (코드)

1. 글 속 cite가 `lines`·`facts`의 cite가 아니면 그 cite를 지운다. 지운 수를 `droppedCites`에 더한다.
2. 문장 단위로 숫자를 근거 줄 값·사실과 대조한다. 맞지 않는 숫자가 있는 **문장만** 지우고 위치를 `blankedSentences`에 남긴다 [제안]. 검토처럼 글 전체를 비우면 긴 보고서 초안이 통째로 사라지기 때문이다. 고쳐 쓰지 않는다.
3. 남은 cite마다 `label`, `source`, `publishedDate`를 근거 줄에서 붙여 `cites[]`를 만든다. LLM이 쓴 값을 쓰지 않는다.
4. 글이 모두 지워졌으면 `PipelineError("근거로 확인되는 정리 글을 만들지 못했습니다.")`.
5. `meta`를 채운다.

숫자 검사는 질문 예측의 `numbers`·`unsupported`(`services/agent/prediction/pipeline.py`)를 같이 쓴다 [제안]. 검토 구현과 함께 공용 모듈로 옮기는 것은 그쪽 담당과 합의한다 [합의].

## 7. 호출 계약 초안 [합의]

> 작업 종류·경로·요청 검증은 backend(`libs/job-shell`, research) 담당이다(ai-contract 2.15). 아래는 ai가 필요로 하는 모양의 제안이고, backend와 합의한 뒤 ai-contract에 옮긴다.

### 7.1 작업 종류

- `JobType.SUMMARY = "summary"`, `POST /internal/v1/jobs/summary` → `202 { jobId }`. 상태 조회는 공통(`GET /internal/v1/jobs/{jobId}`).
- 등록: agent의 `register`에 `registry.register(JobType.SUMMARY, summarize)` 한 줄을 더한다(ai 담당).

### 7.2 요청

```json
{
  "summaryRunId": "31",
  "asOfDate": "2026-03-31",
  "userPrompt": "두 회사 감가상각비 추이를 비교해서 예산 회의용 요점으로",
  "selectedCardIds": ["0d9f…", "a12…"],
  "dataVersion": { "id": 3, "duckdbPath": "duckdb/finance-7.duckdb" },
  "allowedDocuments": [
    { "documentId": "17", "documentVersionId": "41", "role": "EVIDENCE", "company": "SKT", "publishedDate": "2026-02-10" }
  ],
  "canvas": { "canvasId": 5, "lastSeq": 120, "quarter": "2026년 1분기", "cards": [], "links": [] }
}
```

| 필드 | 정하는 곳 | 설명 |
|---|---|---|
| `summaryRunId` | research | 멱등 키(C8과 같은 방식) |
| `asOfDate` | research(캔버스 분기에서 계산) | C2. 화면이 보내지 않는다 |
| `userPrompt` | 사용자(필수) | 1~2,000자 [제안]. 빈 값·공백만은 research가 `400`으로 거절. 기본 문구로 채우지 않는다 |
| `selectedCardIds` | 사용자 | 1개 이상, 최대 50개 [제안]. 모두 `canvas.cards`에 있어야 한다(job-shell `422`) |
| `dataVersion` | research | C4와 같음. 없으면 `null` |
| `allowedDocuments` | research | 분석과 같은 규칙(그 캔버스 문서 + 공용 문서, 기준 시점 이전, 준비 끝남). 0개 허용 |
| `canvas` | research(canvas 내부 API 스냅샷) | 캔버스 전체를 싣는다 [제안]. 비교·시각화 카드의 원본 표를 agent가 찾아야 하고, research가 카드 종류별 규칙을 알 필요가 없게 하려는 것이다 |

- `asOfDate`·`allowedDocuments`는 job-shell이 `JobContext`로 고정한다. `userPrompt`는 payload에만 있고 범위를 바꿀 수 없다.

### 7.3 결과 (`result`)

```json
{
  "schemaVersion": 1,
  "summary": {
    "title": "SKT·KT 감가상각비 비교 요점",
    "body": "- SKT 감가상각비는 … 늘었다 [20260318000532:D320000#r5c1]\n- …",
    "cites": [
      { "cite": "[20260318000532:D320000#r5c1]", "cardId": "0d9f…", "label": "감가상각비", "source": "공시", "publishedDate": "2026-03-18" }
    ]
  },
  "meta": {
    "usedCardIds": ["0d9f…", "a12…"],
    "skippedCards": [{ "cardId": "…", "reason": "DASH_NOT_SUPPORTED" }],
    "droppedCites": 0,
    "blankedSentences": 1,
    "dataVersionId": 3,
    "warnings": []
  }
}
```

- `body`는 Markdown이다. 화면은 Markdown을 그리고 cite를 눌러 원본 카드로 이동한다 [합의: frontend].
- job-shell 결과 확인(`jobs/results.py`)에는 `schemaVersion`(정수)·`summary`(객체)를 더한다 [합의: backend].
- research는 저장할 때 `summary.cites[]`를 C6·C9·C10으로 다시 확인한다. 이때 범위는 "허용 문서 + **고른 카드**(비교·시각화는 원본 표)"다 [합의: backend]. 빠진 cite는 `body` 안의 표시만 남고 `cites[]`에서 빠진다.

### 7.4 실패 문구 [제안]

| 상황 | `errorMessage` |
|---|---|
| 근거 줄·메모가 없음 | 정리할 근거가 없습니다. 표·문서 카드를 골라 주세요. |
| 근거 줄 상한 초과 | 고른 근거가 너무 많습니다. 카드를 줄여 주세요. |
| 확인 뒤 글이 모두 지워짐 | 근거로 확인되는 정리 글을 만들지 못했습니다. |
| LLM 호출 실패 | 정리 글을 만들지 못했습니다. 잠시 후 다시 시도해 주세요. |

## 8. AI 정리 카드와 "근거 바뀜" [합의]

ai 영역 밖(canvas·research·frontend)이라 이 문서는 ai가 필요로 하는 것만 적는다. 영역별 이슈로 나눈다.

### 8.1 저장과 카드 [제안]

```mermaid
sequenceDiagram
  participant F as 화면
  participant R as research
  participant C as canvas
  participant A as agent(job-shell)
  F->>R: 정리 실행(canvasId, selectedCardIds, userPrompt)
  R->>C: 스냅샷 조회(권한 확인)
  R->>A: POST /jobs/summary
  F->>R: 작업 폴링
  A-->>R: SUCCEEDED + result
  R->>R: cite 재확인 후 summary_run 저장
  F->>C: add_summary 이벤트(summaryRunId, 위치)
```

- research에 `summary_run`(캔버스 ID, 실행한 사람, `userPrompt`, `selectedCardIds`, 고른 카드의 스냅샷, `lastSeq`, 결과 JSONB, 뺀 cite 수, 만든 시각)을 쌓는다. 고치지 않는다(K7).
- 캔버스에는 새 카드 종류(예: `summary`)를 두고 `summaryRunId`만 담는다. 글 본문은 research에서 읽는다. 결과 권한은 그 캔버스 권한을 따른다(루트 `AGENTS.md` 1장).
- 다시 정리: 같은 `userPrompt`·`selectedCardIds`로 새 `summary_run`을 만들고, 카드의 `summaryRunId`를 새 번호로 바꾼다. 지난 실행은 남는다.

### 8.2 근거 바뀜 판단 [제안]

- 저장할 때 고른 카드마다 "내용 지문"을 남긴다: 카드 종류별 내용 필드(표: `tableId`·`rows`·`cols`·`edits`, 비교·시각화: 원본 표 지문, 문서: `docId`, 메모: `text`, 카드 메모: `memo`)의 해시. 위치(`x`·`y`)는 넣지 않는다.
- 화면(또는 canvas)이 지금 카드의 지문과 비교해 하나라도 다르거나 카드가 지워졌으면 "근거 바뀜"을 띄운다.
- 지문 계산 규칙은 한 곳에서만 정한다(research 저장과 화면 비교가 같은 규칙을 써야 한다). 어디에 둘지는 [합의].
- 활성 재무 데이터 판(`dataVersion`)이 바뀐 것도 "근거 바뀜"으로 볼지 [미정].

## 9. 사용자 프롬프트 다루기

사용자 프롬프트는 이번 정리의 **방식 지시**다. 근거 범위·기준 시점·출력 규칙을 바꾸지 못한다.

- 범위는 코드가 강제한다: LLM 입력에는 고른 카드의 근거 줄만 들어가고, 출력 cite는 ④에서 그 범위로 다시 거른다. 프롬프트가 "다른 자료도 찾아줘"라고 해도 찾을 수단이 없다.
- 시스템 프롬프트(`system.md`)가 우선한다고 적고, 사용자 프롬프트는 사용자 메시지의 `<user_request>` 칸에 따로 넣는다. 근거 데이터(JSON)와 섞지 않는다.
- 프롬프트가 규칙과 충돌하면(예: "숫자는 대충 추정해서 채워줘") 규칙을 따르고, 글 끝에 "요청 중 근거로 할 수 없는 부분"을 한 줄 적는다 [제안].
- 프롬프트는 결과와 함께 저장한다. 업로드 자료가 섞인 근거를 외부 LLM에 보낼 범위는 #290을 따른다.

## 10. 지침 md

```
services/agent/summary/prompts/
├── system.md   역할, 입력의 뜻, 근거 범위 밖 사실·숫자 금지, cite 붙이는 법, 사용자 요청보다 규칙 우선, 한국어, JSON 출력
├── write.md    형식 지시가 없을 때 기본 형식, 보고서 초안·비교·질문 목록 등 형식별 짧은 예(숫자 없는 예), 메모 의견 표시, "고른 근거에 없음" 쓰는 법
└── pick.md     인사이트 주제 고르기(12장 ⓑ): 후보에서만 고르기, 묶는 기준, 제목 쓰는 법(숫자 없이 방향·대비로), 고르지 않을 후보
```

인사이트 해석 글(12장 ⓓ)은 `write.md`를 그대로 쓰고, 고정 프롬프트(12.4)만 사용자 프롬프트 자리에 넣는다.

- 검토(`analysis/prompts/`)의 지침을 가져다 쓰지 않는다. 역할이 다르다(판정 vs 작성).
- 출력 스키마(`title`, `body`, `usedCites`)는 pydantic으로 정하고 호출에 넘긴다. 지침과 다르면 스키마가 맞다.
- 서비스 시작 때 한 번 읽고 내용 해시를 로그에 남긴다(analysis-agent.md 7.1과 같음).

## 11. 코드 위치와 시험 [제안]

- 코드: `services/agent/summary/` (`pipeline.py` 진입 함수 `summarize`, `expand.py`, `compute.py`, `write.py`, `verify.py`, `prompts/`). 인사이트 추천은 같은 폴더의 `insights.py`(진입 함수 `recommend_insights`, ⓐ 후보 찾기·ⓑ 고르기·ⓒ 근거 묶기)이고 ⓓ는 `write.py`·`verify.py`를 그대로 부른다. `analysis/`·`prediction/`과 나란히 두고 서로 import하지 않는다. 공용으로 옮길 것(근거 줄 만들기, 숫자 검사)은 7장의 [합의] 뒤에 옮긴다.
- LLM·retrieval은 질문 예측처럼 함수로 주입한다(`Callable[[messages, json_schema], Any]`).
- 시험(pytest, 가짜 LLM·가짜 retrieval, `services/agent/tests/`):
  - 결과가 7.3 모양이다.
  - 프롬프트가 LLM 입력의 `<user_request>` 칸에 그대로 들어간다.
  - 고르지 않은 카드의 줄이 LLM 입력에 없다. 비교 카드를 고르면 원본 표 셀이 들어간다.
  - 기준 시점 이후 공시 셀·문서가 입력에 없다.
  - 가짜 LLM이 지어낸 cite는 지워지고 `droppedCites`가 는다.
  - 틀린 숫자가 든 문장만 지워지고 `blankedSentences`가 는다.
  - 근거가 없거나 상한을 넘으면 정해진 `PipelineError` 문구가 나온다.
  - 인사이트 추천: 고정 지표 값으로 후보 점수와 순서가 정해진 값으로 나온다(ⓐ). 가짜 LLM이 후보에 없는 ID를 고르면 버린다(ⓑ). 기준 시점 이후 공시·뉴스가 후보·근거에 없다. 후보가 없으면 빈 결과로 성공한다.

## 12. 인사이트 탭: 최근 분기 인사이트 추천

### 12.1 목적과 범위

인사이트 탭(`GET /api/v1/insights`, 화면 명세 4.3)은 "이번 분기 3사에서 무엇이 눈에 띄는가"를 카드 몇 장으로 보여 준다. 지금은 화면 목업(`data.json`의 `analysis.insights`)에 사람이 쓴 글이다. 예: "3사 중 SKT만 1분기 영업이익이 줄었음"(개념 `opi`·`da`·`comm`, 근거 뉴스 3건).

이것을 에이전트가 만든다.

1. **찾기**: 최근 분기 3사 재무 지표에서 눈에 띄는 변화를 코드로 찾는다.
2. **추천**: LLM이 그중 인사이트로 띄울 주제를 고르고, 관련 지표를 묶고, 제목을 붙인다.
3. **정리**: 주제마다 근거 묶음(3사 지표 값 + 근거 뉴스)을 만들고, 1~11장의 정리 단계(③ write, ④ verify)로 AI 정리 카드를 만든다.

- 사용자 요청마다가 아니라 **분기 데이터가 바뀔 때 한 번** 미리 만든다(12.5). 모든 사용자가 같은 결과를 본다.
- 공용 자료(공시, 수집한 뉴스·IR)만 쓴다. 업로드한 사내 자료는 쓰지 않는다. 사용자마다 볼 수 있는 자료가 달라 공용 결과에 넣을 수 없다 [제안].
- 캔버스 개념과 겹치는 순으로 카드를 정렬하는 것은 지금처럼 화면이 한다. 에이전트는 "분기 전체에서 무엇이 중요한가"까지만 정한다.

### 12.2 흐름

```mermaid
flowchart LR
  classDef io fill:#ffffff,stroke:#94a3b8,color:#334155
  classDef db fill:#fffbeb,stroke:#f59e0b,color:#b45309
  classDef code fill:#eff6ff,stroke:#3b82f6,color:#1d4ed8
  classDef llm fill:#f5f3ff,stroke:#8b5cf6,color:#6d28d9

  START([입력<br/>대상 분기 · 데이터 판]):::io
  FIND[(ⓐ find<br/>후보 찾기<br/>retrieval 지표 조회)]:::db
  PICK[ⓑ pick<br/>주제 고르기 · 묶기 · 제목]:::llm
  BUNDLE[(ⓒ bundle<br/>근거 묶기<br/>retrieval 문서 검색)]:::db
  WRITE[ⓓ write · verify<br/>주제마다 정리 글<br/>6장 ③ · ④]:::llm
  END([인사이트 목록]):::io

  START --> FIND --> PICK --> BUNDLE --> WRITE --> END
```

LLM 호출은 ⓑ 1번 + 주제 수(K)만큼 ⓓ다. K는 3~5개 [제안].

### 12.3 단계별 입출력

#### ⓐ find — 후보 찾기 (코드 + retrieval)

| 입력 | 출력 |
|---|---|
| `quarter`(대상 분기), `ctx.as_of_date`, `data_version` | `candidates[]` (최대 15개 [제안]) |

- 대상 분기: 요청의 `quarter`. 정하지 않았으면 3사 모두 `as_of_date` 이전에 실적 공시가 나온 가장 최근 분기 [제안]. 한 회사라도 없으면 그 분기는 쓰지 않는다(3사 비교가 인사이트의 기본이므로).
- 값: retrieval 지표 조회(`POST /internal/v1/financials/metrics`, #265에서 구현됨)로 3사의 대상 분기·전 분기·전년 동기 값을 읽는다. 지표는 화면 명세 4.4 표의 손익·현금흐름 지표(`rev`, `op`, `ni`, `fee`, `dep`, `pay`, `capex`, `cfo` 등)다. `as_of_date`를 넘겨 그 이후 공시 값을 받지 않는다.
- 후보 규칙(모두 코드). 지표 하나(또는 지표 둘의 관계)마다 아래 신호를 계산한다.

| 신호 | 뜻 | 예 |
|---|---|---|
| `diverge` | 한 회사만 방향이 다르다(전년 동기 대비) | 3사 중 SKT만 영업이익 감소 |
| `big_move` | 증감률이 그 회사의 지난 8분기 증감률 분포에서 크게 벗어난다 | KT 지급수수료가 평소보다 크게 증가 |
| `rank_change` | 3사 순위가 바뀌었다 | CapEx 순위 역전 |
| `driver` | 이익 지표의 변화를 비용 지표 하나가 대부분 설명한다(같은 회사, 같은 기간 차이의 비율) | 감가상각비 감소가 영업이익 개선의 대부분 |

- 점수 = 신호별 가중치 × 크기(증감률 절댓값 등). 가중치는 설정 값으로 둔다 [제안]. 같은 지표의 신호는 한 후보로 합친다.
- 후보마다 `facts`(3사 `cur`·`prv`, 증감, 증감률, 단위 십억원)와 그 값의 cite(`tableId` 셀. 계산한 4분기 값은 `derived.inputs`의 표 셀 둘)를 붙인다. 숫자는 모두 여기서 정해지고 이후 바뀌지 않는다.
- 값이 빈 칸(`missing`)이 있는 지표는 그 회사 칸을 비우고, 비교가 성립하지 않으면(두 회사 이상 빔) 후보에서 뺀다.

```json
{ "id": "k3", "signal": ["diverge", "driver"], "score": 0.82,
  "metrics": ["op", "dep", "fee"], "companies": ["SKT", "KT", "LGU+"], "period": "2026Q1",
  "facts": [{ "metric": "op", "company": "SKT", "cur": 512.3, "prv": 534.1, "chg": -4.1, "unit": "십억원", "cite": "[…#r7c0]" }] }
```

#### ⓑ pick — 주제 고르기 (LLM 1회)

| 입력 | 출력 |
|---|---|
| `candidates[]`(점수 순, `facts` 포함), 지표 이름 | `topics[]`: `{ candidateIds[], title, concepts[], query }` |

- 후보에서만 고른다. 후보에 없는 ID는 코드가 버린다.
- 관련 후보를 한 주제로 묶을 수 있다(예: `op` diverge + `dep`·`fee` driver → "SKT만 영업이익 감소"). 묶는 이유는 같은 회사·같은 인과 방향이다.
- **점수 순서를 따르되, 같은 이야기가 반복되지 않게 고른다.** 이 단계를 LLM에 맡기는 이유다. 점수만으로 고르면 "영업이익 감소"와 "순이익 감소" 같은 같은 이야기가 두 장 나온다.
- `title`은 숫자 없이 방향·대비로 쓴다(예: "3사 중 SKT만 영업이익이 줄었음"). 숫자는 ⓓ 글과 사실 표에 있다. 제목에 숫자가 있으면 코드가 그 주제를 버린다.
- `concepts`는 화면 개념 ID(`opi`, `da` 등)이고 코드가 주는 목록 안에서만 고른다(analysis-agent.md P8과 같은 원본 문제).
- `query`는 ⓒ 뉴스 검색어다.
- 지침: `prompts/pick.md`.

#### ⓒ bundle — 근거 묶기 (코드 + retrieval)

| 입력 | 출력 |
|---|---|
| 주제 하나, 그 주제 후보의 `facts`, `ctx` | 주제의 근거 줄(5.2 모양), `news[]`(문서 버전 번호), `tables[]` |

- 지표 근거 줄: 후보 `facts`의 cite·값을 그대로 근거 줄로 만든다.
- 뉴스·IR 근거 줄: retrieval 문서 검색(`POST /mcp/v1/documents/search`)에 `query`, `as_of_date`, 허용 문서(공용 문서 중 대상 분기 시작일 ~ `as_of_date` 발행, 12.5)를 넘겨 상위 5개 조각을 받는다 [제안]. 주제 회사가 아닌 문서는 버린다.
- 뉴스가 하나도 없으면 지표 근거만으로 쓴다. 다른 기간·전체 문서로 넓히지 않는다(루트 `AGENTS.md` 4장).
- `tables[]`: 근거 줄의 `tableId` 목록. 캔버스로 끌어올 때 함께 올릴 3사 표다(화면 명세 4.3 `tables[]`).

#### ⓓ write · verify — 주제마다 정리 글 (6장 ③ · ④)

- 6장 ③·④를 그대로 쓴다. 입력은 ⓒ의 근거 줄이고, 사용자 프롬프트 자리에 고정 프롬프트(12.4)를 넣는다.
- 결과 하나가 AI 정리 카드 하나다(7.3 `summary` 모양 그대로).
- ④에서 글이 모두 지워진 주제는 버린다. 남은 주제가 없으면 빈 목록으로 성공한다(지난 결과를 그대로 두는지는 12.5).

### 12.4 고정 프롬프트 [제안]

```
이 분기에 3사에서 눈에 띄는 변화를 투자자 관점에서 해석한다.
무엇이 바뀌었는지, 근거 지표와 뉴스로 보아 왜 바뀌었는지, 다음 분기 예산 검토에서 쟁점이 될 점을 2~4문장으로 쓴다.
```

- 코드에 상수로 두고, 바꾸면 결과에 지침 해시와 함께 남는다(10장).
- 화면 목업의 글 길이(2~3문장)에 맞춘다.

### 12.5 실행 시점과 계약 [합의]

| 항목 | 제안 |
|---|---|
| 작업 종류 | `JobType.INSIGHT = "insight"`, `POST /internal/v1/jobs/insight`. 요청에 캔버스·사용자 프롬프트가 없어 `SUMMARY`와 요청 모양이 다르므로 나눈다 |
| 요청 | `insightRunId`(멱등 키), `asOfDate`, `quarter`(없으면 ⓐ 규칙), `dataVersion`(필수, 없으면 실행하지 않음), `allowedDocuments`(공용 문서만) |
| 결과 | `{ schemaVersion: 1, quarter, insights: [{ id, title, concepts[], score, signals[], facts[], news[], tables[], summary }], meta }`. `summary`는 7.3 `summary` 그대로 |
| 누가 언제 시작 | research가 ① 재무 데이터 적재가 성공해 활성 판이 바뀐 뒤 ② 뉴스 수집이 끝난 뒤(하루 한 번) 시작한다 [제안]. 사용자 화면 요청으로는 시작하지 않는다 |
| `asOfDate` | 시작하는 날(서버 날짜). 결과에 남겨 "언제까지의 자료로 만든 인사이트인지" 보인다 |
| 저장 | research `insight_run`에 결과를 쌓는다(고치지 않음, K7). `GET /api/v1/insights`는 가장 최근 성공한 실행을 돌려준다. 새 실행이 실패하거나 빈 목록이면 지난 성공 결과를 계속 보인다 [제안] |
| 화면 응답 | 화면 명세 4.3의 `id`, `title`, `concepts`, `ai`(= `summary.body`), `news`, `facts`, `tables`에 그대로 대응한다. `ai`가 Markdown·cite를 가지므로 화면은 cite를 눌러 근거로 갈 수 있다 |

- 분석 화면의 AI 인사이트(분석 결과 `insights[]`)와는 다르다. 그쪽은 검토 결과이고 바꾸지 않는다. 검토가 인사이트 탭 결과를 쓰려면 기준 시점이 같은지 확인해야 해서, MVP에서는 잇지 않는다 [제안].

### 12.6 캔버스로 끌어오기

- 인사이트 카드를 캔버스에 놓으면 화면은 `tables[]`의 3사 표 카드와 AI 정리 카드(`summary`, 8.1)를 함께 올린다 [합의: frontend·canvas].
- 올라간 AI 정리 카드는 인사이트 실행의 결과를 가리키고, 고른 카드는 함께 올라간 표 카드다. 그 뒤로는 일반 AI 정리 카드와 같다. 사용자가 표를 고치면 "근거 바뀜"이 뜨고, 다시 정리하면 고정 프롬프트(또는 사용자가 바꾼 프롬프트)로 6장 흐름을 탄다.
- 캔버스의 기준 시점이 인사이트 `asOfDate`보다 이르면(지난 분기 캔버스) 끌어올 수 없게 한다 [제안]. 그 캔버스의 분석에 미래 자료가 섞이지 않게 하려는 것이다.

### 12.7 실패로 보는 것

- 후보에 없는 지표·회사가 주제가 된다.
- 제목이나 글에 `facts`·근거 줄에 없는 숫자가 있다.
- 기준 시점 이후 공시·뉴스, 사내 업로드 자료가 근거에 들어간다.
- 같은 이야기가 두 장 이상 나온다(사람이 결과를 보고 판단. 시험에서는 고정 후보로 확인).

## 13. 선행 조건

검토와 같은 선행 조건을 공유한다(analysis-agent.md 8장 P1~P4, P6, P7). 정리 쪽에만 있는 것:

| # | 내용 | 막히는 곳 | 담당 |
|---|---|---|---|
| S1 | `JobType.SUMMARY`, 요청 모델, 결과 확인 | 등록 전체 | backend(job-shell) |
| S2 | `summary_run` 저장, 실행 API, cite 재확인 범위(고른 카드) | 결과 저장 | backend(research) |
| S3 | AI 정리 카드 종류(`summary`)와 이벤트 | 카드 표시 | backend(canvas) + frontend |
| S4 | 카드 고르기·프롬프트 입력·다시 정리·근거 바뀜 UI | 사용자 흐름 | frontend |
| S5 | 근거 바뀜 지문 계산 위치 | 8.2 | backend + frontend |
| S6 | `JobType.INSIGHT`, `insight_run` 저장, 실행 시점(적재·뉴스 수집 뒤), `GET /api/v1/insights` 연결 | 12.5 | backend(job-shell, research) |
| S7 | 뉴스 수집과 문서 연결(#322). 없으면 인사이트 글이 지표 근거만으로 쓰인다 | 12.3 ⓒ | ai(ingest) |
| S8 | 화면 개념 ID와 지표 ID(`op`·`dep` 등)의 대응표 위치 | 12.3 ⓑ | ai + frontend |
| S9 | 인사이트 카드를 끌어올 때 표 카드와 AI 정리 카드를 함께 올리기 | 12.6 | frontend + backend(canvas) |

S1~S9 전에도 파이프라인과 지침은 가짜 LLM·가짜 retrieval과 화면 목업 데이터(`services/frontend/src/local/data.json`)로 만들 수 있다.

## 14. 남은 결정

| 항목 | 상태 | 정할 곳 |
|---|---|---|
| 고른 카드와 연결된(고르지 않은) 카드를 넣을지 | [제안: 넣지 않음] | 이 문서 검토 |
| 근거 줄 상한, 카드 수 상한, 프롬프트 길이 | [미정] | 구현 이슈 |
| 형식 지시가 없을 때 기본 형식 | [제안] | 이 문서 검토 |
| 숫자가 틀린 문장만 지울지, 글 전체를 비울지 | [제안: 문장만] | 이 문서 검토 |
| LLM 공급자·모델 | [미정] | 질문 예측과 같은 설정. 구현 이슈 |
| 형식 프리셋 버튼(요점·보고서 초안·질문 목록) | [미정] | frontend와 |
| 데이터 판 변경을 근거 바뀜으로 볼지 | [미정] | 8.2 |
| 호출 계약(7장)과 저장·카드(8장) | [합의] | backend·frontend 담당 |
| 업로드 자료의 외부 LLM 전송 범위 | [미정] | #290 |
| 인사이트 후보 신호·가중치, 후보 수(15)·주제 수(3~5) | [제안] | 구현 이슈. 지난 분기 데이터로 결과를 보고 조정 |
| 인사이트 실행 시점(적재 뒤·뉴스 수집 뒤) | [제안] | backend와 |
| 새 실행이 빈 목록일 때 지난 결과를 계속 보일지 | [제안: 계속 보임] | backend·frontend와 |
| 인사이트에 업로드 자료를 쓰지 않는 것 | [제안] | 이 문서 검토 |
| 지난 분기 캔버스에 인사이트 끌어오기를 막을지 | [제안: 막음] | frontend와 |
