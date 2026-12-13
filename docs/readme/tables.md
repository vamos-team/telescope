# README 표 원문

README의 표·흐름 이미지를 누르면 이 문서로 이동합니다. 이미지와 같은 내용을 링크와 함께 텍스트로 담았습니다.

[README로 돌아가기](../../README.md)

<a name="flow"></a>

## 서비스 흐름

1. **비교 근거 적재** — `ingestion-worker`가 OpenDART 정기·수시공시, IR, 뉴스·주가를 수집·구조화합니다. 재무 수치는 DuckDB에, 공용 문서 조각과 임베딩은 ChromaDB에 적재합니다.
2. **근거 탐색과 실시간 협업** — 캔버스의 자료 검색에서 `둘러보기`와 `공시·뉴스`를 열어 대시보드, 연간 인사이트, 원본 표, 실시간 뉴스를 찾아 카드로 올립니다. 페이지 권한에 따라 계정 대응표와 막대 차트를 만들고, 동시 편집·커서 공유·화면 따라가기·연결선·메모로 근거를 정리합니다.
3. **캔버스 에이전트 실행** — 배치(`CARD_PLAN`)는 자연어 요청에 맞는 근거를 찾고 프롬프트 메모를 중심으로 카드를 연결합니다. 요약(`SUMMARY`)은 선택한 근거의 사실·전년 대비 증감·AI 인사이트·허용된 차트를 요약 카드에 담습니다. 애널리스트(`ANALYST_VIEW`)는 모델의 레버 9개 추론과 주가·뉴스·공시를 바탕으로 시장 관점을 정리합니다. 요약·애널리스트 카드의 **출처 태그**로 인용 근거를 추적할 수 있습니다.

<a name="features"></a>

## 한눈에 보는 기능

| 화면 | 할 수 있는 일 |
| --- | --- |
| **로그인 · 페이지 홈** | 사번으로 가입을 신청하고 승인 후 로그인합니다. 최근·내가 만든·공유받은 페이지를 찾거나 기준 분기와 협업자를 정해 새 페이지를 만듭니다. |
| **자료 검색 · 원문** | 둘러보기에서 실적·설비투자·동종사 지표와 연간 인사이트를 봅니다. 공시·뉴스에서 재무제표·보고서·IR·뉴스를 찾아 가져오고, 원본 표에서 원하는 행과 열을 고릅니다. 시연용 내부 자료도 첨부할 수 있습니다. |
| **공유 캔버스** | 카드 배치·연결·메모·도장과 되돌리기를 사용합니다. 공시 계정을 맞춰 비교표·차트를 만들고 원본/억원 표시를 전환합니다. 소유자는 페이지 이름·기준 분기·협업자 권한을 관리합니다. |
| **실시간 협업 · 돋보기** | 협업자의 커서와 화면을 따라갑니다. 따라가는 사람이 돋보기로 카드를 열면 같은 카드가 읽기 전용으로 보입니다. 내 돋보기에서는 카드를 크게 읽고 원래 화면으로 돌아갈 수 있습니다. |
| **스텔라와 캔버스 에이전트** | 자연어로 자료를 배치하고, 고른 카드를 요약하거나 IR·뉴스를 바탕으로 애널리스트 관점을 생성합니다. 출처 태그를 눌러 근거로 이동하며 연간 인사이트도 근거 표와 함께 캔버스에 옮길 수 있습니다. |
| **보고서 · PDF** | 캔버스 헤더의 생성하기에서 메모와 연결된 근거 묶음을 고릅니다. 묶음별 보고서를 보고서 탭에서 열고 참고 카드로 돌아가거나 PDF로 저장합니다. |
| **stella CLI** | 터미널에서 공시·재무 자료를 질문하고, 출처가 붙은 답과 카드로 정리합니다. `/open`으로 로컬 페이지를 열고 `/report`로 HTML 보고서를 만듭니다. |
| **관리자** | **회원 관리**에서 가입 승인·거절·강퇴를 처리합니다. **적재 관리**에서 이력·경고·사용 중인 판을 확인하고 수동 적재 또는 연간 인사이트 생성을 실행합니다. **대상 회사**에서 회사·업종·별칭·뉴스 검색어와 활성 상태를 관리하고, 분기별 IR PDF 링크의 수집 상태와 실패 이유를 확인합니다. |

