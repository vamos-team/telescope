# 공시 표·재무 지표 조회 (#266)

## 범위

화면은 research의 GET API를 호출한다. research는 JWT를 확인하고 PostgreSQL에서 활성 `DataVersion`을 선택한 뒤 retrieval의 내부 POST API를 호출한다. retrieval이 해당 DuckDB 판을 읽는다. backend는 DuckDB·ChromaDB를 직접 열지 않는다.

이번에는 조회 연결을 우선한다. 기존 화면의 비율·합계·증감 계산은 유지하고, 분석·질문·보고서가 함께 쓰는 공통 계산은 후속으로 분리한다. 연간 − 3분기 누적으로 Q4를 구하는 기존 retrieval 계산과 `derived.inputs`는 그대로 전달한다.

## 호출 계약

| 화면 → research | research → retrieval | 내부 요청 |
|---|---|---|
| `GET /api/v1/filings/tables/{tableId}` | `POST /internal/v1/filings/tables/{tableId}` | `{ dataVersion }` |
| `GET /api/v1/filings/search?q=` | `POST /internal/v1/filings/search` | `{ dataVersion, q, limit: 20 }` |
| `GET /api/v1/dashboard?companies=&metrics=&from=&to=` | `POST /internal/v1/financials/metrics` | `{ dataVersion, companies, metrics, from, to }` |
| `POST /api/v1/dashboard/charts` | `POST /internal/v1/viz/chart` | `{ dataVersion, kind, company, period, basis, unit }` (#452) |
| `GET /api/v1/financials/metrics?companies=&metrics=&from=&to=` (#540) | `POST /internal/v1/financials/metrics` | 대시보드와 같음(`companies`·`metrics` 필수) |
| `GET /api/v1/documents/search?q=&limit=&corpCode=` (#539) | `POST /internal/v1/documents/search` (#568) | `{ dataVersion, asOfDate, embed, q, limit, corpCode?, documents }` |
| `GET /api/v1/financials/metrics/keys` (#540) | `GET /internal/v1/financials/metrics/keys` (#568) | 없음 |

- 요청·응답 필드는 camelCase다. 내부 인증은 `X-Internal-Api-Key`, 추적은 `X-Request-ID`를 쓴다.
- `dataVersion`은 `{ id, duckdbPath }`다. 파일 키는 `DataVersion.filePath`에서 가져오며 화면이 지정할 수 없다. 활성 판은 요청마다 한 번만 선택하며 HTTP 호출 중에는 DB 트랜잭션을 유지하지 않는다.
- 조회 중 활성 판이 바뀌어도 같은 요청은 처음 선택한 판을 쓴다. retrieval 응답의 `dataset.dataVersionId`가 요청과 다르면 거절한다. 요청 간 고정이나 캔버스의 과거 판 재생은 이번 범위에 없다.
- 화면용 공용 자료 조회에는 기준 시점을 보내지 않는다. 분석 도구의 `asOfDate`·허용 문서 검사는 별도 계약으로 강제한다.
- 기본 회사는 SKT·KT·LGU+ 3사다. retrieval의 4사 기본값을 그대로 쓰지 않는다(#305 최신 합의). SK브로드밴드는 이름 또는 DART 번호 `00243988`로 명시 요청한다.
- `companies`·`metrics`는 CSV를 배열로 바꾸고 공백·중복을 정리한다. 빈 항목은 거절한다. 회사·지표 ID는 retrieval이 검증한다.
- 기간은 `yyyy` 또는 `yyyyQ1`~`yyyyQ4`다. 연간 경계는 해당 연도의 분기를 포함한다. 예: `from=2025&to=2025Q1`은 유효하고 `from=2026&to=2025`는 거절한다.

## 응답

화면 필드는 `docs/frontend/api-spec.md` 4.1·4.2·4.4를 따른다. 표·지표 객체는 `ApiResponse`로 한 번 감싼다. 검색의 내부 응답 `{ data: [...], dataset: ... }`는 배열만 꺼내 감싸므로 화면의 `data`는 배열이다.

- `values`는 숫자형 정밀도(BigDecimal)를 유지해 전달하며 `null` 셀을 0으로 바꾸지 않는다. 단위·원본 부호·행 번호도 바꾸지 않는다.
- `rowKey`·`negated`는 retrieval이 제공할 때 보존한다. `negated`는 표시용이며 research가 값에 적용하지 않는다.
- 지표의 `missing.reason`, 부문별 `member`, Q4 계산의 `derived`·원본 `inputs`를 보존한다. 계산값의 `tableId: null`도 유지한다.
- `dataset.version`은 적재기 버전(`filing.loader_version`), `dataset.dataVersionId`는 DuckDB 파일 판 번호다. 서로 덮어쓰지 않는다.
- 정상적인 빈 검색 결과는 `200 data: []`다. 활성 판 없음·연결 장애·틀린 계약은 빈 정상 응답으로 숨기지 않는다.

## 오류 변환

| 내부 응답·상태 | 화면 응답 |
|---|---|
| `404 TABLE_NOT_FOUND` | `404 C002` |
| `410 TABLE_GONE` | `410 F001`, `data: { tableId, supersededBy }` |
| `422 INVALID_QUERY` | `400 C001` |
| `422 INVALID_DATA_VERSION` | `500 C999` (research가 보낸 계약 오류) |
| 내부 `401`·`403` | `500 C999` (서비스 인증 오류, 사용자의 재로그인 문제로 바꾸지 않음) |
| `DATA_VERSION_NOT_FOUND`·다운로드 실패·시간 초과·`5xx` | `503 F002` (분석 당시 차트의 `DATA_VERSION_NOT_FOUND`만 `410 F003`, #482) |
| 빈 응답·잘못된 JSON·필수 구조 누락·판 번호 불일치 | `503 F002` |
| 활성 판 없음·빈 파일 키·조회 연결 꺼짐 | `503 F002` |

상태와 오류 코드를 함께 확인한다. 내부 경로·키·예외 원문은 화면 응답에 넣지 않는다. 다른 판이나 가짜 자료로 대신 읽지 않는다. 정정본을 자동 선택하지 않으며 `supersededBy`가 없으면 `null`로 알린다.

## 회사 재무 차트 중계 (#452)

retrieval의 공통 시각화 API(`docs/ai/visualization.md` 3~5장)를 화면에 그대로 전달한다. 차트 계산·단위 환산·근거 부착은 retrieval이 하고, research는 활성 판을 붙이고 인자를 검증만 한다. agent의 `build_chart`와 같은 계산·같은 스펙(ChartSpec v1)이다.

- 요청 본문 `{ kind, company?, period?, basis?, unit? }`. 값은 retrieval의 목록과 같다(`kind` 프리셋 10종(`yoy_heat` 주요 지표 전년 대비 증감은 #683에서 더함, 지표 타일과 같은 표 모양 `chartType: kpis`), `company` `SKT`·`KT`·`LGU+`, `period` `y`·`q`, `basis` `consolidated`·`separate`, `unit` `eok`·`bil`·`tril`). 틀린 값은 retrieval을 부르기 전에 `400 C001`로 거절한다.
- 빠지거나 빈 문자열인 `period`·`basis`·`unit`은 화면 기본값 `y`·`consolidated`·`eok`으로 채워 보낸다. `company`는 `peer_opm` 말고는 필수이고, 빠지면 `400 C001`이다(다른 회사로 대신 그리지 않음).
- 기준 시점(`asOfDate`)은 화면에서 받지 않는다. 화면용 공용 조회 규칙(위 호출 계약)과 같다. 단, 검토 근거를 열 때 `analysisId`를 주면 서버가 그 분석의 판·기준 시점을 붙인다(아래 "분석 당시 차트").
- 응답은 retrieval의 camelCase ChartSpec을 그대로 `ApiResponse`로 감싼다. 점의 `null` 값, `cites`, `publishedDate`, `citesComplete`, 계열 이름을 바꾸지 않는다. 숫자는 BigDecimal로 받아 정밀도를 유지한다.
- 응답 검증: `specVersion`이 `1`, `dataset.dataVersionId`가 요청 판과 같고, `kind`가 요청과 같고, 계열마다 점 수가 `labels` 수와 같아야 한다. 필수 필드(`title`·`unit`·`companies`·계열 `name`·`format`·`mark`·점 `cites`·`citesComplete`)가 빠져도 `503 F002`다. 점 `value`·`publishedDate`의 `null`은 정상이다.
- 오류 변환은 위 표를 따른다. retrieval의 `422 INVALID_QUERY`(회사 누락 등)는 `400 C001`이다.
- 대시보드 지표(`GET /api/v1/dashboard`)와 달리 research는 결과를 저장하지 않는다. 화면이 차트마다 부른다. 대신 retrieval이 판마다 계산한 차트를 메모리에 저장해 다시 쓴다(#461, PR #462, `docs/ai/visualization.md` 2장). 저장은 retrieval 파드마다 따로라, 판이 바뀐 뒤나 요청이 다른 파드로 가면 첫 계산을 다시 한다.
  - **바뀜(#754):** 둘러보기 차트(분석 번호 없음)는 research도 판과 요청 값으로 저장하고, 새 판이 켜지면 `DashboardWarmer`가 기본 차트를 미리 받는다. 아래 "대시보드 결과 저장과 미리 계산" 절. 분석 차트(분석 번호 있음)는 지금처럼 저장하지 않는다.

## 실행 설정

| research 환경변수 | 값·기본값 |
|---|---|
| `RETRIEVAL_SERVICE_MODE` | `disabled`(기본) 또는 `http` |
| `RETRIEVAL_SERVICE_BASE_URL` | retrieval 내부 HTTP 주소, `http` 모드 필수 |
| `INTERNAL_API_KEY` | retrieval이 검증하는 내부 키, `http` 모드 필수 |
| `RETRIEVAL_CONNECT_TIMEOUT` | `2s` |
| `RETRIEVAL_READ_TIMEOUT` | `60s` (처음 쓰는 판의 S3 다운로드 고려) |
| `RETRIEVAL_MAX_CONCURRENT` | `50` (동시에 보내는 요청 수) |
| `RETRIEVAL_MAX_WAIT` | `2s` (자리를 기다리는 시간) |

**동시 요청 수 제한 (#404):** research는 retrieval에 동시에 50개까지만 요청한다. 자리가 없으면 2초 기다린 뒤 `503 F002`로 거절한다. 기다리는 요청도 50개까지이고, 넘치면 바로 거절한다. retrieval이 멈춰도 공시와 상관없는 기능은 계속 동작하게 하려는 것이다.

| 후보 | 판단 |
|---|---|
| **(a) research가 동시 요청 수를 제한** (선택) | 요청 처리 자리 200개 중 일부만 쓴다. 영향이 공시 조회에만 있다 |
| (b) 응답 대기 시간(60초)을 줄임 | 새 판을 처음 열 때 걸리는 시간이 필요해 줄이기 어렵다 |
| (c) 가상 스레드 사용 | 서버 전체의 동작이 바뀌고, CPU 0.7코어에서는 막히는 코드 하나가 전체를 멈출 수 있다 |

`http` 모드의 주소·키 누락, 잘못된 주소·모드, 양수가 아닌 timeout은 기동 시 실패한다. `disabled`에서는 앱은 기동하지만 조회 API는 `503 F002`로 응답한다. 샘플 재무 자료를 반환하지 않는다.


운영은 `infra/k8s/research.yaml`에 `RETRIEVAL_SERVICE_MODE=http`와 주소가 설정돼 있다.

## 대시보드 결과 저장과 미리 계산 (#396)

retrieval이 재시작하거나 새 데이터 판이 켜진 직후에는 첫 조회가 오래 걸린다. 로컬 측정(만든 데이터 127MB, CPU 0.5코어)에서 대시보드는 데이터 파일이 메모리에 있으면 0.5초, 없으면 6초였다. 공시 검색 색인을 만드는 중이면 18~20초를 기다렸다.

| 후보 | 판단 |
|---|---|
| **(a) research가 판마다 결과를 저장하고 미리 부른다** (선택) | 판의 숫자는 바뀌지 않아 안전하다. 사용자가 첫 계산을 기다리지 않는다. 새 라이브러리가 필요 없다 |
| (b) Redis에 저장한다 | research가 1대이고 저장할 결과도 하나뿐이라 서버 메모리로 충분하다. Redis를 쓰면 설치·운영할 서버와 장애 지점이 하나 늘어난다. 여러 대로 늘려도 각자 저장하므로 그대로 동작한다 |
| (c) retrieval CPU를 늘린다 | 첫 계산이 빨라지지만 없어지지는 않는다. 인프라 자원이 필요하다 |
| (d) 브라우저에 저장한다 | 사람마다 첫 조회를 기다린다 |

- **저장하는 곳:** research 서버의 메모리(`DashboardService`). 라이브러리 없이 Java 기본 기능(`AtomicReference`, `CompletableFuture`)을 쓴다.
- **저장하는 것:** 화면이 쓰는 기본 조회(회사·지표를 고르지 않음)의 최신 판 하나. 전체 기간을 저장하고 기간은 research가 거른다. 공시 검색 결과는 저장하지 않는다.
- **바뀌는 때:** 새 데이터 판이 켜지면 새 결과로 바꾼다. 시간이 지나 만료되지는 않는다. 서버를 재시작하면 사라지고 시작할 때 다시 준비한다.
- **동시 요청과 실패:** 첫 조회가 겹치면 한 번만 조회하고 함께 기다린다. 실패는 저장하지 않아 다음 요청이 다시 시도한다.
- **미리 부르기:** `DashboardWarmer`가 30초마다 활성 판이 바뀌었는지 보고, 바뀌었으면 대시보드와 공시 검색을 한 번씩 부른다. 서버를 시작할 때도 같다.
- **다시 볼 때:** 사람마다 다른 결과를 저장하거나, 저장할 결과가 많아져 서버 메모리가 부담되면 Redis를 다시 검토한다.
- **한계:** retrieval만 재시작하면 공시 검색은 첫 검색 때 색인을 다시 만든다. 대시보드는 저장한 결과가 있어 영향이 없다.

**둘러보기 차트 저장과 미리 받기 (#754)**

배포 지표(2026-12-10, 최근 12시간)에서 지표 값(`GET /api/v1/dashboard`)은 중앙값 0.009초·p99 0.022초로 위 저장이 잘 동작했다. 차트(`POST /api/v1/dashboard/charts`)는 중앙값 0.018초인데 p90 9.0초·p99 23.4초였다. retrieval이 차트를 파드마다 따로 저장해(파드 2개) 판이 바뀐 뒤 패널마다 처음 연 사용자가 판 파일 다운로드와 계산을 기다렸고, 처음 열 때 패널 요청이 한꺼번에 가 retrieval 조회 자리(파드당 2개)에 줄을 섰다.

| 후보 | 판단 |
|---|---|
| **(a) research가 둘러보기 차트도 판·요청 값으로 저장하고, 새 판이 켜지면 기본 차트를 미리 받는다** (선택) | 지표 값과 같은 방식이라 새 장치가 없다. 같은 패널의 두 번째 사용자부터 retrieval을 거치지 않고, 파드마다 같은 계산을 겹쳐 하지 않는다. 미리 받기로 03:00 적재 뒤 첫 사용자도 기다리지 않는다 |
| (b) retrieval이 파드가 뜰 때·새 판을 알 때 판 파일을 미리 받는다 | 첫 다운로드는 없어지지만 계산·대기열은 남는다. retrieval(ai)·infra 작업이라 따로 논의한다 |
| (c) 화면이 패널을 차례로 부른다 | 대기열은 줄지만 첫 사용자가 기다리는 시간은 그대로다 |

- **저장하는 것:** 분석 번호가 없는 차트 요청. 키는 판 번호 + 요청 값(`kind`·`company`·`period`·`basis`·`unit`). 분석 차트는 판·기준 시점이 분석마다 달라 저장하지 않는다.
- **바뀌는 때·동시 요청·실패:** 지표 값과 같다. 새 판이면 통째로 새로 받고, 같은 때 온 같은 요청은 한 번만 보내며, 실패는 저장하지 않는다.
- **크기:** 요청 값은 정해진 목록 안이라(프리셋 10종 × 회사 × 기간 × 기준 × 단위) 한 판에 최대 수백 건이다. 만료를 두지 않는다.
- **미리 받는 것:** 화면 둘러보기 기본값과 같은 42건. 회사 3곳(SKT·KT·LGU+) × 연간·분기, 연결·억원이고, 연간 전용 프리셋 6종(`kpis`·`stab_ratios`·`bs_le`·`cf_act`·`capex_combo`·`peer_opm`, 화면 `chartSpec.ts` `ANNUAL_ONLY`와 같음)은 연간 하나다. 다른 단위·기준은 사용자가 열 때 받는다.
- **미리 받는 방법:** 지표 값·공시 검색 준비가 끝난 뒤 한 번에 하나씩 받는다. retrieval 조회 자리를 사용자 요청과 나눠 쓰기 위해서다. 받지 못한 차트는 건너뛰고 사용자가 열 때 받는다. 판마다 한 번이라 배치 스케줄러 스레드(3개) 하나를 1~2분 쓰고, 나머지 예약 작업은 다른 두 스레드로 돈다.
- **화면 목록이 바뀌면:** `DashboardWarmer.BROWSE_*`를 화면(`SourcePanel.vue` 둘러보기 기본값, `chartSpec.ts` `SPEC_KINDS`·`ANNUAL_ONLY`)과 함께 고친다.

## retrieval의 조회 속도와 메모리 (#402, #426)

retrieval은 CPU 0.5코어, 메모리 1Gi이고 DuckDB 메모리 한도는 판마다 256MB다. 여러 조회가 겹치면 메모리 부족 오류가 났다.

| 결정 | 이유 | 버린 안 |
|---|---|---|
| DB 조회를 한 번에 하나씩 실행한다 | 1개, 2개, 4개 모두 오류가 없었고 1개가 가장 빨랐다 | 제한 없이 실행: 같은 시험에서 오류 30건 |
| 10초 넘게 기다린 조회는 `503`으로 거절한다 | 끝없이 기다리면 처리 자리가 모두 차서 상태 확인(`/health`)도 막히고 파드가 재시작될 수 있다 | 5초: 재시작 직후의 정상 요청까지 거절됐다 |
| 표 하나를 조회할 때 그 공시의 데이터만 읽는다 | 다른 공시까지 읽으면 표 몇 개만 함께 조회해도 한도를 넘긴다 | 메모리 한도 늘리기: 이전 데이터 판도 함께 열려 있어 서버 메모리를 넘길 수 있다 |
| 검색 색인은 재무제표 데이터만 한 번에 읽어 만든다 | 공시마다 따로 읽으면 수십 초가 걸린다 | 주석까지 한 번에 읽기: 메모리 한도를 넘긴다 |

- 로컬에서 운영과 같은 제한과 만든 데이터 250MB로 쟀다. 운영에서는 재지 않았다.
- 화면과 분석 에이전트가 같은 자리를 나눠 쓴다. 대시보드가 몰리면 분석 조회도 기다리거나 거절될 수 있다.
- 설정은 `services/retrieval/README.md`에 있다(`DUCKDB_MAX_QUERIES`, `DUCKDB_MAX_WAIT_SECONDS`).

**그 뒤 바뀐 운영 설정.** 위 표는 결정할 때의 기록이다. 코드 기본값(동시 조회 1개, 대기 10초)은 그대로이고, 운영은 `infra/k8s/retrieval.yaml`·`retrieval-hpa.yaml`에서 아래처럼 바꿨다.

| 항목 | 결정할 때 | 지금 운영 | 바꾼 곳 |
|---|---|---|---|
| CPU·메모리 상한 | 0.5코어, 1Gi | 1코어, 2.5Gi | #446 |
| DuckDB 메모리 한도(판마다) | 256MB | 512MB | #446 |
| 판마다 동시 조회 | 1개 | 2개 | #446 |
| 자리 대기 상한 | 10초 | 30초 | #466 |
| 파드 수 | 1개 | 2~3개 자동 확장 | #471 |

- 대기 상한은 공통 차트(#452)를 둘러보기에서 9개 동시에 부르면서, 캐시가 빈 첫 요청이 10초를 넘겨 `503`이 난 뒤 응급 조치로 올렸다(#466).
- 30초는 **자리와 캐시 계산을 기다리는 시간**의 상한이다. 판을 처음 열 때의 S3 다운로드와 SQL 실행 시간은 여기에 들어가지 않고 따로 제한하지 않는다. 그래서 요청 하나의 전체 시간은 30초를 넘을 수 있고, research의 요청 처리 자리도 그만큼 묶인다.
- research 읽기 타임아웃(60초)보다 먼저 끝난다고 보장할 수 없다. 예를 들어 판을 여는 데 45초가 걸린 뒤 자리를 기다리면, retrieval이 끝나기 전에 research가 시간 초과로 끊고 `503 F002`를 준다. 화면은 다시 시도하면 되고, 그때는 판이 이미 열려 있어 빠르다.
- 차트용 대기 시간을 따로 두는 등의 코드 수정은 retrieval 담당이 정할 일로 남아 있다(#466).

## 공시·IR 원문과 원문 주석 표 조회 [현재] (#436)

문서 카드에서 원문을 펼쳐 읽고(#400), XBRL 주석이 없는 공시의 주석 표를 여는(#433) 조회다.

### 화면 → research

| 경로 | `ApiResponse.data` |
|---|---|
| `GET /api/v1/documents/{id}/units` | 원문 목록 `[{ unitId, title, page }]`. 공시는 절, IR은 쪽 하나가 한 단위다 |
| `GET /api/v1/documents/{id}/units/{unitId}` | 본문 `{ unitId, title, page, text, tableIds }` |
| `GET /api/v1/filings/document-tables/{tableId}` | 원문 표 `{ tableId, title, unit, origin, rows }`. `rows`는 원문 글자 그대로의 행·열 |

- `unitId`는 `s12`(공시 절), `p3`(IR 쪽)처럼 짧은 값이다. 저장된 값은 `dart:20260318000532#s12`이고 앞부분은 retrieval이 붙인다.
- `tableId`는 `dart:20251114000001#t12` 형식이다. `#`이 있어 주소에 넣을 때 인코딩한다(`%23`).
- `GET /api/v1/filings/tables`(주석 번호로 찾기) 응답에 `source`(`xbrl`, `doc`)와 `origin`(`code`, `vlm`)이 함께 온다. `doc`이면 위의 원문 표 경로로 연다. 두 값은 retrieval이 보낼 때만 있다(#433).
- 사용자가 올린 문서는 저장된 원문이 없어 목록이 비어 있다. 캔버스 권한은 `GET /documents/{id}`와 같이 확인한다.
- 없는 문서·단위·표는 `404 C002`, retrieval 장애는 `503 F002`다.

### research → retrieval

| 경로 | 본문 | 응답 |
|---|---|---|
| `POST /internal/v1/documents/units` | `{ docVersion }` | `{ data: [{ unitId, title, page }] }` |
| `POST /internal/v1/documents/unit` | `{ docVersion, unitId }` | `{ unitId, title, page, text, tableIds }` |
| `POST /internal/v1/documents/table` | `{ dataVersion, tableId }` | `{ tableId, title, unit, origin, rows, dataset }` |

원문은 ChromaDB `document_units`에서, 원문 표는 DuckDB `doc.doc_table`에서 읽는다.

### 정한 이유

| 결정 | 이유 | 버린 안 |
|---|---|---|
| 원문 표는 공시 표와 다른 경로로 준다 | 원문 표의 숫자는 검산하지 않았다. 같은 모양으로 주면 화면이 검산한 숫자처럼 쓸 수 있다 | `GET /filings/tables/{tableId}`가 둘 다 받기 |
| 문서의 최신 버전 원문을 준다 | `GET /documents/{id}`와 같은 버전이다. ChromaDB는 이전 버전을 지우지 않아, 정정된 문서의 카드도 열린다 | 활성 판에서 오늘 유효한 문서만 열기 |
| 목록과 본문을 나눈다 | 사업보고서는 절이 많고 길다. 펼친 부분만 받는다 | 문서 전체를 한 번에 주기 |

### 확인할 것

- frontend: 원문 표를 글자 그대로의 격자로 보여 줘도 되는지

## 분석 당시 차트 [현재] (#482)

검토 결과의 대시보드 근거(`[dash:{패널 ID}#{계열}@{기간}]`)는 분석을 시작할 때의 판과 기준 시점으로 계산한 값이다. 근거를 열 때 최신 판으로 그리면 판이 바뀌거나 정정공시가 들어온 뒤 다른 값이 보인다. 그래서 차트 중계에 분석 번호를 받아, 그 분석 당시의 판·기준 시점으로 그린다. 화면은 근거를 누르면 별도 미리보기 창에 이 차트를 띄운다(#483).

- 요청: `POST /api/v1/dashboard/charts` 본문에 선택 값 `analysisId`(양수, 아니면 `400 C001`)를 더한다. 나머지 인자와 응답 모양은 위 "회사 재무 차트 중계"와 같다.
- 범위: 서버가 분석(`analysis_run`)의 `dataVersionId`·`asOfDate`를 찾아 retrieval `POST /internal/v1/viz/chart` 본문에 `dataVersion`과 `asOfDate`(yyyy-MM-dd)로 싣는다. 화면은 판·기준 시점을 보내지 않는다. 판 파일 위치는 DB의 판 기록에서만 온다.
- 권한: 그 분석이 속한 캔버스의 보기 권한 이상(`analysis.md` A6). canvas 서비스에 물어본다.
- `analysisId`가 없으면 지금처럼 활성 판, 기준 시점 없음이다.

| 상황 | 화면 응답 |
|---|---|
| 분석이 없음 | `404 C002` |
| 분석이 속한 캔버스를 볼 권한이 없음 | `403 K001` |
| 분석에 판이 없음(판 없이 시작한 분석), 판 기록이 없음, 판 파일이 저장소에 없음(`422 DATA_VERSION_NOT_FOUND`) | `410 F003` |
| 조회 서버 일시 장애·시간 초과·응답 계약 오류 | `503 F002` |

### 결정 기록

| 결정 | 이유 | 버린 안 |
|---|---|---|
| 화면은 `analysisId`만 보내고 서버가 판·기준 시점을 찾는다 | 범위는 서버가 강제한다(`AGENTS.md` 4장). 권한도 분석의 캔버스로 함께 확인한다 | 화면이 `dataVersionId`·`asOfDate`를 보냄: 아무 판·기준 시점이나 요청할 수 있다 |
| 분석 당시 판을 열 수 없으면 `410 F003`으로 따로 알린다 | 분석 당시 판은 지워지면 다시 시도해도 열리지 않는다. 일시 장애(`F002`, 다시 시도)와 나눠야 화면이 재시도를 안내하지 않는다 | `503 F002` 그대로: 영구 상태를 "잠시 후 다시 시도"로 안내한다 |
| 어떤 오류에도 최신 판으로 대신 그리지 않는다 | 근거와 다른 값을 보여 주는 문제가 그대로 다시 생긴다 | 최신 판으로 대신 그리기 |
| `DATA_VERSION_NOT_FOUND`는 클라이언트에서 별도 예외로 구분하되 코드는 `F002`로 둔다 | 활성 판 조회(둘러보기·공시 표 등)는 지금처럼 `F002`이고, 분석 당시 차트만 `F003`으로 바꾼다 | 모든 조회에서 `F003`: 활성 판은 다음 적재로 다시 생길 수 있어 영구 상태가 아니다 |

- 지금은 판 파일을 지우는 정책이 없어(`AGENTS.md` 7장 미정) `F003`은 주로 판 없이 시작한 분석에서 나온다.
- 구현: `DashboardService.chart`, `AnalysisService.chartScope`, `HttpRetrievalClient`(`RetrievalVersionNotFoundException`), `ErrorCode.ANALYSIS_FINANCIAL_DATA_GONE`.

## 계정별·분기별 재무 수치 공개 조회 (#540)

### 정한 것

| 정할 것 | 후보 | 선택과 이유 | 버린 대안 |
|---|---|---|---|
| 수치 조회 경로 | (a) 기존 `GET /api/v1/dashboard`를 공개 경로로 안내 (b) 새 경로 `GET /api/v1/financials/metrics`를 얇게 추가 | **(b)** — 대시보드 경로는 화면용이라 회사·계정을 생략하면 3사·전체 계정을 채운다. 공개 조회는 클라이언트가 고른 것만 받도록 둘 다 필수로 둔다. 계산·판 선택·오류 변환은 `DashboardService`를 그대로 써서 코드가 겹치지 않는다 | (a): 화면 기본값이 공개 계약에 섞인다 |
| 계정 키 목록의 출처 | (a) research에 키 목록을 복사 (b) retrieval에 내부 경로를 두고 research가 전달 | **(b)** — 키 사전(`METRICS`)이 retrieval 한 곳에만 있어야 키가 늘 때 어긋나지 않는다 | (a): 두 곳을 함께 고쳐야 한다 |

### retrieval 계약 (#568)

`GET /internal/v1/financials/metrics/keys`(내부 키 필요, 판 없음) →

```json
{ "keys": [
  { "id": "rev", "name": "매출(영업수익)", "kind": "flow", "quarterly": true, "separateFor": ["SKT"] },
  { "id": "dps", "name": "주당 배당금", "kind": "none", "quarterly": false, "separateFor": [] }
] }
```

- `METRICS`의 순서 그대로, 모든 키를 싣는다(`kind: none`도 포함해 클라이언트가 값이 오지 않는 키를 알게 한다).
- `separateFor`는 회사 표시 이름(`SKT` 등)으로 준다(고유번호가 아니라 `companies` 쿼리에 그대로 쓸 수 있게).
- research는 목록이 비었거나 `id`·`name`·`kind`가 없거나 `separateFor`에 빈 값이 있으면 `F002`로 본다. 모르는 필드(`aliases` 등)는 무시한다. 내부 인증 실패(`401`)는 다른 retrieval 조회와 같이 `500 C999`다(설정 오류).
- 판을 열지 않는다. 키 사전은 코드에 있어 판과 상관없다.

## 공용 문서 내용 검색 (#539)

### 정한 것

| 정할 것 | 후보 | 선택과 이유 | 버린 대안 |
|---|---|---|---|
| 검색 범위를 정하는 쪽 | (a) retrieval이 판만 받고 저장소 전체에서 찾음(이슈 첫 안 "`ScopedRequest` 그대로") (b) research가 활성 판의 공용 문서 목록(문서 버전 번호 → 내용 버전)과 임베딩 모델을 함께 보냄 | **(b)** — ChromaDB에는 내용 버전마다 조각이 쌓이고 지우지 않아, 판만으로는 지난 판의 문서까지 섞인다. 허용 문서는 research(PostgreSQL)만 안다. 분석 도구(`search_documents`)도 같은 방식으로 허용 키를 받는다 | (a): 범위를 서버가 강제하지 못한다 |
| 기준 시점 | (a) 없음 (b) 오늘 | **(b)** — 저장소 검색이 발행일 상한을 필수로 받는다. 공개 조회라 캔버스 분기가 없어 오늘까지 발행된 문서로 둔다 | — |
| 허용 문서가 없을 때 | (a) retrieval에 빈 목록으로 보냄 (b) 부르지 않고 빈 결과 | **(b)** — 결과가 같고 호출을 아낀다. 전체 문서로 되돌리지 않는다 | — |
| 응답 | (a) retrieval 결과 그대로 (b) research 문서 번호를 붙이고 허용 목록 밖 조각은 버림 | **(b)** — 클라이언트가 문서 번호로 원문을 바로 열 수 있다. retrieval이 범위를 넓혀도 내보내지 않는다. 문서 버전 번호가 같아도 내용 버전(`docVersion`)이 허용한 것과 다르면(지난 판 조각) 버린다. 내용 버전 같은 내부 키는 빼고 빠진 문서는 수만 준다 | (a): 문서를 열려면 다시 찾아야 한다 |

### retrieval 계약 (#568)

`POST /internal/v1/documents/search`(내부 키 필요) 요청:

```json
{ "dataVersion": { "id": 7, "duckdbPath": "duckdb/finance-7.duckdb" },
  "asOfDate": "2026-12-07", "embed": "model@rev",
  "q": "해킹 대응 비용", "limit": 8, "corpCode": "SKT",
  "documents": [ { "documentVersionId": "88", "docVersion": "ir:00159023:2025Q4@a1b2c3" } ] }
```

- `q`를 model-server `/embed`로 벡터로 바꿀 때 `embed`(판의 `모델@커밋`)를 쓴다. 저장된 조각의 모델과 다르면 오류로 답한다(`EmbedMismatch`).
- 검색은 `DocumentStore.search(벡터, documents를 {documentVersionId: docVersion}으로, embed, asOfDate, limit, corpCode)` 그대로다. `corpCode`는 없으면 본문에 싣지 않는다.

응답(MCP `DocumentHits`를 camelCase로):

```json
{ "asOfDate": "2026-12-07",
  "hits": [ { "documentVersionId": "88", "docVersion": "ir:00159023:2025Q4@a1b2c3", "documentKey": "ir:00159023:2025Q4",
              "company": "SKT", "docType": "IR", "period": "2025Q4", "publishedDate": "2026-02-05",
              "unitId": "p3", "page": 3, "section": null, "tableIds": ["ir:00159023:2025Q4:t1"],
              "text": "…", "score": 0.82, "cite": "[doc:88]" } ],
  "missingDocuments": [ { "documentVersionId": "90", "docVersion": "dart:…@…" } ],
  "dataset": { "dataVersionId": 7 } }
```

- research는 `dataset.dataVersionId`가 요청과 다르거나 `hits`·`missingDocuments`가 없거나 조각에 `documentVersionId`·`text`가 없으면 `F002`로 본다. 모르는 필드는 무시한다.
- retrieval은 판 DuckDB를 열지 않는다. 조각은 Chroma에 있고 범위는 `documents`가 정한다. `dataset.dataVersionId`는 요청의 판 번호를 그대로 돌려준다.
- `documents`가 비면 임베딩도 검색도 하지 않고 빈 결과를 준다. 한 문서 버전 번호에 내용 버전이 둘이면 `422 INVALID_QUERY`.
- 임베딩은 model-server(`MODEL_SERVER_URL`, 기본 `http://model-server:8000`) 한 번 호출, 시간 상한 `MODEL_SERVER_TIMEOUT_SECONDS`(기본 30초). 실패하면 `503 EMBED_UNAVAILABLE`이고 research는 `F002`로 본다.
- Chroma를 열지 못하면 `503 DOCUMENTS_UNAVAILABLE`.

### 알려진 한계

- 원문 조회(`/documents/{id}/units/{unitId}`)는 문서 번호로 지금 최신 버전을 읽는다. 검색 뒤 같은 문서의 새 버전이 등록되면 검색 당시와 다른 본문이 열릴 수 있다. 검색 조각의 `text`는 검색 당시 본문이다. 버전을 지정하는 원문 조회(`documentVersionId` 파라미터 등)는 원문 조회 API의 변경이라 별도 이슈로 둔다.

## 후속·보류

- 재무제표 행의 주석 번호(`notes`)는 retrieval이 아직 채우지 않는다. 채우면 화면에서 행의 번호로 주석 표를 열 수 있다(#418).
- 주석 표의 행·부호 규칙은 #305를 따른다. 이번에는 원본 부호를 보존하고 확장 필드를 받을 수 있도록 한다.
- 분석·질문·보고서 공통 지표: 공식·기간·연결/별도·누락/분모 0·반올림 기준과 담당 계층을 정한 뒤 별도 설계한다.
- 화면 명세의 판 정보·410 처리·주석 미지원 표기는 프론트 담당과 맞춘다. 캔버스 `rowKeys`·`datasetVersion` 저장·행 재매핑·열기 `warnings` 추가는 제외한다.
- 코드 계약 테스트와 로컬 기동 확인만으로 운영 적재 검증을 완료했다고 판단하지 않는다. 실제 활성 판·S3·DART 값 대조는 #311 범위다.
