# Telescope

<p align="center">
  <img src="docs/brand/assets/stella-banner.png" alt="Telescope — 텔레스코프로 보면, 인사이트가 보여요." width="100%" />
</p>

> **"텔레스코프로 보면, 인사이트가 보여요."**
>
> 흩어진 공시·IR·리포트·뉴스·사내 자료를 협업 캔버스에 모아 정리하면, AI가 근거의 충분성과 오류를 검토하고 애널리스트 예상 질문을 도출하며 다음 분기 실적·리포트로 예측을 사후 검증하는 **기업 재무 근거 협업 및 심층 분석 AI 플랫폼**입니다.

---

## 1. 서비스 소개

### 서비스 목적

기업 사업부서(CIC·본부)에서 예산서·사업기획서·투자계획서를 준비할 때는 DART 공시, IR 자료, 애널리스트 리포트, 뉴스, 사내 보고서가 각기 다른 단위와 기준으로 흩어져 있어 근거를 맞추고 심의·시장 질문에 대비하는 데 많은 시간이 듭니다.

**Telescope**는 이 과정을 **하나의 페이지(= 공유 캔버스 + AI 분석 화면)** 안에서 완결합니다.

- **한곳에서 찾고 비교하는 근거 수집**: 공시 표, 재무 대시보드, 3사 비교 인사이트, IR·AR·뉴스, 사내 자료를 캔버스 옆에서 바로 끌어다 놓고 회사별 다른 계정명을 개념 사전으로 맞춰 비교·시각화합니다.
- **맥락이 남는 실시간 부서 협업**: 같은 부서 담당자들이 실시간 동시 편집·커서 공유로 자료를 연결하고 메모를 남겨, 특정 수치를 선택한 이유와 맥락을 함께 보존합니다.
- **숫자 환각 없는 검토와 예상 질문**: 모든 숫자 계산과 단위 환산은 코드가 수행하고, AI 출력의 모든 수치에 **근거 ID**를 붙여 클릭 한 번으로 원문 카드를 검증합니다.
- **시점 통제 기반의 사후 검증**: 기준 시점(`as_of_date`) 이후 자료를 서버가 차단해 미래 정보 누수를 막고, 다음 분기 실적과 리포트가 들어오면 예상 질문 적중률과 가정 오차를 객관적으로 평가합니다.

> **단계적 적용 전략**: 현재 MVP는 통신 3사 + SKB(`SKT · SKB · KT · LGU+`)의 공개 데이터와 가상 사내 자료로 업무 흐름과 분석 정확도를 검증하며, 검증된 구조를 바탕으로 실제 **사내 예산·사업계획 검토**로 확장하는 것을 최종 목표로 합니다.

```mermaid
flowchart LR
    A["1. 근거 탐색 · 인사이트<br/>회사 재무 · DART · 인사이트<br/>통합 검색 · 사내 자료 입력"] --> B["2. 협업 정리 (캔버스)<br/>카드 배치 · 표 비교 · 시각화<br/>연결 · 메모 · 실시간 동시 편집"]
    B --> C["3. 검토하기 (AI)<br/>주장 판정 · 캔버스 지적 태그<br/>AI 인사이트 · 보완 안내"]
    C --> D["4. 질문하기 (AI)<br/>애널리스트 예상 질문 리포트<br/>쟁점 · 배경 · 확인할 수치"]
    D --> E["5. 평가하기 (AI)<br/>다음 분기 실적 · 리포트 대조<br/>정밀도 · 재현율 · 가정 오차"]
    C -.->|"지적 태그 → 캔버스 근거 보완"| B
```

### 브랜딩

**Telescope = Tele(com) + Scope**

| 구성 | 의미 | 서비스에서의 역할 |
|---|---|---|
| **Tele ①** | Telecom (통신) | 분석 대상인 통신 3사(SKT·KT·LGU+) 및 SKB의 공시·IR·리포트·뉴스 |
| **Tele ②** | SK Telecom | 서비스를 도입·활용할 고객사를 함께 가리키는 중의적 표현 |
| **Scope** | 렌즈, 범위 | 흩어진 재무 수치를 한 렌즈로 당겨 근거의 원문 위치까지 정밀하게 확인 |

- **한 줄 설명**: 흩어진 3사 재무를 한 렌즈로 당겨 보면, 맨눈으로는 보이지 않던 흐름이 드러납니다.
- **캐릭터 세계관 — 스텔라(Stella)**: 망원경으로 바라보는 **별 하나(사실 근거)**를 짚고, 흩어진 별을 이어 **별자리(AI 해석)**를 그려 주는 브랜드 캐릭터입니다. ([브랜드 가이드 보기](docs/brand/bi.md))

---

## 2. 서비스 사용 과정 (화면별)

