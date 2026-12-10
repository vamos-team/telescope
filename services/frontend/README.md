# Telescope 프런트엔드

Vue 3 + TypeScript + Vue Flow + Pinia 기반의 Telescope 화면(`services/frontend/`)입니다. 브라우저(`npm run dev`)에서 실행합니다.

- **설계 문서 진입점**: [docs/frontend/README.md](../../docs/frontend/README.md)
  - 화면 구조·기능·인터랙션·권한·단축키: [화면별 IA](../../docs/frontend/ia.md)
  - 서버 API 경로·스키마: [프런트엔드 API 명세](../../docs/frontend/api-spec.md) · [다이어그램](../../docs/frontend/api-diagram.md)
  - 캔버스 카드 구조·관계: [캔버스 카드 구조](../../docs/frontend/canvas-cards.md)
  - AI 보고서 렌더링 계약: [AI 출력 계약 · 보고서 템플릿](../../docs/frontend/ai-contract.md)
  - 서비스 전체 흐름: [서비스 기획서](../../docs/planning/기획서.md)

---

## 1. 실행 및 빌드

`services/frontend/` 폴더에서 실행합니다. Node `22.18` 이상(또는 `24.12` 이상)이 필요합니다.

```bash
cd services/frontend
npm install          # 처음 한 번
```

### 1.1 개발 서버 실행

```bash
npm run dev          # 브라우저 개발 서버 (http://localhost:5173, HMR)
```

- `5173`을 이미 다른 앱이 쓰고 있으면 다음 빈 포트로 뜹니다. 터미널에 나온 주소를 엽니다. 포트가 다르면 출처가 달라 `5173`에서 쓰던 `localStorage`(로컬 모드 캔버스)와 `sessionStorage`(로그인 토큰)가 보이지 않습니다. 기존 데이터를 쓰려면 `5173`을 비우고 `npm run dev`를 다시 실행합니다.

### 1.2 빌드 및 테스트

| 명령 | 결과 | 용도 |
|---|---|---|
| `npm run build` | 타입 검사(`vue-tsc`) + `dist/` | 배포(`services/frontend/Dockerfile` nginx) |
| `npm run build:html` | 타입 검사 + `docs/frontend/demo.html` 단일 파일 | 서버 없이 여는 공유용 데모 *(별도 요청 시에만 실행)* |
| `npm run type-check` | TypeScript / Vue 타입 검사 | — |
| `npm test` | 단위 테스트(`vitest run`) | `src/sync/`, `src/local/`, `src/stores/`, `src/components/` 검증 |