<a name="cli-commands"></a>

## stella CLI

| 명령 | 기능 |
| --- | --- |
| `stella "질문"` | 근거 번호가 붙은 답과 출처를 확인합니다. |
| `/view` · `/open` | 터미널에서 카드를 읽거나, 로컬 페이지를 브라우저에서 엽니다. |
| `/new` · `/page` | 로컬 또는 공유 페이지를 만들고 작업할 페이지를 선택합니다. |
| `/report` | 현재 페이지의 문장·표·차트와 근거를 HTML 보고서로 저장합니다. |

<a name="requirements"></a>

## 요구사항과 구현

| 요구사항 | 서비스·패키지 | 구현과 검증 근거 |
| --- | --- | --- |
| **FR-01** · Must · 공용 근거 수집·조회 | [ingestion-worker](../../services/ingestion-worker)의 `collectors/`·`parsers/`·`vision/`·`loaders/`, [retrieval](../../services/retrieval)의 `screen/`·`agent_mcp/`·`stores/`, [research](../../services/research)의 `datasync`·`filing`·`dashboard`·`news`, [자료 검색 패널](../../services/frontend/src/components/SourcePanel.vue) | 원본 수집, 표 구조화, 지문 기반 증분 적재, 판 활성화, 공시 셀과 출처 조회를 연결합니다. 배치 테스트와 공시·뉴스 API 테스트가 각 단계를 검증합니다. |
| **FR-02** · Must · 인증·권한·실시간 협업 | [auth](../../services/auth)의 `user`, [backend-common](../../libs/backend-common)의 `auth`, [canvas](../../services/canvas)의 `canvas`, research의 `document`, frontend의 `src/stores/`·`src/sync/`, ingestion-worker의 `preparation/` | 사번 로그인·JWT 갱신, 로그인 실패 잠금, 관리자 가입 승인과 회원 제거, 페이지 소유자·편집자·열람자 권한, 업로드 확장자 11종·50MB·활성 회사 검증, 이벤트 멱등 처리와 버전 충돌 방어를 담당합니다. 로그인 잠금 API, 페이지 권한, 다중 파드 실시간 동기화를 테스트합니다. |
| **FR-03** · Must · 캔버스 에이전트 | [agent](../../services/agent)의 `card_plan/`·`summary/`·`analyst/`, research의 `cardplan`·`summary`·`analystview`·`analystinsight`, frontend의 `src/sync/`·`src/components/nodes/`, [model-server](../../services/model-server)의 `/predict/levers` | 배치·요약·애널리스트 실행, 출처 태그, 연간 인사이트 캔버스 옮기기를 연결합니다. 메모 묶음 보고서는 research의 `report`와 agent의 `report/`에서 처리합니다. 작업별 파이프라인과 결과 계약, 모델 API, 프런트 카드 반영을 테스트합니다. |
| **FR-04** · Must · 기준 시점과 허용 근거 | canvas의 페이지 기준 분기, research의 `cardplan`·`summary`·`analystview`·`document`·`news`, [job-shell](../../libs/job-shell)의 `job_shell/jobs/`, retrieval의 조회 범위 | 서버가 기준 시점(`asOfDate`), 허용 문서와 활성 판 정보를 고정해 넘깁니다. 조회와 에이전트 결과 저장 단계에서 발행일과 근거 범위를 확인하고, 빈 범위는 그대로 유지합니다. 실시간 뉴스에 시점 필터를 적용하며 공용 공시 탐색 화면은 기준 시점 이후 공시를 표시하고 안내합니다. 범위·결과 검증 테스트가 이 경계를 확인합니다. |
| **FR-05** · Should · 비교·시각화 | frontend의 `SourcePanel.vue`·`CompareNode.vue`·`src/local/`, research의 `dashboard`·`filing`·`document`, retrieval의 `screen/` | 둘러보기, 연속 보고서, 공시 표의 계정 대응 비교와 막대 차트, 카드 색 구분, 원본/억원 전환을 제공합니다. 공시 조회 계약과 비교·차트 표시를 테스트합니다. |
| **FR-06** · Should · 관리 가능한 설정 | research의 `company`·`application.yml`, auth의 `auth.yml`, [고정 택소노미](../../services/ingestion-worker/loaders/statements/taxonomy.json), agent의 작업별 등록 함수, job-shell의 `config.py`, [배포 매니페스트](../../infra/k8s) | 대상 회사·DART 고유번호·업종·별칭·뉴스 검색어는 회사 마스터에서 관리합니다. `company`가 분기별 IR 링크와 수집 상태를 제공합니다. 택소노미는 버전 관리하는 파일로 유지하고 로그인 정책·작업 모드·시간과 동시성은 서비스 설정으로 관리합니다. 요약 차트 종류는 `agent/summary/charts.py`의 허용 규칙을 따릅니다. |
| **NFR-01** · Should · 수치와 출처 검증 | frontend의 비교·차트 코드, agent의 `summary/verify.py` 등, research의 `CardPlanCheck`·`SummaryScope`·`AnalystResultChecks` | 단위 환산·합계·비율·증감률을 코드로 계산하고 공시 원본, 문서 수치, 계산값, AI 해석을 화면에서 구분합니다. 근거 ID·뉴스 인용·인사이트 출처·차트 기간 라벨은 작업별 검증을 거칩니다. |
| **NFR-02** · Should · 운영 정합성과 확장성 | research의 `job`·`datasync`, job-shell의 `job_shell/jobs/`·`job_shell/kafka/`, canvas의 `KafkaCanvasRelay`, [Kubernetes 설정](../../infra/k8s), [장애 대응](../../infra/fault-response.md)·[성능 측정](../../infra/performance.md) | 작업 접수(`202`)·상태 조회, 작업 아웃박스·Kafka 상태 수신, 전용 슬롯을 사용합니다. 배포 설정에서 retrieval HPA, Prometheus·Grafana 관측성, 적재 스케줄과 알림을 구성합니다. 작업 수명주기·상태 재처리·중계와 매니페스트를 테스트합니다. |