### Step 1. 로그인 · 페이지 홈 · 새 페이지 생성

<table>
  <tr>
    <th width="50%">로그인 (S00)</th>
    <th width="50%">페이지 홈 (C00)</th>
  </tr>
  <tr>
    <td><img src="docs/planning/assets/01-login.png" alt="S00 로그인 화면" width="100%" /></td>
    <td><img src="docs/planning/assets/02-home.png" alt="C00 페이지 홈 화면" width="100%" /></td>
  </tr>
  <tr valign="top">
    <td>
      <ul>
        <li>사번과 비밀번호를 입력해 로그인</li>
        <li>새로고침 시 기존 세션과 보던 페이지 자동 복원</li>
      </ul>
    </td>
    <td>
      <ul>
        <li><code>최근 / 내가 만든 / 공유받은</code> 필터와 검색창으로 페이지 탐색</li>
        <li>미리보기 타일 클릭으로 캔버스 열기, <code>+ 새 페이지</code>로 새 작업 시작</li>
      </ul>
    </td>
  </tr>
</table>

<p><img src="docs/planning/assets/03-new-page.png" alt="C14 새 페이지 생성 창" width="100%" /></p>

- **새 페이지 생성 (`C14`)**: 페이지 이름과 기준 시점(`2025년 1분기`~`2026년 4분기`)을 지정하고, 함께 편집할 사내 동료를 찾아 추가한 뒤 캔버스를 엽니다.

---

### Step 2. 근거 탐색 · 인사이트 확인 · 사내 자료 투입

캔버스 오른쪽 `자료 검색` 사이드바(`⌘K`)에서 재무 대시보드, DART 지표, 3사 비교 인사이트, 통합 검색 결과를 탐색하고 필요한 항목을 **캔버스로 끌어 놓거나 더블클릭**해 카드로 올립니다.

<table>
  <tr>
    <th width="50%">회사 재무 탭 (C11)</th>
    <th width="50%">DART 탭 (C11)</th>
  </tr>
  <tr>
    <td><img src="docs/planning/assets/04-canvas-search.png" alt="C11 회사 재무 탭" width="100%" /></td>
    <td><img src="docs/planning/assets/05-search-dart.png" alt="C11 DART 탭" width="100%" /></td>
  </tr>
  <tr valign="top">
    <td>
      <ul>
        <li>KPI 6·영업이익 증감 워터폴·3사 산점도·현금 증감·CapEx 비율 확인</li>
        <li>손익·재무상태·현금흐름·설비투자·동종사 비교 패널을 캔버스에 투입</li>
      </ul>
    </td>
    <td>
      <ul>
        <li>연도별 주요 지표 증감 히트맵(2021~2025)으로 급변 구간 파악</li>
        <li>SKT 별도 분기 유형·무형자산 계정을 히트맵·자산 맵·표로 탐색</li>
      </ul>
    </td>
  </tr>
</table>

<table>
  <tr>
    <th width="50%">인사이트 탭 (C11)</th>
    <th width="50%">하단 고정 통합 검색 (C11)</th>
  </tr>
  <tr>
    <td><img src="docs/planning/assets/06-search-insight.png" alt="C11 인사이트 탭" width="100%" /></td>
    <td><img src="docs/planning/assets/07-search-unified.png" alt="C11 통합 검색" width="100%" /></td>
  </tr>
  <tr valign="top">
    <td>
      <ul>
        <li>3사 비교 인사이트(<code>표 보기</code> 포함) 투입 시 3사 공시 표와 비교 카드 동시 생성</li>
        <li>연간 인사이트와 회사별 관련 뉴스(썸네일)를 캔버스로 끌어 놓기</li>
      </ul>
    </td>
    <td>
      <ul>
        <li>계정명·주제어 입력 즉시 공시 재무 데이터·IR·AR·뉴스 동시 검색</li>
        <li>공시 항목의 <code>행 고르기</code>로 원본 표 정밀 선택, <code>Esc</code>로 탭 복귀</li>
      </ul>
    </td>
  </tr>
</table>

<table>
  <tr>
    <th width="50%">원본 표 행·열 고르기 (C12)</th>
    <th width="50%">사내 자료 입력 (C16)</th>
  </tr>
  <tr>
    <td><img src="docs/planning/assets/08-source-table.png" alt="C12 원본 표" width="100%" /></td>
    <td><img src="docs/planning/assets/09-data-input.png" alt="C16 사내 자료 입력" width="100%" /></td>
  </tr>
  <tr valign="top">
    <td>
      <ul>
        <li>가져올 기간 열 체크 및 필요한 행 드래그 선택</li>
        <li>주석(<code>주n</code>) 링크로 연결 주석 표 이동 후 <code>캔버스에 올리기</code></li>
      </ul>
    </td>
    <td>
      <ul>
        <li>검색창 <code>+</code>에서 예산서·현장 수치 파일 업로드(11종 포맷·최대 50MB)</li>
        <li>포맷·대상 회사(4사) 검증 통과 파일만 파싱·요약해 사내 자료 카드로 등록</li>
      </ul>
    </td>
  </tr>
