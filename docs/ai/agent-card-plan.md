# 프롬프트 카드 구성(`CARD_PLAN`) 에이전트 설계

> 이슈 #526. 사용자가 캔버스 입력창에 쓴 문장 하나로 관련 카드와 연결의 배치안을 만드는 에이전트를 정한다.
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
2. 허용 범위와 기준 시점 안에서 관련 자료 후보를 찾는다.
3. 후보 중 관련 있는 것을 골라 backend 계약의 카드 필드로 만든다.
4. 고른 카드 사이의 연결을 코드 규칙으로 만든다.
5. 같은 문장과 같은 데이터 판이면 거의 같은 배치안을 돌려준다(시연에서 결과가 흔들리지 않게).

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
- 결과의 카드가 후보에 없는 자료를 가리킨다(LLM이 지어낸 표 ID, 문서 번호).
- 카드 필드(표 ID, 행·열, 패널 ID, 문서 번호, 비교 원본)를 LLM이 쓴다. 필드는 코드가 후보에서 만든다.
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
| **A. 정해진 단계** | LLM은 문장 해석과 카드 고르기만 한다. 어떤 retrieval 도구를 어떤 인자로 부를지는 코드가 정한다 | LLM 호출이 2번으로 고정된다. 같은 문장에 같은 결과가 나온다. 가짜 LLM으로 시험하기 쉽다 | 단계에 없는 종류의 자료는 찾지 못한다 |
| B. 도구 호출 에이전트 | LLM이 MCP 도구를 여러 번 직접 고르고 부른 뒤 배치안을 낸다 | 문장 종류가 다양해도 대응한다 | 호출 수와 비용을 예측하기 어렵다. 실행마다 결과가 다르다 |

**A를 쓴다 [결정].** 두 방법 모두 같은 retrieval MCP 도구를 부르고, 범위는 헤더로 retrieval이 강제한다. 차이는 도구 선택을 누가 하느냐다. 시연에서 같은 문장에 같은 카드가 나와야 하고, 숫자와 필터를 코드가 맡는다는 규칙과도 맞는다.

- 되돌아가는 흐름이 없으므로 LangGraph를 쓰지 않고 일반 파이썬 함수를 차례로 부른다(질문 예측 `prediction/pipeline.py`와 같은 방식). [제안]
- retrieval 연결, LLM 호출, 질의 임베딩은 검토·질문 예측의 코드를 다시 쓴다(`analysis/retrieval.py`, `analysis/llm.py`, `prediction/embed.py`). [제안]

## 5. 흐름

```mermaid
flowchart LR
  P["문장"] --> I["① interpret<br/>문장 해석 (LLM + 코드 확인)"]
  I --> G["② gather<br/>후보 찾기 (코드 + retrieval)"]
  G --> S["③ select<br/>카드 고르기·이유 (LLM)"]
  S --> V["④ build<br/>배치안 만들기·확인 (코드)"]
  V --> R["결과"]
```