<a name="modules"></a>

## 8개 서비스와 2개 공용 라이브러리

| 모듈 | 책임 |
| --- | --- |
| [frontend](../../services/frontend) | Vue 3·TypeScript·Vue Flow·Pinia 기반 자료 탐색과 협업 캔버스. REST와 STOMP로 백엔드에 연결 |
| [auth](../../services/auth) | Spring Boot 인증 서비스. 사번 로그인, JWT 발급·갱신, 회원 승인 |
| [canvas](../../services/canvas) | Spring Boot 캔버스 서비스. 페이지 권한, 이벤트 기록, STOMP와 Kafka로 편집·커서·뷰포트 중계 |
| [research](../../services/research) | Spring Boot 리서치 서비스. 공시·뉴스·문서 API, 비동기 작업 접수와 결과 검증·저장, Flyway |
| [agent](../../services/agent) | Python 캔버스 에이전트. retrieval 도구와 model-server 추론을 사용하고 job-shell로 작업을 받음 |
| [retrieval](../../services/retrieval) | FastAPI 화면 조회 API와 FastMCP 도구. 재무 판·문서 색인을 읽고 실시간 뉴스 조회를 ingestion-worker에 위임 |
| [model-server](../../services/model-server) | FastAPI 모델 서빙. Jupeter 추론과 검색용 문장 임베딩 제공 |
| [ingestion-worker](../../services/ingestion-worker) | Python 수집·파싱·적재, 업로드 자료 준비, 실시간 뉴스 검색. 서버 작업은 job-shell로 받음 |
| [backend-common](../../libs/backend-common) | Java 공통 라이브러리. JWT 검증·보안 필터·공통 응답·예외·Kafka 설정 |
| [job-shell](../../libs/job-shell) | Python 공통 라이브러리. FastAPI 작업 접수·상태 조회, 실행 슬롯·파이프라인 등록, SQLite·Kafka 연동 |

