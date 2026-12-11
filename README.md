# Telescope

<p align="center">
<p align="center">
  <a href="https://telescope-introduce.vercel.app/">
    <img src="https://img.shields.io/static/v1?label=&amp;message=서비스%20소개&amp;color=6A627D&amp;style=for-the-badge" alt="서비스 소개">
  </a>
  &nbsp;
  <a href="https://p3-1.skala-ai.com/">
    <img src="https://img.shields.io/static/v1?label=&amp;message=Telescope%20접속%20↗&amp;color=513A92&amp;style=for-the-badge" alt="Telescope 운영 사이트 접속">
  </a>
</p>

<p align="center">
  <a href="#기능-시연"><strong>기능 시연</strong></a> &nbsp;·&nbsp;
  <a href="#stella-cli">CLI</a> &nbsp;·&nbsp;
  <a href="#docker로-실행">Docker 실행</a> &nbsp;·&nbsp;
  <a href="#요구사항과-구현">구현과 테스트</a> &nbsp;·&nbsp;
  <a href="#team-vamos">팀 소개</a>
</p>

## 기능 시연

### 자료 탐색과 분석

<p align="center">
  <a href="docs/brand/assets/readme/source-search.gif"><img src="docs/brand/assets/readme/source-search.gif" alt="자료 검색. 둘러보기에서 주요 지표를 찾아 더블클릭하면 캔버스에 카드가 추가됩니다." width="396"></a>
  <a href="docs/brand/assets/readme/card-lens.gif"><img src="docs/brand/assets/readme/card-lens.gif" alt="돋보기. 캔버스 카드를 돋보기로 비춰 표와 수치를 크게 읽습니다." width="396"></a>
</p>

<p align="center">
  <a href="docs/brand/assets/readme/card-plan.gif"><img src="docs/brand/assets/readme/card-plan.gif" alt="카드 자동 배치. 스텔라에 공시를 요청하면 관련 표와 차트가 요청 메모 주변에 놓입니다." width="396"></a>
  <a href="docs/brand/assets/readme/card-summary.gif"><img src="docs/brand/assets/readme/card-summary.gif" alt="AI 요약. 손익계산서 카드를 선택하고 요약을 누르면 근거와 연결된 요약 카드가 생깁니다." width="396"></a>
</p>

<p align="center">
  <a href="docs/brand/assets/readme/source-tag.gif"><img src="docs/brand/assets/readme/source-tag.gif" alt="출처 태그. 요약 카드의 출처 태그를 눌러 인용한 손익계산서로 이동합니다." width="396"></a>
  <a href="docs/brand/assets/readme/analyst-view.gif"><img src="docs/brand/assets/readme/analyst-view.gif" alt="애널리스트 에이전트. IR 카드를 선택해 모델 추론과 근거가 담긴 애널리스트 카드를 만듭니다." width="396"></a>
</p>

<p align="center">
  <a href="docs/brand/assets/readme/create-report.gif"><img src="docs/brand/assets/readme/create-report.gif" alt="보고서 생성. 메모에 연결된 근거 묶음을 확인하고 묶음별 보고서를 생성합니다." width="396"></a>
  <a href="docs/brand/assets/readme/report-pdf.gif"><img src="docs/brand/assets/readme/report-pdf.gif" alt="PDF 내려받기. 완성된 보고서에서 PDF 내려받기 버튼을 확인합니다." width="396"></a>
</p>

### 실시간 협업

<p align="center">
  <a href="docs/brand/assets/readme/follow-view.gif"><img src="docs/brand/assets/readme/follow-view.gif" alt="협업자 화면 따라가기. 접속 목록에서 협업자를 선택해 같은 화면을 봅니다." width="396"></a>
  <a href="docs/brand/assets/readme/follow-lens.gif"><img src="docs/brand/assets/readme/follow-lens.gif" alt="협업자 돋보기 공유. 따라가는 협업자가 돋보기를 열면 같은 카드가 내 화면에도 보입니다." width="396"></a>
</p>

### 관리자

<p align="center">
  <a href="docs/brand/assets/readme/admin-members.gif"><img src="docs/brand/assets/readme/admin-members.gif" alt="회원 관리. 승인 대기 목록에서 가입 신청자와 승인·거절 버튼을 확인합니다." width="396"></a>
  <a href="docs/brand/assets/readme/admin-ingestion.gif"><img src="docs/brand/assets/readme/admin-ingestion.gif" alt="적재 관리. 재무 데이터 적재와 연간 인사이트의 실행 상태를 확인합니다." width="396"></a>
</p>

<p align="center">
  <a href="docs/brand/assets/readme/admin-companies.gif"><img src="docs/brand/assets/readme/admin-companies.gif" alt="대상 회사. 회사 목록과 활성 상태를 확인합니다." width="396"></a>
  <a href="docs/brand/assets/readme/admin-ir-links.gif"><img src="docs/brand/assets/readme/admin-ir-links.gif" alt="IR 링크. 분기별 PDF 링크와 수집 상태를 확인합니다." width="396"></a>