| 단계 | 하는 쪽 | retrieval 도구 | LLM 호출 |
|---|---|---|---|
| ① interpret | LLM + 코드 | 없음 | 1 |
| ② gather | 코드 | `query_financials`, `build_chart`, `search_documents`, `search_news`(8장), `search_document_tables`(8.2, #586) | 0 |
| ③ select | LLM | 없음 | 1 |
| ④ build | 코드 | 없음 | 0 |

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
  "query": "SKT 해킹 사태가 영업이익에 준 영향"
}
```

- 낱말 정규화(#586): 낱말에 다른 회사·제품 이름이 있으면 LLM이 공시·IR에 적히는 표기도 따로 넣는다. 예: "SK텔레콤 앤트로픽 투자" → `keywords: ["앤트로픽", "Anthropic", "투자"]`, `query`는 영문 공식 이름으로 쓴다. 문서에는 "Anthropic"만 있고 한글 표기 조각이 없어서, 한글 이름만으로는 문서 검색이 엉뚱한 공시를 돌려줬다(로컬 실험).
- 사건 → 계정(#586): 문장에 계정 이름이 없으면 LLM이 사건과 가장 관련된 계정 1~2개를 고른다. 예: 지분 투자·인수 → `investing_cf`, `total_assets`. 사고·보상 비용 → `op_income`, `net_income`. 고를 수 있는 계정(`grid.ACCOUNTS` 21개)에 금융자산 계정이 없어서, 투자 문장의 재무표는 가장 가까운 계정의 표다. 투자 금액은 문서 카드(타법인출자 현황 표가 있는 공시)에서 본다.
- 코드 확인:
  - 회사는 별칭(`SK텔레콤` → `SKT` 등)을 바꾼 뒤 `SKT`, `KT`, `LGU+`, `SKB` 안의 값만 중복 없이 남긴다. 계정은 준 목록 안의 값만 남긴다. 버린 값은 `meta.warnings`에 남기지 않고 서버 로그에만 남긴다(사용자에게 보일 문장이 아니다). [제안]
  - 기간은 기준 시점 분기 이하만 남긴다. 비었으면 기준 시점 이하 최신 분기 하나를 쓴다. [제안]
  - 회사가 하나도 남지 않으면 성공 + `cards: []` + 경고 `"문장에서 회사(SKT, KT, LG유플러스, SK브로드밴드)를 찾지 못했습니다."`로 끝낸다(K7). 기본 회사로 대신하지 않는다. [제안]
  - 계정이 비어도 계속한다(LLM이 사건과 관련된 계정도 찾지 못한 경우). 이때 재무표·비교·시각화 후보는 없고 문서 후보만 찾는다.
- 문장 속 숫자(3383억원, 37.07%)는 쓰지 않는다. 해석 결과에 숫자 칸이 없다.

### ② gather — 후보 찾기 (코드 + retrieval)

회사마다 아래를 부른다. 결과가 비면 그 종류의 후보는 없다. 범위를 넓혀 다시 찾지 않는다.

| 후보 종류 | 부르는 도구 | 만드는 방법 |
|---|---|---|
| 재무표 `table` | `query_financials(corp_code, accounts, basis=consolidated, cumulative=false)` | 값의 cite `[table_id#r{행}c{열}]`를 표 ID로 묶는다. 표마다 쓰인 행 번호가 `rows`, 열 번호가 `cols`다. 기간은 아래 "기간 정하기"로 정한 분기와 그 전년 같은 분기만 쓴다. 분기마다 보통 다른 공시라 표 카드가 따로 생긴다. 분기 값에 cite가 없으면(현금흐름처럼 누적에서 뺀 계산값) 그 분기 공시의 누적 칸(`derived.inputs` 중 같은 접수번호)을 쓴다. 표 카드는 공시 표를 그대로 보여 주므로 요약에도 그 누적 값을 쓴다(#586) |
| 시각화 `dash` | `build_chart(kind, company, period, basis, unit)`(값 확인용) | 계정 → MVP 패널 표(아래)로 패널을 고른다. 패널과 같은 계산의 프리셋을 불러 모든 점이 `null`이면 후보에서 뺀다. 패널 ID는 research가 받는 MVP 대시보드 패널 ID다(9장 N6) |
| 공용 문서 `doc` | `search_document_tables(corp_code, keywords, limit=5)`, `search_documents(query_embedding, top_k, corp_code)` | 맨 앞에 사건 낱말이 행에 든 원문 표가 있는 공시·IR을 둔다(8.2, #586). 짧은 내용은 일치한 행과 열 이름이다. 그다음 그 기간의 해당 회사 IR과 공시 원문을 허용 문서 목록에서 찾아 둔다(아래 "기간 문서"). 그 문서들 안에서 검색해 짧은 내용을 붙인다. 그다음 전체 허용 문서에서 `query`와 `keywords`로 검색한 결과를 뒤에 더한다. 조각을 문서 버전으로 묶고 `allowedDocuments`에서 `documentId`를 찾는다. 허용 목록에 없는 버전은 버린다 |
| 뉴스 | `search_news(corp_code, keywords, date_from, limit)` | 기사 ID, 제목, 언론사, 발행일, 요약. ③에서 다른 후보와 같이 고른다(#611) |

기간 정하기 [제안]:
- ① 해석은 시작한 기간만 남긴다. 예: 기준 시점 2025-09-30에 "2025년"은 남는다.
- 연도는 그해 네 분기로 편다. 그중 retrieval이 돌려준 분기(기준 시점까지 공시된 분기)만 쓴다. 예: 2025년 → 2025Q1, 2025Q2.
- 문장에 기간이 없으면 기준 시점 분기를 기본으로 넣는다. 이때는 공시된 최신 분기를 쓰는 것이 당연해 아래 경고를 남기지 않는다(#586).
- 사건 시기(#586): 문장에 기간이 없고 사건 낱말이 든 원문 표(8.2)가 있으면, 그 표들(허용 문서) 중 가장 이른 기간을 사건 시기로 본다. 공시된 최신 분기 표에 더해 사건 시기 표도 찾는다. 제목에 "(문서에서 찾은 사건 시기)"를 붙여 ③에 넘긴다. 사건 시기가 기본 창(8분기)보다 오래되면 `max_quarters`를 그 분기까지 늘린다(최대 40, retrieval 상한). LLM의 기억이 아니라 검색된 문서의 기간으로 정한다. 예: "SK텔레콤 앤트로픽 투자" → Anthropic 행이 처음 나오는 2023년 사업보고서 → 2023Q4 현금흐름표(연간 누적).
- 물은 분기가 모두 아직 공시 전이면 공시된 최신 분기 하나를 쓰고 경고 `"{물은 분기} 실적은 기준 시점에 아직 공시되지 않아 {쓴 분기} 자료를 씁니다."`를 남긴다. 예: 기준 시점 2025-09-30에 2025Q3을 물으면 2025Q2를 쓴다(3분기 보고서는 11월에 나온다).

계정 → MVP 패널 표 [제안] (괄호 안은 값 확인용 프리셋):

| 계정 키(`grid.ACCOUNTS`) | 분기일 때 | 연간일 때 |
|---|---|---|
| `revenue` | `plq_rev` | `pl_rev` (`perf_combo`) |
| `op_income` | `plq_op`, `plq_opm` | `pl_op`, `pl_opm` (`perf_combo`) |
| `net_income` | `kpis` | `kpis` (`kpis`) |
| `total_liabilities`, `total_equity` | `bs_le`, `bs_dr` | 같음 (`bs_le`, `stab_ratios`) |
| `current_assets`, `current_liabilities` | `bs_cur` | 같음 (`stab_ratios`) |
| `ocf`, `investing_cf`, `financing_cf` | `cf_act`(`ocf`는 `cf_fcf`도) | 같음 (`cf_act`) |
| `capex`, `ppe_depreciation`, `depreciation` | `capex`, `capex_ratio` | 같음 (`capex_combo`) |
| 문장에 "3사", "경쟁사", "업계", "타사"가 있을 때 | `peer_opm` 추가 | 같음 (`peer_opm`) |

- MVP 회사 패널은 SKT 연결 기준으로 고정되어 있다(`services/frontend/src/local/dashboard.ts`). 그래서 회사 패널은 SKT일 때만 낸다. `peer_opm`은 3사를 함께 보여 주므로 회사와 상관없이 낸다(이때만 문장에 없는 회사가 들어간다).
- 물은 기간에 분기가 있거나 올해가 들어 있으면 분기 패널을, 아니면 연간 패널을 쓴다. 손익 말고는 연간 패널만 있다.

기간 문서 [제안]:
- IR은 허용 문서 키 `ir:{DART 고유번호}:{YYYY}Q{n}`의 분기로 찾는다. 물은 분기의 IR이 없으면 그 회사의 최신 IR 분기를 쓴다.
- 공시 원문은 그 분기 끝 뒤 100일 안에 발행된 그 회사의 `dart:` 문서다(분기·반기·사업보고서).
- 허용 문서 목록 안에서만 고르므로 범위를 넓히지 않는다.
- 뉴스 기간 시작(`date_from`)은 해석한 첫 기간의 시작일에서 한 분기 앞이다. 끝은 retrieval이 기준 시점으로 자른다. [제안]
- 후보 상한: 재무표 6, 시각화 4, 문서 6, 뉴스 10. LLM에 보내는 입력 길이를 묶기 위해서다. [제안]
- 활성 데이터 판이 없으면 재무표·시각화·뉴스 후보 없이 진행하고 경고를 남긴다. 판에 임베딩 모델이 없으면 문서 후보 없이 진행한다(검토와 같은 방식).
- 뉴스는 보조 후보라, 조회가 안 되면(예전 판에 `news` 스키마가 없음, 시간 초과) 작업을 실패시키지 않고 경고 `"뉴스를 조회하지 못해 뉴스 없이 골랐습니다."`를 남긴다.
- 원문 표 검색과 문서 검색(임베딩·Chroma)이 실패해도 작업을 실패시키지 않는다(#586). 그 후보만 빼고 경고 `"원문 표를 검색하지 못해 원문 표 없이 골랐습니다."`, `"문서를 검색하지 못해 문서 검색 결과 없이 골랐습니다."`를 남긴다. 재무표·시각화는 그대로 낸다. 전에는 모델 서버 연결이 끊기면 재무표를 찾고도 카드가 0장이었다. 재무표·시각화 조회 오류는 지금처럼 작업 실패다.
- 원문 표 검색은 판(DuckDB)만 쓰므로 판에 임베딩 모델이 없어도 한다.
- 검색어(`query` + `keywords`)가 비면 문서를 찾지 않는다.

### ③ select — 카드 고르기와 이유 (LLM)

- 입력: 사용자 문장, 카드 후보 목록. 후보마다 코드가 붙인 짧은 ID(`t1`, `c1`, `d1`, `n1`), 종류, 제목 또는 계정 이름, 발행일, 짧은 내용(표는 행 이름과 값, 문서는 조각 앞부분, 뉴스는 요약)을 준다. 기사 ID 같은 카드 필드는 보내지 않는다.
- 표 후보는 사람이 읽는 말로 준다(#586). 제목은 `{회사} {분기} {재무제표}`(손익계산서·재무상태표·현금흐름표. 계정만으로 정해지지 않으면 "공시 표"), 내용은 `{계정 이름} {분기} {값}억원`이다. 원 → 억원 변환은 코드가 한다. 예: `SKT 2023Q4 현금흐름표 (문서에서 찾은 사건 시기)` / `투자활동 현금흐름 2023Q4(누적) -33,529억원`.
- 문장이 사건을 말하면 사건이 적힌 문서와 함께 사건이 숫자로 드러나는 재무 표도 고르게 한다. "(문서에서 찾은 사건 시기)" 표는 같은 표의 다른 기간보다 앞에 두게 한다(#586).
- LLM 출력(JSON 스키마로 강제):

```json
{
  "picks": [
    { "id": "t1", "reason": "3분기 영업이익 감소를 직접 보여 주는 손익계산서" },
    { "id": "d1", "reason": "해킹 대응 비용을 설명한 IR. 같은 시기 유심 교체 기사와 내용이 맞는다" }
  ]
}
```

- 규칙(지침 md에 쓴다): 카드 후보 ID만 고른다. 뉴스는 문장이 말하는 사건·배경을 직접 다룬 기사만 고르고, 공시 표·문서가 같은 내용을 보여 주면 그것을 먼저 고른다(#611). 관련 없는 후보는 고르지 않는다. 이유는 한 문장, 100자 이하이고 숫자를 새로 만들지 않는다.
- 고른 수 상한: 재무표 4, 시각화 3, 문서 3, 뉴스 3. [제안]
- 뉴스 카드는 `{ key, kind: "news", articleId, publishedDate, reason }`이다. `publishedDate`는 research가 기준 시점을 다시 확인하는 데만 쓰고 저장하지 않는다(card-plan.md P9-1). 캔버스에 같은 기사가 문서 카드(`docId: "news:{articleId}"`)로 있으면 건너뛴다. 뉴스 카드에는 연결을 만들지 않는다.

### ④ build — 배치안 만들기와 확인 (코드)

1. 후보 목록에 없는 ID와 같은 ID의 반복을 버린다.
2. 종류별 상한을 넘는 것은 LLM이 낸 순서대로 자른다.
3. 발행일이 기준 시점보다 뒤인 후보를 버린다(retrieval이 이미 거르지만 한 번 더 확인한다).
4. 이미 캔버스에 같은 자료의 카드가 있으면(같은 `tableId`, `panel`, `docId`) 그 후보를 버린다. 배치안의 임시 키는 캔버스 카드를 가리킬 수 없기 때문이다(card-plan.md P4).
5. 남은 후보에 임시 키 `p1`, `p2`…를 붙여 카드로 만든다. 필드는 후보에서 코드로 만든다. LLM 출력의 글은 `reason`에만 들어간다.
6. 비교 카드: 같은 회사, 같은 표 코드(`tableId`의 `:` 뒤)인 표 카드가 2장 이상이면 `compare` 카드 하나를 더한다. `sources`는 그 표 카드 키들이고 `reason`은 `"{회사} {기간들} 비교"`다(코드가 쓴다).
7. 연결: 문서 카드마다 같은 회사의 비교 카드에 잇는다. 비교 카드가 없으면 같은 회사의 첫 표 카드에 잇는다. 둘 다 없으면 잇지 않는다. 연결에는 `memo`를 넣지 않는다(9장 N2). [제안]
8. 비교 카드와 원본 표, 시각화와 원본 표 사이의 선은 만들지 않는다. 화면이 `sources`와 패널 출처로 자동으로 그린다(canvas-cards.md D33).

고른 카드가 하나도 없으면 성공 + `cards: []`이고 `meta.warnings`에 `"문장과 관련된 공시 표·문서를 찾지 못했습니다."`를 싣는다(K7).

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
- `meta`에는 계약의 `warnings` 말고 진단용 `droppedPicks`(버린 LLM 선택 수), `skippedExisting`(캔버스에 이미 있어 뺀 후보 수)을 더 싣는다. research는 `meta`를 그대로 저장한다.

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

## 9. 열린 것

| # | 내용 | 정할 쪽 | 상태 |
|---|---|---|---|
| N1 | 뉴스 카드. 처음에는 캔버스에 올릴 길이 없어 내지 않았다. #611에서 화면이 `GET /api/v1/documents/news:{articleId}`로 기사를 열 수 있게 되어 `news` 카드를 낸다 | backend · frontend | [결정] card-plan.md P9-1 (#611) |
| N2 | AI가 쓴 글을 선 메모에 넣지 않는다. 선 메모는 사용자 글로 저장되고, 검토 에이전트가 사용자 주장으로 읽는다(K9). 그래서 `links[].memo`를 보내지 않고, 설명은 카드 `reason`(화면에만 보임)에 둔다. 계약에서 `memo`는 선택이라 계약 변경은 없다 | 이슈 담당자 | [결정] backend·frontend에 알림 |
| N3 | 연결을 그을 곳. 계약에 메모 카드가 없어 사용자 문장 카드를 둘 수 없다. 문서 → 비교(없으면 표) 카드로 잇는다(6장 ④-7). 버린 안: backend에 `memo` 카드 종류를 더해 달라고 요청 — 세 영역 작업이 늘어난다 | 이슈 담당자 | [결정] |
| N4 | 기준 시점 입력 칸 삭제 | frontend(#528) | [결정] 반영됨 |
| N5 | 기준 시점 이후라 빠진 자료가 있을 때 사용자에게 알릴지 | frontend | [미정] |
| N6 | 시각화 패널 ID. research 재확인은 MVP 패널 ID 39개(`CardPlanCheck.DASH_PANELS`)만 통과시킨다. 로컬 실험에서 `v2:` 패널 카드가 모두 빠졌다. 그래서 MVP 패널 ID를 쓴다(6장 ②). 회사별·분기별 차트가 더 필요하면 backend에 `v2:` 패널 허용을 요청한다 | 이슈 담당자 | [결정] MVP 패널 |

## 10. 코드 위치와 시험 [제안]

```
services/agent/card_plan/
  pipeline.py        make_card_plan_pipeline(...) -> (ctx, payload) -> dict. ①~④를 차례로 부른다
  models.py          해석·후보·선택 모델
  interpret.py       ① 문장 해석과 코드 확인
  gather.py          ② 후보 찾기, 계정 → 프리셋 표
  select.py          ③ 카드 고르기
  build.py           ④ 배치안 만들기와 확인
  retrieval.py       retrieval 도구 연결
  prompts/           system.md, interpret.md, select.md
  __main__.py        로컬 실행 스크립트
  register.py        JobType.CARD_PLAN 등록(#527 머지 뒤). prediction/register.py가 불러 함께 붙인다
services/retrieval/
  stores/duckdb/news.py, agent_mcp/tools/news.py
  stores/duckdb/doc_tables.py(search_document_tables), agent_mcp/tools/doc_table_search.py   # #586
```

LLM 모델(#586): 카드 구성은 `CARD_PLAN_LLM_MODEL`, 없으면 `gpt-6.2-sol`을 쓴다. 다른 에이전트의 모델 변수(`ANALYSIS_LLM_MODEL`, `PREDICTION_LLM_MODEL`)는 따르지 않는다. 낱말 정규화와 사건 → 계정 고르기가 모델 지식에 기대기 때문이다. 로컬 실험(판 7번, "SK텔레콤 앤트로픽 투자")에서 요청 한 번은 LLM 2번, 입력 약 2,200토큰·출력 약 80토큰, 약 5초였다.

- 시험(pytest, 가짜 LLM과 가짜 retrieval): 결과가 7장 모양이다, 목록 밖 회사·계정과 기준 시점 뒤 기간을 버린다, 회사가 없으면 빈 배치안과 경고다, 후보에 없는 ID를 버린다, 후보가 비어도 다시 찾지 않는다, 캔버스에 있는 자료를 다시 내지 않는다, 같은 표 코드면 비교 카드가 생긴다, 연결에 `memo`가 없다, 상한 안이다.
- retrieval 시험: `search_news`의 기준 시점 필터, 회사 필터, 낱말 글자 그대로 찾기, 판 헤더 없음 오류.
- 로컬 실행: 예시 문장을 넣으면 배치안 JSON을 출력하는 스크립트로 실제 판에서 결과를 사람이 확인한다.

로컬 실행 방법(`services/agent`에서). retrieval을 켜 두고 `RETRIEVAL_SERVICE_BASE_URL`, `INTERNAL_API_KEY`, `OPENAI_API_KEY`를 둔다. 문서 검색까지 보려면 `--embed`와 모델 서버 주소, 허용 문서 목록 파일(`[{"document_id", "document_version_id", "doc_version"}]`)을 준다.

```
python -m card_plan "SKT 해킹 사태로 영업이익 3383억원으로 전년 동기 대비 37.07% 감소" \
  --as-of 2025-09-30 --duckdb-path duckdb/finance-7.duckdb --data-version-id 7 \
  [--embed 모델@커밋 --allowed-documents allowed.json]
```