</table>

---

### Step 3. 공유 캔버스 협업 정리 및 권한 관리

<p><img src="docs/planning/assets/10-canvas-full.png" alt="C10 캔버스 전체 작업 화면" width="100%" /></p>

- **근거 정리 및 실시간 협업 (`C10` · `C24`)**:
  - 공시 표·비교·시각화·대시보드·문서·메모 카드 6종을 배치하고 좌우 점을 끌어 선으로 연결
  - `Shift+클릭` 다중 선택으로 `표 생성` / `시각화 생성` / `메모 연결` 실행
  - 왼쪽 사이드바(`근거 데이터` / `메모`)에서 항목 클릭 시 해당 카드·연결선으로 즉시 이동
  - 하단 ★(`분석하기`) 클릭으로 AI 분석 시작, 카드 위 빨간 지적 태그 클릭으로 해당 분석 항목 이동

<p><img src="docs/planning/assets/11-page-info.png" alt="C13 페이지 정보 및 협업자 관리" width="100%" /></p>

- **페이지 정보 및 공유 권한 (`C13`)**:
  - 헤더 `(i)` 아이콘에서 페이지 메타 정보 확인 및 사내 사용자 검색·초대(`편집 가능` / `보기 가능`)
  - 공유 설정 변경과 페이지 삭제는 소유자만 가능하며, `보기 가능` 사용자는 보기 전용으로 안전하게 열람

---

### Step 4. AI 분석 — 검토 · 애널리스트 예상 질문 · 다음 분기 사후 평가

<p><img src="docs/planning/assets/12-analysis-review.png" alt="C21 검토 내역 화면" width="100%" /></p>

- **1단계 · 검토 내역 (`C21`)**:
  - 총평에서 출처별 주장 수와 `충분 / 보통 / 부족` 판정 확인
  - 지적 표의 `캔버스에서 보기`나 근거 ID 클릭으로 캔버스 카드로 돌아가 근거 보완
  - 캔버스 수정 시 `업데이트`(같은 세션 `v2`) 또는 `새로 분석하기`(새 세션) 선택, 상단 `내보내기`로 프롬프트 복사·Markdown 저장

<p><img src="docs/planning/assets/13-analysis-questions.png" alt="C22 애널리스트 예상 질문 화면" width="100%" /></p>

- **2단계 · 애널리스트 예상 질문 (`C22`)**:
  - 중요도 높은 쟁점부터 예상 질문(`Q1`, `Q2`…)과 질문 배경(`왜 묻나요`) 확인
  - `미리 준비할 근거`의 근거 ID를 눌러 캔버스 원문 수치 대조 및 `Markdown` 리포트 내려받기

<p><img src="docs/planning/assets/14-analysis-eval.png" alt="C23 예측 평가 화면" width="100%" /></p>

- **3단계 · 예측 평가 (`C23`)**:
  - 기준 시점 이후 다음 분기 실적·애널리스트 리포트가 반영되면 질문 정밀도·재현율 산출
  - 질문별 `맞힘` / `빗나감` 판정, 놓친 쟁점, 기준 분기 유지 가정 대비 실제 실적 오차(`유지` / `재검토`) 점검

---

## 3. 대상 사용자 및 기대 효과

### 대상 사용자

| 구분 | 사용자 | 소속 예시 (SKT 기준) | 서비스 활용 방식 |
|---|---|---|---|
| **핵심 사용자** | **부서 재무기획 담당자** | 네트워크센터, AIDC사업본부, 세일즈마케팅본부, 프로덕트브랜드본부 | 예산서·사업기획서 작성 책임자. 페이지 생성·협업자 초대, 근거 수집·정리, AI 검토·질문 확인 및 보완 |
| **부사용자** | **같은 부서 사업·기술·동료 담당자** | 핵심 사용자와 같은 사업 조직 | 현장 수치(사내 자료)와 공시·IR·뉴스를 함께 올리고 실시간 동시 편집·메모로 맥락 공유 |
| **관계자** | **부서장, 전사 재무기획, IR 담당** | 사업 조직, 코퍼레이트센터(CFO) | `보기 가능` 권한으로 근거와 맥락 확인 및 심의·컨펌. IR·시장 리포트는 예상 질문과 쟁점의 기준 |
| **시스템 관리자** | **플랫폼 운영 관리자 (`ADMIN`)** | 운영 담당 | 공용 문서(DART 공시·IR·리포트 등) 수집·적재·삭제 관리 |

