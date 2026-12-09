# 정리 에이전트(`SUMMARY`) 설계

> 이슈 #627. 캔버스에서 고른 근거 카드와 사용자 지시로 **AI 정리 카드**(주장 목록과 정리 본문)를 만드는 에이전트의 흐름, 호출 계약, 지침 md 구성, stella 도구 명세를 정한다.
> 닫힌 주장 만들기(`CLAIM`, #316 · PR #505)를 이름을 바꿔 되살린 것이다. 그때의 근거 펼치기·숫자 계산·확인 코드를 그대로 쓰고, 결과 칸과 지침을 바꿨다(2.4).
> 화면은 #628, backend(job-shell 작업 종류, research 실행 API와 저장, canvas 카드 종류)는 #630이 맡는다. 검토는 [agent-analysis.md](agent-analysis.md), 카드 구성은 [agent-card-plan.md](agent-card-plan.md)를 따르고 이 문서는 그 둘을 바꾸지 않는다.
>
> 표시: **[결정]** 이슈 담당자가 정함, **[제안]** 문서 작성 때 정한 것(검토 중 바꿀 수 있음), **[고정]** 다른 영역의 계약이나 루트 규칙으로 이미 정해짐, **[미정]** 정하지 않음, **[합의]** 다른 영역 담당과 정함.

## 1. 목적

캔버스에 근거 카드(공시 표, 비교, 대시보드, 문서)가 쌓이면 사용자는 "그래서 이 근거들이 무엇을 말하는가"를 글로 정리해야 한다. 지금은 메모 카드에 손으로 쓴다.

1. 캔버스에서 근거 카드를 여러 장 고른다.
2. 입력창에 어떻게 정리할지 지시를 적는다. 예: "내년 예산 검토 보고서에 넣게 SKT 감가상각비와 영업이익 흐름을 세 줄로 정리해 줘".
3. 실행하면 **AI 정리 카드**가 캔버스에 생긴다. 카드에는 근거로 말할 수 있는 주장 목록, 정리 본문, 근거 카드로 가는 링크가 담긴다.
4. 같은 일을 stella(telescope-cli의 통합 에이전트)가 도구 `summarize_cards`로 할 수 있다(9장).

카드 구성(`CARD_PLAN`)이 "문장에 맞는 자료를 **찾아** 카드로 놓는다"면, 정리 에이전트는 "이미 고른 카드를 **읽고** 글로 정리한다". 검토(`ANALYSIS`)처럼 판정하지 않고, 근거를 더 찾지 않는다.

```mermaid
flowchart LR
  classDef user fill:#ffffff,stroke:#94a3b8,color:#334155
  classDef agent fill:#f5f3ff,stroke:#8b5cf6,color:#6d28d9
  classDef card fill:#fffbeb,stroke:#f59e0b,color:#b45309

  PLAN[카드 구성<br/>CARD_PLAN]:::agent
  PICK([근거 카드 고르기<br/>+ 지시 입력]):::user
  SUM[정리<br/>SUMMARY]:::agent
  CARD[(AI 정리 카드<br/>주장 목록 · 정리 본문)]:::card

  PLAN -. "카드를 놓음" .-> PICK --> SUM --> CARD
```

## 2. 목표와 범위

### 2.1 목표

1. 고른 카드에서만 근거 줄을 만들고, 그 안에서만 정리한다.
2. 결과를 칸으로 고정한다: 짧은 제목(`title`), 주장 목록(`claims`), 정리 본문(`body`), 확인되지 않는 부분(`gaps`), 차트(`charts`, 없으면 빈 배열), 사용한 근거(`cites`) [결정]. 화면이 칸마다 구역 제목을 붙여 그리므로 글 안에는 마크다운 기호와 구역 제목을 넣지 않는다.
3. 주장마다 근거 ID(cite)를 붙이고, cite와 숫자를 코드로 확인한다. LLM이 지어낸 근거 ID와 근거에 없는 숫자는 결과에서 지운다.
4. 기준 시점과 허용 문서는 서버가 강제한다. 사용자 지시는 정리 방식에만 쓴다 [고정](루트 `AGENTS.md` 4장).
5. 실행마다 결과를 새로 쌓고, 지시와 고른 카드도 함께 남긴다 [고정].

### 2.2 하지 않는 것

- **근거 검색**: 고른 카드 밖의 자료를 찾아 넣지 않는다 [결정]. 사용자가 캔버스에서 고른 범위가 곧 근거 범위다. 근거가 모자라면 `gaps`에 적는다. 자료를 찾는 일은 카드 구성 에이전트가 한다.
- **판정**: 충분한지·부족한지 판정하지 않는다 [결정]. 판정은 검토의 일이다.
- **검토 에이전트 입력 연결**: AI 정리 카드를 검토의 주장으로 넘기지 않는다. 검토는 정리 카드를 읽지 않는다(8.3).
- **새 차트 종류와 계산**: 프리셋 9종([visualization.md](visualization.md) 4장) 밖의 차트, 계열을 골라 조합하는 차트는 만들지 않는다. 고른 표 카드의 행을 그대로 그리는 차트도 하지 않는다(13장).
- **정리 글 고치기**: 사용자가 카드의 글을 고치는 기능은 없다. 지시를 바꿔 다시 생성한다 [결정](K9).
- **뉴스 카드**: 근거로 쓰지 않고 건너뛴다(6장 ①, 13장).
- **범위 밖 차트**: 정리 카드에 차트를 넣을 수 있지만(6장 ⑤, 최대 2개), 고른 카드의 회사·계정·기간 범위 안에서 코드가 만든 허용 목록에서만 고른다. LLM이 `build_chart` 인자를 자유롭게 정하지 않고, 차트의 숫자를 쓰거나 고치지도 않는다. 허용 목록 밖의 차트는 버린다 [결정: owner, PR #632].
- `analysis/`·`prediction/`·`card_plan/` 코드와 그 계약 변경.

### 2.3 실패로 보는 것

- 결과에 고른 카드 밖의 근거(cite)나 기준 시점 이후 자료가 들어간다.
- 차트에 고른 카드에 없는 회사, 근거 기간 범위 밖의 기간, 기준 시점 이후 값이 들어간다. 차트의 숫자를 LLM이 만든다.
- `claims`·`body`의 숫자가 인용한 근거 줄·코드 계산 값에 없다.
- 지시가 바라는 결론에 맞추려고 고른 근거의 사실을 숨긴다.
- 사용자 지시로 근거 범위·기준 시점·허용 문서가 바뀐다(예: "다른 공시도 찾아서 넣어줘"가 실제로 범위를 넓힌다).
- AI가 쓴 글이 사용자가 쓴 메모로 저장된다(K9).

### 2.4 주장 만들기(`CLAIM`, PR #505)에서 바뀐 것

| 항목 | 주장 만들기 | 정리 에이전트 | 이유 |
|---|---|---|---|
| 하는 일 | 사용자가 정한 방향의 주장 하나를 세운다 | 고른 근거를 지시한 방식으로 정리한다 | 이슈 #627 |
| 결과 칸 | `claim{statement, support[], against[], gaps[], body}` | `summary{title, claims[], body, gaps[]}` | 한 방향의 주장이 없으므로 뒷받침·반대를 가를 기준이 없다. 지시와 어긋나는 사실도 `claims`에 그대로 적는다 |
| 사용자가 적은 숫자 | `statement`·`gaps`에 허용 | `gaps`에만 허용 | `statement` 칸이 없다. 주장 목록은 사실 칸이다 |
| 입력 이름 | `userPrompt`(주장 방향) | `instruction`(정리 방식) | 지시는 범위를 바꾸지 못한다는 뜻을 이름에 담는다 |
| 주장 문장 수정 | `edit_claim`으로 허용 | 없음. 다시 생성만 | K9 |
| 다시 만들기·근거 바뀜 | 없음 | 있음(8장) | #628 |
| 검토 연결 | 주장 카드를 검토의 주장으로(후속) | 없음 | 범위 밖 |
| 뉴스 카드 | 없던 카드 | 건너뛰고 경고 | #611에서 생김 |
| 금액 단위 | 십억원 | 억원 | 카드 화면과 같은 숫자(owner, PR #632) |
| 본문 형식 | Markdown 한 단락 | 마크다운 기호 없는 문단 | 구역은 화면이 칸으로 그린다(owner, PR #632) |
| 카드 제목 | 주장 문장(`statement`) | 24자 이하 `title` | 카드 머리 한 줄에 다 보이게(owner, PR #632) |
| 차트 | 없음(자동 차트 금지) | `charts[]` 최대 2개, 허용 목록에서만 | 정리 카드 안에 시각화(owner, PR #632) |
| 근거 펼치기·숫자 계산·cite와 숫자 확인 | — | **그대로 쓴다** | — |

## 3. 고정된 제약

| # | 제약 | 출처 | 상태 |
|---|---|---|---|
| K1 | 파이프라인 함수는 `(JobContext, payload) -> dict`. 기준 시점·허용 문서·데이터 판은 `JobContext`에서만 읽고, retrieval 범위 헤더는 `ctx.retrieval_scope_headers()`로 만든다. 사용자에게 보일 실패는 `PipelineError` | `libs/job-shell/job_shell/jobs/pipeline.py` (#332) | [고정] |
| K2 | 기준 시점은 캔버스 분기의 마지막 날이고 서버(research)가 계산한다. 걸러서 비어도 전체 문서로 되돌리지 않는다 | ai-contract 2.14 C2·C9, 루트 `AGENTS.md` 4장 | [고정] |
| K3 | 근거 ID는 표 셀 `[{tableId}#r{행}c{열}]`(`D8xxxx`·`U8xxxx` 포함), 문서 `[doc:{documentVersionId}]`, 문서 수치 `[doc:{id}#f{번호}]`, 대시보드 점 `[dash:{패널 ID}#{계열 이름}@{기간 라벨}]`(#454) | api-spec.md 1.1·3.9, ai-contract C10, agent-analysis.md | [고정] |
| K4 | 숫자 계산과 단위 변환은 코드가 한다 | 루트 `AGENTS.md` 4장 | [고정] |
| K5 | agent는 DuckDB·ChromaDB를 직접 열지 않는다. retrieval FastMCP(`/mcp`)를 거친다 | 루트 `AGENTS.md` 3장, `services/retrieval/README.md` (#300) | [고정] |
| K6 | 결과 저장·근거 범위 재확인(C6·C9·C10)은 research가 한다 | ai-contract 2.14, 2.15 | [고정] |
| K7 | 결과는 고치지 않고 새로 쌓는다 | 루트 `AGENTS.md` 4장 | [고정] |
| K8 | `ANALYSIS`·`PREDICTION`·`CARD_PLAN`과 다른 새 작업 종류(`SUMMARY`)로 둔다 | 이슈 #627 | [결정] |
| K9 | AI가 쓴 글을 사용자가 쓴 메모로 저장하지 않는다. 검토 에이전트가 메모를 사용자 주장으로 읽기 때문이다 | `docs/backend/card-plan.md` P11, agent-card-plan.md 2.3 | [고정] |

## 4. 방법 선택

| 방법 | 내용 | 장점 | 단점 |
|---|---|---|---|
| **A. 코드 → LLM 한 번 → 코드** | 근거 줄 만들기(코드) → 정리 쓰기(LLM 1회) → 확인(코드) | 호출 1번이라 빠르고 싸다. 테스트가 쉽다. 되돌아가는 흐름이 없다 | 고른 카드 밖의 자료를 더 찾지 못한다 |
| B. LangGraph(검토와 같은 방식) | 단계를 노드로 | 검토와 방식이 같다 | 되돌아가는 흐름이 없어 그래프의 이점이 없다. 의존성만 늘어난다 |
| C. 도구 호출 에이전트 | LLM이 검색·계산·차트 도구를 부른다 | 유연하다 | 근거 범위를 "고른 카드"로 묶기 어렵다(2.3). 결과가 매번 달라 테스트가 어렵다 |

**A를 쓴다 [결정].** 일반 파이썬 함수 네 개(`expand` → `compute` → `write` → `verify`)로 충분하다. 자료를 찾아 카드를 놓는 일은 카드 구성 에이전트(`CARD_PLAN`, 도구 호출 에이전트 #615)가 하고, 정리 에이전트는 이미 고른 카드만 읽는다. 그래서 도구 호출 루프가 필요 없다.

## 5. 흐름

### 5.1 전체 모양

```mermaid
flowchart LR
  classDef io fill:#ffffff,stroke:#94a3b8,color:#334155
  classDef db fill:#fffbeb,stroke:#f59e0b,color:#b45309
  classDef code fill:#eff6ff,stroke:#3b82f6,color:#1d4ed8
  classDef llm fill:#f5f3ff,stroke:#8b5cf6,color:#6d28d9

  START([입력<br/>고른 카드 · 지시]):::io
  EXPAND[(① expand<br/>고른 카드 펼치기<br/>retrieval MCP)]:::db
  CALC[② compute<br/>숫자 계산]:::code
  WRITE[③ write<br/>정리 쓰기]:::llm
  CHECK[④ verify<br/>칸별 cite · 숫자 확인]:::code
  CHART[(⑤ charts<br/>고른 차트 계산 · 검사<br/>retrieval build_chart)]:::db
  END([결과 JSON<br/>AI 정리 카드]):::io

  START --> EXPAND --> CALC --> WRITE --> CHECK --> CHART --> END
```

- ①②④⑤는 코드, ③만 LLM이다. LLM 호출은 실행마다 1번이다. 출력 형식이 틀리면 1회, 확인에서 주장이 모두 빠지면 1회 다시 부른다(많아야 3번, 6장 ④).
- ①은 검토(`services/agent/analysis/nodes/expand.py`)와 같은 규칙으로 근거 줄을 만든다. 다른 점은 **고른 카드만** 펼친다는 것이다(6장).

### 5.2 근거 줄

검토의 근거 줄과 같은 모양을 쓴다 [제안]. 두 에이전트가 같은 cite·발행일·기간 규칙을 갖게 하려는 것이다.

```json
{
  "cite": "[20260318000532:D320000#r5c0]",
  "cardId": "0d9f…",
  "source": "공시",
  "company": "SKT",
  "tags": ["dep"],
  "label": "감가상각비",
  "period": "2025Q4",
  "value": 5907.0,
  "unit": "억원",
  "edited": false,
  "text": null,
  "publishedDate": "2026-03-18",
  "basis": "연결",
  "row": 5,
  "col": 0,
  "months": 3,
  "raw": 590700000000,
  "rawUnit": "원"
}
```

- LLM에는 `cite`, `cardId`, `source`, `company`, `label`, `period`, `value`, `unit`, `edited`, `text`, `basis`만 보인다.
- `publishedDate`, `row`, `col`, `months`, `tags`, `raw`, `rawUnit`은 코드(② compute, ④ verify)만 쓴다.
- **금액 단위는 억원, 소수 첫째 자리다** [결정: owner, PR #632]. 캔버스 카드 화면과 같은 단위·반올림이라 정리 글의 숫자가 카드에 보이는 숫자와 같다(예: `5,523.1억원`). 표 단위(원·천원·백만원·십억원·조원)는 코드가 억원으로 바꾸고, 글과 근거 이름에는 천 단위 쉼표를 넣는다. 비율(%)·개수 같은 다른 단위는 그대로 둔다. 검토(`ANALYSIS`)는 십억원을 쓰지만 근거 ID(cite)가 같아 서로 가리키는 셀은 같다.

## 6. 단계별 입출력

### ① expand — 고른 카드 펼치기 (코드 + retrieval MCP)

| 입력 | 출력 |
|---|---|
| `payload.canvas`, `payload.selected_card_ids`, `payload.allowed_documents`, `ctx`(기준 시점·허용 문서 버전·데이터 판) | `lines`, `memos`, `links`, `used_card_ids`, `expanded_source_card_ids`, `skipped`, `warnings` |

최신 캔버스 카드 구조(`docs/frontend/canvas-cards.md`, D29~D35)에 맞춰 고른 카드를 아래와 같이 처리한다. retrieval 호출 시 범위 헤더는 `ctx.retrieval_scope_headers()`만 사용한다.

| 고른 카드(`kind`) | 처리 |
|---|---|
| `table` | retrieval MCP `get_filing_table` 호출. 고른 `rows`·`cols`의 셀마다 근거 줄 생성. `publishedDate ≤ as_of_date`이고 `quarter_end(period) ≤ as_of_date`인 값만(C9). `edits`가 있으면 수정값을 쓰고 `edited: true`. 수정값도 표 단위 원래 값(`raw`)을 남겨 증감 계산과 충돌 판정에 쓴다. 단위는 **억원**으로 변환(`summary/expand.py`의 `to_eok`, 소수 첫째 자리). 같은 셀을 여러 표 카드가 담으면 반올림 전 값과 단위가 같을 때만 하나로 두고(수정 여부는 충돌 기준이 아니다. 원래 값과 같은 값으로 고친 카드가 있으면 수정됨으로 합친다), 카드마다 다른 값으로 고쳤으면 고른 순서와 관계없이 그 셀을 빼고 경고를 남긴다(cite가 카드를 가리지 않아 어느 카드의 값인지 결과에 남길 수 없기 때문이다). 데이터 판은 `ctx.data_version`에서만 읽고(K1), 없으면 건너뛰고 `NO_DATA_VERSION` |
| `compare` (구 `chart` 포함, D35) | `sources`에 적힌 **원본 `table` 카드의 셀로 근거 줄을 만든다** [제안]. 원본 표 카드를 따로 고르지 않아도 된다. 펼친 원본 표 ID는 `expanded_source_card_ids`에 기록한다. 원본이 하나라도 사라졌으면 남은 원본도 펼치지 않고 건너뛰고 `SOURCE_MISSING`(남은 회사만으로 비교하면 빠진 쪽을 알 수 없다). 원본 조회가 하나라도 실패하면(`TABLE_GONE` 등) 성공한 원본도 합치지 않고 그 사유로 건너뛴다. 따로 고른 표 카드의 근거는 남는다 |
| `doc` | `ctx.allowed_document_version_ids`에 있으면 근거 줄 생성. 업로드 문서는 MCP `read_uploaded_document`를 쓰고, `DocFigure.index`로 원본 수치 번호를 유지하며 `skipped_figures`는 `warnings`에 남긴다. 공용 문서(`dart`·`ir`·`prelim`)·미준비 문서는 `CardSkipped`로 건너뛴다. 허용 목록 밖이면 `DOC_NOT_ALLOWED` |
| `doc` 중 뉴스(`docId: "news:{articleId}"`, #611) | 판의 기사라 허용 문서 목록에 없다. 건너뛰고 `NEWS_NOT_SUPPORTED`, 경고 "뉴스 카드는 아직 근거로 쓰지 못해 정리에서 뺐습니다."를 남긴다 [결정]. 기사 본문을 근거 줄로 펼치는 일은 후속이다(13장) |
| `dash` | 검토와 같은 규칙(#454, `analysis/nodes/expand.py`의 `_chart_args`·`_dash_lines` 재사용): 패널 ID `v2:{kind}:{company}:{period}:{basis}:{unit}`를 retrieval MCP `build_chart` 인자로 바꿔 ChartSpec을 받고, 점마다 근거 줄 `[dash:{패널 ID}#{계열 이름}@{기간 라벨}]`을 만든다. 값은 retrieval이 계산한 값 그대로이고(정리 에이전트는 `build_chart`에 단위 `eok`를 주어 억원으로 받는다. cite의 패널 ID는 카드 값 그대로다), 접수일이 없거나 기준 시점 이후 공시·기간인 점은 뺀다. 프리셋 밖 패널이거나 차트 자료 함수가 없으면 `DASH_NOT_SUPPORTED`, 데이터 판이 없으면 `NO_DATA_VERSION` |
| `summary` | AI 정리 카드를 다시 근거로 고르면 AI가 쓴 글이 근거가 되는 순환이 생기므로 건너뛰고 `SUMMARY_NOT_SUPPORTED` [결정] |
| `memo`, 고른 카드의 카드 메모(`memo`) | 근거 줄이 아니다. `memos`(사용자 메모)로 넘긴다. 정리의 관점·맥락으로만 쓰고 cite 대상이 아니다 |
| 고른 카드끼리의 연결(`links`)과 선 메모 | 양 끝이 모두 고른 카드(또는 펼친 원본 표)에 속하는 연결만 `links`로 넘긴다 |
| 고르지 않은 카드 | 읽지 않는다. 고른 카드와 연결돼 있어도 넣지 않는다 [결정] |

- 메모 출처 이름(`where`)의 표 카드 제목은 표 ID가 아니라 회사 이름으로 만든다(예: `카드 메모 · SKT 표 카드`). 표 ID의 숫자가 글에 옮겨지면 ④의 숫자 검사에 걸리기 때문이다.
- 고른 카드의 카드 메모는 그 카드의 근거를 펼치지 못해 건너뛰어도 `memos`로 넘긴다. 사용자가 적은 맥락이기 때문이다.
- 근거 줄이 하나도 없고 메모도 없으면 `PipelineError("정리할 근거 자료가 없습니다. 표·문서 카드를 골라 주세요.")`.
- 근거 줄 수 상한은 **300줄**이다 [제안]. 넘으면 `PipelineError("고른 근거가 너무 많습니다. 카드를 줄여 주세요.")`. 잘라서 쓰지 않는다(사용자가 모르는 채 근거가 빠지므로).

### ② compute — 숫자 계산 (코드)

| 입력 | 출력 |
|---|---|
| `lines`, 고른 카드 목록 | `facts`(`text`, `cite`, `value`, `unit`, `publishedDate`) |

사용자가 무엇을 정리해 달라고 할지 모르므로, 고른 카드 안에서 코드로 안전하게 만들 수 있는 기본 계산을 미리 만든다. LLM은 `lines`와 이 `facts`에 있는 숫자만 쓴다.

0. 증감과 차이도 억원(소수 첫째 자리)으로 적는다.
1. **기간 간 증감·증감률**: 같은 `table` 카드 안에서 **`months`(3개월·누적·시점)와 `unit`이 같고 `period`가 다른 열끼리만**, **반올림 전 원래 값(`raw`, `rawUnit`)**으로 계산한다(#434). 3개월 값과 누적 값을 섞지 않는다. 기준 값이 반올림해서 0이어도 기준으로 쓰고, 원래 값이 실제로 0일 때만 증감률을 빼고 증감만 적는다. 상한 20개(변화율이 큰 순).
2. **회사 간 차이**: 같은 계정(표는 표준 계정 태그 전체, 대시보드 점은 계열 이름까지 같아야 한다. 대시보드의 FCF와 영업활동 현금흐름은 첫 태그가 같아도 섞지 않는다) + 같은 `period`·`months`·`basis`·`unit`을 가진 회사가 2곳 이상이면 원래 값 기준으로 차이를 계산한다. 상한 15개(차이가 큰 순). 비율(`%`) 줄은 차이가 %p라 단위 표기가 틀리므로 계산하지 않는다. 주석 표(`D8`·`U8`) 행은 같은 개념을 부문·관계 등 차원 멤버별로 펼치는데 근거 줄에 차원 정보가 없어, 회사 간 비교에서 뺀다.
3. 여러 근거로 계산한 사실은 발행일이 가장 늦은 근거를 `cite`로 붙인다(ai-contract K6와 같음). 계산에 쓴 근거 cite는 모두 `inputs`에, 종류는 `kind`(`period`·`company`)에 남긴다. LLM에는 `inputs`를 `cites`로 보이고, ④가 항목·문장이 쓸 수 있는 사실을 가를 때 쓴다.
4. 연도 라벨(대시보드 점 `2025`)은 `2025년`으로 적는다. 분기 표기(`4Q25`)로 바꾸지 않는다.

### ③ write — 정리 쓰기 (LLM 1회)

| 입력 | 출력(`SummaryDraft`) |
|---|---|
| `lines`, `facts`, `memos`, `links`, `chartOptions`(⑤), `instruction`, 캔버스 분기 | `title`, `claims[]`, `gaps[]`, `body`, `charts[]`(`{ id, claims[] }`) |

```json
{
  "title": "SKT·KT 감가상각비 흐름",
  "claims": [
    { "text": "SKT 감가상각비는 4Q24 6,200.0억원에서 4Q25 5,907.0억원으로 줄었다", "cites": ["[20260318000532:D320000#r5c0]", "[20260318000532:D320000#r5c1]"] },
    { "text": "KT 감가상각비는 4Q24 4,018.0억원에서 4Q25 4,203.0억원으로 늘었다", "cites": ["[20260319000111:D320000#r5c0]", "[20260319000111:D320000#r5c1]"] }
  ],
  "gaps": ["감가상각비 감소가 영업이익 증가의 원인인지는 고른 근거로 확인되지 않는다"],
  "body": "SKT의 4Q25 감가상각비는 5,907.0억원으로 … [20260318000532:D320000#r5c0]."
}
```

- 사용자 지시는 사용자 메시지의 `<user_request>` 칸에 따로 넣는다. 근거 데이터(`<evidence>` JSON)와 섞지 않는다.
- 칸별 규칙(`prompts/write.md`):
  - `title`: 카드 머리 한 줄에 들어갈 제목. 공백 포함 24자 이하, 한 줄. 무엇을 정리했는지(회사, 계정·주제)만 담고 금액·비율 숫자, cite, 마크다운 기호를 넣지 않는다.
  - `claims`: 고른 근거로 말할 수 있는 주장을 중요한 순서로 1~7개. 항목마다 `cites`가 있어야 한다. 지시가 초점을 정했으면 그 초점에 맞는 것을 앞에 둔다. **지시와 어긋나는 사실도 고른 근거에 있으면 뺄 수 없다.**
  - `gaps`: 지시가 바랐지만 고른 근거로 확인되지 않는 것(원인 관계, 없는 회사·기간, 목표치의 근거 등). 규칙과 충돌하는 요청은 "요청 중 근거로 할 수 없는 부분: …"으로 여기에 적는다.
  - `body`: 지시한 방식(길이, 순서, 어조, 쓸 문서)으로 쓴 정리 본문. **마크다운 기호 없이 문장으로만** 쓰고 문단은 빈 줄로 나눈다. 머리 줄·목록·표·굵게 표시와 "주장"·"정리" 같은 구역 제목을 쓰지 않는다. 사실 문장 끝에 cite를 붙인다. 메모 관점은 `(메모)`로 표시한다.
  - 사용자가 적은 목표치는 `gaps`에만 숫자로 쓴다. `claims`·`body`에서는 "제시한 목표치"처럼 숫자 없이 가리킨다.
- 원인·결과를 단정하지 않는다("A가 줄었고 B가 늘었다"는 근거로 말할 수 있고, "A가 줄어 B가 늘었다"는 근거로 확인되지 않는다).
- "충분", "타당", "입증" 같은 판정 표현을 쓰지 않는다.
- 숫자는 새로 계산하지 않는다. 금액은 주어진 억원 값을 그대로 옮기고 다른 단위로 바꿔 쓰지 않는다.
- 지침: `prompts/system.md` + `prompts/write.md`(11장).

### ④ verify — 칸별 확인 (코드)

사실을 말하는 칸(`claims`·`body`)의 숫자는 **그 항목·문장이 실제로 인용한 근거**와만 대조한다 [결정]. 고른 근거 전체와 대조하면 다른 회사·다른 셀의 값을 엉뚱한 cite에 붙여도 통과하기 때문이다.

| 칸 | cite | 숫자로 허용하는 것 | 맞지 않으면 |
|---|---|---|---|
| `title` | 지운다 | 고른 근거 줄·사실에 있는 숫자만(기간 표기는 숫자가 아니다) | 비었거나, 24자를 넘거나, 여러 줄이거나, 숫자가 맞지 않으면 **자르지 않고 코드가 다시 만든다**: 인용한 근거의 `{회사} {계정} 정리`(예: `SKT 감가상각비·영업이익 정리`). 24자에 맞을 때까지 이름 수를 줄이고, 이름이 없으면 `근거 정리`. `meta.titleRewritten: true` |
| `claims` | 문장 속 cite는 `cites`로 옮기고, 근거 범위 밖 cite(지어낸 ID, 고르지 않은 카드의 ID)는 지운다 | 그 항목의 cite가 가리키는 근거 줄과, 그 cite로 만든 사실 | 남은 cite가 없거나 숫자가 맞지 않으면 그 **항목**을 뺀다 |
| `gaps` | 지운다 | 근거 줄·사실 + 메모 + **사용자가 지시에 적은 숫자** | 그 항목을 뺀다 |
| `body` | 근거 범위 밖 cite를 지운다. 마크다운 기호도 지운다(아래) | 그 문장의 cite가 가리키는 근거 줄과 사실. cite 없는 `(메모)` 문장만 메모 숫자 | 그 **문장**만 지운다. cite를 달았는데 모두 범위 밖이면, 또는 cite 없이 숫자를 쓰면 그 문장을 뺀다 |

- 숫자 검사는 `prediction.pipeline.numbers`(#364 기간 매칭 포함)를 쓴다. 검사 전에 cite와 회사 수 표기(`통신 3사`의 `3사`)를 지운다.  기간 표기(`4Q25`, `2026년 1분기`)는 남겨 기간 바꿔치기(`4Q24` 값을 `4Q25`로 쓰기)를 막는다.
- 계산 사실(기간 간 증감·회사 간 비교)의 숫자는 `inputs`를 모두 인용했을 때만 쓸 수 있다. 독자가 cite를 따라가 두 값을 모두 확인할 수 있어야 한다. 다만 입력 cite를 **일부만** 달고 계산해서 나온 숫자(증감·증감률·차이)를 쓴 주장·문장은 빼지 않고 **빠진 입력 cite를 코드가 채운다**(주장은 `cites`에, 본문은 문장 끝에). 숫자 자체는 코드가 그 입력들로 계산한 값이기 때문이다. 채운 뒤에도 값·단위·방향·기간 검사는 그대로 한다. 인용하지 않은 입력의 시점 값(다른 기간·다른 회사의 값)을 쓴 글은 채우지 않고 뺀다(KT cite에 SKT 값을 붙인 글이 통과하지 않게).
- 숫자 뒤 괄호에 적은 기간(`39,779.2억원(3Q25)에서 44,990.3억원(3Q26)으로`)은 검사 전에 그 숫자 앞으로 옮겨 읽는다. 공유 함수는 숫자 앞의 기간을 먼저 보므로 그대로 두면 뒤 숫자가 앞 괄호의 기간으로 읽혀 맞는 글이 빠진다.
- 증감 표현이 붙은 숫자는 "~으로"·"~보다"·"~에서"(시점 값과 비교 기준, `5,907.0억원으로 줄었다`, `6,200.0억원보다 줄었다`)가 아니면 증감 금액(`293.0억원 줄었다`)으로 보고(숫자가 나온 자리마다 본다. 앞의 "10억원으로"가 뒤의 같은 값 "10억원 증가"를 풀지 않는다), 방향이 있는 근거(계산한 증감·증감률, 대시보드 성장률 점. 성장률 점은 그 기간으로만)와만 맞춘다. 시점 값을 증감처럼 쓰면(`전년 대비 5,907.0억원 늘었다`) 뺀다.
- 메모 숫자는 cite 없는 `(메모)` 문장에만 허용한다. 공시 cite를 단 문장에 메모 숫자를 쓰면 공시가 그 숫자의 출처처럼 보이므로 뺀다.
- 마침표 뒤에 따로 붙은 cite(`…줄었다. [cite]`)는 앞 문장의 cite로 본다.
- 부호로 적힌 음수 근거(`-10.0`)는 글에 부호·감소 표현·손실 표현(손실·적자·마이너스. "실적자료"처럼 다른 단어 안의 일부는 제외)이 있을 때만 맞는 것으로 본다. 공유 함수 `numbers()`는 방향 없는 글을 통과시키므로 정리 쪽에서 막는다.
- 남는 한계: cite 없이 숫자 없는 사실 문장(예: "SKT가 경쟁사를 인수했다.")은 코드로 가를 수 없어 남는다. 한 항목이 여러 회사의 cite를 함께 달면 숫자와 회사를 잇지는 않는다.
- 메모 출처 이름(`where`)의 숫자도 메모 숫자로 본다.
- `body`는 마크다운 기호 없는 문단으로 돌려준다(문단 사이는 빈 줄 `\n\n`, 문단 안은 한 줄). 지침이 금지하지만 LLM이 써도 화면에 기호가 보이지 않게 코드가 지운다: 머리 줄(`## …`)·구분선·표 구분 줄·표 머리 행은 버리고, 목록 기호(`-`, `1.`)와 굵게·코드 표시(`**`, `` ` ``)는 지우고 글만 남기며, 표 행은 칸을 띄어 쓴 한 문장으로 본다. 구역 제목(주장, 정리, 확인되지 않는 부분)은 화면이 `claims`·`body`·`gaps` 칸으로 그린다.
- 사실 칸에 공시·발행·접수·제출 표현과 함께 적은 날짜는 인용한 근거의 `publishedDate`와 같아야 한다. `gaps`의 공시·발행일은 고른 근거의 공시일이거나 메모·지시에 적힌 날짜여야 한다(아니면 그 항목을 뺀다). 그 밖의 날짜(기간 끝 등)는 분기 표기로 바꿔 기간 대조에 쓴다.
- 확인을 통과한 주장은 앞에서 7개, 빈 곳은 5개만 남긴다 [제안]. 카드 한 장에 담을 양이다. 자른 수는 `meta.droppedItems`에 센다.
- **주장이 모두 빠지면 한 번 다시 쓴다** [결정, #632 시연]. 초안에 주장이 있었는데 확인 뒤 하나도 남지 않으면, 빠진 주장과 이유(`숫자가 인용한 근거와 다름`, `유효한 cite 없음` 등)를 LLM에 알려 전체를 한 번만 다시 쓰게 하고 그 결과를 다시 확인한다. 다시 쓴 결과에 주장이 있으면 그것을 쓴다. 다시 쓰기가 실패하거나(LLM 오류, 형식 오류) 다시 써도 주장이 없으면 더 부르지 않고 **첫 초안의 확인된 결과(본문·빈 곳)를 그대로 쓴다.** 첫 초안에 남은 것이 없을 때만 다시 쓴 결과의 본문을 쓰고, 둘 다 비면 실패한다. 다시 쓰기가 정상 결과를 실패로 바꾸지 않는다. 차트는 주장에 이어져야 하므로 주장이 모두 빠지면 차트도 빠지기 때문이다. 다시 쓰기 호출은 형식 오류 재시도를 하지 않는다(LLM 호출은 실행마다 많아야 3번).
- 뺀 주장과 문장은 이유와 함께 로그(INFO, `summary.verify`)에 남긴다. 결과에는 수(`droppedItems`, `blankedSentences`)만 실린다.
- 확인 뒤 `claims`와 `body`가 모두 비면 `PipelineError("근거로 확인되는 정리를 만들지 못했습니다.")`. `gaps`만 남은 결과는 정리가 아니다.
- 코드가 채우는 칸(LLM이 쓴 값을 쓰지 않음):
  - `cites[]`: 남은 cite마다 `cardId`, `label`, `source`, `publishedDate`. `claims` → `body` 순서.
  - `companies`, `tags`: 남은 cite가 가리키는 근거 줄의 회사·표준 계정.
  - `title`: LLM이 쓴 제목이 위 조건을 지키면 그대로, 아니면 코드가 만든 제목.
  - `meta`: 지운 cite 수, 뺀 항목 수, 지운 문장 수, 제목을 다시 만들었는지, 지침 해시 등(7.3).

### ⑤ charts — 차트 고르기와 계산 (코드 + retrieval `build_chart`)

공통 시각화 도구([visualization.md](visualization.md), ChartSpec v1, #406)를 그대로 쓴다. 새 차트 종류나 계산을 만들지 않는다.

**허용 목록(코드, ① 뒤)**: 고른 카드에서 만들 수 있는 차트만 `chartOptions`로 LLM에 보인다.

| 조건 | 규칙 |
|---|---|
| 회사 | 공시 근거 줄(표·비교·대시보드 카드에서 나온 줄)에 있는 회사 중 `SKT`·`KT`·`LGU+` |
| 프리셋 | 그 회사의 근거 줄 계정 태그에 프리셋의 대표 계정이 **모두** 있을 때: `perf_combo`(매출 `rev`·영업이익 `op`), `growth_rev_op`(`rev`·`op`), `margin_lines`(`op`·당기순이익 `ni`), `bs_le`·`stab_ratios`(부채총계 `L`·자본총계 `E`), `cf_act`(영업활동 현금흐름 `cfo`), `capex_combo`(`capex`). 고른 대시보드 카드의 프리셋은 그 회사·기준으로 늘 허용한다(`kpis` 제외. 차트가 아니라 지표 타일이다). `peer_opm`은 그 대시보드 카드를 골랐을 때만 |
| 기간 종류 | 분기 차트(`q`)는 분기를 그리는 프리셋(`perf_combo`·`margin_lines`·`growth_rev_op`)이고 그 회사에 분기 근거 줄(`2025Q4` 같은 기간)이 있을 때만. 그 밖에는 연간(`y`) |
| 연결·별도 | 그 회사 근거 줄의 `basis`(연결 → `consolidated`, 별도 → `separate`) |
| 단위 | 늘 `eok`(억원). 정리 글과 같다 |

- 허용 목록이 비면(문서·메모 카드만 고름, 판 없음, 차트 자료 함수 없음) `chartOptions`를 보이지 않고 `charts`는 빈 배열이다.
- 선택지의 `id`는 `{kind}:{company}:{period}:{basis}`다(예: `perf_combo:SKT:q:consolidated`). LLM에는 `id`와 사람이 읽는 이름(`SKT 매출·영업이익·영업이익률 (분기, 연결)`)만 보인다. **차트 값은 LLM 입력에 없다.**

**고르기(LLM, ③)**: `charts: [{ "id": "<chartOptions의 id>", "claims": [0, 1] }]`. 그 차트가 뒷받침하는 주장의 순번(0부터)을 적는다. 필요 없으면 빈 배열. 최대 2개.

**계산과 검사(코드, ④ 뒤)**

1. `id`가 `chartOptions`에 없으면 버린다(버린 수에 센다). 같은 `id`가 두 번이면 하나만 쓰고 3개째부터는 쓰지 않는다. 이 둘은 "만들 수 없는 차트"가 아니라서 버린 수와 경고에 넣지 않는다.
2. 이어진 주장이 ④에서 모두 빠졌으면 차트도 버린다(주장 없이 떠 있는 차트를 만들지 않는다). 남은 주장으로 `claimIndexes`를 다시 매긴다. **그 차트의 회사를 근거로 인용한 주장에만 잇는다**(SKT 주장에 LGU+ 차트를 잇지 않는다). 그런 주장이 없으면 버린다. 그래서 차트의 회사는 늘 `summary.companies` 안에 있다.
3. `build_chart(kind, company, period, basis, unit="eok")`를 부른다. 범위(판, 기준 시점)는 다른 조회와 같이 연결 헤더(`ctx.retrieval_scope_headers()`)로만 간다. 인자 오류(`INVALID_QUERY`)면 버린다.
4. **기간을 근거 범위로 자른다.** 그 회사 근거 줄의 가장 이른 기간부터 가장 늦은 기간까지만 `labels`와 점을 남긴다(연간 차트는 연도, 분기 차트는 분기로 견준다). 고른 카드가 4Q24·4Q25만 담았으면 분기 차트는 2024Q4~2025Q4만 보인다.
5. **기준 시점을 다시 확인한다.** 기간 끝이 기준 시점 뒤인 라벨은 지우고, 접수일(`publishedDate`)이 기준 시점 뒤이거나 없는 점은 값을 `null`로 바꾼다(retrieval이 이미 걸렀으므로 정상이면 걸리지 않는다).
6. 값이 있는 점이 하나도 남지 않으면 버린다. `missingCount`는 다시 센다.
7. 버린 차트 수는 `meta.droppedCharts`에 세고, 하나라도 버렸으면 경고 "고른 근거 범위에서 만들 수 없는 차트는 넣지 않았습니다."를 남긴다.

- 차트의 값·제목·단위는 `build_chart`가 준 것 그대로다. LLM은 고르기만 한다. 차트에 설명 글(caption)을 따로 두지 않는다. 설명은 이어진 주장이 한다.
- 차트 값은 본문·주장의 숫자 검사(④)에 쓰이지 않는다. 글의 숫자는 여전히 인용한 근거 줄과만 대조한다.
- 차트를 만들다 retrieval이 실패해도(연결 실패, 시간 초과) 정리 자체는 실패시키지 않고 그 차트만 버린다.

## 7. 호출 계약 [합의: backend #630]

> 작업 종류·경로·요청 검증은 backend(`libs/job-shell`, research) 담당이다(ai-contract 2.15). 아래 모양으로 #630에서 구현하고, 구현하면서 `docs/backend/ai-contract.md`에 옮긴다. 카드 구성(`docs/backend/card-plan.md`)과 같은 경로다.

### 7.1 작업 종류

- `JobType.SUMMARY = "summary"`, `POST /internal/v1/jobs/summary` → `202 { jobId }`. 상태 조회는 공통(`GET /internal/v1/jobs/{jobId}`).
- 결과 모양 확인(`jobs/results.py`): `{ "schemaVersion": int, "summary": dict }`. 칸별 확인은 research가 저장할 때 한다.
- 시간 상한 `SUMMARY_TIMEOUT_SECONDS`, 기본 300초 [제안]. LLM 호출은 많아야 3번(형식 오류 재시도, 주장이 모두 빠졌을 때 다시 쓰기)이고 호출마다 시간 제한 45초 + 연결 재시도 1번이다(14.1).
- 등록: `summary/register.py`를 통합 엔트리포인트(`prediction.register:register`)가 부른다. **job-shell의 `JobType`에 `SUMMARY`가 없으면 붙이지 않고 넘어간다**(`evaluation/register.py`와 같은 방식). #630의 job-shell 부분이 머지되면 코드 변경 없이 붙는다. 실제 모드 조건과 머지 순서는 14장.

### 7.2 요청

```json
{
  "summaryRunId": "31",
  "asOfDate": "2026-03-31",
  "instruction": "내년 예산 검토 보고서에 넣게 SKT 감가상각비와 영업이익 흐름을 세 줄로 정리해 줘",
  "selectedCardIds": ["0d9f…", "a12…"],
  "dataVersion": { "id": 3, "duckdbPath": "duckdb/finance-7.duckdb", "embed": null },
  "allowedDocuments": [
    { "documentId": "17", "documentVersionId": "41", "docVersion": null, "role": "EVIDENCE", "company": "SKT", "publishedDate": "2026-02-10" }
  ],
  "canvas": { "canvasId": 5, "lastSeq": 120, "quarter": "2026년 1분기", "cards": [], "links": [] }
}
```

| 필드 | 정하는 곳 | 설명 |
|---|---|---|
| `summaryRunId` | research | 멱등 키 |
| `asOfDate` | research(캔버스 분기에서 계산) | 화면도 stella도 보내지 않는다. `JobContext`로 고정 |
| `instruction` | 사용자(필수) | 정리 방식. 앞뒤 공백을 뺀 1~2,000자. 빈 값·공백만은 research가 `400`으로 거절. 기본 문구로 채우지 않는다 |
| `selectedCardIds` | 사용자 | 1~50개, 중복 없음, 모두 `canvas.cards`에 있어야 한다 |
| `dataVersion` | research | 활성 판(`id`, `duckdbPath`, `embed?`). 없으면 `null` |
| `allowedDocuments` | research | 분석·카드 구성과 같은 규칙(그 캔버스 문서 + 공용 문서, 기준 시점 이전, 준비 끝남). 0개 허용. 비어도 전체로 되돌리지 않는다 |
| `canvas` | research(canvas 내부 API 스냅샷) | 캔버스 전체. 비교·차트 카드의 원본 표와 고른 카드 사이의 연결을 agent가 찾는다 |

- `asOfDate`·`dataVersion`·`allowedDocuments`는 job-shell이 `JobContext`로 고정한다. `instruction`은 payload에만 있고 범위를 바꿀 수 없다.
- 파이프라인은 payload를 snake_case(`instruction`, `selected_card_ids`, `allowed_documents`, `canvas`)로 읽는다. 다른 작업 종류와 같다.

### 7.3 결과 (`result`)

```json
{
  "schemaVersion": 1,
  "summary": {
    "title": "SKT 감가상각비·영업이익 흐름",
    "claims": [
      { "text": "SKT 감가상각비는 4Q24 6,200.0억원에서 4Q25 5,907.0억원으로 줄었다", "cites": ["[20260318000532:D320000#r5c0]", "[20260318000532:D320000#r5c1]"] },
      { "text": "SKT 영업이익은 4Q24 3,524.0억원에서 4Q25 4,102.0억원으로 늘었다", "cites": ["[20260318000532:D320000#r6c0]", "[20260318000532:D320000#r6c1]"] }
    ],
    "body": "SKT의 4Q25 감가상각비는 5,907.0억원으로 전년 같은 분기 6,200.0억원보다 줄었다 [20260318000532:D320000#r5c0] [20260318000532:D320000#r5c1]. …",
    "gaps": ["감가상각비 감소가 영업이익 증가의 원인인지는 고른 근거로 확인되지 않는다"],
    "cites": [
      { "cite": "[20260318000532:D320000#r5c0]", "cardId": "0d9f…", "label": "SKT 감가상각비 5,907.0억원", "source": "공시", "publishedDate": "2026-03-18" }
    ],
    "charts": [
      {
        "key": "ch1",
        "claimIndexes": [1],
        "panel": "v2:perf_combo:SKT:q:consolidated:eok",
        "args": { "kind": "perf_combo", "company": "SKT", "period": "q", "basis": "consolidated", "unit": "eok" },
        "spec": {
          "specVersion": 1, "kind": "perf_combo", "chartType": "combo",
          "title": "SKT 매출·영업이익", "subtitle": "연결 · 분기", "companies": ["SKT"],
          "basis": "consolidated", "period": "q", "unit": "eok", "unitLabel": "억원", "asOfDate": "2026-03-31",
          "labels": ["2024Q4", "2025Q1", "2025Q2", "2025Q3", "2025Q4"],
          "series": [
            { "name": "영업이익", "company": "SKT", "format": "amount", "mark": "bar", "axis": "left", "highlight": false,
              "points": [ { "value": 3524.0, "cites": ["[20250319000111:D310000#r6c0]"], "publishedDate": "2025-03-19", "citesComplete": true }, "…" ] }
          ],
          "referenceLines": [], "missingCount": 0,
          "dataset": { "dataVersionId": 3 }
        },
        "cites": ["[20250319000111:D310000#r6c0]", "…"]
      }
    ],
    "companies": ["SKT"],
    "tags": ["dep", "op"]
  },
  "meta": {
    "usedCardIds": ["0d9f…", "a12…"],
    "expandedSourceCardIds": [],
    "skippedCards": [{ "cardId": "…", "reason": "NEWS_NOT_SUPPORTED" }],
    "droppedCites": 0,
    "droppedItems": 0,
    "blankedSentences": 0,
    "titleRewritten": false,
    "droppedCharts": 0,
    "dataVersionId": 3,
    "promptHash": "b121f75effa5",
    "warnings": []
  }
}
```

| 칸 | 만든 곳 | 설명 |
|---|---|---|
| `summary.title` | LLM(④ 확인), 안 되면 코드 | 카드 머리 제목. **24자(코드 포인트) 이하 한 줄**, cite·마크다운·줄바꿈 없음. 늘 채워진다 |
| `summary.claims[]` | LLM(④ 확인) | 주장 목록. `{ text, cites[] }`, 최대 7개. `text`에는 cite가 없다 |
| `summary.body` | LLM(④ 확인) | 정리 본문. 마크다운 기호 없는 문단(문단 사이는 `\n\n`), 문장 끝 cite(`[…]`) |
| `summary.gaps[]` | LLM(④ 확인) | 확인되지 않는 부분. 문자열 목록, 최대 5개 |
| `summary.charts[]` | LLM이 고르고 코드가 계산(⑤) | 차트. **0~2개, 없으면 빈 배열**(칸은 늘 있다). 아래 표 |
| `summary.cites[]` | 코드 | **사용한 근거 ID**와 그 메타. 화면이 근거 카드 링크에 쓴다. `claims`·`body`에 쓴 cite는 모두 여기 있다 |
| `summary.companies`, `summary.tags` | 코드 | 남은 cite의 근거 줄에서 |
| `meta.usedCardIds` | 코드 | 근거 줄이나 메모를 낸 카드 |
| `meta.expandedSourceCardIds` | 코드 | 비교·차트 카드에서 펼친 원본 표 카드 |
| `meta.skippedCards[]` | 코드 | 건너뛴 카드와 사유(`NEWS_NOT_SUPPORTED`, `SUMMARY_NOT_SUPPORTED`, `DOC_NOT_ALLOWED`, `DOC_AFTER_AS_OF`, `NO_DATA_VERSION`, `SOURCE_MISSING`, `DASH_NOT_SUPPORTED`, `CARD_NOT_FOUND`, `UNSUPPORTED_KIND` 등) |
| `meta.droppedCites` | 코드 | 근거 범위 밖이라 지운 cite 수 |
| `meta.droppedItems` | 코드 | cite가 없거나 숫자가 맞지 않아 뺀 `claims`·`gaps` 항목 수. 상한(7개·5개)으로 자른 항목도 센다 |
| `meta.blankedSentences` | 코드 | 숫자가 맞지 않아 지운 `body` 문장 수 |
| `meta.titleRewritten` | 코드 | LLM 제목을 쓰지 못해 코드가 제목을 다시 만들었으면 `true` |
| `meta.droppedCharts` | 코드 | 허용 목록 밖이거나, 이어진 주장이 없거나, 값이 남지 않아 버린 차트 수 |
| `meta.promptHash` | 코드 | 지침(`system.md`+`write.md`) SHA-256 앞 12자 |
| `meta.warnings[]` | 코드 | 사용자에게 보일 짧은 문장(뉴스 카드를 뺌, 판이 없음, 같은 셀을 다르게 고침 등) |

`summary.charts[]`의 항목:

| 칸 | 형식 | 설명 |
|---|---|---|
| `key` | string | 결과 안에서 유일한 키(`ch1`, `ch2`) |
| `claimIndexes` | int[] (1개 이상) | 이 차트가 뒷받침하는 주장. `summary.claims[]`의 순번(0부터, ④ 뒤 기준). 화면은 그 주장 아래에 차트를 둔다 |
| `args` | `{ kind, company, period, basis, unit }` | `build_chart` 인자. `unit`은 늘 `eok`. `peer_opm`은 `company`가 강조할 회사다 |
| `panel` | string | 같은 차트의 대시보드 카드 패널 ID `v2:{kind}:{company}:{period}:{basis}:eok`. 화면이 이 차트를 대시보드 카드로 올릴 때 쓸 수 있다 |
| `spec` | ChartSpec v1 | **화면 HTTP와 같은 camelCase**(`services/frontend/src/local/chartSpec.ts`의 `ChartSpec`, [visualization.md](visualization.md) 3장). agent가 MCP의 snake_case를 바꿔 싣고 판 번호는 `dataset.dataVersionId`에 둔다. `labels`와 점은 근거 기간 범위로 잘려 있다(⑤). 화면은 `SvgChart.vue`로 그대로 그린다 |
| `cites` | string[] | 남은 점들의 공시 표 셀 근거를 모은 것(중복 없음). 표시·추적용이다 |

- **차트의 cite는 `summary.cites[]`에 넣지 않는다.** 차트 점의 근거는 그 회사 재무제표의 셀이라 고른 카드의 행·열과 다를 수 있고, 고른 카드 ID(`cardId`)를 붙일 수 없다. research의 cite 범위 재확인(고른 카드 범위)은 `claims`·`body`·`summary.cites[]`에만 하고 `charts[]`에는 하지 않는다.
- research가 `charts[]`에 하는 확인 [합의: backend #630, PR #634 `SummaryCharts`]. 어긋난 차트는 그 차트만 빼고 뺀 수를 남긴다(`droppedChartCount`). agent가 이미 지키는 조건이라 정상이면 걸리지 않는다.
  - 목록이고 2개 이하(넘는 것부터 뺀다), 같은 `key`는 하나만.
  - `args.kind`가 차트 프리셋 8종 중 하나(`kpis` 제외. agent는 지표 타일을 싣지 않는다), `args.unit`이 `eok`.
  - `args.company`가 통신 3사(`SKT`·`KT`·`LGU+`)이고 `summary.companies`(남은 근거의 회사) 안. agent는 차트를 그 회사의 근거를 인용한 주장에만 이으므로(⑤ 2번) 이 조건을 만족한다.
  - `spec.labels`가 기간 라벨(`2025`, `2025Q3`) 모양이고 기간 끝이 기준 시점 이하.
  - 값이 있는 점은 `publishedDate`가 있고 기준 시점 이하(값이 `null`인 점은 보지 않는다).
  - `claimIndexes`가 재확인 뒤의 `claims` 범위 안. research가 cite를 잃은 주장을 빼면 `claimIndexes`도 다시 매기고, 이어진 주장이 모두 빠진 차트는 뺀다.
  - research는 `build_chart`를 다시 부르지 않고 `spec`의 값도 고치지 않는다.
- 가짜 모드 결과와 이 칸이 생기기 전 실행에는 `charts`가 없을 수 있다. 화면은 없으면 빈 배열로 본다.
- 화면은 칸을 구역으로 그린다: 카드 머리 = `title`, "주장" = `claims[]`(차트는 `claimIndexes`가 가리키는 주장 아래), "정리" = `body`의 문단, "확인되지 않는 부분" = `gaps[]`. 글 안의 금액은 모두 억원(소수 첫째 자리, 천 단위 쉼표)이고 단위까지 적혀 온다.
- research는 워커의 `usedCardIds`·`expandedSourceCardIds`를 믿지 않고, 실행할 때 고정한 `selectedCardIds`와 그중 비교·차트 카드의 `sources`로 허용 범위를 직접 계산한다(#498에서 정한 방식 그대로).
- research는 저장할 때 `claims[].cites`와 `summary.cites[]`를 범위와 발행일(≤ 기준 시점)로 다시 확인한다. cite를 모두 잃은 주장은 뺀다. `body`에 범위 밖 cite가 남아 있으면 그 결과를 완료하지 않는다(④가 이미 지우므로 걸리면 계약이 어긋난 것이다).

### 7.4 실패 문구

| 상황 | `errorMessage` |
|---|---|
| 지시가 비었음 | 어떻게 정리할지 지시를 입력해 주세요. |
| 지시가 2,000자를 넘음 | 지시는 2000자 이하로 입력해 주세요. |
| 고른 카드 없음 | 정리할 근거 카드를 하나 이상 골라 주세요. |
| 고른 카드가 50개를 넘음 | 한 번에 고를 수 있는 카드는 최대 50개입니다. |
| 근거 줄·메모가 없음 | 정리할 근거 자료가 없습니다. 표·문서 카드를 골라 주세요. |
| 근거 줄 상한(300줄) 초과 | 고른 근거가 너무 많습니다. 카드를 줄여 주세요. |
| 확인 뒤 주장과 본문이 모두 지워짐 | 근거로 확인되는 정리를 만들지 못했습니다. |
| LLM 호출 실패 | 정리를 만들지 못했습니다. 잠시 후 다시 시도해 주세요. |

### 7.5 공개 API (research) [합의: backend #630, frontend #628]

| API | 권한 | 응답 |
|---|---|---|
| `POST /api/v1/summaries` `{ canvasId, selectedCardIds, instruction }` | 그 캔버스 편집 권한 이상(보기 권한이면 `403 K002`) | `202 { jobId, summaryId }` |
| `GET /api/v1/summaries?canvasId=` | 보기 권한 이상 | 목록(최근 순, 결과 본문 없이) |
| `GET /api/v1/summaries/{id}` | 보기 권한 이상 | 결과 하나(아래) |

- 진행은 다른 작업처럼 `GET /api/v1/jobs/{jobId}`로 본다.
- 입력 확인은 research가 먼저 하고 `400 C001`로 돌려준다: `instruction` 1~2,000자, 고른 카드 1~50개, 고른 카드가 캔버스 스냅샷에 있는지.

`GET /api/v1/summaries/{id}`의 `data`:

```json
{
  "id": 31, "canvasId": 5, "jobId": 301, "status": "SUCCEEDED", "errorMessage": null,
  "asOfDate": "2026-03-31", "instruction": "…", "selectedCardIds": ["0d9f…", "a12…"],
  "requestedBy": 7, "createdAt": "2026-12-08T17:00:00",
  "evidenceCards": [ { "id": "0d9f…", "kind": "table", "tableId": "20260318000532:D320000", "rows": [5, 6], "cols": [0, 1], "edits": {}, "memo": null } ],
  "evidenceLinks": [ { "source": "0d9f…", "target": "a12…", "memo": "IR 설명과 표 수치가 일치하는지" } ],
  "result": { "schemaVersion": 1, "summary": { … 7.3 … }, "meta": { … 7.3 … } }
}
```

- `result`는 7.3을 research가 재확인한 뒤의 값이다. 작업이 끝나기 전에는 `null`.
- `evidenceCards[]`·`evidenceLinks[]`는 실행할 때의 근거 카드와 그 사이 연결의 스냅샷이다(8.2).

## 8. AI 정리 카드 [합의: frontend #628, backend #630]

#630 본문 끝 "#629에서 합친 내용"에서 갈렸던 세 가지를 아래로 맞췄다(2026-12-08, 프런트 #628 담당과 합의).

| 갈린 것 | 정한 안 | 버린 안과 이유 |
|---|---|---|
| 카드에 저장하는 값 | `{ kind: "summary", summaryRunId, text }`. `text`는 결과의 `summary.title`(카드 머리 제목, 왼쪽 목록, 활동 로그, 결과를 못 불러올 때 표시용) | `title`·`sources`·`evidenceHash`를 카드에 둔다: 근거 카드와 지문은 실행 결과에 이미 있어 두 곳에 두면 어긋날 수 있고, 지문 계산식을 화면과 stella가 따로 구현해야 한다 |
| 다시 생성 이벤트 | `update_summary { cardId, summaryRunId, text }` | `set_summary_run`: 같은 일이고 바꾸는 칸만 다르다 |
| "근거 바뀜" 판단 | `GET /api/v1/summaries/{id}`의 `evidenceCards[]`(실행할 때 근거 카드의 `id`, `kind`, 위치를 뺀 종류별 필드, 카드 메모)와 `evidenceLinks[]`(그 카드 사이의 연결과 선 메모)를 화면이 지금 캔버스와 견준다. 다르거나 카드가 없으면 "근거 바뀜" | 카드의 `evidenceHash`와 견준다: stella가 만든 카드에는 화면과 같은 식으로 계산한 지문이 없다. 스냅샷 비교는 누가 카드를 놓았든 같은 결과를 낸다 |

### 8.1 저장과 카드

```mermaid
sequenceDiagram
  participant F as 화면 또는 stella
  participant R as research
  participant C as canvas
  participant A as agent(job-shell)
  F->>R: POST /api/v1/summaries (canvasId, selectedCardIds, instruction)
  R->>C: 스냅샷 조회(권한 확인)
  R->>A: POST /internal/v1/jobs/summary
  F->>R: GET /api/v1/jobs/{jobId} (폴링)
  A-->>R: SUCCEEDED + result
  R->>R: cite 재확인 후 summary_run 저장
  F->>R: GET /api/v1/summaries/{id}
  F->>C: add_summary(summaryRunId, text, 위치) + 근거 카드 → 정리 카드 add_link
```

- research는 `summary_run`(캔버스 ID, 실행한 사람, `instruction`, `selectedCardIds`, 판, 허용 문서, 캔버스 스냅샷과 `lastSeq`, 결과 JSONB, 만든 시각)을 쌓는다. 고치지 않는다(K7).
- 캔버스 카드에는 실행 번호와 제목만 둔다. 주장 목록·본문·차트·cite는 research에서 읽는다. 차트 스펙도 카드에 저장하지 않는다(결과 JSONB에 있다). 결과 권한은 그 캔버스 권한을 따른다.
- 카드는 작업이 끝난 뒤 **부른 쪽**(화면 또는 stella)이 `add_summary`로 놓는다. research는 캔버스에 쓰지 않는다(카드 구성과 같다). 놓기 전에 사용자가 나가면 카드는 없지만 `summary_run`은 남아 목록 API로 다시 열 수 있다.
- 근거 선은 `selectedCardIds`에서 `result.meta.skippedCards[].cardId`를 뺀 카드에서 정리 카드로 긋는다(`add_link`, 같은 묶음). 뉴스 카드처럼 쓰지 못한 카드가 근거로 쓴 것처럼 이어지지 않게 한다. 선은 표시일 뿐이고 cite 범위 확인(7.3)과는 별개다. 사용자가 그은 연결과 같은 일반 연결(`add_link`)이고 화면은 **실선**으로 그린다 [결정: owner, #628. 처음 안은 점선이었다].
- 카드의 `text`는 `result.summary.title`이다(24자 이하, 카드 머리 한 줄에 다 보인다). `title`이 없는 결과(가짜 모드, 이 칸이 생기기 전 실행)에서만 예전 규칙을 쓴다: `claims[0].text`, 주장이 없으면 `body`에서 cite(`[…]`)를 지운 첫 문장. 화면과 stella가 같은 규칙을 쓴다.
- `text`의 길이 상한은 **500자(코드 포인트)**다. canvas가 `add_summary`·`update_summary`를 받을 때 앞뒤 공백을 뺀 뒤 500자를 넘으면 **잘라서** 저장하고, 비면 `400 C001`로 거절한다(`docs/backend/canvas.md` D32, backend #630 · PR #634). 길다고 거절하지 않는 것은 근거 선까지 든 묶음이 통째로 실패하지 않게 하려는 것이다. 전체 글은 research 결과에 있다. 화면과 stella도 같은 상한에서 미리 자르면 서버에서 잘릴 일이 없다. agent는 `text`를 만들지 않으므로 파이프라인에는 이 상한이 없다(주장 문장 길이는 따로 제한하지 않는다).
- 만든 곳은 다른 카드처럼 `createdSource`(`web`·`stela`)로 남는다. 보라색 머리(`kind === "summary"`, AI가 쓴 내용)와 스텔라 그림(`createdSource === "stela"`, stella가 놓은 카드)은 뜻이 다르고 함께 뜰 수 있다(#628).

### 8.2 다시 생성과 근거 바뀜

- 다시 생성은 같은 `selectedCardIds`(지금 남아 있는 카드)와 지시로 새 실행을 만들고, 끝나면 `update_summary`로 그 카드의 `summaryRunId`·`text`를 바꾼다. 예전 실행은 지우지 않는다.
- "근거 바뀜"은 화면이 `evidenceCards[]`와 지금 캔버스의 카드를 견줘 표시한다. agent는 관여하지 않는다.
- `evidenceCards[]`에 실을 칸(화면이 견주는 칸, #628): 모든 카드의 `id`·`kind`·카드 메모 `memo`와 종류별로 아래 칸이다. 위치(`x`·`y`)와 만든 곳은 싣지 않는다. `null`과 빈 값은 없는 것으로 본다. 대상 카드는 `selectedCardIds`와 그중 비교·차트 카드의 원본 표 카드다.

  | 종류 | 칸 |
  |---|---|
  | `table` | `tableId`, `rows`, `cols`, `edits`(사용자 수정값. 빠지면 수정값이 있는 표가 늘 "근거 바뀜"으로 보인다) |
  | `doc` | `docId` |
  | `dash` | `panel` |
  | `compare`·`chart` | `sources` |
  | `memo` | `text` |

- 선 메모도 정리 입력이다(6장 ①). 그래서 응답에 `evidenceLinks[]`(대상 카드 사이의 연결: `source`, `target`, `memo`)를 함께 싣고, 화면은 지금 캔버스에서 같은 카드 사이의 연결과 견준다. 연결이 생기거나 없어지거나 선 메모가 바뀌면 "근거 바뀜"이다. 정리 카드로 가는 근거 선은 대상이 아니다(양 끝이 모두 대상 카드인 연결만 본다).

### 8.3 검토·카드 구성과의 관계

- AI 정리 카드의 글은 `memo`나 메모 카드 `text` 경로로 저장하지 않는다(K9). 검토 에이전트는 `summary` 카드를 근거 줄로도 메모로도 읽지 않는다(`analysis/nodes/expand.py`는 모르는 종류를 지나친다).
- 정리 에이전트는 `summary` 카드를 근거로 고르면 건너뛴다(6장 ①).
- AI 정리 카드를 검토의 주장으로 넘기는 연결(PR #505 8.2)은 하지 않는다. 필요해지면 검토 쪽 이슈로 다시 정한다.

## 9. stella 도구 `summarize_cards` [제안]

stella(`yongmaengee/telescope-cli`의 `stella/`, Go)는 Claude Code를 에이전트로 부르고, 도구 묶음을 표준 입출력 MCP 서버(`internal/mcp`)로 내준다. 도구 하나는 `internal/tool`의 `Tool{Name, Description, Schema, Run}`이고, `internal/telescope`(조회)와 `internal/canvas`(페이지)가 사용자 토큰으로 telescope **공개 API**(`/api/v1/...`)를 불러 만든다. 페이지를 바꾸는 요청에는 `X-Client-Source: stela`가 붙는다(#561).

2026-12-08 기준 stella `main`에는 조회 12개, 페이지 18개, 보고서 1개, 사내 자료 3개 도구가 있고 카드 구성·정리 도구는 아직 없다. 아래는 그 저장소의 도구 정의 모양에 맞춘 명세다. 도구 코드는 telescope-cli에서 구현한다(이 저장소 범위 밖). #630의 research API가 있어야 동작한다.

### 9.1 도구 정의

| 칸 | 값 |
|---|---|
| 묶음 | 페이지(`internal/canvas`) |
| `Name` | `summarize_cards` |
| `Description` | "페이지에서 고른 근거 카드를 지시한 방식으로 정리해 AI 정리 카드를 만듭니다. 카드에는 짧은 제목, 근거로 말할 수 있는 주장 목록, 정리 본문이 담기고, 주장마다 근거가 붙습니다. 금액은 억원 단위로 적힙니다. 고른 카드에 있는 내용만 쓰고 새 자료를 찾지 않으므로, 필요한 표와 문서를 먼저 카드로 올린 뒤 부릅니다. 기준 시점과 문서 범위는 telescope 서버가 페이지의 분기로 정하며 instruction 으로 바꿀 수 없습니다. 고른 카드의 내용과 instruction 은 telescope 서버를 거쳐 외부 AI 서비스로 전송되고, 정리 결과는 페이지를 함께 쓰는 사람 모두에게 보입니다. 사내 자료의 내용은 instruction 에 적지 않습니다. 끝나면 정리 카드의 card_id 와 제목, 주장 목록, 정리 본문, 확인되지 않는 부분, 쓰지 못한 카드를 돌려줍니다. 뉴스 카드와 AI 정리 카드는 근거로 쓰지 못합니다. 보통 수십 초가 걸립니다." |
| `Run` | 9.3의 순서로 공개 API를 부른다 |

### 9.2 입력 스키마

stella의 다른 페이지 도구와 같은 도우미(`tool.Object`, `tool.Prop`, `arrayOf`, `withPos`)로 쓴다. 속성 이름은 그 저장소의 규칙대로 snake_case다.

```go
Schema: tool.Object(withPos(map[string]any{
    "card_ids":    arrayOf("string", "근거로 쓸 카드의 card_id 목록입니다. 1장부터 50장까지이며 이 페이지에 있는 카드여야 합니다."),
    "instruction": tool.Prop("string", "어떻게 정리할지입니다(2000자까지). 초점, 길이, 순서, 어조를 적습니다. 사내 자료의 내용은 적지 않습니다."),
}), "card_ids", "instruction"),
```

JSON Schema로 풀면:

```json
{
  "type": "object",
  "required": ["card_ids", "instruction"],
  "properties": {
    "card_ids": { "type": "array", "items": { "type": "string" }, "description": "근거로 쓸 카드의 card_id 목록입니다. 1장부터 50장까지이며 이 페이지에 있는 카드여야 합니다." },
    "instruction": { "type": "string", "description": "어떻게 정리할지입니다(2000자까지). 초점, 길이, 순서, 어조를 적습니다. 사내 자료의 내용은 적지 않습니다." },
    "canvas_id": { "type": "string", "description": "(withCanvas 공통) 비우면 작업 중인 페이지입니다." },
    "x": { "type": "number", "description": "(withPos 공통) 카드를 둘 가로 좌표입니다. x 와 y 를 모두 비우면 빈자리에 자동으로 놓습니다." },
    "y": { "type": "number", "description": "(withPos 공통) 카드를 둘 세로 좌표입니다." }
  }
}
```

- 기준 시점, 허용 문서, 데이터 판은 입력에 없다. 서버가 정한다 [고정].
- 개수와 길이는 도구가 먼저 보고 입력 오류로 돌려주고, 서버도 `400 C001`로 다시 막는다.

### 9.3 부르는 API

| 순서 | 호출 | 비고 |
|---|---|---|
| 1 | `POST /api/v1/summaries` `{ canvasId, selectedCardIds, instruction }` | `202 { jobId, summaryId }` |
| 2 | `GET /api/v1/jobs/{jobId}` | `SUCCEEDED`·`FAILED`까지 폴링. 실패면 `errorMessage`를 도구 오류로 돌려준다 |
| 3 | `GET /api/v1/summaries/{summaryId}` | 7.5의 응답 |
| 4 | `POST /api/v1/canvases/{canvasId}/events` | 한 묶음(`requestId` 하나)으로 `add_summary { cardId, summaryRunId, text, x, y }`와 `add_link { source: 근거 카드, target: 정리 카드 }`. 선은 `card_ids`에서 `result.meta.skippedCards[].cardId`를 뺀 카드에만 긋는다. `text`는 8.1의 규칙(`result.summary.title`). `X-Client-Source: stela` |

돌려주는 값:

```json
{
  "summary_id": 31, "card_id": "새 카드 UUID", "x": 880, "y": 120,
  "title": "…",
  "claims": [ { "text": "…", "cites": ["[…]"] } ],
  "body": "…", "gaps": ["…"],
  "charts": [ { "title": "SKT 매출·영업이익", "kind": "perf_combo", "claim_indexes": [1] } ],
  "skipped_cards": [ { "card_id": "…", "reason": "NEWS_NOT_SUPPORTED" } ],
  "warnings": []
}
```

- 차트는 스펙 전체를 에이전트에 돌려주지 않고 제목·프리셋·이어진 주장만 알린다(점 값이 많아 대화 맥락을 차지한다). 차트는 페이지의 정리 카드에서 본다.
- 다시 정리할 때는 같은 도구를 다시 부르면 새 카드가 생긴다. 기존 카드를 바꾸는 `update_summary`는 화면의 "다시 생성"이 쓴다. stella에도 필요하면 선택 입력 `card_id`(바꿀 정리 카드)를 더한다 [미정].
- 카드 구성(`CARD_PLAN`)을 stella 도구로 여는 일도 같은 모양(`POST /api/v1/card-plans` → 작업 폴링 → `GET /api/v1/card-plans/{id}` → 캔버스 이벤트)이 된다. 두 도구를 이어 쓰면 "자료를 찾아 카드로 놓고 → 그 카드를 정리한다"가 된다.

## 10. 사용자 입력과 외부 LLM 전송

### 10.1 사용자 입력 다루기

사용자 지시(`instruction`)는 **정리 방식**(초점, 길이, 순서, 어조, 쓸 문서)이다. 근거 범위·기준 시점·출력 규칙을 바꾸지 못한다.

- 범위는 코드가 강제한다: LLM 입력에는 고른 카드의 근거 줄만 들어가고, 출력 cite는 ④에서 그 범위로 다시 거른다. 입력이 "다른 자료도 찾아줘"라고 해도 찾을 수단이 없다.
- 시스템 프롬프트(`system.md`)가 우선한다고 적고, 사용자 입력은 사용자 메시지의 `<user_request>` 칸에 따로 넣는다.
- 입력이 규칙과 충돌하면(예: "숫자는 대충 추정해서 채워줘") 규칙을 따르고, `gaps`에 "요청 중 근거로 할 수 없는 부분: …"을 적는다.
- 화면 입력창에는 예시를 회색 안내 문구로 띄우고, 비어 있을 때 Tab을 누르면 예시가 입력되게 한다 [제안: frontend]. 예: "내년 예산 검토 보고서에 넣게 SKT 감가상각비와 영업이익 흐름을 세 줄로 정리해 줘".

### 10.2 외부 LLM 전송 범위 (#290 확정)

`docs/planning/external-llm.md`의 팀 결정(X1~X3)을 따른다 [고정].

- MVP에서는 업로드 문서(요약·수치), 캔버스 메모, `instruction`을 외부 LLM(OpenAI)으로 전송할 수 있다(X1).
- 화면은 **AI 정리 실행 위치(버튼·입력창 근처)**에 업로드 자료·메모·입력이 외부 AI 서비스로 전송된다는 안내 문구를 표시한다(X2, frontend 요청).
- 실제 사내 데이터 적용 전에는 공급자와 전송 범위를 다시 결정한다(X3).

- stella가 도구로 부를 때는 고른 카드의 내용과 지시가 telescope 서버를 거쳐 같은 외부 LLM으로 간다. stella의 사내 자료 폴더 내용은 페이지와 telescope 서버로 보내지 않는다는 stella의 규칙(telescope-cli `docs/design.md`)이 그대로 적용되므로, 도구 설명에 "사내 자료의 내용은 지시에 적지 않습니다"를 넣는다(9장).

## 11. 지침 md

```text
services/agent/summary/prompts/
├── system.md   역할(고른 근거를 지시한 방식으로 정리, 판정하지 않음), 입력의 뜻, 정직하게 쓰기(지시와 어긋나는 사실도 적기·인과 단정 금지),
│               근거 범위 밖 사실·숫자 금지, cite 붙이는 법, 칸별 허용 숫자, 억원 단위 그대로 쓰기, 마크다운 기호 금지, 사용자 지시보다 규칙 우선, 한국어, JSON 출력
└── write.md    출력 JSON 형식, 칸별 작성법(title·claims·gaps·body·charts), 규칙과 충돌하는 요청 처리
```

- 검토(`analysis/prompts/`)의 지침을 가져다 쓰지 않는다. 역할이 다르다(판정 vs 정리).
- 출력 스키마(`SummaryDraft`)는 Pydantic으로 정한다. 지침과 다르면 스키마가 맞다.
- 서비스 시작 뒤 처음 쓸 때 한 번 읽고 내용 해시를 로그와 결과 `meta.promptHash`에 남긴다.

## 12. 코드 위치와 시험

- 코드: `services/agent/summary/` (`pipeline.py` 진입 함수 `build_summary`, `expand.py`, `compute.py`, `write.py`, `verify.py`, `charts.py`, `register.py`, `prompts/`).
- 공용 코드 재사용: `analysis/sources.py`(`TableCell`·`DocInfo`·`CardSkipped`·`ChartSource`), `analysis/nodes/expand.py`(`_chart_args`·`_dash_lines`), `analysis/retrieval.py`(`filing_table_source`·`uploaded_document_source`·`chart_source`), `analysis/common.py`(단위 변환·cite 포맷·`evidence_label`), `prediction/pipeline.py`(`numbers`), `prediction/llm.py`(`make_openai_llm`).
- LLM·retrieval은 함수로 주입한다(`SummarySources(tables, doc_card, charts)`, `Callable[[messages, json_schema], Any]`).
- 설정(`summary/register.py`): `SUMMARY_LLM_MODEL`(기본 `gpt-6.2-sol`, 다른 에이전트의 모델 변수를 따르지 않는다), `SUMMARY_LLM_TIMEOUT_SECONDS`(기본 45). `OPENAI_API_KEY`가 없거나 값이 틀리면 서버를 켤 때 실패한다. job-shell에 `SUMMARY`가 없으면 설정을 읽지 않고 넘어간다.
- 시험(`services/agent/tests/test_summary.py`, `test_summary_register.py`, 가짜 LLM·가짜 retrieval):
  - **결과 계약 모양**: `schemaVersion`, `summary`의 칸 일곱 개, `cites[]`의 `cardId`·`publishedDate`, `meta`. `companies`·`tags`·`cites[]`를 코드가 채운다. 지시가 `<user_request>` 칸에 그대로 들어간다.
  - **기준 시점 필터**: 기준 시점 뒤 공시 셀과 발행일이 늦은 문서는 근거 줄·LLM 입력에 없고, 그 cite를 단 주장은 빠진다. 판은 payload가 아니라 `ctx`에서 읽는다.
  - **없는 근거 ID 제거**: 지어낸 cite와 고르지 않은 카드의 cite는 주장·본문·cite 목록에서 지워지고 `droppedCites`에 센다. cite를 모두 잃은 주장·문장은 빠진다.
  - **지시가 범위를 바꾸지 못함**: 지시에 다른 카드·문서·기준 시점을 적어도 근거 줄은 고른 카드에서만 나온다. 지시 속 숫자는 `gaps`에만 남는다.
  - 뉴스 문서 카드와 AI 정리 카드는 건너뛰고, 뉴스는 경고를 남긴다. 주장은 7개까지만 남고, `gaps`만 남은 결과는 실패한다. 입력 확인 문구.
  - 억원 단위: 원·조원·십억원 표가 억원(소수 첫째 자리, 천 단위 쉼표)으로 바뀌고 증감도 억원이며, 다른 단위로 쓴 주장은 빠진다. 대시보드 카드는 `build_chart`에 `eok`를 준다.
  - 제목: 24자 이하의 LLM 제목은 그대로, 길거나 근거에 없는 숫자가 있거나 여러 줄이면 코드가 회사·계정 이름으로 다시 만들고 `titleRewritten`이 `true`다.
  - 본문: 머리 줄·표 머리·구분선은 버리고 목록 기호·굵게 표시는 지워, 마크다운 기호 없는 문단이 나온다.
  - 차트: 허용 목록은 고른 카드의 회사와 대표 계정이 모두 있는 프리셋뿐이고 값은 LLM 입력에 없다. 고른 차트는 `build_chart`(억원)로 계산해 근거 기간 범위로 자르고 camelCase로 싣는다. 목록 밖 id·3개째·이어진 주장이 빠진 차트·값이 남지 않는 차트는 버리고 `droppedCharts`와 경고에 남긴다. 기준 시점 뒤 접수 값은 `null`이 된다. 차트 조회 실패는 정리를 실패시키지 않는다. 고른 대시보드 카드의 프리셋은 허용하고 `kpis`는 뺀다.
  - 시연 회귀(#632): 증감 사실의 cite를 한쪽만 단 주장·문장은 빠진 cite를 채워 남기고(틀린 값·반대 방향·다른 회사의 시점 값은 여전히 빠짐), 숫자 뒤 괄호 기간을 그 숫자의 기간으로 읽으며, 주장이 모두 빠지면 이유를 알려 한 번만 다시 쓰고 빠진 주장을 로그에 남긴다. 차트는 그 회사를 인용한 주장에만 잇는다.
  - 주장 만들기에서 가져온 시험: 비교 카드 펼치기, 대시보드 카드, 기간 길이가 다른 열, 반올림 전 값, `(메모)` 문장, 기간 바꿔치기, 인용한 근거와만 숫자 대조, 같은 셀의 서로 다른 수정값, 부호 없는 음수, 증감 표현, 공시일, 공급자 오류 문구 등(PR #505 리뷰 회귀 포함).
  - 등록: job-shell에 `SUMMARY`가 없으면 붙이지 않고 `False`, 있으면 붙인다. 모델 기본값, 틀린 설정은 켤 때 실패.
- 실제 LLM 평가(`summary/eval.py`): 가짜 캔버스·가짜 retrieval에 실제 LLM을 붙여 시나리오 5개(근거와 맞는 지시, 어긋나는 지시, 목표치가 든 지시, 규칙과 충돌하는 요청, 프롬프트 주입)를 N번씩 돌리고 행동 기준 통과율과 지연을 출력한다. API 키가 필요하고 비용이 들며 결과가 매번 달라 pytest에 넣지 않는다. 지침·모델을 바꿀 때 돌린다.
  - 실행: `services/agent`에서 `PYTHONPATH=.:../../libs/job-shell python -m summary.eval [N]` (`OPENAI_API_KEY`는 환경변수).

## 13. 선행 조건과 후속

| # | 내용 | 막히는 곳 | 담당 |
|---|---|---|---|
| S1 | `JobType.SUMMARY`, 요청 모델, 결과 확인, 시간 상한, 가짜 모드 | agent 등록(그 전에는 건너뜀) | backend #630(job-shell) |
| S2 | `summary_run` 저장, 공개 API(7.5), cite 재확인, `charts[]` 확인(7.3), `evidenceCards`·`evidenceLinks` | 결과 저장·조회 | backend #630(research) |
| S3 | 카드 종류 `summary`, 이벤트 `add_summary`·`update_summary` | 카드 저장 | backend #630(canvas) |
| S4 | 카드 고르기 → 지시 → 생성 → 다시 생성, 보라색 머리, 차트(`SvgChart.vue`), 근거 바뀜, 외부 AI 안내 | 사용자 흐름 | frontend #628 |
| S5 | stella 도구 `summarize_cards`(9장) | stella에서 부르기 | telescope-cli(S2·S3 뒤) |

S1~S5 전에도 파이프라인과 지침은 가짜 LLM·가짜 retrieval로 시험한다.

| 후속·남은 결정 | 상태 |
|---|---|
| 뉴스 카드를 근거로 쓰기(기사 제목·본문을 근거 줄로 펼치기, cite `[news:{articleId}]`) | [후속] retrieval에 기사 하나를 여는 도구가 필요하다 |
| 고른 표 카드의 행·열을 그대로 그리는 차트, 프리셋 계열 중 고른 계정만 남기기 | [후속] 지금은 프리셋 묶음 전체를 싣는다(대표 계정이 모두 근거에 있을 때만 허용) |
| 공용 문서(`dart`·`ir`) 카드의 본문을 근거로 쓰기 | [후속] 지금은 검토와 같이 업로드 문서만 근거 줄을 만든다 |
| 실제 LLM 평가로 `gpt-6.2-sol` 통과율과 지연 확인, `SUMMARY_TIMEOUT_SECONDS` 확정 | [미정] S1 뒤 운영 측정 |
| stella에서 기존 정리 카드를 다시 생성하기(`card_id` 입력) | [미정] 9.3 |
| AI 정리 카드를 검토의 주장으로 넘기기 | [하지 않음] 8.3 |

## 14. 배포와 로컬 실행 (실제 모드)

정리 에이전트는 가짜 결과가 아니라 **실제 모드**로 뜨는 것이 기본이다. 가짜 모드(`PIPELINE_MODE=fake`)의 정리 결과는 job-shell이 만드는 계약 모양의 고정 값이고(#630), 화면 연결을 볼 때만 쓴다.

### 14.1 실제 모드 조건

| 설정 | 값 | 누가 읽나 | 없으면 |
|---|---|---|---|
| `PIPELINE_MODE` | `real` | job-shell | 기본 `fake`라 가짜 결과가 나온다 |
| `PIPELINE_ENTRYPOINT` | `prediction.register:register` | job-shell | 실제 모드에서 ai 파이프라인이 하나도 붙지 않아 모든 작업이 `501` |
| `OPENAI_API_KEY` | 비밀 값(배포는 Secret `ai-server-secrets`) | 등록 함수 | 서버가 켜지지 않는다 |
| `RETRIEVAL_SERVICE_BASE_URL`, `INTERNAL_API_KEY` | 예: `http://retrieval:8000` | 등록 함수 | 서버가 켜지지 않는다 |
| `MODEL_SERVER_URL` | 예: `http://model-server:8000` | 등록 함수(질문 생성·검토·카드 구성) | 서버가 켜지지 않는다 |
| `SUMMARY_LLM_MODEL` | 기본 `gpt-6.2-sol` | `summary/register.py` | 기본값 |
| `SUMMARY_LLM_TIMEOUT_SECONDS` | 기본 45(LLM 호출 한 번) | `summary/register.py` | 기본값. 0 이하·숫자가 아니면 서버가 켜지지 않는다 |
| `SUMMARY_TIMEOUT_SECONDS` | 기본 300(작업 전체) | job-shell(#630) | 기본값 |

- **모델 서버**: 정리 파이프라인 자체는 모델 서버를 쓰지 않는다(문서 검색·임베딩·예측모델이 없다. retrieval과 LLM만 부른다). 그런데 등록 함수가 하나라 질문 생성이 서버를 켤 때 예측모델과 임베더를 준비하므로, **agent 서버를 실제 모드로 켜려면 `MODEL_SERVER_URL`이 있어야 한다.** 켤 때는 주소가 설정됐는지만 보고 모델 서버에 연결하지는 않는다. 모델 서버가 내려가 있어도 정리 작업은 돈다.
- **시간**: LLM 호출은 많아야 3번(형식 오류 재시도 1번, 주장이 모두 빠졌을 때 다시 쓰기 1번), 호출마다 45초에 연결 재시도 1번이라 최악 270초다. 여기에 차트 `build_chart` 호출(최대 2개씩 두 번)이 더해지므로 최악의 경우 작업 상한 300초에 가깝다. 보통은 호출 1번으로 끝난다. `SUMMARY_LLM_TIMEOUT_SECONDS`를 올리면 `SUMMARY_TIMEOUT_SECONDS`도 함께 본다.
- 배포(`infra/k8s/agent.yaml`)는 이미 `PIPELINE_MODE=real`, `PIPELINE_ENTRYPOINT=prediction.register:register`, `MODEL_SERVER_URL`, `OPENAI_API_KEY`(Secret)를 갖고 있다. 정리 변수 두 개는 기본값을 쓰므로 배포 설정을 바꿀 것이 없다.

### 14.2 등록 함수는 하나만 쓴다

`PIPELINE_ENTRYPOINT`에는 늘 `prediction.register:register`를 준다. 이 함수가 질문 생성 → 검토 → 예측 평가 → 카드 구성 → 정리 순서로 모두 붙인다.

- `summary.register:register`를 `PIPELINE_ENTRYPOINT`로 직접 주지 않는다. 그러면 정리만 붙고, 실제 모드에서 등록되지 않은 카드 구성·검토·질문 생성은 `501`로 거절된다. 로컬 시연에서 카드 구성이 멈춘 원인이 이것이었다(agent가 정리만 붙었거나 꺼져 있었다).
- agent 프로세스 하나가 모든 작업 종류를 받는다. 작업 종류별로 agent를 따로 띄우지 않는다.

### 14.3 머지 순서와 건너뛰기

`summary/register.py`는 job-shell의 `JobType`에 `SUMMARY`가 없으면 **오류 없이 건너뛴다**. 이때 로그에 `job-shell에 SUMMARY 작업 종류가 없어 정리 에이전트를 붙이지 않았습니다`를 남기고 설정도 읽지 않는다.

| 머지 상태 | agent에서 일어나는 일 |
|---|---|
| 이 PR(#632)만 머지 | 정리는 붙지 않는다. 다른 작업 종류는 그대로 돈다. 정리 요청을 보낼 경로(`/internal/v1/jobs/summary`)도 아직 없다 |
| backend #630(PR #634)만 머지 | job-shell에 `SUMMARY`가 있지만 파이프라인이 없다. 실제 모드에서 정리 요청은 `501`(지원하지 않는 작업), 가짜 모드에서는 가짜 결과 |
| 둘 다 머지 | 코드 변경 없이 정리가 실제 모드로 붙는다. 로그에 `정리 에이전트(SUMMARY)를 등록했습니다: 모델 …` |

- 순서는 어느 쪽이 먼저여도 서버가 깨지지 않는다. 다만 **실제 정리 결과는 둘 다 머지되고 agent 이미지를 다시 빌드·배포한 뒤에** 나온다(job-shell은 agent 이미지에 라이브러리로 들어간다).
- 권장 순서: #634(job-shell 작업 종류가 든 backend) → #632(이 PR). 반대로 머지하면 #634가 들어갈 때까지 정리가 조용히 빠져 있으므로, 배포 뒤 위 로그 두 줄 중 어느 것이 찍혔는지 확인한다.

### 14.4 로컬에서 실제 모드로 켜기

`services/agent/.env.example`의 변수 이름을 따라 환경변수를 준다(값은 저장소에 넣지 않는다).

```bash
cd services/agent
PIPELINE_MODE=real PIPELINE_ENTRYPOINT=prediction.register:register \
INTERNAL_API_KEY=… OPENAI_API_KEY=… \
RETRIEVAL_SERVICE_BASE_URL=http://localhost:8001 MODEL_SERVER_URL=http://localhost:8002 \
python -m uvicorn job_shell.main:app --port 8000
```

- 켠 뒤 로그에서 `카드 구성(CARD_PLAN)을 등록했습니다`와 `정리 에이전트(SUMMARY)를 등록했습니다`를 함께 확인한다. 둘 중 하나라도 없으면 그 작업은 `501`이다.
- research는 `AI_SERVICE_MODE=http`와 `AI_SERVICE_BASE_URL`로 이 agent를 가리켜야 한다. `stub`이면 agent를 부르지 않고 research가 가짜 결과를 만든다.
- 포트와 실행 명령은 로컬 구성에 맞춘다(위는 예시). 주소가 설정돼 있으면 서버는 켜진다. retrieval이 내려가 있으면 정리 작업은 근거를 펼치지 못해 실패한다.

