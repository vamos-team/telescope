# 공통 시각화 도구 (ChartSpec v1)

> 이슈 #406. 회사 재무 차트를 한 곳(`services/retrieval/viz/`)에서 코드로 계산해, agent와 화면이 같은 숫자·같은 모양을 받게 한다.
> 표시: **[현재]** 코드에 있음, **[제안]** 합의 전, **[후속]** 다른 이슈에서 할 일.

## 1. 왜 retrieval에 두나

자료 검색 둘러보기(#400)의 패널 계산은 프론트 TS(`services/frontend/src/local/dashboard.ts`의 `buildV2Panel`)에만 있다.
`Chart` 타입에 포맷 함수(`fmt`·`axfmt`)가 섞여 JSON으로 주고받을 수 없어, agent는 이 차트를 만들지도 읽지도 못한다.

| 안 | 판단 |
|---|---|
| ① `services/agent` 공통 모듈 | 화면이 같은 계산을 쓸 수 없다. agent가 DuckDB를 직접 열 수 없다(루트 `AGENTS.md` 3장) |
| ② retrieval에 엔진을 두고 MCP 도구 + 화면 HTTP **(채택)** | 기존 범위 헤더(`X-Scope-*`)·DuckDB 판 고정·기준 시점 필터를 그대로 쓴다. 정리·검토·예측 agent 모두 MCP로 부른다. 배포 추가 없음 |
| ③ 별도 시각화 MCP 서버 | 판 고정·권한 처리를 다시 만들어야 하고 배포가 하나 늘어난다 |

## 2. 흐름 [현재]

```
DuckDB 판 ─ stores/duckdb/grid.py(query_grid: 값·cite·접수일, 기준 시점 이후 공시 제외)
          └ viz/presets.py(프리셋 → 비율·증감·단위 환산을 코드로) → viz/spec.py(ChartSpec 검증)
                ├ /mcp            build_chart            → agent (snake_case)
                └ /internal/v1    POST /viz/chart        → research → 화면 (camelCase)
```

- 값은 재무 격자(`query_financials`와 같은 코드)에서 읽는다. 셀 근거 `cite`와 공시 접수일이 함께 온다.
- 연간 값은 4분기 누적(손익·현금흐름) 또는 연말 잔액, 분기 값은 3개월 값과 분기말 잔액이다. 3개월 값을 따로 싣지 않은 분기(현금흐름표의 2·3분기, 4분기)는 `이번 분기 누적 − 직전 분기 누적`으로 계산하고 두 원본의 근거를 단다.
- 기간은 판에 적재된 공시의 분기만 쓴다. 비교 열에만 있는 옛 기간은 나오지 않는다(화면 지표 `/financials/metrics`와 다른 점).
- 기준 시점으로 걸러 비면 빈 차트(`labels: []`)를 돌려준다. 다른 범위로 되돌리지 않는다.
- **판 단위 결과 저장(#461)**: 데이터 판은 한 번 올라가면 바뀌지 않으므로, 계산한 `ChartSpec`을 열린 판(`OpenVersion.memo`)에 `chart:{kind}:{company}:{period}:{basis}:{unit}:{as_of}` 키로 저장해 재사용한다(`peer_opm`은 늘 `consolidated`로 정규화). 화면 HTTP(`/internal/v1/viz/chart`)와 agent MCP(`build_chart`)가 같은 저장 결과를 공유한다. 결과는 판별로 분리하며, 해당 판이 상한을 넘어 퇴출되어 마지막 사용이 끝나거나 앱 종료로 판이 닫힐 때(`DataVersionStore` 퇴출·종료) 함께 삭제한다. 기준 시점처럼 값이 많은 인자로 메모리가 무한히 늘지 않도록 판당 최대 512건(LRU)으로 제한한다.

## 3. ChartSpec v1 [현재]

`services/retrieval/viz/spec.py`의 pydantic 모델이 정본이다. MCP는 snake_case, 화면 HTTP는 같은 값을 camelCase로 준다.
JSON Schema는 `services/retrieval/viz/chart_spec.schema.json`(snake_case)이고 `python -m viz.spec`(retrieval 폴더에서)로 다시 만든다. 모델과 같은지는 pytest가 확인한다.

| 필드 | 타입 | 설명 |
|---|---|---|
| `spec_version` | `1` | |
| `kind` | 프리셋 이름 | 4장 |
| `chart_type` | `kpis` \| `bars` \| `lines` \| `combo` \| `hbars` | 그리는 모양. `hbars`는 기간 하나(`labels` 1개)에 계열 하나가 가로 막대 하나이고, 계열 순서가 순위다 |
| `title`, `subtitle` | string | 코드가 만든 제목·기준 설명 |
| `companies` | string[] | `SKT`·`KT`·`LGU+` |
| `basis` | `consolidated` \| `separate` | 동종사 프리셋은 늘 `consolidated` |
| `period` | `y` \| `q` | 연간(최근 5년) · 분기(최근 8분기) |
| `unit`, `unit_label` | `eok`·`bil`·`tril`, `억원`·`십억원`·`조원` | 금액 계열의 단위. 환산은 코드가 끝냈다 |
| `as_of_date`, `data_version_id` | string \| null, number | 조회 범위. 화면 HTTP는 판 번호를 다른 화면 응답처럼 `dataset.dataVersionId`에 둔다 |
| `labels` | string[] | 기간. 연간 `2025`, 분기 `2025Q3` |
| `series[]` | 아래 | |
| `reference_lines[]` | `{ value, label, axis }` | 기준선(부채비율 100% 등) |
| `missing_count` | number | 값이 null인 점 수 |

| `series[]` | 타입 | 설명 |
|---|---|---|
| `name`, `company` | string | |
| `format` | `amount` \| `percent` | `amount`는 `unit` 단위 금액, `percent`는 % 값(150 = 150%) |
| `mark` | `bar` \| `line` | |
| `axis` | `left` \| `right` | `right`는 `combo`에서만 |
| `highlight` | boolean | 동종사 차트에서 고른 회사 |
| `points[]` | `{ value, cites[], published_date, cites_complete }` | `labels`와 같은 길이. 값 없음은 `null`(0으로 채우지 않음) |

- `cites`: 공시 표 셀 근거(`[{tableId}#r{행}c{열}]`, api-spec 1.1). 계산한 값(비율·증감·FCF·4분기)은 입력 값들의 근거를 모두 단다.
- `published_date`: 근거 공시 중 가장 늦은 접수일. agent는 이 값으로 기준 시점 규칙(agent-prediction.md 3.8)을 지킨다.
- `cites_complete`: 값을 만든 입력마다 cite가 있으면 `true`. 재무제표 표에 없는 값(주석에만 있는 유형자산 감가상각비 등)이 섞이면 `false`이고, 이때 `cites`는 일부 입력의 것뿐이다. 값은 그대로 두고 근거가 모자란다는 사실만 알린다.
- 반올림하지 않는다. 소수 자릿수·쉼표는 그리는 쪽이 정한다.
- 모델 검증: 점 수 = 기간 수, 오른쪽 축(계열·기준선)은 `combo`만, `missing_count` = null 점 수.

## 4. 프리셋 [현재]

이름은 둘러보기 패널(`V2Kind`)과 같다. 3사 XBRL 계정으로 만들 수 있는 것만 옮겼다.

| kind | 모양 | 계열 | 계산 |
|---|---|---|---|
| `kpis` | kpis | 매출·영업이익·영업이익률·당기순이익·부채비율·CapEx | 마지막 점이 대표값, 앞 점은 추이 |
| `perf_combo` | combo | 매출·영업이익(막대) + 영업이익률(선, 오른쪽) | 영업이익 ÷ 매출 |
| `margin_lines` | lines | 영업이익률·순이익률 | ÷ 매출 |
| `growth_rev_op` | bars | 매출·영업이익 성장률 | 전년 같은 기간 대비. 목록 위치가 아니라 기간 라벨(`2025`→`2024`, `2025Q3`→`2024Q3`)로 찾는다. 그 기간이 없거나 값이 0 이하면 null |
| `stab_ratios` | lines | 부채비율·유동비율, 기준선 100% | 부채 ÷ 자본, 유동자산 ÷ 유동부채 |
| `bs_le` | bars | 부채총계·자본총계 | |
| `cf_act` | combo | 영업·투자·재무활동 현금흐름(막대) + FCF(선) | **FCF = 영업활동 현금흐름 − CapEx(유형자산 취득)** |
| `capex_combo` | combo | CapEx·유형자산 감가상각비(막대) + CapEx/유형자산 감가상각비(선, 오른쪽) | 둘러보기 패널과 같은 유형자산 감가상각비(무형자산 상각 제외). 주석에만 있어 `cites_complete: false`. 주석이 음수로 적은 해가 있어 절댓값을 쓴다 |
| `peer_opm` | hbars | 3사 영업이익률 순위(마지막 기간) | 동종사는 판의 상장 대상 회사(지금 3사, 수가 바뀌면 제목·부제의 `3사`도 그 수로, #912). 각 사 연결. 값 내림차순, 값 없는 회사는 뒤. 둘러보기 '영업이익률 3사 순위'와 같은 모양 |
| `yoy_heat` | kpis | 매출·영업이익·영업이익률·당기순이익·영업활동 현금흐름·부채비율·자산총계·현금및현금성자산 | 둘러보기 '주요 지표 전년 대비 증감' 패널(#660). 계열 이름이 패널 행 이름과 같아 dash cite가 화면 행을 가리킨다. 점은 그해 값이고 전년 대비 증감은 그리는 쪽·요약 compute가 이웃한 해끼리 계산한다. 화면 HTTP는 쓰지 않고 agent(요약·검토의 대시보드 카드 펼치기)만 부른다 |

- 비율의 분모가 0 이하이거나 입력이 하나라도 없으면 null이다.
- FCF는 애널리스트 관행에 맞춰 `영업현금흐름 − CapEx`로 정했다. 프론트 둘러보기는 아직 `영업현금흐름 + 투자활동 현금흐름`이다 [후속].
- KT 연결 현금흐름표에는 유형자산만의 취득 줄이 없고 `유형자산 및 투자부동산의 취득`(회사 확장 개념)만 있다. 그래서 KT 연결 CapEx·FCF는 투자부동산 취득을 포함한다(무형자산 취득은 따로 있어 빠진다). 화면 CapEx와 같은 값이다. KT 별도는 표준 개념(유형자산의 취득)을 쓴다.
- 계정 대응은 `grid.ACCOUNTS`가 가진다. 이 작업에서 `current_assets`·`current_liabilities`·`investing_cf`·`financing_cf`·`ppe_depreciation`을 더했고, KT 확장 CapEx 개념을 연결에만 쓰도록 화면 지표와 맞췄다.

## 5. 입구 [현재]

**MCP `build_chart`** (agent). 범위는 연결 헤더(api-spec 3.1)에서만 온다.

| 인자 | 기본 | |
|---|---|---|
| `kind` | (필수) | 4장 |
| `company` | 없음 | 판의 상장 대상 회사(대상 회사 표에서 종목코드가 있는 회사, 표 없는 예전 판은 `SKT`·`KT`·`LGU+`, #912). 지금은 `SKT`·`KT`·`LGU+`. 목록 밖 회사는 MCP는 `INVALID_QUERY`, HTTP는 예전과 같은 요청 검증 `422`. `peer_opm` 말고는 필수(빠뜨리면 `INVALID_QUERY`, 다른 회사로 대신 그리지 않음) |
| `period` | `y` | |
| `basis` | `consolidated` | |
| `unit` | `bil` | agent 결과 기본 단위(십억원, api-spec 1장) |

**HTTP `POST /internal/v1/viz/chart`** (research → 화면). 본문 `{ dataVersion, asOfDate?, kind, company?, period?, basis?, unit? }`, 기본 단위 `eok`. 응답은 ChartSpec의 camelCase이고 판 번호는 `dataset.dataVersionId`다.

- 기본 단위는 입구마다 그 입구의 규칙을 따른다(MCP `bil` = agent 결과 기본, 화면 `eok` = 둘러보기 기본). 엔진(`build_preset`)에는 기본값을 두지 않는다.

## 6. agent 연결

- **정리 에이전트(`SUMMARY`, #627)** [현재]: 결과의 `summary.charts[]`(최대 2개)에 `build_chart`가 준 스펙을 싣는다([agent-summary.md](agent-summary.md) 6장 ⑤, 7.3). LLM은 코드가 만든 허용 목록(고른 카드의 회사·계정·기간)에서 프리셋을 고르기만 하고 숫자를 쓰지 않는다. 단위는 `eok`, 기간은 근거 범위로 자르고, 화면 HTTP와 같은 camelCase로 바꿔 싣는다.
- **검토 Agent** [현재, #454]: 대시보드 카드(`v2:{kind}:{company}:{period}:{basis}:{unit}`)의 kind가 4장에 있으면 `build_chart`로 다시 계산해 근거 줄(`[dash:{패널 ID}#{계열 이름}@{기간 라벨}]`, 기간 라벨은 `labels` 원문)로 읽는다. 4장 밖 패널만 `DASH_NOT_SUPPORTED`로 건너뛴다. 세부는 agent-analysis.md 6장 ①.

## 7. 남은 일 [후속]

- 프론트: `SvgChart`가 ChartSpec을 그대로 그리게 하고 둘러보기 패널을 `POST /viz/chart`로 옮긴다. FCF 산식 맞추기(frontend 이슈).
- backend: research가 `/viz/chart`를 중계(backend 이슈).
- SK브로드밴드는 이번 범위에서 제외했다(3사).

## 8. 확장 원칙 [제안]

- 공통으로 고정하는 것은 스펙·검증·숫자 계산과 근거 부착이다. agent는 어떤 차트를 그릴지(회사·지표·기간·모양)만 고르고 숫자는 만들지 않는다.
- 프리셋은 더 늘리지 않는다. 정리 Agent(#316) 설계에서 실제로 필요한 차트가 나오면, 계정과 계산식을 받아 스펙을 만드는 범용 도구 하나로 넓힌다. 프리셋은 그 도구의 고정된 입력 묶음이 된다.
- 둘러보기의 나머지 패널(`op_bridge`·`cash_bridge` waterfall, `opex_donut`, `yoy_heat`, 표)은 쓰는 곳이 생길 때 옮기고, 그때 `chart_type`에 모양을 더한다.
