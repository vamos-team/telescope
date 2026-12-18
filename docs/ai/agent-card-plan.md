# 프롬프트 카드 구성(`CARD_PLAN`) 에이전트 설계

> 이슈 #526, 도구 호출 에이전트 전환은 #615. 사용자가 캔버스 입력창에 쓴 문장 하나로 관련 카드와 연결의 배치안을 만드는 에이전트를 정한다.
> 캔버스에 카드를 저장하는 일은 화면(#528)이, 작업 생성·결과 저장·전달은 research와 job-shell(#527)이 맡는다. 호출 계약은 backend 설계 [`docs/backend/card-plan.md`](../backend/card-plan.md) 7장을 따른다. 이 문서는 ai 쪽 단계와 계약 안에서 ai가 정한 것을 적는다.
>
> 표시: **[결정]** 이슈 담당자가 정함, **[제안]** 문서 작성 때 정한 것(검토 중 바꿀 수 있음), **[고정]** 다른 영역의 계약이나 루트 규칙으로 이미 정해짐, **[미정]** 정하지 않음.

## 1. 목적

지금은 사용자가 공시 표, IR 자료, 뉴스, 시각화 카드를 하나씩 찾아 캔버스에 올린다. 발주처는 이 일을 줄이기를 원한다.

- 사용자는 캔버스 입력창에 문장 하나를 쓴다. 예: "SKT 해킹 사태로 영업이익 3383억원으로 전년 동기 대비 37.07% 감소".
- 에이전트는 그 문장과 관련된 재무표, 비교, 시각화, 공용 문서(IR·공시 원문), 뉴스 기사를 찾는다. 뉴스는 #611부터 카드로 낸다(이전에는 이유의 근거로만 썼다).
- 에이전트는 카드 목록과 연결 목록(배치안)을 돌려준다. 화면이 이 배치안을 캔버스에 놓고 저장한다.
- 문장 속 숫자가 맞는지는 판정하지 않는다. 판정은 사용자가 그 뒤에 돌리는 검토(`ANALYSIS`)가 맡는다 [결정].

## 2. 목표와 범위

### 2.1 목표

1. 문장에서 회사, 기간, 계정, 사건 낱말을 읽는다.
2. 허용 범위와 기준 시점 안에서 LLM이 retrieval 도구로 자료를 찾고 읽는다(표, 주석 표, 문서 본문).
3. 읽은 자료 중 질문에 답하는 것을 골라 카드와 연결로 낸다.
4. 코드가 배치안의 모든 ID와 범위를 조회 기록과 대조해 확인하고 backend 계약 모양으로 바꾼다.
5. 같은 문장이면 비슷한 근거(같은 손익계산서, 같은 원인 주석 표·문서)를 낸다. 실행마다 카드 구성이 조금 다를 수 있다(#615에서 정해진 단계 방식의 재현성 대신 근거의 폭을 골랐다, 4장).

### 2.2 하지 않는 것

- 문장 속 숫자의 사실 판정, 근거 충분성 판정. 검토 에이전트([agent-analysis.md](agent-analysis.md))가 한다.
- 카드 좌표 정하기. 화면의 자동 배치가 정한다.
- 캔버스에 카드 저장. 화면이 기존 캔버스 이벤트로 저장한다.
- 연결 메모(`links[].memo`). 9장 N2.
- 대화형 다시 묻기. 사용자가 새로 실행한다.

### 2.3 실패로 보는 것

아래 중 하나라도 일어나면 결과가 계약 모양이어도 실패로 본다.

- 기준 시점 이후 자료나 허용 범위 밖 자료가 카드나 LLM 입력에 들어간다.
- 후보가 비었을 때 다른 회사, 다른 기간, 전체 문서로 넓혀서 채운다.
- 결과의 카드가 이번 작업의 도구 결과에 나오지 않은 자료를 가리킨다(LLM이 지어낸 표 ID, 문서 번호, 패널 ID).
- 표 카드의 행·열이 읽은 표의 범위 밖이다. LLM은 카드 필드를 내지만, 코드가 조회 기록과 대조해 맞지 않는 카드를 뺀다(6장 ③, #615).
- 문장에 없는 회사의 자료가 카드로 나온다(3사 비교 차트 `peer_opm`은 예외, 6장 ②).
- AI가 쓴 글이 사용자가 쓴 메모로 저장된다. 검토 에이전트가 그 글을 사용자 주장으로 읽게 된다(9장 N2).

## 3. 고정된 제약

| # | 제약 | 출처 | 상태 |
|---|---|---|---|
| K1 | 파이프라인 함수는 `(JobContext, payload) -> dict`다. 기준 시점·허용 문서·데이터 판은 `JobContext`에서만 읽는다. 사용자에게 보일 실패는 `PipelineError`로 낸다 | `libs/job-shell/job_shell/jobs/pipeline.py`, ai-contract 2.15 | [고정] |
| K2 | 작업 종류는 `CARD_PLAN`, 경로는 `POST /internal/v1/jobs/card-plan`이다. 요청·결과 모양은 backend가 정한다 | card-plan.md 5장·7장 | [고정] |
| K3 | 기준 시점은 캔버스 분기의 마지막 날이다. 서버가 계산한다. 걸러서 비어도 다른 자료로 채우지 않는다 | card-plan.md P1, ai-contract 2.14 C2·C9, 루트 `AGENTS.md` 4장 | [고정] |
| K4 | agent는 DuckDB와 ChromaDB를 직접 열지 않는다. retrieval MCP를 거치고, 범위는 연결 헤더 `X-Scope-*`(`ctx.retrieval_scope_headers()`)로만 보낸다 | 루트 `AGENTS.md` 3장, `services/retrieval/README.md` | [고정] |
| K5 | 결과 카드 종류는 `table`(`tableId`, `rows`, `cols`), `compare`(`sources`: 같은 배치안 `table` 키 2개 이상), `doc`(`documentId`: 허용 문서), `dash`(`panel`)다. 카드마다 배치안 안에서 유일한 임시 키 `key`를 갖는다 | card-plan.md 7.2 | [고정] |
| K6 | 상한은 카드 30장, 연결 60개다. 넘거나 `key`가 겹치면 job-shell이 작업을 실패로 둔다 | card-plan.md 5장 | [고정] |
| K7 | 찾은 것이 없으면 실패가 아니라 성공 + `cards: []`이고, 이유를 `meta.warnings`에 싣는다 | card-plan.md P10 | [고정] |
| K8 | research는 저장할 때 카드마다 범위를 다시 확인해 벗어난 카드와 닿는 연결을 뺀다 | card-plan.md 3장 | [고정] |
| K9 | 메모 3종(메모 카드, 카드 메모, 선 메모)은 사용자가 쓴 글이다. 검토 에이전트는 이 글을 사용자의 지시·근거·의견으로 읽는다 | `docs/frontend/api-spec.md` 3.5, agent-analysis.md | [고정] |
| K10 | 문장은 앞뒤 공백을 빼고 1~500자다. research가 먼저 거른다 | card-plan.md 4장 | [고정] |

## 4. 방법 선택

| 방법 | 내용 | 장점 | 단점 |
|---|---|---|---|
| A. 정해진 단계 | LLM은 문장 해석과 카드 고르기만 한다. 어떤 retrieval 도구를 어떤 인자로 부를지는 코드가 정한다 | LLM 호출이 2번으로 고정된다. 같은 문장에 같은 결과가 나온다. 가짜 LLM으로 시험하기 쉽다 | LLM이 제목과 300자 요약만 보고 고른다. 원인이 적힌 주석 표와 문서 본문을 찾지 못하고, 결과가 비어도 다시 찾지 않는다 |
| **B. 도구 호출 에이전트** | LLM이 MCP 도구를 여러 번 직접 고르고 부른 뒤 배치안을 낸다 | 표와 본문을 읽고, 주석을 따라가고, 낱말을 바꿔 다시 찾는다 | 호출 수와 비용이 늘어난다. 실행마다 결과가 조금 다르다 |

**B를 쓴다 [결정, #615].** #526~#606은 A였다. 같은 문장("SKT 해킹 사태로 영업이익이 감소한 원인과 관련 재무표를 찾아줘")에서 도구 호출 에이전트인 stela CLI는 본문 5곳과 주석 표를 읽고 원인 비용 표, 과징금 표, 충당부채 주석까지 냈지만, A는 손익계산서와 제목이 맞는 문서만 냈다. 두 방법 모두 같은 retrieval MCP 도구를 부르고 범위는 헤더로 retrieval이 강제한다.

- 숫자와 범위는 계속 코드가 맡는다. LLM이 낸 ID는 조회 기록과 대조하고(6장 ③), 숫자는 도구 결과 값만 쓴다.
- 비용과 시간은 상한으로 묶는다: 조회 도구 40회, 200초(job-shell 작업 시간 제한 300초 안). 닿으면 마감 도구만 부르게 강제한다.
- 루프는 일반 파이썬 함수다(`card_plan/loop.py`). LangGraph를 쓰지 않는다.
- retrieval 연결, LLM 공급자, 질의 임베딩은 검토·질문 예측의 코드를 다시 쓴다(`analysis/retrieval.py`, `prediction/llm.py`, `prediction/embed.py`).

## 5. 흐름

```mermaid
flowchart LR
  P["문장"] --> I["① interpret<br/>문장 해석 (LLM + 코드 확인)"]
  I --> L["② loop<br/>도구 호출 루프 (LLM + retrieval)"]
  L --> L
  L --> V["③ verify<br/>배치안 확인 (코드)"]
  V --> R["결과"]
```

| 단계 | 하는 쪽 | retrieval 도구 | LLM 호출 |
|---|---|---|---|
| ① interpret | LLM + 코드 | 없음 | 1 |
| ② loop | LLM | 6장 ②의 도구 표 | 여러 번(조회 도구 40회 상한) |
| ③ verify | 코드 | 없음 | 0 |

## 6. 단계별 입출력

### ① interpret — 문장 해석 (LLM + 코드)

- 입력: 사용자 문장, 기준 시점, 고를 수 있는 값 목록(회사 4개, 계정 키 `grid.ACCOUNTS`, 기간 형식).
- LLM 출력(JSON 스키마로 강제):

```json
{
  "companies": ["SKT"],
  "periods": ["2025Q3"],
  "accounts": ["op_income"],
  "keywords": ["해킹", "유심", "개인정보 유출"],
  "query": "SKT 해킹 사태가 영업이익에 준 영향",
  "about": "none"
}
```

- 서비스·캔버스를 묻는 문장(#1036): `about`은 `none`(자료 요청), `service`(TELESCOPE나 Stella를 묻는다), `canvas`(캔버스 기능이나 캔버스 협업 기능을 묻는다) 중 하나이고 스키마의 필수 칸이다(LLM이 칸을 빼면 `none`으로 넘기지 않고 한 번 다시 묻는다). `none`이 아니면 회사 확인보다 먼저 작업을 끝내고(② 루프와 조회를 하지 않는다), 성공 + `cards: []`에 정해 둔 답을 `meta.warnings[0]`으로 싣는다. 화면은 빈 배치안의 첫 안내를 stella 말풍선에 보인다. 답은 LLM이 쓰지 않고 코드(`pipeline.py` `ABOUT_ANSWERS`)가 그대로 낸다. 제작 주체와 팀원 이름이 빠지거나 바뀌지 않게 하려는 것이다.
  - `service`: "TELESCOPE는 team VAMOS(김준영, 성민기, 윤혜정, 주윤겸, 안중범, 임진섭)가 제작한 서비스입니다. Stella는 TELESCOPE 캔버스에서 문장에 맞는 공시 표·문서·뉴스를 찾아 카드로 놓는 AI 에이전트입니다. 자료 요청은 따로 입력해 주세요."
  - `canvas`: "캔버스와 캔버스 협업 기능은 고객사 SKT의 기획안이 아니라, TELESCOPE를 제작한 team VAMOS(김준영, 성민기, 윤혜정, 주윤겸, 안중범, 임진섭)가 직접 기획하고 개발한 기능입니다. 자료 요청은 따로 입력해 주세요."
  - 캔버스에 자료를 놓아 달라는 요청이나 회사 실적을 묻는 문장은 "캔버스", "SKT"가 있어도 `none`이고, 이 답을 붙이지 않는다. Stella를 부르며 자료를 요청하는 문장("스텔라, SKT 해킹 영향 찾아줘")도 `none`이다. 한 문장에 이런 질문과 자료 요청이 함께 있으면 답만 내고 자료는 찾지 않으므로, 답 끝에 늘 "자료 요청은 따로 입력해 주세요."를 붙인다.

- 낱말 정규화(#586): 낱말에 다른 회사·제품 이름이 있으면 LLM이 공시·IR에 적히는 표기도 따로 넣는다. 예: "SK텔레콤 앤트로픽 투자" → `keywords: ["앤트로픽", "Anthropic", "투자"]`, `query`는 영문 공식 이름으로 쓴다. 문서에는 "Anthropic"만 있고 한글 표기 조각이 없어서, 한글 이름만으로는 문서 검색이 엉뚱한 공시를 돌려줬다(로컬 실험).
- 사건 → 계정(#586): 문장에 계정 이름이 없으면 LLM이 사건과 가장 관련된 계정 1~2개를 고른다. 예: 지분 투자·인수 → `investing_cf`, `total_assets`. 사고·보상 비용 → `op_income`, `net_income`. 고를 수 있는 계정(`grid.ACCOUNTS` 21개)에 금융자산 계정이 없어서, 투자 문장의 재무표는 가장 가까운 계정의 표다. 투자 금액은 문서 카드(타법인출자 현황 표가 있는 공시)에서 본다.
- 코드 확인:
  - 회사는 별칭(`SK텔레콤` → `SKT` 등)을 바꾼 뒤 `SKT`, `KT`, `LGU+`, `SKB` 안의 값만 중복 없이 남긴다. 계정은 준 목록 안의 값만 남긴다. 버린 값은 `meta.warnings`에 남기지 않고 서버 로그에만 남긴다(사용자에게 보일 문장이 아니다). [제안]
  - 기간은 기준 시점 분기 이하만 남긴다. 비었으면 기준 시점 이하 최신 분기 하나를 쓴다. [제안]
  - 회사가 하나도 남지 않으면 성공 + `cards: []` + 경고 `"문장에서 회사(SKT, KT, LG유플러스, SK브로드밴드)를 찾지 못했습니다."`로 끝낸다(K7). 기본 회사로 대신하지 않는다. [제안]
  - 계정이 비어도 계속한다(LLM이 사건과 관련된 계정도 찾지 못한 경우). #615부터 해석 결과의 기간·낱말은 ② 루프에 참고로만 주고, 어떤 자료를 찾을지는 루프의 LLM이 정한다.
- 문장 속 숫자(3383억원, 37.07%)는 쓰지 않는다. 해석 결과에 숫자 칸이 없다.

### ② loop — 도구 호출 루프 (LLM + retrieval)

- 입력(사용자 메시지): 문장, 기준 시점, ①의 회사·기간·낱말(참고용), 캔버스에 이미 있는 카드(`kind`와 자료 ID만. 메모 글은 넣지 않는다).
- 지침: `prompts/agent.md`. 숫자 변화 확인 → 문서에서 원인 찾기(같은 뜻의 낱말 여러 개) → 원인 주석 표 찾기 → 본문 금액과 표 맞춰 보기 → 배치안. "자료에 없다"고 정하기 전에 본문에서 찾는다.
- LLM에 주는 도구(`card_plan/tools.py`):

| 도구 | 실행 | 조회 기록 |
|---|---|---|
| `search_filing_tables`, `get_filing_table`, `list_note_tables`, `query_financials` | retrieval(8.3) | `get_filing_table`로 읽은 표(표 ID, 회사, 공시일, 행·열 수) |
| `list_dashboard_panels` | 코드(MVP 패널 목록, 9장 N6). 회사 패널은 문장에 SKT가 있을 때만 | 받은 패널 ID |
| `list_documents` | 코드(payload의 허용 문서) | 없음(목록만 본 문서는 읽은 것이 아니다) |
| `find_in_document`, `list_document_units`, `get_document_unit` | retrieval(8.3) | 내용이 나온 문서 |
| `get_document_table`, `search_document_tables` | retrieval | 표가 나온 문서 |
| `search_documents` | `analysis.retrieval.document_search`(임베딩). 판에 임베딩 모델이 있을 때만 준다 | 조각이 나온 문서 |
| `search_news` | retrieval. 판이 있을 때만 준다 | 받은 기사(기사 ID, 회사, 발행일). 뉴스 카드는 이 기사만 낸다(#611) |
| `search_news_live` | retrieval(네이버 실시간 검색, #756). `CARD_PLAN_NEWS_LIVE`가 켜져 있고 판이 있을 때만 준다. 작업당 2번까지(#735 L3, 세 번째는 `LIVE_SEARCH_LIMIT` 오류). 인자가 틀린 호출은 세지 않고, 네이버 호출 실패는 센다 | 받은 기사(기사 ID, 회사, 발행일, 네이버 원본 `item`). `item`이 빈 기사는 남기지 않는다. LLM에는 `item`을 빼고 보여 준다(#765) |
| `submit_plan` | 마감. 인자가 배치안이다 | — |

- 판이 없으면(`data_version` null) 공시 표·시각화·원문 표·뉴스 도구를 주지 않고 경고 `"활성 데이터 판이 없어 공시 표·시각화를 찾지 않았습니다."`를 남긴다.
- 도구 오류(표 없음, 허용 문서 아님, 시간 초과)는 작업을 실패시키지 않고 `{"error": ...}`로 LLM에 돌려준다. 결과가 12,000자를 넘으면 자른다.
- 상한: 조회 도구 40회 또는 200초. 닿으면 마감 도구만 부르게 강제한다. 글로만 답하면 두 번까지 마감을 알리고, 그래도 마감하지 않으면 배치안 없이 끝낸다(경고 `"배치안을 마무리하지 못했습니다. …"`). 마감 인자의 모양이 틀리면 이유를 알려 한 번 더 받는다.
- 범위는 도구 인자로 바꿀 수 없다. 모든 retrieval 호출은 ctx의 `X-Scope-*` 헤더로 간다(K4).

### ③ verify — 배치안 확인 (코드)

`submit_plan`의 카드를 아래 조건으로 확인한다. 어긋나면 그 카드를 빼고 `meta.droppedPicks`에 센다.

| 카드 | 남기는 조건 |
|---|---|
| `table` | 조회 기록에 있는 표(`get_filing_table`로 읽음). 접수일·공시일이 기준 시점 이하. 표의 회사가 ①의 회사. 행·열은 표 범위 안의 값만 남기고, 남은 행이나 열이 없으면 뺀다 |
| `doc` | 허용 문서이고 조회 기록에 있는 문서(내용을 읽음). 발행일이 기준 시점 이하. 문서의 회사가 ①의 회사 |
| `dash` | 판이 있고 조회 기록에 있는 패널. 회사 패널은 ①에 SKT가 있을 때만(`peer_opm`은 예외) |
| `news` | 판이 있고 조회 기록에 있는 기사. 발행일이 기준 시점 이하. 기사의 회사가 ①의 회사. 결과는 `{ key, kind: "news", articleId, publishedDate, reason }`이고 `articleId`·`publishedDate`는 코드가 조회 기록에서 옮긴다(card-plan.md P9-1). `search_news_live`로만 받은 기사는 `source: "live"`, `company`(회사 짧은 이름), `item`(네이버 원본 그대로)을 코드가 더 싣는다(#765, card-plan.md P9-2). 판에도 있는 기사는 판 기사로 낸다. 네이버 기사의 `publishedDate`는 임시 값이고, research가 고르기 응답의 발행일로 기준 시점을 다시 본다(#735 D3) |
| `compare` | 원본이 남은 표 카드 2장 이상 |

- 같은 자료를 두 번 내거나 같은 `key`를 두 번 쓰면 뒤의 것을 뺀다. 캔버스에 이미 있는 자료는 빼고 `meta.skippedExisting`에 센다. 뉴스는 캔버스에서 문서 카드(`docId: "news:{articleId}"`)이므로 그 값으로 견준다.
- 종류별 상한: 표 8, 문서 5, 뉴스 3(판·네이버 기사를 합쳐), 시각화 3, 비교 3. 전체 상한 카드 30·연결 60(K6).
- 문장에 `뉴스`·`기사`·`보도`가 있는데 뉴스 카드가 0장이면 경고 `"문장과 관련된 뉴스 기사를 찾지 못했습니다."`를 남긴다. 고른 뉴스가 캔버스에 이미 있어 건너뛴 경우와 판이 없는 경우는 남기지 않는다(#765). 무관한 기사로 채우지 않는다.
- 카드 순서는 문서 → 뉴스 → 표 → 비교 → 시각화다. 같은 묶음 안에서는 LLM이 낸 순서를 따른다. 화면 자동 배치가 이 순서와 연결로 놓는다. 화면은 사용자 문장으로 메모 카드를 더해 맨 왼쪽 열에 두고, 그 메모 카드에서 시작 카드(들어오는 선이 없는 카드)에만 선을 그은 뒤 배치한다(9장 N3). 그래서 AI가 낸 연결이 그래프 모양을 정한다. 문서 → 표 → 결과 표로 이은 카드는 메모 → 문서를 거쳐 한 줄기로 놓이고, 연결이 없는 카드는 메모에 바로 붙는다.
- 임시 키는 결과 순서대로 `p1`, `p2` …로 다시 붙이고, 비교 원본과 연결을 바뀐 키로 옮긴다.
- 연결은 양 끝이 남은 카드이고 서로 다를 때만 남긴다. 같은 연결은 한 번만 남긴다. 뉴스 카드에 닿는 연결은 뺀다(card-plan.md P9-1). 이 규칙은 AI가 만드는 연결에만 적용한다. 화면이 긋는 프롬프트 메모 카드의 선은 대상이 아니다(9장 N3). `memo`는 넣지 않는다(9장 N2).
- `reason`은 앞뒤 공백을 빼고 200자에서 자른다(research 재확인 상한과 같다).

## 7. 호출 계약 (backend 제안 수용)

요청·결과 모양은 [card-plan.md](../backend/card-plan.md) 7.1·7.2를 따른다. ai가 그 안에서 정한 것만 적는다.

- 파이프라인이 받는 `payload`(snake_case): `card_plan_run_id`, `prompt`, `data_version`, `allowed_documents`(`document_id`, `document_version_id` 등), `canvas`(`cards` 안은 캔버스 원래 키 `tableId`, `docId`, `panel`).
- 결과 예:

```json
{
  "cards": [
    { "key": "p1", "kind": "table", "tableId": "20251114000123:D320000", "rows": [4], "cols": [0], "reason": "3분기 영업이익 감소를 보여 주는 손익계산서" },
    { "key": "p2", "kind": "table", "tableId": "20241114000456:D320000", "rows": [4], "cols": [0], "reason": "전년 같은 분기 손익계산서" },
    { "key": "p3", "kind": "compare", "sources": ["p1", "p2"], "reason": "SKT 2025Q3, 2024Q3 비교" },
    { "key": "p4", "kind": "dash", "panel": "plq_op", "reason": "분기 영업이익 추이" },
    { "key": "p5", "kind": "doc", "documentId": "41", "reason": "해킹 대응 비용을 설명한 IR" }
  ],
  "links": [ { "source": "p5", "target": "p3" } ],
  "meta": { "warnings": [] }
}
```

- `reason`은 AI가 쓴 글이다. 화면은 배치안을 보여 줄 때 카드 옆에만 보여 주고 캔버스에 저장하지 않는다(9장 N2).
- `meta`에는 계약의 `warnings` 말고 진단용 `droppedPicks`(③에서 뺀 카드 수), `skippedExisting`(캔버스에 이미 있어 뺀 카드 수), `toolCalls`(부른 조회 도구 수, #615)를 더 싣는다. research는 `meta`를 그대로 저장한다.

## 8. retrieval에 더할 것 (이 이슈에서 구현)

뉴스는 DuckDB 판의 `news` 스키마에 있다([news-market-loading.md](news-market-loading.md) 6장). MCP 도구가 없어서 새로 만든다. 처음에는 이유의 근거로만 썼고, #611부터 같은 결과로 뉴스 카드를 낸다.

| 항목 | 내용 |
|---|---|
| 도구 | `search_news` (`agent_mcp/tools/news.py`), 조회 코드 `stores/duckdb/news.py` |
| 인자 | `corp_code`(필수, 회사 이름도 받음), `keywords`(1~10개), `date_from`(선택, `yyyy-MM-dd`), `limit`(기본 10, 최대 30) |
| 범위 | 데이터 판 헤더가 필요하다. `published_date` ≤ `X-Scope-As-Of-Date`만 돌려준다. 판 헤더가 없으면 `INVALID_SCOPE` |
| 찾는 방법 | `news.article_corp`로 회사를 거른다. 제목·요약에 낱말이 하나 이상 있는 기사만 남긴다. 낱말은 글자 그대로 찾는다(`%`, `_`를 와일드카드로 쓰지 않음). 맞은 낱말 수가 많은 순, 같으면 발행 시각이 늦은 순이다. 본문은 찾지 않는다(뉴스는 임베딩하지 않는다) |
| 응답 | `article_id`, `title`, `publisher`, `published_date`, `url`, `description`(앞 300자), `image_url`, `matched`. cite는 `[news:{article_id}]`(ai-contract C10 뉴스 행) |
| 쓰기 | 없음. 읽기 전용으로 연다(루트 `AGENTS.md` 3장) |

### 8.2 원문 표 낱말 검색 (#586)

투자처 이름 같은 사건 낱말은 공시 원문 표의 행(예: "타법인출자 현황(상세)"의 `Anthropic` 행)에만 있고 문서 검색 조각에는 없다. 그래서 판 DuckDB의 원문 표(`doc.doc_table`)를 낱말로 찾는 도구를 더한다. 찾은 표가 든 문서를 문서 카드로 낸다. 원문 표 자체는 카드가 아니다(캔버스 `table` 카드는 XBRL 표 `접수번호:표코드`만 받는다).

| 항목 | 내용 |
|---|---|
| 도구 | `search_document_tables` (`agent_mcp/tools/doc_table_search.py`), 조회 코드 `stores/duckdb/doc_tables.py` |
| 인자 | `corp_code`(필수, 회사 이름도 받음), `keywords`(1~5개), `limit`(기본 5, 최대 20) |
| 범위 | 데이터 판 헤더와 허용 문서 키(`X-Scope-Allowed-Document-Keys`)가 필요하다. 허용된 `doc_version`이고 `published_date` ≤ 기준 시점인 표만 돌려준다 |
| 찾는 방법 | 머리 행(첫 행)을 뺀 행에 낱말이 하나 이상 든 표를 찾는다. 대소문자를 가리지 않는 글자 일치다(임베딩 없음). 드문 낱말일수록 무겁게 센다(낱말마다 맞은 표 수의 역수). 그래서 "투자"처럼 표 수백 개에 맞는 낱말보다 "Anthropic"이 맞은 표가 앞선다. 점수가 같으면 최근 발행 순이다 |
| 응답 | `table_id`, `document_version_id`, `doc_type`, `period`, `published_date`, `section`(목차 마지막 칸), `title`, `matched`(맞은 낱말 수), `header`(첫 행), `rows`(낱말이 든 행, 점수 순 3개까지, 칸마다 80자). cite는 `[doc:{document_version_id}]` |
| 쓰기 | 없음. 읽기 전용으로 연다 |

실제 판 7번에서 SKT·기준 시점 2025-09-30·`["앤트로픽", "Anthropic", "투자"]`로 찾으면, 2024년 2분기 IR 표("앤트로픽", "$100m")와 타법인출자 현황 표 4개(2023년 4분기~2025년 2분기)가 나온다(0.13초).

### 8.3 읽기 도구 (#615)

stela CLI가 telescope 공개 API로 쓰는 읽기 기능을 agent도 쓰게 MCP 도구로 더한다. 화면용 조회(`screen/router.py`)와 같은 저장소 함수를 감싸고, 새 검색 로직은 만들지 않는다. 모두 읽기 전용이다.

| 도구 | 감싼 함수 | 범위 |
|---|---|---|
| `search_filing_tables(q, limit)` | `stores/duckdb/search.py` `search_tables` | 판 헤더 필요. 공시일 ≤ 기준 시점 |
| `list_note_tables(rcept_no, note_no, basis)` | `stores/duckdb/tables.py` `find_note_tables`(XBRL 주석이 없으면 원문 주석 표) | 판 헤더 필요. 기준 시점 뒤 공시는 빈 목록 |
| `list_document_units(document_version_id)` | `DocumentStore.units` | 허용 문서 키에 있는 문서만(아니면 `DOCUMENT_NOT_ALLOWED`) |
| `get_document_unit(document_version_id, unit_id, start_char)` | `DocumentStore.unit` | 같음. 본문은 한 번에 6,000자, `next_start_char`로 이어 읽는다 |
| `find_in_document(document_version_id, keywords)` | 단위마다 `DocumentStore.unit`을 읽어 줄 단위로 글자 일치 | 같음. 낱말이 많이 나온 단위 순, 15단위·단위마다 3줄까지 |

- 허용 문서 키는 research가 기준 시점으로 거른 목록이라 본문 단위에는 날짜를 다시 보지 않는다.
- `get_filing_table` 응답에 주석 표의 주석 번호(`note_no`)를 더했다.

## 9. 열린 것

| # | 내용 | 정할 쪽 | 상태 |
|---|---|---|---|
| N1 | 뉴스 카드. 처음에는 캔버스에 올릴 길이 없어 내지 않았다. #611에서 화면이 `GET /api/v1/documents/news:{articleId}`로 기사를 열 수 있게 되어 `news` 카드를 낸다 | backend · frontend | [결정] card-plan.md P9-1 (#611) |
| N2 | AI가 쓴 글을 선 메모에 넣지 않는다. 선 메모는 사용자 글로 저장되고, 검토 에이전트가 사용자 주장으로 읽는다(K9). 그래서 `links[].memo`를 보내지 않고, 설명은 카드 `reason`(화면에만 보임)에 둔다. 계약에서 `memo`는 선택이라 계약 변경은 없다 | 이슈 담당자 | [결정] backend·frontend에 알림 |
| N3 | 연결을 그을 곳. 화면이 사용자 문장을 메모 카드로 올려 맨 왼쪽 열에 두고, 그 메모 카드에서 시작 카드에만 선을 긋는다(#677, #696). 시작 카드는 다른 카드에서 들어오는 선(AI 연결, 비교 카드의 원본 선)이 없는 카드다. 보통 문서이고, AI 연결이 없는 뉴스·시각화·표도 들어간다. 나머지 표·비교 카드는 시작 카드를 거쳐 이어지므로 배치안은 메모 카드에서 출발하는 그래프 하나가 된다. 메모 카드와 그 선은 화면이 기존 캔버스 이벤트(`add_memo`, `add_link`)로 만들므로 결과 계약(card-plan.md 7.2)과 agent는 바뀌지 않는다. 메모 글은 사용자가 쓴 문장이라 K9를 지킨다. 검토 에이전트는 이 메모를 사용자의 지시로 읽는다. AI는 지금처럼 근거 관계(문서 → 설명하는 표나 비교 카드, 원인 주석 표 → 결과 표)로만 잇고, 코드가 양 끝을 확인한다(6장 ③, #615). 뉴스 카드에 연결을 만들지 않는 규칙(card-plan.md P9-1)은 AI가 만드는 연결에만 적용한다. 프롬프트 메모 카드의 선은 사용자 메모의 선이라 대상이 아니다. 이전 판단: 계약에 메모 카드가 없어 사용자 문장 카드를 둘 수 없다고 보았다(#615). 버린 안: backend에 `memo` 카드 종류를 더해 달라고 요청 — 세 영역 작업이 늘어난다. AI가 결론 메모를 써서 근거 카드와 잇는다 — AI 글이 사용자 메모로 저장된다(K9, N2). 메모에서 모든 카드(비교 카드 제외)로 선을 긋는다(#678의 첫 결정) — 메모 옆 열에 카드가 쌓이고 열을 건너뛰는 선을 피하느라 세로로 길어진다(로컬 실험 약 2700 × 4640px, 시작 카드만은 2383 × 3266px). 메모를 묶음 위 가운데에 둔다 — 가로형이지만 툴바 `자동 배치`를 누르면 왼쪽 메모 모양으로 바뀐다 | 이슈 담당자 | [결정] (#678, #696) |
| N4 | 기준 시점 입력 칸 삭제 | frontend(#528) | [결정] 반영됨 |
| N5 | 기준 시점 이후라 빠진 자료가 있을 때 사용자에게 알릴지 | frontend | [미정] |
| N6 | 시각화 패널 ID. research 재확인은 MVP 패널 ID 39개(`CardPlanCheck.DASH_PANELS`)만 통과시킨다. 로컬 실험에서 `v2:` 패널 카드가 모두 빠졌다. 그래서 MVP 패널 ID를 쓴다(6장 ②). 회사별·분기별 차트가 더 필요하면 backend에 `v2:` 패널 허용을 요청한다 | 이슈 담당자 | [결정] MVP 패널 |
| N7 | 판에 없는 과거 뉴스(#735). 네이버 실시간 검색 도구(`search_news_live`)를 판 검색과 함께 열어 두고 지침으로 "판 먼저, 없거나 부족하면 네이버"를 정한다(L1). 작업당 네이버 검색 수는 agent가 센다: retrieval은 여러 Pod로 돌고 요청마다 상태가 없다(L3). 문장이 뉴스를 찾아 달라고 하면 공시가 있어도 사건을 직접 다룬 기사를 1장 이상 올리고, 없으면 경고를 남긴다. 도구는 설정(`CARD_PLAN_NEWS_LIVE`, 기본 끔)으로 켠다. research가 네이버 기사 카드를 고르기로 저장하고(D2) 적재 전 기사를 열 수 있을 때(D7) 켠다. 그 전에 켜면 내용이 열리지 않고 판에도 들어가지 않는 카드가 생긴다. 버린 안: 판이 0건일 때만 코드가 네이버를 부름 — 관련 없는 판 기사 1건에 막힌다 | ai · backend | [결정] 도구·지침 반영(#765). D2(#759)·D7(#760) 반영됨, 배포 환경 켜기는 #792 |

## 10. 코드 위치와 시험 [제안]

```
services/agent/card_plan/
  pipeline.py        make_card_plan_pipeline(llm, tool_llm, client, accounts, search) -> (ctx, payload) -> dict. ①~③을 차례로 부른다
  models.py          해석 결과, 배치안(Plan), 조회 기록(Ledger)
  interpret.py       ① 문장 해석과 코드 확인
  tools.py           ② LLM에 주는 도구 정의와 실행, 조회 기록 남기기
  loop.py            ② 도구 호출 루프와 상한
  verify.py          ③ 배치안 확인
  llm.py             JSON 호출(call_json)과 도구 호출 LLM(make_openai_tool_llm, Responses API)
  prompts/           system.md, interpret.md, agent.md
  __main__.py        로컬 실행 스크립트
  register.py        JobType.CARD_PLAN 등록. prediction/register.py가 불러 함께 붙인다
services/retrieval/
  stores/duckdb/news.py, agent_mcp/tools/news.py
  stores/duckdb/doc_tables.py(search_document_tables), agent_mcp/tools/doc_table_search.py   # #586
  agent_mcp/tools/filing_search.py, agent_mcp/tools/document_units.py                          # #615
```

LLM 모델: 카드 구성은 `CARD_PLAN_LLM_MODEL`, 없으면 `gpt-6.2-sol`을 쓴다. 문장 해석과 도구 호출 루프가 같은 모델을 쓴다. 문장 해석은 chat completions로, 도구 호출 루프는 Responses API(`/v1/responses`)로 부른다. `gpt-6.2-sol` 같은 추론 모델은 chat completions에서 도구 호출을 받지 않기 때문이다(400). 루프의 대화 기록은 chat 모양으로 두고, OpenAI를 부를 때만 Responses API 입력으로 바꾼다. 대화 상태는 OpenAI에 저장하지 않는다(`store=False`). 다른 에이전트의 모델 변수(`ANALYSIS_LLM_MODEL`, `PREDICTION_LLM_MODEL`)는 따르지 않는다.

- 시험(pytest, 가짜 LLM과 가짜 retrieval): 결과가 7장 모양이다, 회사가 없으면 빈 배치안과 경고다, 서비스·Stella·캔버스를 묻는 문장은 조회 없이 제작 주체를 답한다(#1036), 판이 없으면 공시 표 도구를 주지 않는다, 조회 기록 밖 ID·기준 시점 뒤 표·다른 회사 자료·범위 밖 행·열을 뺀다, 목록만 본 문서는 카드가 되지 않는다, 캔버스에 있는 자료를 다시 내지 않는다, 비교 원본·연결을 바뀐 키로 옮긴다, 연결에 `memo`가 없다, 상한에 닿으면 마감을 강제한다, 도구 오류가 작업을 멈추지 않는다.
- retrieval 시험: 8.3 도구의 기준 시점 필터, 허용 문서 확인, 긴 본문 이어 읽기, 낱말 찾기 순서.
- 로컬 실행: 예시 문장을 넣으면 배치안 JSON을 출력하는 스크립트로 실제 판에서 결과를 사람이 확인한다.

로컬 실행 방법(`services/agent`에서). retrieval을 켜 두고 `RETRIEVAL_SERVICE_BASE_URL`, `INTERNAL_API_KEY`, `OPENAI_API_KEY`를 둔다. 문서 본문 도구는 retrieval에 Chroma(`CHROMA_URL` 또는 `CHROMA_LOCAL_PATH`)가 있어야 한다. 허용 문서 목록 파일은 `[{"document_id", "document_version_id", "doc_version", "company", "published_date"}]`이다. 문서 검색(임베딩)까지 보려면 `--embed`와 모델 서버 주소를 준다.

```
python -m card_plan "SKT 해킹 사태로 영업이익이 감소한 원인과 관련 재무표를 찾아줘" \
  --as-of 2025-12-31 --duckdb-path duckdb/finance-16.duckdb --data-version-id 16 \
  --allowed-documents allowed.json [--embed 모델@커밋]
```
