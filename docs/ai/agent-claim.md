# AI 정리(`SUMMARY`) 에이전트 설계

> 이슈 #316. 캔버스에서 고른 근거 카드와 사용자 프롬프트로 정리 글을 만드는 에이전트의 흐름, 호출 계약 초안, 지침 md 구성을 정한다.
> 검토는 [agent-analysis.md](agent-analysis.md), 질문 예측은 [agent-prediction.md](agent-prediction.md)를 따른다. 이 문서는 그 둘을 바꾸지 않는다.
> 인사이트 탭의 최근 분기 인사이트 추천(`#323`)은 별도 이슈로 분리한다. 추후 추천 기능에서 이 에이전트의 ③·④ 단계를 재사용할 수 있도록 파이프라인을 독립적으로 유지한다.
>
> 표시: **[결정]** 이슈 담당자가 정함, **[제안]** 문서 작성 때 정한 것(검토 중 바꿀 수 있음), **[고정]** 다른 영역의 계약이나 루트 규칙으로 이미 정해짐, **[미정]** 정하지 않음, **[합의]** 다른 영역 담당과 정해야 함.

## 1. 목적

사용자가 캔버스에 모은 근거 중 일부를 골라, 원하는 방식으로 글을 정리하게 돕는다.

1. 캔버스에서 근거 카드를 여러 장 고른다.
2. 프롬프트에 "이 근거를 어떻게 쓸지"를 적는다. 예: "두 회사 영업이익 추이를 비교해 요점만", "예산 검토 회의용 보고서 초안", "회의에서 물을 질문 목록으로".
3. **정리하기**를 누르면 정리 글이 담긴 카드(AI 정리 카드)가 캔버스에 생긴다.
4. 고른 근거 카드나 재무 데이터 판이 나중에 바뀌면 AI 정리 카드에 "근거 바뀜"이 뜨고, **다시 정리**를 누르면 같은 프롬프트로 새로 만든다.

검토가 "캔버스 전체가 근거로 뒷받침되는가"를 판정한다면, 정리는 "사용자가 고른 근거로 사용자가 원하는 글을 쓴다". 판정하지 않고, 근거를 더 찾지 않는다.

## 2. 목표와 범위

### 2.1 목표

