# 캔버스 카드 구조와 카드 사이 관계

캔버스 카드의 개념(원본·파생·설명)과 카드 사이 관계를 정리하고, 그 결정을 남긴다([이슈 #313](https://github.com/vamos-team/telescope/issues/313)).
카드 필드와 이벤트는 [API 명세](api-spec.md) 3.5·3.6, 대시보드 값은 같은 문서 4.4를 따른다. 저장·이벤트 처리·동시 편집 결정은 [`docs/backend/canvas.md`](../backend/canvas.md)에 있다.
그림은 GitHub에서 Mermaid로 그려진다.

## 1. 용어

- 캔버스에 올리는 것은 **카드**(`card`), 카드 둘을 잇는 것은 **연결**(`link`, 화면에서는 선)이라 부른다.
- 화면 라이브러리 Vue Flow의 node가 카드, edge가 연결이다. 문서·DB·API·이벤트·ai 계약은 모두 `card`·`link`를 쓰고, node·edge는 화면 코드의 Vue Flow 연결부(`components/nodes/`)에서만 쓴다.

## 2. 카드 종류와 성격

| `kind` | 화면 이름 | 내용 | 성격 |
|---|---|---|---|
| `table` | DART 재무표 | 공시 표에서 고른 행·열(`tableId`, `rows`, `cols`, `edits`) | **원본 숫자** |
| `compare` | 계정 대응 비교 | 원본 표 카드들의 계정을 맞춰 비교(`sources`) | 파생 |
| `chart` | 시각화 | 원본 표 카드로 그린 그림(`sources`) | 파생 |
| `dash` | 대시보드 | DART 값을 코드로 가공한 패널 하나(`panel`) | 파생 (원본 표 카드를 가리키지 않음, 3장) |
| `doc` | 문서 | IR·사업보고서·애널리스트 리포트·뉴스·사내 자료(`docId`). 요약·수치(`figures`)·태그 | **설명·주장** |
| `memo` | 메모 | 사용자가 쓴 글(`text`) | 사용자 글 |

근거의 기둥은 둘이다. **숫자의 근거는 `table`**, **설명·주장의 근거는 `doc`**이다. `compare`·`chart`·`dash`는 `table`의 숫자를 가공한 것이고, `doc`은 표가 말해 주지 않는 것(변화의 이유, 가이던스, 사내 예산안, 애널리스트 시각)을 담는다.

```mermaid
flowchart LR
  subgraph NUM["숫자의 근거"]
    T["table<br/>공시 표 (원본 숫자)"]
    CP["compare<br/>계정 대응 비교"]
    CH["chart<br/>시각화"]
    DA["dash<br/>대시보드 패널"]
  end
  subgraph TXT["설명·주장의 근거"]
    D["doc<br/>IR · 리포트 · 뉴스 · 사내 자료"]
  end
  M["memo<br/>사용자 글"]

  T -- "sources (저장됨)" --> CP
  T -- "sources (저장됨)" --> CH
  T -. "값의 출처 tableId (저장 안 됨, 3장)" .-> DA
  M -. "사용자가 선으로 연결" .- T
  M -. "사용자가 선으로 연결" .- D
```

## 3. 대시보드 값의 출처

대시보드 카드는 패널 ID(`panel`) 하나만 저장한다. 화면은 패널 그림만 보여 주고, 값에서 원본 표로 가는 길은 아직 화면에 없다. 분석도 패널 자체를 인용(`dash:패널#행@열`)하고, 서버는 그 대시보드 카드가 캔버스에 있는지까지만 확인한다(`docs/backend/analysis.md` A8).

다만 출처 정보는 이미 있다. retrieval의 대시보드 응답(API 명세 4.4)은 값마다 원본을 붙인다.

| 칸 | 뜻 |
|---|---|
| `tableId` | 값이 있는 공시 표. `접수번호:표 코드`(예: `20260318000532:D520000` = 2025 사업보고서 연결 현금흐름표) |
| `conceptId` | 값을 읽은 XBRL 개념 = 표의 행 |
| `period` | 기간 = 표의 열 |
| `derived.inputs[]` | 계산한 값(4분기 = 연간 − 3분기 누적)의 원본들. 이때 `tableId`는 `null` |

```mermaid
flowchart LR
  P["dash 카드<br/>CapEx·유형자산 감가상각비 (2021–2025)"] --> V["값 하나<br/>CapEx 2025 = 22,066억원"]
  V --> K["tableId 20260318000532:D520000<br/>conceptId 유형자산 취득<br/>period 2025"]
  K --> TC["table 카드<br/>2025 사업보고서 연결 현금흐름표<br/>유형자산 취득 행"]
```

**예시: CapEx·유형자산 감가상각비 (2021–2025, SKT 연결)**

| 연도 | CapEx 출처 표 | 유형자산 감가상각비 출처 표 |
|---|---|---|
| 2021, 2022 | 표 없음 (그 기간 공시에 표 묶음이 없음) | 값 없음 (`no_concept`) |
| 2023 | 2023 사업보고서 · 연결 현금흐름표 | 2023 사업보고서 · 유형자산 주석 |
| 2024 | 2024 사업보고서 · 연결 현금흐름표 | 2024 사업보고서 · 유형자산 주석 |
| 2025 | 2025 사업보고서 · 연결 현금흐름표 | 2025 사업보고서 · 유형자산 주석 |

근거 표를 모두 펼치면 표 카드 6장(표 2종류 × 사업보고서 3건)이 된다. 패널 33개를 같은 방식으로 세면(화면 목업 `local/financials.json` 기준) 다음과 같다.

| 분류 | 패널 | 원본 표 카드 수 |
|---|---|---|
| 모든 값이 표 셀로 이어짐 | `op_bridge`, `cash_bridge`, `peer_scatter`, `peer_opm`, `peer`, `pl_opex_tree`, `ins_op`, `ins_capex` | 2~9장 |
| 분기 패널 (4분기는 계산값, 원본 있음) | `plq_rev`, `plq_op`, `plq_opm`, `plq_sep` | 각 11장 |
| 연간 5년 패널 (2021~2022년은 표 없음) | `pl_*`, `bs_*`, `cf_*`(배당 제외), `cx_*`, `capex`, `capex_ratio`, `kpis`, `yoy_heat`, `opi`, `peer_rev_idx`, `peer_dr`, `peer_capex` | 3~15장 |
| 표로 풀 수 없음 | `asset`(계정별 장부금액, 차원 값), `cf_dps`·`ins_div`(배당, XBRL 밖), 손익표의 이동전화수익 행 | — |

## 4. 카드 사이 관계

카드는 회사·계정·기간이라는 공통 열쇠로 이어진다. 관계 종류는 저장하지 않고 분석에서 에이전트가 판단한다(`canvas.md` D24).

```mermaid
flowchart LR
  T["table<br/>원본 숫자"]
  DA["dash<br/>가공 숫자"]
  D["doc (IR · 리포트 · 뉴스)<br/>설명 · 주장"]
  IN["doc (사내 자료)<br/>예산"]

  T -- "① 산출 근거" --- DA
  T -- "② 수치 대조" --- D
  DA -- "③ 설명" --- D
  D -- "④ 주장 · 가이던스 검증" --- DA
  IN -- "⑤ 예산 대 실적" --- T
```

| 관계 | 양 끝 | 예 | 정하는 쪽 |
|---|---|---|---|
| ① 산출 근거 | `table` ↔ `dash` | CapEx/감가상각비 패널 ← 현금흐름표 유형자산 취득 행 | 출처(3장)로 코드가 알 수 있음 |
| ② 수치 대조 | `table` ↔ `doc` | IR "CapEx 410.2십억원" ↔ 1Q26 현금흐름표 유형자산 취득 | 같은 계정 ID(5장)면 코드가 일치·차이를 계산할 수 있음 |
| ③ 설명 | `table`·`dash` ↔ `doc` | 감가상각비 감소 ← IR "5G 투자 사이클 종료" | 사용자 (선 메모가 해석) |
| ④ 주장·가이던스 검증 | `doc` ↔ `dash` | "연간 CapEx 가이던스 2.2조 유지" ↔ CapEx 추세 패널 | 사용자. 질문 예측과 가장 가까움 |
| ⑤ 예산 대 실적 | 사내 `doc` ↔ `table`·`dash` | 사내 "2026 CapEx 예산안" ↔ 공시 CapEx 추세 | 사용자. 사내 예산 검토의 핵심 |

## 5. 공통 계정 ID

### D29. 계정 ID는 retrieval `METRICS`를 따른다

- **문제**: 같은 계정을 곳곳에서 다른 ID로 부른다. 예를 들어 영업이익은 retrieval `op`, 화면 계정 사전(`data.json` `concepts`)·문서 태그·`canvas_mapping.concept_id`·검토 지침 예시 `opi`, 질문 예측 16계정 `op_income`이다. 대시보드 태그(`opm`, `capex_ratio`, `capex_cumulative` 등)도 따로 있다.
- **선택지**: (a) 화면 사전 ID(`opi`, `da`)로 맞춤, (b) retrieval `services/retrieval/finance/metrics.py`의 `METRICS` ID(`op`, `dep`, `fee`, `A`·`L`·`E`)로 맞춤, (c) 새 사전을 만듦
- **결정**: (b). 계정 ID와 계정 → XBRL 개념 대응은 retrieval `METRICS`를 따른다. 사전은 ai(retrieval)가 관리하고 다른 영역은 읽기만 한다.
- **이유**: `METRICS`는 계정마다 XBRL 표준 계정, 회사별 예외 개념, 한글 별칭을 갖고 "회사 지정 개념 → 표준 계정 → `concept_match`" 순서로 값을 고른다. 화면용 지표 API(#265)가 이 사전을 쓰고, 에이전트용 MCP `query_financials`(#300, 미구현)도 같은 조회 함수를 쓸 예정이다. 운영 판(`finance-7`)에서 화면 사전의 회사별 계정명으로 찾으면 공시 절반 정도에서만 잡혔고(예: SKT 영업수익 13/24건), 같은 계정의 표준 개념은 전 기간에 쓰였다(`ifrs-full_Revenue` 24/24건).
- **보류 (retrieval 조회 구현 뒤 정한다)**:
  - 화면 사전에 있고 `METRICS`에 없는 계정(`opex`, `ic`, `cogs`, `eq`, `pbt`, `debt`, 특수관계자 `rp_*`)과 회사별 합산(KT 감가상각 3계정, KT 수수료 2계정)
  - 계정이 아닌 태그의 위치: 주제(`ai_dc`, `network`, `dividend`)와 지표(`opm`, `capex_ratio`, `debt_ratio`)
  - 기존 ID를 쓰는 곳의 교체: 검토 지침 태그 목록(#314, `docs/ai/analysis-agent.md` P8), 질문 예측 `TAG_ACCOUNT`, 화면 `data.json`·`dashboard.ts`, 저장된 `canvas_mapping.concept_id`

## 6. 남은 결정

| 항목 | 내용 |
|---|---|
| 대시보드 근거 표를 넣는 방식 | (a) 대시보드 카드가 출처 목록(`tableId`·`conceptId`·기간)만 갖고, "근거 펼치기"를 누를 때 표 카드를 만들어 연결한다. (b) 넣을 때 표 카드를 자동으로 만들어 접힌 묶음으로 둔다(canvas에 묶음 개념과 이벤트가 새로 필요하고, 묶음 하나가 표 카드 3~15장) |
| 표로 풀 수 없는 패널과 2021~2022년 값 | 카드에 "표 근거 없음"을 어떻게 표시할지 |
| 관계 표시 | 4장의 관계를 선 표시·자동 제안에 반영할지, 분석 입력(`canvas.links`)에 실을지(ai 계약 변경이라 #314 담당과 협의) |
| 계정 대응 비교 | 표준 계정 우선 대응, 확정(✓)의 계산 반영, 저장한 셀 목록(`cells`) 확인, 계산 위치(지금은 화면 목업 `local/server.ts`) |