빌드는 상대 경로(`base: './'`)로 출력되어 nginx 배포와 `demo.html` 파일 열기에 모두 쓸 수 있습니다. 화면 위치는 주소 hash(`#/canvas/{id}/analysis`)에 기록해 서버 설정 없이 새로고침 · 뒤로가기가 동작합니다(#360).

---

## 2. 실행 모드 및 환경변수 (`src/sync/config.ts`)

기본값(`local`)은 백엔드 없이 브라우저 안 목업(`src/local/`)과 `localStorage`로 동작합니다. 서버와 연동하려면 빌드/실행 시 아래 환경변수를 지정합니다(배포용 `Dockerfile`은 `server` 모드로 빌드).

| 환경변수 | 값 / 기본값 | 설명 |
|---|---|---|
| `VITE_CANVAS_SYNC` | `server` / 기본 `local` | 로그인·회원가입·회원관리·페이지·공유·캔버스 이벤트·실시간(STOMP)·업로드를 서버 API로 전환 |
| `VITE_FILING_SYNC` | `server` / 기본 `local` | `VITE_CANVAS_SYNC=server`와 함께 켤 때 공시 검색·원본 표·대시보드를 research API(`/api/v1/filings`, `/api/v1/dashboard`)로 조회 |
| `VITE_INTRO_URL` | 주소 / 기본 `https://telescope-introduce.vercel.app` | 로그인 화면 왼쪽 위 `소개 페이지` 링크가 가는 주소(#716) |
| `VITE_ANALYSIS_SYNC` | `server` / 기본 `local` | `VITE_CANVAS_SYNC=server`와 함께 켤 때 검토·질문 생성을 research 분석 API(`/api/v1/analyses`)로 연결 |
| `VITE_EVALUATION_SYNC` | `server` / 기본 `local` | `VITE_ANALYSIS_SYNC=server`와 함께 켤 때 예측 평가 실행을 research 평가 API로 연결 |
| `VITE_PROMPT_SYNC` | `server` / 기본 `local` | `VITE_CANVAS_SYNC=server`와 함께 켤 때 AI 카드 구성을 research 카드 구성 API(`/api/v1/card-plans`)로 연결. 꺼져 있으면 서버 캔버스에서 AI 입력창이 꺼짐 |
| `VITE_SUMMARY_SYNC` | `server` / 기본 `local` | `VITE_CANVAS_SYNC=server`와 함께 켤 때 AI 정리를 research 정리 API(`/api/v1/summaries`)로 연결. 꺼져 있으면 서버 캔버스에서 `AI 정리`를 눌러도 "준비 중" 안내만 뜸. `VITE_CANVAS_SYNC`가 `local`이면 이 값과 상관없이 고정 예시로 동작 |
| `VITE_REPORT_SYNC` | `server` / 기본 `local` | `VITE_CANVAS_SYNC=server`와 함께 켤 때 헤더 `생성하기`를 research 보고서 API(`/api/v1/reports`)로 연결(#832). 꺼져 있으면 묶음마다 고정 예시 보고서를 보임. 배포 이미지(`Dockerfile`)에는 아직 이 값이 없음 |
| `VITE_API_BASE` | 기본 빈 문자열(동일 출처) | 백엔드 API 기본 URL. 화면과 출처가 다를 때 지정 |

배포 이미지(`Dockerfile`)는 위 `*_SYNC` 값을 `VITE_REPORT_SYNC`만 빼고 모두 `server`로 빌드합니다. CD(`.github/workflows/cd.yml`)와 `docker-compose.yml`은 build-arg를 따로 주지 않아 이 기본값이 그대로 쓰입니다. 값은 빌드할 때 코드에 박히므로 실행 중에는 바꿀 수 없습니다.

로컬 dev 서버에서 서버 연동을 켜려면 환경변수를 붙여 실행합니다(backend가 `localhost:8080`에 떠 있어야 하고, 주소는 `DEV_API_TARGET`으로 바꿉니다). AI 정리를 실제로 돌리려면 agent가 실제 모드(`PIPELINE_MODE=real`)로 떠서 정리 작업(`summary`)을 받아야 합니다.

```bash
# 캔버스 + AI 정리만 서버로
VITE_CANVAS_SYNC=server VITE_SUMMARY_SYNC=server npm run dev

# 배포 이미지와 같은 구성(모두 서버)
VITE_CANVAS_SYNC=server VITE_FILING_SYNC=server VITE_ANALYSIS_SYNC=server \
VITE_EVALUATION_SYNC=server VITE_PROMPT_SYNC=server VITE_SUMMARY_SYNC=server npm run dev
```

- **로컬 모드 초기화**: 캔버스 왼쪽 아래 `전체 지우기` 또는 브라우저 `localStorage`의 `telescope-canvas:v1`, `telescope-analyses:v1` 삭제.
- **로컬 판정 규칙 점검**: 브라우저 콘솔에서 `__aiSelfCheck()` 실행.

---

## 3. 로컬 데모 자료 (저장소 루트 `data/demo/`)

원본 목업 자료는 저장소 루트 `data/demo/`에 둡니다(`data/`는 git 제외). 화면은 이를 합친 `services/frontend/src/local/data.json`(git 포함)을 쓰므로, `data/demo/`가 없어도 `npm run dev`·빌드·테스트·CI가 그대로 동작합니다.

```text
telescope/
├── data/demo/                  # 팀 공유 원본 자료 (git 제외)
│   ├── manifest.json, *.xml, *.csv, sources.json, analysis.json
│   └── examples/
└── services/frontend/
    ├── scripts/make_data.py    # data/demo → src/local/data.json 변환
    └── src/local/data.json     # 화면이 읽는 통합 파일 (git 포함)
```

`data/demo/`를 수정했을 때는 아래 명령으로 `src/local/data.json`을 다시 생성해 커밋합니다.

```bash
T=<템플릿 위치>/_template/backend
TEMPLATE_BACKEND=$T $T/.venv/bin/python scripts/make_data.py
```

`scripts/make_data.py`는 Python 백엔드 템플릿의 파서(`parse_filing`, `table_from_csv`)와 개념 사전(`concepts.yaml`)을 사용합니다. 이 템플릿은 `telescope` 저장소에 없고 팀 작업 폴더의 `2_frontend/v02-canvas/_template/backend`에 있습니다. `data/demo/`나 템플릿 경로가 없으면 스크립트가 안내 문구를 내고 멈춥니다.

---

## 4. 코드 구성

| 경로 | 역할 |
|---|---|
| `src/App.vue` | 페이지 셸(헤더·전환 탭), 캔버스(툴바·다중 선택·연결·단축키) |
| `src/api.ts` | 공통 도메인 타입 정의 및 화면 API 진입점 |
| `src/stores/canvas.ts` | 페이지·권한·카드·연결·메모·다중 선택·분석 세션 상태 관리 |
| `src/components/LoginView.vue`, `SignupForm.vue` | 로그인 및 승인제 회원가입 |
| `src/components/HomeView.vue`, `MembersView.vue`, `TutorialDialog.vue` | 페이지 홈, 관리자 회원 승인(`C01`), 튜토리얼(`C02`) |
| `src/components/NewCanvasDialog.vue`, `PageInfo.vue`, `PresenceMenu.vue` | 새 페이지 생성, 페이지 정보·협업자 권한, 접속자 목록·커서 따라가기 |
| `src/components/LeftPanel.vue`, `SourcePanel.vue`, `SourceOverlay.vue`, `PeriodPicker.vue` | 왼쪽 사이드바(근거·메모), 오른쪽 자료 검색, 원본 표 행 고르기, 공시 분기 선택 토글 |
| `src/components/DataInputDialog.vue`, `MemoEditor.vue`, `DashPanel.vue` | 파일 업로드 검증, 공용 메모 입력기, 대시보드 패널 본문(DART 히트맵 표 렌더링 포함) |
| `src/components/AnalysisView.vue`, `AnalyzeCriteria.vue` | 분석 화면(검토·질문 리포트·평가) 및 검토 기준 입력 |
| `src/components/CanvasThumbnail.vue`, `canvasThumbnail.ts` | 페이지 홈 캔버스 미리보기 썸네일 렌더링 |
| `src/components/edgeRouting.ts`, `memoDraft.ts`, `tableCardStatus.ts`, `tableUnit.ts`, `usePeopleSearch.ts` | 연결선 라우팅, 메모 초안, 표 카드 상태, 표·원본 공통 표시 단위 환산, 사내 사용자 검색 훅 |
| `src/components/dash/SvgChart.vue` | 막대·선·워터폴·산점도 등 SVG 차트 |
| `src/components/nodes/` | 카드 노드(`TableNode`, `CompareNode`, `DashNode`, `DocNode`, `MemoNode`), 연결선(`LinkEdge`), 공통 장식(`CardChrome`, `CardMemo`, `SideHandles`) |
| `src/sync/` | 서버 연동 계층(`config.ts`, `http.ts`, `protocol.ts`, `outbox.ts`, `realtime.ts`, `apply.ts`, `seq.ts`, `snapshot.ts`, `analysisSessions.ts`) |
| `src/local/` | 로컬 모드 목업 엔진(`server.ts`, `ai.ts`, `validate.ts`, `period.ts`, `dashboard.ts`, `dart.ts`) 및 정적 데이터(`data.json`, `financials.json`, `dashTables.json`, `news.json`) |
| `scripts/make_data.py`, `scripts/inline.mjs` | 로컬 데모 데이터 통합 스크립트, 단일 HTML 번들(`demo.html`) 생성 스크립트 |