</p>

<p align="center"><sub>각 GIF는 자동으로 반복됩니다. 관리자와 실시간 협업은 별도 로컬 서버에서, 나머지는 예시 데이터로 녹화했습니다.</sub></p>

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

[화면별 UX와 권한](docs/frontend/ia.md) · [보고서 설계](docs/ai/agent-report.md)

## 서비스 흐름

MVP는 SKT·SKB·KT·LG U+ 공개 데이터와 시연용 가상 사내 자료를 사용합니다.

1. **비교 근거 적재** — `ingestion-worker`가 OpenDART 정기·수시공시, IR, 뉴스·주가를 수집·구조화합니다. 재무 수치는 DuckDB에, 공용 문서 조각과 임베딩은 ChromaDB에 적재합니다.
2. **근거 탐색과 실시간 협업** — 캔버스의 자료 검색에서 `둘러보기`와 `공시·뉴스`를 열어 대시보드, 연간 인사이트, 원본 표, 실시간 뉴스를 찾아 카드로 올립니다. 페이지 권한에 따라 계정 대응표와 막대 차트를 만들고, 동시 편집·커서 공유·화면 따라가기·연결선·메모로 근거를 정리합니다.
3. **캔버스 에이전트 실행** — 배치(`CARD_PLAN`)는 자연어 요청에 맞는 근거를 찾고 프롬프트 메모를 중심으로 카드를 연결합니다. 요약(`SUMMARY`)은 선택한 근거의 사실·전년 대비 증감·AI 인사이트·허용된 차트를 요약 카드에 담습니다. 애널리스트(`ANALYST_VIEW`)는 모델의 레버 9개 추론과 주가·뉴스·공시를 바탕으로 시장 관점을 정리합니다. 요약·애널리스트 카드의 **출처 태그**로 인용 근거를 추적할 수 있습니다.

재무기획 담당자와 협업자는 예산·사업계획의 근거를 한 페이지에서 정리하고, 검토자는 보기 권한으로 수치와 출처를 따라갈 수 있습니다. 운영 관리자는 회원 승인과 공용 데이터 적재를 담당합니다.

## stella CLI

