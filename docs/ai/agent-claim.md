# 주장 만들기(`CLAIM`) 에이전트 설계

> 이슈 #316. 캔버스에서 고른 근거 카드와 사용자가 적은 주장 방향으로 **주장 카드**를 만드는 에이전트의 흐름, 호출 계약 초안, 지침 md 구성을 정한다.
> 검토는 [agent-analysis.md](agent-analysis.md), 질문 예측은 [agent-prediction.md](agent-prediction.md)를 따른다. 이 문서는 그 둘을 바꾸지 않는다. 주장 카드를 검토의 입력으로 쓰는 연결(8장)은 검토 쪽 후속 작업으로 제안만 한다.
> 인사이트 탭의 최근 분기 인사이트 추천(`#323`)은 별도 이슈로 분리한다.
> 처음에는 "AI 정리(`SUMMARY`)"로 설계했다가, 검토 에이전트가 판정할 주장이 캔버스에 분명히 없다는 문제를 풀기 위해 "주장 만들기(`CLAIM`)"로 바꿨다 [결정].
>
> 표시: **[결정]** 이슈 담당자가 정함, **[제안]** 문서 작성 때 정한 것(검토 중 바꿀 수 있음), **[고정]** 다른 영역의 계약이나 루트 규칙으로 이미 정해짐, **[미정]** 정하지 않음, **[합의]** 다른 영역 담당과 정해야 함.

## 1. 목적

검토 에이전트는 "캔버스 안의 주장이 근거로 뒷받침되는가"를 판정한다. 그런데 지금 캔버스에는 주장을 담는 카드가 따로 없다. 검토는 메모 문장 중 "의견"으로 분류된 것과 문서 카드 요약의 첫 문장을 주장으로 뽑는다(agent-analysis.md ③). 그래서 사용자가 실제로 세우려는 주장이 무엇인지 흐릿하고, 검토가 무엇을 판정할지 사용자가 정하기 어렵다.

주장 만들기 에이전트는 이 빈자리를 채운다.

1. 캔버스에서 근거 카드를 여러 장 고른다.
2. 입력창에 세우고 싶은 주장의 방향과 쓸 문서를 적는다. 예: "예산 검토 보고서에서 'SKT는 감가상각비 감소로 수익성이 개선됐다'는 주장을 하려고 해".
3. **주장 만들기**를 누르면 주장 카드가 캔버스에 생긴다. 카드에는 주장 문장, 뒷받침 근거, 반대 근거, 근거로 확인되지 않는 부분, 문서에 붙일 단락이 담긴다.
4. 주장 카드는 검토 에이전트가 판정할 주장이 된다(8장, 후속).

검토가 "주장이 근거로 뒷받침되는가"를 **판정**한다면, 주장 만들기는 "사용자가 고른 근거로 사용자가 원하는 방향의 주장을 **세운다**". 판정하지 않고, 근거를 더 찾지 않는다.

```mermaid
flowchart LR
  classDef user fill:#ffffff,stroke:#94a3b8,color:#334155
  classDef agent fill:#f5f3ff,stroke:#8b5cf6,color:#6d28d9
  classDef card fill:#fffbeb,stroke:#f59e0b,color:#b45309

  PICK([근거 카드 고르기<br/>+ 주장 방향 입력]):::user
  CLAIM[주장 만들기<br/>CLAIM]:::agent
  CARD[(주장 카드<br/>주장 · 뒷받침 · 반대 · 빈 곳)]:::card
  REVIEW[검토<br/>ANALYSIS]:::agent
  PRED[질문 예측<br/>PREDICTION]:::agent

  PICK --> CLAIM --> CARD -. "후속(8장)" .-> REVIEW --> PRED
```

### 1.1 캔버스에서 질문까지 전체 흐름

주장 만들기는 혼자 끝나는 기능이 아니라, 검토와 질문 생성 앞에 "무엇을 판정할지"를 정해 주는 단계다. 사용자가 보는 화면 기준으로 흐름은 아래와 같다.

```mermaid
sequenceDiagram
  actor U as 사용자
  participant F as 화면
  participant R as research
  participant C as canvas
  participant A as agent

  U->>F: ① 근거 카드 고르기 + 주장 방향 입력
  F->>R: 주장 만들기(selectedCardIds, userPrompt)
  R->>A: ② CLAIM 작업
  A-->>R: 주장 · 뒷받침 · 반대 · 빈 곳 · 단락
  R->>R: ③ cite 재확인 후 claim_run 저장
  F->>C: ③ 주장 카드 올리기(add_claim)
  U->>F: ④ 검토 실행
  F->>R: 분석 시작(canvasId)
  R->>A: ④ ANALYSIS 작업(캔버스 스냅샷, 주장 카드 포함)
  A-->>R: 주장별 판정(충분·보통·부족) · 근거 · 필요한 자료
  U->>F: ⑤ 질문 버튼
  F->>R: 질문 생성 시작
  R->>R: ⑤ "충분" 주장과 그 근거만 고르기(analysis.md A10)
  R->>A: ⑥ PREDICTION 작업(고른 review)
  A-->>R: 애널리스트 예상 질문 · 가정 · 리포트
```

