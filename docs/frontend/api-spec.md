# 프런트엔드 API 명세

v02-canvas 데모(코드 `services/frontend/`, 빌드 `docs/frontend/demo.html`)가 화면에서 부르는 기능을 서버 API로 옮겨 적은 문서다. 데모는 `services/frontend/src/api.ts`의 `api` 객체가 브라우저 안 구현(`local/server.ts`, `local/ai.ts`)을 부른다. 실제 서비스에서는 같은 자리에서 아래 API를 부른다.

- 근거 코드: `services/frontend/src/api.ts`(타입), `stores/canvas.ts`(캔버스·이벤트), `local/server.ts`(검색·비교·컨텍스트), `local/ai.ts`(검토·정리 글·질문·평가), `local/validate.ts`(업로드 검증), `local/period.ts`(기준 시점 비교), `local/dashboard.ts`·`local/dart.ts`(대시보드 패널), `sync/`(서버 연동 계층)
- 경로와 필드는 **제안**이다. backend·ai 담당자와 합의한 뒤 확정한다. `AGENTS.md` 7장의 미정 항목은 여기서 정하지 않는다.

## 1. 공통 규칙


| 항목        | 규칙                                                                                                                                                                                                                                                                                                                 |
| --------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 기반 경로     | `/api/v1` (`docs/backend/job.md`와 같음)                                                                                                                                                                                                                                                                              |
| 인증        | 로그인 응답의 JWT를 `Authorization: Bearer <token>`으로 보냄. 로그인(`POST /auth/login`) · 회원가입(`POST /auth/signup`) 외 모든 API에 필요                                                                                                                                                                                                |
| 응답 형식     | `{ "data": ..., "error": null }`, 실패 시 `{ "data": null, "error": { "code", "message" } }` (`ApiResponse`)                                                                                                                                                                                                          |
| 필드 이름     | camelCase. 데모 타입의 snake\_case(`table_id`, `card_id`)는 camelCase(`tableId`, `cardId`)로 바꿔 받음                                                                                                                                                                                                                        |
| 시각        | ISO 8601 문자열, 시간대 표기 없음(한국 시간) (`2026-11-25T09:30:00`). 날짜만은 `2026-11-25`                                                                                                                                                                                                                                          |
| 기준 시점     | 페이지마다 하나(`quarter`, 예: `2026년 1분기`). 분석은 이 분기 이전에 공개된 자료만 쓴다(7장 기준 시점 필터)                                                                                                                                                                                                                                          |
| 금액 단위     | 원본 표는 공시 단위 그대로(`unit`). 비교·근거 값은 서버가 십억원으로 변환(`UNIT_TO_BIL`). 화면은 표시만 바꿈                                                                                                                                                                                                                                          |
| 오래 걸리는 작업 | `202` + `{ jobId }`를 받고 `GET /api/v1/jobs/{id}`를 `SUCCEEDED`·`FAILED`까지 폴링한 뒤 결과 조회 API를 부름. 콜백 없음                                                                                                                                                                                                                 |
| 권한        | 페이지(캔버스)마다 소유자 · 편집 · 보기 권한(3.9). 공유 설정은 소유자만 바꾼다. 일반 액세스(회사 전체 보기)는 없다. 권한 없는 페이지는 403. 분석 세션은 서버 분석 모드에서 캔버스 권한자 모두의 분석을 보여 주고(#220, 7.1), 로컬 모드(데모)는 브라우저 저장이라 본인 것만 보여 준다. 공용 문서 수집·삭제는 관리자만                                                                                                                                                      |
| 오류 코드 | 화면은 `error.code`로 나눈다: `A001`~`A003`(인증), `A005`(가입된 사번), `A007`(승인 대기), `A008`(거절) · `A009`(강퇴) · `A010`(회원 상태 충돌), `K001`(캔버스 권한 없음), `K002`(보기 권한), `K003`(글 충돌), `K004`(남의 메모), `D001`(업로드 거절), `C001`·`C002`(입력 오류·없음). 목록은 `docs/backend/api-spec.md` 2장 |
| 연동 방식     | 환경변수 `VITE_CANVAS_SYNC=server`일 때만 로그인·회원가입·내 정보와 캔버스 열기·이벤트·실시간·업로드를 서버로 보낸다. 공시 검색·표·대시보드는 `VITE_CANVAS_SYNC=server` + `VITE_FILING_SYNC=server`일 때 research API(`/api/v1/filings`, `/api/v1/dashboard`, `/api/v1/dashboard/charts`)로 연결한다(D36, #324; 주석 표 이동 링크 숨김 · `예시 불러오기` 로컬 전용). 분석·질문은 `VITE_ANALYSIS_SYNC=server`일 때 research 분석 API로 연결한다. 기본(`local`)은 브라우저 목업과 `localStorage`. 빌드할 때 정해지는 값이라 **배포 이미지(`services/frontend/Dockerfile`)는 세 값(`VITE_CANVAS_SYNC`·`VITE_FILING_SYNC`·`VITE_ANALYSIS_SYNC`) 모두 `server`로 빌드한다**(#179, #441, 데모 이미지는 `--build-arg VITE_CANVAS_SYNC=local`) |
| 용어        | 화면의 "페이지" = 캔버스 + 분석. API 경로는 `canvases`를 그대로 쓴다                                                                                                                                                                                                                                                                   |


### 1.1 화면별 호출 요약


| 화면                     | 기능                                                        | API                                                                         | 데모 함수                                                                |
| ---------------------- | --------------------------------------------------------- | --------------------------------------------------------------------------- | -------------------------------------------------------------------- |
| 로그인                    | 로그인                                                       | `POST /auth/login`                                                          | `canvas.signIn` (local: `canvas.login`)                              |
| 로그인 → 회원가입             | 회원가입                                                      | `POST /auth/signup`                                                         | `canvas.signUp` (local: 없음)                                          |
| 로그인                    | 내 정보                                                      | `GET /users/me`                                                             | `restoreUser`                                                        |
| 페이지 홈 (C00)            | 볼 수 있는 페이지 목록·삭제                                          | `GET /canvases`, `DELETE /canvases/{id}`                                    | `loadCanvases`, `canvases`, `removeCanvas` (local: `thumb`)          |
| 새 페이지 (C14)            | 이름 · 기준 시점 · 초대할 사람(편집 · 보기)으로 생성, 사람 찾기                  | `POST /canvases`, `PUT /canvases/{id}/shares`(보기 권한이 있을 때), `GET /users?q=` | `newCanvas`, `searchPeople` (`usePeopleSearch`, local: `findPeople`) |
| 헤더                     | 페이지 이름 변경                                                 | `PATCH /canvases/{id}`                                                      | `rename`                                                             |
| 페이지 정보 (C13)           | 사내 사람 찾기                                                  | `GET /users?q=`                                                             | `searchPeople` (local: `ALL_MEMBERS` 상수)                             |
| 페이지 정보 (C13)           | 정보 · 권한 조회·변경                                             | `GET /canvases/{id}`, `GET/PUT /canvases/{id}/shares`                       | `meta`, `loadShares`, `serverShares`, `setShare`                     |
| 캔버스 (C10)              | 활동 로그(열 때 읽음)                                             | `GET /canvases/{id}/activities`                                             | `loadActivities`                                                     |
| 캔버스 (C10)              | 페이지 열기                                                    | `GET /canvases/{id}`                                                        | `canvas.open`                                                        |
| 캔버스 (C10)              | 카드·연결·메모 조작, 표 생성 · 시각화 생성                                | `POST /canvases/{id}/events`                                                | `api.postEvents`                                                     |
| 캔버스 (C10) · AI 프롬프트  | 문장으로 관련 카드 배치안 생성 및 자동 배치(#528, #527 PR #532)                | `POST /card-plans` → job → `GET /card-plans/{planId}` + `POST /canvases/{id}/events` | `CanvasPromptBar.vue`, `sync/promptLayout.ts`, `local/promptMock.ts` |
| 왼쪽 사이드바                | 메모 목록 (카드 메모 · 메모 카드 · 선 메모)                              | (캔버스 상태에서 계산, API 없음)                                                       | `cardTitle`, `notes`                                                 |
| 자료 검색 · 둘러보기 탭        | 추천 기준(카드별 개념 태그)                                          | `GET /canvases/{id}/card-tags`                                              | `api.cardTags`                                                       |
| 자료 검색 · 둘러보기 탭(회사 재무) | 대시보드 패널 (KPI · 차트 · 히트맵 · 표) | `GET /dashboard`, 9종 패널은 `POST /dashboard/charts`(4.5) | `local/dashboard.ts` `panelOf`, `LAYOUT`, `local/chartSpec.ts` |
| 자료 검색 · 통합 검색          | 공시 재무 데이터 검색 (입력 즉시, 아래 두 줄과 같은 `q`로 함께 부름)               | `GET /filings/search`                                                       | `api.searchQuestion`                                                 |
| 자료 검색 · 공시 탭             | 툴바(재무제표 · 보고서 · IR · 분기 · 회사) + 문서 줄 목록            | `GET /documents?kind=ir,prelim,ar,dart`                                     | `api.searchDocs("", ...)`                                            |
| 캔버스 · 문서 카드 원문 펼치기    | 원문 단위 목록 · 단위 원문 (backend 추가 예정)                     | `GET /documents/{id}/units`, `GET /documents/{id}/units/{unitId}`           | `api.docUnits`, `api.docUnitText`                                    |
| 자료 검색 · 통합 검색          | 보고서 · IR · 뉴스 검색                                        | `GET /documents?kind=ir,prelim,ar,dart&q=`, `GET /documents?kind=news`      | `api.searchDocs`                                                     |
| 자료 검색 · 행 고르기 / 원본 보기  | 공시 표 조회                                                   | `GET /filings/tables/{tableId}`                                             | `api.table`, `api.noteTable`                                         |
| 자료 검색 · 인사이트           | 3사 비교 인사이트(분기)                                            | `GET /insights`                                                             | `api.analysis.insights`, `api.peerFacts`                             |
| 자료 검색 · 인사이트           | 연간 인사이트                                                   | `GET /dashboard` (인사이트 패널)                                                  | `local/dart.ts` `ANNUAL_INSIGHTS`                                    |
| 자료 검색 · 인사이트           | 관련 뉴스 추천 (썸네일)                                            | `GET /documents?kind=news`                                                  | `api.recommend`                                                      |
| 데이터 입력 (C16)           | 사내 자료를 파일별로 업로드하고 처리 결과로 카드 추가                            | `POST /documents/uploads`, `GET /jobs/{id}`, `GET /documents/{id}`          | `DataInputDialog.vue`, `sync/http.ts`, 로컬은 `validate.checkUpload`    |
| 비교 카드 (시각화 포함)        | 표 비교 결과 (✓ 확인 반영). 화면이 계산하고 서버 API는 없음(6.1)          | — (화면 계산)                                      | `api.compare`                                                        |
| 분석 (C20)               | 분석 세션 목록. 서버 분석 모드는 캔버스 권한자 모두의 분석 + 만든 사람(#220)         | `GET /analyses?canvasId=` + 검토가 끝난 분석마다 `GET /analyses/{id}`             | `canvas.loadServerAnalyses`, `sync/analysisSessions.ts` (로컬은 `canvas.analyses` 브라우저 저장) |
| 분석하기 → 검토 (C21)        | 메모 분류 · 주장 · 근거 판정 · 지적 · AI 인사이트 + 정리 글                  | `POST /analyses` → job → `GET /analyses/{id}`                               | `ai.review` (+ `notes`, `api.evidence`)                              |
| 질문하기 → 질문 (C22)        | 질문 생성. 검토와 따로 시작하고 소유자 · 편집 권한만                            | `POST /analyses/{id}/questions` → job → `GET /analyses/{id}`                | `ai.questions` (서버 모드 `startPrediction`)                             |
| 평가 (C23)               | 다음 분기 자료가 들어온 뒤 평가                                        | `POST /analyses/{id}/evaluations`                                           | `ai.evaluate`, `canvas.attachEval`                                   |
| 분석 · 내보내기              | 프롬프트로 추출(복사) · Markdown 내보내기(검토 · 애널리스트 리포트 · 예상 질문 · 평가) | (화면에서 만듦, API 없음)                                                           | `claimPrompt`, `analysisMd`, clipboard, Blob 내려받기                    |

데모에만 있는 기능은 API를 두지 않는다: 로그인 화면의 데모 계정 미리 입력, `예시 불러오기`(`api.meta.example`), 평가의 `다음 분기 자료 반영 (데모)` 버튼, 홈 미리보기(`thumb`, 실제 서비스는 서버가 만든 썸네일 또는 카드 좌표), `api.warmup`·`api.ask`(LLM 없음).

지금 서버로 부르는 것은 서버 모드의 로그인 · 회원가입 · 내 정보 · 사람 찾기(2장), 캔버스 목록 · 생성 · 이름 변경 · 삭제 · 열기 · 이벤트 · 활동 로그 · 공유 명단 · 실시간(3.1~3.4, 3.6, 3.7, 3.9, 3.10, #150), 업로드(5.2, 5.3) · 작업 조회다(`sync/http.ts`, `sync/realtime.ts`). 나머지는 같은 자리의 목업 함수가 대신한다.

## 2. 인증·사용자

### 2.1 `POST /api/v1/auth/login`

사번과 비밀번호로 로그인한다. 규약은 `docs/backend/api-spec.md` 3장(#34 구현).


| 요청           | 설명   | 타입     |
| ------------ | ---- | ------ |
| `employeeNo` | 사번   | string |
| `password`   | 비밀번호 | string |



| 응답 `data`     | 설명                                                                                                                                          | 타입     |
| ------------- | ------------------------------------------------------------------------------------------------------------------------------------------- | ------ |
| `accessToken` | JWT. 만료 1시간. 응답에 `refreshToken` · `refreshExpiresIn`도 오지만 웹 화면은 아직 쓰지 않는다(#541, 만료 처리 #546)                                                                                                                     | string |
| `tokenType`   | `Bearer`                                                                                                                                    | string |
| `expiresIn`   | 만료까지 남은 초                                                                                                                                   | number |
| `user`        | `{ id, employeeNo, name, dept, job, role, status }`. `id`는 숫자 PK, `role`은 `ADMIN` / `USER`, `status`는 회원 상태 `PENDING` / `APPROVED` / `REJECTED` / `REMOVED`(#228, #515) | object |



| HTTP | 코드              | 상황                                | 화면 문구                                  |
| ---- | --------------- | --------------------------------- | -------------------------------------- |
| 401  | `A001`          | 사번 없음 또는 비밀번호 불일치(구분하지 않음)        | "사번 또는 비밀번호가 올바르지 않습니다."               |
| 403  | `A007`          | 가입했지만 관리자 승인 전(비밀번호가 맞을 때만, #228) | "관리자 승인을 기다리고 있습니다. 승인 후 로그인할 수 있습니다." |
| 403  | `A008`          | 관리자가 가입을 거절함(비밀번호가 맞을 때만, #515) | "가입이 거절되었습니다. 아래 회원가입에서 같은 사번으로 다시 신청할 수 있습니다." |
| 403  | `A009`          | 관리자가 강퇴함(비밀번호가 맞을 때만, #515)     | "이용이 중지된 계정입니다. 아래 회원가입에서 같은 사번으로 다시 신청할 수 있습니다." |
| 401  | `A002` / `A003` | 다른 API에서 토큰 없음·위조 / 만료            | 로그인 화면으로                               |
| 403  | `A009`          | 사용 중 다른 API가 강퇴로 거절(#516 이후 서버가 바로 막음, #517) | 로그아웃하고 로그인 화면에 A009 문구 |
| 200  | (`user.status`가 `APPROVED`가 아님) | 새로고침 때 `GET /users/me`가 강퇴된 계정을 돌려줌(본인 조회는 상태를 보지 않음, #517) | 들어가지 않고 토큰을 지운 뒤 로그인 화면에 A009 문구 |
| —    | (네트워크 오류)       | 서버에 닿지 않음                         | "서버에 연결할 수 없습니다. 잠시 후 다시 시도해 주세요."     |


화면 구현 상태(#143): 서버 모드(`VITE_CANVAS_SYNC=server`)는 이 API를 부르고(`canvas.signIn` → `sync/http.ts` `login`), 응답의 `accessToken`을 `sessionStorage` `telescope-token`에 저장한다(`sync/config.ts` `setAccessToken`). 이후 HTTP와 STOMP `CONNECT`에 이 토큰을 붙인다. 화면 사용자는 backend와 같은 `{ id: 숫자, employeeNo, name, dept, job? }`이다(`CanvasUser`, `job`은 홈 · 왼쪽 패널 표시용). 공유 · 사람 찾기 · 커서 · 접속자는 숫자 `id`로 주고받고, 사번은 로그인 · 표시에만 쓴다. local 모드(데모)는 이 API를 부르지 않고 사번이 목업 명단(`ALL_MEMBERS`)에 있으면 통과하며 비밀번호는 검사하지 않는다(없는 사번 "사번을 확인하세요"). 빈 칸은 두 모드 모두 "사번과 비밀번호를 입력하세요".

로그아웃은 서버 호출 없이 토큰을 버린다. 그 전에 남은 이벤트를 보낸다(`canvas.logout`의 `flush`).

### 2.2 `GET /api/v1/users/me`

새로고침 뒤 토큰으로 사용자를 복원한다(서버 모드 `restoreUser`). 응답은 2.1의 `user`. 토큰이 없으면 부르지 않는다. 토큰이 있으면 응답이 올 때까지 로그인 화면 대신 빈 화면을 보여 준다(`restoring`, 로그인 화면 깜빡임 방지). 응답을 기다리는 동안 새로 로그인해 토큰이 바뀌면 늦게 온 응답은 버린다. `401`(`A002`·`A003`)이면 토큰을 지우고 로그인 화면에 남는다. 서버에 닿지 않으면 토큰은 남기고 로그인 화면을 보여 준다. 데모(local)는 `sessionStorage` `telescope-canvas:v1:user`에 저장한 사용자로 다시 로그인한다.

### 2.3 `GET /api/v1/users?q={검색어}`

공유 창(C13)과 새 페이지 창(C14)에서 사내 사람을 찾는다. 사번 · 이름 · 부서 일부로 찾고 최대 6명을 돌려준다(이름순). 응답에 `role`은 담지 않는다. 이미 권한이 있거나 고른 사람은 화면이 결과에서 뺀다.

- **서버 모드 [현재] (#150)**: `q`가 비면 backend는 빈 목록을 준다. 그래서 화면은 부르지 않고 "사번, 이름, 부서를 입력하세요."를 보여 준다(추천 없음). 입력이 250ms 멈추면 부르고, 늦게 온 응답은 버리며, 창을 닫으면 요청을 끊는다(`components/usePeopleSearch.ts`). 실패하면 "사람을 찾지 못했습니다. 잠시 후 다시 시도해 주세요."
- **데모(로컬 모드)**: `findPeople`(목업 명단). `q`가 비면 추천(같은 부서 먼저).

```json
{ "data": [{ "id": 12, "employeeNo": "2001", "name": "최예산", "dept": "AIDC사업본부", "job": "재무기획" }], "error": null }
```

데모 명단도 서버와 같이 숫자 `id`와 사번 `employeeNo`를 따로 둔다(`{ id: 4, employeeNo: "2001", ... }`). 공유 · 초대 요청의 사람 ID는 숫자 `id`로 보낸다. 예전 데모 저장분(소유자 · 공유를 사번으로 저장)은 읽을 때 숫자 `id`로 바꾼다(`shareOf`).

### 2.4 `POST /api/v1/auth/signup`

로그인 화면 아래 `회원가입`에서 가입한다(서버 모드만, `canvas.signUp` → `sync/http.ts` `signup`). 규약은 `docs/backend/api-spec.md` 3.3(#133, 승인제 #228). 응답은 `201` + 가입한 사용자(2.1의 `user`, `status: "PENDING"`)이고 **토큰은 없다**. 가입해도 로그인되지 않고, 관리자가 승인한 뒤 로그인할 수 있다(#229). 화면은 로그인 폼으로 돌아가 가입한 사번을 채우고 "가입 신청이 완료되었습니다. 관리자 승인 후 같은 사번으로 로그인해 주세요."를 보여 준다. 승인 전에 로그인하면 `403` `A007`(2.1). 거절 · 강퇴된 사번으로 가입하면 같은 계정이 새 정보로 다시 승인 대기가 되고, 응답 · 화면은 새 가입과 같다(#515, #517).


| 요청           | 설명                    | 타입      |
| ------------ | --------------------- | ------- |
| `employeeNo` | 사번                    | string  |
| `password`   | 8자 이상, UTF-8 72바이트 이하 | string  |
| `name`       | 이름                    | string  |
| `dept`       | 부서(선택, 비우면 보내지 않음)    | string? |
| `job`        | 직무(선택, 비우면 보내지 않음)    | string? |


- `role`은 보내지 않는다. 서버가 항상 `USER`로 만든다. 관리자는 서버 설정(배포 환경변수 · DB)으로만 생긴다.
- 가입 요청 중에 진행 중이던 로그인 응답이 늦게 오면 버린다(화면이 가입 완료 안내로 바뀌었으므로).
- 화면 검증(안내용): 필수값, 비밀번호 8자 이상 · 72바이트 이하, 비밀번호 확인 일치. 최종 검증은 서버가 한다.


| HTTP | 코드     | 상황                   | 화면 문구             |
| ---- | ------ | -------------------- | ----------------- |
| 409  | `A005` | 이미 가입된 사번(관리자 사번 포함) | "이미 가입된 사번입니다."   |
| 400  | `C001` | 필수값 누락, 비밀번호 규칙 위반   | 서버 메시지(`필드명: 사유`) |


local 모드는 backend가 없어 가입할 수 없다("회원가입은 서버 연결 모드(VITE_CANVAS_SYNC=server)에서만 할 수 있습니다.").

### 2.5 회원 관리 (관리자, #230, #517)

C01 회원 관리에서 쓴다(서버 모드만, `sync/http.ts` `fetchMembers` · `approveMember` · `rejectMember` · `removeMember`). 규약은 `docs/backend/api-spec.md` 3.6(#228, #515). 관리자(`ADMIN`)가 아니면 `403` `A004`.


| 메서드 · 경로                                   | 화면                                        | 응답                                              |
| ------------------------------------------ | ----------------------------------------- | ----------------------------------------------- |
| `GET /api/v1/users/members`                | C01을 열 때, `새로고침`                          | `200`, 회원 목록(최근 가입순)                            |
| `GET /api/v1/users/members?status=PENDING` | 관리자가 C00에 들어올 때(왼쪽 메뉴 `회원 관리` 옆 승인 대기 인원) | `200`, 승인 대기 회원 목록. 실패하면 숫자를 비움                 |
| `POST /api/v1/users/{id}/approve`          | `승인`                                      | `200`, 승인한 회원. 이미 승인됐으면 그대로. 없는 회원 `404` `C002` |
| `POST /api/v1/users/{id}/reject`           | `거절`(승인 대기 줄. 누르면 확인 창)                  | `200`, 거절한 회원. 승인 대기가 아니면 `409` `A010`            |
| `POST /api/v1/users/{id}/remove`           | `강퇴`(승인된 일반 회원 줄, 본인 · 관리자 제외. 누르면 확인 창) | `200`, 강퇴한 회원. 그 밖의 상태 · 관리자면 `409` `A010`       |


회원 한 명: `{ id, employeeNo, name, dept, job, role, status, createdAt }`. `status`는 `PENDING`(승인 대기) / `APPROVED`(승인됨) / `REJECTED`(거절됨) / `REMOVED`(강퇴됨), `createdAt`은 가입 시각(시간대 표기 없음, 한국 시간). C01은 전체 목록을 한 번 받아 `승인 대기` · `전체` 탭을 화면에서 거른다.

- 버튼: 승인 대기 줄은 `승인` · `거절`, 승인된 일반 회원(본인 아님) 줄은 `강퇴`. 거절됨 · 강퇴됨 줄은 버튼이 없다(당사자가 다시 가입 신청하면 승인 대기로 돌아옴). 거절 · 강퇴는 브라우저 확인 창을 거친다. 한 번에 한 명만 처리하고, 응답의 회원으로 그 줄을 바꾼다.
- 관리자 여부: 로그인 · `GET /users/me` 응답의 `user.role`. `ADMIN`이면 C00 왼쪽 메뉴에 `회원 관리`가 보인다. 역할은 토큰에 담기므로 관리자로 바뀐 사람은 다시 로그인해야 보인다.


| HTTP | 코드        | 상황                | 화면 문구                                |
| ---- | --------- | ----------------- | ------------------------------------ |
| 403  | `A004`    | 관리자가 아님(역할이 바뀜 등) | "관리자만 회원 관리를 볼 수 있습니다. 다시 로그인해 보세요." |
| 404  | `C002`    | 승인 · 거절 · 강퇴하려는 회원이 없음 | 서버 메시지                               |
| 409  | `A010`    | 그 사이 회원 상태가 바뀜(다른 관리자가 처리 등) | "회원 상태가 바뀌어 처리하지 못했습니다. 새로고침 후 다시 확인해 주세요." |
| —    | (네트워크 오류) | 서버에 닿지 않음         | "서버에 연결할 수 없습니다. 잠시 후 다시 시도해 주세요."   |


## 3. 캔버스

캔버스 하나가 데모의 세션(`sessionId`) 하나다. 서버 이벤트 로그가 원본이고, 화면은 로컬 상태를 먼저 바꾼 뒤 이벤트를 묶어 보낸다.

데모(로컬 모드)는 캔버스 목록 · 메타 · 카드 · 이벤트 로그를 `localStorage` `telescope-canvas:v1`에 저장하고, 보던 캔버스 ID를 `sessionStorage`에 둔다. 서버 모드는 목록 · 공유 · 카드가 모두 서버에 있어 브라우저에 캔버스를 저장하지 않는다(`save`는 아무것도 하지 않음, #150).

**사람 정보(`UserRef`)**: 서버 응답과 실시간 메시지의 사람은 `{ id, name, dept }`이다(backend #149). 사용자가 없으면 `name`·`dept`가 `null`이고, 화면은 `사용자 {id}`로 보인다(`nameOfUser`).

### 3.1 `GET /api/v1/canvases`

내가 볼 수 있는 캔버스 목록(페이지 홈 C00). 소유한 것과 초대받은 것을 담는다. 최근 수정 순. 서버 모드는 홈에 들어올 때마다 다시 읽는다(`loadCanvases`).


| 쿼리       | 설명                                                                               | 타입      |
| -------- | -------------------------------------------------------------------------------- | ------- |
| `filter` | `all`(최근) / `mine`(내가 만든) / `shared`(공유받은). 기본 `all`. 화면은 `all`로 받고 메뉴는 화면에서 거른다 | string? |



| 응답 `data[]` | 설명                                                  | 타입     |
| ----------- | --------------------------------------------------- | ------ |
| `id`        | 캔버스 ID                                              | number |
| `name`      | 이름                                                  | string |
| `quarter`   | 기준 시점 (예: `2026년 1분기`). 헤더 제목 옆 칩, 페이지 정보, 분석 기준에 씀 | string |
| `owner`     | 소유자 `UserRef`                                       | object |
| `myRole`    | 내 권한 `owner` / `edit` / `view`                      | string |
| `updatedAt` | 마지막 수정 시각                                           | string |
| `updatedBy` | 마지막 수정자 `UserRef`                                   | object |
| `cardCount` | 카드 수                                                | number |


- 화면 메타(`CanvasMeta`)로 바꿀 때(`metaOfServer`): `updatedAt` → `updated`, `cardCount` → `count`, `owner`·`updatedBy`는 이름, `dept`는 소유자 부서, `myRole`은 그대로 둬서 `roleOf`가 이 값을 쓴다.
- 이름 검색은 화면이 목록에서 거른다(서버 `q` 없음).
- 홈 미리보기: 로컬 모드는 저장본의 카드·연결 배치로 축소 캔버스를 그린다(`previewOf`). 서버 모드는 목록 응답에 카드 위치가 없어 캔버스를 열거나 수정할 때 캐시를 갱신하고, 홈 진입 시 카드가 있는 페이지 중 캐시가 없거나 수정 시각(`updatedAt`)이 바뀐 항목만 `GET /canvases/{id}`를 백그라운드 조회해 축소 캔버스를 그린다(`loadHomePreviews`). 조회 실패 시에는 "카드 {n}장", 빈 캔버스는 "빈 페이지"를 보여 준다.
- 데모 메타는 `myRole` 대신 `ownerId`와 초대 명단 `share`로 권한을 계산한다. `quarter`가 없는 예전 저장분은 `2026년 1분기`로 읽는다.

### 3.2 `POST /api/v1/canvases`


| 요청          | 설명                                                     | 타입         |
| ----------- | ------------------------------------------------------ | ---------- |
| `name`      | 이름. 화면은 비면 `"{부서} 페이지 {n}"`(내가 소유한 페이지 수 + 1)을 보낸다     | string?    |
| `quarter`   | 기준 시점. `2025년 1분기` \~ `2026년 4분기` 중 하나, 기본 `2026년 1분기` | string     |
| `editorIds` | 편집 권한을 줄 사람의 숫자 `id` 목록 (C14에서 `편집 가능`으로 고른 사람)        | number\[\] |


응답은 3.1의 항목 하나. `201`. 만든 사람이 소유자가 되고, `editorIds`는 `edit`으로 초대된다. C14에서 `보기 가능`으로 고른 사람이 있으면 화면은 만든 직후 3.9 `PUT /shares`로 명단 전체(편집 · 보기)를 한 번 더 보낸다(만들기 요청에는 보기 권한 칸이 없음). 이 요청이 실패하면 "공유 설정을 바꾸지 못했습니다. …"를 띄우고 페이지는 연다. 서버 모드 화면은 만든 뒤 바로 연다. 없는 사용자를 넣으면 `404 C002`("페이지를 만들지 못했습니다. 찾을 수 없는 사람이나 페이지입니다.").

### 3.3 `PATCH /api/v1/canvases/{id}` · `DELETE /api/v1/canvases/{id}`

`PATCH`는 `{ name }`만 받는다. 앞뒤 공백을 지우고 빈 문자열이면 서버는 `"제목 없는 캔버스"`(데모는 `"제목 없는 페이지"`). 화면은 응답의 이름을 쓴다. 소유자 · 편집 권한만. `DELETE`는 소유자만, `204`. 화면은 "'{이름}' 페이지를 지울까요? 공유받은 사람 모두에게서 지워집니다."를 확인한 뒤 부르고, 지운 캔버스를 보고 있었으면 페이지 홈으로 간다.


| HTTP | 코드     | 상황                        | 화면 문구                                                                                                    |
| ---- | ------ | ------------------------- | -------------------------------------------------------------------------------------------------------- |
| 403  | `K002` | 이름 변경: 보기 권한 / 삭제: 소유자 아님 | 화면에서 버튼을 숨김. 이름은 두 번 눌러도 입력칸이 열리지 않음. 그래도 받으면 "이름을 바꾸지 못했습니다. 이 페이지를 바꿀 권한이 없습니다." / "페이지를 지우지 못했습니다. …" |


### 3.4 `GET /api/v1/canvases/{id}`

캔버스를 연다. 데모는 저장한 이벤트를 새 세션에 다시 보내 상태를 복원하지만, 서버는 복원한 상태를 바로 돌려준다. 서버 모드 화면은 응답을 화면 카드로 바꾼 뒤(`sync/snapshot.ts` `fromSnapshot`) 비교 · 태그 계산용 목업 세션에 같은 상태를 다시 넣는다(`replayEvents`). 문서 카드의 `docId`가 숫자면 5.2로 문서를 받아 둔다.


| 응답 `data`  | 설명                                                                                                                                                                                                                           | 타입         |
| ---------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------- |
| `meta`     | 3.1의 항목 하나(`{ id, name, quarter, owner, myRole, updatedAt, updatedBy, cardCount }`). 화면은 홈 목록에도 넣어 페이지 정보가 홈을 거치지 않고 열어도 보이게 한다                                                                                              | object     |
| `cards`    | 카드 목록. 공통 `{ id, kind, x, y, memo?, memoVersion?, memoBy?, createdBy? }` + 종류별 필드(3.5). 메모 카드는 `text`, `textVersion`(`memo` · `memoBy` 없음). `createdBy`는 만든 사람, `memoBy`는 카드 메모를 단 사람(#186, 예전 카드 메모는 `null`). 둘 다 `UserRef` | Card\[\]   |
| `links`    | `{ id, source, target, memo, memoVersion, memoBy? }` 목록. `memoBy`는 선 메모를 마지막으로 고친 사람 `UserRef`                                                                                                                               | Link\[\]   |
| `lastSeq`  | 마지막 이벤트 번호                                                                                                                                                                                                                   | number     |
| `warnings` | 복원하지 못한 카드의 이유. 서버는 표 카드의 원본 표가 있는지 확인하지 않으므로 표 카드 원본 없음은 여기에 오지 않는다(#266, 아래). 비어 있지 않으면 화면이 "'{이름}' 캔버스 일부를 복원하지 못했습니다. 자료가 바뀌었을 수 있습니다."                                                                                  | string\[\] |


화면은 모르는 `kind`의 카드를 버린다. 메모 카드 작성자와 선 메모 작성자는 `UserRef`의 이름으로 표시한다.


| HTTP | 코드     | 상황              | 화면 문구                                                     |
| ---- | ------ | --------------- | --------------------------------------------------------- |
| 403  | `K001` | 권한 없음(공유가 풀림 등) | "캔버스를 열지 못했습니다. 권한이 없거나 연결이 끊겼을 수 있습니다." (네트워크 오류와 같은 문구) |
| 404  | `C002` | 없는 캔버스          | 위와 같음                                                     |


일부 카드를 복원하지 못해도 `409`가 아니라 `200` + `warnings`로 받는다(`docs/backend/api-spec.md` 5.4). 서버는 표 카드를 원본 표가 있는지와 상관없이 저장한 `tableId` · `rows` · `cols` · `edits` 그대로 돌려주고, 원본 표를 확인하거나 `warnings`를 달지 않는다(#266 결정: 열 때마다 canvas가 retrieval을 조회하지 않음). 원본 없음 · 찾지 못한 행은 화면이 표 카드를 그리며 4.2를 다시 불러 판단한다(8장). 데모(로컬 모드)는 이벤트 재생이 실패하면 "'{이름}' 페이지 일부를 복원하지 못했습니다. 자료가 바뀌었을 수 있습니다."를 띄운다.

### 3.5 카드·연결 타입

좌표(`x`, `y`)는 화면 배치용이며 컨텍스트에 들어가지 않는다. 카드·연결 ID는 화면이 UUID로 만든다(여러 사람이 동시에 만들어도 겹치지 않게).

여러 사람이 고칠 수 있는 글은 버전을 갖는다: 메모 카드 본문 `textVersion`, 카드 메모 `memoVersion`, 선 메모 `memoVersion`(캔버스 열기 응답에 함께 온다).


| `kind`    | 필드                                                                              | 설명                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| --------- | ------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `table` | `tableId`, `rows`, `cols`, `vcol`, `edits`, `sort`, `rowKeys`, `datasetVersion` | 공시 표 카드. `vcol`은 비교 기준 열(없으면 `cols[0]`), `edits`는 `"r,c": 값`, `sort`는 `[key, desc]` 또는 `null`. `rowKeys`는 `rows` 순서의 행 식별자(응답 행의 `rowKey`, 형식은 4.2), `datasetVersion`은 그 행 번호를 딴 적재 판이다 — 적재 판이 바뀌어 행 순서가 달라졌을 때 `r`을 다시 맞추는 데 쓴다(4.2 행 위치 안정성). 예전 저장본에는 둘이 없다. **`rowKeys` · `datasetVersion`은 제안이다**: 저장하려면 3.6 `add_card` · `add_rows` · `remove_row`에 필드를 더하고 canvas가 저장해야 해서 canvas 이벤트 계약 변경이 필요하다(9장). 화면 코드도 아직 보내지 않는다 |
| `compare` | `sources`                                                                       | 비교 카드(표 생성). 원본 표 카드 ID 목록                                                                                                                                                                                                                                                                                                                                                                                                                 |
| `chart`   | `sources`, `compareId?`                                                         | 예전 저장본의 시각화 카드. 시각화는 비교 카드에 합쳐 새로 만들지 않고, 화면은 시각화를 펼친 비교 카드로 보여 준다(`docs/frontend/canvas-cards.md` D35). 예전에는 `create_compare`(`view: chart`)로 등록해 같은 비교 계산을 썼다. `compareId`는 비교 카드에서 만들었을 때                                                                                                                                                                                                                                                                                                                                         |
| `doc`     | `docId`                                                                         | IR·AR·뉴스·사내 자료 카드                                                                                                                                                                                                                                                                                                                                                                                                                          |
| `memo`    | `author`, `text`                                                                | 메모 카드. 종류 구분 없음                                                                                                                                                                                                                                                                                                                                                                                                                            |
| `dash`    | `panel`                                                                         | 대시보드 카드. `panel`은 4.4 패널 ID                                                                                                                                                                                                                                                                                                                                                                                                                |


메모 카드를 뺀 모든 카드는 `memo`(카드 메모)를 가질 수 있다. 지금 화면에는 카드 메모 입력칸이 없고(새 메모는 카드 오른쪽 위 `+`로 메모 카드를 달아 씀) 예전 저장본의 카드 메모만 읽기 전용으로 보인다. `set_card_memo`는 저장 · 재생 · 다른 사람 변경 반영용으로 남아 있다. 연결은 `source`, `target`, `memo`(선 메모)만 갖는다. 관계 종류(근거 · 설명 · 반박)는 저장하지 않고 분석에서 에이전트가 판단한다.

메모 3종은 단 사람만 고치고 지운다(소유자도 예외 없음). 화면은 메모 카드의 `createdBy.id`, 카드 메모 · 선 메모의 `memoBy.id`, 다른 사람 변경 메시지의 `author.id`로 작성자를 판단해 입력칸 · `✕` · `연결 해제`를 숨긴다. 서버도 같은 규칙으로 막는다(`403 K004`, 화면은 "다른 사람이 단 메모는 고치거나 지울 수 없습니다. 새로고침하면 서버 상태로 돌아갑니다."). 작성자를 모르는 예전 카드 메모는 아무도 고치지 못한다. 남의 선 메모가 달린 연결은 끊지 못하고, 남의 카드 메모나 닿는 선 메모가 있는 카드도 지우지 못한다(카드와 함께 사라지므로). `전체 지우기`만 남의 메모 카드도 지운다. 전체 지우기는 이벤트 하나 `clear_cards`로 보낸다(규칙: `docs/backend/api-spec.md` 5.3, #170).

메모 3종(카드 메모 · 메모 카드 · 선 메모)은 모두 사용자가 쓴 글이다. 분석(7.2)에서 에이전트가 문장마다 지시 · 근거 · 의견으로 가린다.

### 3.6 `POST /api/v1/canvases/{id}/events`

카드·연결 조작을 묶어 보낸다. 화면은 150ms 동안 모은 이벤트를 한 번에 보낸다. 실패하면 화면이 같은 묶음을 **같은 `requestId`로** 다시 보낸다(서버는 한 번만 저장).
저장 규칙은 `docs/backend/api-spec.md` 5장, 결정 이유는 `docs/backend/canvas.md`.


| 요청          | 설명                                      | 타입        |
| ----------- | --------------------------------------- | --------- |
| `requestId` | 묶음마다 화면이 만드는 UUID. 같은 묶음을 다시 보낼 때는 같은 값 | string    |
| `events`    | 이벤트 목록. 작성자는 토큰의 사용자                    | Event\[\] |



| HTTP       | 상황                                                                        | 화면 문구                                                                                       |
| ---------- | ------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------- |
| 403        | 보기 권한 (`K002`)                                                            | "보기 권한만 있습니다." (화면은 보기 권한이면 편집 도구를 숨기고 보내지 않음)                                              |
| 그 밖의 4xx   | 형식 오류 등. 묶음을 버리고 다시 보내지 않음                                                | "조작을 반영하지 못했습니다. 새로고침 후 다시 시도하세요."                                                          |
| 네트워크 · 5xx | 같은 `requestId`로 다음 전송 때 다시 보냄                                             | "서버에 연결하지 못했습니다. 연결되면 다시 보냅니다."                                                             |
| 409        | 다른 사람이 같은 글을 먼저 고침 (`K003`). `data`: `{ targetId, field, text, version }` | "다른 사람이 먼저 고쳤습니다. 최신 글로 바꿨으니 확인한 뒤 다시 고쳐 주세요." 충돌한 글만 최신으로 바꾸고 나머지 조작은 새 `requestId`로 다시 보냄 |



| 응답 `data`           | 설명                                                                 | 타입            |
| ------------------- | ------------------------------------------------------------------ | ------------- |
| `lastSeq`           | 반영 후 마지막 이벤트 번호                                                    | number        |
| `firstChangedLayer` | 처음 바뀐 컨텍스트 층 (`L1_sources` / `L2_workspace` / `L3_edits` / `null`) | string \| null |
| `textVersions`      | 이번 묶음으로 바뀐 글의 새 버전 `{ 카드·연결 ID: { text?, memo? } }`                | object        |


이벤트 종류 (`type`과 필드):


| `type`            | 필드                                          | 활동 로그 문구                                                                           |
| ----------------- | ------------------------------------------- | ---------------------------------------------------------------------------------- |
| `add_card`        | `cardId`, `tableId`, `rows`, `cols`         | 공시 표를 올림                                                                           |
| `add_rows`        | `cardId`, `rows`                            | —                                                                                  |
| `remove_row`      | `cardId`, `r`                               | —                                                                                  |
| `select_period`   | `cardId`, `c`                               | — (비교 열이 `cols[0]`이 아니면 `add_card` 뒤에 함께 보냄)                                       |
| `sort_card`       | `cardId`, `key`, `desc`                     | — (`key`가 `null`이면 정렬 해제)                                                          |
| `edit_cell`       | `cardId`, `r`, `c`, `value`                 | 값을 수정함                                                                             |
| `revert_card`     | `cardId`                                    | — (화면에서 보내지 않음. 받으면 수정값을 모두 지움)                                                    |
| `add_doc`         | `cardId`, `docId`                           | 자료를 올림                                                                             |
| `add_dash`        | `cardId`, `panel`                           | 대시보드를 올림                                                                           |
| `add_memo`        | `cardId`, `text`, `author`                  | 메모를 남김. 서버 모드에서는 `author`를 보내지 않고 서버가 토큰으로 정함                                      |
| `edit_memo`       | `cardId`, `text`, `baseVersion`             | 메모를 고침. 만든 사람만(아니면 `403 K004`)                                                     |
| `set_card_memo`   | `cardId`, `text`, `baseVersion`             | 카드 메모를 고침. 빈 값이면 지움                                                                |
| `set_link_memo`   | `linkId`, `text`, `baseVersion`             | 선 메모를 고침. 빈 값이면 지움                                                                 |
| `create_compare`  | `cardId`, `sources`, `view?`                | 비교 카드를 만듦. 비교 카드(`view: compare`, 기본) 또는 예전 시각화 카드(`view: chart`, 예전 저장본 호환. D35 뒤 화면은 보내지 않음). 공시 표 카드가 2장 이상일 때만 |
| `confirm_mapping` | `conceptId`, `company`, `cells`, `accepted` | 계정 대응을 확인함. 확인(`true`) · 취소(`null`). 거부(`false`)는 화면이 보내지 않고 예전 기록은 쓰지 않는다(D34). 같은 개념 · 회사의 이전 값을 덮어씀           |
| `add_link`        | `linkId`, `source`, `target`                | 카드를 연결함. 같은 두 카드 사이(방향 무관)와 자기 자신 연결은 화면이 막음                                       |
| `remove_link`     | `linkId`                                    | 연결을 지움. 남이 단 선 메모가 있으면 `403 K004`                                                  |
| `remove_card`     | `cardId`                                    | 카드를 지움. 서버가 그 카드의 연결과 비교 원본에서도 뺌                                                   |
| `clear_cards`     | —                                           | 카드를 모두 지움(`전체 지우기`). 카드와 연결을 모두 지우고, 남의 메모 카드도 지우는 유일한 이벤트 (#170)                  |
| `move_card`       | `cardId`, `x`, `y`                          | 좌표만 저장. 컨텍스트·활동 기록에 영향 없음                                                          |


활동 로그 문구는 화면 목업(`stores/canvas.ts` `ACT`) 기준이며, 로컬 문구 뒤에는 `({cardId})`가 붙는다.

예전 저장본 읽기: 프롬프트 카드(`kind: prompt`)는 메모 카드로, 카드 · 연결의 `prompt`는 `memo`로, 이벤트 `add_prompt` · `edit_prompt` · `set_card_prompt` · `set_link_prompt`는 `add_memo` · `edit_memo` · `set_card_memo` · `set_link_memo`로 바꿔 재생한다. `set_memo_type`, `set_link`와 `add_link`의 `rel`, `add_memo`의 `memoType`은 무시한다.

```json
{ "requestId": "6f1c2a1e-6c1e-4d0f-9a43-7d3f8a0b9c21",
  "events": [
  { "type": "add_card", "cardId": "0d9f…", "tableId": "SKT_2026Q1_is", "rows": [3, 5], "cols": [0, 1], "x": 120, "y": 80 },
  { "type": "add_link", "linkId": "5b2e…", "source": "0d9f…", "target": "a71c…" },
  { "type": "set_link_memo", "linkId": "5b2e…", "text": "이 IR 수치가 표의 감소를 설명함", "baseVersion": 0 },
  { "type": "create_compare", "cardId": "c3d4…", "sources": ["0d9f…", "e8a1…"], "x": 740, "y": 640 }
] }
```

- 새 카드를 만드는 이벤트(`add_card`, `add_doc`, `add_dash`, `add_memo`, `create_compare`)는 위치(`x`, `y`)를 함께 보낸다. 예전 시각화 카드는 `create_compare`(`view: chart`)로 만들었다. 시각화를 비교 카드에 합친 뒤(D35)에는 보내지 않는다.
- `baseVersion`은 고치기 시작할 때 알고 있던 그 글의 버전이다. 한 묶음 안에서 같은 글을 여러 번 고쳤으면 마지막 것만 보낸다(같은 카드의 이동도 마지막 위치만).
- 화면 안(목업 계산 엔진)에서는 기존 snake_case 형식(`card_id`)을 쓰고, 서버로 보낼 때만 이 형식으로 바꾼다(`services/frontend/src/sync/protocol.ts`).

### 3.7 `GET /api/v1/canvases/{id}/activities`

활동 로그. 최근 순, 최대 200건. 서버 모드는 캔버스를 열 때(다시 읽을 때 포함) 읽어 `activity`를 바꾸고, 그 뒤 다른 사람의 변경은 실시간 메시지로 앞에 쌓는다(`loadActivities`, #150). 실패하면 비워 둔 채 콘솔에만 남긴다. 이름 변경은 활동 로그에 남지 않는다(backend 기준). 데모는 로그를 캔버스 저장본에 쌓는다(공유 권한 변경 "공유 권한을 바꿈" 포함).

```json
{ "data": [{ "author": { "id": 2, "name": "박망", "dept": "네트워크센터" }, "text": "카드를 연결함", "cardId": null, "createdAt": "2026-11-25T09:31:00" }], "error": null }
```

### 3.8 `GET /api/v1/canvases/{id}/card-tags`

카드별 개념 태그. 자료 검색 사이드바의 추천 기준(관련 뉴스 추천, 3사 비교 인사이트 정렬)에 쓴다. 같은 개념 카드끼리 점선으로 자동 연결하는 기능은 없앴다. 이벤트를 보낸 뒤, 캔버스를 연 뒤, 다른 사람 변경을 반영한 뒤 다시 부른다. 분석은 이 값을 쓰지 않고 기준 시점으로 거른 근거(7.6)에서 태그를 다시 만든다.

```json
{ "data": { "c1": ["da", "capex"], "c4": ["da"] }, "error": null }
```

### 3.9 `GET /api/v1/canvases/{id}/shares` · `PUT /api/v1/canvases/{id}/shares`

페이지 정보 창(C13). `GET`은 권한 있는 사람 전원, `PUT`은 소유자만 부른다. 서버 모드는 창을 열 때 `GET`으로 읽고(`loadShares`, 읽는 동안 "명단을 불러오는 중입니다."), 초대 · 권한 변경 · 권한 삭제를 할 때마다 바뀐 명단 전체로 바로 `PUT`을 부른다(따로 저장 버튼 없음). 응답으로 화면 명단을 바꾼다. 데모는 `canvas.setShare`가 저장본의 `share`를 바꾼다.


| 응답 필드     | 설명                                                                                | 타입         |
| --------- | --------------------------------------------------------------------------------- | ---------- |
| `ownerId` | 소유자 숫자 `id`(바꿀 수 없음)                                                              | number     |
| `owner`   | 소유자 `UserRef`                                                                     | object     |
| `members` | 직접 초대한 사람 `{ userId, role, name, dept }`. `role`은 `edit` / `view`. 목록에서 빠지면 권한 삭제 | object\[\] |


요청(`PUT`)은 `{ userId, role }`만 보낸다.

```json
{ "members": [{ "userId": 12, "role": "view" }] }
```

권한 계산 순서: 소유자 → 직접 초대 권한. 둘 다 아니면 권한 없음. 바꾼 결과는 활동 로그에 "공유 권한을 바꿈"으로 남는다.


| HTTP | 상황                            | 화면 문구                                             |
| ---- | ----------------------------- | ------------------------------------------------- |
| 403  | 소유자가 아닌 사람(편집 · 보기 권한)이 `PUT` | 화면은 공유 창을 읽기 전용으로 보여 줌 ("공유 설정은 소유자만 바꿀 수 있습니다.") |
| 404  | `C002` 없는 사용자                 | "공유 설정을 바꾸지 못했습니다. 찾을 수 없는 사람이나 페이지입니다."          |


### 3.10 실시간 연결 (WebSocket · STOMP)

다른 사람의 변경·커서·접속자는 WebSocket(STOMP)으로 받는다. 주소·메시지 형식은 `docs/backend/api-spec.md` 5.5·5.6, 선정 이유는 11장.


| 화면 동작    | 방법                                                                                                                                                                                                                                                                               |
| -------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 연결       | `wss://{호스트}/api/v1/ws`, `CONNECT` 헤더 `Authorization: Bearer {토큰}`. 끊기면 3초 뒤 다시 연결                                                                                                                                                                                               |
| 캔버스 열기   | 구독(`/topic/canvases/{id}/events` 등) → `GET /canvases/{id}` → `lastSeq` 뒤 메시지만 반영                                                                                                                                                                                                 |
| 다른 사람 변경 | `firstSeq`가 내 마지막 번호 + 1이면 반영, 아니면 캔버스를 다시 조회. 내 `requestId`면 번호만 올림                                                                                                                                                                                                             |
| 커서       | 마우스 위치를 캔버스 좌표로 `/app/canvases/{id}/cursor`에 50ms마다 최대 1번. 받은 커서 중 내 것은 무시                                                                                                                                                                                                       |
| 접속자      | `/app/canvases/{id}/presence`로 지금 목록을 한 번 받고, `/topic/canvases/{id}/presence`로 들어옴·나감 반영. 헤더의 `접속 {n}명` 버튼에서 접속자 팝오버를 열어 다른 협업자를 선택해 커서 위치를 따라갈 수 있음(커서 미수신·대상 퇴장·연결 단절 시 안내 후 안전 종료, #244). 커서 옆에도 이름. 이름은 메시지의 `user.name`을 기억해 쓰고(`rememberPerson`, `nameOf`), 모르면 `사용자 {id}` |
| 권한 알림    | `/user/queue/canvases`: `revoked`·`deleted`면 남은 조작을 보내고 페이지 홈으로("이 캔버스를 볼 권한이 없습니다." · "캔버스가 삭제되었습니다."), `role_changed`면 편집 도구를 권한에 맞춤                                                                                                                                           |
| 재접속      | 다시 연결되고 구독을 마치면 보내지 못한 조작을 먼저 보낸 뒤 캔버스를 다시 조회. 끊기면 다른 사람 커서를 지움                                                                                                                                                                                                                  |


화면 구현은 `services/frontend/src/sync/`(연동 계층)이고, 환경변수 `VITE_CANVAS_SYNC=server`일 때만 켜진다(기본은 목업, 배포 이미지는 server, #179). 주소는 `VITE_API_BASE`(비우면 화면과 같은 출처)에 `/api/v1`을 붙인다. 토큰은 로그인 응답에서 받는다(2.1). 회원가입 응답에는 토큰이 없다(2.4, #228). 받은 커서 중 내 것은 로그인 사용자의 숫자 `id`(`user.id`)로 거른다.

## 4. 공시

### 4.1 `GET /api/v1/filings/search`

자료 검색 통합 검색의 `공시 재무 데이터` 목록. 질문 문장을 회사명과 낱말로 나눠 찾고(조사 · `비교` · `추이` 같은 불용어 제외), 회사가 나오면 그 회사 표만 돌려준다. 낱말마다 계정 이름 검색과 개념 사전 확장을 합쳐 표 단위로 묶고 점수 순. 데모는 `local/server.ts` `searchQuestion`(문자 bigram BM25 + 개념 사전, 임베딩 검색 자리).


| 쿼리  | 설명                          | 타입     |
| --- | --------------------------- | ------ |
| `q` | 검색어 또는 질문 문장. 빈 값이면 호출하지 않음 | string |



| 응답 `data[]`                                              | 설명                                          | 타입         |
| -------------------------------------------------------- | ------------------------------------------- | ---------- |
| `tableId`, `company`, `title`, `basis`, `period`, `unit` | 표 정보. `basis`는 연결/별도                        | string     |
| `score`                                                  | 점수                                          | number     |
| `hits[]`                                                 | 찾은 행 `{ r, label, grp, why }`. `why`는 찾은 이유 | object\[\] |

서버는 공시(분기 · 반기 · 사업보고서)마다 같은 표를 따로 돌려준다(예: `SKT 현금흐름표, 간접법` × 공시 수). 화면(`api.ts` `latestPerTable`)은 `parseTableTitle`로 표 이름을 간결하게 정규화(`재무상태표` · `손익계산서` · `포괄손익계산서` · `현금흐름표`)해 `company · basis · title` 기준으로 한 줄로 묶고(점수 순서 유지, 시기별 표기 차이 통합), 이전 공시들은 `versions`(최신 순)에 보존한다. 기본 선택과 목록 순서는 `defaultFilingVersion` · `sortFilingsByCutoff`로 페이지 기준 시점에 맞는 공시를 우선 노출하며, `SourcePanel` 줄은 `[회사]`(`SK브로드밴드`→`SKB`) · 표 이름 · `[연결/별도]` 태그와 우측 `원문` · 분기 토글 팝오버를 표시한다. 공시 접수일(`tableId`의 14자리 접수번호 앞 8자리) 또는 보고기간이 페이지 기준 시점보다 뒤면 검색 목록에서는 빼지 않고, `SourceOverlay`(원본 창)에 진입했을 때 상단 `기준 시점 이후 공시` 안내 배너로 알린다. research가 `limit`을 넘기지 않아 retrieval 기본 20개에서 잘리므로, 같은 표 반복이 20칸을 채우면 다른 표가 안 올 수 있다(backend와 논의).


### 4.2 `GET /api/v1/filings/tables/{tableId}`

공시 표 원본. 표 카드, 원본 보기(행 고르기), 비교 카드, 캔버스 복원(3.4)이 쓴다. 화면은 같은 표를 한 번만 받아 둔다.
원본은 DuckDB 재무 수치 판(XBRL 적재)이고, DuckDB는 `services/retrieval`만 읽는다(루트 `AGENTS.md` 3장). backend가 retrieval을 불러 이 형식으로 내보낸다.

`tableId`는 `{rceptNo}:{roleCode}`(예: `20260515000123:D210000`)다. 같은 접수번호를 다시 적재해도 바뀌지 않아야 한다. 카드는 원본 대신 이 값과 고른 행·열, 수정값만 저장하고 다시 조회한다(3.5).

**행 위치 안정성.** 카드의 고른 행(`rows`)과 수정값(`edits`의 `"r,c"` 키)은 행 번호 `r`로 저장하고 조작 이벤트(`add_rows` · `remove_row` · `edit_cell`, 3.6)도 `r`로 보낸다. 그래서 `tableId`만 안정적이면 부족하다: **행 번호도 같아야** 복원한 카드가 같은 계정을 가리킨다. 행 순서가 밀리면 수정값이 다른 계정에 붙는다. 계약은 다음과 같다.

- 서버는 같은 `tableId`를 다시 적재할 때 행 순서를 유지한다. 행은 같은 원본 XBRL의 presentation 트리에서 `display_order`로 뽑으므로, 적재기(`loader_version`)를 바꾸지 않으면 같은 순서가 나온다.
- 적재기를 바꿔 순서를 유지할 수 없으면 `dataset.version`(= `filing.loader_version`)을 올린다. 화면은 카드에 저장한 `datasetVersion`과 응답의 `dataset.version`을 비교해 복원 방법을 고른다.


| 저장된 `datasetVersion` | 복원                                                                     |
| -------------------- | ---------------------------------------------------------------------- |
| 응답과 같음               | `rows` · `edits`의 `r`을 그대로 쓴다                                          |
| 응답과 다름 · 없음(예전 저장본)  | 저장해 둔 행 식별자 `rowKeys`(3.5)로 행을 다시 찾아 `r`을 옮기고, `edits` 키도 새 `r`로 바꿔 쓴다 |


행 식별자는 응답 행의 `rowKey`다: `conceptId|축=멤버|축=멤버`(축 이름순, 합계(기본) 멤버는 뺀다. 합계 멤버만 있는 행은 `conceptId` 그대로). 예: `ifrs-full_PropertyPlantAndEquipment|ifrs-full_ClassesOfPropertyPlantAndEquipmentAxis=ifrs-full_LandMember`. 같은 개념이 기초 · 기말처럼 다른 라벨로 두 번 나오면 `rowKey`가 같은 행이 둘일 수 있다. 이때는 같은 키 안에서 나온 순서(`r` 순)로 짝짓는다. 옮길 행을 찾지 못하면 그 행과 수정값을 **버리지 않는다**: 카드에 "행 {n}개를 찾지 못했습니다" · "수정한 값 {n}개를 옮기지 못했습니다"를 표시하고, 사용자가 지우거나 다시 고를 때까지 저장된 값을 남긴다(8장). `rowKeys`가 없는 예전 저장본은 행을 옮기지 못하므로 같은 안내만 보인다.

화면 구현 상태: `rowKeys` · `datasetVersion`은 아직 저장 · 비교하지 않는다(3.5 제안). 지금 화면은 저장한 행 번호가 받은 표의 행 범위를 벗어난 경우만 "찾지 못한 행"으로 보고, 그 행의 수정값을 "옮기지 못한 수정값"으로 센다(`components/tableCardStatus.ts`). 행 순서만 바뀐 경우는 아직 알아채지 못한다.


| 응답 `data`                                          | 설명                                                                                                         | 타입            |
| -------------------------------------------------- | ---------------------------------------------------------------------------------------------------------- | ------------- |
| `tableId`, `rceptNo`, `company`, `title`, `noteNo` | 표 식별. `rceptNo`는 DART 접수번호, `noteNo`는 주석 번호(`"12"`, `"15-1"` 같은 문자열, 재무제표 본문은 `null`). 화면(`api.ts` `parseTableTitle` · `tableTitle`)은 XBRL 표 코드(`D2`~`D5`, 별도 `…5`)와 옛 공시 영어 제목·시기별 표기 차이를 간결한 한글 표 이름(`재무상태표` · `손익계산서` · `포괄손익계산서` · `현금흐름표`)과 회계 분류 상세(`성격별 분류` · `기능별 분류` · `유동/비유동법` · `간접법`)로 분리해 표시한다. 회사명은 `companyLabel`로 `SK브로드밴드`→`SKB`로 표기한다 | string        |
| `rceptDate`                                        | 공시 접수일(발행일). 기준 시점 필터에 씀                                                                                   | date          |
| `reportCode`                                       | DART 보고서 코드(`11011` 사업, `11012` 반기, `11013` 1분기, `11014` 3분기)                                              | string        |
| `basis`, `period`, `unit`                          | 연결/별도, 보고 기간 끝(`2026-03-31`), 단위(XBRL 표는 `원`). 화면은 `period`를 `1Q26` · `2025`(사업보고서)로 보인다(`api.ts` `periodLabel`) | string        |
| `caption[]`                                        | 표 위 설명                                                                                                     | string\[\]    |
| `cols[]`                                           | 열 이름 (`당기`, `전기` 등). 화면은 `colPeriods`로 절대 시점으로 바꿔 쓴다: 3개월 `3Q26`, 누적 `3Q26 누적`, 연간 `2025`, 시점 `4Q25말`(`api.ts` `colLabel`). 그래야 표 카드에서 분기가 보이고 근거의 기준 시점 거르기(`quarterIndex`)가 동작한다 | string\[\]    |
| `colPeriods[]` | 열마다 `{ type: "instant" \| "duration", start, end }`. 회사·기간 비교에 씀 | object[] |
| `rows[]`                                           | `{ r, label, path, grp, depth, notes, values, acodes, conceptId, stdConceptId, rowKey, negated }`. `notes`는 이 행이 가리키는 주석 번호 | Row\[\]       |
| `headerRows`, `labelCols`, `raw`                   | 원본 표 그리기용. XBRL 표는 원본 셀 위치가 없을 수 있어 `raw: []` 허용. 이때 화면은 `cols`(머리 행)와 `rows`(계정 · 값, `depth` 들여쓰기)로 `raw`를 만들어 원본 보기(행 고르기)에 그린다(`headerRows` = 1). 원본 보기에서 표시 단위(`원본 단위` · `십억원`)를 바꿀 때는 금액 셀에 한해 `rows[].values`를 환산해 표시하고 저장·올리기 값은 원본을 유지한다 | —             |
| `dataset`                                          | `{ version, loadedAt }`. 이 표를 읽은 적재 판                                                                      | object        |
| `supersededBy` | 정정 공시로 바뀐 경우 새 `tableId`, 아니면 `null` | string \| null |


행 필드:

- `values[c]`: 원본 단위 숫자. 값이 없는 셀은 `null`이다. 화면은 "—"로 그리고 누락 수를 카드에 표시한다(8장)
- `acodes[c]`: 셀의 XBRL 개념 ID
- `conceptId`: 이 행의 XBRL 개념(`ifrs-full_Revenue`, 회사 확장 개념 `entity00159023_…` 포함)
- `stdConceptId`: 회사가 달라도 같은 계정이면 같은 값(표준 개념). 대응이 없으면 `null`. 비교·시각화는 이 값으로 맞춘다(6.1)
- `rowKey`: 행 식별자(형식은 위 행 위치 안정성). 없으면 생략될 수 있다
- `negated`: `true`면 화면에서만 부호를 뒤집어 보인다(표 카드 · 원본 창, `api.ts` `shown`). `values`는 원본 값이고, 편집 저장 · 비교·차트 합계 · 근거 줄 · Agent 입력은 원본 값을 쓴다(공시·표마다 `negated` 여부가 달라 계산·비교는 원본 값 기준). 없으면 `false`

이번 범위의 표는 재무상태표 · 손익계산서 · 포괄손익계산서 · 현금흐름표(연결 · 별도)와 공시 주석 표(차원 있는 표, #305)다. 주석 표는 표준 주석(`{접수번호}:D8xxxx0` · `D8xxxx5`)과 회사가 만든 주석(`{접수번호}:U8xxxx0` · `U8xxxx5`, 4사 데이터 80개 표)을 모두 포함한다. 자본변동표는 뺀다(9장).


| HTTP | 코드       | 상황                                  | 화면                                                                                       |
| ---- | -------- | ----------------------------------- | ---------------------------------------------------------------------------------------- |
| 404  | `C002`   | 없는 표                                | 표 카드에 "원본을 찾을 수 없습니다"와 저장된 `tableId`를 표시. 카드는 지우지 않음. 404 · 410 난 표는 새로고침 전까지 다시 요청하지 않는다(#417). 다른 오류는 다시 시도                                     |
| 410  | (제안, 9장) | 적재 판이 바뀌어 이 `tableId`를 더 이상 만들 수 없음 | 위와 같은 상태 + "자료가 바뀌었을 수 있습니다". `supersededBy`가 있으면 새 표 열기를 제안(화면 미구현: 지금은 404와 같은 상태만 보임) |


행의 주석 번호를 눌러 주석 표로 갈 때(데모 `api.noteTable(rceptNo, noteNo)`)는 `GET /api/v1/filings/tables?rceptNo=&noteNo=`로 `tableId`를 찾는다. 없으면 `data: null`. `noteNo`는 `"15-1"` 같은 하위 번호도 문자열 그대로 비교한다. 화면 구현 상태: research에 이 엔드포인트가 아직 없어 서버 모드에서는 `api.noteTable`이 `null`을 돌려주고 주석 버튼이 보이지 않는다(9장, #418).

#### 참고: 적재 필드 대응 (DuckDB → 응답)


| 응답                                  | DuckDB                                                                                       |
| ----------------------------------- | -------------------------------------------------------------------------------------------- |
| `tableId`                           | `filing.rcept_no`(14자리) + `role.role_uri` 끝의 `[DU]\d{6}` → `{접수번호}:[DU]\d{6}` (`role-D822100a` · `role-U801300a`처럼 끝에 영문 접미사가 붙은 정의 전용 role은 표 ID 생성 대상에서 제외) |
| `title`, `basis`                    | `role.definition` 한국어 부분, role 코드 끝자리 0=연결 · 5=별도                                            |
| `rceptDate`, `reportCode`, `period` | `filing.rcept_date`, `report_code`, `period_end`                                             |
| `rows[].label`, 순서, `depth`         | `fact_annotation.concept_label`, `display_order`, `presentation` 트리                          |
| `values`, `acodes`, `unit`          | `fact_numeric.value`, `concept`, `unit.numerator`(`iso4217:KRW` → `원`)                       |
| `colPeriods`                        | `context.period_type`, `start_date`, `end_date`                                              |
| `stdConceptId`                      | `ifrs-full_*` · `dart_*`는 그대로, 회사 확장 개념은 `concept_match`(`relation='same'`)의 `match_concept` |
| `dataset`                           | `filing.loader_version`, `loaded_at`                                                         |
| `supersededBy`                      | 정정 전 접수번호를 `replaces`에 담은 정정본 공시를 찾아 `{그 공시의 rcept_no}:{같은 roleCode}`, 없으면 `null` (아래)       |


**`supersededBy`는 역방향으로 찾는다.** `filing.replaces`는 **정정본** 행에 있고 그 정정본이 **교체한 이전** 접수번호 목록이다(적재기 `services/ingestion-worker/loaders/xbrl.py`: 같은 회사 · 보고서 종류 · 기간 말의 zip이 여럿이면 접수번호가 가장 늦은 것만 적재하고 앞 접수번호를 `replaces`에 남긴다). 정정 전 공시는 `filing`에 **적재되지 않는다**. 그래서 정정 전 표의 `supersededBy`를 `filing.replaces`에서 그대로 읽으면 정정본 `tableId`가 나오지 않는다. 정정 전 `rcept_no`를 `replaces`에 담은 공시를 찾아야 한다(`WHERE list_contains(replaces, {정정 전 rcept_no})`). 찾은 정정본에 같은 `roleCode`의 role이 있으면 `{정정본 rcept_no}:{roleCode}`가 `supersededBy`이고, 그 role이 없거나 정정본이 없으면 `null`이다. 정정 전 `tableId`는 적재본에 없으므로 이 조회는 404 · 410(위 표)을 돌려줄 때 함께 한다.

### 4.3 `GET /api/v1/insights`

자료 검색 `인사이트` 탭의 AI 해석 비교 테이블. 카드마다 3사 수치 증감, AI 해석, 근거 뉴스를 담는다. 수치는 코드로 계산하고 LLM은 해석 문장만 쓴다(설계서 3장). **AI 해석 생성은 MVP 밖이다(#323).** 만들 곳과 담당이 정해지지 않았고 뉴스 수집기도 없다(#322). 그 전까지 화면은 `ai` · `news[]` 칸에 목업 글 대신 아직 가져오지 못했다는 문구를 보여 준다(`docs/frontend/canvas-cards.md` D30).


| 쿼리         | 설명                                                                    | 타입      |
| ---------- | --------------------------------------------------------------------- | ------- |
| `q`        | 주제. 있으면 그 낱말이 닿는 개념의 카드만 (화면은 지금 보내지 않음: `공시·뉴스` → `뉴스`는 캔버스 개념과 겹치는 순으로만 정렬) | string? |
| `asOfDate` | 기준 시점. 이 시점 이전 공시·뉴스만                                                 | string  |


화면 구현 상태: 목업 3사 비교 인사이트(`peerFacts`, 1Q26)는 화면에서 제거했다(#324). 둘러보기 탭은 연간 인사이트(4.4)만 표시하고(관련 뉴스는 `공시·뉴스` → `뉴스`), 연간 인사이트의 `ai` · `news[]` 칸에는 아직 가져오지 못했다는 안내 문구를 띄운다.


| 응답 `data[]`   | 설명                                                                   | 타입         |
| ------------- | -------------------------------------------------------------------- | ---------- |
| `id`, `title` | 카드 식별, 제목                                                            | string     |
| `concepts[]`  | 개념 ID                                                                | string\[\] |
| `ai`          | AI 해석 문장                                                             | string     |
| `news[]`      | 근거 문서 ID (5.1의 `id`)                                                 | string\[\] |
| `facts[]`     | `{ concept, name, rows: [{ company, cur, prv }] }`. 기준 분기·전년 동기, 십억원 | object\[\] |
| `tables[]`    | 캔버스에 올릴 때 함께 올릴 3사 표 ID                                              | string\[\] |


### 4.4 `GET /api/v1/dashboard`

자료 검색 `회사 재무` · `인사이트`(연간 인사이트) 탭의 패널과 캔버스 대시보드 카드(`dash`)가 쓰는 **재무 지표 값**. `회사 재무`는 맨 위 고정 `LAYOUT.finTop`(KPI · 영업이익 증감 · 3사 산점도 · 현금 증감 · CapEx/감가상각비 · 주요 지표 전년 대비 증감 히트맵. 자산 계정은 MVP에서 뺌, `docs/frontend/canvas-cards.md` D30, 기존 `DART` 탭은 #386에서 통합)과 하위 탭 `LAYOUT.fin.{pl,bs,cf,capex,peer}`(손익만 연간 · 분기), `인사이트`는 `LAYOUT.insights`(연간 인사이트. MVP는 배당 인사이트를 뺀 2개, D30)다.

서버는 차트가 아니라 **지표 값 목록**만 돌려준다(둘러보기 9종 패널은 4.5의 차트 스펙을 쓴다). 패널 구성 · 배치 · 색과 비율 · 합계 · 증감 · 억원 환산은 화면 코드(`local/dashboard.ts`)가 계산한다(LLM에 맡기지 않음). 원본은 DuckDB 재무 수치 판이고 DuckDB는 `services/retrieval`만 읽는다. 데모는 같은 모양의 고정 파일 `services/frontend/src/local/financials.json`(로컬 적재 판에서 한 번 뽑은 값)을 `local/dart.ts`가 읽는다.


| 쿼리           | 설명                            | 타입      |
| ------------ | ----------------------------- | ------- |
| `companies`  | 회사 목록 (기본 `SKT,KT,LGU+`)      | string? |
| `metrics`    | 지표 ID 목록(아래 표). 없으면 전부        | string? |
| `from`, `to` | 기간 범위. 연간 `2021`, 분기 `2025Q1` | string? |



| 응답 `data`   | 설명                                                                                                                                | 타입         |
| ----------- | --------------------------------------------------------------------------------------------------------------------------------- | ---------- |
| `values[]`  | `{ metric, company, basis, period, value, unit, conceptId, tableId, member?, derived? }`                                          | object\[\] |
| `missing[]` | `{ metric, company, basis, period, reason }`. 값이 없는 칸과 이유(`not_loaded` 적재 없음 · `no_concept` 대응 개념 없음 · `not_in_xbrl` XBRL에 없는 지표) | object\[\] |
| `dataset`   | `{ version, loadedAt }`. 값을 읽은 적재 판                                                                                               | object     |


값 필드:

- `basis`: `consolidated`(연결) / `separate`(별도)
- `period`: 연간 `2025`, 분기 `2025Q1`. 분기 손익은 그 분기 3개월 값이고, 4분기는 서버가 `연간 − 3분기 누적`으로 계산한다(`derived`)
- `value`: 원 단위 숫자(`unit: "원"`). 화면이 억원으로 환산한다
- `conceptId`: 값을 읽은 XBRL 개념. `tableId`(4.2): 그 값이 있는 공시 표. 대시보드 숫자에서 원본 표 카드로 갈 때 쓴다. 계산한 값은 표 하나로 가리킬 수 없어 `tableId`가 `null`이고 원본이 `derived.inputs[]`에 있다
- `member`: 차원 값(자산 계정)의 멤버. 자산 계정 지표에만 있음
- `derived`: 공시에서 그대로 읽지 않고 **계산한** 값에만 있다. `{ op, expr, inputs[] }`
- 정정 공시가 있으면 정정본 값을 쓴다. 적재본에는 정정본만 들어 있고, 그 행의 `replaces`가 교체한 이전 접수번호를 담는다(4.2 `supersededBy`)

**계산한 값의 원본(`derived`).** 4분기 손익은 공시에 행이 없고 `연간 − 3분기 누적`으로 만든다. 입력이 **서로 다른 두 공시**(사업보고서와 3분기보고서)에 있어 `tableId` 하나로는 둘을 가리킬 수 없다. 그래서 계산값은 `tableId`를 `null`로 두고 `derived`로 두 원본과 계산 관계를 함께 돌려준다.


| `derived`  | 설명                                                                                                                     | 타입         |
| ---------- | ---------------------------------------------------------------------------------------------------------------------- | ---------- |
| `op`       | 계산 방법. 4분기 손익은 `subtract`                                                                                              | string     |
| `expr`     | 화면에 보여 줄 식 (`연간 17,099,213백만원 − 3분기 누적 12,770,541백만원`)                                                                 | string     |
| `inputs[]` | `{ role, tableId, conceptId, period, value }`. `role`은 `annual`(연간 · 사업보고서) · `ytd_q3`(3분기 누적 · 3분기보고서). `value`는 원 단위 | object\[\] |


화면은 계산값 칸에서 원본으로 갈 때 `inputs[]`의 표 **둘 다** 표 카드로 열고, 칸의 안내에 `expr`을 함께 보여 준다. 그래서 `17,099,213 − 12,770,541 = 4,328,672`(백만원, SKT 2025년 4분기 매출)을 양쪽 원본에서 확인할 수 있다. 두 입력의 `roleCode`가 다를 수 있다: LGU+는 2024년 3분기보고서에서 손익을 `D310000`(포괄손익계산서)에, 사업보고서에서는 `D320000`(손익계산서)에 공시했다. 그래서 `tableId`는 입력마다 따로 둔다.

재무상태표 지표(`A` · `L` · `E` · `cash` · `ppe` · `asset` 등)의 4분기 값은 그 시점 잔액이라 계산하지 않고 공시 행을 그대로 읽으므로 `derived`가 없고 `tableId`가 있다.

화면 구현 상태: 서버 공시 모드(`VITE_CANVAS_SYNC=server` + `VITE_FILING_SYNC=server`)에서는 로그인·토큰 복원 뒤 한 번 `GET /api/v1/dashboard?from=2021&to=2026`을 받아 `local/dart.ts`에 주입한다. 실패하면 빈 값과 오류 안내를 띄우고 목업으로 되돌아가지 않는다(D36, #324). 로컬 데모는 같은 모양의 고정 파일(`financials.json`)을 쓰며, 계산한 4분기 손익 16칸에 `derived`가 들어 있다(`tableId`는 `null`). 대시보드 카드의 `근거 펼치기` 버튼으로 `tableId`·`conceptId`·`period`·`derived.inputs`를 읽어 원본 표 카드를 생성·연결하고, 근거 표가 없는 값은 카드 바닥에 `"근거 표 없는 값 n개"`로 안내한다(D31·D32, #324). MVP에서 `asset` · `cf_dps` · `ins_div` 패널을 뺐다(D30, #324).


| 지표 ID                    | 이름                     | XBRL 개념 (앞에서부터 있는 것)                                                                                                                                                                                                                      | 기준                    |
| ------------------------ | ---------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------- |
| `rev`                    | 매출(영업수익)               | `ifrs-full_Revenue`, `dart_OperatingRevenue`, `ifrs-full_RevenueFromContractsWithCustomers`                                                                                                                                               | 연결 · SKT 별도           |
| `op`                     | 영업이익                   | `dart_OperatingIncomeLoss`                                                                                                                                                                                                                | 연결 · SKT 별도           |
| `ni`                     | 당기순이익                  | `ifrs-full_ProfitLoss`                                                                                                                                                                                                                    | 연결                    |
| `fee` · `dep` · `pay`    | 지급수수료 · 감가상각비 · 종업원급여  | `dart_Commissions` · `ifrs-full_DepreciationAndAmortisationExpense`(없으면 `DepreciationExpense`) · `ifrs-full_EmployeeBenefitsExpense`                                                                                                      | 연결                    |
| `finI` · `finC` · `tax`  | 금융수익 · 금융비용 · 법인세비용    | `ifrs-full_FinanceIncome` · `FinanceCosts` · `IncomeTaxExpenseContinuingOperations`                                                                                                                                                       | 연결                    |
| `A` · `L` · `E`          | 자산 · 부채 · 자본 총계        | `ifrs-full_Assets` · `Liabilities` · `Equity`                                                                                                                                                                                             | 연결 · SKT 별도(`L`, `E`) |
| `cash` · `curA` · `curL` | 현금및현금성자산 · 유동자산 · 유동부채 | `ifrs-full_CashAndCashEquivalents` · `CurrentAssets` · `CurrentLiabilities`                                                                                                                                                               | 연결                    |
| `ppe` · `intg`           | 유형자산 · 무형자산            | `ifrs-full_PropertyPlantAndEquipment` · `IntangibleAssetsOtherThanGoodwill`                                                                                                                                                               | 연결                    |
| `cfo` · `cfi` · `cff`    | 영업 · 투자 · 재무활동 현금흐름    | `ifrs-full_CashFlowsFromUsedIn{Operating,Investing,Financing}Activities`                                                                                                                                                                  | 연결                    |
| `ppeDep`                 | 유형자산 감가상각비             | `ifrs-full_DepreciationPropertyPlantAndEquipment`                                                                                                                                                                                         | 연결                    |
| `capex`                  | CapEx(유형자산 취득, 현금흐름표)  | `ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities`. KT 연결은 회사 확장 개념 `entity00190321_AcquisitionOfIntangibleAssetAndInvestmentPropertyOfCashFlowsFromUsedInInvestingActivities`(이름표 `유형자산 및 투자부동산의 취득`, 아래 주의) | 연결 · SKT 별도           |
| `asset`                  | 유형 · 무형자산 계정별 장부금액(분기). MVP 대시보드에서 뺌(D30) | `ifrs-full_PropertyPlantAndEquipment`(`ClassesOfPropertyPlantAndEquipmentAxis`) · `IntangibleAssetsOtherThanGoodwill`(무형자산 종류 축), 멤버별                                                                                                     | SKT 별도                |
| `mob`                    | 이동전화수익                 | 수익 분해 차원 값이라 이번 범위에서 뺌 → `missing`(`not_in_xbrl`)                                                                                                                                                                                         | —                     |
| `dps` · `payout`         | 주당 배당금 · 배당성향. MVP 대시보드에서 뺌(D30, #324) | XBRL 적재본에 없음 → `missing`(`not_in_xbrl`). `cf_dps`·`ins_div` 패널은 화면에서 제외함 | —                     |


**주의 — KT `capex` 개념 이름은 내용과 다르다.** KT의 회사 확장 개념 이름에는 `IntangibleAsset`이 들어 있지만 **무형자산 취득이 아니다.** KT가 요소 이름을 잘못 지었고(처분 행 `DisposalOfIntangibleAssetAndInvestmentPropertyy`도 같음), 실제 이름표(`label`·`fact_annotation.concept_label`, DART가 그리는 값)는 `유형자산 및 투자부동산의 취득`이다. 무형자산 취득은 `ifrs-full_PurchaseOfIntangibleAssetsClassifiedAsInvestingActivities`(`투자활동으로 분류된 무형자산의 취득`)로 **따로 있고 `capex`에 넣지 않는다.** 2025년 적재본으로 확인: 유형자산 및 투자부동산의 취득 3,596,545백만원 · 무형자산의 취득 444,214백만원이 서로 다른 행이고, 투자활동 현금흐름 소계 −4,518,311백만원이 두 행을 각각 한 번씩 더해 맞는다(2023 · 2024도 같다). 그래서 SKT · LGU+의 유형자산 취득과 비교해도 기준이 어긋나지 않는다. 남은 차이는 KT가 투자부동산을 같은 행에 묶어 공시해 떼어낼 수 없다는 점뿐이며, 9장에 정의 미정으로 남겨 두었다. 개념 이름만 보고 이 값을 무형자산으로 바꾸거나 `missing`으로 두면 안 된다.

화면 표시: 값이 없는 칸은 차트에서 비우고 표에서 "—"로 그린다. 패널(대시보드 카드) 바닥에 "값 {n}개 없음"을 표시한다. 자료 출처는 패널마다 `DART XBRL`이고, XBRL로 만들 수 없는 패널(배당)은 실제 출처를 적는다. MVP에서는 배당 패널과 자산 계정 패널을 뺐다(D30).

`asset` 패널(자산 계정)의 `evidence`(근거 칸 상태 `{ lv, n, unx, later }`)는 지표 값이 아니라 분석 결과다. 데모에서 화면 설명용 예시이며, 실제 산출 방식은 ai와 정한다.

캔버스 대시보드 카드(`dash`)의 컨텍스트 · 근거는 패널의 표 형태(행 이름 × 열)에서 만든다. 근거 ID는 `dash:{panelId}#{인코딩된 행 이름}@{열 머리}`다. 열 머리는 기간 라벨(`2025`, 분기 `2025Q3` · 로컬 분기 패널 `25.4Q`, `v2:` 패널(ChartSpec)은 `labels` 원문)이고, 열마다 지표가 다른 표는 지표 이름이다. 열 번호를 쓰지 않아 화면 스펙(기준 시점 없음)과 검토 Agent 스펙(기준 시점으로 거름)의 열 순서 · 기간 수가 달라도 같은 기간을 가리킨다(#453, #454, #457, #458). 라벨로 칸을 찾지 못하는 인용(예전 숫자 인용 `@0` 등)은 패널만 연다. 정리 글과 근거 검토는 같은 숫자 열을 사용한다. 산점도와 `주요 지표 3사 비교`는 열마다 지표(`metrics[{ tag, unit }]`: 매출 · 영업이익 · 영업이익률 · 부채비율 · CapEx)를 따로 인용하며, 근거 목록의 억원 값은 십억원으로 환산한다.

패널 열의 기간은 `period`(예: 옛 KPI · 워터폴 · 산점도 `2025`)가 있으면 그 값, 없으면 열 이름(`2021`~`2025`, 분기)이다. 둘러보기 KPI(`v2:kpis:…`) 표는 기간 열 뒤에 `전년 대비` 열을 둔다. 분석은 기준 시점 이후 기간의 열을 빼고 인용하며, 남는 열이 없는 패널은 컨텍스트에서 뺀다. 연간 수치(예: `2025`)는 그해 4분기로 본다. 연간 인사이트 패널은 기준 시점이 2025년 4분기보다 앞서면 AI 해석을 빼고 부제만 남긴다.

### 4.5 `POST /api/v1/dashboard/charts` (#452)

회사 재무 차트 하나를 **ChartSpec v1**(`docs/ai/visualization.md` 3장)로 받는다. 4.4와 달리 비율·증감·단위 환산·근거 부착을 서버(retrieval `viz/`)가 끝내서 주고, 화면은 그리기만 한다. agent의 `build_chart`와 같은 계산이다. research가 활성 데이터 판을 붙여 retrieval `POST /internal/v1/viz/chart`로 넘긴다(`docs/backend/filing.md`).

| 요청 본문 | 설명 | 타입 |
| --- | --- | --- |
| `kind` | 프리셋(필수): `kpis` · `perf_combo` · `margin_lines` · `growth_rev_op` · `stab_ratios` · `bs_le` · `cf_act` · `capex_combo` · `peer_opm` (visualization.md 4장) | string |
| `company` | `SKT` · `KT` · `LGU+`. `peer_opm` 말고는 필수. `peer_opm`에 주면 그 회사가 `highlight` | string? |
| `period` | `y`(기본, 최근 5년) · `q`(최근 8분기) | string? |
| `basis` | `consolidated`(기본) · `separate`. `peer_opm`은 늘 연결 | string? |
| `unit` | `eok`(기본, 억원) · `bil`(십억원) · `tril`(조원) | string? |
| `analysisId` | 검토 근거(`dash:` 인용)를 열 때 근거가 나온 분석 ID(#482). 주면 서버가 그 분석 당시의 판 · 기준 시점으로 그린다. 둘러보기는 보내지 않는다. 양수가 아니면 `400 C001` | number? |

기준 시점과 판은 보내지 않는다. `analysisId`가 없으면 활성 판 · 기준 시점 없음(화면용 공용 조회)이고 응답의 `asOfDate`는 `null`이다. `analysisId`가 있으면 그 분석을 시작할 때 고정한 판 · 기준 시점으로 그리고, 응답의 `asOfDate`는 분석의 기준 시점, `dataset.dataVersionId`는 분석 당시 판이다. 권한은 그 분석이 속한 캔버스의 보기 권한 이상이다.

| 응답 `data` | 설명 | 타입 |
| --- | --- | --- |
| `specVersion` | `1` | number |
| `kind`, `chartType` | 프리셋, 그리는 모양 `kpis` · `bars` · `lines` · `combo` · `hbars` | string |
| `title`, `subtitle` | 서버가 만든 제목 · 기준 설명 | string |
| `companies`, `basis`, `period` | 조회 범위 | string\[\], string, string |
| `unit`, `unitLabel` | 금액 계열 단위 `eok` · `bil` · `tril`, `억원` · `십억원` · `조원`. 환산은 서버가 끝냄 | string |
| `asOfDate` | 둘러보기는 `null`, `analysisId`로 부르면 분석의 기준 시점 | string? |
| `labels` | 가로축 기간. 연간 `2025`, 분기 `2025Q3`. 기준 시점으로 비면 `[]` | string\[\] |
| `series[]` | `{ name, company, format, mark, axis, highlight, points[] }` | object\[\] |
| `referenceLines[]` | `{ value, label, axis }` 기준선(부채비율 100% 등) | object\[\] |
| `missingCount` | 값이 `null`인 점 수(카드 바닥 "값 {n}개 없음") | number |
| `dataset` | `{ version: null, loadedAt: null, dataVersionId }`. 값을 읽은 판 번호 | object |

- `series[].format`: `amount`(`unit` 단위 금액) · `percent`(% 값, 150 = 150%). `mark`: `bar` · `line`. `axis`: `left` · `right`(`combo`만). `highlight`: 동종사 차트에서 고른 회사. 계열 이름(`name`)은 서버 프리셋이 정한 그대로다.
- `points[]`: `labels`와 같은 길이. `{ value, cites, publishedDate, citesComplete }`. `value`가 `null`이면 값 없음(0으로 채우지 않음). `cites`는 공시 표 셀 근거(`[{tableId}#r{행}c{열}]`, 1.1). `publishedDate`는 근거 공시 중 가장 늦은 접수일. `citesComplete: false`면 근거가 일부 입력의 것뿐이다(주석에만 있는 값).
- 반올림하지 않는다. 소수 자릿수 · 쉼표는 화면이 정한다.

| 오류 | 상황 |
| --- | --- |
| `400 C001` | `kind` · `company` · `period` · `basis` · `unit` 값이 틀림, `company` 누락(`peer_opm` 제외), `analysisId`가 양수가 아님 |
| `401` | 토큰 없음 · 만료 |
| `403 K001` | `analysisId`의 분석이 속한 캔버스를 볼 권한이 없음 |
| `404 C002` | `analysisId`의 분석이 없음 |
| `410 F003` | `analysisId`의 분석에 판이 없음(판 없이 시작한 분석), 또는 분석 당시 판 파일이 지워짐. 다시 시도해도 같다 |
| `503 F002` | 활성 판 없음, 조회 연결 꺼짐 · 장애 · 시간 초과, 응답 모양 틀림. 일시 오류라 다시 시도할 수 있다 |
| `500 C999` | 서버 간 계약 오류 |

`analysisId`로 부를 때는 어떤 오류에서도 최신 차트(`analysisId` 없는 요청)로 대신 그리지 않는다. 근거와 다른 값이 보이는 문제(#482)가 다시 생긴다. 근거 미리보기 창의 처리는 #483에서 정한다.

화면 구현 상태(#453): 서버 공시 모드에서 9종 패널을 그릴 때 패널 ID(`v2:{kind}:{company}:{period}:{basis}:{unit}`)마다 한 번 요청하고(`local/chartSpec.ts`), 로그인 사용자가 바뀌면 다시 받는다. `period`는 `perf_combo` · `margin_lines` · `growth_rev_op`만 카드 값을 따르고 나머지(연간 전용 섹션)는 `y`로 보낸다. 실패하면 패널에 `차트를 불러오지 못했습니다.`를 띄우고 로컬 계산으로 되돌아가지 않는다. 나머지 패널과 로컬 모드는 4.4 값으로 화면이 계산한다. 9종 패널 표의 행 이름은 `series[].name`, 열 머리는 `labels` 원문이라 agent 인용 `dash:{패널 ID}#{계열 이름}@{기간 라벨}`이 같은 칸을 가리킨다. 근거 수집(`api.evidence` · `context` · `cardTags`)은 캔버스 대시보드 카드의 스펙을 다 받은 뒤 읽고, 끝내 못 받으면 오류를 낸다. 스펙 패널의 원본 표 근거와 기준 시점 접수일은 `points[].cites` · `publishedDate`에서 읽는다(`docs/frontend/source-panel.md` 6.3). FCF는 화면 전체에서 `영업활동 현금흐름 − CapEx`로 retrieval과 같다.

## 5. 문서 (IR·AR·뉴스·사내 자료)

### 5.1 `GET /api/v1/documents`

적재된 공용 문서(공시 원문 · IR · 잠정실적)의 목록과 검색. 백엔드 계약은 `docs/backend/api-spec.md` 7.3(#366).

| 쿼리        | 설명                                                                                       | 타입      |
| --------- | ---------------------------------------------------------------------------------------- | ------- |
| `kind`    | `dart`(공시 원문), `ir`, `prelim`(잠정실적), `ar`, `news` 중 하나 이상 (쉼표로 구분). 없으면 전체. `internal`은 `400` | string? |
| `q`       | 검색어. 회사 이름이 있으면 그 회사만, 나머지 낱말은 **제목**에 하나라도 있어야 한다(본문은 찾지 않음)                       | string? |
| `company` | 회사 필터 (`SKT`, `SKB`, `KT`, `LGU+`)                                                       | string? |

| 응답 `data[]` | 설명                             | 타입     |
| ----------- | ------------------------------ | ------ |
| `doc`       | 문서 (아래)                        | Doc    |
| `why`       | 찾은 이유 (`회사 SKT · 제목: 1분기`)     | string |

`Doc`: `{ id, kind, company, title, publisher, date, summary, figures: [{ label, value, unit, period }], url, tags, uploaded, img?, documentKey? }`. `img`는 뉴스 썸네일(기사 og:image, 없으면 화면이 언론사 첫 글자로 대신). `documentKey`(#399)는 공용 문서 키(`dart:<rceptNo>`, `ir:<corpCode>:<YYYY>Q<n>`, `prelim:<rceptNo>`, 업로드는 `null`)로, 화면이 분기 판정과 공시 원문 카드의 `재무제표 보기`(접수번호로 4.2 표 조회)에 우선 사용한다. `documentKey`가 없으면 제목(`1Q26`, `2026년 1분기`, `(2026.09)` 등)에서 분기를 읽는다. `date`는 발행일, `url`은 출처(사내 자료는 빈 값). IR · 잠정실적은 화면이 `회사 + 분기`로 줄여 보여 준다(`docTitle`).

서버는 `id`를 숫자로, 공용 문서의 `summary`를 `null`로 줄 수 있다. 화면은 받은 곳(`sync/http.ts` `toDoc`) 한 군데에서 `id`를 문자열로, 빈 `summary` · `figures` · `tags`를 `""` · `[]`로 맞춘다. 요약이 없으면 목록은 제목 · 회사 · 발행일을 보여 준다. 공시 원문 · IR · 잠정실적 문서 카드는 요약 대신 원문을 쓴다(아래 원문 단위).

**원문 단위 (backend 추가 예정).** `GET /documents/{id}/units` → `[{ unitId, page, title, preview }]`(단위 순서, `preview`는 앞 120자), `GET /documents/{id}/units/{unitId}` → `{ unitId, page, title, text, tableIds }`. 단위는 IR 페이지 · DART 섹션이며, backend가 파일 저장소의 문서 JSON(`units`)을 읽어 준다. 화면은 목록 응답이 404 · 405 · 501이면 원문이 없는 것으로 보고, 카드에 요약이 있으면 요약을, 없으면 `…`를 표시한다(`api.docUnits`, `DocNode`).

**연결 상태 (#382 · #400).** 서버 공시 모드(`VITE_FILING_SYNC=server`)에서:

| 화면 | 호출 | 상태 |
| --- | --- | --- |
| `공시·뉴스` 탭(툴바 + 문서 줄) | `kind=ir,prelim,ar,dart` (`q` 없음) | 서버 연결. 재무제표 · 보고서 · IR · 뉴스 전환 · 회사 단일 선택(`전체` 포함) · 분기는 줄마다 선택(PeriodPicker, 기본은 페이지 기준 시점 분기 → 그 이하 최신 분기 → 최신) · 재무제표는 `GET /filings/search`(회사 × 대표 계정)로 찾고 원문은 `GET /filings/tables/{tableId}`(일부 조회 실패 시 안내 + 다시 시도) · 기준 시점 이후 문서 표시 · 로딩/오류/빈 상태. 결과는 `api.docs`에 쓰지 않고 캔버스에 올릴 때 등록 |
| 통합 검색 · 추천 검색어의 보고서 · IR 묶음 | `kind=ir,prelim,ar,dart&q=` | 서버 연결. 통합 검색 결과는 공시 탭과 같게 보고서(공시 원문 · 잠정실적) · IR(IR · AR) 두 묶음으로 나누고, 각각 `회사 + 종류` 한 줄로 묶어 (묶음의 기본 분기는 공시·뉴스 탭과 같게 페이지 기준 시점 분기 → 그 이하 최신 분기 → 최신, 사용자가 고르면 그 분기) 분기 선택 목록 · `기준 시점 이후` 표시를 붙인다. 캔버스에 올리는 순간 고른 문서만 `api.docs`에 등록(늦게 온 이전 응답이 카드 문서를 덮지 않게). 추천 검색어의 후보별 결과 개수는 패널이 떠 있는 동안 재사용 |
| 문서 카드 `원문 펼치기` | `GET /documents/{id}/units`, `/units/{unitId}` | 미연결(backend API 추가 예정). 그 전에는 펼치기 버튼이 없고, 카드는 요약이 있으면 요약, 없으면 `…`로 접혀 있다 |
| 통합 검색의 뉴스 묶음 | 없음 | 예시 데이터(`local/data.json`). 서버 뉴스 적재(#322) 전. 제목 옆 `예시` 표시 |
| `공시·뉴스` → `뉴스`(`api.recommend`) | 없음 | 예시 데이터. 서버에 캔버스 기준 추천(`canvasId`)이 없다. 제목 옆 `예시` 표시 |

로컬 모드는 모두 예시 데이터다. 예시 데이터 점수: 낱말이 제목 · 요약에 있으면 2점(`본문: {낱말}`), 개념 태그로 닿으면 1점(`개념: {이름}`). 추천은 캔버스 회사와 같으면 2점, 3사 공통이면 1점에 겹치는 개념 수를 더한다. 캔버스에 표 · 문서 카드가 없으면 분석 대상 회사(`SKT`)를 기준 회사로 본다.

자료 검색 입력창은 탭과 무관한 통합 검색이다. 화면은 입력하는 즉시(약 150ms 묶음) 같은 `q`로 4.1(공시)과 이 API(IR·AR 묶음), 뉴스를 함께 부른다. 묶음마다 따로 받아 하나가 실패해도 나머지는 보이고, 묶음별로 `찾는 중…` · `불러오지 못했습니다` · 빈 결과를 표시한다. 임베딩 검색(F-04)이 들어오면 서버가 한 번에 돌려주는 `GET /search?q=`로 합칠 수 있다(backend·ai와 결정).

### 5.2 `GET /api/v1/documents/{id}`

문서 카드와 왼쪽 근거 목록에 쓰는 `Doc`을 반환한다. 업로드 문서는 해당 캔버스 권한자만 조회할 수 있다. 서버 모드에서는 캔버스를 다시 열거나 다른 편집자가 문서 카드를 추가할 때 ID로 조회한다.

### 5.3 `POST /api/v1/documents/uploads`

C16 데이터 입력 창에서 여러 파일을 고르면 파일마다 `multipart/form-data` 요청을 하나씩 보낸다.


| 필드              | 필수  | 값                                       |
| --------------- | --- | --------------------------------------- |
| `file`          | 예   | 파일 하나                                   |
| `canvasId`      | 예   | 현재 캔버스의 숫자 ID                           |
| `company`       | 예   | 사용자가 고른 회사 (`SKT`, `SKB`, `KT`, `LGU+`) |
| `publishedDate` | 아니요 | `yyyy-MM-dd`. 생략하면 업로드한 날               |


허용 확장자는 `pdf, xlsx, xlsm, csv, pptx, html, htm, xml, txt, md, json`이다.

업로드 창에는 파일 고르는 곳 아래에 외부 AI 전송 안내를 둔다(#290). 문구: "올린 자료는 분석을 위해 외부 AI 서비스(OpenAI)로 전송될 수 있습니다. 민감한 자료는 올리지 마세요." 분석(검토) 시작 버튼 근처에도 "분석 시 업로드 자료와 메모·입력한 검토 기준이 외부 AI 서비스로 전송됩니다."를 둔다. 안내만 하고 업로드·분석을 막지 않는다. 결정 이유는 `docs/planning/external-llm.md`.

`202` 응답은 `{ "data": { "jobId": 11, "documentIds": [21] } }` 형식이다. `GET /jobs/{jobId}`를 2초 간격으로 조회하고, `RUNNING`이 1분을 넘으면 5초 간격으로 조회한다. `SUCCEEDED`면 `GET /documents/{documentIds[0]}`로 카드 데이터를 받는다. 업로드 문서의 `kind`는 `internal`, `publisher`는 `사내 업로드`, `uploaded`는 `true`, `url`은 빈 문자열이다. `FAILED`면 해당 파일 줄에 `errorMessage`를 표시한다.


| HTTP | 코드              | 상황                                       |
| ---- | --------------- | ---------------------------------------- |
| 400  | `C001`          | 필수 값 누락                                  |
| 400  | `D001`          | 업로드 거절. 응답 최상위 `data.reason`으로 아래 사유를 구분 |
| 401  | `A002`          | 로그인 필요                                   |
| 403  | `K001` / `K002` | 캔버스 권한 없음 / 보기 권한만 있음. 소유자와 편집자만 업로드 가능  |
| 404  | `C002`          | 캔버스 없음                                   |
| 413  | `C001`          | 파일이 너무 큽니다 (최대 50MB).                    |


`D001`의 `data.reason`이 `FORMAT_MISMATCH`면 지원하지 않는 확장자, 확장자 누락, 빈 파일이다. `COMPANY_MISMATCH`면 허용 회사 목록에 없는 값이다. 화면은 각각 ‘포맷 불일치’와 ‘회사 불일치’로 표시하고 파일 줄에 `error.message`를 함께 보여 준다.

화면은 서버 모드에서만 `대상 회사`(필수) · `발행일 (선택)` 칸을 보여 준다. 회사를 고르기 전에는 파일을 고를 수 없다. 파일 줄 오류 문구: 413은 "파일이 너무 큽니다 (최대 50MB).", 작업 `FAILED`는 `errorMessage`(없으면 "파일을 처리하지 못했습니다."), 그 밖은 서버 `error.message`. `D001`이 아닌 실패는 ‘올리지 못함’으로 표시한다. 실패한 파일이 하나라도 남아 있으면 `캔버스에 올리기`가 비활성이다. 업로드 문서 ID는 숫자이며 문서 카드의 `docId`가 된다.

로컬 데모(`validate.checkUpload`)는 회사를 고르지 않는다. 확장자와 파일 내용을 검사하고(텍스트 형식은 비어 있거나 UTF-8로 읽을 수 없으면 거절, JSON은 문법 검사, pdf · xlsx · xlsm · pptx는 파일 머리 시그니처 확인), 파일 이름과 본문의 `대상 회사:`(또는 `회사:` · `company:`) 줄에서 4사 중 정확히 한 곳을 찾는다. 4사가 아니거나 여러 곳이면 `COMPANY_MISMATCH`. 통과하면 읽을 수 있는 텍스트의 앞 180자를 요약, 숫자 + 단위 최대 4개를 수치, 키워드로 개념 태그를 붙여 `up{UUID}` ID의 문서로 등록한다(발행처 `업로드 (파서 요약)`, 발행일은 올린 날).

## 6. 비교

### 6.1 비교 계산 (화면, D34)

비교 카드(시각화 포함, D35)가 쓴다. **서버 API를 만들지 않고 화면이 계산한다**(`api.compare`, `docs/frontend/canvas-cards.md` D34·D36). 아래 응답 모양은 화면 계산 결과의 모양이다. 맞추는 순서는 ① 행의 `stdConceptId`(4.2)가 같은 것 → ② 화면 이름 사전(`data.json` `concepts`) → ③ 같은 계정 이름이다(원래 검토한 retrieval `METRICS` 단계는 D36에서 제외). **맞춘 줄이 하나라도 있으면** 비교표 · 차트에는 맞춘 행만 올리고, 맞추지 못한 행은 `unmatched`에 둔다. 맞춘 줄이 0개면 비교를 포기하고 표 모음으로 바꾼다(아래 예외). 원본 카드의 행·기간·수정값이 바뀌면 다시 부른다(화면은 이벤트 전송 뒤 `version`을 올려 다시 부름).


| 응답 `data`     | 설명                                                            | 타입              |
| ------------- | ------------------------------------------------------------- | --------------- |
| `groups[]`    | 열 순서 `{ company, basis }`                                     | object\[\]      |
| `lines[]`     | 맞춘 계정 줄                                                       | CompareLine\[\] |
| `unmatched[]` | 맞추지 못한 줄. 화면에 보이지 않는다(D34)                                | CompareLine\[\] |
| `warnings[]`  | 연결/별도·단위·기간 차이 안내. 화면은 카드에 목록으로 띄우지 않고 부제 한 줄과 분석 지적(7.2)에만 씀 | string\[\]      |


**예외 — 표 모음.** 공통 계정이 하나도 없으면(맞춘 줄 0개) 비교를 고집하지 않고, 고른 표의 행을 모두 `lines`에 `why: "표 그대로"`로 넣는다. 화면은 비교 카드 제목을 `표 모음`, 시각화 제목을 `계정별 값`으로 바꾸고 대응 칸을 숨긴다.

이때 `lines`에 들어가는 줄은 위 제한(같은 `stdConceptId`, 계정 사전, 같은 계정 이름)을 거치지 않지만, 회사를 가로질러 맞춘 줄이 아니다: 줄마다 `values`가 **한 회사 칸에만** 차 있다(두 회사 이상에서 같은 계정 이름이 맞았다면 맞춘 줄이 생겨 이 예외로 오지 않는다). 그래서 표 모음과 `계정별 값` 차트는 회사별 값을 나란히 보여 줄 뿐 서로 다른 계정을 한 줄로 비교하지 않는다. 비교로 읽히는 줄(한 줄에 두 회사 이상 값)은 이 예외에서도 제한을 지킨다.

비교는 화면에서 계산하므로 비교 자체의 조회·실패 상태는 없다. 원본 표 카드의 표(4.2 `GET /filings/tables/{tableId}`)를 받는 중이면 비교 카드는 "원본 표를 불러오는 중…"을 보이고, 받지 못한 원본 표가 있으면 이전 결과를 유지한 채 "원본 표를 불러오지 못했습니다."를 보인다(처음 계산 전에는 표를 그리지 않음). 펼친 시각화도 같은 상태를 따른다.

사용자 대응 반영: 확인(`confirm_mapping` `accepted: true`)한 줄은 `confirmed: true`. 확인 기록의 `cells`가 지금 맞춘 셀과 다르면 `confirmed`를 비우고 화면은 "다시 확인 필요"로 보인다. ✓는 계산 결과를 바꾸지 않는다. 예전 거부 기록(`accepted: false`)은 쓰지 않는다(D34).

`CompareLine`: `{ label, why, concept_id, note, values: (Part[] | null)[], totals?: (number | null)[], confirmed?, recheck? }`. `values`는 `groups` 순서이고, `Part`는 `{ card_id, cell_id, label, value_bil }`(십억원). `cell_id` 형식은 `{tableId}#r{행}c{열}`. `recheck: true`이면 확인 기록의 `cells`가 지금 맞춘 셀과 달라 "다시 확인 필요"로 보인다.

## 7. 분석 (검토 · 질문 · 평가)

헤더 `분석하기`(또는 C20 `분석하기` · `새로 분석하기`)를 누르면 검토 세션을 하나 만든다. 서버 분석 모드는 먼저 검토 기준 입력창(선택, 최대 2,000자)을 띄우고, 적은 값을 `userInput`으로 보낸다(비우면 보내지 않음, #220). 검토(7.2)가 끝난 뒤 사용자가 `질문하기`를 누르면 근거가 충분한 주장의 근거만 모아 질문(7.4, 애널리스트 리포트 · 예상 질문 보고서)을 별도 작업으로 생성해 세션에 붙이고(`docs/backend/analysis.md` A9·A10), 평가(7.5)는 다음 분기 자료가 들어온 뒤 세션에 붙인다. 새 세션은 헤더 `분석하기` · C20 `새로 분석하기`(세션이 없을 때는 C20 `분석하기`)로 만든다. 캔버스가 바뀐 뒤 `업데이트`를 누르면 새 분석 결과를 만들고, 화면 로컬 상태(`Session.base`)에서 보고 있는 세션의 새 버전으로 묶는다(서버 `POST /api/v1/analyses` 요청에는 `{ canvasId, userInput? }`만 전송한다). 결과는 고치지 않고 쌓으므로 이전 버전과 그 평가는 그대로 남는다.

서버 분석 연동(`VITE_CANVAS_SYNC=server` + `VITE_ANALYSIS_SYNC=server`)에서는 `research` 경로(`/api/v1/analyses`, A5)와 작업 폴링(`GET /api/v1/jobs/{id}`)을 사용한다. 화면은 분석 · 질문 생성 작업을 최대 11분까지 폴링한다. 서버가 10분이 넘은 작업을 실패로 끝내고 `errorMessage`("작업 시간이 초과되었습니다. 다시 시도해 주세요.")를 주므로 그보다 조금 길게 기다린다(#332, 10분은 임시 값). 서버 분석이 꺼져 있고 `VITE_PREDICTION_URL`이 설정된 경우 질문 단계만 로컬 예측 브리지로 정식 `PREDICTION` 결과 스키마를 받아 렌더링하고, 둘 다 없으면 브라우저 목업(`local/ai.ts`)과 `localStorage`(`telescope-analyses:v1`, 숨김 목록 `telescope-analyses-hidden:v1`)로 동작한다.

분석을 시작하면 화면은 남은 조작을 먼저 모두 보낸다. 보내지 못한 조작이 남으면(충돌 · 거부 · 재시도 대기) 분석을 시작하지 않고 오류 바 안내만 남긴다. 분석·질문 생성 중에 캔버스 내용이나 기준 시점이 바뀌거나 다른 캔버스로 옮기면 그 실행을 버린다(결과를 쌓지 않음).

**기준 시점 필터.** 페이지 기준 시점(`2026년 1분기`)을 분기 번호로 바꿔(`local/period.ts` `quarterIndex`) 그 분기까지의 자료만 검토 · 질문 · 가정에 쓴다. 날짜(`2026-05-07`)는 그 달이 속한 분기, `1Q26` · `2026Q1` · `26년 1분기`는 해당 분기, 연도만(`2025`)은 그해 4분기로 본다. 기간을 읽을 수 없는 값은 거르지 않는다.


| 자료                    | 남기는 조건                                                                                                                                     |
| --------------------- | ------------------------------------------------------------------------------------------------------------------------------------------ |
| 공시 표 카드               | 그 공시의 공개일이 기준 시점 이전이고, 쓰는 열의 기간도 기준 시점 이전. 공개일을 모르는 공시는 뺀다(데모는 접수 ID별 공개일 표 `filingDates`). 열 이름이 `당분기`처럼 상대 기간이면 접수 ID의 분기(`_2026Q1`)로 본다 |
| 근거 줄(7.6) · 가정 · 정리 글 | 카드의 비교 열(`vcol`)이 위 조건을 통과할 때만                                                                                                             |
| 문서 카드                 | 발행일이 기준 시점 이전. 문서 수치(`figures`)는 각 `period`로 한 번 더 거름                                                                                      |
| 대시보드 카드               | 기준 시점 이전 기간의 열 중, 그 기간 값의 원본 공시(계산값은 입력 표 전부)도 기준 시점 이전에 접수된 열만(4.4, `dashPanelColumns`). 원본 표가 없는 값은 기간으로만 판단 |
| AI 인사이트               | 3사 비교 인사이트(1Q26)는 기준 시점이 2026년 1분기 이후일 때만 · 위 조건을 통과한 값만, 연간 인사이트(2025)는 2025년 4분기 이후일 때만, 캔버스 표 변화는 두 열이 모두 조건을 통과할 때만                    |
| 평가(7.5)               | 기준 시점 이후 자료(다음 분기 실적 · 리포트)는 평가에만 쓴다                                                                                                       |


필터 결과가 비어도 전체 자료로 되돌아가지 않는다(`AGENTS.md` 4장). 서버로 보낼 때 기준 시점을 분기 문자열로 보낼지 `asOfDate`(날짜)로 바꿔 보낼지는 정하지 않았다(9장).

### 7.1 `GET /api/v1/analyses?canvasId={id}` · `GET /api/v1/analyses/{analysisId}`

캔버스의 분석 세션 목록(최신 먼저)과 단건 조회(`docs/backend/analysis.md` A5·A6, PR #276 기준). 목록은 결과 본문(`review`)을 싣지 않고 단건 조회로 읽는다. 로컬 모드는 `localStorage` `telescope-analyses:v1`에 `{페이지ID}|{사번}`별로 저장한다.

화면이 목록을 쓰는 방식(서버 분석 모드, #220, `canvas.loadServerAnalyses`):
- 캔버스를 다 연 뒤(스냅샷 · 편집 번호를 읽은 뒤) 목록을 읽는다. 캔버스를 바꾸면 다시 읽는다. 캔버스 권한자 모두의 분석이 보인다. 읽는 동안 새로 만든 분석이나 붙인 질문은 덮어쓰지 않고 합친다.
- `SUCCEEDED`인 분석만 세션이 된다. 최근 20개까지 단건 조회로 검토 · 질문 결과를 읽는다. `QUEUED` · `RUNNING`은 "검토 중인 분석 {n}건은 끝나면 목록에 나타납니다."로 수만 보이고, `FAILED`는 보이지 않는다.
- 세션 줄에 만든 사람을 붙인다(`requestedBy`. 내 것이면 내 이름, 다른 사람은 공유 명단 `GET /canvases/{id}/shares`로 이름을 찾고 없으면 `사용자 {id}`).
- `questions`가 `null`이면 `질문 대기`, 배열이면 질문이 붙은 세션이다.
- `이전 캔버스`: 이 브라우저에서 만든 분석은 그때 저장한 캔버스 서명으로, 다른 사람이 만든 분석은 `canvasLastSeq`가 지금 캔버스의 마지막 편집 번호와 같은지로 판단한다.
- 목록을 읽지 못하면 "분석 목록을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요."를 목록 아래에 보인다.
- 진행 중인 다른 사람의 분석을 이어 폴링하는 일(최근 분석 복구)은 하지 않는다. 끝난 뒤 다시 열면 보인다.

| 목록·단건 공통 필드     | 설명                                                    | 타입            |
| --------------- | ----------------------------------------------------- | ------------- |
| `id`, `jobId`   | 분석 실행 번호, 진행 상태 폴링 작업 번호                              | number        |
| `status`        | `QUEUED` / `RUNNING` / `SUCCEEDED` / `FAILED`         | string        |
| `asOfDate`      | 기준 시점(캔버스 분기 말일 `yyyy-MM-dd`)                         | string        |
| `userInput` | 이번 실행의 검토 기준 (없으면 `null`) | string \| null |
| `requestedBy`   | 만든 사람(사용자 ID)                                         | number        |
| `canvasLastSeq` | 분석한 캔버스 상태의 마지막 편집 번호. 지금 캔버스와 다르면 화면이 "캔버스가 변경되었습니다" | number        |
| `createdAt`     | 만든 시각                                                 | string        |



| 단건 전용 필드 (`GET /api/v1/analyses/{id}`) | 설명                                                                                                     | 타입                |
| -------------------------------------- | ------------------------------------------------------------------------------------------------------ | ----------------- |
| `canvasId`                             | 분석한 캔버스 번호                                                                                             | number            |
| `errorMessage` | 실패 사유(실패가 아니면 `null`) | string \| null |
| `warnings[]`                           | 사용자에게 보일 경고(캔버스 복원 경고 + ai `meta.warnings`)                                                            | string\[\]        |
| `skippedCards[]`                       | ai가 펼치지 못한 카드 `{ cardId, reason }`                                                                     | object\[\]        |
| `droppedCiteCount` | research가 근거 확인(범위·기준 시점)으로 뺀 근거 수 | number \| null |
| `review` | 7.2 응답 (작업 완료 전에는 `null`) | object \| null |
| `report` | 7.4 애널리스트 리포트 본문 `{ title, summary, sections[] }` (#219 질문 생성 연동 필드) | object \| null |
| `questions[]`, `assumptions[]` | 7.4 응답 (#219 질문 생성 연동 필드) | object[] \| null |
| `missingInputs` | 미반영 입력 목록. backend는 `meta.signals`(예측모델 이름·버전·신호)를 저장만 하고 내리지 않으며 이 목록만 최상위로 내린다(#219). 질문 생성 전 `null` | string[] \| null |
| `evaluation` | 7.5 결과(가장 최근 성공한 평가). 없거나 예전 모양이면 화면은 평가 대기로 둔다 | object \| null? |


숨김 처리(목록에서 숨기고 결과는 보존): 두 모드 모두 `canvas.hideAnalysis`로 **내 브라우저 목록에서만** 숨긴다(`localStorage` `telescope-analyses-hidden:v1`). 서버 분석은 지우지 않고 다른 권한자에게는 계속 보인다. 서버 숨김 API는 없다(#220).

### 7.2 `POST /api/v1/analyses` (검토)

`{ canvasId, userInput? }` (`userInput` 최대 2,000자, A15)를 보내면 `202` + `{ jobId, analysisId }`. 기준 시점은 화면이 보내지 않고 서버가 캔버스 분기로 계산한다(`docs/backend/analysis.md` A12). 소유자·편집 권한만 시작할 수 있으며 보기 권한은 `403 K002`다(A4). 화면은 `GET /api/v1/jobs/{jobId}`를 폴링해 `SUCCEEDED`가 되면 `GET /api/v1/analyses/{analysisId}`로 검토 결과를 읽는다. 데모는 규칙 기반(`local/ai.ts` `review`).


| `review` 필드  | 설명                                                                                                                                                      | 타입         |
| ------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------- |
| `memos[]` | 메모 문장별 분류 `{ key, kind: 지시 \| 근거 \| 의견, text, where, author?, cardId?, linkId? }` | object[] |
| `claims[]` | 주장 `{ id, text, from, source, cardId?, tags[], company?, verdict: 충분 \| 보통 \| 부족, evidence: [{ cite, label, source }], need? }`. 주장 = 의견 메모 문장 + 문서 카드 요약 | object[] |
| `overall`    | `{ verdict, text }` 전체 판정                                                                                                                               | object     |
| `findings[]` | 캔버스 박스로 표시할 지적 `{ cardId, level: bad \| warn, text, ref }`: 근거 부족, 연결 · 별도 섞임, 단위 환산, 사용자 수정값, 연결 없음 | object[] |
| `insights[]` | AI 인사이트 `{ id, title, facts: [{ text, cite? }], ai, news[] }`. `facts`의 숫자 · 변화율은 코드 계산, `ai`는 AI 해석. 맨 앞은 캔버스 표에서 크게 움직인 계정(`id: moves`, 최대 5개)        | object\[\] |
| `note`       | 캔버스 정리 글(Markdown, 근거 ID 포함). 기준 시점 필터를 거친 값만. 내보내기의 `프롬프트로 추출`에 들어감                                                                                    | string     |


`claims[].evidence[]`에는 근거별 평가 `fit`(예: "같은 계정의 공시 값, 직접 근거", "사용자 수정값이라 원본 대조 필요")과 직접 근거 여부 `ok`가 함께 온다(최대 4개).

판정 규칙(데모): 직접 근거인 공시 숫자가 있고 출처가 2종 이상이면 `충분`, 직접 근거만 있거나 간접 · 비교 값뿐이면 `보통`, 없으면 `부족`. 근거는 주장과 같은 개념 태그(태그가 없으면 이어진 카드)이고, 주장에 회사가 있으면 그 회사(SKB는 SKT 연결 포함 · 3사 공통) 값만인 7.6 근거 줄. 숫자는 코드로 계산하고 LLM이 새 숫자를 만들지 않는다.

### 7.3 컨텍스트 층 (서버 내부)


| 층              | 내용                                                      |
| -------------- | ------------------------------------------------------- |
| `L0_system`    | 규칙(근거 ID, 메모는 지시 · 근거 · 의견으로 가림, 선 관계는 에이전트가 판단), 개념 사전 |
| `L1_sources`   | 출처 (공시 접수번호, 문서 ID · 발행처 · 발행일)                         |
| `L2_workspace` | 카드 내용 (공시 표, 문서 요약 · 수치, 대시보드 값, 메모 카드)                 |
| `L3_edits`     | 수정값, 확인한 대응, 비교 원본, 연결, `# 메모`(카드 메모 · 선 메모)  |
| `L4_task`      | 요청                                                      |


근거 ID 형식: 표 셀 `[{tableId}#r{행}c{열}]`, 대시보드 값 `[dash:{panelId}#{인코딩된 행 이름}@{기간 라벨}]`(`v2:` 패널은 ChartSpec `labels` 원문), 문서 수치 `[doc:{문서ID}#f{번호}]`, 문서 내용 `[doc:{문서ID}]`. 앞 층이 같으면 LLM prefix 캐시를 재사용한다.

### 7.4 `POST /api/v1/analyses/{id}/questions` (질문 · 애널리스트 리포트)

검토 화면의 `질문하기` 버튼을 누르면 호출해 `202` + `{ jobId }`를 받는다. 서버는 근거가 `충분`이고 근거 필터를 통과한 주장만 골라 예측 파이프라인을 실행하며, 남은 주장이 없으면 `409`로 거절한다(`docs/backend/analysis.md` A10). 화면은 `GET /api/v1/jobs/{jobId}` 폴링이 `SUCCEEDED`로 끝나면 `GET /api/v1/analyses/{id}`에서 정식 `PREDICTION` 결과(`docs/ai/api-spec.md` 2.5)를 읽는다.


| 필드              | 설명                                                                                                                                                       | 타입                |
| --------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------- |
| `report`        | 애널리스트 리포트 본문 `{ title, summary, sections: [{ heading, body, cite[] }] }`                                                                                 | object?           |
| `questions[]` | 예상 질문 `{ topic, tags[], q, why, level: 높음 \| 보통, cite[] }` (`높음` 우선) | object[] |
| `assumptions[]` | 기준 재무 요약 표 `{ tag, name, value, cite, period, publishedDate? }` (대상 회사 기준 분기 공시 원본값, 단위 십억원, LLM 미경유)                                                    | object\[\]        |
| `missingInputs` | 미반영 입력 목록(예: `["주가", "직전 리포트", "잠정실적"]`). 화면 최하단에 각주 1줄로만 표시. 서버 응답은 최상위 `missingInputs`만 내리고, 로컬 예측 브리지(ai 결과 직접 수신)는 `meta.signals.missingInputs`를 읽는다 | string[] \| null |


근거 ID(`cite`)는 정식 대괄호 표기(`[20260318000532:D320000#r5c1]`, `[doc:41]`)와 대괄호 없는 표기 모두 수용하며, 클릭 시 대괄호를 벗겨 캔버스 카드로 이동하고 Markdown 내보내기에서는 단일 대괄호로 정규화한다.

### 7.5 `POST /api/v1/analyses/{id}/evaluations`

그 세션의 질문 · 가정을 평가 분기(캔버스 분기 + 1) 실적과 그 기간에 나온 애널리스트 리포트로 평가한다. 응답은 `202 { jobId, evaluationId }`이고, 작업이 끝나면 `GET /analyses/{id}`의 `evaluation`을 읽는다. 결과 모양 · 기간 계산 · 오류는 `docs/ai/agent-evaluation.md` 5 · 7장을 따른다. 데모(`ANALYSIS_SYNC_MODE`가 server가 아님)는 C23 `다음 분기 자료 반영 (데모)` 버튼이 같은 모양의 결과를 만든다(`ai.evaluate`).


| `evaluation` 주요 필드                         | 설명                                                                         | 타입         |
| ---------------------------------------- | -------------------------------------------------------------------------- | ---------- |
| `target`                                 | `{ quarter, label, company, from, to, asOfDate }` 평가 분기와 기간 (예: 2Q26)      | object     |
| `issueBasis`                             | `report` \| `self` \| `null`. `null`이면 질문 대조 없이 총평 · 가정과 실적만 보인다          | string \| null |
| `summary`                                | 총평. 비면 화면이 판정 수로 만든다                                                       | string     |
| `reports[]`                              | 읽은 리포트 `{ id, broker, publishedDate, title, url, … }`. 출처는 "증권사 · 발행일"로 보인다 | object\[\] |
| `issues[]`, `matches[]`, `missed[]`      | 쟁점, 질문별 판정(`hit` · `off`), 놓친 쟁점과 이유(`no_evidence` · `not_asked`)        | object\[\] |
| `checks[]`                               | 가정 대조 `{ tag, name, period, value, actual, diff, ok, cite, actualCite }`. 3개월 값, 차이 5% 이내면 유지 | object\[\] |
| `precision`, `recall`                    | 정밀도·재현율 (%)                                                                | number \| null |
| `meta.warnings`                          | 경고(실적 없음 등). 총평 아래 작게 보인다                                                  | string\[\] |



| HTTP | 상황              | 화면           |
| ---- | --------------- | ------------ |
| 409  | 평가 기간 전(다음 분기 자료가 아직 없음) · 질문 결과 없음 | C23 대기 화면 유지, 서버 문구 표시 |
| 403  | 보기 권한만 있음 | "편집 권한이 있어야 평가할 수 있습니다." |


### 7.6 `GET /api/v1/canvases/{id}/evidence`

캔버스 카드를 개념 태그가 붙은 근거 줄로 편다. 검토 · 질문 · 가정의 입력이며 서버 안에서 쓴다. 분석은 기준 시점 필터(7장)를 건 결과를 쓴다(데모 `api.evidence(sessionId, cutoff)`, `cutoff`는 분기 번호). 공시 표는 비교 열(`vcol`) 값 하나만, 대시보드는 행마다 남은 열 중 마지막 숫자 열 하나(지표 열이 있는 패널은 열마다) 근거 줄을 만든다.


| 응답 `data[]`                         | 설명                               | 타입                    |
| ----------------------------------- | -------------------------------- | --------------------- |
| `tag`, `company`, `label`, `period` | 개념, 회사, 계정·제목, 기간                | string                |
| `value`, `unit` | 값. 공시는 십억원으로 변환. 문서 요약 줄은 `null` | number \| null, string |
| `cite`, `cardId`                    | 근거 ID, 카드 ID                     | string                |
| `source`                            | `공시` / `IR` / `AR` / `뉴스` / `사내` | string                |
| `text`, `edited`                    | 문서 요약, 사용자 수정값 여부                | string?, boolean      |


### 7.7 `GET /api/v1/deliverables` (화면에서 쓰지 않음)

양식 정의 `{ focus, tagNames, deliverables[] }`. 화면은 양식을 고르지 않고, 서버가 `assume` 합집합(7.4)과 개념 이름에 쓴다.

### 7.8 `POST /api/v1/card-plans` · `GET /api/v1/card-plans/{planId}` (캔버스 AI 프롬프트 카드 배치, #528 · #527 PR #532)

캔버스 하단 중앙바(`.dockbar`)의 AI 프롬프트 아이콘(편집 권한만 표시)을 누르거나 `/` (`⌘/` · `Ctrl+/`)를 누르면 하단 중앙바 자리가 입력창(`CanvasPromptBar.vue`)으로 펼쳐진다. 문장(앞뒤 공백 제외 1~500자, 비어 있을 때 `Tab`으로 예시 자동 채움)만 입력하며, 기준 시점은 분석과 동일하게 서버가 캔버스 분기에서 계산한다. 외부 AI 전송 안내(`EXTERNAL_AI_PROMPT_NOTICE`, `docs/planning/external-llm.md` X2)는 입력창 하단에 상시 표시(`aria-describedby` 연결)하며, `Esc`(도크 전환 완료 후 열기 버튼으로 포커스 복귀) · 바깥 클릭(클릭 대상 포커스 유지) · 배치 완료 시 원래 하단 중앙바로 돌아간다.

- **연동 방식**: `VITE_CANVAS_SYNC=server` + `VITE_PROMPT_SYNC=server`일 때만 서버 API를 호출한다. 서버 캔버스(`VITE_CANVAS_SYNC=server`)에서 `VITE_PROMPT_SYNC`가 꺼져 있으면 공유 캔버스에 목업 결과가 저장되지 않도록 실행을 차단하며, 로컬 데모(`VITE_CANVAS_SYNC=local`)에서만 `local/promptMock.ts`의 고정 예시 결과(뉴스 카드 제외, 실제 fixture 기준일 `2026-05-15` 일치)로 화면·진행 표시·자동 배치·선 메모·실패/빈 결과 흐름을 검증한다.
- **요청 (`POST /api/v1/card-plans`)**: `{ canvasId, prompt }` → `202 { jobId, planId }` (편집 권한이 없으면 `403 K002`, 1~500자 위반은 `400 C001`).
- **폴링 (`GET /api/v1/jobs/{jobId}`)**: 기존 `waitJob`과 같은 간격(2초, RUNNING 1분 초과 시 5초)으로 `SUCCEEDED`·`FAILED`까지 폴링하며 경과 시간과 진행 상태를 표시한다.
- **결과 조회 (`GET /api/v1/card-plans/{planId}`)**: `{ id, canvasId, jobId, status, errorMessage, asOfDate, prompt, requestedBy, canvasLastSeq, createdAt, droppedCount, warnings, plan: { cards, links } | null }`을 받는다. `plan.cards`는 임시 키(`key`: `p1`, `p2`…)와 기존 카드 종류(`table` · `compare` · `dash` · `doc`(`documentId`), 뉴스 카드는 제외), `plan.links`는 `{ source, target, memo? }`로 구성되며 좌표는 서버가 정하지 않는다.
- **배치와 공유**: 화면이 임시 키(`key`)마다 새 UUID를 발급하고, 원본 표 기준으로 행·열 슬라이스를 검증한 뒤 기존 자동 배치 기준(`canvasLayout.ts` `computeAutoLayout`)으로 기존 카드 바운딩 박스 오른쪽 빈 영역에 겹치지 않게 좌표를 계산한다. 카드(`add_card` · `add_doc` · `add_dash`) → 비교 카드(`create_compare`) → 연결(`add_link`) 순으로 기존 캔버스 이벤트 한 묶음(`requestId` 하나)으로 보내고 `flush()` 저장 응답을 확인한 뒤 완료 안내를 표시한다(실패 시 `다시 저장` 제공). 연결 이유(`links[].memo`)는 선 메모(`set_link_memo`)로 저장하지 않고 배치 직후 결과 안내에만 표시한다(#528). 응답의 `asOfDate`는 완료 안내에 `"기준: YYYY-MM-DD"`로 표시한다.
- **실패와 빈 결과 구분**: 작업 `FAILED`·권한/네트워크 오류는 `errorMessage`와 함께 오류 배너 + `다시 시도`로 안내하고, `SUCCEEDED`이지만 `plan.cards`가 비면 `warnings[0]`을 경고 배너로 표시해 구분한다(전체 문서 폴백 없음).

## 8. 오류 처리 (화면)


| 상황                                  | 화면 동작                                                                                |
| ----------------------------------- | ------------------------------------------------------------------------------------ |
| 이벤트 전송 실패 (네트워크·5xx)                | 같은 `requestId`로 다음에 다시 보냄. "서버에 연결하지 못했습니다. 연결되면 다시 보냅니다."                           |
| 글 충돌 (`409 K003`)                   | 충돌한 글을 최신으로 바꾸고 "다른 사람이 먼저 고쳤습니다. 최신 글로 바꿨으니 확인한 뒤 다시 고쳐 주세요."                       |
| 그 밖의 이벤트 거절 (4xx)                   | 묶음을 버리고 "조작을 반영하지 못했습니다. 새로고침 후 다시 시도하세요."                                           |
| 다른 사람 변경의 번호 누락, 재접속                | 캔버스를 다시 조회                                                                           |
| 캔버스 열기 실패 (서버 모드)                   | "캔버스를 열지 못했습니다. 권한이 없거나 연결이 끊겼을 수 있습니다."                                             |
| 캔버스 일부 복원 실패 (`warnings`)           | "'{이름}' 캔버스 일부를 복원하지 못했습니다. 자료가 바뀌었을 수 있습니다."                                        |
| 권한 회수·캔버스 삭제 알림                     | 페이지 홈으로 가고 "이 캔버스를 볼 권한이 없습니다." 또는 "캔버스가 삭제되었습니다."                                   |
| 로컬 모드에서 권한이 풀림                      | 페이지 정보 창을 닫고 바로 페이지 홈으로                                                              |
| 비교 카드 원본 표 조회 실패                    | 비교 카드는 이전 결과 유지, "원본 표를 불러오지 못했습니다."(6.1). 펼친 시각화도 같음                                   |
| 표 카드 조회 중                           | 카드 안에 "표를 불러오는 중…"                                                                   |
| 표 카드 데이터 없음 (행 0개)                  | 카드 안에 "표에 값이 없습니다."                                                                  |
| 표 카드 일부 값 누락 (`values`에 `null`)     | 빈 칸은 "—", 카드 바닥에 "값 {n}개 없음"(남은 행의 고른 칸만, 수정값 반영)                                    |
| 표 카드 원본 없음 (4.2의 404 · 410)         | 카드 안에 "원본을 찾을 수 없습니다. 자료가 바뀌었을 수 있습니다."와 저장된 `tableId`. 카드는 지우지 않음                   |
| 적재 판이 바뀌어 고른 행을 못 찾음 (4.2 행 위치 안정성) | 찾은 행만 그리고 카드 바닥에 "행 {n}개를 찾지 못했습니다". 저장된 행은 지우지 않음. 지금은 행 범위를 벗어난 행만 셈(4.2 화면 구현 상태) |
| 적재 판이 바뀌어 수정값을 옮기지 못함               | 옮긴 수정값만 반영하고 카드 바닥에 "수정한 값 {n}개를 옮기지 못했습니다". 옮기지 못한 값은 사용자가 지울 때까지 남김                |
| 대시보드 카드 값 일부 없음 (4.4 `missing`)     | 차트는 그 칸을 비우고 표는 "—", 카드 바닥에 "값 {n}개 없음"                                              |
| 대시보드 카드 패널 없음 (저장한 `panel` ID가 없어짐) | 카드 안에 "패널을 찾을 수 없습니다. 자료가 바뀌었을 수 있습니다."와 저장된 패널 ID. 카드는 지우지 않음                       |
| 카드 태그 조회 실패                         | 이전 태그를 유지                                                                            |
| 분석 전 조작 전송 실패                       | 분석을 시작하지 않음(안내는 위 이벤트 오류 문구)                                                         |
| 401                                 | 로그인 화면으로 (서버 로그인 연동 뒤)                                                               |
| job `FAILED`                        | 분석 화면 상단 알림 바에 `errorMessage`를 표시하고 다시 시도 가능 상태 유지                                   |
| 질문 생성 거절 (`409`) · 브리지/요청 실패        | 질문 화면을 검토 화면으로 되돌리고 알림 바에 사유 표시(세션에 결과를 붙이지 않아 다시 `질문하기` 가능)                         |
| 업로드 거절 · 처리 실패                      | C16 파일 줄에 `포맷 불일치` · `회사 불일치` · `올리지 못함`과 사유                                         |


모든 오류 문구는 캔버스 위 오류 바에 뜨고 `닫기`로 닫는다(업로드 오류는 C16 파일 줄).

## 9. 정해야 할 것

- 공유 알림 (초대받은 사람에게 알릴지, 알린다면 메일 · 사내 메신저 중 무엇으로)
- 소유권 넘기기, 소유자 퇴사 · 부서 이동 시 처리
- 공유 링크 복사 기능 여부
- 분석 작업 결과를 받는 경로 (`GET /jobs/{id}`에 `analysisId`를 넣을지, 7.1 목록을 다시 부를지)
- 다음 분기 자료가 "들어왔다"를 판단하는 방법과 평가를 자동으로 돌릴지
- ~~분석 결과 조회 범위~~: 서버 분석 모드는 캔버스 권한자 모두의 분석을 보이고 만든 사람을 붙인다(#220, 7.1). 로컬 모드(데모)는 브라우저 저장이라 본인만 본다
- ~~기준 시점 전달 형식~~: 화면은 보내지 않고 서버가 캔버스 분기의 마지막 날로 계산한다(`docs/backend/ai-contract.md` 2.14 C2, 7.2)
- 로그인 연동: `LoginView`가 2.1을 부르고 토큰 · 사용자(숫자 `id`)를 저장하도록 바꾸는 시점. 그 전까지 서버 모드는 토큰이 없음
- 캔버스 목록 · 생성 · 이름 변경 · 삭제 · 공유(3.1~3.3, 3.9)를 서버 모드에서 부를 시점 (지금은 서버 모드에서도 `localStorage`)
- 자료 검색 둘러보기 탭(인사이트 · 뉴스)에도 기준 시점 필터를 걸지 (지금은 분석에서만)
- 메모 분류 · 주장 판정을 LLM으로 바꿀 때 판정 기준과 검증
- 통합 검색을 서버 한 API(`GET /search`)로 합칠지, 화면이 공시 · 문서 검색을 나눠 부를지
- 적재 판이 바뀌어 표를 만들 수 없을 때의 응답(4.2): `410`을 쓸지와 오류 코드(`docs/backend/api-spec.md` 2장 목록과 맞춤)
- 표를 연 뒤 적재 판이 바뀐 상태에서 보낸 `edit_cell` · `add_rows` · `remove_row`(3.6): 이벤트는 `r`만 담고 적재 판 기준이 없어, 4.2 행 위치 안정성의 복원 규칙(저장된 `datasetVersion` 비교)으로도 걸러지지 않는다. 이벤트에 보낸 쪽의 판 기준을 넣고 서버가 다른 판의 조작을 **거절**할지 **새 `r`로 옮길**지 정해야 한다. 이벤트 계약은 backend와 공유하므로(`docs/backend/api-spec.md` 5장) 함께 정한다. 적재기를 바꿔 행 순서가 밀릴 때만 생기는 문제라 서버 연동 전에는 발생하지 않는다
- 정정 공시(`supersededBy`)가 나왔을 때 표 카드를 자동으로 새 표로 바꿀지, 사용자가 고르게 할지
- 차원이 있는 표(자본변동표 등)를 언제 지원할지
- 주석 표 찾기 `GET /api/v1/filings/tables?rceptNo=&noteNo=`(4.2): research에 아직 없다. 생기면 화면 `api.noteTable`을 서버 조회로 바꾼다(#418)
- CapEx 정의(4.4): 지금은 현금흐름표 유형자산 취득(KT는 투자부동산 포함 회사 확장 개념). IR 자료의 CapEx와 값이 달라 어느 쪽을 쓸지, 무형자산 취득을 더할지
- 배당(주당 배당금 · 배당성향)처럼 XBRL에 없는 지표를 어디서 받을지(DART 배당 API 등). MVP 대시보드에서는 배당 패널을 뺐다(D30)
- 표 카드 `rowKeys` · `datasetVersion` 저장(3.5 · 4.2): 3.6 이벤트(`add_card` · `add_rows` · `remove_row`)에 필드를 더하고 canvas가 저장해야 한다. #266(research 조회)의 범위 밖이라 canvas 담당과 별도 이슈로 정한다
- `dataset.version`의 뜻(4.2 · 4.4): 지금은 행 순서가 같은 판(`filing.loader_version`)으로 적었다. research가 아는 판(`DataVersion`, DuckDB 파일 교체 단위)을 그대로 쓰면 파일을 바꿀 때마다 화면이 행을 다시 맞추게 되므로, 어느 쪽을 줄지 backend와 정한다(#266)
- 업로드 허용 형식과 업로드 문서 정책 (`AGENTS.md` 7장)
- 채팅 응답 방식 (`AGENTS.md` 7장). 데모에 채팅 화면이 없어 이 문서에 넣지 않음