### 기대 효과

| 영역 | 기대 효과 | 검증 기준 |
|---|---|---|
| **근거 수집 시간 단축** | 공시·대시보드·인사이트·IR·뉴스·사내 자료 탐색과 3사 계정 비교를 캔버스 한 화면에서 완결 | 외부 파일·사이트 왕복 최소화, 부서 내 중복 탐색 제거 |
| **수치 신뢰성과 추적성 확보** | 모든 계산·단위 환산은 코드가 처리하고, LLM 출력은 서버가 근거 ID 실존 여부를 검증 | 검토·질문 내 모든 수치의 **근거 ID 인용률 100%**, 원문 카드 즉시 추적 |
| **심의·시장 리스크 사전 대응** | 제출·발표 전에 근거 부족·기준 혼재(연결/별도)·사용자 수정값을 카드 단위로 지적받고 예상 질문 리포트 확보 | 모든 주장에 충분/보통/부족 판정과 보완 안내 제공, 심의 재제출 감소 |
| **객관적 사후 검증 루프** | 기준 시점 이후 자료를 원천 차단하고, 다음 분기 실적·리포트 대비 예측 정확도를 정량 기록 | 기준 시점 이후 자료 혼입 **0건**, 정밀도·재현율 및 가정 오차(±5% 기준) 지속 개선 |

---

## 4. 디렉토리 구조 및 주요 문서

### 디렉토리 구조

- `services/` — 독립 배포되는 서비스별 코드
  - `frontend/` — Vue 3 + TypeScript + Vue Flow 프론트엔드 (브라우저)
  - `auth/` — Spring Boot(Gradle, Java 21) 인증 서비스 · 로그인 · 사용자 관리 · JWT 발급
  - `canvas/` — Spring Boot 협업 캔버스 서비스 · 공유 권한 · WebSocket(STOMP) 실시간 협업
  - `research/` — Spring Boot 백엔드 API · 문서 · 작업 · 분석 · 예측 · 채팅 · 재무 데이터 적재
  - `agent/` — Python 분석·예측 AI 에이전트
  - `ingestion-worker/` — Python 데이터 수집·파싱·적재 (`collectors/` OpenDART XBRL·원문 XML·리포트 목록 수집, `parsers/` 범용 문서 파서, `loaders/` XBRL 재무 수치 DuckDB 적재 배치)
  - `retrieval/` — FastMCP/FastAPI 기반 DuckDB·ChromaDB 읽기 전용 조회 도구
- `libs/` — 여러 서비스가 함께 쓰는 라이브러리
  - `backend-common/` — Java 공통(응답 포맷 · 예외 · JWT 검증 · 보안 설정)
  - `job-shell/` — Python 비동기 작업 셸(HTTP 서버 · 작업 상태 관리)
- `infra/` — Kubernetes 배포 매니페스트, Docker 빌드 파일(`docker/`) 및 실행 환경
- `data/` — 로컬 데이터 저장 경로 (git 제외)
- `docs/` — 기획·화면설계·API·ERD·브랜드 문서

### 주요 문서

| 문서 | 경로 | 내용 |
|---|---|---|
| 서비스 기획서 | [docs/planning/기획서.md](docs/planning/기획서.md) | 문제 정의, 서비스 흐름, 화면·기능 명세(F-01~F-20), 구현 현황, 아키텍처, 미확정 사항 |
| 화면별 IA | [docs/frontend/ia.md](docs/frontend/ia.md) | 화면 ID(`S00~C25`), 화면별 인터랙션, 상태·예외, 값 표시 규칙 |
| 프런트엔드 API 명세 | [docs/frontend/api-spec.md](docs/frontend/api-spec.md) | 화면 호출 API 경로 및 요청/응답 스키마 |
| 백엔드 API 규약 | [docs/backend/api-spec.md](docs/backend/api-spec.md) | 공통 응답·에러 코드, JWT 인증, 캔버스 권한, STOMP 실시간 동기화 규약 |
| ERD (엔티티 정리) | [docs/erd/entities.md](docs/erd/entities.md) | PostgreSQL 8개 도메인 22개 엔티티 및 업무 흐름 |
| 브랜드 BI 가이드 | [docs/brand/bi.md](docs/brand/bi.md) | 서비스명 Telescope 의미 및 캐릭터 스텔라(Stella) 가이드 |
| 프론트엔드 실행 가이드 | [services/frontend/README.md](services/frontend/README.md) | 로컬 실행(`npm run dev`) 및 데모 흐름 확인 방법 |

---

## 5. 설치 및 실행 가이드