<a name="storage"></a>

## 저장소 경계

| 저장소 | 쓰기·발행 주체 | 읽기·소비 주체 | 경계 |
| --- | --- | --- | --- |
| PostgreSQL 18 | auth, canvas, research | auth, canvas, research | `auth`는 사용자·토큰, `canvas`는 권한·캔버스 이벤트, `app`은 문서 메타데이터·작업·결과를 보관합니다. 세 스키마의 Flyway 마이그레이션은 research가 맡습니다. |
| DuckDB | ingestion-worker의 `loaders/` | retrieval | 새 재무 판을 생성·검증해 게시하고 retrieval은 판 파일을 읽기 전용으로 엽니다. |
| ChromaDB | ingestion-worker 공용 문서 적재 | retrieval, agent(조회 도구 경유) | 공용 문서 조각·계정 임베딩을 버전별로 보관합니다. 사용자 업로드의 준비 결과는 파일 저장소를 사용합니다. |
| S3 / 로컬 파일 | research, ingestion-worker, job-shell | research, retrieval, agent, ingestion-worker | 업로드·공용 원본·추출 결과·배치 산출물을 저장합니다. job-shell은 자료 준비 입력을 작업용 임시 파일로 가져오고 Kafka 작업의 결과 파일을 저장합니다. |
| SQLite | job-shell | job-shell | agent·ingestion-worker의 작업 상태와 결과를 서비스별로 저장합니다. |
| Kafka | canvas, research의 `JobOutbox`, job-shell의 상태 발행기 | canvas, agent·ingestion-worker의 job-shell, research의 상태 소비자 | 캔버스 다중 파드 중계에 사용합니다. 작업 전송 기본값은 HTTP이며 배포 매니페스트는 카드 배치와 자료 준비를 Kafka로 지정합니다. 클라이언트는 두 경우 모두 작업 상태를 폴링합니다. |

<a name="context"></a>

## 컨텍스트 컴파일 (L0~L4)

| 층 | 내용 |
| --- | --- |
| `L0_system` | 역할·근거 인용 규칙·개념 사전 |
| `L1_sources` | 공시 접수번호, 문서 ID·종류·발행처·발행일 |
| `L2_workspace` | 공시 셀, 대시보드 값, 문서 요약·수치, 카드 본문 |
| `L3_edits` | 사용자 수정값, 비교 기간·확인, 카드 연결과 메모 |
| `L4_task` | 배치·요약·애널리스트 실행 요청 |

<a name="tests"></a>

## 테스트

