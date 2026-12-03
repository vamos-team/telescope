# Telescope 프런트엔드

Vue 3 + TypeScript + Vue Flow + Pinia 기반의 Telescope 화면(`services/frontend/`)입니다. 브라우저(`npm run dev`)와 Electron 데스크톱 앱(`npm run electron:dev`)을 함께 지원합니다.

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
npm install          # 처음 한 번. Electron 실행 파일도 함께 받음
```

### 1.1 개발 서버 실행

```bash
npm run dev          # 브라우저 개발 서버 (http://localhost:5173, HMR)
npm run electron:dev # Vite 개발 서버 + Electron 창 동시 실행
npm run electron     # 배포용 빌드(dist/) 후 Electron 창 실행 (서버 없음)
```

- 포트는 `5173` 고정입니다(Electron이 같은 주소를 엽니다). 이미 `npm run dev`가 떠 있다면 `npm run electron:open -- --dev`로 창만 열 수 있습니다.
- Electron 진입 파일은 `electron/main.cjs`입니다(`package.json`이 ES 모듈이라 CommonJS `.cjs` 사용).
- 브라우저, Electron 개발 창, Electron 빌드 창은 `localStorage`가 서로 분리되어 있습니다.

### 1.2 빌드 및 테스트

| 명령 | 결과 | 용도 |
|---|---|---|
| `npm run build` | 타입 검사(`vue-tsc`) + `dist/` | 배포(`services/frontend/Dockerfile` nginx), `npm run electron` |
| `npm run build:html` | 타입 검사 + `docs/frontend/demo.html` 단일 파일 | 서버 없이 여는 공유용 데모 *(별도 요청 시에만 실행)* |
| `npm run type-check` | TypeScript / Vue 타입 검사 | — |
| `npm test` | 단위 테스트(`vitest run`) | `src/sync/`, `src/local/`, `src/stores/`, `src/components/` 검증 |

빌드는 상대 경로(`base: './'`)로 출력되어 nginx 배포와 Electron 파일 열기에 모두 쓸 수 있습니다.

---

## 2. 실행 모드 및 환경변수 (`src/sync/config.ts`)

기본값(`local`)은 백엔드 없이 브라우저 안 목업(`src/local/`)과 `localStorage`로 동작합니다. 서버와 연동하려면 빌드/실행 시 아래 환경변수를 지정합니다(배포용 `Dockerfile`은 `server` 모드로 빌드).

| 환경변수 | 값 / 기본값 | 설명 |
|---|---|---|
| `VITE_CANVAS_SYNC` | `server` / 기본 `local` | 로그인·회원가입·회원관리·페이지·공유·캔버스 이벤트·실시간(STOMP)·업로드를 서버 API로 전환 |
| `VITE_FILING_SYNC` | `server` / 기본 `local` | `VITE_CANVAS_SYNC=server`와 함께 켤 때 공시 검색·원본 표·대시보드를 research API(`/api/v1/filings`, `/api/v1/dashboard`)로 조회 |
| `VITE_ANALYSIS_SYNC` | `server` / 기본 `local` | `VITE_CANVAS_SYNC=server`와 함께 켤 때 검토·질문 생성을 research 분석 API(`/api/v1/analyses`)로 연결 |
| `VITE_API_BASE` | 기본 빈 문자열(동일 출처) | 백엔드 API 기본 URL. Electron 파일 실행 등 출처가 다를 때 지정 |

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
| `src/components/LeftPanel.vue`, `SourcePanel.vue`, `SourceOverlay.vue` | 왼쪽 사이드바(근거·메모), 오른쪽 자료 검색, 원본 표 행 고르기 |
| `src/components/DataInputDialog.vue`, `MemoEditor.vue`, `DashPanel.vue` | 파일 업로드 검증, 공용 메모 입력기, 대시보드 패널 본문(DART 히트맵 표 렌더링 포함) |
| `src/components/AnalysisView.vue`, `AnalyzeCriteria.vue` | 분석 화면(검토·질문 리포트·평가) 및 검토 기준 입력 |
| `src/components/CanvasThumbnail.vue`, `canvasThumbnail.ts` | 페이지 홈 캔버스 미리보기 썸네일 렌더링 |
| `src/components/edgeRouting.ts`, `memoDraft.ts`, `tableCardStatus.ts`, `usePeopleSearch.ts` | 연결선 라우팅, 메모 초안, 표 카드 상태, 사내 사용자 검색 훅 |
| `src/components/dash/SvgChart.vue` | 막대·선·워터폴·산점도 등 SVG 차트 |
| `src/components/nodes/` | 카드 노드(`TableNode`, `CompareNode`, `DashNode`, `DocNode`, `MemoNode`), 연결선(`LinkEdge`), 공통 장식(`CardChrome`, `CardMemo`, `SideHandles`) |
| `src/sync/` | 서버 연동 계층(`config.ts`, `http.ts`, `protocol.ts`, `outbox.ts`, `realtime.ts`, `apply.ts`, `seq.ts`, `snapshot.ts`, `analysisSessions.ts`) |
| `src/local/` | 로컬 모드 목업 엔진(`server.ts`, `ai.ts`, `validate.ts`, `period.ts`, `dashboard.ts`, `dart.ts`) 및 정적 데이터(`data.json`, `financials.json`, `dashTables.json`, `news.json`) |
| `electron/main.cjs` | Electron 메인 프로세스 (`--dev` 시 개발 서버, 그 외 `dist/index.html`) |
| `scripts/make_data.py`, `scripts/inline.mjs` | 로컬 데모 데이터 통합 스크립트, 단일 HTML 번들(`demo.html`) 생성 스크립트 |