이 장은 코드를 처음 받은 운영 담당자가 로컬에서 서비스를 실행하고 확인하는 절차입니다. 모든 명령은 저장소 루트에서 실행합니다.

### 5.1 사전 요구사항

| 도구 | 버전 | 필요한 경우 |
|---|---|---|
| Docker, Docker Compose | Compose v2 이상 | 항상 필요합니다. 모든 서비스를 컨테이너로 실행합니다. |
| JDK | 21 | backend(auth, canvas, research)를 컨테이너 없이 직접 실행할 때만 필요합니다. |
| Node.js | `22.18` 이상 또는 `24.12` 이상 | frontend 개발 서버(`npm run dev`)를 실행할 때만 필요합니다. |
| Python | 3.12 | ai 서비스(agent, ingestion-worker, retrieval)를 컨테이너 없이 직접 실행할 때만 필요합니다. |

로컬 실행은 아래 포트를 사용합니다. 다른 프로그램이 같은 포트를 쓰면 기동이 실패합니다.

| 포트 | 서비스 | 비고 |
|---|---|---|
| 80 | frontend | 빌드한 화면(nginx) |
| 8080 | research | 문서·작업·분석·예측·채팅·재무 데이터 API |
| 8081 | auth | 로그인·사용자 관리 API (`msa` 실행 그룹) |
| 8082 | canvas | 캔버스·실시간 협업 API (`msa` 실행 그룹) |
| 5432 | postgres | `.env`의 `POSTGRES_PORT`로 바꿀 수 있습니다. |
| 29092 | kafka | 호스트에서 접속하는 주소(`127.0.0.1`에만 열림) |

### 5.2 환경 변수

1. `.env.example`을 복사해 `.env`를 만듭니다.

   ```bash
   cp .env.example .env
   ```

2. 아래 표를 보고 `.env`에 값을 채웁니다.

> **주의**: `.env`를 커밋하지 마십시오. API 키와 비밀번호가 들어 있습니다. `.env`는 `.gitignore`에 등록되어 있습니다.

| 변수 | 필수 여부 | 사용하는 서비스 | 설명 |
|---|---|---|---|
| `JWT_SECRET` | 운영 환경 필수 | auth, canvas, research | 로그인 토큰 서명 키입니다. 32바이트 이상이어야 합니다. 세 서비스가 같은 값을 써야 합니다. 비우면 compose의 로컬 전용 기본값을 씁니다. |
| `JWT_ACCESS_TOKEN_EXPIRY` | 선택 | auth | 로그인 토큰 만료 시간입니다. 비우면 `1h`입니다. |
| `ADMIN_EMPLOYEE_NO`, `ADMIN_PASSWORD` | 첫 기동 때 권장 | auth | 첫 관리자 계정의 사번과 비밀번호입니다. 두 값을 함께 넣으면 auth가 기동할 때 계정을 한 번 만듭니다. 비밀번호는 8자 이상입니다. |
| `ADMIN_NAME` | 선택 | auth | 첫 관리자 이름입니다. 비우면 "관리자"입니다. |
| `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | 선택 | postgres, backend | 로컬 PostgreSQL 설정입니다. 비우면 포트 `5432`, 나머지는 `telescope`입니다. |
| `SPRING_DATASOURCE_URL`, `SPRING_DATASOURCE_USERNAME`, `SPRING_DATASOURCE_PASSWORD` | 직접 실행할 때만 | backend | `./gradlew bootRun`으로 실행할 때 씁니다. compose는 이 값을 컨테이너용 주소로 덮어씁니다. |
| `OPENAI_API_KEY` | AI 기능을 쓸 때 | agent, ingestion-worker | OpenAI에서 발급합니다. 검토·질문 생성·평가 등 AI 작업에 씁니다. |
| `OPENDART_API_KEY` | 데이터를 적재할 때 | ingestion-worker | OpenDART(opendart.fss.or.kr)에서 발급합니다. 공시 수집에 씁니다. |
| `NAVER_API_KEY_ID`, `NAVER_API_KEY` | 선택 | ingestion-worker | NAVER API HUB에서 발급합니다. 비우면 네이버 뉴스 수집을 건너뜁니다. |

아래 변수는 `.env.example`에 없습니다. `docker-compose.yml`이 기본값을 넣습니다. 바꿀 때만 `.env`에 추가합니다.

| 변수 | 기본값 | 설명 |
|---|---|---|
| `INTERNAL_API_KEY` | 로컬 전용 값 | 서비스끼리 호출할 때 쓰는 내부 키입니다. 모든 서비스가 같은 값을 써야 합니다. |
| `AI_SERVICE_MODE` | `stub` | `stub`이면 research가 가짜 AI 결과를 돌려줍니다. `http`이면 agent를 호출합니다. |
| `AGENT_PIPELINE_MODE` | `real` | `fake`이면 agent가 OpenAI 키 없이 가짜 결과를 돌려줍니다. |
| `CHROMA_URL` | 빈 값 | 문서 검색 ChromaDB 주소입니다. |
| `INGEST_SERVICE_BASE_URL` | `http://agent:8000` | 자료 준비·데이터 적재를 맡는 ingestion-worker 주소입니다. |