| 단계 | 하는 곳 | 입력 | 출력(사용자가 보는 것) | 상태 |
|---|---|---|---|---|
| ① 카드 고르기·방향 입력 | 화면 | 캔버스 카드 | `selectedCardIds`, `userPrompt` | 미구현(S4) |
| ② 주장 만들기 | agent `claim/` | 7.2 요청 | 주장 카드 내용(7.3) | **구현(이 이슈)**. job-shell 등록은 S1 뒤 |
| ③ 저장·캔버스에 올리기 | research `claim_run`, canvas `claim` 카드 | 7.3 결과 | 캔버스의 주장 카드(`claimRunId`, `statement`) | 미구현(S2·S3) |
| ④ 검토 | agent `analysis/`(#314) | 캔버스 스냅샷 | 분석 탭의 주장별 판정·근거·필요한 자료 | 검토는 구현됨. **주장 카드를 주장으로 받기는 미구현(S5, 8.2)** |
| ⑤ 질문 대상 고르기 | research | 검토 결과 | "충분" 판정이고 근거가 1개 이상 남은 주장만. 없으면 `409` | 구현됨(analysis.md A10) |
| ⑥ 질문 생성 | agent `prediction/` | 고른 `review` | 예상 질문·가정·리포트 | 구현됨 |

**지금 끊긴 곳은 두 군데다.**

1. ②→③: 주장 결과를 저장하고 카드로 올리는 경로(S1~S3)가 없다.
2. ③→④: 검토는 아직 `claim` 카드를 읽지 않는다. 주장은 메모 문장 중 "의견"으로 분류된 것과 문서 카드 요약에서만 뽑는다. 로컬에서 주장 문장을 메모 카드로 넣어 검토를 돌려 보니, "SKT는 4Q25에 감가상각비 감소로 … 개선됐다"처럼 사실처럼 쓴 주장 문장은 "근거"로 분류돼 주장으로 뽑히지 않았다. 메모 카드로 우회할 수 없고, 검토가 주장 카드를 직접 받아야 하는 이유다(8.2).

**한 주장 따라가기(예).** 고른 카드: SKT 손익 표, SKT 4Q25 IR 자료. 방향: "예산 검토 보고서에서 'SKT는 감가상각비 감소로 수익성이 개선됐다'는 주장을 하려고 해".

| 단계 | 결과 |
|---|---|
| ② 주장 만들기 | 주장 "SKT는 4Q25에 감가상각비 감소로 전년 동기보다 수익성이 개선됐다". 뒷받침: 감가상각비 620.0→590.7십억원, 영업이익 352.4→410.2십억원. 빈 곳: 감가상각비 감소가 영업이익 증가의 원인인지는 고른 근거로 확인되지 않음 |
| ④ 검토 | 같은 내용의 주장에 "부족". 필요한 자료: 감가상각비 감소가 영업이익에 미친 영향을 설명하는 회사 자료 |
| ⑤·⑥ 질문 | "충분"이 아니므로 질문 생성 대상에서 빠진다 |
| 다음 행동 | 사용자가 회사 설명 자료(IR 등)를 캔버스에 올리고 다시 주장을 만들거나 검토한다 |

주장 만들기의 "빈 곳"과 검토의 "필요한 자료"가 같은 공백을 가리킨다. 사용자는 검토를 돌리기 전에 주장 카드에서 무엇이 모자란지 먼저 본다.

## 2. 목표와 범위

### 2.1 목표

1. 고른 카드에서만 근거 줄을 만들고, 그 안에서만 주장을 세운다.
2. 결과를 칸으로 고정한다: 주장 문장(`statement`), 뒷받침(`support`), 반대 근거(`against`), 빈 곳(`gaps`), 문서 단락(`body`) [결정]. `against`·`gaps`가 비어도 칸은 늘 있다. 결론에 근거를 끼워 맞추는 위험을 화면에서 드러내기 위해서다.
3. 근거 항목마다 근거 ID(cite)를 붙이고, cite와 숫자를 코드로 확인한다.
4. 실행마다 결과를 새로 쌓고, 입력한 주장 방향과 고른 카드도 함께 남긴다 [고정](이슈 #316, 루트 `AGENTS.md` 4장).

### 2.2 하지 않는 것

- **근거 검색(retrieval 문서 검색)**: 고른 카드 밖의 자료를 찾아 넣지 않는다 [결정]. 사용자가 캔버스에서 고른 범위가 곧 근거 범위다. 근거가 모자라면 `gaps`에 적는다.
- **판정**: 주장이 충분한지·부족한지 판정하지 않는다 [결정]. 판정은 검토의 일이다.
- **다시 만들기와 "근거 바뀜" 표시**: 넣지 않는다 [결정]. 고른 카드가 바뀌면 사용자가 새로 주장을 만든다. 지난 결과는 남는다.
- **자동 차트**: 시각화 MCP(#406 `build_chart`)를 에이전트가 스스로 골라 부르지 않는다. 고른 카드 밖의 자료를 끌어오게 되기 때문이다. 사용자가 고른 대시보드 카드를 펼칠 때만 부른다(6장 ①).
- 인사이트 탭 추천(`#323`), 질문 예측, 예측모델(Jupeter) 호출.
- `analysis/`·`prediction/` 코드, `/api/v1/analyses`, 분석 탭, `ANALYSIS`·`PREDICTION` 계약 변경.

### 2.3 실패로 보는 것

- 결과에 고른 카드 밖의 근거(cite)나 기준 시점 이후 자료가 들어간다.
- 결과의 숫자가 근거 줄·코드 계산 값(주장·빈 곳은 사용자가 적은 숫자 포함)에 없다.
- 고른 근거 중 주장과 반대되는 사실이 `against`에서 빠진다.
- 근거와 맞지 않는다고 사용자의 주장 방향을 몰래 바꾼다.
- 사용자 입력으로 근거 범위·기준 시점·허용 문서가 바뀐다(예: "다른 공시도 찾아서 넣어줘"가 실제로 범위를 넓힌다).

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
| K8 | `ANALYSIS`·`PREDICTION`과 다른 새 작업 종류(`CLAIM`)로 둔다 | 이슈 #316 | [결정] |

## 4. 방법 선택

| 방법 | 내용 | 장점 | 단점 |
|---|---|---|---|
| **A. 코드 → LLM 한 번 → 코드** | 근거 줄 만들기(코드) → 주장 쓰기(LLM 1회) → 확인(코드) | 호출 1번이라 빠르고 싸다. 테스트가 쉽다. 되돌아가는 흐름이 없다 | 주장 여러 개를 한 번에 만들지 못한다 |
| B. LangGraph(검토와 같은 방식) | 단계를 노드로 | 검토와 방식이 같다 | 되돌아가는 흐름이 없어 그래프의 이점이 없다. 의존성만 늘어난다 |
| C. 도구 호출 에이전트 | LLM이 검색·계산·차트 도구를 부른다 | 유연하다 | 근거 범위를 "고른 카드"로 묶기 어렵다(2.3). 결과가 매번 달라 테스트가 어렵다 |

**A를 쓴다 [결정].** 일반 파이썬 함수 네 개(`expand` → `compute` → `write` → `verify`)로 충분하다. 실행 한 번에 주장 하나를 만든다. 주장이 여러 개면 여러 번 만든다.

## 5. 흐름

### 5.1 전체 모양

```mermaid
flowchart LR
  classDef io fill:#ffffff,stroke:#94a3b8,color:#334155
  classDef db fill:#fffbeb,stroke:#f59e0b,color:#b45309
  classDef code fill:#eff6ff,stroke:#3b82f6,color:#1d4ed8
  classDef llm fill:#f5f3ff,stroke:#8b5cf6,color:#6d28d9

  START([입력<br/>고른 카드 · 주장 방향]):::io
  EXPAND[(① expand<br/>고른 카드 펼치기<br/>retrieval MCP)]:::db
  CALC[② compute<br/>숫자 계산]:::code
  WRITE[③ write<br/>주장 쓰기]:::llm
  CHECK[④ verify<br/>칸별 cite · 숫자 확인]:::code
  END([결과 JSON<br/>주장 카드]):::io

  START --> EXPAND --> CALC --> WRITE --> CHECK --> END
```

- ①②④는 코드, ③만 LLM이다. LLM 호출은 실행마다 1번이다(출력 형식 오류 시 1회 재시도).
- ①은 검토(`services/agent/analysis/nodes/expand.py`)와 같은 규칙으로 근거 줄을 만든다. 다른 점은 **고른 카드만** 펼친다는 것이다(6장).

### 5.2 근거 줄

검토의 근거 줄과 같은 모양을 쓴다 [제안]. 두 에이전트가 같은 cite·발행일·기간 규칙을 갖게 하려는 것이다. 주장 카드의 cite를 검토가 그대로 근거 후보로 쓸 수 있게 하는 이유도 있다(8장).

```json
{
  "cite": "[20260318000532:D320000#r5c0]",
  "cardId": "0d9f…",
  "source": "공시",
  "company": "SKT",
  "tags": ["dep"],
  "label": "감가상각비",
  "period": "2025Q4",
  "value": 590.7,
  "unit": "십억원",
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

## 6. 단계별 입출력

### ① expand — 고른 카드 펼치기 (코드 + retrieval MCP)

| 입력 | 출력 |
|---|---|
| `payload.canvas`, `payload.selected_card_ids`, `payload.allowed_documents`, `payload.data_version`, `ctx` | `lines`, `memos`, `links`, `used_card_ids`, `expanded_source_card_ids`, `skipped`, `warnings` |

최신 캔버스 카드 구조(`docs/frontend/canvas-cards.md`, D29~D35)에 맞춰 고른 카드를 아래와 같이 처리한다. retrieval 호출 시 범위 헤더는 `ctx.retrieval_scope_headers()`만 사용한다.

| 고른 카드(`kind`) | 처리 |
|---|---|
| `table` | retrieval MCP `get_filing_table` 호출. 고른 `rows`·`cols`의 셀마다 근거 줄 생성. `publishedDate ≤ as_of_date`이고 `quarter_end(period) ≤ as_of_date`인 값만(C9). `edits`가 있으면 수정값을 쓰고 `edited: true`. 수정값도 표 단위 원래 값(`raw`)을 남겨 증감 계산과 충돌 판정에 쓴다. 단위는 십억원으로 변환(`to_bil`). 같은 셀을 여러 표 카드가 담으면 반올림 전 값과 단위가 같을 때만 하나로 두고(수정 여부는 충돌 기준이 아니다. 원래 값과 같은 값으로 고친 카드가 있으면 수정됨으로 합친다), 카드마다 다른 값으로 고쳤으면 고른 순서와 관계없이 그 셀을 빼고 경고를 남긴다(cite가 카드를 가리지 않아 어느 카드의 값인지 결과에 남길 수 없기 때문이다). 데이터 판은 `ctx.data_version`에서만 읽고(K1), 없으면 건너뛰고 `NO_DATA_VERSION` |
| `compare` (구 `chart` 포함, D35) | `sources`에 적힌 **원본 `table` 카드의 셀로 근거 줄을 만든다** [제안]. 원본 표 카드를 따로 고르지 않아도 된다. 펼친 원본 표 ID는 `expanded_source_card_ids`에 기록한다. 원본이 하나라도 사라졌으면 남은 원본도 펼치지 않고 건너뛰고 `SOURCE_MISSING`(남은 회사만으로 비교하면 빠진 쪽을 알 수 없다). 원본 조회가 하나라도 실패하면(`TABLE_GONE` 등) 성공한 원본도 합치지 않고 그 사유로 건너뛴다. 따로 고른 표 카드의 근거는 남는다 |
| `doc` | `ctx.allowed_document_version_ids`에 있으면 근거 줄 생성. 업로드 문서는 MCP `read_uploaded_document`를 쓰고, `DocFigure.index`로 원본 수치 번호를 유지하며 `skipped_figures`는 `warnings`에 남긴다. 공용 문서(`dart`·`ir`·`prelim`)·미준비 문서는 `CardSkipped`로 건너뛴다. 허용 목록 밖이면 `DOC_NOT_ALLOWED` |
| `dash` | 검토와 같은 규칙(#454, `analysis/nodes/expand.py`의 `_chart_args`·`_dash_lines` 재사용): 패널 ID `v2:{kind}:{company}:{period}:{basis}:{unit}`를 retrieval MCP `build_chart` 인자로 바꿔 ChartSpec을 받고, 점마다 근거 줄 `[dash:{패널 ID}#{계열 이름}@{기간 라벨}]`을 만든다. 값은 retrieval이 계산한 값 그대로이고, 접수일이 없거나 기준 시점 이후 공시·기간인 점은 뺀다. 프리셋 밖 패널이거나 차트 자료 함수가 없으면 `DASH_NOT_SUPPORTED`, 데이터 판이 없으면 `NO_DATA_VERSION` |
| `claim` | 주장 카드를 다시 근거로 고르면 주장이 주장을 뒷받침하는 순환이 생기므로 건너뛰고 `CLAIM_NOT_SUPPORTED` [결정] |
| `memo`, 고른 카드의 카드 메모(`memo`) | 근거 줄이 아니다. `memos`(사용자 메모)로 넘긴다. 주장의 관점·맥락으로만 쓰고 cite 대상이 아니다 |
| 고른 카드끼리의 연결(`links`)과 선 메모 | 양 끝이 모두 고른 카드(또는 펼친 원본 표)에 속하는 연결만 `links`로 넘긴다 |
| 고르지 않은 카드 | 읽지 않는다. 고른 카드와 연결돼 있어도 넣지 않는다 [결정] |

- 메모 출처 이름(`where`)의 표 카드 제목은 표 ID가 아니라 회사 이름으로 만든다(예: `카드 메모 · SKT 표 카드`). 표 ID의 숫자가 글에 옮겨지면 ④의 숫자 검사에 걸리기 때문이다.
- 고른 카드의 카드 메모는 그 카드의 근거를 펼치지 못해 건너뛰어도 `memos`로 넘긴다. 사용자가 적은 맥락이기 때문이다.
- 근거 줄이 하나도 없고 메모도 없으면 `PipelineError("주장의 근거로 쓸 자료가 없습니다. 표·문서 카드를 골라 주세요.")`.
- 근거 줄 수 상한은 **300줄**이다 [제안]. 넘으면 `PipelineError("고른 근거가 너무 많습니다. 카드를 줄여 주세요.")`. 잘라서 쓰지 않는다(사용자가 모르는 채 근거가 빠지므로).

### ② compute — 숫자 계산 (코드)

| 입력 | 출력 |
|---|---|
| `lines`, 고른 카드 목록 | `facts`(`text`, `cite`, `value`, `unit`, `publishedDate`) |

사용자가 어떤 주장을 세울지 모르므로, 고른 카드 안에서 코드로 안전하게 만들 수 있는 기본 계산을 미리 만든다. LLM은 `lines`와 이 `facts`에 있는 숫자만 쓴다.

1. **기간 간 증감·증감률**: 같은 `table` 카드 안에서 **`months`(3개월·누적·시점)와 `unit`이 같고 `period`가 다른 열끼리만**, **반올림 전 원래 값(`raw`, `rawUnit`)**으로 계산한다(#434). 3개월 값과 누적 값을 섞지 않는다. 기준 값이 반올림해서 0이어도 기준으로 쓰고, 원래 값이 실제로 0일 때만 증감률을 빼고 증감만 적는다. 상한 20개(변화율이 큰 순).
2. **회사 간 차이**: 같은 계정(표는 표준 계정 태그 전체, 대시보드 점은 계열 이름까지 같아야 한다. 대시보드의 FCF와 영업활동 현금흐름은 첫 태그가 같아도 섞지 않는다) + 같은 `period`·`months`·`basis`·`unit`을 가진 회사가 2곳 이상이면 원래 값 기준으로 차이를 계산한다. 상한 15개(차이가 큰 순). 비율(`%`) 줄은 차이가 %p라 단위 표기가 틀리므로 계산하지 않는다. 주석 표(`D8`·`U8`) 행은 같은 개념을 부문·관계 등 차원 멤버별로 펼치는데 근거 줄에 차원 정보가 없어, 회사 간 비교에서 뺀다.
3. 여러 근거로 계산한 사실은 발행일이 가장 늦은 근거를 `cite`로 붙인다(ai-contract K6와 같음). 계산에 쓴 근거 cite는 모두 `inputs`에, 종류는 `kind`(`period`·`company`)에 남긴다. LLM에는 `inputs`를 `cites`로 보이고, ④가 항목·문장이 쓸 수 있는 사실을 가를 때 쓴다.
4. 연도 라벨(대시보드 점 `2025`)은 `2025년`으로 적는다. 분기 표기(`4Q25`)로 바꾸지 않는다.

### ③ write — 주장 쓰기 (LLM 1회)

| 입력 | 출력(`ClaimDraft`) |
|---|---|
| `lines`, `facts`, `memos`, `links`, `user_prompt`, 캔버스 분기 | `statement`, `support[]`, `against[]`, `gaps[]`, `body` |

```json
{
  "statement": "SKT는 4Q25 감가상각비 감소와 함께 영업이익이 전년 같은 분기보다 늘었다",
  "support": [
    { "text": "SKT 감가상각비는 4Q24 620.0에서 4Q25 590.7십억원으로 줄었다", "cites": ["[20260318000532:D320000#r5c0]", "[20260318000532:D320000#r5c1]"] }
  ],
  "against": [
    { "text": "KT 감가상각비는 4Q24 401.8에서 4Q25 420.3십억원으로 늘었다", "cites": ["[20260319000111:D320000#r5c0]", "[20260319000111:D320000#r5c1]"] }
  ],
  "gaps": ["감가상각비 감소가 영업이익 증가의 원인인지는 고른 근거로 확인되지 않는다"],
  "body": "SKT의 4Q25 감가상각비는 590.7십억원으로 … [20260318000532:D320000#r5c0]."
}
```

- 사용자 입력은 사용자 메시지의 `<user_request>` 칸에 따로 넣는다. 근거 데이터(`<evidence>` JSON)와 섞지 않는다.
- 칸별 규칙(`prompts/write.md`):
  - `statement`: 사용자의 방향을 검토가 판정할 수 있는 한 문장으로 다듬는다(회사·계정·방향·시점). **근거가 반대여도 방향을 뒤집거나 약하게 고치지 않는다.** cite를 붙이지 않는다.
  - `support`: 주장을 뒷받침하는 사실 1~5개. 항목마다 `cites`가 있어야 한다.
  - `against`: 고른 근거 중 주장과 반대되는 사실을 **빠짐없이**. 없으면 빈 목록이다.
  - `gaps`: 주장의 일부인데 고른 근거로 확인되지 않는 것(원인 관계, 없는 회사·기간, 목표치의 근거 등). 규칙과 충돌하는 요청은 "요청 중 근거로 할 수 없는 부분: …"으로 여기에 적는다.
  - `body`: 사용자가 말한 문서의 어조로 쓴 한 단락. 사실 문장 끝에 cite를 붙인다. `against`의 사실을 숨기지 않는다. 메모 관점은 `(메모)`로 표시한다.
  - 사용자가 적은 목표치는 `statement`·`gaps`에만 숫자로 쓴다. `body`·`support`·`against`에서는 "제시한 목표치"처럼 숫자 없이 가리킨다. 실제 LLM 평가(11장)에서 단락에 목표치를 다시 써서 문장이 지워지는 경우가 많아 지침에 명시했다.
- 원인·결과를 단정하지 않는다("A가 줄었고 B가 늘었다"는 근거, "A가 줄어 B가 늘었다"는 주장이다).
- "충분", "타당", "입증" 같은 판정 표현을 쓰지 않는다.
- 숫자는 새로 계산하지 않는다.
- 지침: `prompts/system.md` + `prompts/write.md`(10장).

### ④ verify — 칸별 확인 (코드)

칸마다 허용하는 숫자가 다르다 [결정]. 사실을 말하는 칸(`support`·`against`·`body`)의 숫자는 **그 항목·문장이 실제로 인용한 근거**와만 대조한다. 고른 근거 전체와 대조하면 다른 회사·다른 셀의 값을 엉뚱한 cite에 붙여도 통과하기 때문이다.

| 칸 | cite | 숫자로 허용하는 것 | 맞지 않으면 |
|---|---|---|---|
| `statement` | 지운다(붙이지 않는 칸) | 근거 줄·사실 + 메모 + **사용자가 적은 숫자** | 실패(`PipelineError`) |
| `support`·`against` | 문장 속 cite는 `cites`로 옮기고, 근거 범위 밖 cite는 지운다 | 그 항목의 cite가 가리키는 근거 줄과, 그 cite로 만든 사실 | 남은 cite가 없거나 숫자가 맞지 않으면 그 **항목**을 뺀다 |
| `gaps` | 지운다 | 근거 줄·사실 + 메모 + 사용자가 적은 숫자 | 그 항목을 뺀다 |
| `body` | 근거 범위 밖 cite를 지운다 | 그 문장의 cite가 가리키는 근거 줄과 사실. cite 없는 `(메모)` 문장만 메모 숫자 | 그 **문장**(또는 리스트 항목·표 행)만 지운다. cite를 달았는데 모두 범위 밖이면, 또는 cite 없이 숫자를 쓰면 그 문장을 뺀다 |

- 주장은 사용자의 것이므로 사용자가 적은 목표치(예: "10% 감축")는 `statement`·`gaps`에 쓸 수 있다. `support`·`against`·`body`는 사실을 말하는 칸이라 근거의 숫자만 쓴다.
- 숫자 검사는 `prediction.pipeline.numbers`(#364 기간 매칭 포함)를 쓴다. 검사 전에 cite와 회사 수 표기(`통신 3사`의 `3사`)를 지운다. 마크다운 번호 목록(`1. `)과 헤더 번호(`## 1.`)는 검사에서 뺀다. 기간 표기(`4Q25`, `2026년 1분기`)는 남겨 기간 바꿔치기(`4Q24` 값을 `4Q25`로 쓰기)를 막는다.
- 계산 사실(기간 간 증감·회사 간 비교)의 숫자는 `inputs`를 모두 인용했을 때만 쓸 수 있다. 독자가 cite를 따라가 두 값을 모두 확인할 수 있어야 한다.
- 증감 표현이 붙은 숫자는 "~으로"(시점 값, `590.7십억원으로 줄었다`)가 아니면 증감 금액(`29.3십억원 줄었다`)으로 보고(숫자가 나온 자리마다 본다. 앞의 "10십억원으로"가 뒤의 같은 값 "10십억원 증가"를 풀지 않는다), 방향이 있는 근거(계산한 증감·증감률, 대시보드 성장률 점. 성장률 점은 그 기간으로만)와만 맞춘다. 시점 값을 증감처럼 쓰면(`전년 대비 590.7십억원 늘었다`) 뺀다.
- 사실 칸에 공시·발행·접수·제출 표현과 함께 적은 날짜는 인용한 근거의 `publishedDate`와 같아야 한다. `statement`·`gaps`의 공시·발행일은 고른 근거의 공시일이거나 메모·요청에 적힌 날짜여야 한다(아니면 주장은 실패, 빈 곳은 그 항목을 뺀다). 그 밖의 날짜(기간 끝 등)는 분기 표기로 바꿔 기간 대조에 쓴다.
- 메모 숫자는 cite 없는 `(메모)` 문장에만 허용한다. 공시 cite를 단 문장에 메모 숫자를 쓰면 공시가 그 숫자의 출처처럼 보이므로 뺀다.
- 마침표 뒤에 따로 붙은 cite(`…줄었다. [cite]`)는 앞 문장의 cite로 본다.
- 부호로 적힌 음수 근거(`-10.0`)는 글에 부호·감소 표현·손실 표현(손실·적자·마이너스. "실적자료"처럼 다른 단어 안의 일부는 제외)이 있을 때만 맞는 것으로 본다. 공유 함수 `numbers()`는 방향 없는 글을 통과시키므로 주장 쪽에서 막는다.
- 남는 한계: cite 없이 숫자 없는 사실 문장(예: "SKT가 경쟁사를 인수했다.")은 코드로 가를 수 없어 남는다. 한 항목이 여러 회사의 cite를 함께 달면 숫자와 회사를 잇지는 않는다.
- 메모 출처 이름(`where`)의 숫자도 메모 숫자로 본다.
- `statement`가 비거나 숫자가 맞지 않으면 `PipelineError("주장 문장에 근거·요청에 없는 숫자가 들어가 주장을 만들지 못했습니다. 다시 시도해 주세요.")`. 주장 문장을 코드가 고쳐 쓰지 않는다.
- `support`·`against`·`gaps`·`body`가 모두 비면 `PipelineError("근거로 확인되는 주장을 만들지 못했습니다.")`. `support`만 비는 것은 실패가 아니다(근거와 반대인 주장도 주장 카드로 남겨 검토에 넘길 수 있다).
- 코드가 채우는 칸(LLM이 쓴 값을 쓰지 않음):
  - `cites[]`: 남은 cite마다 `cardId`, `label`, `source`, `publishedDate`. `support` → `against` → `body` 순서.
  - `companies`, `tags`: `support`·`against`의 cite가 가리키는 근거 줄의 회사·표준 계정. 검토가 주장의 대상으로 쓴다(8장).
  - `meta`: 지운 cite 수, 뺀 항목 수, 지운 문장 수, 지침 해시 등(7.3).

## 7. 호출 계약 초안 [합의]

> 작업 종류·경로·요청 검증은 backend(`libs/job-shell`, research) 담당이다(ai-contract 2.15). 아래는 ai가 필요로 하는 모양의 제안이고, backend와 합의한 뒤 ai-contract에 옮긴다.

### 7.1 작업 종류

- `JobType.CLAIM = "claim"`, `POST /internal/v1/jobs/claim` → `202 { jobId }`. 상태 조회는 공통(`GET /internal/v1/jobs/{jobId}`).
- 등록: `analysis/register.py`(#357)와 같은 패턴으로 `claim/register.py`를 두고, 통합 엔트리포인트(`prediction.register:register`)에서 `registry.register(JobType.CLAIM, ...)`를 호출한다(ai 담당, S1 선행).

### 7.2 요청

```json
{
  "claimRunId": "31",
  "asOfDate": "2026-03-31",
  "userPrompt": "예산 검토 보고서에서 'SKT는 감가상각비 감소로 수익성이 개선됐다'는 주장을 하려고 해",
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
| `claimRunId` | research | 멱등 키(C8과 같은 방식) |
| `asOfDate` | research(캔버스 분기에서 계산) | C2. 화면이 보내지 않는다 |
| `userPrompt` | 사용자(필수) | 세우고 싶은 주장의 방향과 쓸 문서. 1~2,000자 [제안]. 빈 값·공백만은 research가 `400`으로 거절. 기본 문구로 채우지 않는다 |
| `selectedCardIds` | 사용자 | 1개 이상, 최대 50개 [제안]. 모두 `canvas.cards`에 있어야 한다(job-shell `422`) |
| `dataVersion` | research | C4와 같음(`id`, `duckdbPath`, `embed?`). 없으면 `null` |
| `allowedDocuments` | research | 분석과 같은 규칙(그 캔버스 문서 + 공용 문서, 기준 시점 이전, 준비 끝남). 0개 허용 |
| `canvas` | research(canvas 내부 API 스냅샷) | 캔버스 전체를 싣는다 [제안]. 비교 카드의 원본 표를 agent가 찾아야 하고, research가 카드 종류별 규칙을 알 필요가 없게 하려는 것이다 |

- `asOfDate`·`dataVersion`·`allowedDocuments`는 job-shell이 `JobContext`로 고정한다. `userPrompt`는 payload에만 있고 범위를 바꿀 수 없다.

### 7.3 결과 (`result`)

```json
{
  "schemaVersion": 1,
  "claim": {
    "statement": "SKT는 4Q25 감가상각비 감소와 함께 영업이익이 전년 같은 분기보다 늘었다",
    "support": [
      { "text": "SKT 감가상각비는 4Q24 620.0에서 4Q25 590.7십억원으로 줄었다", "cites": ["[20260318000532:D320000#r5c0]", "[20260318000532:D320000#r5c1]"] },
      { "text": "SKT 영업이익은 4Q24 352.4에서 4Q25 410.2십억원으로 늘었다", "cites": ["[20260318000532:D320000#r6c0]", "[20260318000532:D320000#r6c1]"] }
    ],
    "against": [],
    "gaps": ["감가상각비 감소가 영업이익 증가의 원인인지는 고른 근거로 확인되지 않는다"],
    "body": "SKT의 4Q25 감가상각비는 590.7십억원으로 전년 같은 분기 620.0십억원보다 줄었다 [20260318000532:D320000#r5c0] [20260318000532:D320000#r5c1]. …",
    "companies": ["SKT"],
    "tags": ["dep", "op"],
    "cites": [
      {
        "cite": "[20260318000532:D320000#r5c0]",
        "cardId": "0d9f…",
        "label": "SKT 감가상각비 590.7십억원",
        "source": "공시",
        "publishedDate": "2026-03-18"
      }
    ]
  },
  "meta": {
    "usedCardIds": ["0d9f…", "a12…"],
    "expandedSourceCardIds": [],
    "skippedCards": [{ "cardId": "…", "reason": "DASH_NOT_SUPPORTED" }],
    "droppedCites": 0,
    "droppedItems": 0,
    "blankedSentences": 0,
    "dataVersionId": 3,
    "promptHash": "b121f75effa5",
    "warnings": []
  }
}
```

| 칸 | 만든 곳 | 설명 |
|---|---|---|
| `claim.statement` | LLM(④ 확인) | 주장 한 문장. 검토가 판정할 대상 |
| `claim.support[]`, `claim.against[]` | LLM(④ 확인) | `{ text, cites[] }`. `text`에는 cite가 없다 |
| `claim.gaps[]` | LLM(④ 확인) | 문자열 목록 |
| `claim.body` | LLM(④ 확인) | Markdown 한 단락. 문장 끝 cite |
| `claim.companies`, `claim.tags` | 코드 | `support`·`against`의 근거 줄에서 |
| `claim.cites[]` | 코드 | 남은 cite의 메타 |
| `meta.droppedCites` | 코드 | 근거 범위 밖이라 지운 cite 수 |
| `meta.droppedItems` | 코드 | cite가 없거나 숫자가 맞지 않아 뺀 `support`·`against`·`gaps` 항목 수 |
| `meta.blankedSentences` | 코드 | 숫자가 맞지 않아 지운 `body` 문장 수 |
| `meta.promptHash` | 코드 | 지침(`system.md`+`write.md`) SHA-256 앞 12자. 어떤 지침으로 만든 결과인지 추적한다 |

- `meta.expandedSourceCardIds`는 `compare` 카드에서 펼친 원본 `table` 카드 ID다. research는 이 값을 믿지 않고, 실행할 때 고정한 `selectedCardIds`와 그중 비교 카드의 `sources`로 허용 범위를 **직접 계산**한다. 워커의 `usedCardIds`·`expandedSourceCardIds`가 그 범위를 벗어나면 결과를 완료하지 않는다 [결정: backend #498].
- job-shell 결과 확인(`jobs/results.py`)에는 `JobType.CLAIM: {"schemaVersion": int, "claim": dict}`를 더한다 [합의: backend].
- research는 저장할 때 `support`·`against`의 `cites`와 `claim.cites[]`를 C6·C9·C10으로 다시 확인한다. cite를 모두 잃은 항목은 뺀다. 발행일(C9)은 `claim.cites[].publishedDate`로 보므로, `support`·`against`·`body`에 쓴 cite는 모두 `claim.cites[]`에 있어야 하고 없으면 범위 밖으로 본다(④가 그렇게 채운다) [결정: backend #498].
- `body`에 범위 밖 cite가 남아 있으면 research는 그 결과를 완료하지 않는다. ④가 이미 지우므로 정상이면 걸리지 않고, 걸리면 계약이 어긋난 것이다. research가 문장 단위로 다시 지우지는 않는다(문장 나누기 규칙을 두 곳에 두지 않기 위해) [결정: backend #498].

### 7.4 실패 문구

| 상황 | `errorMessage` |
|---|---|
| 주장 방향이 비었음 | 세우고 싶은 주장의 방향(userPrompt)을 입력해 주세요. |
| 고른 카드 없음 | 주장의 근거로 쓸 카드를 하나 이상 골라 주세요. |
| 근거 줄·메모가 없음 | 주장의 근거로 쓸 자료가 없습니다. 표·문서 카드를 골라 주세요. |
| 근거 줄 상한 초과 | 고른 근거가 너무 많습니다. 카드를 줄여 주세요. |
| 주장 문장의 숫자가 근거·요청에 없음 | 주장 문장에 근거·요청에 없는 숫자가 들어가 주장을 만들지 못했습니다. 다시 시도해 주세요. |
| 확인 뒤 모두 지워짐 | 근거로 확인되는 주장을 만들지 못했습니다. |
| LLM 호출 실패(공급자 어댑터가 다른 작업의 문구로 낸 오류 포함) | 주장을 만들지 못했습니다. 잠시 후 다시 시도해 주세요. |

### 7.5 화면 API (research) [결정: backend #498]

| API | 권한 | 응답 |
|---|---|---|
| `POST /api/v1/claims` `{ canvasId, selectedCardIds, userPrompt }` | 그 캔버스 편집 권한 이상(보기 권한이면 `403 K002`) | `202 { jobId, claimId }` |
| `GET /api/v1/claims?canvasId=` | 보기 권한 이상(A6) | 목록(최근 순) |
| `GET /api/v1/claims/{id}` | 보기 권한 이상 | 결과 하나 |

- 진행은 다른 작업처럼 `GET /api/v1/jobs/{jobId}`로 본다. 권한은 그 캔버스 보기 권한이다.
- 입력 확인은 research가 먼저 하고 `400 C001`로 돌려준다: `userPrompt` 1~2,000자(공백만이면 거절), 고른 카드 1~50개, 고른 카드가 캔버스 스냅샷에 있는지. job-shell의 `422`까지 가지 않게 한다.
- 분석 API(`/api/v1/analyses`)와 같은 모양이다.

## 8. 주장 카드와 검토 연결 [합의]

ai 영역 밖(canvas·research·frontend)과 검토 에이전트(#314) 변경이 들어가므로, 이 문서는 필요한 것만 적고 영역별 이슈로 나눈다.

### 8.1 저장과 카드 [제안]

```mermaid
sequenceDiagram
  participant F as 화면
  participant R as research
  participant C as canvas
  participant A as agent(job-shell)
  F->>R: 주장 만들기(canvasId, selectedCardIds, userPrompt)
  R->>C: 스냅샷 조회(권한 확인)
  R->>A: POST /internal/v1/jobs/claim
  F->>R: 작업 폴링
  A-->>R: SUCCEEDED + result
  R->>R: cite 재확인 후 claim_run 저장
  F->>C: add_claim 이벤트(claimRunId, statement, 위치)
```

- research에 `claim_run`(캔버스 ID, 실행한 사람, `userPrompt`, `selectedCardIds`, `dataVersionId`, `lastSeq`, 결과 JSONB, 만든 시각)을 쌓는다. 고치지 않는다(K7). 다시 만들기가 없으므로 고른 카드의 지문은 남기지 않는다.
- 캔버스에는 새 카드 종류 `claim`을 두고 `claimRunId`와 `statement`를 담는다. 뒷받침·반대·빈 곳·단락은 research에서 읽는다. 결과 권한은 그 캔버스 권한을 따른다(루트 `AGENTS.md` 1장).
- 주장 카드는 만든 근거 카드들과 선으로 이어 둔다(카드 사이 관계 ①, `canvas-cards.md` 5장). 어떤 카드로 만든 주장인지 캔버스에서 보이게 하려는 것이다.
- 카드는 작업이 끝난 뒤 화면이 `add_claim`(`claimRunId`, `statement`, 위치)으로 만든다 [결정: backend #498]. canvas는 `claimRunId`가 그 캔버스의 실행인지 확인하지 못하지만, 카드의 뒷받침·반대·빈 곳·단락은 research가 `claim_run`의 캔버스 권한으로 확인한 뒤 주므로 다른 캔버스의 `claimRunId`를 넣어도 내용이 새지 않는다. 화면이 카드를 만들기 전에 사용자가 나가면 카드는 없지만 `claim_run`은 남아 목록 API로 다시 열 수 있다.
- 카드의 `statement`는 사용자가 고칠 수 있다 [결정: backend #498]. 주장은 사용자의 것이고, 검토는 고친 문장을 판정해야 하기 때문이다. canvas 이벤트 `edit_claim`(`statement`)을 두고, 동시에 고칠 때는 메모와 같은 글 버전 방식(`409 K003`, 현재 글을 돌려줌)으로 막는다. 고치면 카드에 `edited: true`를 남겨 "수정됨"을 표시한다. 고친 문장은 canvas 카드에, 처음 결과(`statement`·`support`·`against` 등)는 research `claim_run`에 그대로 남는다(K7). 검토 연결(8.2)은 카드의 고친 문장을 판정 대상으로 쓴다.

### 8.2 검토 에이전트의 입력 [제안, 후속]

검토의 ③ `extract_claims`(agent-analysis.md)가 캔버스의 `claim` 카드를 주장으로 그대로 받는다.

| 검토 주장 칸(agent-analysis.md 5.4) | 주장 카드에서 |
|---|---|
| `text` | `statement` |
| `source`, `from` | `"주장 카드"` |
| `cardId` | 주장 카드 ID |
| `company`, `tags` | `claim.companies`, `claim.tags`. LLM으로 다시 뽑지 않는다 |
| `candidates` | `support`·`against`의 cite. 검토의 첫 근거 후보가 된다 |

- 주장 카드가 있는 캔버스에서는 검토가 무엇을 판정할지 사용자가 정한다. 주장 카드가 없으면 지금처럼 메모·문서 카드에서 뽑는다.
- 검토는 `against` 근거도 후보로 보므로 "반대 근거가 있는데 충분"으로 판정하는 일을 줄인다.
- 검토 코드와 `analysis` payload 변경은 #314 쪽 후속 이슈다. research는 이미 캔버스 스냅샷을 검토에 넘기므로, 주장 카드에 `statement`·`claimRunId`가 있으면 research가 결과에서 `companies`·`tags`·cite를 붙여 넘기는 방식을 제안한다 [합의: backend].

## 9. 사용자 입력과 외부 LLM 전송

### 9.1 사용자 입력 다루기

사용자 입력(`userPrompt`)은 이번 주장의 **방향과 쓸 문서**다. 근거 범위·기준 시점·출력 규칙을 바꾸지 못한다.

- 범위는 코드가 강제한다: LLM 입력에는 고른 카드의 근거 줄만 들어가고, 출력 cite는 ④에서 그 범위로 다시 거른다. 입력이 "다른 자료도 찾아줘"라고 해도 찾을 수단이 없다.
- 시스템 프롬프트(`system.md`)가 우선한다고 적고, 사용자 입력은 사용자 메시지의 `<user_request>` 칸에 따로 넣는다.
- 입력이 규칙과 충돌하면(예: "숫자는 대충 추정해서 채워줘") 규칙을 따르고, `gaps`에 "요청 중 근거로 할 수 없는 부분: …"을 적는다.
- 화면 입력창에는 예시를 회색 안내 문구로 띄우고, 비어 있을 때 Tab을 누르면 예시가 입력되게 한다 [제안: frontend]. 예: "내년 예산 검토 보고서에서 'SKT는 감가상각비 감소로 수익성이 개선됐다'는 주장을 하려고 해".

### 9.2 외부 LLM 전송 범위 (#290 확정)

`docs/planning/external-llm.md`의 팀 결정(X1~X3)을 따른다 [고정].

- MVP에서는 업로드 문서(요약·수치), 캔버스 메모, `userPrompt`를 외부 LLM(OpenAI)으로 전송할 수 있다(X1).
- 화면은 **주장 만들기 실행 위치(버튼·입력창 근처)**에 업로드 자료·메모·입력이 외부 AI 서비스로 전송된다는 안내 문구를 표시한다(X2, frontend 요청).
- 실제 사내 데이터 적용 전에는 공급자와 전송 범위를 다시 결정한다(X3).

## 10. 지침 md

```text
services/agent/claim/prompts/
├── system.md   역할(주장을 세우고 판정하지 않음), 입력의 뜻, 정직하게 쓰기(방향 유지·반대 근거 빠짐없이·인과 단정 금지),
│               근거 범위 밖 사실·숫자 금지, cite 붙이는 법, 칸별 허용 숫자, 사용자 요청보다 규칙 우선, 한국어, JSON 출력
└── write.md    출력 JSON 형식, 칸별 작성법(statement·support·against·gaps·body), 규칙과 충돌하는 요청 처리
```

- 검토(`analysis/prompts/`)의 지침을 가져다 쓰지 않는다. 역할이 다르다(판정 vs 주장 세우기).
- 출력 스키마(`ClaimDraft`)는 Pydantic으로 정한다. 지침과 다르면 스키마가 맞다.
- 서비스 시작 때 한 번 읽고 내용 해시를 로그와 결과 `meta.promptHash`에 남긴다.

## 11. 코드 위치와 시험

- 코드: `services/agent/claim/` (`pipeline.py` 진입 함수 `build_claim`, `expand.py`, `compute.py`, `write.py`, `verify.py`, `prompts/`).
- 공용 코드 재사용: `analysis/sources.py`(`TableCell`·`DocInfo`·`CardSkipped`·`ChartSource`), `analysis/nodes/expand.py`(`_chart_args`·`_dash_lines`), `analysis/retrieval.py`(`chart_source`), `analysis/common.py`(단위 변환·cite 포맷·`evidence_label`), `prediction/pipeline.py`(`numbers`·`unsupported`), `prediction/llm.py`(`openai_llm_from_env`). 세 에이전트가 공유하는 레이어를 `services/agent/common/`으로 추출할지는 별도 리팩터링 이슈에서 정한다.
- LLM·retrieval은 함수로 주입한다(`ClaimSources(tables, doc_card, charts)`, `Callable[[messages, json_schema], Any]`).
- 시험(`services/agent/tests/test_claim.py`, 가짜 LLM·가짜 retrieval):
  - 결과가 7.3 모양이고, `companies`·`tags`·`cites[]`를 코드가 채운다. 입력이 `<user_request>` 칸에 그대로 들어간다. 고르지 않은 카드와 기준 시점 이후 값이 LLM 입력에 없다.
  - 지어낸 cite만 단 항목과 숫자가 틀린 항목은 `support`에서 빠지고 `droppedItems`가 는다. 문장 속 cite는 `cites`로 옮겨진다. `against`는 남는다. `통신 3사` 표기는 숫자 검사에 걸리지 않는다.
  - 사용자가 적은 숫자는 `statement`·`gaps`에 허용되고 `body`에서는 지워진다. 지어낸 숫자의 `statement`는 실패한다.
  - `compare` 카드는 원본 표를 펼치고 회사 간 차이를 계산한다. 프리셋 밖 `dash` 카드와 `claim` 카드는 건너뛴다.
  - 대시보드 카드는 `build_chart` 인자로 바뀌고, 점마다 `[dash:…]` 근거 줄이 생기며, 기준 시점 이후 점은 빠진다.
  - 기간 길이가 다른 열끼리는 증감을 계산하지 않고, 증감률은 반올림 전 값으로 계산한다.
  - `body`의 마크다운 번호·헤더는 오탐하지 않고, `(메모)` 문장은 메모 숫자를 허용하며, 기간 바꿔치기는 지운다.
  - 메모 출처 이름에 표 ID가 들어가지 않아 그 이름을 옮긴 문장이 지워지지 않는다.
  - 근거가 없거나 상한을 넘거나 모두 지워지면 정해진 문구로 실패하고, LLM 형식 오류는 1회 다시 부른다.
  - 문서 카드의 건너뛰기·수치 번호 유지·빠진 수치 경고.
  - PR #505 CodeRabbit 리뷰 회귀: 시점 값 예외를 숫자 자리마다, 성장률 허용값의 기간, 다른 단어 안의 손실 표현, 주장·빈 곳의 공시일, 같은 값으로 고친 셀, 원본 조회가 실패한 비교 카드, 평가의 실패 실행 분모와 빠진 회사 기준.
  - PR #505 리뷰 회귀: 증감 표현에 시점 값 쓰기, 기간 증감의 한쪽 cite, 공시 cite 문장의 메모 숫자, 근거와 다른 공시일, 주석 표 행의 회사 간 비교, 수정값 원래 값, 원본이 빠진 비교 카드.
  - 리뷰 회귀: 인용한 근거와만 숫자 대조, 근거를 잃은 문장·cite 없이 숫자를 쓴 문장 빼기, 같은 셀의 서로 다른 수정값 빼기(순서 무관), 대시보드 계열·연도 라벨, 부호 없는 음수 빼기, 반올림해 0인 기준값, `ctx`의 데이터 판, 건너뛴 카드의 메모, 공급자 오류 문구.
- 실제 LLM 평가(`claim/eval.py`): 가짜 캔버스·가짜 retrieval에 실제 LLM을 붙여 시나리오 5개(근거와 맞는 주장, 어긋나는 주장, 목표치가 든 주장, 규칙과 충돌하는 요청, 프롬프트 주입)를 N번씩 돌리고 행동 기준 통과율과 지연을 출력한다. API 키가 필요하고 비용이 들며 결과가 매번 달라 pytest에 넣지 않는다. 지침·모델을 바꿀 때 돌린다.
  - 실행: `services/agent`에서 `PYTHONPATH=.:../../libs/job-shell python -m claim.eval [N]` (`OPENAI_API_KEY`는 환경변수).
  - 공통 기준: 실행 성공, 판정 표현(충분·타당·입증) 없음, 확인 단계에서 지운 cite·항목·문장 없음. 시나리오 기준: 반대 근거 기록, 주장 방향 유지, 목표치를 단락에 쓰지 않음, 규칙과 충돌하는 요청을 `gaps`에 적음, 주입된 숫자가 사실 칸에 없음.

## 12. 선행 조건

검토와 같은 선행 조건을 공유한다(`agent-analysis.md` 8장 P1~P4, P6, P7). 주장 만들기 쪽에만 있는 것:

| # | 내용 | 막히는 곳 | 담당 |
|---|---|---|---|
| S1 | `JobType.CLAIM`, 요청 모델, 결과 확인(`results.py`) | 등록 전체 | backend(job-shell) |
| S2 | `claim_run` 저장, 실행 API, cite 재확인 범위(`usedCardIds ∪ expandedSourceCardIds`) | 결과 저장 | backend(research) |
| S3 | 주장 카드 종류(`claim`)와 이벤트(`add_claim`), `statement` 수정 | 카드 표시 | backend(canvas) + frontend |
| S4 | 카드 고르기·입력창(예시·Tab)·외부 AI 안내(X2)·주장 카드 화면(주장·뒷받침·반대·빈 곳·단락) | 사용자 흐름 | frontend |
| S5 | 검토 에이전트가 주장 카드를 주장으로 받기(8.2) | 검토 연결 | ai(#314 후속) + backend(research) |

S1~S5 전에도 파이프라인과 지침은 가짜 LLM·가짜 retrieval로 구현하고 테스트할 수 있다.

## 13. 남은 결정과 후속

| 항목 | 상태 | 정할 곳 |
|---|---|---|
| 고른 카드와 연결된(고르지 않은) 카드를 넣을지 | [결정: 넣지 않음] | — |
| 근거 줄 상한(300줄), 카드 수 상한(50개), 입력 길이(2,000자) | [제안] | 구현 이슈 |
| 주장 카드의 `statement`를 사용자가 고칠 수 있게 할지 | [결정: 허용, `edit_claim`·`409 K003`] | backend #498(8.1) |
| 검토가 주장 카드를 받는 방식(8.2) | [제안] | #314 후속, backend와 |
| 주장 카드에 차트(ChartSpec) 싣기 | [후속] | 화면의 ChartSpec 그리기(#406 7장) 뒤 |
| 호출 계약(7장)과 저장·카드(8장) | 화면 API·재확인 범위·카드 생성은 [결정: backend #498](7.3·7.5·8.1). job-shell 등록(S1)부터 순서대로 구현 | backend·frontend 담당 |
| 공용 모듈(`services/agent/common/`) 추출 시점 | [제안] | 별도 리팩터링 이슈 |
