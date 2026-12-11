# Telescope — 공용 규칙

> 규칙과 구조만 담는다. 작업 기록과 수치는 넣지 않는다.
> 세부 설계는 `docs/` (architecture, erd, api-spec, backend-structure)를 따른다.

## 1. 프로젝트 개요

기업 경영실적 다면/심층 분석 AI Agent. DART 공시, IR 자료, 애널리스트 리포트, 뉴스를 모아 근거를 점검하고, 애널리스트가 던질 질문을 예측하고, 예측이 맞았는지 이후 리포트와 견주어 평가한다. 대상은 통신 3사의 공개 데이터이며, 최종 목표는 사내 예산 검토다.

MVP 기능: 인증(JWT)과 사용자 관리, 근거 데이터 수집, 자료 파싱과 근거 점검, 애널리스트 질문 예측, 예측 평가, 채팅,
협업 캔버스(공유 권한, 실시간 동시 편집, 커서 공유, 여러 canvas 인스턴스 간 실시간 전달은 Kafka로 중계)

MVP 제외: 콜백(작업 상태는 폴링으로 조회), 사내 데이터 연동, 글자 단위 공동 편집, 오프라인 병합

인증은 JWT로 통일한다. 사내 SSO 연동은 이후 확장 과제다.
권한: 관리자만 공용 문서(공시 등)를 수집·삭제할 수 있다. 캔버스는 소유자와 초대받은 사람(편집·보기)만 본다.
캔버스에서 만든 분석·예측 결과는 그 캔버스에 권한이 있는 사람만 조회한다. 세부 규칙은 `docs/backend/api-spec.md` 4장.
분석 입력은 예산서 파일, 근거자료 파일, 검토 기준에 대한 사용자 컨텍스트(요청마다 입력)다. 팀 단위로 고정하는 설정(프로필)은 MVP에서 제외한다.

## 2. 구조와 담당 영역

| 영역 | 담당 폴더 | 역할 |
|---|---|---|
| docs | `docs/` | 설계 문서 |
| frontend | `services/frontend/` | Vue 3 + TypeScript |
| backend | `services/auth/`, `services/canvas/`, `services/research/`, `libs/backend-common/`, `libs/job-shell/` | Spring Boot API 서비스(인증·협업·리서치)와 작업 셸. 세부 규칙은 `services/AGENTS.md` |
| ai | `services/agent/`, `services/ingestion-worker/`, `services/retrieval/` | 분석·예측 에이전트, 수집·파싱·적재, 읽기 전용 조회 |
| infra | `infra/`(공통 Dockerfile `infra/docker/` 포함), `.github/workflows/`, `docker-compose.yml`, 루트 빌드 파일(`settings.gradle`·`gradlew` 등) | CI/CD, 실행 환경 |

- `services/ingestion-worker/collectors`: 외부 원본 수집만 (파싱·가공 금지)
- `services/ingestion-worker/parsers`: 원본 → 구조화 (네트워크·DB 접근 금지)
- `services/ingestion-worker/loaders`: DART 재무 수치 → DuckDB 적재 배치
- `services/retrieval`: 읽기 전용 조회 도구(MCP)
- `libs/job-shell`: FastAPI 작업 셸(HTTP 서버, 작업 상태 관리). **담당은 backend**다(회의 결정:
  HTTP 껍데기·job 관리는 backend, 작업별 구체적 API·파이프라인은 ai). `agent`·`ingestion-worker`가
  공유 라이브러리로 함께 쓴다.
- `services/agent`: 분석·예측 에이전트 로직(파이프라인 연결)은 ai 담당이다.
- `data/`: DB·캐시. git에는 `.gitkeep`만 올라간다. 팀원마다 로컬 내용이 다르다.

**담당 영역 규칙**
- **사용자가 지정한 영역의 폴더 안에서만 작업한다.** 담당은 기본적으로 폴더 단위이지만, 이
  문서가 하위 폴더별로 담당을 따로 적어둔 경우(`libs/job-shell` 등)는 그 하위 폴더 단위를 따른다.