> **주의**: 운영 환경에서는 `JWT_SECRET`과 `INTERNAL_API_KEY`를 반드시 새 값으로 넣으십시오. compose의 기본값은 저장소에 공개된 로컬 전용 값입니다.

### 5.3 로컬 실행

`docker-compose.yml`은 서비스를 실행 그룹(profile)으로 나눕니다.

| 실행 그룹 | 서비스 | 켜는 방법 |
|---|---|---|
| 기본 | research, frontend, postgres, kafka | 항상 켜집니다. |
| `msa` | auth, canvas, retrieval | `--profile msa` |
| `ai` | agent | `--profile ai` |
| `batch` | ingestion-worker | `docker compose run`으로 필요할 때만 실행합니다. |

로그인과 캔버스를 쓰려면 auth와 canvas가 필요합니다. 따라서 기본 실행은 `msa` 그룹을 함께 켭니다.

1. 이미지를 빌드하고 서비스를 시작합니다.

   ```bash
   docker compose --profile msa up -d --build
   ```

2. 서비스 상태를 확인합니다.

   ```bash
   docker compose --profile msa ps
   ```

auth와 canvas는 처음 몇 번 재시작할 수 있습니다. 이것은 정상입니다. research가 DB 테이블을 만든(Flyway 마이그레이션) 뒤에 auth와 canvas가 기동합니다. 1~2분 뒤에도 재시작을 반복하면 `docker compose logs auth`로 원인을 확인합니다.

3. 실시간 협업에 쓰는 Kafka 토픽을 만듭니다. 처음 한 번만 실행합니다. 로컬 Kafka는 토픽을 자동으로 만들지 않습니다. 토픽이 없으면 canvas 로그에 `UNKNOWN_TOPIC_OR_PARTITION` 경고가 반복됩니다.

   ```bash
   docker compose exec kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 --create --topic telescope.canvas.realtime --partitions 1 --replication-factor 1
   ```

**AI 기능을 실제로 실행하려면** agent를 함께 켭니다. `.env`에 `OPENAI_API_KEY`가 있어야 합니다.

1. agent 기반 이미지를 한 번 빌드합니다.

   ```bash
   docker build -f services/agent/base.Dockerfile -t telescope-agent-base:local .
   ```

2. agent를 함께 켜고 research가 agent를 호출하도록 설정합니다.

   ```bash
   AI_SERVICE_MODE=http docker compose --profile msa --profile ai up -d
   ```

**서비스를 멈추려면** 아래 명령을 실행합니다. DB 데이터는 볼륨에 남습니다.

```bash
docker compose --profile msa --profile ai down
```

### 5.4 동작 확인

1. backend 서비스의 상태를 확인합니다. 각 응답의 `status`가 `UP`이어야 합니다.

   ```bash
   curl http://localhost:8080/actuator/health
   ```

   ```bash
   curl http://localhost:8081/actuator/health
   ```

   ```bash
   curl http://localhost:8082/actuator/health
   ```

2. 첫 관리자 계정으로 로그인합니다. `<사번>`과 `<비밀번호>`는 `.env`의 `ADMIN_EMPLOYEE_NO`, `ADMIN_PASSWORD` 값입니다. 응답에 로그인 토큰이 있으면 성공입니다.

   ```bash
   curl -X POST http://localhost:8081/api/v1/auth/login -H 'Content-Type: application/json' -d '{"employeeNo":"<사번>","password":"<비밀번호>"}'
   ```

3. API 문서(Swagger)를 엽니다. 서비스별 API와 요청 형식을 브라우저에서 확인할 수 있습니다.
   - auth: <http://localhost:8081/api/v1/auth/docs>
   - canvas: <http://localhost:8082/api/v1/canvases/docs>
   - research: <http://localhost:8080/api/v1/docs>