| 모듈 | 파일 수 | 대표 검증 | 로컬 실행 |
| --- | ---: | --- | --- |
| frontend | 83 | Vitest 동기화·권한 화면·계정 비교·차트 | 서비스 폴더에서 `npm ci` 후 `npm test` |
| auth | 12 | JUnit 로그인 잠금·승인·JWT 갱신 | `./gradlew :auth:test` |
| canvas | 17 | JUnit 페이지 권한·이벤트·다중 파드 STOMP/Kafka | `./gradlew :canvas:test` |
| research | 99 | JUnit 시점·판·근거 범위, 업로드·작업·조회 API | `./gradlew :research:test` |
| agent | 47 | pytest 작업 등록·배치/요약/애널리스트 파이프라인과 검증 | 서비스 폴더에서 `python -m pip install -r requirements.txt -e ../../libs/job-shell` 후 `python -m pytest -q` |
| retrieval | 20 | pytest HTTP/MCP 계약·인증·DuckDB/ChromaDB 조회 | 서비스 폴더에서 `python -m pip install -r requirements.txt -r requirements-dev.txt` 후 `python -m pytest -q` |
| model-server | 5 | pytest 임베딩·추론 API와 모델 설정. 테스트 의존성은 실제 모델을 로드하지 않음 | 서비스 폴더에서 아래 OpenTelemetry 의존성을 함께 설치한 뒤 `python -m pytest -q` |
| ingestion-worker | 39 | pytest 수집·파싱·적재·VLM·업로드 자료 준비 | 서비스 폴더에서 `python -m pip install -r requirements.txt -e ../../libs/job-shell pytest==9.2.0` 후 `python -m pytest -q collectors/tests parsers/tests loaders/tests vision/tests preparation/tests` |
| backend-common | 17 | JUnit JWT·내부 키·응답 형식·Kafka | `./gradlew :backend-common:test` |
| job-shell | 21 | pytest SQLite 영속화·작업 상태·슬롯·재시도·Kafka | 라이브러리 폴더에서 `python -m pip install -e .` 후 `python -m pytest -q` |

<a name="openai"></a>

## 유료 OpenAI API

| 기본 모델 | 호출 위치와 용도 |
| --- | --- |
| `gpt-6.2-sol` | [배치](../../services/agent/card_plan/register.py), [요약](../../services/agent/summary/register.py), [애널리스트](../../services/agent/analyst/register.py)의 도구 호출·요약·시장 관점 서술. [보고서 생성](../../services/agent/report/register.py)도 같은 기본 모델 사용 |
| `gpt-6.1-terra` | [OpenAI VLM](../../services/ingestion-worker/vision/openai_handler.py), [공용 문서 표 수리](../../services/ingestion-worker/loaders/repair.py), [공용 문서 요약](../../services/ingestion-worker/loaders/summaries.py) |
| `gpt-6-luna` | [질문·리포트 처리 코드](../../services/agent/prediction/llm.py)의 기본값 |

<a name="external"></a>

## 자체 서빙 모델과 외부 데이터 API