1. 고른 카드에서만 근거 줄을 만들고, 그 안에서만 글을 쓴다.
2. 글 형식(요점, 보고서 초안, 비교표, 질문 목록 등)은 프롬프트가 정한다. 형식을 코드로 고정하지 않는다 [제안].
3. 글 속 문장마다 근거 ID(cite)를 붙이고, cite와 숫자를 코드로 확인한다.
4. 실행마다 결과를 새로 쌓고, 입력한 프롬프트와 고른 카드도 함께 남긴다 [고정](이슈 #316, 루트 `AGENTS.md` 4장).

### 2.2 하지 않는 것

- **근거 검색(retrieval 문서 검색)**: 고른 카드 밖의 자료를 찾아 넣지 않는다 [제안]. 사용자가 캔버스에서 고른 범위가 곧 근거 범위다. 근거가 부족하면 글에 "고른 근거로는 알 수 없음"이라고 쓴다.
- **인사이트 탭 추천**: 최근 분기 인사이트 자동 추천은 별도 이슈(`#323`)로 분리한다 [결정].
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
| K1 | 파이프라인 함수는 `(JobContext, payload) -> dict`. 기준 시점·허용 문서·데이터 판은 `JobContext`에서만 읽고, retrieval 범위 헤더는 `ctx.retrieval_scope_headers()`로 만든다. 사용자에게 보일 실패는 `PipelineError` | `libs/job-shell/job_shell/jobs/pipeline.py` (#332) | [고정] |
| K2 | 기준 시점은 캔버스 분기의 마지막 날이고 서버(research)가 계산한다. 걸러서 비어도 전체 문서로 되돌리지 않는다 | ai-contract 2.14 C2·C9, 루트 `AGENTS.md` 4장 | [고정] |
| K3 | 근거 ID는 표 셀 `[{tableId}#r{행}c{열}]`(`D8xxxx`·`U8xxxx` 포함), 문서 `[doc:{documentVersionId}]`, 문서 수치 `[doc:{id}#f{번호}]`. 뉴스 `[news:{articleId}]`는 `api-spec.md` 3.9 제안 단계 | api-spec.md 1.1·3.9, ai-contract C10 | [고정] |
| K4 | 숫자 계산과 단위 변환은 코드가 한다 | 루트 `AGENTS.md` 4장 | [고정] |
| K5 | agent는 DuckDB·ChromaDB를 직접 열지 않는다. retrieval FastMCP(`/mcp`)를 거친다 | 루트 `AGENTS.md` 3장, `services/retrieval/README.md` (#300) | [고정] |
| K6 | 결과 저장·근거 범위 재확인(C6·C9·C10)은 research가 한다 | ai-contract 2.14, 2.15 | [고정] |
| K7 | 결과는 고치지 않고 새로 쌓는다 | 루트 `AGENTS.md` 4장 | [고정] |
| K8 | `ANALYSIS`·`PREDICTION`과 다른 새 작업 종류(`SUMMARY`)로 둔다 | 이슈 #316 | [결정] |

## 4. 방법 선택

| 방법 | 내용 | 장점 | 단점 |
|---|---|---|---|
| **A. 코드 → LLM 한 번 → 코드** | 근거 줄 만들기(코드) → 글 쓰기(LLM 1회) → 확인(코드) | 호출 1번이라 빠르고 싸다. 테스트가 쉽다. 되돌아가는 흐름이 없다 | 아주 긴 보고서는 한 번에 쓰기 어렵다 |
| B. LangGraph(검토와 같은 방식) | 단계를 노드로 | 검토와 방식이 같다 | 되돌아가는 흐름이 없어 그래프의 이점이 없다. 의존성만 늘어난다 |
| C. 도구 호출 에이전트 | LLM이 검색·계산 도구를 부른다 | 유연하다 | 근거 범위를 "고른 카드"로 묶기 어렵다(2.3). 결과가 매번 달라 테스트가 어렵다 |

**A를 쓴다 [제안].** 검색과 다시 찾기가 없으므로 일반 파이썬 함수 네 개(`expand` → `compute` → `write` → `verify`)로 충분하다. 긴 보고서(개요 → 절마다 쓰기)가 필요해지면 그때 ③을 두 단계로 나눈다.

## 5. 흐름

### 5.1 전체 모양

```mermaid
flowchart LR
  classDef io fill:#ffffff,stroke:#94a3b8,color:#334155
  classDef db fill:#fffbeb,stroke:#f59e0b,color:#b45309
  classDef code fill:#eff6ff,stroke:#3b82f6,color:#1d4ed8
  classDef llm fill:#f5f3ff,stroke:#8b5cf6,color:#6d28d9

  START([입력<br/>고른 카드 · 프롬프트]):::io
  EXPAND[(① expand<br/>고른 카드 펼치기<br/>retrieval MCP)]:::db
  CALC[② compute<br/>숫자 계산]:::code
  WRITE[③ write<br/>정리 글 쓰기]:::llm
  CHECK[④ verify<br/>cite · 숫자 확인]:::code
  END([결과 JSON]):::io

  START --> EXPAND --> CALC --> WRITE --> CHECK --> END
```

- ①②④는 코드, ③만 LLM이다. LLM 호출은 실행마다 1번이다(출력 형식 오류 시 `call_json` 1회 재시도).
- ①은 검토(`services/agent/analysis/nodes/expand.py`)와 같은 규칙으로 근거 줄을 만든다. 다른 점은 **고른 카드만** 펼친다는 것이다(6장).

### 5.2 근거 줄

검토의 근거 줄(`analysis/nodes/expand.py`)과 같은 모양을 쓴다 [제안]. 두 에이전트가 같은 cite·발행일·기간 규칙을 갖게 하려는 것이다.

```json
{
  "cite": "[20260318000532:D320000#r5c1]",
  "cardId": "0d9f…",
  "source": "공시",
  "company": "SKT",
  "tags": ["depreciation"],
  "label": "감가상각비",
  "period": "2025Q4",
  "value": 590.7,
  "unit": "십억원",
  "edited": false,
  "text": null,
  "publishedDate": "2026-03-18",
  "basis": "연결",
  "row": 5,
  "col": 1,
  "months": 3
}
```

- LLM에는 `cite`, `cardId`, `source`, `company`, `label`, `period`, `value`, `unit`, `edited`, `text`, `basis`만 보인다.
- `publishedDate`, `row`, `col`, `months`, `tags`는 코드(② compute, ④ verify)만 쓴다.

## 6. 단계별 입출력

### ① expand — 고른 카드 펼치기 (코드 + retrieval MCP)

| 입력 | 출력 |
|---|---|
| `payload.canvas`, `payload.selected_card_ids`, `payload.allowed_documents`, `payload.data_version`, `ctx` | `lines`, `memos`, `links`, `expanded_source_card_ids`, `skipped`, `warnings` |

최신 캔버스 카드 구조(`docs/frontend/canvas-cards.md`, D29~D35)에 맞춰 고른 카드를 아래와 같이 처리한다. retrieval 호출 시 범위 헤더는 `ctx.retrieval_scope_headers()`만 사용한다.

| 고른 카드(`kind`) | 처리 |
|---|---|
| `table` | retrieval MCP `get_filing_table` 호출. 고른 `rows`·`cols`의 셀마다 근거 줄 생성. `publishedDate ≤ as_of_date`이고 `quarter_end(period) ≤ as_of_date`인 값만(C9). `edits`가 있으면 수정값을 쓰고 `edited: true`. 단위는 십억원으로 변환(`to_bil`). `data_version`이 없으면 건너뛰고 `NO_DATA_VERSION` |
| `compare` (구 `chart` 포함, D35) | `sources`에 적힌 **원본 `table` 카드의 셀로 근거 줄을 만든다** [제안]. 원본 표 카드를 따로 고르지 않아도 된다. 펼친 원본 표 ID는 `expanded_source_card_ids`에 기록한다. 원본이 사라졌으면 건너뛰고 `SOURCE_MISSING` |
| `doc` | `ctx.allowed_document_version_ids`에 있으면 근거 줄 생성. 업로드 문서는 `analysis/retrieval.py`의 `uploaded_document_source`(MCP `read_uploaded_document`)를 쓰고, `DocFigure.index`로 원본 수치 번호를 유지하며 `skipped_figures`는 `warnings`에 남긴다. 공용 문서(`dart`·`ir`·`prelim`)·미준비 문서는 `CardSkipped`로 건너뛴다(공용 문서 원문 펼치기는 추후 확장). 허용 목록 밖이면 `DOC_NOT_ALLOWED` |
| `dash` | 원본 표 카드를 저장하지 않으므로 건너뛰고 `DASH_NOT_SUPPORTED`(검토와 같음) |
| `summary` | AI 정리 카드를 다시 근거로 고르는 것은 환각 증폭과 순환을 막기 위해 건너뛰고 `SUMMARY_NOT_SUPPORTED` [제안] |
| `memo`, 고른 카드의 카드 메모(`memo`) | 근거 줄이 아니다. `memos`(사용자 메모)로 넘긴다. 글의 관점·맥락으로만 쓰고 cite 대상이 아니다 |
| 고른 카드끼리의 연결(`links`)과 선 메모 | 양 끝이 모두 고른 카드(또는 펼친 원본 표)에 속하는 연결만 `links`로 넘긴다. 카드 사이 관계를 글에 반영할 때 쓴다 |
| 고르지 않은 카드 | 읽지 않는다. 고른 카드와 연결돼 있어도 넣지 않는다 [제안] |

- 근거 줄이 하나도 없고 메모도 없으면 `PipelineError("정리할 근거가 없습니다. 표·문서 카드를 골라 주세요.")` [제안].
- 근거 줄 수 상한을 둔다(**300줄** [제안]). 넘으면 `PipelineError("고른 근거가 너무 많습니다. 카드를 줄여 주세요.")`. 잘라서 쓰지 않는다(사용자가 모르는 채 근거가 빠지므로).

### ② compute — 숫자 계산 (코드)

| 입력 | 출력 |
|---|---|
| `lines`, 고른 카드 목록 | `facts`(`text`, `cite`, `value`, `unit`, `publishedDate`) |

프롬프트가 무엇을 물을지 모르므로, 고른 카드 안에서 코드로 안전하게 만들 수 있는 기본 계산을 미리 만든다. LLM은 `lines`와 이 `facts`에 있는 숫자만 쓴다.

1. **기간 간 증감·증감률**: `analysis/nodes/expand.py`(#434)와 같은 규칙으로, 같은 `table` 카드 내에서 **`months`(3개월·누적·시점)와 `unit`이 같고 `period`가 다른 열끼리만** **반올림 전 원본값(`raw`, `rawUnit`)**으로 증감·증감률을 계산한다. 3개월 값과 누적 값을 섞지 않는다.
2. **회사 간 차이**: 고른 카드들에 같은 표준 계정(`analysis/retrieval.py` `METRICS` ID 기준: `rev`, `op`, `dep`, `fee`, `pay` 등, D29) + 같은 `period`·`months`·`basis`(연결/별도)·`unit`을 가진 회사가 2곳 이상 있으면 원본값(`raw`) 기준으로 회사 간 차이를 계산한다 [제안].
3. 여러 근거로 계산한 사실은 발행일이 가장 늦은 근거를 `cite`로 붙인다(ai-contract K6와 같음).

### ③ write — 정리 글 쓰기 (LLM 1회)

| 입력 | 출력 |
|---|---|
| `lines`, `facts`, `memos`, `links`, `user_prompt`, 캔버스 분기 | `title`, `body`(Markdown), `usedCites[]` |

- `analysis/llm.py`의 `call_json` 패턴(Pydantic 검증 + 실패 시 사유를 알려 1회 재시도)과 `prediction/llm.py`의 OpenAI `json_schema` 공급자를 따른다.
- 사용자 프롬프트는 **정리 방식 지시로만** 쓴다(9장).
- 글 형식은 프롬프트를 따른다. 프롬프트가 형식을 말하지 않으면 "핵심 요점 3~5개 + 근거" 형식을 쓴다 [제안].
- 사실을 말하는 문장마다 끝에 cite를 붙인다(`… 증가했다 [20260318000532:D320000#r5c1]`). 메모에서 온 의견은 `(메모)`로 표시하고 cite를 붙이지 않는다 [제안].
- 숫자는 `lines`·`facts`에 있는 값만 쓴다. 새로 계산하지 않는다.
- 고른 근거로 답할 수 없는 요청(예: 고른 카드에 없는 회사)은 지어내지 않고 "고른 근거에 없음"이라고 쓴다.
- 지침: `prompts/system.md` + `prompts/write.md`.

### ④ verify — 결과 확인 (코드)

1. **cite 검증**: `body` 속 cite가 `lines`·`facts`의 cite가 아니면 그 cite를 지운다. 지운 수를 `droppedCites`에 더한다.
2. **숫자 검증**: `prediction.pipeline.numbers`·`unsupported`(#364 기간 매칭 포함)와 `analysis/nodes/verify.py`의 `_for_check`(cite 제거 + 금액·개수 단위 뒤 조사 띄우기)를 확장해 문장(또는 마크다운 리스트 항목·표 행) 단위로 검사한다.
   - **기간 매칭 & 마크다운 구조 처리**: 번호 목록 접두사(`1. `, `2. `)와 헤더 번호(`## 1.`)는 검사에서 제외하되, 본문의 분기·연도 표기(`4Q25`, `2026년 1분기` 등)는 보존해 **기간 바꿔치기(예: `4Q24` 값을 `4Q25` 값으로 기재)**를 차단한다(#364).
   - **허용 숫자 집합**: 사실 문장은 `lines`(기간 포함)와 `facts`에 나온 숫자만 허용한다. `(메모)` 표시가 붙은 문장에 한해 `memos` 텍스트의 숫자도 허용한다 [제안].
   - 맞지 않는 숫자가 있는 **문장(또는 리스트 항목·표 행)만** 지우고 지운 수를 `blankedSentences`에 남긴다 [제안]. 검토처럼 글 전체를 비우면 긴 보고서 초안이 통째로 사라지기 때문이다. 고쳐 쓰지 않는다.
3. **cite 메타 채우기**: 남은 cite마다 `cardId`, `label`, `source`, `publishedDate`를 코드가 근거 줄에서 붙여 `cites[]`를 만든다. LLM이 쓴 값을 쓰지 않는다.
4. 글이 모두 지워졌으면 `PipelineError("근거로 확인되는 정리 글을 만들지 못했습니다.")`.
5. `meta`를 채운다.

## 7. 호출 계약 초안 [합의]

> 작업 종류·경로·요청 검증은 backend(`libs/job-shell`, research) 담당이다(ai-contract 2.15). 아래는 ai가 필요로 하는 모양의 제안이고, backend와 합의한 뒤 ai-contract에 옮긴다.

### 7.1 작업 종류

- `JobType.SUMMARY = "summary"`, `POST /internal/v1/jobs/summary` → `202 { jobId }`. 상태 조회는 공통(`GET /internal/v1/jobs/{jobId}`).
- 등록: `analysis/register.py`(#357)와 같은 패턴으로 `summary/register.py`를 두고, 통합 엔트리포인트(`prediction.register:register`)에서 `registry.register(JobType.SUMMARY, ...)`를 호출한다(ai 담당, S1 선행).

### 7.2 요청

```json
{
  "summaryRunId": "31",
  "asOfDate": "2026-03-31",
  "userPrompt": "두 회사 감가상각비 추이를 비교해서 예산 회의용 요점으로",
  "selectedCardIds": ["0d9f…", "a12…"],
  "dataVersion": { "id": 3, "duckdbPath": "duckdb/finance-7.duckdb", "embed": null },
  "allowedDocuments": [
    {
      "documentId": "17",
      "documentVersionId": "41",
      "docVersion": null,
      "role": "EVIDENCE",
      "company": "SKT",
      "publishedDate": "2026-02-10"
    }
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
| `dataVersion` | research | C4와 같음(`id`, `duckdbPath`, `embed?`). 없으면 `null` |
| `allowedDocuments` | research | 분석과 같은 규칙(그 캔버스 문서 + 공용 문서, 기준 시점 이전, 준비 끝남). 공용 문서는 `docVersion` 포함(#332). 0개 허용 |
| `canvas` | research(canvas 내부 API 스냅샷) | 캔버스 전체를 싣는다 [제안]. 비교 카드의 원본 표를 agent가 찾아야 하고, research가 카드 종류별 규칙을 알 필요가 없게 하려는 것이다 |

- `asOfDate`·`dataVersion`·`allowedDocuments`는 job-shell이 `JobContext`로 고정한다. `userPrompt`는 payload에만 있고 범위를 바꿀 수 없다.

### 7.3 결과 (`result`)

```json
{
  "schemaVersion": 1,
  "summary": {
    "title": "SKT·KT 감가상각비 비교 요점",
    "body": "- SKT 감가상각비는 … 늘었다 [20260318000532:D320000#r5c1]\n- …",
    "cites": [
      {
        "cite": "[20260318000532:D320000#r5c1]",
        "cardId": "0d9f…",
        "label": "SKT 감가상각비 590.7십억원",
        "source": "공시",
        "publishedDate": "2026-03-18"
      }
    ]
  },
  "meta": {
    "usedCardIds": ["0d9f…", "a12…"],
    "expandedSourceCardIds": ["0d9f…"],
    "skippedCards": [{ "cardId": "…", "reason": "DASH_NOT_SUPPORTED" }],
    "droppedCites": 0,
    "blankedSentences": 1,
    "dataVersionId": 3,
    "warnings": []
  }
}
```

- `body`는 Markdown이다. 화면은 Markdown을 그리고 cite를 눌러 원본 카드로 이동한다 [합의: frontend].
- `meta.expandedSourceCardIds`는 `compare` 카드에서 실제로 펼친 원본 `table` 카드 ID 목록이다. research가 C6·C10 cite 재확인을 할 때 별도로 카드 그래프를 다시 탐색하지 않고 `usedCardIds ∪ expandedSourceCardIds` 범위로 검증할 수 있게 한다 [합의: backend].
- job-shell 결과 확인(`jobs/results.py`)에는 `JobType.SUMMARY: {"schemaVersion": int, "summary": dict}`를 더한다 [합의: backend].
- research는 저장할 때 `summary.cites[]`를 C6·C9·C10으로 다시 확인한다. 빠진 cite는 `body` 안의 표시만 남고 `cites[]`에서 빠진다.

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
  R->>A: POST /internal/v1/jobs/summary
  F->>R: 작업 폴링
  A-->>R: SUCCEEDED + result
  R->>R: cite 재확인 후 summary_run 저장
  F->>C: add_summary 이벤트(summaryRunId, 위치)
```

- research에 `summary_run`(캔버스 ID, 실행한 사람, `userPrompt`, `selectedCardIds`, 고른 카드 지문, `dataVersionId`, `lastSeq`, 결과 JSONB, 뺀 cite 수, 만든 시각)을 쌓는다. 고치지 않는다(K7).
- 캔버스에는 새 카드 종류(`summary`)를 두고 `summaryRunId`만 담는다. 글 본문은 research에서 읽는다. 결과 권한은 그 캔버스 권한을 따른다(루트 `AGENTS.md` 1장).
- 다시 정리: 같은 `userPrompt`·`selectedCardIds`로 새 `summary_run`을 만들고, 카드의 `summaryRunId`를 새 번호로 바꾼다. 지난 실행은 남는다.

### 8.2 근거 바뀜 판단 [제안]

- 저장할 때 고른 카드마다 "내용 지문"을 남긴다: 카드 종류별 내용 필드(`table`: `tableId`·`rows`·`cols`·`vcol`·`edits`, `compare`: 원본 표 지문 목록, `doc`: `docId`, `memo`: `text`, 카드 메모: `memo`)의 해시. 위치(`x`·`y`)는 넣지 않는다.
- 화면(또는 canvas)이 지금 카드의 지문과 비교해 하나라도 다르거나 카드가 지워졌으면, 또는 **활성 재무 데이터 판(`dataVersionId`)이 바뀌었으면** "근거 바뀜"을 띄운다 [제안].
- 지문 계산 규칙은 한 곳에서만 정한다(research 저장과 화면 비교가 같은 규칙을 써야 한다). 어디에 둘지는 [합의].

## 9. 사용자 프롬프트와 외부 LLM 전송

### 9.1 사용자 프롬프트 다루기

사용자 프롬프트는 이번 정리의 **방식 지시**다. 근거 범위·기준 시점·출력 규칙을 바꾸지 못한다.

- 범위는 코드가 강제한다: LLM 입력에는 고른 카드의 근거 줄만 들어가고, 출력 cite는 ④에서 그 범위로 다시 거른다. 프롬프트가 "다른 자료도 찾아줘"라고 해도 찾을 수단이 없다.
- 시스템 프롬프트(`system.md`)가 우선한다고 적고, 사용자 프롬프트는 사용자 메시지의 `<user_request>` 칸에 따로 넣는다. 근거 데이터(JSON)와 섞지 않는다.
- 프롬프트가 규칙과 충돌하면(예: "숫자는 대충 추정해서 채워줘") 규칙을 따르고, 글 끝에 "요청 중 근거로 할 수 없는 부분"을 한 줄 적는다 [제안].
- 프롬프트는 결과와 함께 저장한다.

### 9.2 외부 LLM 전송 범위 (#290 확정)

`docs/planning/external-llm.md`의 팀 결정(X1~X3)을 따른다 [고정].

- MVP에서는 업로드 문서(요약·수치), 캔버스 메모, `userPrompt`를 외부 LLM(OpenAI)으로 전송할 수 있다(X1).
- 화면은 **정리하기 실행 위치(버튼·프롬프트 입력창 근처)**에 업로드 자료·메모·프롬프트가 외부 AI 서비스로 전송된다는 안내 문구를 표시한다(X2, frontend 요청).
- 실제 사내 데이터 적용 전에는 공급자와 전송 범위를 다시 결정한다(X3).

## 10. 지침 md

```text
services/agent/summary/prompts/
├── system.md   역할, 입력의 뜻, 근거 범위 밖 사실·숫자 금지, cite 붙이는 법, 사용자 요청보다 규칙 우선, 한국어, JSON 출력
└── write.md    형식 지시가 없을 때 기본 형식, 보고서 초안·비교·질문 목록 등 형식별 짧은 예(숫자 없는 예), 메모 의견 표시, "고른 근거에 없음" 쓰는 법
```

- 검토(`analysis/prompts/`)의 지침을 가져다 쓰지 않는다. 역할이 다르다(판정 vs 작성).
- 출력 스키마(`title`, `body`, `usedCites`)는 Pydantic으로 정하고 `call_json`으로 호출한다. 지침과 다르면 스키마가 맞다.
- 서비스 시작 때 한 번 읽고 내용 해시를 로그에 남긴다(`agent-analysis.md` 7.1과 같음).

## 11. 코드 위치와 시험 [제안]

- 코드: `services/agent/summary/` (`pipeline.py` 진입 함수 `summarize`, `expand.py`, `compute.py`, `write.py`, `verify.py`, `prompts/`).
- 공용 코드 재사용:
  - `RetrievalClient`·`scope_headers`(`analysis/retrieval.py`), `openai_llm_from_env`(`prediction/llm.py`), `call_json`(`analysis/llm.py`), 단위 변환·cite 포맷(`analysis/common.py`), 숫자 검증(`prediction/pipeline.py` `numbers`·`unsupported`)을 재사용한다.
  - 세 에이전트(`analysis`·`prediction`·`summary`)가 공유하는 레이어를 `services/agent/common/`으로 추출할지는 구현 시점 또는 별도 리팩터링 이슈에서 결정한다 [제안].
- LLM·retrieval은 질문 예측·검토와 같은 형태로 함수/클라이언트를 주입한다(`Callable[[messages, json_schema], Any]`).
- 시험(pytest, 가짜 LLM·가짜 retrieval, `services/agent/tests/`):
  - 결과가 7.3 모양(`schemaVersion`, `summary`, `meta`)이다.
  - 프롬프트가 LLM 입력의 `<user_request>` 칸에 그대로 들어간다.
  - 고르지 않은 카드의 줄이 LLM 입력에 없다. `compare`(구 `chart`) 카드를 고르면 원본 표 셀이 들어가고 `expandedSourceCardIds`에 기록된다.
  - `summary` 카드를 고르면 `SUMMARY_NOT_SUPPORTED`로 건너뛴다.
  - 기준 시점 이후 공시 셀·문서가 입력에 없다. 기간 길이(`months`)가 다른 열끼리는 증감 계산을 하지 않는다.
  - 가짜 LLM이 지어낸 cite는 지워지고 `droppedCites`가 는다.
  - 틀린 숫자가 든 문장만 지워지고 `blankedSentences`가 는다. 마크다운 번호 목록(`1. `)·헤더 번호는 오탐하지 않는다.
  - `(메모)` 표시 문장은 메모 숫자를 허용하고, 사실 문장은 메모 숫자를 허용하지 않는다.
  - 근거가 없거나 상한(300줄)을 넘으면 정해진 `PipelineError` 문구가 나온다.

## 12. 선행 조건

검토와 같은 선행 조건을 공유한다(`agent-analysis.md` 8장 P1~P4, P6, P7). 정리 쪽에만 있는 것:

| # | 내용 | 막히는 곳 | 담당 |
|---|---|---|---|
| S1 | `JobType.SUMMARY`, 요청 모델, 결과 확인(`results.py`) | 등록 전체 | backend(job-shell) |
| S2 | `summary_run` 저장, 실행 API, cite 재확인 범위(`usedCardIds ∪ expandedSourceCardIds`) | 결과 저장 | backend(research) |
| S3 | AI 정리 카드 종류(`summary`)와 이벤트(`add_summary`) | 카드 표시 | backend(canvas) + frontend |
| S4 | 카드 고르기·프롬프트 입력·외부 AI 안내(X2)·다시 정리·근거 바뀜 UI | 사용자 흐름 | frontend |
| S5 | 근거 바뀜 지문 계산 위치 | 8.2 | backend + frontend |

S1~S5 전에도 파이프라인과 지침은 가짜 LLM·가짜 retrieval로 구현하고 테스트할 수 있다.

## 13. 남은 결정

| 항목 | 상태 | 정할 곳 |
|---|---|---|
| 고른 카드와 연결된(고르지 않은) 카드를 넣을지 | [제안: 넣지 않음] | 이 문서 검토 |
| 근거 줄 상한(300줄), 카드 수 상한(50개), 프롬프트 길이(2,000자) | [제안] | 구현 이슈 |
| 형식 지시가 없을 때 기본 형식 | [제안] | 이 문서 검토 |
| 숫자가 틀린 문장만 지울지, 글 전체를 비울지 | [제안: 문장만] | 이 문서 검토 |
| `(메모)` 문장에만 사용자 메모 숫자를 허용할지 | [제안: 허용] | 이 문서 검토 |
| `dataVersionId` 변경을 "근거 바뀜"으로 볼지 | [제안: 포함] | backend·frontend와 합의 |
| 형식 프리셋 버튼(요점·보고서 초안·질문 목록) | [미정] | frontend와 |
| 호출 계약(7장)과 저장·카드·지문 계산 위치(8장) | [합의] | backend·frontend 담당 |
| 공용 모듈(`services/agent/common/`) 추출 시점 | [제안] | ai 구현 시점 |