- 다른 영역의 파일을 바꿔야 하면 수정하지 말고 멈춘다. 무엇을 왜 바꿔야 하는지 알리고 담당자와 논의한 뒤 진행한다.
- 루트 파일(`README.md`, `AGENTS.md`, `.env.example`, `.gitignore`)과 저장소 설정(`.github/`, `.claude/`)은 사용자가 지시했을 때만 수정한다.
- **`.gitignore`는 Claude가 임의로 고치지 않는다.** 로컬 파일(OS 메타데이터, 에디터 설정 등)이 추적되거나 리뷰에 걸려도
  규칙을 추가·삭제하지 말고, 필요한 규칙과 이유를 알린 뒤 사용자 지시를 기다린다. 개인 환경 파일은 `.git/info/exclude`를 안내한다.

## 3. 저장소별 쓰기·읽기 주체

| 저장소 | 쓰기 | 읽기 |
|---|---|---|
| PostgreSQL (운영 데이터) | backend만 | backend |
| DuckDB (재무 수치) | `services/ingestion-worker/loaders` 배치만. 새 파일을 만들고 검증한 뒤 교체 | `services/retrieval` (읽기 전용으로만 연다) |
| ChromaDB (문서 검색) | 자료 준비(ingest), 데이터 적재 배치(`services/ingestion-worker/loaders`의 공용 문서 조각). 내용 버전(`doc_version`)마다 쌓고 덮어쓰지 않는다 | `services/retrieval`, 분석 서비스 |
| 파일 저장소 (원본, 추출 결과) | backend, ai | backend, ai |

- backend는 DuckDB와 ChromaDB를 직접 열지 않는다.
- 쓰기 주체가 아닌 곳에서 해당 저장소에 쓰는 코드를 만들지 않는다.
- 분석·예측 로직과 ML 모델은 ai 영역 담당이다. backend와 다른 영역은 호출 계약(인터페이스)만 다룬다.

## 4. 데이터·분석 원칙

- 재무 수치의 단위 변환(원 → 억원 등)은 코드에서 처리한다. LLM에 맡기지 않는다.
- 숫자는 코드로 계산하고 공시와 대조한다. LLM 응답을 그대로 신뢰하지 않는다.
- **예측과 평가는 기준 시점 이전에 발행된 자료만 사용한다.** 기준 시점(`as_of_date`)은 필수 값이다.
- 허용 문서 범위와 기준 시점 필터는 서버가 강제한다. 필터 결과가 비었을 때 전체 문서로 되돌아가는 폴백을 만들지 않는다.
- 문서 버전과 분석·예측·평가 결과는 수정하지 않고 새로 쌓는다.
- 모든 문서는 발행일과 출처를 갖는다.
- MVP에서는 업로드 자료(원문 포함)·캔버스 메모·검토 기준 입력을 외부 LLM에 보낼 수 있다. 이 사실을 화면에서 사용자에게 알리고(업로드 창 · 분석 시작 위치는 안내 문구로, 캔버스 stella 입력창은 말풍선의 첫 안내 한 번으로), 사내 데이터를 넣기 전에 다시 정한다(`docs/planning/external-llm.md`).

## 5. 작업 방식

커밋 · 푸시 · 이슈 · PR의 세부 형식(라벨 · 담당자 · 프로젝트, CI · 봇 리뷰 확인 포함)은 `.github/CONTRIBUTING.md`를 따른다. 이 장과 다르면 이 장이 우선한다.

### 브랜치 (Git Flow)
- `main`: 배포용. 머지되면 GitHub Actions(`.github/workflows/cd.yml`)가 이미지를 올리고 `kubectl apply -k`로 K8s 클러스터에 자동 배포한다.
- `develop`: 통합용. 모든 개발 브랜치의 기준이다.
- `main`, `develop`에는 직접 push하지 않는다. PR로만 머지한다.
- 작업 브랜치: `영역/#이슈번호-작업내용`
  - 영역: docs, frontend, backend, ai, infra
  - 영어 소문자, 단어는 하이픈(`-`)으로 연결. 예: `backend/#5-mysql-flyway`
  - `develop`에서 분기하고, 끝나면 삭제한다.
- `hotfix/#이슈번호-작업내용`은 `main`에서 분기해 `main`과 `develop` 양쪽에 머지한다. 사용자가 지시할 때만 쓴다.
- **파일을 수정하기 전에 `git branch --show-current`로 현재 브랜치를 확인한다.**
  - `main`, `develop`이거나 위 형식이 아니면 수정하지 않고 멈춘다.
  - 브랜치의 영역이나 이슈 번호가 요청과 다르면 멈추고 확인한다.