| 연동 | 용도 |
| --- | --- |
| [Jupeter-v1.1](https://huggingface.co/skala3-telescope/Jupeter-v1.1) | model-server가 모델을 내려받아 자체 서빙. `/predict/levers`에서 애널리스트 카드용 레버 추론 |
| [kf_deberta_ft-finale](https://huggingface.co/skala3-telescope/kf_deberta_ft-finale) | model-server의 `/embed`에서 금융·공시 문장 임베딩을 제공해 색인과 검색에 사용 |
| [OpenDART](https://opendart.fss.or.kr/) | 금융감독원 무료 데이터 API. 키를 발급받아 XBRL 재무제표와 정기·수시공시 수집 |
| [NAVER API HUB](https://www.ncloud.com/product/applicationService/naverApiHub) | 뉴스 검색과 수집. 이용 신청 후 발급받은 키를 사용하며, 공식 안내 기준 한시 무료 |

<a name="env"></a>

## 환경설정과 보안

| 변수 | 설정 대상과 용도 |
| --- | --- |
| `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | Compose PostgreSQL 포트와 접속 정보. Compose에 로컬 개발용 기본값이 있음 |
| `SPRING_DATASOURCE_URL`, `SPRING_DATASOURCE_USERNAME`, `SPRING_DATASOURCE_PASSWORD` | 호스트에서 Gradle로 백엔드를 실행할 때 DB 연결에 사용. 컨테이너에서는 Compose가 내부 DB 주소와 접속 정보를 전달 |
| `JWT_SECRET`, `JWT_ACCESS_TOKEN_EXPIRY` | auth·canvas·research 공통 서명 키(32바이트 이상)와 액세스 토큰 만료 시간(기본 1시간) |
| `ADMIN_EMPLOYEE_NO`, `ADMIN_PASSWORD`, `ADMIN_NAME` | 최초 관리자 시드. 사번과 8자 이상 비밀번호를 함께 설정하며 이름은 선택 |
| `OPENAI_API_KEY`, `OPENDART_API_KEY`, `NAVER_API_KEY_ID`, `NAVER_API_KEY`, `HF_TOKEN` | 실제 OpenAI·공시·뉴스 API와 필요한 Hugging Face 모델 접근 인증. 프런트 목업·AI stub/fake에는 유료 API 키가 필요 없음 |
| `INTERNAL_API_KEY`, `RETRIEVAL_SERVICE_BASE_URL`, `RETRIEVAL_TIMEOUT_SECONDS` | 내부 서비스의 공유 인증 키와 에이전트의 retrieval 연결 설정 |
| `DB_PATH`, `MAX_CONCURRENT_JOBS`, `PIPELINE_MODE`, `PIPELINE_ENTRYPOINT` | job-shell의 SQLite 경로·공용 슬롯·`fake`/`real` 모드·실제 파이프라인 등록 함수 |
| `S3_BUCKET`, `AWS_REGION`, `FILE_STORAGE_DIR`, `DATASYNC_DATA_DIR` | 파일 저장과 적재 작업 경로. 로컬 파일 저장 시 research와 자료 준비 서버의 경로를 맞춤 |
| `FAKE_PIPELINE_MODE`, `FAKE_PIPELINE_DELAY_SECONDS` | 가짜 작업의 성공·실패 동작과 지연 |
| `SHUTDOWN_TIMEOUT_SECONDS`, `STORE_RETRY_ATTEMPTS`, `STORE_RETRY_DELAY_SECONDS`, `PENDING_RETRY_INTERVAL_SECONDS`, `LOG_LEVEL` | 작업 셸 종료·재시도·로그 설정 |
| `SUMMARY_LLM_MODEL`, `SUMMARY_LLM_TIMEOUT_SECONDS`, `PREDICTION_LLM_MODEL`, `PREDICTION_LLM_TIMEOUT_SECONDS`, `ANALYSIS_LLM_MODEL`, `ANALYSIS_LLM_TIMEOUT_SECONDS`, `ANALYSIS_DEADLINE_SECONDS`, `ANALYSIS_MAX_CONCURRENCY` | 에이전트 모델·호출 제한·동시성 조정 |
| `PARSER_EMBED_MODEL`, `PREDICTION_STOCK_CODE`, `PREDICTION_STOCK_NAME`, `PREDICTION_INDUTY_CODE`, `PREDICTION_CORP_CODE` | 파서 임베딩 설정과 질문 생성의 기본 회사 정보. `PREDICTION_INDUTY_CODE`는 코드에서 읽는 변수명 |

<a name="ops"></a>

## 배포와 운영

| 운영 항목 | 참고 |
| --- | --- |
| 지표·로그·추적 | Grafana, Prometheus, Loki, Tempo를 클러스터 안에서 확인합니다. [Grafana](../../infra/k8s/grafana.yaml) · [Loki](../../infra/k8s/loki.yaml) · [Tempo](../../infra/k8s/tempo.yaml) |
| 백업·배치 | RDS·ChromaDB 백업은 서울 시간 02:00, 재무 적재는 03:00, 적재 기록 확인은 04:30에 설정돼 있습니다. [백업](../../infra/k8s/backup.yaml) · [배치 설정](../../infra/k8s/research.yaml) |
| DB 접속 | RDS는 VPC에 있습니다. 필요한 경우 `pg-proxy`에 `kubectl port-forward`로 접속합니다. [pg-proxy 설정](../../infra/k8s/pg-proxy.yaml) |
| 장애·되돌리기 | [장애 대응](../../infra/fault-response.md) · [Kafka 운영](../../infra/kafka.md) · [MSA 운영 가이드](../../docs/backend/msa-split-runbook.md) |