> **참고**: 로컬에서는 화면(<http://localhost>)으로 로그인할 수 없습니다. 배포 환경에서는 Ingress가 `/api` 요청을 auth, canvas, research로 나눠 보냅니다. 로컬 compose에는 이 경로 설정이 없어서 화면의 `/api` 요청이 `404`를 돌려받습니다. 로컬에서는 위 1~3번 절차로 backend 동작을 확인합니다.

### 5.5 새 환경에 배포

#### 현재 배포 구조

`main` 브랜치에 push하면 GitHub Actions(`.github/workflows/cd.yml`)가 아래 순서로 배포합니다.

1. 바뀐 backend 모듈의 테스트를 실행합니다.
2. 바뀐 서비스의 이미지만 빌드해 Amazon ECR에 올립니다.
3. `kustomize`로 매니페스트(`infra/k8s/`)의 이미지 태그를 바꿉니다.
4. `kubectl apply -k`로 Amazon EKS 클러스터에 적용하고, 서비스마다 기동을 확인합니다. 기동에 실패한 서비스는 이전 버전으로 되돌립니다.

#### 필요한 인프라

| 구성 요소 | 현재 사용하는 것 | 용도 |
|---|---|---|
| Kubernetes 클러스터 | Amazon EKS | 모든 서비스 실행 |
| 컨테이너 이미지 저장소 | Amazon ECR, GitHub Container Registry(ghcr.io) | 서비스 이미지(ECR), ai 서비스 기반 이미지(ghcr.io) |
| PostgreSQL 18 | Amazon RDS | 운영 데이터 |
| 객체 저장소 | Amazon S3 | 업로드 원본, DuckDB 재무 데이터 파일, 백업 |
| Ingress 컨트롤러 | ingress-nginx (클래스 이름 `public-nginx`) | 외부 접속과 `/api` 경로 분배 |
| 스토리지 클래스 | `gp3` | Kafka, ChromaDB, agent, ingestion-worker, Prometheus의 디스크 |
| GitHub Actions 러너 | self-hosted 러너(`skala-runner`) | 클러스터에 접근해 배포 |
| AWS IAM 역할 | GitHub OIDC용 역할, 서비스 계정 `s3-access`(IRSA) | 배포 권한, 파드의 S3 접근 |

#### 바꿔야 하는 값

아래 값은 현재 환경에 묶여 있습니다. 새 환경의 값으로 바꿉니다.

| 파일 | 항목 | 현재 값 |
|---|---|---|
| `.github/workflows/cd.yml` | `AWS_REGION`, `ROLE_ARN`, `CLUSTER`, `NAMESPACE`, `ECR_REPOSITORY` | `ap-northeast-2`, 현재 계정의 역할, `skala-pg`, `p3-1`, `teams/p3-1/app` |
| `.github/workflows/cd.yml` | `runs-on` | `[self-hosted, skala-runner]` |
| `.github/workflows/cd.yml` | 저장소 조건 `if: github.repository == ...` | `vamos-team/telescope` |
| `infra/k8s/kustomization.yaml` | `namespace`, `images`의 `newName` | `p3-1`, 현재 ECR 주소 |
| `infra/k8s/ingress.yaml` | `host`, TLS `secretName`, `ingressClassName` | `p3-1.skala-ai.com`, `team-tls`, `public-nginx` |
| `infra/k8s/*.yaml` | `storageClassName` | `gp3` |
| `infra/k8s/*.yaml` | `serviceAccountName` | `s3-access` |
| `infra/k8s/ingestion-worker.yaml` | `PARSER_EMBED_MODEL` | Hugging Face 모델 `skala3-telescope/kf_deberta_ft-finale` |

매니페스트의 이미지 이름(`skala-registry.skala-ai.com/p3-1/...`)은 `kustomize`가 실제 주소로 바꾸는 자리표시입니다. 이 이름을 바꾸면 `cd.yml`의 `kustomize edit set image` 줄과 `kustomization.yaml`의 `images`도 함께 바꿉니다.

#### 미리 만들어야 하는 Secret과 ConfigMap

저장소에는 비밀 값이 없습니다. 첫 배포 전에 네임스페이스에 아래 항목을 만듭니다.

| 이름 | 종류 | 키 | 사용하는 서비스 |
|---|---|---|---|
| `backend-secrets` | Secret | `JWT_SECRET`, 첫 관리자 `ADMIN_EMPLOYEE_NO`·`ADMIN_PASSWORD`·`ADMIN_NAME` | auth, canvas, research |
| `rds-credentials` | Secret | `PGHOST`와 DB 접속 정보 | research, auth, canvas, pg-proxy, 백업 |
| `ai-server-secrets` | Secret | `INTERNAL_API_KEY`(필수), `OPENAI_API_KEY`, `OPENDART_API_KEY`, `NAVER_API_KEY_ID`, `NAVER_API_KEY`, `HF_TOKEN` | 모든 서비스, ai 서비스 |
| `alertmanager-slack` | Secret | `url` (Slack 웹훅 주소) | Alertmanager, research(적재 알림) |
| `grafana-admin` | Secret | `password` | Grafana |
| `s3-config` | ConfigMap | `S3_BUCKET`, `AWS_REGION` | research, retrieval, agent, ingestion-worker, 백업 |
| `team-tls` | TLS Secret | 도메인 인증서 | Ingress |

> **주의**: 현재 클러스터를 내리기 전에 Secret의 키 이름을 기록하십시오. `rds-credentials`와 `backend-secrets`의 전체 키 목록은 저장소에 없습니다. 아래 명령은 값을 보여주지 않고 키 이름과 크기만 보여줍니다.
>
> ```bash
> kubectl -n p3-1 describe secret rds-credentials backend-secrets ai-server-secrets
> ```

GitHub 저장소에는 Actions Secret `ALLOWED_IPS`를 만듭니다. Ingress에 접속을 허용할 IP 목록입니다. 형식은 `1.2.3.4/32,5.6.7.8/32`입니다.

#### 배포 절차

1. 위 "필요한 인프라"를 준비합니다.
2. 위 "바꿔야 하는 값"을 새 환경의 값으로 바꿉니다.
3. 네임스페이스와 Secret, ConfigMap을 만듭니다.
4. GitHub 저장소에 러너를 연결하고 `ALLOWED_IPS`를 등록합니다.
5. 변경 사항을 `main`에 머지합니다. GitHub Actions가 배포를 시작합니다.
6. 파드 상태를 확인합니다. 모든 파드가 `Running`이어야 합니다.

   ```bash
   kubectl -n <네임스페이스> get pods
   ```

7. 브라우저에서 `https://<도메인>`을 열고 첫 관리자 계정으로 로그인합니다.

### 5.6 초기 데이터 준비

새 환경의 DB에는 대상 회사 4곳(SKT, KT, LGU+, SKB)이 자동으로 등록됩니다. 그러나 공시·재무·뉴스 데이터는 비어 있습니다. 데이터 적재를 한 번 실행해야 화면에 데이터가 나옵니다.

데이터 적재는 research가 ingestion-worker에 요청해 실행합니다. 매일 03:00(서울)에 자동으로 실행됩니다. 첫 적재는 관리자가 직접 시작합니다.

1. 관리자 계정으로 로그인 토큰을 받습니다.

   ```bash
   curl -X POST https://<도메인>/api/v1/auth/login -H 'Content-Type: application/json' -d '{"employeeNo":"<사번>","password":"<비밀번호>"}'
   ```

2. 응답의 `accessToken`으로 데이터 적재를 시작합니다. 새로 시작하면 `202`를 돌려받습니다.

   ```bash
   curl -X POST https://<도메인>/api/v1/data-sync-runs -H 'Authorization: Bearer <accessToken>'
   ```

3. 진행 상태를 확인합니다. 적재는 최대 4시간 걸릴 수 있습니다.

   ```bash
   curl https://<도메인>/api/v1/data-sync-runs -H 'Authorization: Bearer <accessToken>'
   ```

적재에는 `ai-server-secrets`의 `OPENDART_API_KEY`가 필요합니다. 적재 흐름과 실패 처리는 [재무 데이터 적재 배치](docs/backend/datasync.md)를 참고합니다.

### 5.7 운영

| 항목 | 방법 | 참고 문서 |
|---|---|---|
| 모니터링 | Grafana, Prometheus, Alertmanager는 클러스터 안에서만 열립니다. `kubectl port-forward`로 접속합니다. 예: `kubectl -n <네임스페이스> port-forward svc/grafana 3000:3000` | `infra/k8s/grafana.yaml` |
| 로그·추적 | Loki(로그)와 Tempo(요청 추적)에 모입니다. Grafana에서 조회합니다. | `infra/k8s/loki.yaml`, `infra/k8s/tempo.yaml` |
| 장애 알림 | Prometheus 알림 규칙이 Slack으로 알림을 보냅니다. | [장애 대응 런북](infra/fault-response.md) |
| 백업 | 매일 02:00(서울)에 RDS와 ChromaDB를 S3의 `backups/` 아래에 올립니다. | `infra/k8s/backup.yaml` |
| 데이터 적재 | 매일 03:00(서울)에 실행합니다. 04:30까지 적재 기록이 없으면 Slack으로 알립니다. | [재무 데이터 적재 배치](docs/backend/datasync.md) |
| Kafka | 캔버스 실시간 협업 메시지를 서버 사이에 전달합니다. | [Kafka 운영](infra/kafka.md) |
| DB 접속 | RDS는 VPC 안에서만 열립니다. `pg-proxy` 파드로 `port-forward`해 접속합니다. | `infra/k8s/pg-proxy.yaml` |
| 배포 되돌리기 | 서비스 분리 구조와 되돌리기 절차를 설명합니다. | [MSA 분리 런북](docs/backend/msa-split-runbook.md) |