[**telescope-cli**](https://github.com/vamos-team/telescope-cli)는 터미널에서 질문하고, 공시·IR·재무 수치에 근거를 붙여 답한 뒤 카드와 메모로 정리하는 도구입니다. 승인된 Telescope 계정, macOS, 로그인한 Claude Code가 필요합니다.

```bash
brew install yongmaengee/tap/telescope-cli
stella login
stella
```

| 명령 | 기능 |
| --- | --- |
| `stella "질문"` | 근거 번호가 붙은 답과 출처를 확인합니다. |
| `/view` · `/open` | 터미널에서 카드를 읽거나, 로컬 페이지를 브라우저에서 엽니다. |
| `/new` · `/page` | 로컬 또는 공유 페이지를 만들고 작업할 페이지를 선택합니다. |
| `/report` | 현재 페이지의 문장·표·차트와 근거를 HTML 보고서로 저장합니다. |

<p align="center">
  <img width="1280" height="720" alt="1-질문하면-카드가-웹에" src="https://github.com/user-attachments/assets/53e717a7-f17d-4375-a209-5f74421e3b75" /></p>

공유 페이지에는 사용자 JWT와 같은 페이지 권한을 적용하고, CLI가 만든 변경은 `X-Client-Source: stela` 또는 `User-Agent: stela/<버전>`으로 기록합니다. 로컬 자료 원문은 Telescope 서버에 업로드하지 않습니다. CLI는 Claude Code를 호출하므로 실제 사내 자료는 조직의 외부 AI 이용 기준에 맞춰 사용합니다. [CLI 설치·전체 명령](https://github.com/vamos-team/telescope-cli#3-설치와-시작) · [CLI 연동 규약](docs/backend/canvas.md)

## 요구사항과 구현

[서비스 기획서의 요구사항 총괄표](docs/planning/기획서.md)를 기준으로 구현 진입점과 확인할 테스트를 연결했습니다. Java 패키지명은 서비스별 `com.telescope.<서비스>` 아래의 이름입니다.

| 요구사항 | 서비스·패키지 | 구현과 검증 근거 |
| --- | --- | --- |
| **FR-01** · Must · 공용 근거 수집·조회 | [ingestion-worker](services/ingestion-worker)의 `collectors/`·`parsers/`·`vision/`·`loaders/`, [retrieval](services/retrieval)의 `screen/`·`agent_mcp/`·`stores/`, [research](services/research)의 `datasync`·`filing`·`dashboard`·`news`, [자료 검색 패널](services/frontend/src/components/SourcePanel.vue) | 원본 수집, 표 구조화, 지문 기반 증분 적재, 판 활성화, 공시 셀과 출처 조회를 연결합니다. 배치 테스트와 공시·뉴스 API 테스트가 각 단계를 검증합니다. |
| **FR-02** · Must · 인증·권한·실시간 협업 | [auth](services/auth)의 `user`, [backend-common](libs/backend-common)의 `auth`, [canvas](services/canvas)의 `canvas`, research의 `document`, frontend의 `src/stores/`·`src/sync/`, ingestion-worker의 `preparation/` | 사번 로그인·JWT 갱신, 로그인 실패 잠금, 관리자 가입 승인과 회원 제거, 페이지 소유자·편집자·열람자 권한, 업로드 확장자 11종·50MB·활성 회사 검증, 이벤트 멱등 처리와 버전 충돌 방어를 담당합니다. 로그인 잠금 API, 페이지 권한, 다중 파드 실시간 동기화를 테스트합니다. |
| **FR-03** · Must · 캔버스 에이전트 | [agent](services/agent)의 `card_plan/`·`summary/`·`analyst/`, research의 `cardplan`·`summary`·`analystview`·`analystinsight`, frontend의 `src/sync/`·`src/components/nodes/`, [model-server](services/model-server)의 `/predict/levers` | 배치·요약·애널리스트 실행, 출처 태그, 연간 인사이트 캔버스 옮기기를 연결합니다. 메모 묶음 보고서는 research의 `report`와 agent의 `report/`에서 처리합니다. 작업별 파이프라인과 결과 계약, 모델 API, 프런트 카드 반영을 테스트합니다. |
| **FR-04** · Must · 기준 시점과 허용 근거 | canvas의 페이지 기준 분기, research의 `cardplan`·`summary`·`analystview`·`document`·`news`, [job-shell](libs/job-shell)의 `job_shell/jobs/`, retrieval의 조회 범위 | 서버가 기준 시점(`asOfDate`), 허용 문서와 활성 판 정보를 고정해 넘깁니다. 조회와 에이전트 결과 저장 단계에서 발행일과 근거 범위를 확인하고, 빈 범위는 그대로 유지합니다. 실시간 뉴스에 시점 필터를 적용하며 공용 공시 탐색 화면은 기준 시점 이후 공시를 표시하고 안내합니다. 범위·결과 검증 테스트가 이 경계를 확인합니다. |
| **FR-05** · Should · 비교·시각화 | frontend의 `SourcePanel.vue`·`CompareNode.vue`·`src/local/`, research의 `dashboard`·`filing`·`document`, retrieval의 `screen/` | 둘러보기, 연속 보고서, 공시 표의 계정 대응 비교와 막대 차트, 카드 색 구분, 원본/억원 전환을 제공합니다. 공시 조회 계약과 비교·차트 표시를 테스트합니다. |
| **FR-06** · Should · 관리 가능한 설정 | research의 `company`·`application.yml`, auth의 `auth.yml`, [고정 택소노미](services/ingestion-worker/loaders/statements/taxonomy.json), agent의 작업별 등록 함수, job-shell의 `config.py`, [배포 매니페스트](infra/k8s) | 대상 회사·DART 고유번호·업종·별칭·뉴스 검색어는 회사 마스터에서 관리합니다. `company`가 분기별 IR 링크와 수집 상태를 제공합니다. 택소노미는 버전 관리하는 파일로 유지하고 로그인 정책·작업 모드·시간과 동시성은 서비스 설정으로 관리합니다. 요약 차트 종류는 `agent/summary/charts.py`의 허용 규칙을 따릅니다. |
| **NFR-01** · Should · 수치와 출처 검증 | frontend의 비교·차트 코드, agent의 `summary/verify.py` 등, research의 `CardPlanCheck`·`SummaryScope`·`AnalystResultChecks` | 단위 환산·합계·비율·증감률을 코드로 계산하고 공시 원본, 문서 수치, 계산값, AI 해석을 화면에서 구분합니다. 근거 ID·뉴스 인용·인사이트 출처·차트 기간 라벨은 작업별 검증을 거칩니다. |
| **NFR-02** · Should · 운영 정합성과 확장성 | research의 `job`·`datasync`, job-shell의 `job_shell/jobs/`·`job_shell/kafka/`, canvas의 `KafkaCanvasRelay`, [Kubernetes 설정](infra/k8s), [장애 대응](infra/fault-response.md)·[성능 측정](infra/performance.md) | 작업 접수(`202`)·상태 조회, 작업 아웃박스·Kafka 상태 수신, 전용 슬롯을 사용합니다. 배포 설정에서 retrieval HPA, Prometheus·Grafana 관측성, 적재 스케줄과 알림을 구성합니다. 작업 수명주기·상태 재처리·중계와 매니페스트를 테스트합니다. |

## 아키텍처

### 8개 서비스와 2개 공용 라이브러리

| 모듈 | 책임 |
| --- | --- |
| [frontend](services/frontend) | Vue 3·TypeScript·Vue Flow·Pinia 기반 자료 탐색과 협업 캔버스. REST와 STOMP로 백엔드에 연결 |
| [auth](services/auth) | Spring Boot 인증 서비스. 사번 로그인, JWT 발급·갱신, 회원 승인 |
| [canvas](services/canvas) | Spring Boot 캔버스 서비스. 페이지 권한, 이벤트 기록, STOMP와 Kafka로 편집·커서·뷰포트 중계 |
| [research](services/research) | Spring Boot 리서치 서비스. 공시·뉴스·문서 API, 비동기 작업 접수와 결과 검증·저장, Flyway |
| [agent](services/agent) | Python 캔버스 에이전트. retrieval 도구와 model-server 추론을 사용하고 job-shell로 작업을 받음 |
| [retrieval](services/retrieval) | FastAPI 화면 조회 API와 FastMCP 도구. 재무 판·문서 색인을 읽고 실시간 뉴스 조회를 ingestion-worker에 위임 |
| [model-server](services/model-server) | FastAPI 모델 서빙. Jupeter 추론과 검색용 문장 임베딩 제공 |
| [ingestion-worker](services/ingestion-worker) | Python 수집·파싱·적재, 업로드 자료 준비, 실시간 뉴스 검색. 서버 작업은 job-shell로 받음 |
| [backend-common](libs/backend-common) | Java 공통 라이브러리. JWT 검증·보안 필터·공통 응답·예외·Kafka 설정 |
| [job-shell](libs/job-shell) | Python 공통 라이브러리. FastAPI 작업 접수·상태 조회, 실행 슬롯·파이프라인 등록, SQLite·Kafka 연동 |

배포 Ingress는 `/api/v1/auth`·`/api/v1/users`를 auth, `/api/v1/canvases`·`/api/v1/ws`를 canvas, 나머지 `/api`를 research로 보냅니다. research는 공개 자료를 retrieval에 요청하고 에이전트·자료 준비 작업을 agent 또는 ingestion-worker에 보냅니다. [배포 라우팅](infra/k8s/ingress.yaml) · [작업 전송 설계](docs/backend/job-queue.md)

### 저장소 경계

| 저장소 | 쓰기·발행 주체 | 읽기·소비 주체 | 경계 |
| --- | --- | --- | --- |
| PostgreSQL 18 | auth, canvas, research | auth, canvas, research | `auth`는 사용자·토큰, `canvas`는 권한·캔버스 이벤트, `app`은 문서 메타데이터·작업·결과를 보관합니다. 세 스키마의 Flyway 마이그레이션은 research가 맡습니다. |
| DuckDB | ingestion-worker의 `loaders/` | retrieval | 새 재무 판을 생성·검증해 게시하고 retrieval은 판 파일을 읽기 전용으로 엽니다. |
| ChromaDB | ingestion-worker 공용 문서 적재 | retrieval, agent(조회 도구 경유) | 공용 문서 조각·계정 임베딩을 버전별로 보관합니다. 사용자 업로드의 준비 결과는 파일 저장소를 사용합니다. |
| S3 / 로컬 파일 | research, ingestion-worker, job-shell | research, retrieval, agent, ingestion-worker | 업로드·공용 원본·추출 결과·배치 산출물을 저장합니다. job-shell은 자료 준비 입력을 작업용 임시 파일로 가져오고 Kafka 작업의 결과 파일을 저장합니다. |
| SQLite | job-shell | job-shell | agent·ingestion-worker의 작업 상태와 결과를 서비스별로 저장합니다. |
| Kafka | canvas, research의 `JobOutbox`, job-shell의 상태 발행기 | canvas, agent·ingestion-worker의 job-shell, research의 상태 소비자 | 캔버스 다중 파드 중계에 사용합니다. 작업 전송 기본값은 HTTP이며 배포 매니페스트는 카드 배치와 자료 준비를 Kafka로 지정합니다. 클라이언트는 두 경우 모두 작업 상태를 폴링합니다. |

[ERD](docs/erd/entities.md) · [파일 저장소](docs/backend/file-storage.md) · [MSA 운영 가이드](docs/backend/msa-split-runbook.md)

### 컨텍스트 컴파일 (L0~L4)

기획서의 5개 층은 캔버스 데이터를 에이전트 입력으로 구성하는 기준입니다.

| 층 | 내용 |
| --- | --- |
| `L0_system` | 역할·근거 인용 규칙·개념 사전 |
| `L1_sources` | 공시 접수번호, 문서 ID·종류·발행처·발행일 |
| `L2_workspace` | 공시 셀, 대시보드 값, 문서 요약·수치, 카드 본문 |
| `L3_edits` | 사용자 수정값, 비교 기간·확인, 카드 연결과 메모 |
| `L4_task` | 배치·요약·애널리스트 실행 요청 |

코드에서 `CanvasEventService`는 이벤트 묶음의 첫 변경 층(L1~L3)을 `firstChangedLayer`로 반환합니다. 작업별 파이프라인은 프롬프트와 필요한 근거를 구성하고, job-shell은 기준 시점·허용 근거·판 정보를 불변 `JobContext`에 고정합니다. 앞 층의 재사용과 LLM 프롬프트 캐시는 기획서에 기술된 최적화 방향입니다. [캔버스 이벤트](docs/backend/canvas.md) · [AI 작업 셸과 컨텍스트](docs/backend/ai-server-design.md) · [기획서 6.4절](docs/planning/기획서.md)

## 테스트

아래 수치는 이 README 개편의 기준 커밋(`27065276`)에서 Git이 추적하는 테스트 **소스 파일** 수입니다. Java는 `src/test`의 `*Test.java`·`*Tests.java`, 프런트는 `*.test.ts`, Python은 `test_*.py` 기준입니다. 실행 케이스 수는 매개변수화 등에 따라 달라집니다.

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

Gradle 명령은 저장소 루트에서 JDK 21로 실행합니다. Testcontainers 통합 테스트에는 Docker가 필요합니다. Python 모듈마다 Python 3.12 가상 환경을 사용합니다. PDF 파서 테스트에는 모델 다운로드와 캐시가 필요할 수 있습니다.

현재 model-server의 CI 설치 명령은 `requirements-test.txt`만 사용해 OpenTelemetry를 가져오는 단계에서 실패할 수 있습니다. 로컬 테스트에서는 운영 의존성 파일에 고정된 OpenTelemetry 항목을 함께 설치합니다.

```bash
cd services/model-server
grep '^opentelemetry-' requirements.txt | python -m pip install -r requirements-test.txt -r /dev/stdin
python -m pytest -q
```

**측정 결과.** research의 2026-12-07 측정(`d47227b`)은 테스트 394개 통과, 라인 93.3%, 분기 76.7%였습니다. 측정 대상과 JaCoCo 재현 명령은 커버리지 문서에 있습니다. [research 커버리지](docs/backend/test-coverage.md) · [문서 검색 평가](docs/ai/document-search-eval.md)

**CI.** GitHub Actions는 PR 변경 경로를 기준으로 JDK 21 Gradle 테스트, Node 22 `npm ci`·`npm test`, Python 3.12 pytest를 실행합니다. 수집 테스트는 전용 베이스 이미지에서 실행하며 변경 경로에 따라 PDF 테스트 두 대상을 제외할 수 있습니다. 해당 서비스 이미지 빌드와 Kubernetes 변경 시 `kustomize build` 검사도 수행합니다. [CI 워크플로](.github/workflows/ci.yml)

## 외부 연동

### 유료 OpenAI API

OpenAI API는 실제 에이전트 실행과 공용 문서 처리에 사용합니다. 다음은 코드의 기본 모델입니다. [공식 사이트](https://openai.com/api/) · [API 문서](https://developers.openai.com/api/docs) · [요금](https://developers.openai.com/api/docs/pricing)

| 기본 모델 | 호출 위치와 용도 |
| --- | --- |
| `gpt-6.2-sol` | [배치](services/agent/card_plan/register.py), [요약](services/agent/summary/register.py), [애널리스트](services/agent/analyst/register.py)의 도구 호출·요약·시장 관점 서술. [보고서 생성](services/agent/report/register.py)도 같은 기본 모델 사용 |
| `gpt-6.1-terra` | [OpenAI VLM](services/ingestion-worker/vision/openai_handler.py), [공용 문서 표 수리](services/ingestion-worker/loaders/repair.py), [공용 문서 요약](services/ingestion-worker/loaders/summaries.py) |
| `gpt-6-luna` | [질문·리포트 처리 코드](services/agent/prediction/llm.py)의 기본값 |

시연에는 공개 자료와 가상 사내 자료를 사용합니다. 실제 모드에서는 작업에 따라 선택한 근거, 업로드 내용, 입력 문장·메모가 외부 LLM에 전송될 수 있습니다. 업로드 창과 스텔라 입력창에서 전송 가능성을 안내합니다. [외부 LLM 전송 범위와 사내 적용 전 재검토 기준](docs/planning/external-llm.md)

### 자체 서빙 모델과 외부 데이터 API

| 연동 | 용도 |
| --- | --- |
| [Jupeter-v1.1](https://huggingface.co/skala3-telescope/Jupeter-v1.1) | model-server가 모델을 내려받아 자체 서빙. `/predict/levers`에서 애널리스트 카드용 레버 추론 |
| [kf_deberta_ft-finale](https://huggingface.co/skala3-telescope/kf_deberta_ft-finale) | model-server의 `/embed`에서 금융·공시 문장 임베딩을 제공해 색인과 검색에 사용 |
| [OpenDART](https://opendart.fss.or.kr/) | 금융감독원 무료 데이터 API. 키를 발급받아 XBRL 재무제표와 정기·수시공시 수집 |
| [NAVER API HUB](https://www.ncloud.com/product/applicationService/naverApiHub) | 뉴스 검색과 수집. 이용 신청 후 발급받은 키를 사용하며, 공식 안내 기준 한시 무료 |

Hugging Face 모델의 저장소와 리비전은 [models.env](services/model-server/models.env)에 커밋 해시로 고정합니다.

## 환경설정과 보안

**실제 API 키·DB/관리자 비밀번호·JWT 서명 키·AWS 자격증명·Kubernetes Secret 값은 저장소와 제출물에서 제외합니다.** 실행 환경에서 값을 주입합니다. 로컬에서 값이 필요하면 [루트 템플릿](.env.example)과 [에이전트 템플릿](services/agent/.env.example)을 참고해 사용할 항목만 설정합니다. 빈 값이 포함된 템플릿 전체를 그대로 로드하면 일부 Python 설정 검증에 실패할 수 있습니다.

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

로컬에 환경 파일이 필요하면 저장소 루트에서 `cp -n .env.example .env`로 처음 한 번 준비합니다. 관리자 로그인에 쓸 시드와 실제로 연결하는 서비스의 값만 채웁니다.

Compose에서 `AI_SERVICE_MODE`는 research의 `stub`/`http` 전환에, `AGENT_PIPELINE_MODE`는 agent 컨테이너의 `PIPELINE_MODE` 전달에 사용합니다. 두 변수와 배포용 환경설정은 [Compose 구성](docker-compose.yml)과 [Kubernetes 매니페스트](infra/k8s)에 정의되어 있습니다.

## Docker로 실행

Docker와 Compose v2.24 이상을 준비합니다. 명령은 저장소 루트에서 실행합니다. Gradle·프런트·Python 테스트를 호스트에서 실행할 때는 각각 JDK 21, Node.js 22.18 이상 22.x 또는 24.12 이상, Python 3.12가 필요합니다.

로컬에서 사용하는 포트는 웹 `80`, API `8080`~`8082`, PostgreSQL `5432`, Kafka `29092`입니다. PostgreSQL 호스트 포트는 `POSTGRES_PORT`로 바꿀 수 있습니다. 아래 예시에서 브라우저용 프록시는 `8088`을 사용합니다.

### 1. 실행 모드 선택

저장소 루트에서 세 실행 모드 중 하나를 선택합니다. 브라우저에서 서버 모드로 로그인하려면 auth에 로컬 관리자 시드 또는 승인된 계정이 필요합니다. 관리자 시드를 사용하려면 기동 전에 로컬 환경 파일에 `ADMIN_EMPLOYEE_NO`와 `ADMIN_PASSWORD`를 설정합니다.

```bash
# research가 가짜 AI 결과를 반환. 외부 API 키 없이 백엔드 MSA를 확인
AI_SERVICE_MODE=stub docker compose --profile msa up -d --build

# agent를 포함하는 두 모드는 공통 베이스 이미지부터 준비
docker build -f services/agent/base.Dockerfile -t telescope-agent-base:local .

# HTTP로 실제 job-shell에 접수하되 agent는 가짜 결과를 반환. 외부 API 키 불필요
AI_SERVICE_MODE=http AGENT_PIPELINE_MODE=fake docker compose --profile msa --profile ai up -d --build

# 실제 에이전트 등록. 먼저 루트 로컬 .env에 OPENAI_API_KEY 설정
AI_SERVICE_MODE=http AGENT_PIPELINE_MODE=real docker compose --profile msa --profile ai up -d --build
```

- 기본 Compose에는 frontend·research·PostgreSQL·Kafka가 있습니다. `msa`는 auth·canvas·retrieval을, `ai`는 agent를 추가합니다. ingestion-worker는 `batch` 프로필의 단발 작업용이고 model-server는 별도로 띄웁니다.
- 실제 데이터 조회에는 활성 적재 판과 저장소 연결에 더해 research 환경에 `RETRIEVAL_SERVICE_MODE=http`와 `RETRIEVAL_SERVICE_BASE_URL=http://retrieval:8000`가 필요합니다. 실제 모델 추론·문서 검색·실시간 뉴스·자료 준비를 확인하려면 사용하는 기능에 맞춰 `MODEL_SERVER_URL`, `CHROMA_URL`, `INGEST_SERVICE_BASE_URL`, 저장소, 수집 API 키를 연결합니다.
- Compose의 frontend는 `http://localhost`에서 정적 화면을 제공합니다. 브라우저에서 로그인·캔버스·research API를 함께 쓰려면 아래 예시처럼 같은 출처에서 API를 라우팅합니다. 배포에서는 Kubernetes Ingress가 이 역할을 맡습니다.

```bash
docker compose --profile msa --profile ai ps
for port in 8080 8081 8082; do
  curl -fsS "http://localhost:${port}/actuator/health"
done
docker compose --profile msa exec retrieval python -c 'import urllib.request; print(urllib.request.urlopen("http://localhost:8000/health").read().decode())'
# ai 프로필을 기동한 경우
docker compose --profile ai exec agent python -c 'import urllib.request; print(urllib.request.urlopen("http://localhost:8000/health").read().decode())'
```

로컬 Kafka는 토픽을 자동 생성하지 않습니다. 여러 canvas 인스턴스의 편집·커서·화면 중계를 확인할 때는 아래 명령으로 토픽을 한 번 준비합니다.

```bash
docker compose exec kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 \
  --create --if-not-exists --topic telescope.canvas.realtime --partitions 1 --replication-factor 1
```

[auth Swagger](http://localhost:8081/api/v1/auth/docs) · [canvas Swagger](http://localhost:8082/api/v1/canvases/docs) · [research Swagger](http://localhost:8080/api/v1/docs)

### 2. 브라우저로 접속

다음 내용을 저장소 밖 임시 경로의 `telescope-nginx.conf`에 저장합니다. Compose의 기본 프로젝트 이름은 `telescope`입니다.

```nginx
server {
  listen 80;
  client_max_body_size 51m;
  location /api/v1/auth { proxy_pass http://auth:8080; }
  location /api/v1/users { proxy_pass http://auth:8080; }
  location /api/v1/canvases { proxy_pass http://canvas:8080; }
  location /api/v1/ws {
    proxy_pass http://canvas:8080;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
  }
  location /api { proxy_pass http://research:8080; }
  location / { proxy_pass http://frontend:80; }
}
```

```bash
docker run --rm --network telescope_default -p 127.0.0.1:8088:80 \
  -v /absolute/path/telescope-nginx.conf:/etc/nginx/conf.d/default.conf:ro nginx:1.27-alpine
```

`http://localhost:8088`에서 서버 모드 UI를 엽니다.

### 3. Docker에서 서비스별 개발

- **Spring Boot** — `docker compose --profile msa up -d --build research auth canvas`로 기동합니다. research가 마이그레이션을 적용하고, auth·canvas가 해당 스키마를 검증합니다. 호스트에 노출된 8080·8081·8082번 포트의 `/actuator/health`를 확인합니다.
- **frontend / retrieval / agent** — 변경한 서비스를 지정해 다시 빌드합니다. 예를 들어 `docker compose --profile msa up -d --build frontend retrieval`과 같이 실행합니다. agent의 모드와 조회 주소를 지정하는 방법은 위 실행 모드와 헬스체크를 따릅니다. 프런트 이미지의 `VITE_*_SYNC`는 빌드 인자입니다. [프런트엔드 설정](services/frontend/README.md)
- **model-server** — 저장소 루트에서 베이스 이미지와 서비스 이미지를 빌드한 뒤 같은 Compose 네트워크에 붙입니다. 로딩이 끝나면 `curl -fsS http://localhost:8002/health`로 확인합니다.

```bash
docker build -f services/model-server/base.Dockerfile -t telescope-model-server-base:local .
docker build -f services/model-server/Dockerfile -t telescope-model-server:local .
docker run --rm --network telescope_default --name model-server \
  -p 127.0.0.1:8002:8000 telescope-model-server:local
```

**ingestion-worker**는 다음과 같이 단발 수집 명령을 확인할 수 있습니다. 자료 준비 서버로 띄울 때는 [배포 설정](infra/k8s/ingestion-worker.yaml)의 `PIPELINE_MODE=real`, `PIPELINE_ENTRYPOINT=preparation:register`와 서비스별 내부 키·SQLite 경로·저장소를 지정합니다. 서버의 헬스체크는 컨테이너 포트 8000의 `/health`입니다.

실제 수집 명령과 입력 범위는 [수집기 가이드](services/ingestion-worker/collectors/README.md)와 [적재 규약](docs/backend/datasync.md)을 참고하세요.

```bash
docker build -f services/ingestion-worker/base.Dockerfile -t telescope-ingestion-base:local .
docker compose --profile batch run --rm --build -w /app/services/ingestion-worker \
  ingestion-worker python -m collectors.dart_document --help
```

### 4. 중지

프록시를 실행한 터미널에서 `Ctrl+C`로 프록시를 중지하고, 저장소 루트에서 아래 명령을 실행합니다. PostgreSQL 데이터는 볼륨에 남습니다.

```bash
docker compose --profile msa --profile ai --profile batch down
```

## 배포와 운영

<details>
<summary>새 환경에 배포하고 초기 데이터 준비하기</summary>

`main`에 병합되면 GitHub Actions가 백엔드 테스트와 이미지 빌드를 수행합니다. 서비스 이미지는 Amazon ECR, AI 베이스 이미지는 GHCR에 저장합니다. 배포 시 Kustomize로 이미지 태그를 갱신하고 `kubectl apply -k`로 Amazon EKS에 적용한 뒤 기동과 롤백을 확인합니다. [배포 워크플로](.github/workflows/cd.yml) · [Kustomize 설정](infra/k8s/kustomization.yaml)

1. EKS, ECR, RDS PostgreSQL 18, S3, ingress-nginx, 스토리지 클래스, 배포용 러너, AWS OIDC·S3용 서비스 계정(IRSA)을 준비합니다.
2. 워크플로의 리전·역할·클러스터·네임스페이스·레지스트리·러너와 매니페스트의 이미지 주소·도메인·TLS·스토리지 클래스를 새 환경에 맞춥니다. 네임스페이스에 `backend-secrets`, `rds-credentials`, `ai-server-secrets`, `alertmanager-slack`, `grafana-admin`, `s3-config`, `team-tls`를 준비하고 GitHub Actions의 `ALLOWED_IPS`를 설정합니다. 값은 배포 환경에서 관리합니다.
3. 배포 후 `kubectl -n <네임스페이스> get pods`로 기동을 확인하고, 첫 관리자 계정으로 **적재 관리 → 지금 적재**를 실행합니다. 초기에는 회사 목록만 시드되며 공시·재무·뉴스는 첫 적재 뒤에 조회할 수 있습니다. API에서 실행하려면 관리자 JWT로 `POST /api/v1/data-sync-runs`를 호출하고 `GET /api/v1/data-sync-runs`에서 상태를 확인합니다. [적재 배치](docs/backend/datasync.md)

| 운영 항목 | 참고 |
| --- | --- |
| 지표·로그·추적 | Grafana, Prometheus, Loki, Tempo를 클러스터 안에서 확인합니다. [Grafana](infra/k8s/grafana.yaml) · [Loki](infra/k8s/loki.yaml) · [Tempo](infra/k8s/tempo.yaml) |
| 백업·배치 | RDS·ChromaDB 백업은 서울 시간 02:00, 재무 적재는 03:00, 적재 기록 확인은 04:30에 설정돼 있습니다. [백업](infra/k8s/backup.yaml) · [배치 설정](infra/k8s/research.yaml) |
| DB 접속 | RDS는 VPC에 있습니다. 필요한 경우 `pg-proxy`에 `kubectl port-forward`로 접속합니다. [pg-proxy 설정](infra/k8s/pg-proxy.yaml) |
| 장애·되돌리기 | [장애 대응](infra/fault-response.md) · [Kafka 운영](infra/kafka.md) · [MSA 운영 가이드](docs/backend/msa-split-runbook.md) |

</details>

## Team VAMOS

<p align="center">
  <a href="https://github.com/vamos-team"><img src="docs/brand/assets/readme/vamos-profile.png" alt="Team VAMOS · 바라보고, 모으고, 스토리로 잇는다" width="100%"></a>
</p>

<p align="center">
  <a href="https://github.com/zzumuchi"><img src="https://raw.githubusercontent.com/vamos-team/.github/5ae96a81d02d26b9693ed57fbbde0a7b2e3653d8/profile/assets/t-carrot.png" alt="김준영" width="32%"></a>
  <a href="https://github.com/wannagola"><img src="https://raw.githubusercontent.com/vamos-team/.github/5ae96a81d02d26b9693ed57fbbde0a7b2e3653d8/profile/assets/t-elephant.png" alt="성민기" width="32%"></a>
  <a href="https://github.com/hjyoon99"><img src="https://raw.githubusercontent.com/vamos-team/.github/5ae96a81d02d26b9693ed57fbbde0a7b2e3653d8/profile/assets/t-penguin.png" alt="윤혜정" width="32%"></a>
  <br>
  <a href="https://github.com/yongmaengee"><img src="https://raw.githubusercontent.com/vamos-team/.github/5ae96a81d02d26b9693ed57fbbde0a7b2e3653d8/profile/assets/t-tiger.png" alt="안중범" width="32%"></a>
  <a href="https://github.com/ljs65626"><img src="https://raw.githubusercontent.com/vamos-team/.github/5ae96a81d02d26b9693ed57fbbde0a7b2e3653d8/profile/assets/t-fox.png" alt="임진섭" width="32%"></a>
  <a href="https://github.com/yuni-ju"><img src="https://raw.githubusercontent.com/vamos-team/.github/5ae96a81d02d26b9693ed57fbbde0a7b2e3653d8/profile/assets/t-rabbit.png" alt="주윤겸" width="32%"></a>
</p>

<p align="center"><b>후원</b> SK AX · SKALA &nbsp;·&nbsp; <b>고객사</b> SK Telecom</p>

<p align="center">
  <a href="https://p3-1.skala-ai.com/"><img src="docs/brand/assets/readme/footer.jpg" alt="Telescope · See the value together · Team VAMOS × SK Telecom" width="100%"></a>
</p>

<p align="center">
  <a href="https://telescope-introduce.vercel.app/">서비스 소개</a> ·
  <a href="https://p3-1.skala-ai.com/">Telescope 접속</a> ·
  <a href="docs/brand/bi.md">브랜드 가이드</a>
</p>