- 사용자가 지정한 이슈 브랜치에서만 작업한다. 요청 없이 브랜치를 만들거나 전환하지 않는다. force push를 하지 않는다.
- 작업 범위는 해당 이슈의 "해야 할 일" 안으로 제한한다. 범위 밖 작업은 목록으로만 알리고 멈춘다.

### 커밋
- 형식: `타입: 작업내용 #이슈번호` — 이슈 번호는 현재 브랜치명에서 가져온다. 작업 내용은 한국어.
  - 예: `feat: 사업보고서 파싱 기능 추가 #1`
- 타입: feat(새 기능·타입 정의), fix(버그 수정), refactor(리팩토링·구조 개선, 파일 이동 포함), docs(문서), test(테스트), chore(코드 작동에 영향 없는 정리), ci(GitHub Actions, 배포)
- 커밋 하나에는 하나의 목적만 담는다.
- **`git commit`, `git push`, PR 생성은 사용자가 요청할 때만 한다.**

### 이슈
- 제목: `[작업 영역] 이슈명` — 영역 첫 글자는 대문자. 예: `[Backend] 회사 조회 API 추가`
- 본문은 `.github/ISSUE_TEMPLATE/task.md`를 먼저 읽고 그 형식을 따른다. 섹션 이름과 순서를 바꾸지 않는다.
- 이슈를 실제로 등록하는 것은 사용자가 요청할 때만 한다. 기본은 초안만 작성한다.

### PR
- 제목: `[작업 영역] PR명 #이슈번호` — 영역 첫 글자는 대문자. 예: `[Frontend] API 명세서 정리 #136`
- 본문은 `.github/pull_request_template.md`를 먼저 읽고 그 형식을 따른다. 템플릿 주석의 지시(해당 없는 항목 삭제 등)를 따른다.
- 관련 이슈는 `close #번호`로 연결한다. 대상 브랜치는 `develop`이다.
- **체크리스트는 실제로 확인한 항목만 체크한다.** 실행하지 못한 확인(빌드, 테스트, 기동 등)은 체크하지 말고 Remarks에 못 했다고 적는다.
- 이슈 범위 밖으로 추가한 파일이 있으면 Remarks에 명시한다.

### 확인
- 이미 있는 파일을 덮어쓰거나 크게 바꾸기 전에 어떻게 바꿀지 먼저 보여준다.
- 빌드·실행이 가능한 작업은 실제로 실행해서 결과를 확인하고 보고한다.

## 6. 금지

- 비밀 값(API 키, 비밀번호, `.pem`)을 코드, 설정, 문서, 커밋에 넣지 않는다. `.env` 실제 파일은 읽거나 만들지 않는다. `.env.example`에는 변수명만 적는다.
- 라이브러리 버전은 명시적으로 고정한다. 빌드 도구(Gradle의 Spring Boot BOM 등)가 버전을 관리하는 의존성은 예외로, 버전을 적지 않는다. 그 외 버전 선택이 필요하면 후보와 근거를 보여주고 확인을 받는다.
- 삭제·초기화처럼 되돌리기 어려운 작업은 사용자가 명시적으로 지시했을 때만 한다.
- 막혔을 때 임의로 우회하지 말고 선택지를 보여주고 결정을 기다린다.
- **에이전트는 커밋 작성자나 기여자(contributor)로 남지 않는다.** 커밋 메시지에 `Co-Authored-By: Claude …` 같은 trailer를, 커밋 · PR · 이슈 · 댓글에 `Generated with Claude Code` 같은 생성 도구 문구를 넣지 않는다. `git config user.*`를 바꾸거나 `--author`로 다른 이름을 넣지 않는다. Claude Code는 `.claude/settings.json`의 `attribution` 설정으로 기본 표기를 끈다. 세부는 `.github/CONTRIBUTING.md` 4장.
- 머지된 브랜치에 커밋을 더 올리지 않는다. 남은 작업은 새 이슈와 새 브랜치로 한다.

## 7. 아직 정해지지 않은 것 (임의로 정하지 말 것)

- 예산 보고서의 파일 형식
- 채팅 응답 방식 (일반 JSON vs SSE)
- 신규 자료 자동 반영·알림 기능의 포함 여부
- 문서 보관·삭제 정책 (일회성 업로드 문서의 소유자·만료 방식 포함)
- 일회성 업로드 문서의 접근 범위 (올린 사용자만 볼지 여부)