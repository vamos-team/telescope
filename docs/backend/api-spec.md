# API 규약 (backend)

> 작성자 : 윤혜정 (이슈 #36)

> 화면이 부르는 API의 **경로와 필드는 `docs/frontend/api-spec.md`**(프론트 API 명세)를 기준으로 한다.
> 이 문서는 그 API들이 공통으로 따르는 backend 규약을 다룬다: 응답 형식, 에러 코드, 인증·사용자,
> 캔버스 권한, 실시간 동시 편집(저장 규칙·WebSocket·커서 공유), API별 구현 담당, 작업 상태, 실시간 전달 방식 기술 선정(11장).
>
> - 표시: **[현재]** 코드에 이미 있는 동작, **[제안]** 아직 코드가 없거나 팀 결정 전인 내용. 결정되면 [현재]로 바꾸고 10장에서 지운다.
> - 프론트 명세와 이 문서가 다르면 이 문서의 규약을 따르고, 프론트 명세를 맞춰 고친다.
> - `AGENTS.md` 7장의 미정 항목은 여기서 정하지 않는다.

## 1. 공통

### 1.1 규칙

| 항목 | 규칙 | 상태 |
|---|---|---|
| 기본 경로 | `/api/v1`. 리소스는 명사 복수형 | [현재] |
| 본문 | JSON, UTF-8. 파일 업로드만 `multipart/form-data` | [현재] |
| 필드 이름 | camelCase | [현재] |
| 인증 | 로그인으로 받은 토큰을 `Authorization: Bearer {accessToken}`으로 보낸다. 로그인·회원가입(`POST /api/v1/auth/login`, `/signup`), `GET /actuator/health`, 실시간 연결 주소(`GET /api/v1/ws`, 토큰은 STOMP `CONNECT`에서 검사) 외 모든 API에 필요. 없거나 틀리면 `401` | [현재] #34, #133 |
| 시각 | ISO 8601, 시간대 표기 없음, 한국 시간(배포 파드 `TZ=Asia/Seoul`): `"2026-11-25T09:30:00"`. 날짜만은 `"2026-11-25"` | [현재] |
| 금액 단위 | 원본 표는 공시 단위 그대로. 비교·근거 값의 십억원 변환은 코드가 한다(LLM에 맡기지 않음, `AGENTS.md` 4번) | [현재] |
| 기준 시점·허용 자료 | 분석·질문 생성의 기준 시점은 서버가 캔버스 분기로 계산한다. 소유자는 캔버스 분기를 바꿀 수 있고(4.2, #616), 바꾼 뒤 시작한 작업부터 적용된다. 평가 기준 시점도 서버가 질문 생성의 기준 시점과 오늘로 계산한다(7.8). backend가 허용 자료를 정해 agent에 넘기고, 필터 결과가 비어도 전체 자료로 넘어가지 않는다 | [현재] |
| 결과 보존 | 검토(분석)·질문 생성·평가 결과는 고치지 않고 새로 쌓는다 | [현재] |
| 실시간 | 캔버스의 다른 사람 변경·커서·접속자는 WebSocket(STOMP) `/api/v1/ws`로 받는다. 편집 저장은 HTTP로 한다 (5.5, 5.6, 선정 이유는 11장) | [현재] |

### 1.2 응답 형식 (`ApiResponse`) [현재]

성공이면 `error`가 `null`, 실패면 `data`가 `null`이다. 최상위에 `status`, `message` 필드는 없다.

```json
{ "data": { "id": 42 }, "error": null }
```

```json
{ "data": null, "error": { "code": "C002", "message": "ID 42번 작업을 찾을 수 없습니다." } }
```

- 화면은 `error.code`로 분기한다. `error.message`는 표시용이며 같은 코드라도 문구가 구체적으로 바뀔 수 있다.
- 에러 응답에 화면이 다시 그릴 데이터가 필요하면 `data`에 담는다(예: 글 충돌 시 현재 글, 5.3).

### 1.3 목록 (`PageResponse`) [현재 응답 형식, 요청 파라미터는 제안]

페이지가 필요한 목록은 `data`에 `{ content, page, size, totalElements, totalPages, hasNext }`를 담는다. `page`는 0부터 시작한다.
요청 파라미터는 `?page=0&size=20`(기본 20, 최대 100)을 제안한다. 활동 로그처럼 개수가 정해진 목록은 배열을 그대로 담는다.

### Swagger [현재] (#371)

브라우저에서 API 목록을 보고 직접 호출할 수 있다.

| 서비스 | 배포 주소 뒤에 붙일 경로 | 로컬 |
|---|---|---|
| research | `/api/v1/docs` | `http://localhost:8080/api/v1/docs` |
| auth | `/api/v1/auth/docs` | `http://localhost:8081/api/v1/auth/docs` |
| canvas | `/api/v1/canvases/docs` | `http://localhost:8082/api/v1/canvases/docs` |

- 로그인 응답의 `accessToken`을 `Authorize`에 넣으면 인증이 필요한 API도 호출한다. 배포 주소에서는 한 번만 넣으면 세 화면에 모두 적용된다. 이미 열어 둔 화면은 새로고침한다.
- 화면은 로그인 없이 열린다. `/internal` API는 나오지 않는다. 끄려면 `SWAGGER_ENABLED=false`를 준다.

| 후보 | 판단 |
|---|---|
| **(a) 서비스마다 자기 경로 아래에 화면을 둔다** (선택) | 지금 Ingress 경로로 바로 열리고 인프라를 바꾸지 않는다 |
| (b) 한 화면에 세 서비스를 모은다 | 로컬에서는 포트가 달라 다른 서비스 명세를 읽지 못한다 |

라이브러리는 `springdoc-openapi` 3.2.0이다. 3.2.1은 Spring Boot 4.2용이라 쓰지 않는다.

## 2. 에러 코드

| 코드 | HTTP | 기본 메시지 | 언제 | 상태 |
|---|---|---|---|---|
| `C001` | 400 | 입력값이 올바르지 않습니다. | 검증 실패, 형식 오류. 메시지는 `필드명: 사유`(첫 오류 하나) | [현재] |
| `C002` | 404 | 요청한 리소스를 찾을 수 없습니다. | 없는 ID, 없는 경로 | [현재] |
| `C003` | 405 | 지원하지 않는 HTTP 메서드입니다. | | [현재] |
| `C004` | 409 | 이미 있는 값입니다. | 고유해야 하는 값이 이미 있음(대상 회사 고유번호·짧은 이름, 다른 회사와 겹치는 별칭, #902) | [현재] |
| `C999` | 500 | 서버 내부 오류가 발생했습니다. | 예상하지 못한 오류. 내부 정보는 담지 않음 | [현재] |
| `J001` | 409 | 허용되지 않는 작업 상태 전이입니다. | `docs/backend/job.md` 3.1 | [현재] |
| `A001` | 401 | 사번 또는 비밀번호가 올바르지 않습니다. | 로그인 실패. 무엇이 틀렸는지 구분하지 않음 | [현재] |
| `A002` | 401 | 인증이 필요합니다. | 토큰 없음·형식 오류·위조. 다시 승인된 회원이 강퇴 전에 받은 토큰(#516, `docs/backend/auth.md` 8장) | [현재] |
| `A003` | 401 | 인증이 만료되었습니다. | 토큰 만료 | [현재] |
| `A004` | 403 | 권한이 없습니다. | 관리자 전용 기능을 `USER`가 호출 | [현재] |
| `A005` | 409 | 이미 가입된 사번입니다. | 회원가입 사번이 이미 있거나 관리자로 정해 둔 사번(`ADMIN_EMPLOYEE_NO`, `ADMIN_PROMOTE_EMPLOYEE_NOS`)과 같음. 둘을 구분하지 않음 | [현재] |
| `A006` | 429 | 로그인을 여러 번 실패해 잠시 잠겼습니다. 잠시 후 다시 시도해 주세요. | 같은 사번으로 연속 5회 로그인 실패 후 10분 동안. 남은 초는 `Retry-After` 헤더. 없는 사번도 같음 (3.2, `docs/backend/auth.md`) | [현재] |
| `A007` | 403 | 관리자 승인을 기다리고 있습니다. 승인 후 로그인할 수 있습니다. | 가입은 했지만 관리자 승인 전 계정이 맞는 비밀번호로 로그인. 비밀번호가 틀리면 `A001` (3.2) | [현재] |
| `A008` | 403 | 가입이 거절되었습니다. 같은 사번으로 다시 가입 신청할 수 있습니다. | 관리자가 거절한 계정이 맞는 비밀번호로 로그인. 비밀번호가 틀리면 `A001` (3.2, 3.6, #515) | [현재] |
| `A009` | 403 | 이용이 중지된 계정입니다. 같은 사번으로 다시 가입 신청할 수 있습니다. | 관리자가 강퇴한 계정이 맞는 비밀번호로 로그인. 비밀번호가 틀리면 `A001` (3.2, 3.6, #515). **토큰이 유효해도 회원이 승인됨이 아니면(강퇴 등) 모든 서비스의 인증이 필요한 API가 이 코드로 거절**한다(#516, `docs/backend/auth.md` 8장). 화면은 이 코드를 받으면 로그아웃한다 | [현재] |
| `A010` | 409 | 지금 회원 상태에서는 할 수 없습니다. | 승인 대기가 아닌 회원 거절, 승인된 일반 회원이 아닌 회원(관리자·본인 포함) 강퇴 (3.6, #515) | [현재] |
| `A011` | 401 | 로그인이 만료되었습니다. 다시 로그인해 주세요. | 리프레시 토큰이 없음 · 만료 · 유예(1분)가 지난 재사용 · 폐기됨(로그아웃 · 강퇴). 비밀번호로 다시 로그인한다 (3.7, #541) | [현재] |
| `K001` | 403 | 이 캔버스를 볼 권한이 없습니다. | 권한 없는 캔버스(공유가 풀림 포함) | [제안] |
| `K002` | 403 | 이 캔버스를 수정할 권한이 없습니다. | 보기 권한으로 쓰기, 소유자 전용 기능을 다른 사람이 호출 | [제안] |
| `K001` | 403 | 이 캔버스를 볼 권한이 없습니다. | 권한 없는 캔버스(공유가 풀림 포함) | [현재] |
| `K002` | 403 | 이 캔버스를 수정할 권한이 없습니다. | 보기 권한으로 쓰기, 소유자 전용 기능을 다른 사람이 호출 | [현재] |
| `K003` | 409 | 다른 사람이 먼저 글을 고쳤습니다. | 프롬프트 글의 기준 버전이 현재 버전과 다름 (5.3) | [현재] |
| `K004` | 403 | 다른 사람이 단 메모는 고치거나 지울 수 없습니다. | 남이 단 메모 카드·카드 메모·선 메모를 고치거나 지움 (5.3, #170) | [현재] |
| `K005` | 403 | 다른 사람이 찍은 도장은 옮기거나 크기를 바꾸거나 지울 수 없습니다. | 남이 찍은 도장을 `move_card`·`remove_card`로 옮기거나 지움, `resize_stamp`로 크기를 바꿈 (5.3, #763, #886) | [현재] |
| `P001` | 409 | 근거가 충분한 주장이 없습니다. | 질문 생성 시작. 판정이 충분이고 남은 근거가 1개 이상인 주장이 없음. 전체 결과로 되돌리지 않음 (7.6) | [현재] |
| `P002` | 409 | 검토가 아직 끝나지 않았습니다. | 질문 생성 시작. 바탕 분석이 `SUCCEEDED`가 아니거나 결과가 없음 (7.6) | [현재] |
| `P003` | 409 | 평가할 예상 질문이 없습니다. 질문을 먼저 생성해 주세요. | 평가 시작. 그 분석에 성공한 질문 생성이 없거나, 그 결과에 남은 질문이 없음 (7.8, #289) | [현재] |
| `P004` | 409 | 다음 분기 자료가 아직 없습니다. | 평가 시작. 평가 기간(평가 분기가 끝난 다음 날부터)이 아직 시작되지 않음. 기간을 넓히지 않는다 (7.8, #289) | [현재] |
| `P005` | 409 | 재무 데이터가 아직 준비되지 않아 애널리스트 Agent를 실행할 수 없습니다. | 애널리스트 Agent 시작. 활성 재무 데이터 판이 없음. 판 없이 보내지 않는다 (7.10, #657) | [제안] |
| `P006` | 409 | 연간 애널리스트 Agent 결과가 아직 없습니다. | 둘러보기 연간 결과를 캔버스로 옮기기. 그 실행에 결과가 없음(만드는 중 · 실패) (7.11, #679) | [제안] |
| `P007` | 409 | 캔버스 기준 시점보다 뒤의 연간 결과는 옮길 수 없습니다. | 둘러보기 연간 결과를 캔버스로 옮기기. 연간 결과의 기준 시점(그해 12월 31일)이 캔버스 기준 시점보다 뒤 (7.11, #679) | [제안] |
| `D001` | 400 | 올릴 수 없는 파일입니다. | 문서 업로드 거절. `data.reason`이 `FORMAT_MISMATCH`(형식·빈 파일) 또는 `COMPANY_MISMATCH`(대상 회사 아님) (7.3) | [현재] |
| `D002` | 503 | 뉴스 실시간 검색을 지금 쓸 수 없습니다. | 뉴스 실시간 검색 · 기사 고르기. 수집 서버가 아님 · 네이버 키 없음 · 네이버 또는 내부 호출 실패. 실패 문구는 서버 문구 그대로 (7.3, #686) | [현재] |
| `D003` | 429 | 요청이 너무 잦습니다. 잠시 후 다시 시도해 주세요. | 뉴스 실시간 검색 · 기사 고르기 · 썸네일 조회. 사용자별 1분 요청 수를 넘음(검색 10번, 고르기 20번, 썸네일 20번) (7.3, #686·#821) | [현재] |
| `F001` | 410 | 정정공시로 대체된 표입니다. | `TABLE_GONE`. `data`에 `tableId`·`supersededBy`(없으면 `null`)를 담음 (6.1) | [현재] |
| `F002` | 503 | 재무 자료를 조회할 수 없습니다. 잠시 후 다시 시도해 주세요. | 활성 판 없음, 조회 미설정·시간 초과·파일 없음·응답 계약 오류 (6.1) | [현재] |
| `F003` | 410 | 분석 당시 재무 자료를 볼 수 없습니다. | 분석 당시 차트(`analysisId`)에서 분석에 판이 없거나 그 판 파일이 없음. 다시 시도해도 같다 (`filing.md` 분석 당시 차트, #482) | [현재] |

- 코드 형식: 영역 접두사 한 글자 + 번호 세 자리. `C` 공통, `J` 작업, `A` 인증, `K` 캔버스, `D` 문서, `F` 공시·재무 조회, `P` 질문 생성(예측)·평가.
- 화면이 같은 코드 안에서 이유를 더 나눠야 하면 코드는 늘리지 않고 실패 응답의 `data`에 이유를 담는다(예: `K003`의 현재 글, `D001`의 `reason`).

## 3. 인증·사용자 [현재] (#34, 회원가입·관리자 시드 #133, 로그인 실패 잠금 #164, 가입 승인 #228, 리프레시 토큰 #541)

### 3.1 사용자 필드 (`User`)

| 필드 | 설명 | 타입 |
|---|---|---|
| `id` | 사용자 ID. 숫자 PK. API 경로·요청에서 사람을 가리킬 때는 이 값을 쓴다 | number |
| `employeeNo` | 사번. 로그인과 검색·표시에만 쓴다 | string |
| `name` | 이름 | string |
| `dept` | 부서. 표시용이며 권한에 쓰지 않는다 | string |
| `job` | 직무 (예: 재무기획, 부서장). 표시용 | string |
| `role` | 서비스 전체 역할 `ADMIN` / `USER`. 공용 문서 수집·삭제는 `ADMIN`만 | string |
| `status` | 회원 상태 `PENDING`(승인 대기) / `APPROVED` / `REJECTED`(거절) / `REMOVED`(강퇴). `APPROVED`만 로그인할 수 있다(#228, #515) | string |

- 사번을 ID로 쓰지 않는 이유: 사번은 사람이 읽는 업무 값이라 바뀌거나 형식이 달라질 수 있고, 다른 테이블이 참조하는 키는 바뀌지 않아야 한다.
- 비밀번호 해시는 어떤 응답에도 담지 않는다.
- `users` 테이블: V13에서 `login_id`를 `employee_no`(고유)로 바꾸고 `dept`, `job`(NULL 허용)을 더했다(#34). V18에서 `status`를 더하고 이미 있던 계정은 모두 `APPROVED`로 채웠다(#228).

### 3.2 규칙

- 로그인은 사번 + 비밀번호(`POST /api/v1/auth/login`). 응답은 `{ accessToken, tokenType: "Bearer", expiresIn, refreshToken, refreshExpiresIn, user }`. `expiresIn` · `refreshExpiresIn`은 초다.
- 액세스 토큰은 HS256 JWT, 만료 1시간(`JWT_ACCESS_TOKEN_EXPIRY`). 만료되면 리프레시 토큰(기본 14일, `AUTH_REFRESH_TOKEN_EXPIRY`)으로 비밀번호 없이 다시 받는다(3.7, #541). 서명 키 `JWT_SECRET`(32바이트 이상)이 없으면 기동하지 않는다.
- 역할(`role`)은 토큰에 담긴 값을 쓴다. 요청마다 DB를 조회하지 않는 대신, 역할이 바뀌어도 기존 토큰이 만료될 때까지(토큰 만료 시간 `JWT_ACCESS_TOKEN_EXPIRY`만큼, 기본 1시간) 예전 역할로 동작한다. 만료 시간을 늘리면 이 지연도 그만큼 길어진다. 캔버스 공유 권한은 요청마다 DB에서 확인하므로 이 영향이 없다.
- 공개 경로: `GET /actuator/health`(하위 프로브 포함), `GET /actuator/prometheus`(지표를 켠 서비스만. Ingress가 보내지 않아 외부에서는 닿지 않음, #295), `POST /api/v1/auth/login`, `POST /api/v1/auth/signup`, `POST /api/v1/auth/refresh` · `POST /api/v1/auth/logout`(리프레시 토큰으로 확인, #541), `GET /api/v1/ws`(WebSocket 연결. 인증은 STOMP `CONNECT`에서 같은 토큰 검증으로 한다). 그 밖은 모두 인증이 필요하다.
- 계정 만들기(결정 2026-11-27, #133): **회원가입은 누구나** 한다(역할은 항상 `USER`, 같은 사번은 다시 가입할 수 없음. 거절 · 강퇴된 사번만 다시 신청할 수 있음(3.6), 3.3). **첫 관리자는 배포 때 환경변수로 시드**한다(3.4). 회원가입으로는 `ADMIN`이 생기지 않는다.
- 가입 승인(결정 2026-11-30, #228): 가입하면 **승인 대기(`PENDING`)**로 저장하고 토큰을 주지 않는다. **관리자가 승인(3.6)해야 로그인**할 수 있다. 승인 대기 계정은 비밀번호가 맞을 때만 `403` `A007`로 알리고, 틀리면 다른 계정과 같은 `A001`이다(비밀번호를 모르면 승인 대기 여부를 알 수 없음). 이미 있던 계정은 모두 승인됨으로 두었고, 기존 계정 중 관리자는 환경변수로 지정한다(3.5). 처음 배포할 때는 예전 auth와 함께 도는 구간의 승인 우회를 막도록 가입 요청을 막고 배포한다(`docs/backend/auth.md` 7.3).
- 로그인 실패 잠금(결정 2026-11-27, #164): 같은 사번으로 **연속 5회** 틀리면 그때부터 **10분** 동안 로그인을 막는다. 5번째 실패의 응답은 `A001`이고 6번째 시도부터 `429` `A006`(+ `Retry-After` 초)이며, 잠긴 동안은 맞는 비밀번호도 거절한다. 성공하면 횟수를 0으로 되돌린다. 없는 사번도 같은 방식으로 세고 같은 응답을 준다. 횟수·잠금은 DB(`login_attempt`)에 두어 재시작해도 유지된다. 횟수·시간은 `AUTH_LOGIN_MAX_FAILURES`, `AUTH_LOGIN_LOCK_DURATION`으로 바꿀 수 있다. 결정 이유와 한계는 `docs/backend/auth.md`.
- 로그아웃은 `POST /api/v1/auth/logout`으로 리프레시 토큰을 폐기하고, 액세스 토큰은 클라이언트가 버린다(3.7). 웹 화면은 로그아웃 버튼으로 나갈 때 폐기를 부르고(#859), 만료 · 강퇴로 끊길 때는 서버 호출 없이 두 토큰을 버린다.
- 사용자 검색(`GET /api/v1/users?q=`)은 사번·이름·부서 일부로 찾는다. 응답에 `role`은 담지 않는다. 승인 대기 계정은 아직 서비스를 쓸 수 없으므로 검색(캔버스 공유 초대 후보)에 나오지 않는다.

| 상황 | HTTP | 코드 |
|---|---|---|
| 사번 없음, 비밀번호 불일치 | 401 | `A001` |
| `Authorization` 헤더 없음, `Bearer` 형식 아님, 서명 위조 | 401 | `A002` |
| 토큰 만료 | 401 | `A003` |
| 관리자 전용 기능을 `USER`가 호출 | 403 | `A004` |
| 회원가입 사번이 이미 있음, 관리자 사번으로 가입 | 409 | `A005` |
| 같은 사번으로 연속 5회 실패한 뒤 10분 안에 로그인 시도 | 429 | `A006` |
| 승인 대기 계정이 맞는 비밀번호로 로그인 | 403 | `A007` |
| 리프레시 토큰이 없음 · 만료 · 유예가 지난 재사용 · 폐기됨(3.7) | 401 | `A011` |
| 회원가입 필수값 누락, 비밀번호 규칙 위반 | 400 | `C001` |

### 3.3 회원가입 `POST /api/v1/auth/signup`

요청:

| 필드 | 필수 | 규칙 |
|---|---|---|
| `employeeNo` | ○ | 공백 불가, 100자 이하. 앞뒤 공백은 지우고 저장 |
| `password` | ○ | 8자 이상, UTF-8 72바이트 이하(BCrypt 상한). 해시로만 저장 |
| `name` | ○ | 공백 불가, 100자 이하. 앞뒤 공백은 지우고 저장 |
| `dept` | | 100자 이하. 비우거나 공백이면 `null` |
| `job` | | 100자 이하. 비우거나 공백이면 `null` |

```json
{ "employeeNo": "1001", "password": "password-1", "name": "김예산", "dept": "재무팀", "job": "재무기획" }
```

- 응답은 `201`, 본문은 가입한 사용자(3.1 필드, `status: "PENDING"`)다. **토큰은 주지 않는다**(#228, 이전에는 로그인 응답과 같았음). 관리자가 승인한 뒤 로그인한다.

```json
{ "data": { "id": 12, "employeeNo": "1001", "name": "김예산", "dept": "재무팀", "job": "재무기획", "role": "USER", "status": "PENDING" }, "error": null }
```

- `role`은 요청으로 받지 않는다. 보내도 무시하고 항상 `USER`로 만든다.
- 관리자로 정해 둔 사번(`ADMIN_EMPLOYEE_NO`, `ADMIN_PROMOTE_EMPLOYEE_NOS`)으로는 가입할 수 없다(`A005`). 시드 · 지정 전에 일반 사용자가 관리자 사번을 먼저 차지하지 못하게 한다.

### 3.4 첫 관리자 시드

서버가 뜰 때 한 번 환경변수를 읽어 `ADMIN` 계정을 만든다.

| 환경변수 | 설명 |
|---|---|
| `ADMIN_EMPLOYEE_NO` | 관리자 사번 |
| `ADMIN_PASSWORD` | 관리자 비밀번호. 3.3과 같은 규칙. 배포에서는 Secret으로 넣는다 |
| `ADMIN_NAME` | 표시 이름(선택). 비우면 `관리자` |

- 사번·비밀번호가 둘 다 비면 아무것도 하지 않는다. 한쪽만 있거나, 비밀번호가 규칙에 맞지 않거나, 사번·이름이 100자를 넘으면 기동하지 않는다.
- 그 사번이 이미 있으면 건너뛰고 역할·비밀번호를 바꾸지 않는다. 그 계정이 `USER`면 관리자 자리가 막힌 것이므로 경고 로그를 남긴다.
- 서버 여러 대가 동시에 떠 저장이 고유 제약에 걸리면 사번을 다시 조회해, 있으면 위와 같이 건너뛰고 없으면 기동을 멈춘다(다른 제약 위반을 숨기지 않는다).
- 값 없이 배포한 사이에 누가 그 사번으로 가입하면 관리자를 만들 수 없으므로, 첫 배포부터 넣는다.
- 비밀번호는 로그에 남기지 않는다.
- 시드로 만든 관리자는 승인됨(`APPROVED`)이다.

### 3.5 기존 계정 관리자 지정 (#228)

이미 가입 · 승인된 계정을 `ADMIN`으로 올린다. 서버가 뜰 때마다 환경변수를 읽고, 여러 번 돌아도 결과가 같다.

| 환경변수 | 설명 |
|---|---|
| `ADMIN_PROMOTE_EMPLOYEE_NOS` | 관리자로 올릴 사번, 쉼표로 구분. 비우면 아무도 올리지 않는다. 공개 저장소라 값은 배포 Secret으로만 넣고 코드 · 문서에 적지 않는다 |

- 승인된 계정만 올린다. 없는 사번이나 승인 대기 계정은 올리지 않고 경고 로그만 남긴다(승인 대기 계정을 올리면 승인 없이 관리자가 생긴다).
- 목록에서 빠져도 관리자를 내리지 않는다. 역할 변경 API는 범위 밖이다.
- 역할은 토큰에 담기므로, 올려진 사람은 다시 로그인해야 관리자 기능을 쓴다(3.2).

### 3.6 회원 관리 API (#228)

관리자(`ADMIN`)만 쓴다. 그 밖은 `403` `A004`. 경로가 `/api/v1/users` 아래라 Ingress가 auth 서비스로 보낸다.

| 메서드 · 경로 | 설명 | 응답 |
|---|---|---|
| `GET /api/v1/users/members` | 전체 회원, 최근 가입순 | `200`, 회원 목록 |
| `GET /api/v1/users/members?status=PENDING` | 승인 대기 회원만(`APPROVED` · `REJECTED` · `REMOVED`도 가능). 그 밖의 값은 `400` `C001` | `200`, 회원 목록 |
| `POST /api/v1/users/{id}/approve` | 가입 승인. 이미 승인됐으면 그대로 `200`. 거절 · 강퇴된 회원도 승인하면 `APPROVED`로 돌아간다. 없는 회원은 `404` `C002` | `200`, 승인한 회원 |
| `POST /api/v1/users/{id}/reject` | 가입 거절(#515). 승인 대기 회원만. 이미 거절됐으면 그대로 `200`. 그 밖의 상태는 `409` `A010`, 없는 회원은 `404` `C002` | `200`, 거절한 회원 |
| `POST /api/v1/users/{id}/remove` | 강퇴(#515). 승인된 일반(`USER`) 회원만. 이미 강퇴됐으면 그대로 `200`. 관리자(본인 포함) · 그 밖의 상태는 `409` `A010`, 없는 회원은 `404` `C002` | `200`, 강퇴한 회원 |

회원 한 명:

| 필드 | 설명 |
|---|---|
| `id`, `employeeNo`, `name`, `dept`, `job`, `role`, `status` | 3.1과 같음 |
| `createdAt` | 가입 시각(ISO 8601, 시간대 표기 없음) |
| `reappliedAt` | 거절 · 강퇴 뒤 같은 사번으로 마지막으로 다시 신청한 시각(`createdAt`과 같은 형식, #535). 처음 가입이면 `null`. 승인 뒤에도 남는다. 화면은 `PENDING`이고 값이 있으면 "재신청"으로 표시한다 |
| `removedAt` | 마지막으로 강퇴된 시각(ISO 8601, UTC `Z` 표기, #516). 강퇴된 적이 없으면 `null`. 재신청 · 승인 뒤에도 남는다. 재신청이면서 값이 있으면 강퇴 후 재신청이라 승인하면 그 사번의 예전 캔버스 · 공유를 이어받는다. 값이 없으면 거절 후 재신청이라 이어받을 것이 없다(#536 리뷰). V26 전에 강퇴된 회원은 값이 없다 |

- 비밀번호 해시는 담지 않는다. 회원 수가 적어 페이지 나누기는 하지 않는다.
- 거절 · 강퇴는 행을 지우지 않고 상태만 바꾼다. 캔버스 · 메모 작성자 이름이 남는다(#515).
- 거절 · 강퇴된 사번으로 다시 가입(3.3)하면 같은 행(같은 `id`)을 새 비밀번호 · 이름 · 부서 · 직무로 덮고 `PENDING`으로 되돌린다. 응답은 새 가입과 같은 `201`이다. 재신청 시각을 `reappliedAt`에 남긴다(#535).
- 거절 · 강퇴 계정은 사람 찾기(3.1)에 나오지 않는다.
- 강퇴하면 그 전에 받은 토큰도 막는다(#516). auth는 바로, canvas · research는 늦어도 5초 안에 `403 A009`로 거절한다(`docs/backend/auth.md` 8장).
- 강퇴된 회원이 재신청해 다시 승인돼도 강퇴 전에 받은 토큰은 살아나지 않는다. 그 토큰은 `401 A002`로 거절하고, 새로 로그인한 토큰만 쓸 수 있다(#516).
- 삭제 · 역할 변경은 범위 밖이다(필요해지면 이슈).

**auth 내부 API (#516)**: 다른 backend 서비스(canvas · research)가 회원 상태를 볼 때 쓴다. 화면은 부르지 않는다. `X-Internal-Api-Key`가 없거나 다르면 `401 A002`.

| 호출 | 경로 | 응답 `data` | 오류 |
|---|---|---|---|
| 회원 상태 | `GET /internal/v1/users/{id}/status` | `{ "id": 7, "status": "APPROVED", "removedAt": "2026-12-07T01:02:03.456Z" }`. `removedAt`은 마지막 강퇴 시각(UTC, 강퇴된 적이 없으면 `null`) | 없는 회원 `404 C002` |


### 3.7 토큰 재발급 · 로그아웃 (#541)

액세스 토큰이 만료돼도 비밀번호 없이 다시 받게 한다. 오래 켜 두는 클라이언트(터미널 도구 등)를 위한 것이고, 웹 화면도 쓴다(#858). 두 API 모두 `Authorization` 헤더 없이 리프레시 토큰만으로 받는다(만료된 액세스 토큰이 붙어 와도 통과). 결정 이유와 한계는 `docs/backend/auth.md` 9장.

| 메서드 · 경로 | 요청 | 응답 |
|---|---|---|
| `POST /api/v1/auth/refresh` | `{ "refreshToken": "..." }` | `200`, 로그인과 같은 형식(`accessToken`, `refreshToken` 모두 새것). **쓴 리프레시 토큰은 1분 뒤부터 다시 쓸 수 없다** |
| `POST /api/v1/auth/logout` | `{ "refreshToken": "..." }` | `200`, `data: null`. 그 로그인에서 재발급으로 이어진 토큰을 모두 폐기한다(#920). 없거나 이미 폐기된 토큰이어도 `200` |

- 리프레시 토큰은 한 번 쓰면 새것으로 바꾼다. 재발급 응답의 새 토큰을 저장해 다음에 쓴다.
- **유예(#920)**: 응답을 못 받았으면 같은 토큰으로 다시 요청한다. 처음 쓴 때부터 1분(`AUTH_REFRESH_TOKEN_REUSE_GRACE`) 안이면 새 토큰을 또 준다. 같은 토큰을 동시에 두 번 보내도 둘 다 성공한다.
- **재사용 감지(#920)**: 1분이 지난 뒤 이미 쓴 토큰이 다시 오면 탈취로 보고 `A011`로 거절하며, 그 로그인에서 이어진 토큰을 모두 폐기한다. 다른 기기에서 따로 로그인한 토큰은 그대로다.
- 재발급 때 역할(`role`)은 지금 DB 값으로 새로 담는다.
- 회원이 승인됨이 아니면 로그인과 같은 코드로 거절한다(`A007` · `A008` · `A009`). 이때도 토큰은 쓴 것으로 남는다.
- **강퇴하면 그 회원의 리프레시 토큰을 모두 폐기한다.** 다시 승인돼도 강퇴 전에 받은 리프레시 토큰은 `A011`이고, 비밀번호로 새로 로그인해야 한다(#516과 같은 이유).
- 리프레시 토큰이 비었으면 `400` `C001`, 없거나 만료 · 폐기됐거나 유예가 지난 재사용이면 `401` `A011`(구분하지 않음).

## 4. 캔버스 권한 [현재] (#82)

캔버스마다 **소유자**(만든 사람) 한 명이 있고, 소유자가 다른 사용자를 **편집** 또는 **보기**로 초대한다. 부서는 권한에 쓰지 않는다.
일반 액세스(회사 전체 공개)는 두지 않는다. 캔버스는 소유자와 직접 초대받은 사람만 볼 수 있다.

| 기능 | 소유자 | 편집 | 보기 | 권한 없음 |
|---|---|---|---|---|
| 캔버스 열기, 활동 로그, 비교·근거·메모 조회, 공유 명단 보기 | ○ | ○ | ○ | `K001` |
| 카드·연결 조작 (`events`) | ○ | ○ | `K002` | `K001` |
| 검토(분석)·질문 생성·평가 시작 | ○ | ○ | `K002` | `K001` |
| 검토·질문 생성·평가 결과 보기 (다른 사람이 만든 것 포함) | ○ | ○ | ○ | `K001` |
| 실시간 구독, 커서 공유 | ○ | ○ | ○ | `K001` |
| 이름 변경 | ○ | ○ | `K002` | `K001` |
| 삭제 | ○ | `K002` | `K002` | `K001` |
| **공유 설정 변경 (초대·권한 변경·내보내기)** | ○ | `K002` | `K002` | `K001` |
| **기준 시점(분기) 변경** (#616) | ○ | `K002` | `K002` | `K001` |

- 초대는 수락 단계 없이 바로 반영된다.
- 소유자는 한 명이며 권한을 바꾸거나 내보낼 수 없다. 소유권 넘기기는 MVP 범위 밖이다.
- 권한은 HTTP 요청과 실시간 구독 모두에서 서버가 확인한다. 공유가 풀린 사람은 다음 요청부터 `K001`을 받고, 열어 둔 실시간 구독도 끊긴다.
- 공유 설정 변경과 그 결과는 활동 로그에 남는다.
- 캔버스 목록은 내가 소유했거나 초대받은 캔버스다. 각 항목에 내 권한(`owner` / `edit` / `view`)을 담는다.
- **사람 정보 모양 [현재] (#149)**: 캔버스 응답과 실시간 메시지의 사람은 `{ "id": 2, "name": "박망", "dept": "네트워크센터" }`이다(소유자 `owner`, 마지막 수정자 `updatedBy`, 카드 `createdBy`, 선 메모 `memoBy`, 활동 로그 `author`, 실시간 `author`·`user`). 사용자가 없으면 `name`·`dept`는 `null`, 부서가 없으면 `dept`만 `null`.
- **공유 명단 응답 [현재]** (`GET`·`PUT /api/v1/canvases/{id}/shares`): 요청은 `{ "members": [{ "userId": 2, "role": "edit" }] }` 그대로다.

```json
{
  "ownerId": 1,
  "owner": { "id": 1, "name": "이재무", "dept": "네트워크센터" },
  "members": [ { "userId": 2, "role": "edit", "name": "박망", "dept": "네트워크센터" } ]
}
```
- 삭제는 목록에서 숨기는 방식(삭제 표시)을 제안한다. 그 캔버스로 만든 초안·질문·평가 결과는 남는다.
- **결과물 조회 범위 (결정)**: 캔버스에서 만든 초안·질문·평가는 만든 사람만이 아니라 **그 캔버스에 권한이 있는 사람 모두**가 본다.
  결과물에는 만든 사람(`createdBy`)을 남긴다. 공유가 풀리면 그 캔버스의 결과물도 볼 수 없다.
  루트 `AGENTS.md` 1장도 이 규칙을 따른다(#79).

### 4.1 서비스 간 내부 API [현재] (#237)

다른 backend 서비스(research)가 canvas를 부를 때 쓴다. 화면은 부르지 않는다. `X-Internal-Api-Key` 헤더가 없거나 다르면 `401 A002`다(`InternalApiKeyFilter`). 응답은 `ApiResponse`로 감싼다.

| 호출 | 경로 | 응답 `data` | 오류 |
|---|---|---|---|
| 권한 확인 | `GET /internal/v1/canvases/{id}/access?userId=` | `{ "active": true, "role": "edit" }`. 권한이 없으면 `role`이 `null` | 없거나 삭제된 캔버스 `404 C002` |
| 분석용 캔버스 상태 | `GET /internal/v1/canvases/{id}/snapshot?userId=` | 아래 | 보기 권한이 없으면 `403 K001`, 없거나 삭제된 캔버스 `404 C002` |

분석용 캔버스 상태는 research가 분석 요청의 `canvas` 칸(`docs/backend/ai-contract.md` 2.14)을 채울 때 쓴다.

```json
{
  "canvasId": 5,
  "quarter": "2026년 1분기",
  "lastSeq": 120,
  "cards": [
    { "id": "0d9f…", "kind": "table", "x": 120, "y": 80, "tableId": "SKT_2026Q1_is", "rows": [3, 5], "cols": [0, 1],
      "vcol": 0, "edits": {}, "sort": null, "memo": null, "memoVersion": 0, "memoBy": null, "createdBy": 1,
      "createdSource": "web", "cardPlanRunId": 12 }
  ],
  "links": [ { "id": "7a1c…", "source": "…", "target": "0d9f…", "memo": "근거", "memoVersion": 1, "memoBy": 1 } ],
  "warnings": []
}
```

- 카드·연결은 캔버스 열기 응답(`GET /api/v1/canvases/{id}`, 화면 명세 `docs/frontend/api-spec.md` 3.5)과 필드가 같다. 다른 점은 사람(`createdBy`, `memoBy`)이 이름·부서 없이 **사용자 ID(숫자)**라는 것과, 캔버스 정보가 `meta` 대신 `canvasId`·`quarter`만 있다는 것이다. 도장 카드(`stamp`, #763)는 분석 입력이 아니라 담지 않는다.
- `lastSeq`와 카드·연결은 **같은 시점**에 읽는다. 읽는 도중 커밋된 편집은 들어가지 않는다.
- `quarter`는 `"YYYY년 N분기"` 형식이다(캔버스 생성 때 검사). 기준 시점(분기 말일)은 research가 계산한다.
- `warnings`는 열기 응답과 같다(원본 카드가 사라진 비교·시각화 카드). 분석을 진행할지는 research가 정한다.

### 4.2 기준 시점(분기) 변경 `PUT /api/v1/canvases/{id}/quarter` [현재] (#616)

소유자만 캔버스 분기를 바꾼다. 결정 이유는 `docs/backend/canvas.md` 16장.

| 항목 | 내용 |
|---|---|
| 요청 본문 | `{ "quarter": "2026년 2분기" }`. `YYYY년 N분기`만 받는다(만들기와 같은 검사) |
| 요청 헤더 | `X-Client-Source`(선택). 규칙은 5.2와 같고 `set_quarter` 이벤트에 남는다 |
| 응답 `200` | 캔버스 목록 항목과 같은 모양(`{ id, name, quarter, owner, myRole, updatedAt, updatedBy, cardCount, createdSource }`) |
| 에러 | 형식 오류 `400 C001`, 소유자 아님 `403 K002`, 권한 없음 `403 K001`, 없거나 삭제된 캔버스 `404 C002` |

- 바뀌면 이벤트 번호를 하나 쓰고 `set_quarter` 이벤트(`{ "type": "set_quarter", "from": "2026년 1분기", "to": "2026년 2분기" }`)로 기록한다. 활동 로그에 "기준 시점을 바꿈"으로 보이고, 다른 권한자는 실시간 이벤트 메시지(5.5)로 받는다.
- 같은 분기면 `200`으로 현재 상태를 돌려주고 이벤트를 남기지 않는다.
- `set_quarter`는 서버만 만든다. 이벤트 묶음(`POST /events`, 5.2)으로 보내면 알 수 없는 이벤트로 `400 C001`.
- 이미 시작한 분석·카드 구성과 지난 분석·질문·평가 결과는 저장된 기준 시점을 그대로 쓴다. 바꾼 뒤 시작한 작업부터 새 분기로 기준 시점을 계산한다.

### 4.3 이름 변경 `PATCH /api/v1/canvases/{id}` [현재] (#930)

소유자와 편집 권한자가 바꾼다. 결정 이유는 `docs/backend/canvas.md` 18장.

| 항목 | 내용 |
|---|---|
| 요청 본문 | `{ "name": "2026 망 예산 검토" }`. 필수, 200자 이하. 앞뒤 공백을 지우고, 비면 `제목 없는 캔버스` |
| 요청 헤더 | `X-Client-Source`(선택). 규칙은 5.2와 같고 `set_name` 이벤트에 남는다 |
| 응답 `200` | 4.2와 같은 모양. 화면은 응답의 `name`을 쓴다 |
| 에러 | `name` 없음 · 200자 초과 `400 C001`, 보기 권한 `403 K002`, 권한 없음 `403 K001`, 없거나 삭제된 캔버스 `404 C002` |

- 바뀌면 이벤트 번호를 하나 쓰고 `set_name` 이벤트(`{ "type": "set_name", "from": "예전 이름", "to": "새 이름" }`)로 기록한다. `to`는 서버가 정리한 이름이다. 활동 로그에 "이름을 바꿈"으로 보이고, 권한자는 실시간 이벤트 메시지(5.5)로 받는다.
- 정리한 이름이 지금과 같으면 `200`으로 현재 상태를 돌려주고 이벤트와 마지막 수정자 · 시각을 남기지 않는다.
- `set_name`은 서버만 만든다. 이벤트 묶음(`POST /events`, 5.2)으로 보내면 알 수 없는 이벤트로 `400 C001`.

## 5. 캔버스 실시간 동시 편집 [현재] (#82, #83, #84)

여러 사람이 같은 캔버스를 동시에 고쳐도 변경이 사라지지 않고, 다른 사람의 변경과 커서가 바로 보이게 하는 규칙이다.
실시간 동시 편집과 커서 공유는 MVP에 포함한다(결정). backend와 화면의 서버 연동 계층에 함께 적용한다.

| 하는 일 | 경로 | 이유 |
|---|---|---|
| 편집 저장 | HTTP `POST /canvases/{id}/events` (5.2) | 트랜잭션·`requestId` 재전송·글 충돌(409)을 요청 하나에서 처리하고 응답으로 성공·실패를 바로 안다 |
| 다른 사람의 변경 받기 | WebSocket 구독 (5.5) | 커밋된 변경을 바로 받는다 |
| 커서·접속자 | WebSocket 보내기·구독 (5.6) | 저장하지 않는 짧은 메시지를 자주 주고받는다 |

### 5.1 ID

- 카드·연결 ID는 화면이 **UUID**로 만든다. 여러 사람이 동시에 만들어도 겹치지 않는다(데모의 `c{n}`, `l{n}` 순번은 쓰지 않는다).
- 캔버스 ID는 서버가 발급하는 숫자다.

### 5.2 이벤트 묶음 (`POST /api/v1/canvases/{id}/events`)

| 요청 필드 | 설명 |
|---|---|
| `requestId` | 묶음마다 화면이 만드는 UUID. 같은 묶음을 다시 보낼 때는 **같은 값** |
| `events` | 이벤트 목록 (종류는 프론트 명세). 작성자는 토큰의 사용자이며 요청 값을 쓰지 않는다 |

| 요청 헤더 | 설명 |
|---|---|
| `X-Client-Source` (선택, #561) | 묶음을 보낸 곳: `web`(브라우저) 또는 `stela`(telescope-cli 에이전트). 대소문자·앞뒤 공백은 맞추고, 다른 값은 `web`. 없으면 `User-Agent`가 `stela/`로 시작할 때 `stela`, 아니면 `web`. **표시용이고 권한에 쓰지 않는다.** 이벤트·요청 기록에 남고 활동 로그(`source`)와 실시간 메시지(`source`)에 실린다. 같은 `requestId`를 다시 보내면 처음 기록을 쓴다. 공유 변경(`PUT /api/v1/canvases/{id}/shares`)도 같은 헤더를 받아 `set_share` 이벤트에, 분기 변경(`PUT /api/v1/canvases/{id}/quarter`, 4.2)은 `set_quarter` 이벤트에, 이름 변경(`PATCH /api/v1/canvases/{id}`, 4.3)은 `set_name` 이벤트에 남긴다 |

| 응답 필드 | 설명 |
|---|---|
| `lastSeq` | 반영 후 마지막 이벤트 번호 |
| `firstChangedLayer` | 처음 바뀐 컨텍스트 층 |
| `textVersions` | 이번 묶음으로 바뀐 글의 새 버전. 키는 카드·연결 ID, 값은 `{ text?, memo? }` (5.3) |

- 한 묶음은 한 트랜잭션이다. 카드 상태 변경과 이벤트 로그를 같이 저장하고, 하나라도 실패하면 묶음 전체를 반영하지 않는다.
- 이벤트 번호(`seq`)는 캔버스 단위로 1씩 늘어난다. 같은 캔버스의 묶음은 순서대로 저장한다(캔버스 행 잠금).
- 같은 `requestId`가 다시 오면 저장하지 않고 처음 응답을 그대로 돌려준다(전송 실패 후 재전송 대비).
- 카드를 만드는 이벤트(`add_card` · `add_doc` · `add_dash` · `create_compare` · `add_memo`)는 선택 필드 `cardPlanRunId`(1 이상의 정수)를 받는다. 화면이 카드 구성 배치안(`GET /api/v1/card-plans/{id}`의 `id`)으로 놓은 카드에 싣는다. 정수가 아니거나 0 이하면 `400 C001`. 서버는 카드에 만든 곳 `createdSource`(이 묶음의 보낸 곳, 아래)와 함께 남기고, 열기 · 분석용 상태의 카드에 `createdSource`(`web` · `stela`) · `cardPlanRunId`(없으면 `null`)로 돌려준다. 이 기능 전에 만든 카드는 `web` · `null`이다. 실행 번호가 이 캔버스의 실행인지는 확인하지 않는다(표시용, #571)
- AI 요약 카드(#630, 7.9)는 `add_summary` `{ cardId, summaryRunId, text, x, y }`로 만들고, 다시 생성하면 `update_summary` `{ cardId, summaryRunId, text }`로 같은 카드가 새 실행을 가리키게 한다. `summaryRunId`는 1 이상의 정수(요약 실행 번호), `text`는 첫 주장(표시용 한 줄)이다. `text`는 앞뒤 공백을 뺀 뒤 비면 `400 C001`, 500자(코드 포인트)를 넘으면 **잘라서** 저장한다(전체 글은 7.9 결과에 있어 묶음의 근거 선까지 거절하지 않는다). 만든 곳 `createdSource`는 다른 카드와 같이 남고 다시 생성해도 바뀌지 않는다. 사용자가 글을 고치는 이벤트는 없고, 메모 카드 본문 경로(`text` 버전 · 작성자 제한)를 쓰지 않는다. 지운 카드를 가리키는 `update_summary`는 무시한다. 두 이벤트는 컨텍스트 층에 영향이 없다(`firstChangedLayer`에 넣지 않는다). 한쪽 끝이 요약 카드인 선(근거 선)에는 `set_link_memo`로 메모를 달 수 없다. 글이 있으면 `400 C001`, 빈 값(지우기)은 받는다. 자세한 결정은 `canvas.md` D32
- 애널리스트 Agent 카드(#657, 7.10)는 `add_analyst_view` `{ cardId, analystViewRunId, text, x, y }`로 만들고, 다시 생성하면 `update_analyst_view` `{ cardId, analystViewRunId, text }`로 같은 카드가 새 실행을 가리키게 한다. `analystViewRunId`는 1 이상의 정수(애널리스트 Agent 실행 번호), `text`는 결과의 `summary.title`(표시용 한 줄)이다. 글 길이 · 만든 곳 · 지운 카드 무시 · 컨텍스트 층 · 근거 선 메모 금지 규칙은 요약 카드와 같다. 자세한 결정은 `canvas.md` D33
- 도장(#763, 화면 #245)은 `add_stamp` `{ cardId, stamp, x, y }`로 찍는다. 카드 종류는 `stamp`이고, `stamp`는 `best` · `like` · `meh` · `important` · `review` · `attention` · `checked` · `fix` · `idea` · `thanks` 중 하나다(그 밖이면 `400 C001`). 찍은 사람은 토큰의 사용자(`createdBy`)이고, 색 · 캐릭터는 화면이 찍은 사람으로 정해 서버는 저장하지 않는다. 캔버스 열기 응답과 실시간 메시지에는 다른 카드처럼 실리지만, 반응 표시라 분석용 상태(4.1)와 목록 · 열기의 `cardCount`에는 넣지 않는다. 컨텍스트 층에 영향이 없다(`add_stamp`, 도장의 `remove_card` 모두 `firstChangedLayer`에 넣지 않는다). 활동 로그에도 남기지 않는다: `add_stamp`는 활동 로그 종류가 아니고, 도장의 `remove_card`는 저장 기록(`canvas_event.payload`)에만 `"stamp": true`를 붙여 활동 로그 조회에서 뺀다(#773, 실시간 메시지에는 붙이지 않는다). 도장에는 카드 메모(`set_card_memo`)를 붙이거나 선(`add_link`)을 이을 수 없다(`400 C001`). 옮기고 크기를 바꾸고 지우는 규칙은 5.3 도장 작성자
- 도장 크기(#886, 화면 #888)는 `resize_stamp` `{ cardId, size }`로 바꾼다. `size`는 도장 지름(캔버스 좌표 px)이고 36~216 사이의 정수다(밖이거나 정수가 아니거나 도장이 아닌 카드면 `400 C001`). 위치(`x` · `y`, 왼쪽 위)는 그대로 둔다. 열기 응답의 도장 카드에 `size`로 실리고, 크기를 바꾼 적 없는 도장에는 이 칸이 없다(화면이 기본 크기 72로 그린다). 지운 도장이면 무시한다. 컨텍스트 층에 영향이 없고 활동 로그에도 남지 않는다

### 5.3 같은 카드를 동시에 고칠 때

- 위치(`move_card`)와 글은 다른 필드라 서로 덮어쓰지 않는다. 한 사람이 카드를 옮기는 동안 다른 사람이 같은 카드의 메모를 고쳐도 둘 다 남는다.
- 위치는 나중에 저장된 값이 이긴다.
- 여러 사람이 고칠 수 있는 글은 세 가지이고, 글마다 버전을 따로 둔다. 바뀔 때마다 1씩 오른다.

  | 글 | 이벤트 | 버전 필드 (캔버스 열기 응답) |
  |---|---|---|
  | 메모 카드 본문 | `edit_memo` (`cardId`, `text`, `baseVersion`) | 카드의 `textVersion` |
  | 카드 메모 (메모 카드 외 모든 카드) | `set_card_memo` (`cardId`, `text`, `baseVersion`) | 카드의 `memoVersion` |
  | 선 메모 | `set_link_memo` (`linkId`, `text`, `baseVersion`) | 연결의 `memoVersion` (마지막으로 고친 사람 `memoBy`) |

- 세 이벤트는 고치기 시작한 시점의 버전을 `baseVersion`으로 보낸다. 현재 버전과 다르면 묶음 전체를 `409 K003`으로 거절하고,
  `data`에 현재 글 `{ targetId, field, text, version }`(`field`는 `text` 또는 `memo`)을 담는다.
  화면은 최신 글을 보여 주고 다시 고치게 하며, 나머지 이벤트는 새 `requestId`로 다시 보낸다.
- 새로 만든 메모 카드(`add_memo`)의 본문 버전은 1이다. 성공 응답의 `textVersions`로 새 버전을 알려 준다. 작성자는 토큰의 사용자다(화면이 보낸 `author`는 쓰지 않는다).
- 비교 카드와 시각화 카드는 `create_compare`(`cardId`, `sources`, `view?`, `x`, `y`)로 만든다. `view`는 `compare`(기본) 또는 `chart`다. 시각화를 비교 카드에 합친 뒤(#313, `docs/frontend/canvas-cards.md` D35) 화면은 `chart`를 보내지 않는다. `chart`는 예전 저장본 호환용으로만 받는다.
  둘 다 원본 표 카드 목록(`sources`)을 갖는다. 비교 카드를 지워도 시각화 카드는 남고, 원본 표를 지우면 두 카드의 `sources`에서 빠진다.
- 연결(`add_link`)은 `linkId`, `source`, `target`만 받는다. 관계 종류(`rel`)는 저장하지 않고 분석에서 판단한다. 예전 화면이 보낸 `rel`은 무시한다.
- 계정 대응(`confirm_mapping`)의 `accepted`는 `true`(확정)·`false`(거부)·`null`(취소)이다. 취소는 그 개념·회사의 대응 기록을 지운다. ✗ 거부를 없앤 뒤(#313, `docs/frontend/canvas-cards.md` D34) 화면은 `false`를 보내지 않고 예전 거부 기록을 쓰지 않는다. `false`는 예전 저장본 호환용으로만 받는다.
- #123에서 이름을 바꿨다(`add_prompt`·`edit_prompt`·`set_card_prompt`·`set_link_prompt` → `*_memo`, 카드 종류 `prompt` → `memo`). `add_chart`, `set_link`는 없앴고, 옛 이름은 `400 C001`로 거절한다.
- **메모 작성자 [현재] (#170)**: 메모는 단 사람만 고치고 지운다. 소유자도 예외가 없다. 어기면 묶음 전체를 `403 K004`로 거절한다(버전 비교보다 먼저 본다).
  - 메모 카드: 만든 사람(`createdBy`)만 `edit_memo`, `remove_card`.
  - 카드 메모·선 메모: 글이 있으면 단 사람(`memoBy`)만 `set_card_memo`·`set_link_memo`. 비어 있으면 누구나 쓰고, 쓴 사람이 `memoBy`가 된다. 지우면 `memoBy`도 비운다.
  - 남의 선 메모가 달린 연결은 `remove_link`로 끊지 못한다.
  - 남이 단 카드 메모나 닿는 선 메모가 있는 카드는 `remove_card`로 지우지 못한다(카드와 같이 사라지므로).
  - 작성자를 모르는 예전 카드 메모(`memoBy` 없음)는 아무도 고치지 못한다. 캔버스 열기 응답의 카드(메모 카드 외)에 `memoBy`를 담는다.
  - 예외는 전체 지우기 `clear_cards`(필드 없음) 하나다. 캔버스의 카드와 연결을 모두 지우고, 지울 카드가 없으면 기록하지 않는다.
- **도장 작성자 [현재] (#763)**: 도장은 찍은 사람(`createdBy`)만 `move_card`로 옮기고 `resize_stamp`로 크기를 바꾸고(#886) `remove_card`로 지운다. 소유자도 예외가 없고, 어기면 묶음 전체를 `403 K005`로 거절한다. 전체 지우기 `clear_cards`는 도장도 지운다.
- 결정 이유(버전 비교를 고른 이유, 다른 선택지)는 `docs/backend/canvas.md` D3.

### 5.4 다른 사람의 변경 받기와 복원

- 커밋된 변경만 다른 사람에게 보낸다. 트랜잭션이 커밋된 뒤에 보내므로(`@TransactionalEventListener(AFTER_COMMIT)`) 롤백된 묶음은 보내지 않는다.
- 받는 쪽은 `seq`가 이어지는지 확인하고, 빠진 번호가 있거나 재접속하면 캔버스 전체를 다시 조회한다(`GET /api/v1/canvases/{id}`의 `lastSeq` 기준).
- 캔버스를 열 때 일부 카드를 복원하지 못해도(가리키는 표·문서가 사라짐) `200`으로 나머지를 돌려주고 `warnings[]`에 이유를 담는다. 조회 실패(409)로 처리하지 않는다.
- 상태는 서버에 저장되므로 새로고침·재접속·서버 재시작 뒤에도 같은 상태로 열린다.

### 5.5 실시간 연결 (WebSocket + STOMP)

**연결**

| 항목 | 규칙 |
|---|---|
| 주소 | `wss://{호스트}/api/v1/ws` (Ingress의 `/api` 경로로 backend에 간다) |
| 프로토콜 | STOMP 1.2 over WebSocket. SockJS 대체 경로는 쓰지 않는다 |
| 인증 | STOMP `CONNECT` 프레임의 `Authorization: Bearer {accessToken}` 헤더. 토큰을 주소(쿼리)에 넣지 않는다. 강퇴된 회원은 `CONNECT` · `SUBSCRIBE` · `SEND`를 `ERROR`(`A009`)로, 다시 승인됐지만 강퇴 전에 받은 토큰은 `ERROR`(`A002`)로 거절한다(#516) |
| 하트비트 | 서버·화면 모두 10초. Ingress(nginx)의 기본 60초 무응답 끊김보다 짧게 둔다 |
| 끊김 | 화면이 자동으로 다시 연결하고, 다시 구독한 뒤 캔버스를 다시 조회한다 |

**구독과 보내기**

| 방향 | 목적지 | 내용 | 권한 |
|---|---|---|---|
| 구독 | `/topic/canvases/{id}/events` | 커밋된 이벤트 묶음 | 캔버스 권한자 |
| 구독 | `/topic/canvases/{id}/cursors` | 다른 사람의 커서 (5.6) | 캔버스 권한자 |
| 구독 | `/topic/canvases/{id}/viewports` | 다른 사람이 보고 있는 영역 (5.6, #636) | 캔버스 권한자 |
| 구독 | `/topic/canvases/{id}/presence` | 접속자 들어옴·나감 (5.6) | 캔버스 권한자 |
| 구독 | `/app/canvases/{id}/presence` | 지금 접속자 목록을 한 번만 받음 (5.6) | 캔버스 권한자 |
| 구독 | `/user/queue/canvases` | 나에게만 오는 알림: 권한 바뀜·회수, 캔버스 삭제 | 본인 |
| 보내기 | `/app/canvases/{id}/cursor` | 내 커서 위치 (5.6) | 캔버스 권한자 |
| 보내기 | `/app/canvases/{id}/viewport` | 내가 보고 있는 영역 (5.6, #636) | 캔버스 권한자 |

- 구독(`SUBSCRIBE`) 때마다 서버가 캔버스 권한을 확인한다. 권한이 없으면 STOMP `ERROR`(`K001`)로 거절한다.
  STOMP 규약상 `ERROR`를 보낸 연결은 닫히므로, 화면은 다시 연결해야 한다. 권한이 있는 캔버스만 구독하면 이 일은 생기지 않는다.
- 커서 · 보고 있는 영역 보내기는 그 캔버스를 (권한 확인을 거쳐) 구독 중인 연결에서만 받는다. 구독 기록이 없으면 `ERROR` 없이 버리고 연결은 유지한다.
- 편집 저장은 WebSocket으로 받지 않는다. 항상 HTTP(5.2)로 보낸다.

**이벤트 메시지** (`/topic/canvases/{id}/events`)

```json
{
  "firstSeq": 41,
  "lastSeq": 43,
  "requestId": "6f1c2a1e-6c1e-4d0f-9a43-7d3f8a0b9c21",
  "author": { "id": 2, "name": "박망", "dept": "네트워크센터" },
  "events": [ { "type": "move_card", "cardId": "0d9f…", "x": 140, "y": 96 } ],
  "textVersions": { "7a21…": { "memo": 4 } },
  "source": "web"
}
```

- `source`(#561): 묶음을 보낸 곳 `web` · `stela`(5.2, 표시용). 공유 변경(`set_share`)도 `PUT /shares`의 같은 헤더 규칙으로 정한다. 이 칸이 생기기 전 파드가 중계한 메시지(배포 중)에는 없으므로 비어 있으면 `web`으로 본다.

- 받는 쪽은 `firstSeq`가 자신이 가진 마지막 `seq` + 1인지 확인한다. 아니면 캔버스를 다시 조회한다.
- 보낸 사람도 같은 메시지를 받는다. 자기 `requestId`면 이미 화면에 반영했으므로 `seq`만 갱신한다.
- 처음 열 때 순서: 구독 → 캔버스 조회(`lastSeq`) → 구독으로 받은 메시지 중 `lastSeq`보다 큰 것만 적용. 조회와 구독 사이에 들어온 변경을 놓치지 않기 위해서다.

**권한 회수**

- 공유에서 빠지거나 캔버스가 삭제되면 서버가 그 순간부터 그 사람에게 해당 캔버스 메시지를 보내지 않고 `/user/queue/canvases`로 알린다
  (`{ "type": "revoked" | "deleted", "canvasId": 1 }`). 화면은 구독을 풀고 캔버스 홈으로 간다.
  메모리 브로커는 서버가 구독을 하나씩 끊는 방법을 주지 않아, 서버는 권한 기록에서 빼고 나가는 메시지를 거른다.
- 권한이 보기로 바뀌면 같은 경로로 알리고, 화면은 편집 도구를 숨긴다.

### 5.6 커서 공유와 접속자

- 커서는 **저장하지 않는다**. 이벤트 로그·`seq`·활동 로그에 남기지 않는다. 놓쳐도 다음 위치가 곧 오므로 다시 보내지 않는다.
- 화면은 캔버스 좌표로 보낸다(화면 확대·이동과 무관하게 같은 위치를 가리키도록). 많아야 초당 20번(50ms 간격)만 보낸다. 서버도 연결(STOMP 세션)·캔버스마다 50ms보다 짧은 간격으로 온 메시지는 버린다(`CanvasRealtimeRegistry`). 사람 단위가 아니라 한 사람이 창을 여러 개 열면 창마다 초당 20번까지 받는다.

```json
{ "x": 512.5, "y": 230.0 }
```

- 서버가 보내는 커서 메시지: `{ "user": { "id": 2, "name": "박망", "dept": "네트워크센터" }, "x": 512.5, "y": 230.0 }`. 보낸 사람도 받으므로 화면은 `user.id`가 자기면 무시한다.
  (보낸 사람만 빼려면 받는 사람마다 따로 보내야 해서 메시지가 늘어난다. `docs/backend/canvas.md` D18)
- **보고 있는 영역(#636)**: 협업자 화면 따라가기(Follow)에 쓴다. 저장하지 않는 것, 보낸 사람도 받는 것, 50ms 간격 제한은 커서와 같다(간격은 커서와 따로 센다). 화면은 캔버스 좌표의 보이는 사각형(왼쪽 위 + 크기)을 보내고, 받는 쪽은 자기 창 크기에 맞춰 같은 범위를 맞춘다. 네 값이 유한한 숫자이고 크기가 0보다 커야 하며(상한 `canvas.md` 17장), 아니면 버린다.

```json
{ "x": -120.5, "y": 40.0, "width": 1600.0, "height": 900.0 }
```

- 서버가 보내는 영역 메시지: `{ "user": { "id": 2, "name": "박망", "dept": "네트워크센터" }, "x": -120.5, "y": 40.0, "width": 1600.0, "height": 900.0 }`.
- 접속자: 구독하면 `{ "type": "join", "user": {…} }`, 연결이 끊기거나 구독을 풀면 `{ "type": "leave", "user": {…} }`를 보낸다. 지금 접속자 목록은 `/app/canvases/{id}/presence`를 구독하면 한 번 받는다(`{ "users": [{ "id": 1, "name": "이재무", "dept": "네트워크센터" }] }`). 이름·부서는 구독할 때 한 번 읽은 값이다(`canvas.md` 8장 N2).
- 한 사람이 창을 여러 개 열어도 접속자 목록에는 한 번만 나온다.

## 6. 전체 API와 담당 서비스 [현재]

화면은 backend만 부른다. backend가 인증·캔버스 권한·기준 시점을 확인한 뒤 필요한 곳을 대신 부른다.
DuckDB·ChromaDB는 backend가 직접 열지 않는다(`AGENTS.md` 3번).

아래 표의 API는 로그인·회원가입 말고는 모두 로그인이 필요하다. 실시간 연결 주소(`GET /api/v1/ws`)는 토큰 없이 열고 STOMP `CONNECT`에서 토큰을 검사한다. 이 밖에 로그인 없이 열리는 곳은 `GET /actuator/health`와 Swagger 화면(1장 "Swagger")이다. 필드는 "설명" 칸의 문서를 따른다(화면 명세는 `docs/frontend/api-spec.md`).

**auth 서비스**

| API | 하는 일 | 설명 |
|---|---|---|
| `POST /api/v1/auth/signup` | 회원가입 | 3.3 |
| `POST /api/v1/auth/login` | 로그인 | 3.2 |
| `GET /api/v1/users/me` | 내 정보 | 3.1 |
| `GET /api/v1/users` | 사용자 검색(초대할 때) | 3.2 |
| `GET /api/v1/users/members` | 회원 목록(관리자) | 3.6 |
| `POST /api/v1/users/{id}/approve` | 가입 승인(관리자) | 3.6 |

**canvas 서비스** (권한은 4장)

| API | 하는 일 | 설명 |
|---|---|---|
| `GET /api/v1/canvases` | 내 캔버스 목록. 항목마다 만든 곳 `createdSource`(`web` · `stela`, #570) | 화면 명세 3.1 |
| `POST /api/v1/canvases` | 만들기. 만든 곳은 편집 저장과 같은 규칙(`X-Client-Source` → `User-Agent`, 5.2)으로 정한다(#570) | 화면 명세 3.2 |
| `GET /api/v1/canvases/{id}` | 열기 | 5.4 |
| `PATCH /api/v1/canvases/{id}` | 이름 변경. 소유자 · 편집 (#930) | 4.3 |
| `PUT /api/v1/canvases/{id}/quarter` | 기준 시점(분기) 변경. 소유자만 (#616) | 4.2 |
| `DELETE /api/v1/canvases/{id}` | 삭제 | 화면 명세 3.3 |
| `POST /api/v1/canvases/{id}/events` | 편집 저장 | 5.2 |
| `GET /api/v1/canvases/{id}/activities` | 활동 로그. 항목마다 보낸 곳 `source`(`web` · `stela`, #561). 도장 조작은 남기지 않는다(#773) | 화면 명세 3.7 |
| `GET /api/v1/canvases/{id}/shares` | 공유 명단 | 4장 |
| `PUT /api/v1/canvases/{id}/shares` | 공유 명단 변경 | 4장 |
| `GET /api/v1/ws` | 실시간 연결(WebSocket) | 5.5, 5.6 |

**research 서비스**

| API | 하는 일 | 설명 |
|---|---|---|
| `GET /api/v1/filings/search` | 공시 표 검색 | 6.1 |
| `GET` · `PUT /api/v1/admin/ai-settings` | 관리자 AI 설정 조회·저장(관리자, #986) | 6.2 |
| `POST /api/v1/admin/ai-settings/disable` · `/test` · `GET /history` | AI 설정 끄기·연결 확인·이력(관리자) | 6.2 |
| `GET /api/v1/filings/tables/{tableId}` | 공시 표 하나 | 6.1 |
| `GET /api/v1/filings/tables` | 주석 번호로 주석 표 찾기 | 6.1 |
| `GET /api/v1/filings/document-tables/{tableId}` | 원문 표 하나 | [filing.md](filing.md) |
| `GET /api/v1/dashboard` | 재무 지표 | 6.1 |
| `GET /api/v1/companies` | 켜진 대상 회사 목록(#899) | 6.0 |
| `GET /api/v1/companies?all=true`, `POST /api/v1/companies`, `PATCH /api/v1/companies/{corpCode}` | 대상 회사 관리(관리자, #902) | 6.0 |
| `GET /api/v1/companies/industries` | 고를 수 있는 업종 목록(#917) | 6.0 |
| `GET`·`POST /api/v1/companies/{corpCode}/ir-links`, `PATCH`·`DELETE /api/v1/companies/{corpCode}/ir-links/{fiscalPeriod}` | 회사 분기 IR 링크 관리(관리자, #914) | 6.0 |
| `GET /api/v1/financials/metrics` | 계정별·분기별 재무 수치(공개 조회, #540) | 6.1 |
| `GET /api/v1/financials/metrics/keys` | 쓸 수 있는 계정 키 목록(#540) | 6.1 |
| `GET /api/v1/documents/search` | 공용 문서(IR·공시 원문) 내용 검색(#539) | 6.1 |
| `POST /api/v1/dashboard/charts` | 회사 재무 차트(ChartSpec v1) | 6.1, [filing.md](filing.md) |
| `GET /api/v1/documents` | 공시·IR 목록과 검색 | 7.3 |
| `GET /api/v1/documents/{id}` | 문서 하나 | 7.3 |
| `GET /api/v1/news/live` | 네이버 뉴스 실시간 검색(저장 안 함) | 7.3 |
| `POST /api/v1/news/live/pins` | 고른 기사를 다음 적재에 넣기 | 7.3 |
| `POST /api/v1/news/live/thumbnails` | 실시간 검색 결과 썸네일을 원문 페이지에서 찾기 | 7.3 |
| `GET /api/v1/documents/{id}/units` | 원문 목록 | [filing.md](filing.md) |
| `GET /api/v1/documents/{id}/units/{unitId}` | 원문 본문 | [filing.md](filing.md) |
| `POST /api/v1/documents/uploads` | 파일 올리기 | 7.3 |
| `GET /api/v1/analyses` | 분석 목록 | 7.5 |
| `POST /api/v1/analyses` | 분석 시작 | 7.5 |
| `GET /api/v1/analyses/{id}` | 분석 결과 | 7.5 |
| `POST /api/v1/analyses/{id}/questions` | 질문 생성 시작 | 7.6 |
| `POST /api/v1/analyses/{id}/evaluations` | 예측 평가 시작 | 7.8 |
| `POST /api/v1/card-plans` | 프롬프트 카드 구성 시작 | 7.7 |
| `GET /api/v1/card-plans` | 카드 구성 목록 | 7.7 |
| `GET /api/v1/card-plans/{id}` | 카드 구성 결과(배치안) | 7.7 |
| `POST /api/v1/summaries` | 요약 시작 | 7.9 |
| `GET /api/v1/summaries` | 요약 목록 | 7.9 |
| `GET /api/v1/summaries/{id}` | 요약 결과와 근거 카드 스냅샷 | 7.9 |
| `POST /api/v1/analyst-views` | 애널리스트 Agent 시작 | 7.10 |
| `GET /api/v1/analyst-views` | 애널리스트 Agent 목록 | 7.10 |
| `GET /api/v1/analyst-views/{id}` | 애널리스트 Agent 결과와 근거 카드 스냅샷 | 7.10 |
| `GET /api/v1/analyst-insights` | 둘러보기 연간 애널리스트 Agent 결과(회사·연도) | 7.11 |
| `POST /api/v1/analyst-insights/runs` | 연간 애널리스트 Agent 만들기(관리자) | 7.11 |
| `POST /api/v1/analyst-insights/{id}/to-canvas` | 연간 결과를 캔버스 애널리스트 Agent 실행으로 옮기기 | 7.11 |
| `GET /api/v1/jobs/{id}` | 작업 상태 | 7.2 |
| `POST /api/v1/data-sync-runs` | 데이터 적재 시작(관리자) | 7.4 |
| `GET /api/v1/data-sync-runs` | 데이터 적재 이력(관리자) | 7.4 |

**서비스끼리 부르는 내부 API** (화면은 부르지 않는다)

| API | 부르는 곳 → 받는 곳 | 설명 |
|---|---|---|
| `GET /internal/v1/users/summaries` | canvas → auth | 사용자 이름·부서 |
| `GET /internal/v1/canvases/{canvasId}/access` | research → canvas | 4.1 |
| `GET /internal/v1/canvases/{canvasId}/snapshot` | research → canvas | 4.1 |
| `/internal/v1/filings/*`, `/financials/*`, `/documents/*`, `/viz/chart` | research → retrieval | 6.1, [filing.md](filing.md) |
| `/internal/v1/jobs/*` | research → agent, ingestion-worker | [ai-contract.md](ai-contract.md) 2.4 |
| `GET /internal/v1/data-sync-runs/active` | CD → research | 진행 중인 데이터 적재(#871). 7.4 |

공시·문서 같은 공용 자료는 로그인한 사용자 모두 조회한다. 사용자가 올린 문서와 분석 결과는 그 캔버스의 권한을 먼저 확인한다.

### 6.0 대상 회사 [현재] (#899)

`GET /api/v1/companies` — 켜진 대상 회사 목록(회사 표 순서). 로그인한 사용자 모두. 화면의 회사 선택·표시에 쓴다. 설계와 결정은 `docs/backend/company-master.md`.

```json
{ "data": [
  { "shortName": "SKT", "name": "SK텔레콤", "stockCode": "017670", "listed": true, "industry": "TELECOM", "industryName": "통신" },
  { "shortName": "KT", "name": "KT", "stockCode": "030200", "listed": true, "industry": "TELECOM", "industryName": "통신" },
  { "shortName": "LGU+", "name": "LG유플러스", "stockCode": "032640", "listed": true, "industry": "TELECOM", "industryName": "통신" },
  { "shortName": "SKB", "name": "SK브로드밴드", "stockCode": null, "listed": false, "industry": "TELECOM", "industryName": "통신" }
], "error": null }
```

- `shortName`은 문서·분석·뉴스의 `company` 값과 같다. `listed`는 종목코드가 있는지다. 애널리스트 Agent·대시보드·요약 차트처럼 상장사만 쓰는 기능은 `listed: true`인 회사만 받는다.
- DART 고유번호·검색 별칭은 화면이 쓰지 않아 넣지 않는다. 끈 회사는 목록에 없다.
- `industry`·`industryName`(#917): 업종 코드와 이름. 관리자가 아래 업종 목록에서 고른다.

`GET /api/v1/companies/industries` — 고를 수 있는 업종 목록(#917). 로그인한 사용자 모두. 관리자 화면의 업종 선택 상자가 쓴다(#932). 지금은 통신 하나다. 업종을 늘릴 때는 backend `Industry` 목록에 더한다(`company-master.md` 11.5).

```json
{ "data": [ { "code": "TELECOM", "name": "통신" } ], "error": null }
```

**관리자 추가·수정·끄기** (#902). 모두 `ADMIN`만(아니면 `403 A004`). 바꾸면 다음 호출부터 바로 쓰이고, 적재는 다음 실행부터 따른다.

| API | 요청 | 응답 |
|---|---|---|
| `GET /api/v1/companies?all=true` | — | 꺼진 회사 포함 목록. 한 곳: `{ corpCode, shortName, name, stockCode, listed, aliases, newsQueries, industry, industryName, enabled, displayOrder, updatedAt, updatedBy }` |
| `POST /api/v1/companies` | `{ corpCode, shortName, name, stockCode?, aliases?, newsQueries?, industry? }`. `industry`가 없으면 `TELECOM` | `201 { company: (위 한 곳), notice }`. 켠 상태로 목록 맨 뒤에 둔다 |
| `PATCH /api/v1/companies/{corpCode}` | `{ name?, stockCode?, aliases?, newsQueries?, enabled?, displayOrder?, industry? }`. 비운 칸은 바꾸지 않는다. `stockCode: ""`면 비상장으로 | `200` 한 곳 |

- 규칙: `corpCode`는 숫자 8자리, `shortName`은 공백·쉼표 없이 1~20자, `name`은 1~100자, `stockCode`는 비우거나 숫자 6자리, `aliases`·`newsQueries`는 각 20개·항목 50자까지(빈 값·중복은 뺌, 별칭은 소문자로). `industry`는 업종 목록의 `code`(대소문자 그대로, 앞뒤 공백은 지움). 틀리면 `400 C001`(`필드명: 사유`).
- 고유번호·짧은 이름(대소문자 무시)이 이미 있거나, 별칭·짧은 이름이 다른 회사(꺼진 회사 포함)의 짧은 이름·별칭과 겹치면 `409 C004`. 겹치면 검색어가 두 회사로 갈리기 때문이다.
- 고유번호·짧은 이름은 바꿀 수 없고, 지우기는 없다(끄기만). 없는 회사를 고치면 `404 C002`.
- `notice`: "회사를 추가하면 데이터 적재 시간이 늘고 CPU를 더 씁니다. 적재 시간이 실행 상한(4시간) 안에 끝나는지, CPU 여유가 있는지 확인한 뒤 추가하세요. 다음 예약 적재(03:00)부터 들어갑니다."(`company-master.md` 2장)

**회사 분기 IR 링크** (#914). 모두 `ADMIN`만(아니면 `403 A004`). 관리자가 회사·분기마다 IR PDF 링크와 발표일을 넣으면 다음 적재 요청의 `companies[].irLinks`로 가서 링크 수집기(#915)가 받는다(`ai-contract.md` 2.13). 입력 화면은 #916.

| API | 요청 | 응답 |
|---|---|---|
| `GET /api/v1/companies/{corpCode}/ir-links` | — | 분기 순서 목록. 한 개: `{ fiscalPeriod, url, publishedDate, updatedAt, updatedBy, lastStatus, lastReason, lastTriedAt }` |
| `POST /api/v1/companies/{corpCode}/ir-links` | `{ fiscalPeriod, url, publishedDate }` 모두 필수 | `201` 한 개 |
| `PATCH /api/v1/companies/{corpCode}/ir-links/{fiscalPeriod}` | `{ url?, publishedDate? }`. 비운 칸은 바꾸지 않는다. 분기는 못 바꾼다 | `200` 한 개 |
| `DELETE /api/v1/companies/{corpCode}/ir-links/{fiscalPeriod}` | — | `200`. 이미 받은 자료와 판의 문서는 남는다 |

- 규칙: `fiscalPeriod`는 `YYYYQn`(소문자 `q`도 받아 대문자로 저장), `url`은 호스트가 있는 `http`·`https` 주소 2,048자 이하, `publishedDate`는 `yyyy-MM-dd`(기준 시점 필터에 쓰여 필수). 틀리면 `400 C001`. PDF인지는 수집기가 받은 내용으로 확인한다.
- 같은 회사·분기의 링크가 이미 있으면 `409 C004`. 없는 회사·링크는 `404 C002`.
- 마지막 수집 결과(#945): 적재가 끝나면 수집기 결과로 링크마다 고친다. 화면(#916)은 실패면 "다시 넣어 주세요"를 보인다.
  - `lastStatus`: `OK`·`FAILED`. 지금 주소로 아직 받아 보지 않았으면 `null`이다. 주소를 고치면 `null`로 돌아간다.
  - `lastReason`: 수집기 이유 원문. `not_pdf`(받은 내용이 PDF가 아님: 첫 화면·로그인·오류 페이지), `download:<예외>`(받기 실패: 404·시간 초과 등), `bad_*`(형식 오류, research 검사를 통과했다면 보통 없음)
  - `lastTriedAt`: 결과를 반영한 시각
  - 실패한 링크는 다음 예약 적재(03:00)가 다시 받는다.

### 6.1 공시·재무 조회 [현재] (#266)

공용 공시 자료는 JWT 인증된 `USER`·`ADMIN`이 조회한다. 캔버스 권한 검사가 필요한 분석·추천 API와는 별도다.

| 경로 | 요청 | `ApiResponse.data` |
|---|---|---|
| `GET /api/v1/filings/tables/{tableId}` | `{접수번호 14자리}:D{6자리}`(표준 표) 또는 `{접수번호 14자리}:U{6자리}`(회사가 만든 주석 표, #412) | 화면 명세 4.2의 표 객체 |
| `GET /api/v1/filings/tables` | `rceptNo`: 접수번호 14자리, `noteNo`: 주석 번호(`12`, `15-1`), `basis`: `연결` 또는 `별도` | 주석 표 목록 `[{ tableId, title, noteNo, basis }]`. 없으면 빈 목록 |
| `GET /api/v1/filings/search` | `q`: 공백만 허용하지 않는 1~200자 검색어 | 화면 명세 4.1의 검색 결과 배열(최대 20개) |
| `GET /api/v1/documents/search` (#539) | `q`: 1~200자 질문 문장(필수), `limit`: 1~50(기본 8), `corpCode`: 회사(선택) | `{ asOfDate, hits: [{ documentId, documentVersionId, documentKey, company, docType, period, publishedDate, unitId, page, section, tableIds, text, score }], missingDocuments }` |
| `GET /api/v1/dashboard` | `companies`, `metrics`: 쉼표 목록(각 500·1,000자 이내), `from`, `to`: `yyyy` 또는 `yyyyQ1`~`yyyyQ4` | `{ values, missing, dataset }` |
| `GET /api/v1/financials/metrics` (#540) | `companies`, `metrics`: **필수** 쉼표 목록(규칙은 대시보드와 같음), `from`, `to`: 선택 | `{ values, missing, dataset }`(대시보드와 같음, `dataset.dataVersionId` 포함) |
| `GET /api/v1/financials/metrics/keys` (#540) | 없음 | `[{ id, name, kind, quarterly, separateFor }]` |
| `POST /api/v1/dashboard/charts` (#452) | 본문 `{ kind, company?, period?, basis?, unit?, analysisId? }`. `kind`는 retrieval 프리셋 10종(`yoy_heat` 포함, #683), 그 밖이면 `400 C001`. `company`는 `peer_opm` 말고는 필수(빠지면 `400 C001`). 회사는 회사 표의 상장사만 받는다(#922): 둘러보기는 켜진 상장사, `analysisId`가 있으면 꺼진 상장사도 받는다(지난 판). 목록 밖이면 다른 조회보다 먼저 `400 C001`. 회사 표에 있지만 그 판에 아직 적재되지 않은 회사는 retrieval이 거절해 `F002`. 기준 시점은 받지 않고, `analysisId`를 주면 그 분석의 판·기준 시점으로 그린다(#482) | ChartSpec v1(camelCase, 화면 명세 4.5) |

- 회사 생략 시 SKT·KT·LGU+ 3사를 명시해 전달한다(#305). SK브로드밴드는 `companies=SK브로드밴드` 또는 `00243988`로 요청한다. `LGU+`의 `+`는 URL에서 `%2B`로 인코딩한다.
- 필터 목록의 앞뒤 공백·중복은 정리한다. 빈 항목·역전된 기간은 `400 C001`이다. 회사·지표의 유효성은 retrieval이 확인하며 `INVALID_QUERY`를 `400 C001`로 변환한다. 지표·기간 생략 시 retrieval 기본 범위를 쓴다.
- 표·지표의 `dataset.version`(적재기 버전)과 `dataset.dataVersionId`(파일 판 번호)를 구분한다. 검색은 내부 응답의 `data` 목록만 꺼내 한 번 감싼다.
- 원본 숫자·단위·부호·`null` 셀·행 번호와 선택 필드 `rowKey`·`negated`를 보존한다. `negated`에 따른 표시 변경은 화면의 책임이다.
- 없는 표는 `404 C002`, 정정된 표는 `410 F001`이며 `data: { tableId, supersededBy }`를 준다. 대체표가 없어도 `supersededBy: null`을 유지한다. 활성 판 없음·조회 장애는 빈 성공 응답 대신 `503 F002`다. 내부 인증 실패나 잘못 보낸 판 계약은 `500 C999`다.
- 주석 번호로 찾을 때(#418) 한 번호에 표가 둘 이상일 수 있어 목록으로 준다. 한 공시에 연결·별도 주석이 같은 번호로 있어 `basis`가 필요하다. 글만 있는 주석은 표가 없어 빈 목록이다. retrieval에 이 조회가 없는 동안(#305 배포 전)은 `503 F002`다.

- **공개 수치 조회 (#540)**: 사용자 토큰으로 회사·계정·기간을 골라 부르는 클라이언트(터미널 도구 등)용이다. 대시보드 조회(`DashboardService`)를 그대로 써서 활성 판을 서버가 정하고 retrieval 응답을 그대로 전달한다. 대시보드와 달리 `companies`·`metrics`를 생략할 수 없다(빠지면 `400 C001`). 기준 시점은 두지 않고 판 전체를 쓴다(화면용 공용 조회와 같음).
- **계정 키 목록 (#540)**: 키 사전은 retrieval(`stores/duckdb/metrics.py`의 `METRICS`)에만 있어 그대로 전달한다. `kind`는 `flow`(기간 값)·`stock`(잔액)·`member`(차원 값)·`none`(XBRL에 없어 값이 오지 않음), `quarterly`는 분기 값도 오는지, `separateFor`는 별도 기준 값도 오는 회사다. 판과 상관없다. retrieval에 이 경로가 생기기 전이나 모양이 틀리면 `503 F002`, 내부 인증 실패는 다른 조회와 같이 `500 C999`다.

- **문서 내용 검색 (#539)**: 활성 판의 공용 문서(공시·IR) 중 오늘까지 발행된 것에서만 찾는다. 사용자가 올린 문서는 넣지 않는다. 허용 문서가 없으면 빈 결과이고 전체 문서로 되돌리지 않는다. 활성 판이 없거나 그 판에 문서 임베딩(`embed`)이 없으면 `503 F002`. 조각의 `documentId`·`unitId`로 `GET /documents/{id}/units/{unitId}`, `tableIds`로 `GET /filings/document-tables/{tableId}`를 열 수 있다. `missingDocuments`는 허용됐지만 검색 저장소에 조각이 없는 문서 수다. 조각의 `text`는 검색 당시 내용 버전의 본문이다. 원문 조회(`/documents/{id}/units/{unitId}`)는 문서 번호로 지금 최신 버전을 읽으므로, 검색 뒤 같은 문서의 새 버전이 등록되면 검색 당시와 다른 본문이 열릴 수 있다(버전을 지정하는 원문 조회는 아직 없음, 알려진 한계). retrieval에 검색 경로가 생기기 전에는 `503 F002`다.

요청·오류 매핑, 실행 설정과 후속 작업은 [공시·재무 조회](filing.md)를 따른다.
공시·IR 원문과 원문 주석 표 조회(#436)의 형식도 같은 문서에 있다.

### 6.2 관리자 AI 설정 [현재] (#986)

LLM 제공자·모델·API 키를 관리자가 바꾼다. 모두 **관리자만**(`403 A004`). 설계는 `docs/backend/admin-ai-settings.md`. API 키는 쓰기 전용이라 어떤 응답에도 원문이 없다.

`GET /api/v1/admin/ai-settings` — 지금 설정

```json
{ "data": {
  "source": "admin", "version": 12, "provider": "anthropic", "defaultModel": "claude-sonnet-5-5",
  "models": { "report": "claude-opus-5-5" },
  "apiKey": { "last4": "9999", "registeredBy": 1, "registeredAt": "2026-12-16T10:00:00" },
  "updatedBy": 1, "updatedAt": "2026-12-16T10:00:00", "keyRegistrationAvailable": true
}, "error": null }
```

- `source`: `admin`(관리자 설정이 켜져 있음) · `env`(꺼져 있어 각 서버 env로 돈다. 이때 나머지 칸은 `null`·빈 값).
- `keyRegistrationAvailable`: `false`면 KMS 설정이 없어 키를 등록할 수 없다(화면은 저장 단추를 막고 이유를 보여 준다).

`PUT /api/v1/admin/ai-settings` — 새 설정 버전 저장

```json
{ "provider": "anthropic", "defaultModel": "claude-sonnet-5-5", "models": { "report": "claude-opus-5-5" },
  "apiKey": "sk-ant-...", "password": "..." }
```

- `models`의 키: `prediction`(질문 생성)·`analysis`(검토)·`summary`(요약)·`card_plan`(카드 구성)·`report`(보고서)·`analyst`(애널리스트)·`ingest`(VLM·공시 요약). 빈 값이나 없는 기능은 기본 모델을 따른다.
- `apiKey`는 바꿀 때만 넣는다(20자 이상, 짧으면 `400 C001`). 처음 켤 때와 제공자를 바꿀 때는 꼭 넣는다(`400 S003`). 새 키를 넣으면 이전 키는 폐기되어, 이전 설정으로 진행 중이던 작업은 실패할 수 있다.
- `password`는 키를 넣거나 제공자를 바꿀 때 꼭 넣는다. 틀리면 `403 S001`. 로그인과 같은 잠금을 쓰므로 여러 번 틀리면 `429 A006`.
- 모델만 바꿀 때는 `apiKey`·`password` 없이 보낸다.
- 응답은 `GET`과 같다. KMS 설정이 없으면 `503 S002`, auth에 닿지 못하면 `503 S004`. 화면이 읽은 뒤 다른 관리자가 먼저 바꾸거나 껐으면 `409 S005`(다시 불러와 저장). 잠금(`429 A006`)은 `Retry-After`에 남은 초를 준다.

`POST /api/v1/admin/ai-settings/disable` — 끄기 `{ "password": "..." }`. 키를 폐기하고 env로 돈다. 응답은 `GET`과 같다(`source: env`).

`POST /api/v1/admin/ai-settings/test` — 저장 전 연결 확인 `{ "provider", "model", "apiKey" }` → `{ "ok": true, "message": null }`

- `apiKey`를 비우면 지금 저장된 키(같은 제공자)로 시험한다. 저장된 키가 없으면 `400 S003`. ai에 닿지 못하면 `503 S004`.
- 실패면 `ok: false`와 공급자 오류 사유(`message`)를 준다. 저장하지 않는다.

`GET /api/v1/admin/ai-settings/history` — 설정 버전 이력(최근 100개). 항목: `version`, `enabled`, `provider`, `defaultModel`, `models`, `keyLast4`, `createdBy`, `createdAt`.

## 7. 작업

> 상세 규칙은 `docs/backend/job.md`.

### 7.1 작업 시작 응답 [제안]

오래 걸리는 작업을 시작하는 API(사내 자료 업로드, 초안, 질문)는 `202`와 함께 `data.jobId`(backend가 발급한 `Job.id`)와 대상 ID(`documentIds`, `draftId`, `questionSetId`)를 돌려준다.
ai 서비스가 발급한 ID(`externalJobId`)는 화면에 노출하지 않는다. 결과는 작업 상태에 담지 않고, `SUCCEEDED`가 되면 대상 조회 API로 가져온다.

### 7.2 `GET /api/v1/jobs/{id}` [현재]

| 응답 `data` | 설명 | 타입 |
|---|---|---|
| `id` | 작업 ID | number |
| `jobType` | `DOCUMENT_PREPARATION` / `ANALYSIS` / `PREDICTION` / `CARD_PLAN` / `EVALUATION` / `DATA_SYNC` | string |
| `status` | `QUEUED` / `RUNNING` / `SUCCEEDED` / `FAILED` | string |
| `startedAt` | 시작 시각. 시작 전이면 `null` | string \| null |
| `finishedAt` | 종료 시각. 끝나지 않았으면 `null` | string \| null |
| `errorMessage` | 실패 사유. `FAILED`가 아니면 `null` | string \| null |

```json
{
  "data": { "id": 42, "jobType": "ANALYSIS", "status": "RUNNING", "startedAt": "2026-11-25T09:30:00", "finishedAt": null, "errorMessage": null },
  "error": null
}
```

| HTTP | 코드 | 상황 |
|---|---|---|
| 400 | `C001` | `id`가 숫자가 아님 |
| 403 | `K001` | 업로드·분석·질문 생성 작업인데 그 캔버스를 볼 권한이 없음 |
| 403 | `A004` | 재무 데이터 적재 작업인데 관리자가 아님, 또는 조회 규칙이 없는 작업 종류 |
| 404 | `C002` | 없는 작업 |

- ai 호출이 일시적으로 실패해도 에러를 내지 않고 마지막 저장 상태를 돌려준다(`job.md` 3.3).
- 로그인이 필요하다(없거나 틀린 토큰은 `401`, 1.1). 작업의 대상 기준으로 볼 수 있는 사람만 본다(#151): 업로드·분석·질문 생성은 그 캔버스를 볼 수 있는 사람(공용 문서의 자료 준비는 로그인한 사람 모두), 재무 데이터 적재는 관리자. 권한을 먼저 확인하므로 권한 없는 조회는 ai를 부르지 않는다. 결정은 `job.md` 4.3.

### 7.3 사용자 문서 업로드 [결정] (#111)

설계와 결정 이유는 `docs/backend/document.md`.

`POST /api/v1/documents/uploads` (`multipart/form-data`)

| 필드 | 필수 | 설명 |
|---|---|---|
| `file` | ○ | 파일 **하나**. 여러 파일은 화면이 파일마다 요청한다 |
| `canvasId` | ○ | 문서가 속할 캔버스. 편집 권한(소유자·편집)이 있어야 한다 |
| `company` | ○ | 사용자가 고른 회사. 켜진 대상 회사(회사 표, 6.0, 지금 `SKT`, `KT`, `LGU+`, `SKB`) 중 하나. 대소문자는 무시하고 목록 표기로 저장 |
| `publishedDate` | | 발행일 `yyyy-MM-dd`. 없으면 올린 날. 예측·평가의 기준 시점 필터에 쓰인다 |

| 응답 | 상황 |
|---|---|
| `202` + `{ jobId, documentIds: [id] }` | 접수. ai 시작이 실패해도 `202`이고, 작업이 `FAILED`가 된다 |
| `400` `C001` | 필수 값 누락(`file`, `canvasId`, `company`) |
| `400` `D001` + `data.reason: FORMAT_MISMATCH` | 허용하지 않는 형식, 확장자 없음, 빈 파일 (문구에 허용 목록) |
| `400` `D001` + `data.reason: COMPANY_MISMATCH` | 대상 회사 목록에 없는 회사 (문구에 고를 수 있는 회사) |
| `401` `A002` | 로그인 안 됨 |
| `403` `K001` / `K002` | 캔버스 권한 없음 / 보기 권한 |
| `404` `C002` | 캔버스 없음(삭제 포함) |
| `413` `C001` | 50MB 초과 ("파일이 너무 큽니다 (최대 50MB).") |

- 허용 형식(임시): `pdf, xlsx, xlsm, csv, pptx, html, htm, xml, txt, md, json`. 업로드 정책이 정해지면 바꾼다(루트 `AGENTS.md` 7장).
- `GET /jobs/{jobId}`가 `SUCCEEDED`가 되면 `GET /api/v1/documents/{id}`로 카드 데이터(`Doc`)를 받는다. 업로드 문서는 그 캔버스 권한자(소유자·편집·보기)만 조회한다.
  `kind`는 `internal`, `publisher`는 `사내 업로드`, `url`은 빈 값, `uploaded`는 `true`. 준비 전에는 `summary`가 비어 있고 `figures`·`tags`는 빈 목록이다. 준비가 끝나면 자료 준비 결과의 `summaryVersion`(요약이 있을 때만, #786)이 담기고, 요약이 없으면 `null`이다.

#### 공시·IR 목록과 검색 [현재] (#366)

`GET /api/v1/documents`는 적재된 공시·IR 문서를 발행일 최신순으로 돌려준다. 결정 이유는 `docs/backend/document.md` 9장.

| 쿼리 | 설명 |
|---|---|
| `kind` | `dart`(공시 원문), `ir`, `prelim`(잠정실적), `ar`, `news`. 쉼표로 여러 개. 없으면 전체. `ar`는 아직 적재하지 않아 결과가 없다. `news`는 아래 "뉴스" |
| `company` | `SKT`, `SKB`, `KT`, `LGU+`. 없으면 전체 |
| `q` | 검색어. 회사 이름이 있으면 그 회사만 찾고, 나머지 낱말은 제목에 하나라도 있어야 한다. 맞은 낱말이 많은 순이 먼저다 |

```json
{ "data": [ { "doc": { "id": 41, "kind": "ir", "company": "SKT", "title": "SK텔레콤 2026년 1분기 실적발표", "publisher": "회사 IR",
  "date": "2026-05-08", "summary": null, "summaryVersion": null, "figures": [], "tags": [], "url": "", "uploaded": false,
  "documentKey": "ir:00126380:2026Q1" }, "why": "회사 SKT · 제목: 1분기" } ], "error": null }
```

- `summary`는 공시 원문(`dart`)에 적재가 만든 전체 요약이 있으면 가장 최근 것이고(줄바꿈으로 문장 구분), 없으면 `null`이다. 단건 조회도 같다.
- `summaryVersion`은 그 요약을 만든 버전 `프롬프트 버전:모델`(예: `dart-summary-1:gpt-6.1-terra`)이다. 요약이 없으면 `null`이다. 화면은 이 값이 있으면 외부 LLM이 만든 AI 요약으로 표시한다(#782). 단건 조회도 같다.
- `documentKey`는 문서의 고유 키다(#399): 공시 원문 `dart:접수번호`, 잠정실적 `prelim:접수번호`, IR `ir:고유번호:2026Q1`. 단건 조회(`GET /documents/{id}`)도 같고, 사용자가 올린 문서는 `null`이다.
- `url`은 공시 원문과 잠정실적만 DART 원문 주소가 있다. IR은 빈 값이다.
- 사용자가 올린 문서는 나오지 않는다. `kind=internal`이나 모르는 종류는 `400 C001`이다.
- 적재된 문서가 없으면 `200`과 빈 목록이다. 문서 내용(본문)은 검색하지 않는다.

#### 뉴스 목록과 기사 열기 [현재] (#611)

뉴스는 PostgreSQL 문서 목록에 없고 활성 판 DuckDB(`news` 스키마)에만 있어, research가 retrieval 화면용 뉴스 조회(`docs/ai/api-spec.md` 3.9)를 부른다. 결정 이유는 `docs/backend/document.md` 11장.

- **목록** `GET /api/v1/documents?kind=news`(종류가 없거나 `news`가 섞인 요청 포함): 활성 판 전체(기준 시점 없음)에서 발행 최신순으로 최대 50건. 검색어의 회사 이름은 회사 조건이 되고, 남은 낱말은 **모두** 제목·요약·본문 중 한 곳에 있어야 한다(글자 그대로). `company`는 `SKT`·`SKB`·`KT`·`LGU+`, 다른 값이면 빈 목록. 종류를 섞으면 공용 문서 다음에 뉴스를 붙인다. 판이 없거나 판에 뉴스가 없으면 뉴스는 빈 목록. 검색어가 200자를 넘거나 낱말이 10개를 넘으면 `400 C001`, retrieval 장애는 `503 F002`.
- **기사 열기** `GET /api/v1/documents/news:{articleId}`(화면은 `news%3A…`로 인코딩): 그 기사의 `Doc`. 옛 ID(별칭)로 찾으면 새 ID로 준다. 응답에 `pending`(불리언)이 있다. **판에 없지만 고른 기사(사용자·stella가 골라 저장했고 새벽 적재 전인 기사)면 고른 원본으로 열고 `pending: true`**다(#760). 이때 `img`는 고를 때 받은 원문 페이지의 썸네일(`og:image` → `twitter:image` → JSON-LD `image` 순, 적재와 같은 값)이고 원문 페이지를 못 받았거나 이미지가 없으면 `null`이다(#778). 회사는 고를 때의 회사 짧은 이름이다. 새벽 적재 뒤에는 판에서 열려 `pending: false`다(기사 ID 같음). 판에도 고른 기사에도 없는 기사 · 모양이 틀린 ID는 `404 C002`. 수집 서버를 쓸 수 없어 고른 기사를 확인하지 못해도 `404 C002`. retrieval 장애는 지금처럼 `503 F002`이고 고른 기사로 덮지 않는다. 공용 자료라 로그인한 사용자면 누구나 본다. 본문·수집 기록은 넘기지 않는다.
- **원문 단위** `GET /api/v1/documents/news:{articleId}/units`는 빈 목록, `/units/{unitId}`는 `404 C002`(업로드 문서와 같이 원문 단위가 없다).
- 숫자도 `news:`도 아닌 ID는 이전처럼 `400 C001`.

```json
{ "data": [ { "doc": { "id": "news:2226f8ed482eee86", "kind": "news", "company": "KT", "title": "통신 요금 인하", "publisher": "방송사",
  "date": "2025-07-01", "summary": "요금 경쟁", "figures": [], "tags": [], "url": "https://news.example/1", "uploaded": false,
  "img": "https://img.example/1.jpg" }, "why": "회사 KT · 본문: 임원" } ], "error": null }
```

`company`는 기사에 걸린 회사가 하나면 그 회사, 여럿이면 검색한 회사 중 첫 회사, 검색 회사가 없으면 `3사`다. `url`은 원문 주소가 없으면 구글 뉴스 주소다. 공용 문서와 달리 `documentKey`가 없다.

#### 뉴스 실시간 검색과 기사 고르기 [현재] (#686)

적재된 판에 없는 최신 기사를 네이버 뉴스 검색(NAVER API HUB)으로 그 자리에서 찾고, 고른 기사를 다음 적재 배치에서 판에 넣는다. 네이버 키와 적재 원본 폴더가 ingestion-worker에만 있어 research가 ingestion-worker 동기 내부 경로를 부른다(`ai-contract.md` 2.13.1). 결정 이유는 `document.md` 12장. 화면 이슈는 #694.

**흐름**

1. 화면이 회사 · 검색어로 실시간 검색을 부른다 → 기사 카드 목록(저장 안 됨).
2. 사용자가 카드 하나를 고르면, 화면이 그 카드의 `item`을 **고치지 않고** 고르기로 보낸다 → `202`와 안내 문구.
3. 다음 재무 데이터 적재 배치가 고른 기사를 판에 넣는다. 그 뒤에는 적재된 뉴스 목록(`GET /api/v1/documents?kind=news`)과 기사 열기(`GET /api/v1/documents/news:{키}`)에 나오고 캔버스 문서 카드로 놓을 수 있다. 적재 전에도 기사 열기는 고른 원본으로 열린다(`pending: true`, #760). 화면은 "적재 전"으로 표시한다.

**실시간 검색** `GET /api/v1/news/live?q=SKT 유심 해킹&sort=date` — 로그인한 사용자 모두. 저장하지 않는다.

| 쿼리 | 필수 | 규칙 |
|---|---|---|
| `company` | | `SKT` · `KT` · `LGU+` · `SKB`. **선택이다(#799, #734 B안)**: 주면 그 회사로 좁혀 검색하고(목록 밖이면 `400 C001`), 없으면 서버가 `q`에서 회사를 찾는다. 수동 검색의 회사 선택기·좁히기에만 쓰고, 자동 호출(판 0건)은 보내지 않는다 |
| `q` | ○ | 앞뒤 공백을 뺀 1~100자(코드 포인트). 네이버 검색어로 그대로 쓴다. `company`가 없으면 여기서 회사를 찾는다(별칭 포함, 공시·IR 목록 검색과 같은 회사 표의 별칭, #799·#899) |
| `sort` | | `date`(최신순, 비우면 이것) · `sim`(관련도순, #733). 네이버는 기간 인자가 없어 **과거 기사는 관련도순**으로 사건 낱말을 검색해 찾는다(예: `유심 해킹`). 결과는 날짜가 섞여 오므로 화면은 발행일을 함께 보여 준다 |

- **회사 판정**: 요청 `company`가 있으면 그 값, 없으면 `q`에서 찾은 회사다. 응답 `company`에 판정 결과를 싣는다. `q`에서도 회사를 찾지 못하면 네이버를 부르지 않고 `company: null`, `items: []`로 돌려준다(오류 아님). 화면은 `company`로 안내를 가른다(감지 O·결과 0건 = "맞는 뉴스가 없습니다", `company: null` = "회사명을 포함해서 검색하면…"). 프론트는 회사 파싱을 하지 않는다(서버 단일 소스).

```json
{
  "data": {
    "company": "KT",
    "items": [
      {
        "id": "news:2226f8ed482eee86",
        "kind": "news",
        "company": "KT",
        "title": "KT, 5G 요금제 개편…중저가 구간 확대",
        "publisher": "전자신문",
        "date": "2026-12-09",
        "publishedAt": "2026-12-09T09:12:00+09:00",
        "summary": "KT가 5G 중저가 요금 구간을 넓힌다…",
        "url": "https://www.etnews.com/20261209000001",
        "item": {
          "title": "KT, 5G <b>요금</b>제 개편…중저가 구간 확대",
          "originallink": "https://www.etnews.com/20261209000001",
          "link": "https://n.news.naver.com/mnews/article/030/0000000001",
          "description": "KT가 5G 중저가 <b>요금</b> 구간을 넓힌다…",
          "pubDate": "Tue, 09 Dec 2026 09:12:00 +0900"
        }
      }
    ]
  },
  "error": null
}
```

| 칸 | 뜻 |
|---|---|
| `company`(최상위) | 서버가 정한 검색 대상 회사의 짧은 이름. 요청 `company` 또는 `q`에서 찾은 값이다. `q`에서도 못 찾으면 `null`이고 `items`는 빈 목록이다(#799) |
| `items[].id` | 기사 ID(`news:` + 주소 키 16자리). 적재 뒤 문서 ID와 같은 값이다. 고르기 전에는 문서 조회가 되지 않는다 |
| `items[].kind` | 늘 `news` |
| `items[].company` | 그 기사에 걸린 회사의 짧은 이름(검색한 회사) |
| `title` · `summary` | 네이버 제목 · 설명에서 HTML 태그를 지운 글 |
| `publisher` | 목록 언론사 이름. 목록 밖 언론사 기사는 결과에서 이미 빠져 있다 |
| `date` · `publishedAt` | 발행일(`YYYY-MM-DD`, 한국 시각) · 발행 시각(ISO 8601). 시각을 모르면 `publishedAt`은 `null`, `date`는 빈 문자열 |
| `url` | 기사 원문 주소(없으면 네이버 주소) |
| `item` | **네이버 원본 항목**. 화면에 그리지 않고 고르기 요청에 그대로 싣는다. 모양은 네이버 API를 따르고 바뀔 수 있으므로 화면이 안의 칸에 기대지 않는다 |

- 최신순 최대 30건. 결과가 없으면 `items: []`(오류 아님).
- 같은 회사 · 검색어는 60초 동안 서버가 같은 결과를 준다(서버마다 메모리, 최대 300개). 이 동안은 빈도 제한에 세지 않는다.

**기사 고르기** `POST /api/v1/news/live/pins` — 로그인한 사용자 모두.

```json
{ "company": "KT", "query": "요금 인하", "item": { "title": "KT, 5G <b>요금</b>제 개편…", "originallink": "https://www.etnews.com/20261209000001", "link": "…", "description": "…", "pubDate": "…" } }
```

| 필드 | 필수 | 규칙 |
|---|---|---|
| `company` | ○ | 검색할 때의 회사(`SKT` · `KT` · `LGU+` · `SKB`) |
| `query` | | 그 기사를 찾은 검색어. 기록용. 검색과 같이 앞뒤 공백을 뺀 뒤 100자(코드 포인트) 이하 |
| `item` | ○ | 실시간 검색 카드의 `item` 그대로(비면 `400 C001`) |

```json
{ "data": { "articleId": "news:2226f8ed482eee86", "note": "고른 기사는 다음 데이터 적재 뒤 자료 검색과 카드에서 열 수 있어요." }, "error": null }
```

- `202 Accepted`. 원본을 적재 원본 폴더에 남기고 원문 페이지를 받아 둔다(원문이 막혀도 고르기는 성공한다). 판에는 **다음 재무 데이터 적재 배치**에서 들어간다.
- `articleId`는 검색 카드의 `id`와 같다. 화면은 이것으로 `고름` 상태를 표시한다.
- 같은 기사를 다시 골라도 같은 원본을 덮어쓰고 같은 `articleId`를 준다(중복이 생기지 않음).

**오류** (응답 봉투 1.2, `error.message`는 표시용 문구)

| 응답 | 코드 | 상황 | 예시 `error.message` |
|---|---|---|---|
| `400` | `C001` | 회사가 목록 밖 | 회사는 SKT, KT, LGU+, SKB 중 하나여야 합니다. |
| `400` | `C001` | 검색어가 비었거나 100자 초과 | 검색어는 1~100자로 입력해 주세요. |
| `400` | `C001` | 정렬이 `date` · `sim`이 아님 | 정렬은 date(최신순), sim(관련도순) 중 하나여야 합니다. |
| `400` | `C001` | 고르기: 검색어가 앞뒤 공백을 뺀 뒤 100자 초과 | 검색어는 100자 이하로 입력해 주세요. |
| `400` | `C001` | 고르기: `item`이 없음 · 주소 없음 · 목록 밖 언론사 · 글자여야 하는 칸(제목 · 설명 · 발행일 · 주소)이 글자가 아님 | 기사 주소가 없습니다 / 목록 언론사 기사가 아닙니다 |
| `401` | `A002` | 로그인 안 됨 | |
| `429` | `D003` | 사용자마다 1분에 검색 10번 · 고르기 20번을 넘음(서버 메모리, 파드마다 따로) | 요청이 너무 잦습니다. 잠시 후 다시 시도해 주세요. |
| `503` | `D002` | 수집 서버가 아님 · 네이버 키 없음 · 네이버나 내부 호출 실패(읽기 시간 제한 30초, `infra.python-ai-client.news-read-timeout`) | 뉴스 실시간 검색을 지금 쓸 수 없습니다. / 네이버 뉴스 검색에 실패했습니다. 잠시 후 다시 시도해 주세요. |

- 가짜 모드(research `AI_SERVICE_MODE=stub`)는 네이버를 부르지 않고 검색어로 가짜 기사 두 건을 만든다(`summary`에 "가짜 결과", `company`는 검색한 회사). 고르기는 아무것도 저장하지 않고 주소로 만든 `articleId`를 준다. 관련도순(`sim`)이면 발행일을 1년 전 · 2년 전으로 만들어 과거 기사가 섞이는 것을 화면에서 볼 수 있게 한다(#733).

**실시간 검색 결과 썸네일** `POST /api/v1/news/live/thumbnails` — 로그인한 사용자 모두. 저장하지 않는다. (#820·#821)

네이버 검색 응답에는 썸네일이 없다. 화면은 실시간 검색 결과를 **먼저 보여 준 뒤** 이 API로 썸네일을 따로 받아 카드를 채운다(검색이 30건의 원문 페이지를 기다리느라 목록이 늦어지지 않게 분리).

```json
{ "urls": ["https://www.etnews.com/20261209000001", "https://zdnet.co.kr/view/?no=20261209000002"] }
```

| 필드 | 필수 | 규칙 |
|---|---|---|
| `urls` | ○ | 실시간 검색이 돌려준 기사 주소. 1~50개, 각 2048자 이하(비면 `400 C001`) |

```json
{ "data": { "items": [ { "url": "https://www.etnews.com/20261209000001", "imageUrl": "https://img.etnews.com/photo/2026/1209/1.jpg" }, { "url": "https://zdnet.co.kr/view/?no=20261209000002", "imageUrl": null } ] }, "error": null }
```

- `200 OK`. 요청 주소 순서를 지키고 같은 주소는 한 번만 답한다. 썸네일을 못 찾은 주소는 `imageUrl: null`이다.
- 썸네일은 원문 페이지의 `og:image` → `twitter:image` → JSON-LD `image` 순으로 찾는다(적재·기사 열기와 같은 값). 이미 받아 둔 원문 페이지가 있으면 그것을 쓰고, 없으면 그 자리에서 받되 저장하지 않는다.
- **SSRF 방어**: 서버는 목록 언론사의 안전한 기사 주소만 받아 온다. 아무 주소나 서버가 대신 받아 오지 않는다. research가 http(s)이고 호스트 이름이 공개 도메인 모양인 주소만 ingestion-worker로 넘기고(IP·localhost·내부망 이름·사용자정보 주소는 거른다. 끝의 점을 뗀 뒤 비교하며, 주소 문자열만 보고 DNS는 확인하지 않는다), 실제로 받아 올 언론사는 ingestion-worker가 목록으로 최종 가린다. 거른 주소는 `imageUrl: null`이다.
- **썸네일은 없어도 목록을 쓸 수 있어야 하므로**, ingestion-worker 호출이 실패하거나 시간을 넘겨도 오류를 내지 않고 모두 `null`로 답한다. 그래서 `D002`(쓸 수 없음)는 내지 않는다.
- 사용자마다 1분에 20번까지(서버 메모리, 파드마다 따로). 넘으면 `429 D003`.
- 가짜 모드는 주소마다 `https://img.example/…` 가짜 썸네일을 준다.

**오류**

| 응답 | 코드 | 상황 | 예시 `error.message` |
|---|---|---|---|
| `400` | `C001` | `urls`가 비었거나 50개 초과 | 기사 주소를 1개 이상 넣어 주세요. / 기사 주소는 50개 이하로 넣어 주세요. |
| `401` | `A002` | 로그인 안 됨 | |
| `429` | `D003` | 1분 요청 수 초과 | 요청이 너무 잦습니다. 잠시 후 다시 시도해 주세요. |

### 7.4 재무 데이터 적재 (관리자) [결정] (#135)

설계와 결정 이유는 `docs/backend/datasync.md`. 아래 관리자 API 두 개는 `ADMIN`만(아니면 `403 A004`). 진행 중인 적재 내부 조회 API(이 절 끝)는 내부 키만 받는다.

| API | 응답 |
|---|---|
| `POST /api/v1/data-sync-runs` | 새로 시작 `202`, 이미 진행 중이면 `200`(그 실행, 그 실행의 다시 만들기 여부는 바뀌지 않음). 대상 회사가 설정되지 않았으면 `400 C001`. 본문은 없어도 되고, `{ "force": true }`면 바뀌지 않은 단계도 건너뛰지 않고 전체를 다시 만든다(#487) |
| `GET /api/v1/data-sync-runs` | 최근 실행 20건 |

응답(실행 하나): `{ id, source, requestedBy, createdAt, jobId, status, startedAt, finishedAt, errorMessage, dataVersionId, active, warnings, forceRebuild }`. `forceRebuild`는 다시 만들기로 시작한 실행인지다(#487).
진행은 `GET /api/v1/jobs/{jobId}`로도 본다. 예약 실행은 서버가 매일 정해진 시각(배포 설정 `DATASYNC_CRON`)에 시작한다.

- `warnings`(#281): `{ failedSteps: [], rawOnly: 0, parsePending: 0, notReadyDocuments: [], versionKept: false, keptReason: null }`. 문서 단계에 문제가 있어도 유효한 재무 판의 S3 업로드·활성화는 진행하며 작업은 `SUCCEEDED`일 수 있다. 단, 지금 판을 유지하면 `SUCCEEDED`에 `dataVersionId: null`, `versionKept: true`이고 이유가 `keptReason`에 있다: `documents_failed`(공시·IR이 모두 실패, #339), `unchanged`(단계별 입력이 모두 지난 판과 같아 새 판을 만들지 않음, #487). 이유 칸이 생기기 전의 판 유지는 `documents_failed`로 읽는다. 관리자는 이 필드로 문서 적재 경고를 구분한다.
- `failedSteps`는 `documents`(IR), `dart_documents`(공시 원문), `repair`(수리), `prelim_documents`(읽지 못한 잠정실적 글), `news`(뉴스), `market`(시세·기업개황) 중 실패한 단계다(`news`·`market`은 #506). 뉴스·시세가 실패해도 재무 판은 켠다. 개별 문서 실패(`failed_docs`)도 해당 단계 경고에 포함한다. 예외 원문·원본 경로는 응답에 넣지 않는다.
- `notReadyDocuments`(#288)는 저장 확인에 실패하는 등 준비되지 않아 판에 넣지 않은 공용 문서 `[{ documentKey, docVersion, docType, reason }]`다. `reason`은 적재기의 사유 코드(`stored_count_mismatch`, `load_failed:ValueError` 등)이고, 모양이 다르면 `unknown`이다. 적재 전에 실패한 문서는 `docVersion`이 `null`이다. 이 필드가 생기기 전의 실행은 빈 목록이다.
- `rawOnly`는 원문 그대로 남긴 항목 수, `parsePending`은 재처리 대기 수다. 아직 끝나지 않았거나 경고 수집 전의 기존 실행이면 `warnings: null`이다. 새 코드가 필드 없는 이전 작업 결과를 받으면 빈 경고로 저장한다.

**진행 중인 적재 (내부)** `GET /internal/v1/data-sync-runs/active` (#871) — 화면은 부르지 않는다. CD가 적재 중에 ingestion-worker 배포를 건너뛸지 판단할 때 쓴다. 내부 키(`X-Internal-Api-Key`)가 없거나 틀리면 `401 A002`(관리자 토큰만으로는 열리지 않는다).

- 응답: `{ running, runId, jobId, status, createdAt, startedAt }`. 가장 최근 실행의 작업이 끝나지 않았으면(`QUEUED`·`RUNNING`) `running: true`와 그 실행을, 아니면 `running: false`이고 나머지는 `null`이다. 시작을 막는 기준과 같다.
- 저장된 상태만 읽고 ai를 부르지 않는다. 작업이 끝났는데 다음 상태 확인(`app.datasync.poll-interval`, 기본 1분) 전이면 `running: true`로 보인다. 결정 이유는 `docs/backend/datasync.md` S24.

```json
{ "data": { "running": true, "runId": 5, "jobId": 11, "status": "RUNNING",
  "createdAt": "2026-12-11T03:00:00", "startedAt": "2026-12-11T03:00:05" }, "error": null }
```

### 7.5 분석(검토) [현재] (#218)

설계와 결정 이유는 `docs/backend/analysis.md`, ai 호출 계약은 `docs/backend/ai-contract.md` 2.14. 경로는 인그레스가 research로 보내는 `/api/v1/analyses`다(A5).

**시작** `POST /api/v1/analyses`

| 요청 | 필수 | 설명 |
|---|---|---|
| `canvasId` | ○ | 분석할 캔버스. 편집 권한(소유자·편집)이 있어야 한다(A4) |
| `userInput` | | 이번 실행에만 쓰는 검토 기준. 2,000자 이하. 비었거나 공백뿐이면 없는 것으로 본다(C3, A15) |

기준 시점은 받지 않는다. 서버가 캔버스 분기의 마지막 날로 계산한다(C2, A12). 활성 재무 데이터 판과 허용 문서(그 캔버스에 올려 기준 시점까지 발행되고 자료 준비가 끝난 문서, 그 판에 적재된 공용 문서 중 기준 시점에 유효한 것(#288), 문서마다 최근 버전 하나)도 서버가 정한다.

| 응답 | 상황 |
|---|---|
| `202` + `{ jobId, analysisId }` | 접수. ai가 거절하면 작업이 `FAILED`가 되고, ai 응답을 못 받으면 `QUEUED`로 남아 다음 작업 조회 때 같은 요청을 다시 보낸다(#64) |
| `400` `C001` | `canvasId` 없음, `userInput` 2,000자 초과 |
| `401` `A002` | 로그인 안 됨 |
| `403` `K001` / `K002` | 캔버스 권한 없음 / 보기 권한 |
| `404` `C002` | 캔버스 없음(삭제 포함) |
| `500` `C999` | 캔버스 분기 형식이 `YYYY년 N분기`가 아님(데이터 오류) |

진행은 `GET /api/v1/jobs/{jobId}`(7.2)로 본다. `SUCCEEDED`가 되면 결과가 저장되어 있다.

**목록** `GET /api/v1/analyses?canvasId=`: 그 캔버스의 분석을 최근 것부터. 보기 권한 이상 모두(A6). 결과 본문은 싣지 않는다.

| 필드 | 설명 |
|---|---|
| `id`, `jobId` | 분석 실행 번호, 작업 번호 |
| `status` | 작업 상태 `QUEUED` / `RUNNING` / `SUCCEEDED` / `FAILED`(저장된 값, ai를 부르지 않는다) |
| `asOfDate` | 기준 시점 |
| `userInput` | 검토 기준. 없으면 `null` |
| `requestedBy` | 만든 사람(사용자 ID). 이름은 화면이 사용자 API로 붙인다 |
| `canvasLastSeq` | 분석한 캔버스 상태의 마지막 편집 번호. 지금 캔버스와 다르면 화면이 "캔버스가 변경되었습니다"를 보인다 |
| `createdAt` | 만든 시각 |

**하나** `GET /api/v1/analyses/{id}`: 목록 필드에 아래를 더한다. 보기 권한 이상 모두.

| 필드 | 설명 |
|---|---|
| `canvasId` | 분석한 캔버스 |
| `errorMessage` | 실패 사유(`FAILED`가 아니면 `null`) |
| `warnings` | 사용자에게 보일 경고(문자열 목록). 캔버스를 일부 복원하지 못한 이유(A7)와 ai 경고(`meta.warnings`)를 합치고 같은 문장은 한 번만 |
| `skippedCards` | ai가 펼치지 못한 카드 `[{ cardId, reason }]`(`meta.skippedCards`) |
| `droppedCiteCount` | research가 근거 확인으로 뺀 근거 수(범위 C10, 기준 시점 C9). 끝나기 전이면 `null` |
| `review` | 검토 결과(계약 2.14 `review`, 근거 확인을 거친 것). 끝나기 전이면 `null` |
| `report` | 같은 실행의 애널리스트 리포트 본문 `{ title, summary, sections: [{ heading, body, cite[] }] }`(#332, 근거 확인을 거친 것). 성공한 실행이 없거나 리포트가 없는 이전 결과면 `null` |
| `questions` | 가장 최근에 **성공한** 질문 생성의 질문(`id`는 `q1`, `q2`…). 성공한 적이 없으면 `null`(화면은 "질문 대기"), 만들었는데 0개면 `[]`. 다시 만드는 중에도 이전 질문이 보인다. 진행 중 · 실패한 실행은 싣지 않는다(작업 폴링으로 본다) |
| `assumptions` | 같은 실행의 가정(`id`는 `a1`…). 규칙은 `questions`와 같다 |
| `missingInputs` | 같은 실행에서 질문을 만들 때 빠진 입력(`meta.signals.missingInputs`, 예: `price` · `prev_report`). 문자열 목록. 성공한 실행이 없거나 빠진 입력이 없으면 `null`(화면은 배열이 오면 "※ … 반영되지 않았습니다" 줄을 그린다) |
| `evaluation` | 지금 보이는 질문(`questions`와 같은 질문 생성 실행)을 평가한 것 중 가장 최근에 **성공한** 예측 평가의 결과(`docs/ai/agent-evaluation.md` 5장 모양, 근거 확인을 거친 것)에 `evaluatedAt`(작업이 끝난 시각)을 더한 것(7.8). 지금 질문을 평가한 적이 없으면 `null`(질문을 다시 만들면 예전 평가는 싣지 않는다). 다시 평가하다 실패해도 이전 성공 결과가 보인다 |

```json
{
  "data": {
    "id": 21, "canvasId": 3, "jobId": 11, "status": "SUCCEEDED", "errorMessage": null,
    "asOfDate": "2026-03-31", "userInput": "설비투자 위주로", "requestedBy": 7, "canvasLastSeq": 120,
    "createdAt": "2026-12-01T10:00:00",
    "warnings": ["재무 데이터 판이 없어 공시 표 카드를 펼치지 않았습니다."],
    "skippedCards": [{ "cardId": "d1", "reason": "DASH_NOT_SUPPORTED" }],
    "droppedCiteCount": 2,
    "review": { "overall": { "verdict": "보통", "text": "…" }, "claims": [], "findings": [], "insights": [], "memos": [], "note": "…" }
  },
  "error": null
}
```

| 오류 | 상황 |
|---|---|
| `400` `C001` | 목록에 `canvasId` 없음 |
| `403` `K001` | 캔버스 권한 없음 |
| `404` `C002` | 없는 분석, 없는 캔버스 |

- 결과의 `meta` 중 `droppedCites`(ai가 뺀 수)·`blankedTexts`·`dataVersionId`는 저장만 하고 응답에 싣지 않는다.
- 가짜 모드(research `AI_SERVICE_MODE=stub`, job-shell `PIPELINE_MODE=fake`)는 요청의 첫 표 카드 셀과 첫 허용 문서를 근거로 든 계약 모양의 결과를 돌려준다. 글에 "가짜 결과"라고 적혀 있다.

### 7.6 질문 생성 [현재] (#219)

설계와 결정 이유는 `docs/backend/analysis.md` A9~A11 · A19~A24, ai 호출 계약은 `ai-contract.md` 2.14 `PREDICTION`.

**시작** `POST /api/v1/analyses/{id}/questions` (본문 없음, 질문 버튼)

- 바탕 분석의 캔버스에 편집 권한(소유자 · 편집)이 있어야 한다.
- 바탕 분석이 끝나 있어야 한다. 검토 결과에서 판정(`verdict`)이 `충분`이고 근거 확인 뒤 남은 근거가 1개 이상인 주장만 골라 보낸다. 정리 글(`note`) · 전체 평가(`overall`) · 인사이트는 보내지 않는다(A10, A20).
- 기준 시점 · 허용 문서 · 재무 데이터 판은 바탕 분석과 같다. 한 분석에서 여러 번 만들 수 있고 결과는 쌓인다. 다만 같은 분석에 끝나지 않은(`QUEUED` · `RUNNING`) 질문 생성이 있으면 새로 만들지 않고 그 `{ jobId, predictionId }`를 `202`로 돌려준다(화면의 "다시 시도", 동시 요청 포함, A26). 판정이 충분해도 `id`가 없는 주장은 넘기지 않는다.

| 응답 | 상황 |
|---|---|
| `202` + `{ jobId, predictionId }` | 접수. ai가 거절하면 작업이 `FAILED`, 응답을 못 받으면 `QUEUED`로 두고 다음 작업 조회 때 같은 요청을 다시 보낸다(#64) |
| `401` `A002` | 로그인 안 됨 |
| `403` `K001` / `K002` | 캔버스 권한 없음 / 보기 권한 |
| `404` `C002` | 없는 분석, 없는 캔버스 |
| `409` `P002` | 검토가 아직 끝나지 않음 |
| `409` `P001` | 근거가 충분한 주장이 없음 |

진행은 `GET /api/v1/jobs/{jobId}`(바탕 분석 캔버스의 보기 권한 이상, `PredictionJobAccessPolicy`, `job.md` 4.3)로 보고, `SUCCEEDED`가 되면 분석 하나 조회(7.5)를 다시 읽어 `report` · `questions` · `assumptions` · `missingInputs`를 본다. 목록 조회에는 싣지 않는다. 질문 · 가정 모양은 계약 2.14(`topic`, `tags`, `q`, `why`, `level`, `cite` / `tag`, `name`, `value`, `cite`, `period`, `publishedDate`)에 `id`를 더한 것이다.

- 저장할 때 질문의 근거 ID는 허용 문서와 넘긴 주장의 근거(기준 시점을 이미 확인한 것)만 인정해 나머지는 빼고, 근거가 남지 않은 질문은 저장하지 않는다. 가정은 바탕 분석의 범위와 발행일(기준 시점 이하)을 확인한다(A21).
- 결과의 `meta`는 통째로 저장하고, 응답에는 `meta.signals.missingInputs`만 `missingInputs`로 꺼내 싣는다. 나머지 `signals`(모델 이름 · 버전 · 신호)는 평가용으로 저장만 한다.
- 애널리스트 리포트 본문(`report`)은 PR #284(#273)에서 ai 정식 결과 필드가 되어 응답에 싣는다(#332). 저장할 때 절의 근거 ID(`sections[].cite`)를 질문과 같은 규칙으로 거르고, 근거가 남지 않은 절은 뺀다. 제목·요지는 근거 ID가 없어 고치지 않는다(숫자 확인은 ai가 한다). 뺀 수는 `droppedCiteCount`에 더하지 않고 질문 생성 실행에 남는다.
- 예측 평가는 7.8.

### 7.7 프롬프트 카드 구성 [현재] (#527)

캔버스 입력창의 문장으로 관련 카드·연결 배치안을 만든다. 설계와 결정 기록은 `docs/backend/card-plan.md`(P1~P12), job-shell 호출 계약은 `ai-contract.md` 2.16. research는 배치안만 돌려주고 캔버스에 쓰지 않는다. 화면이 고른 카드를 기존 캔버스 이벤트로 저장한다(5장, `card-plan.md` 7.3).

**시작** `POST /api/v1/card-plans` `{ "canvasId": 3, "prompt": "SKT 해킹 사태로 영업이익 감소" }`

- 캔버스 편집 권한(소유자 · 편집)이 있어야 한다.
- `prompt`는 앞뒤 공백을 뺀 뒤 1~500자. 기준 시점은 받지 않고 캔버스 분기로 서버가 정한다(P1). 활성 판 · 허용 문서는 분석(7.5)과 같은 규칙으로 시작할 때 고정한다. 필터 결과가 비어도 전체로 되돌리지 않는다.
- 결과는 쌓인다. 같은 문장으로 다시 눌러도 새 실행이 생긴다(P7).

| 응답 | 상황 |
|---|---|
| `202` + `{ jobId, planId }` | 접수. ai가 거절하면 작업이 `FAILED`, 응답을 못 받으면 `QUEUED`로 두고 다음 작업 조회 때 같은 요청을 다시 보낸다(#64) |
| `400` `C001` | 형식 오류, 문장이 비었거나 500자 초과 |
| `401` `A002` | 로그인 안 됨 |
| `403` `K001` / `K002` | 캔버스 권한 없음 / 보기 권한 |
| `404` `C002` | 없는 캔버스 |

**목록** `GET /api/v1/card-plans?canvasId=` — 최근 순. `{ id, jobId, status, asOfDate, prompt, cardCount, requestedBy, createdAt }`. `cardCount`는 남은 제안 카드 수이고 끝나기 전에는 `null`. 배치안 본문은 싣지 않는다.

**하나** `GET /api/v1/card-plans/{id}` — `{ id, canvasId, jobId, status, errorMessage, asOfDate, prompt, requestedBy, canvasLastSeq, createdAt, droppedCount, warnings, plan }`. `plan`은 `{ cards, links }`(`card-plan.md` 7.2 모양, 재확인 뒤)이고 끝나기 전에는 `null`. 목록 · 하나 모두 캔버스 보기 권한 이상(`K001`), 없는 실행은 `C002`.

진행은 `GET /api/v1/jobs/{jobId}`(캔버스 보기 권한 이상, `CardPlanJobAccessPolicy`)로 본다.

**저장 때 범위 재확인** (`CardPlanCheck`, `card-plan.md` 3장)

- 표: 활성 판이 있고, `tableId`가 `접수번호:표코드` 모양이고 접수일 ≤ 기준 시점, 행 · 열이 비지 않은 0 이상 정수. 행 · 열이 실제 표 범위 안인지는 화면이 올릴 때 확인한다(P12).
- 문서: 실행에 고정한 허용 문서이고 발행일 ≤ 기준 시점. 대시보드: 활성 판이 있고 MVP 패널 39개 중 하나. 비교: 남은 표 원본이 2개 이상. 뉴스(#611): 활성 판이 있고 `articleId`가 16자리 16진수, `publishedDate` ≤ 기준 시점이면 `{ key, kind: "news", articleId, reason? }`로 남긴다(`publishedDate`는 저장하지 않음, P9-1). 모르는 종류 · 키가 없거나 겹치는 카드는 뺀다.
- 연결: 양 끝 카드가 남고 서로 다름. `memo` · `reason`은 1~200자 문자열이 아니면 그 값만 지운다. 계약에 없는 필드는 남기지 않는다.
- 뺀 카드 · 연결과 지운 `memo` · `reason` 수가 `droppedCount`. 남은 카드가 없으면 성공 + 빈 배치안으로 두고 `warnings`에 "기준 시점·범위 안의 자료를 찾지 못했습니다."를 더한다(P10).
- `cards` · `links`가 목록이 아니면 저장하지 않는다. 결과 저장 실패로 보고 다음 조회에서 다시 시도하다 한도(`app.job.result-save-max-attempts`)에서 작업을 `FAILED`로 둔다(job-shell이 실제 모드에서 먼저 막는다).

### 7.8 예측 평가 [현재] (#289)

질문 생성으로 만든 예상 질문과 가정이 맞았는지 기준 시점 이후의 애널리스트 리포트·실적과 견준다. 설계는 `docs/ai/agent-evaluation.md`(ai, #299), 결정 이유는 `docs/backend/analysis.md` A28~A34, job-shell 호출 계약은 `ai-contract.md` 2.17.

**시작** `POST /api/v1/analyses/{id}/evaluations` (본문 없음, 평가하기 버튼)

- 바탕 분석의 캔버스에 편집 권한(소유자 · 편집)이 있어야 한다.
- 그 분석의 **가장 최근에 성공한** 질문 생성 결과(화면에 보이는 질문)를 평가한다. 그 질문 생성에 넘긴 주장도 함께 보낸다.
- 평가 분기 · 기간 · 기준 시점은 서버가 정한다(화면은 보내지 않는다, A29).

| 캔버스 분기(예측 기준 시점) | 평가 분기 | 리포트 기간 | 평가 기준 시점 |
|---|---|---|---|
| 1Q26 (2026-03-31) | 2Q26 | 2026-07-01 ~ 2026-09-30 | min(2026-09-30, 오늘) |
| 4Q25 (2025-12-31) | 1Q26 | 2026-04-01 ~ 2026-06-30 | min(2026-06-30, 오늘) |

- 오늘이 평가 분기 말일 이하면 `409 P004`로 거절한다. 리포트가 없어도 기간을 넓히거나 전체 자료로 되돌리지 않는다.
- 재무 데이터 판은 시작할 때의 활성 판이다(평가 분기 실적이 들어 있어야 해서 질문 생성의 판을 쓰지 않는다). 판이 없으면 agent가 가정 대조를 비우고 경고를 남긴다.
- 결과는 쌓인다. 다만 지금 평가할 질문 생성 실행에 끝나지 않은(`QUEUED` · `RUNNING`) 평가가 있으면 새로 만들지 않고 그 `{ jobId, evaluationId }`를 `202`로 돌려준다(질문 생성 A26과 같다).

| 응답 | 상황 |
|---|---|
| `202` + `{ jobId, evaluationId }` | 접수. ai가 거절하면 작업이 `FAILED`, 응답을 못 받으면 `QUEUED`로 두고 다음 작업 조회 때 같은 요청을 다시 보낸다(#64) |
| `401` `A002` | 로그인 안 됨 |
| `403` `K001` / `K002` | 캔버스 권한 없음 / 보기 권한 |
| `404` `C002` | 없는 분석, 없는 캔버스 |
| `409` `P003` | 성공한 질문 생성이 없거나, 근거 확인 뒤 남은 질문이 없음 |
| `409` `P004` | 평가 기간이 아직 시작되지 않음("다음 분기 자료가 아직 없습니다.") |

진행은 `GET /api/v1/jobs/{jobId}`(바탕 분석 캔버스의 보기 권한 이상, `EvaluationJobAccessPolicy`)로 보고, `SUCCEEDED`가 되면 분석 하나 조회(7.5)의 `evaluation`을 읽는다.

**저장 때 근거 확인** (`EvaluationCheck`, ai-contract 2.14 C6 · C9 · C10)

- `target`의 분기 · 기간 · 기준 시점은 실행에 고정한 값으로 덮어쓴다.
- 리포트(`reports[]`): `cite`가 자기 `nid`의 `[report:{nid}]`이고 발행일이 `기간 시작 ≤ 발행일 ≤ 평가 기준 시점`인 것만 남긴다.
- 쟁점(`issues[]`): 남은 리포트만 가리키게 하고, 자체 평가의 `cites`는 남은 리포트 근거이거나 접수일 ≤ 평가 기준 시점인 공시 표 셀만 남긴다. 출처가 남지 않은 쟁점은 뺀다.
- 판정(`matches[]`): 평가한 질문 ID(`q1`…)만 남긴다. 빠진 쟁점을 가리키면 `issueId`를 비우고, `verdict`는 `issueId`로 다시 정한다(`hit`/`off`). 놓친 쟁점(`missed[]`)은 남은 쟁점만, `claims`는 넘긴 주장 ID만 남긴다.
- 가정 대조(`checks[]`): 평가한 가정 ID(`a1`…)여야 하고, `cite` · `cites` · `actualCite` · `actualCites`가 모두 접수일 ≤ 평가 기준 시점인 공시 표 셀(`접수번호:표코드#r행c열`)이어야 한다. 가정 쪽 · 실적 쪽에 셀이 하나 이상 있어야 한다. 아니면 그 대조를 뺀다. `assumptionCite`는 질문 생성 때 확인한 값이라 보지 않는다.
- 리포트 · 쟁점 · 판정을 뺐거나 목록이 아닌 값을 빈 목록으로 바꿨으면 정밀도 · 재현율을 남은 값으로 다시 계산한다(agent와 같은 식, `.5`는 짝수로 반올림). 총평 · 이유 글은 근거 ID 단위로 거를 수 없어 고치지 않는다.
- 뺀 수는 실행의 `dropped_cite_count`에 남기고 응답에는 싣지 않는다. 결과의 `meta`는 그대로 저장하고 응답에 싣는다.
- 가짜 모드(research `AI_SERVICE_MODE=stub`, job-shell `PIPELINE_MODE=fake`)는 리포트 · 쟁점 · 가정 대조 없이(`issueBasis: null`) 질문마다 빗나감 판정만 있는 결과를 돌려준다. 글에 "가짜 결과"라고 적혀 있다.

### 7.9 요약 [현재] (#630)

> **바뀜(#663, 요약 Agent 재설계 #660)**: 시작 요청에 `instruction`을 받지 않는다. 보내도 무시하고 비거나 길어도 거절하지 않으며, 새 실행의 `instruction`은 `null`이다(목록 · 하나도 `null`, 예전 실행만 값이 있음). 결과 `schemaVersion: 2`는 `summary.claims`가 없고 차트를 주장과 잇지 않는다(`claimIndexes`를 보지 않음). 예전(1) 결과는 저장된 그대로 돌려준다. 목록 `title`은 제목, 없으면 첫 주장, 둘 다 없으면 "근거 요약"이다. 고른 애널리스트 Agent 카드(7.10)는 근거 범위에서 뺀다. 아래 본문 중 지시 길이 확인과 `claims` 재확인은 예전(1) 결과에만 해당한다. 결과 칸 일부(`gaps` 등)는 #660에서 정한다. 결과 `schemaVersion: 3`(AI 인사이트, #718)은 `summary.insights[]`가 더해지고, 아래 "저장 때 cite 재확인"의 인사이트 규칙을 거친다. 결정 이유는 `analyst-view.md` 3장.

캔버스에서 고른 근거 카드를 지시한 방식으로 주장 목록·정리 본문으로 정리한다(AI 요약 카드). 설계는 `docs/ai/agent-summary.md`(ai, #627) 7·8장, job-shell 호출 계약은 `ai-contract.md` 2.18, 요약 카드는 `canvas.md` D32. research는 결과만 저장하고 캔버스에 쓰지 않는다. 부른 쪽(화면, stella)이 끝난 뒤 `add_summary`(다시 생성은 `update_summary`)와 근거 선 `add_link`를 한 묶음으로 보낸다(5장).

**시작** `POST /api/v1/summaries` `{ "canvasId": 5, "selectedCardIds": ["0d9f…", "a12…"], "instruction": "SKT 감가상각비 흐름을 세 줄로" }`

- 캔버스 편집 권한(소유자 · 편집)이 있어야 한다.
- `instruction`은 앞뒤 공백을 뺀 뒤 1~2,000자(코드 포인트, job-shell과 같은 기준). `selectedCardIds`는 1~50개, 중복 없이, 모두 지금 캔버스에 있어야 한다. 빈 지시 · 긴 지시 · 카드 없음 · 50개 초과는 `agent-summary.md` 7.4의 문구 그대로 `400 C001`의 메시지로 돌려준다.
- 검증 위치(`services/AGENTS.md` 4장 "요청 검증은 DTO"의 예외): 지시 길이 · 카드 개수 · 중복은 DTO의 Bean Validation이 아니라 `SummaryService.start`에서 본다. Bean Validation은 메시지가 `필드: 기본 문구`로 나가 계약 7.4 문구를 그대로 줄 수 없고, `@Size`는 길이를 UTF-16 단위로 세어 job-shell(코드 포인트)과 어긋나기 때문이다. DTO는 모양(`@NotNull`, 빈 카드 ID)만 본다.
- 기준 시점은 받지 않고 캔버스 분기로 서버가 정한다. 활성 판 · 허용 문서는 분석(7.5)과 같은 규칙으로 시작할 때 고정한다. 필터 결과가 비어도 전체로 되돌리지 않는다. 지시는 정리 방식일 뿐 범위를 바꾸지 못한다.
- 보낸 곳(`createdSource`)은 캔버스 이벤트와 같은 규칙(5.2, `X-Client-Source` → `User-Agent`가 `stela/`로 시작 → `web`)으로 실행에 남긴다. 표시용이다.
- 결과는 쌓인다. 같은 카드 · 지시로 다시 눌러도(다시 생성) 새 실행이 생기고 예전 실행은 남는다.

| 응답 | 상황 |
|---|---|
| `202` + `{ jobId, summaryId }` | 접수. ai가 거절하면 작업이 `FAILED`, 응답을 못 받으면 `QUEUED`로 두고 다음 작업 조회 때 같은 요청을 다시 보낸다(#64) |
| `400` `C001` | 형식 오류, 지시가 비었거나 2,000자 초과, 고른 카드가 없거나 50개 초과 · 중복 · 캔버스에 없음 |
| `401` `A002` | 로그인 안 됨 |
| `403` `K001` / `K002` | 캔버스 권한 없음 / 보기 권한 |
| `404` `C002` | 없는 캔버스 |

**목록** `GET /api/v1/summaries?canvasId=` — 최근 순. `{ id, jobId, status, asOfDate, instruction, selectedCardIds, title, requestedBy, createdSource, createdAt }`. `title`은 결과의 `summary.title`(요약 카드 `text`와 같은 값)이고, 제목이 없는 예전·가짜 결과는 첫 주장 문장으로 대신한다. 끝나기 전이거나 둘 다 없으면 `null`. 결과 본문은 싣지 않는다.

**하나** `GET /api/v1/summaries/{id}` — `{ id, canvasId, jobId, status, errorMessage, asOfDate, instruction, selectedCardIds, requestedBy, createdSource, canvasLastSeq, createdAt, droppedCiteCount, droppedChartCount, evidenceCards, evidenceLinks, result }`.

- `result`는 설계 7.3의 `{ schemaVersion, summary: { title, claims, body, gaps, charts, cites, companies, tags }, meta }`를 아래 재확인을 거친 값이다. `summary.charts`는 늘 목록이다(차트가 없거나 이 칸이 생기기 전 결과면 빈 목록). 끝나기 전에는 `null`.
- `droppedChartCount`: 재확인에서 뺀 차트 수(agent가 뺀 수는 `result.meta.droppedCharts`). 끝나기 전에는 `null`.
- `evidenceCards[]`: 실행할 때의 근거 카드 스냅샷(설계 8.2). 대상은 고른 카드(고른 순서)와 그중 비교 · 차트 카드의 원본 표 카드다. 카드마다 `id`, `kind`, 종류별 칸(`table`: `tableId` · `rows` · `cols` · `edits`, `doc`: `docId`, `dash`: `panel`, `compare` · `chart`: `sources`, `memo`: `text`, `summary`: `summaryRunId`), 카드 메모 `memo`(있을 때만)를 싣는다. 위치 · 만든 곳 · 보는 기간 · 정렬은 싣지 않는다. 시작할 때 고정한 스냅샷이라 작업이 끝나기 전에도 있다.
- `evidenceLinks[]`: 양 끝이 모두 위 대상 카드인 연결 `{ source, target, memo }`(빈 선 메모는 `null`). 화면은 두 스냅샷을 지금 캔버스와 견줘 "근거 바뀜"을 표시한다.
- `droppedCiteCount`: 재확인에서 뺀 cite 수. 끝나기 전에는 `null`.
- 목록 · 하나 모두 캔버스 보기 권한 이상(`K001`), 없는 실행은 `C002`.

진행은 `GET /api/v1/jobs/{jobId}`(캔버스 보기 권한 이상, `SummaryJobAccessPolicy`)로 본다.

결과가 실제 정리인지는 실행 환경에 달렸다. 배포는 research `AI_SERVICE_MODE=http` + agent 실제 모드라 실제 LLM 결과다. 로컬 compose 기본(`AI_SERVICE_MODE=stub`)은 research 스텁의 가짜 결과("가짜 결과입니다" 문구)다. 실제로 돌리는 조건은 `ai-server-design.md` 2.6.3.

**저장 때 cite 재확인** (`SummaryResultHandler`, ai-contract 2.14 C6 · C9 · C10)

- 범위는 실행에 고정한 고른 카드와 그중 비교 · 차트 카드의 원본 표 카드다. 문서는 허용 문서 중 **고른 문서 카드**(`docId` = 문서 번호)의 버전만 범위에 든다. 허용 문서 목록(분석과 같은 캔버스 전체 규칙)에 있어도 고르지 않은 문서는 근거가 아니다. 워커가 돌려준 `meta.usedCardIds` · `expandedSourceCardIds`는 믿지 않고 이 범위로 직접 계산한다.
- `summary.cites[]`: cite가 범위 안(표 셀은 그 카드의 행 · 열, 문서는 고른 문서 카드의 허용 문서 버전, 대시보드는 그 패널 카드, 뉴스 `[news:{articleId}]`는 같은 기사의 고른 뉴스 카드이고 `cardId`가 그 카드(#703))이고 `publishedDate`가 있고 기준 시점 이하인 것만 남긴다. 공시 표 셀 cite는 워커가 보낸 `publishedDate`만 믿지 않고 `tableId` 앞 8자리 접수일도 기준 시점 이하인지 직접 본다(카드 구성 `CardPlanCheck`와 같은 방식. 캔버스 분기를 앞으로 되돌리면(#616) 기준 시점 뒤 접수 표 카드가 캔버스에 있을 수 있다). 문서 cite는 `cardId`도 그 문서를 담은 고른 문서 카드여야 한다(화면의 근거 카드 링크가 다른 카드로 가지 않게).
- `claims[].cites`: 남은 cite만 남긴다. cite를 모두 잃은 주장은 뺀다. 뺀 cite 수는 `droppedCiteCount`.
- `body`에 남은 cite 밖의 cite가 있거나, `meta.usedCardIds`가 고른 카드 밖 · `expandedSourceCardIds`가 범위 밖이면 결과를 저장하지 않는다(agent가 이미 지우므로 계약 어긋남). 결과 저장 실패로 보고 다음 조회에서 다시 시도하다 한도(`app.job.result-save-max-attempts`)에서 작업을 `FAILED`로 둔다.
- `summary.insights[]`(결과 v3, #718): 항목 `{ key, text, cites[] }`마다 `cites`와 `text` 안의 cite를 합쳐 하나 이상이고 **모두** 위에서 남은 근거여야 남는다. 하나라도 어긋나거나 모양이 틀리면(`text`가 비었거나 `cites`가 목록이 아님) **그 항목만** 뺀다. 인사이트는 부가 칸이라 본문과 달리 결과를 실패시키지 않는다. 뺀 항목 수는 research가 `result.meta.droppedInsightCount`에 적는다(v3만. agent가 지운 인사이트 문장 수는 `meta.blankedInsights`). 칸이 없으면 빈 목록, 목록이 아니면 비우고 1로 센다. 인사이트 항목 수는 `droppedCiteCount`에 더하지 않는다.
- `gaps`·`title`은 cite가 없는 칸이라 고치지 않는다. `meta`는 그대로 저장하고(research가 더한 `droppedInsightCount` 포함) 응답에 싣는다.

**저장 때 차트 재확인** (`SummaryCharts`, 설계 7.3 "research가 `charts[]`에 하는 확인")

- 차트 점의 cite는 그 회사 재무제표 셀이라 고른 카드의 행·열과 다를 수 있어 cite 범위로는 보지 않는다. research는 차트를 다시 계산하지 않는다(`build_chart`를 부르지 않는다).
- 아래가 어긋난 차트만 빼고 수를 `droppedChartCount`에 남긴다: 2개 이하(넘는 것부터), 같은 `key`는 하나만, `args.kind`가 차트 프리셋(`kpis` 제외), `args.unit`이 `eok`, `args.company`가 통신 3사이고 결과 회사(`summary.companies`) 안, `spec.labels`가 비지 않은 목록이고 라벨이 모두 기간 모양(`2025`, `2025Q3`)이며 기간 끝이 기준 시점 이하(읽을 수 없는 라벨이 하나라도 있으면 뺀다), 값이 있는 점의 `publishedDate`가 있고 기준 시점 이하.
- 주장을 뺐으면 `claimIndexes`를 남은 주장 순번으로 다시 매기고, 이어진 주장이 모두 빠진 차트는 뺀다.
- `charts`가 목록이 아니면 비우고 1로 센다. job-shell은 차트 칸을 보지 않아, 차트가 틀려도 주장 · 본문은 저장된다.

### 7.10 애널리스트 Agent [제안] (#657)

캔버스에서 IR·뉴스 카드를 포함해 고른 카드로 예측모델(Jupeter)을 돌려 투자의견 · 목표가 방향과 확률, 현재 주가, 아젠다를 담은 요약을 만든다(애널리스트 Agent 카드). 설계와 결정 이유는 `analyst-view.md`, job-shell 호출 계약은 `ai-contract.md` 2.19, 카드는 `canvas.md` D33. research는 결과만 저장하고 캔버스에 쓰지 않는다. 화면이 끝난 뒤 `add_analyst_view`(다시 생성은 `update_analyst_view`)와 근거 선 `add_link`를 한 묶음으로 보낸다(5장). 이 카드는 분석(7.5)과 요약(7.9)의 입력에 쓰지 않는다.

**시작** `POST /api/v1/analyst-views` `{ "canvasId": 5, "selectedCardIds": ["0d9f…", "a12…"], "company": "SKT" }`

| 요청 | 필수 | 설명 |
|---|---|---|
| `canvasId` | ○ | 캔버스. 편집 권한(소유자 · 편집)이 있어야 한다 |
| `selectedCardIds` | ○ | 고른 카드 ID. 1~50개, 중복 없이, 모두 지금 캔버스에 있어야 한다 |
| `company` | ○ | 대상 회사 `SKT` · `KT` · `LGU+`. 예측모델이 한 회사만 받는다. 화면은 고른 IR 카드의 회사를 기본값으로 넣는다(`analyst-view.md` V2) |

- **IR · 뉴스 카드 조건**: 고른 카드에 IR 문서 카드(카드 `docId`가 허용 문서 안에 있고 문서 종류가 `IR`) 또는 뉴스 카드(`docId`가 `news:` + 16자리 16진수)가 1장 이상 있어야 한다. 허용 문서는 기준 시점까지 발행된 것이라 기준 시점 뒤 IR은 세지 않는다. 뉴스 발행일은 agent가 확인한다.
- 기준 시점은 받지 않고 캔버스 분기로 서버가 정한다. 활성 판 · 허용 문서는 분석(7.5)과 같은 규칙으로 시작할 때 고정한다. 판이 없으면 시작하지 않는다(`P005`). 필터 결과가 비어도 전체로 되돌리지 않는다.
- 같은 캔버스 · 같은 카드 집합(순서 무관) · 같은 회사로 끝나지 않은(`QUEUED` · `RUNNING`) 실행이 있으면 새로 만들지 않고 그 `{ jobId, analystViewId }`를 `202`로 돌려준다.
- 보낸 곳(`createdSource`)은 요약(7.9)과 같은 규칙으로 실행에 남긴다.
- 결과는 쌓인다. 끝난 뒤 다시 누르면(다시 생성) 새 실행이 생기고 예전 실행은 남는다.

| 응답 | 상황 |
|---|---|
| `202` + `{ jobId, analystViewId }` | 접수. ai가 거절하면 작업이 `FAILED`, 응답을 못 받으면 `QUEUED`로 두고 다음 작업 조회 때 같은 요청을 다시 보낸다(#64) |
| `400` `C001` | 형식 오류와 아래 메시지 |
| `401` `A002` | 로그인 안 됨 |
| `403` `K001` / `K002` | 캔버스 권한 없음 / 보기 권한 |
| `404` `C002` | 없는 캔버스 |
| `409` `P005` | 활성 재무 데이터 판이 없음 |
| `500` `C999` | 캔버스 분기 형식이 `YYYY년 N분기`가 아님(데이터 오류) |

`400 C001` 메시지(화면이 그대로 보인다):

| 상황 | 메시지 |
|---|---|
| 고른 카드 없음 | 애널리스트 Agent를 실행할 카드를 하나 이상 골라 주세요. |
| 50개 초과 | 한 번에 고를 수 있는 카드는 최대 50개입니다. |
| 중복 | 같은 카드를 두 번 고를 수 없습니다. |
| 캔버스에 없음 | 고른 카드가 캔버스에 없습니다. 캔버스를 새로 고친 뒤 다시 골라 주세요. |
| IR · 뉴스 카드 없음 | 기준 시점 이전에 발행된 IR 또는 뉴스 카드를 함께 골라 주세요. |
| 회사가 3사 밖 | 회사는 SKT, KT, LGU+ 중 하나여야 합니다. |

**목록** `GET /api/v1/analyst-views?canvasId=` — 최근 순. `{ id, jobId, status, asOfDate, company, selectedCardIds, title, opinion, targetDirection, requestedBy, createdSource, createdAt }`. `title`은 `summary.title`, `opinion` · `targetDirection`은 라벨(`BUY` 등)이고 끝나기 전에는 `null`. 결과 본문은 싣지 않는다.

**하나** `GET /api/v1/analyst-views/{id}` — `{ id, canvasId, jobId, status, errorMessage, asOfDate, company, selectedCardIds, requestedBy, createdSource, canvasLastSeq, createdAt, droppedCiteCount, evidenceCards, evidenceLinks, result }`.

- `result`는 계약 2.19의 결과를 아래 재확인을 거친 값이다. 끝나기 전에는 `null`.

```json
{
  "schemaVersion": 1,
  "company": "SKT",
  "opinion": { "label": "BUY", "probs": { "BUY": 0.82, "HOLD": 0.17, "SELL": 0.01 } },
  "targetDirection": { "label": "KEEP", "probs": { "UP": 0.21, "KEEP": 0.74, "DOWN": 0.05 } },
  "currentPrice": { "value": 52300, "unit": "원", "date": "2026-03-31" },
  "agenda": [{ "keyword": "감가상각비", "weight": 0.155 }],
  "evidenceTypes": [{ "type": "segment", "name": "사업부", "prob": 0.69 }],
  "summary": { "title": "B2B 성장 속 비용 관리 주목", "body": "… [doc:41]", "cites": [{ "cite": "[doc:41]", "cardId": "a12…", "publishedDate": "2026-02-10" }] },
  "evidenceCardIds": ["a12…"],
  "meta": { "missingInputs": ["직전 리포트", "잠정실적"], "warnings": [], "skippedCards": [] }
}
```

- 라벨: 투자의견 `BUY` · `HOLD` · `SELL`, 목표가 방향 `UP` · `KEEP` · `DOWN`. 확률은 0~1 소수다. 목표가 금액과 예상 상승률은 싣지 않는다(`analyst-view.md` V6).
- `currentPrice`는 기준 시점 당일까지(이하)의 마지막 종가이고 없으면 `null`(`meta.missingInputs`에 "주가"). 기준 시점은 분기 말일이라 그날 종가를 포함한다.
- `evidenceCards[]` · `evidenceLinks[]`: 실행할 때의 근거 카드 스냅샷과 그 사이 연결. 모양과 대상(고른 카드와 그중 비교 · 차트 카드의 원본 표 카드)은 요약(7.9)과 같다. 화면은 지금 캔버스와 견줘 "근거 바뀜"을 표시한다.
- `droppedCiteCount`: 재확인에서 뺀 cite 수. 끝나기 전에는 `null`.
- 목록 · 하나 모두 캔버스 보기 권한 이상(`K001`), 없는 실행은 `C002`.

진행은 `GET /api/v1/jobs/{jobId}`(캔버스 보기 권한 이상, `AnalystViewJobAccessPolicy`)로 본다.

**저장 때 재확인** (`analyst-view.md` V7, ai-contract 2.14 C6 · C9 · C10)

- `schemaVersion`이 1이고 `company`가 요청과 같으며, `opinion` · `targetDirection`의 라벨이 정해진 값이고 확률이 0~1이어야 한다. 어긋나면 저장하지 않는다. 결과 저장 실패로 보고 다음 조회에서 다시 시도하다 한도(`app.job.result-save-max-attempts`)에서 작업을 `FAILED`로 둔다.
- `summary.cites[]`: 범위(고른 카드와 그중 비교 · 차트 카드의 원본 표 카드) 안이고 `publishedDate`가 기준 시점 이하인 것만 남긴다. 표 셀은 `tableId` 앞 8자리 접수일도 직접 본다. 문서 cite는 고른 문서 카드의 허용 버전이어야 하고 `cardId`가 그 카드여야 한다. 뉴스 cite `[news:{articleId}]`는 같은 `articleId`의 고른 뉴스 카드가 있어야 한다. 뺀 수는 `droppedCiteCount`.
- `summary.body`에 남은 cite 밖의 cite가 있으면 저장하지 않는다(agent가 이미 지우므로 계약 어긋남).
- `currentPrice.date`가 기준 시점 뒤면 `currentPrice`를 `null`로 바꾸고 `meta.warnings`에 남긴다.
- `evidenceCardIds`는 범위 안의 것만 남긴다. `agenda`는 8개, `evidenceTypes`는 3개를 넘는 것부터 뺀다.
- 계약 밖 칸(목표가 금액 · 예상 상승률 등)은 저장하지 않는다. `meta`는 그대로 저장하고 응답에 싣는다.
- 가짜 모드(research `AI_SERVICE_MODE=stub`, job-shell `PIPELINE_MODE=fake`)는 `HOLD` · `KEEP`(확률 균등), `currentPrice: null`, 첫 고른 문서 카드를 근거로 단 한 문장 요약을 돌려준다. 글에 "가짜 결과"라고 적혀 있다.

### 7.11 둘러보기 연간 애널리스트 Agent [제안] (#669)

자료 검색 `둘러보기` 탭의 연간 인사이트에 보여 줄 회사·연도별 애널리스트 Agent 결과. 캔버스 애널리스트 Agent(7.10)가 고른 카드로 그때그때 실행하는 것과 달리, 재무 데이터 적재 뒤 배치와 관리자 실행으로 3사 × 연도 결과를 미리 만들고 둘러보기는 저장된 결과만 읽는다. 결정 이유는 `analyst-view.md` 4장, job-shell 계약은 `ai-contract.md` 2.20, 파이프라인은 ai #670.

**조회** `GET /api/v1/analyst-insights?company=KT&year=2025` — 로그인한 사용자 모두(공용 자료만 쓴 결과). 조회는 새로 만들지 않는다.

| 쿼리 | 설명 |
|---|---|
| `company` | `SKT` · `KT` · `LGU+` |
| `year` | 만드는 연도 중 하나. 기본은 올해 직전 5개 연도(2026년이면 2021~2025, `app.analyst-insight.years`로 바꿀 수 있음) |

```json
{
  "company": "KT", "year": 2025, "status": "READY",
  "analystInsightId": 3, "jobId": 11, "asOfDate": "2025-12-31", "dataVersionId": 9,
  "errorMessage": null, "createdAt": "2026-12-10T03:00:00", "droppedCiteCount": 0,
  "result": {
    "schemaVersion": 1, "company": "KT", "year": 2025,
    "opinion": { "label": "BUY", "probs": { "BUY": 0.8, "HOLD": 0.15, "SELL": 0.05 } },
    "targetDirection": { "label": "UP", "probs": { "UP": 0.6, "KEEP": 0.3, "DOWN": 0.1 } },
    "currentPrice": { "value": 41250, "unit": "원", "date": "2025-12-30" },
    "agenda": [{ "keyword": "B2B", "weight": 0.2 }],
    "evidenceTypes": [{ "type": "segment", "name": "사업부", "prob": 0.69 }],
    "summary": { "title": "…", "body": "… [doc:41]", "cites": [{ "cite": "[doc:41]", "publishedDate": "2025-11-10" }] },
    "evidenceTables": [{ "tableId": "20250314000111:D320000", "rows": [5], "cols": [0] }],
    "meta": { "missingInputs": [], "warnings": [] }
  }
}
```

| `status` | 뜻 | 화면 |
|---|---|---|
| `READY` | 지금 활성 판으로 만든 결과가 있다. `result`가 있다 | 결과를 그린다 |
| `PENDING` | 결과는 없고 만드는 중이다 | "만드는 중" |
| `FAILED` | 결과는 없고 마지막 실행이 실패했다. `errorMessage`가 있다 | 실패 안내. 관리자가 다시 실행할 수 있다 |
| `NONE` | 지금 활성 판으로 만든 실행이 없다(판이 없거나 아직 배치 전) | "준비 중" |

- 기준 시점은 그해 12월 31일이다. 결과는 그날까지 발행된 공용 자료만 쓴다.
- 결과 칸은 7.10과 같고, `year`가 더해지며 카드 ID 대신 근거 표 셀 `evidenceTables[] { tableId, rows, cols }`가 있다. 나중에 캔버스로 끌어 놓을 때 표 카드로 만든다(화면 연결은 후속). 문서 · 뉴스 근거는 `summary.cites`에만 있다.
- 판이 바뀌면 그 판으로 새로 만든다. 새 판의 결과가 생기기 전에는 `NONE` 또는 `PENDING`이다(예전 판 결과로 되돌리지 않는다).

| 오류 | 상황 |
|---|---|
| `400` `C001` | 회사가 3사 밖, 연도가 만드는 연도 밖("연도는 2021~2025 중 하나여야 합니다.") |
| `401` `A002` | 로그인 안 됨 |

**관리자 실행** `POST /api/v1/analyst-insights/runs` `{ "company": "KT", "year": 2025 }`(둘 다 선택, 비우면 3사 × 연도 전체) — 관리자만(`403 A004`). 지금 활성 판으로 만든다. 같은 회사 · 연도 · 판으로 진행 중이거나 성공한 실행이 있으면 건너뛰고, 실패한 것은 새로 만든다. `202` + 새로 시작한 실행 `[{ analystInsightId, jobId, company, year }]`(건너뛴 것은 싣지 않음). 활성 판이 없으면 `409 P005`.

**배치**: 재무 데이터 적재가 새 판을 활성화하면(커밋 뒤) 3사 × 연도를 만든다. 그 사이 다른 판으로 바뀌었으면 만들지 않는다. 기본은 켜져 있고 `app.analyst-insight.auto-generate=false`로 끌 수 있다(#727. #723에서 잠시 껐다가 agent 실제 모드에 연간 파이프라인이 붙어(#670) 다시 켰다). 실패해도 적재 결과에는 영향이 없다.

진행은 `GET /api/v1/jobs/{jobId}`(로그인한 사용자 모두, `AnalystInsightJobAccessPolicy`)로도 볼 수 있다.

**캔버스로 옮기기** `POST /api/v1/analyst-insights/{id}/to-canvas` (#679) — 둘러보기 결과를 캔버스로 끌어 놓을 때 쓴다. AI를 다시 부르지 않고 그 결과를 그 캔버스의 애널리스트 Agent 실행(7.10)으로 복사한다. 화면은 돌려받은 `analystViewId`로 `add_analyst_view`, 함께 놓을 표 카드 `add_card`, 표 → 의견 카드 `add_link`를 **한 묶음**으로 보낸다(5장). 그러면 카드 조회(`GET /api/v1/analyst-views/{id}`) · 다시 생성 · 근거 바뀜 판정이 캔버스에서 실행한 것과 똑같이 동작한다.

```json
{ "canvasId": 5, "cards": [{ "id": "0d9f3c1e-…", "tableId": "20250314000111:D320000", "rows": [5], "cols": [0] }] }
```

| 요청 | 필수 | 설명 |
|---|---|---|
| `canvasId` | ○ | 옮길 캔버스. 편집 권한(소유자 · 편집)이 있어야 한다 |
| `cards[]` | ○ | 함께 놓을 근거 표 카드 0~50장. `id`는 화면이 만든 UUID(서로 다르고 지금 캔버스에 없어야 함), `tableId` · `rows` · `cols`는 결과의 `evidenceTables` 중 같은 표의 셀 안이어야 한다. 화면은 같은 값으로 `add_card`를 보낸다 |

- 결과가 있는(`READY`) 연간 실행만 옮긴다(`409 P006`). 연간 결과의 기준 시점(그해 12월 31일)이 캔버스 기준 시점보다 뒤면 옮기지 않는다(`409 P007`, 캔버스는 기준 시점 이전 자료만 쓴다).
- 만든 캔버스 실행: 회사 · 판 · 허용 문서는 연간 실행 것, 기준 시점은 캔버스 것, 고른 카드는 `cards[].id`, 근거 스냅샷(`evidenceCards`)은 지금 캔버스에 놓을 표 카드를 더한 상태다. 작업은 AI를 부르지 않은 성공 작업(`SUCCEEDED`)으로 남는다.
- 결과는 7.10 모양으로 바꾼다: `year` · `evidenceTables`를 빼고, `evidenceCardIds`는 놓을 표 카드, 표 셀 cite에는 그 셀을 담은 놓을 카드를 `cardId`로 붙인다. 문서 · 뉴스 cite는 놓을 카드가 없어 `cardId` 없이 남는다. `meta.copiedFromInsightId`에 연간 실행 번호를 남긴다.
- 다시 생성(`POST /api/v1/analyst-views`)은 캔버스 규칙 그대로다. 놓은 표 카드만으로는 IR · 뉴스 카드 조건(7.10)에 걸리므로, 다시 생성하려면 IR · 뉴스 카드를 함께 골라야 한다.

| 응답 | 상황 |
|---|---|
| `201` + `{ jobId, analystViewId }` | 옮김 |
| `400` `C001` | 형식 오류, 표 카드 50장 초과 · ID 중복 · UUID 아님 · 이미 캔버스에 있음 · 근거 표 셀 밖 |
| `401` `A002` / `403` `K001` / `403` `K002` | 로그인 안 됨 / 캔버스 권한 없음 / 보기 권한 |
| `404` `C002` | 없는 연간 실행, 없는 캔버스 |
| `409` `P006` / `P007` | 결과 없음 / 캔버스 기준 시점보다 뒤 |

**저장 때 재확인** (`AnalystInsightResultHandler`)

- 핵심 칸(버전 · 회사 · 투자의견 · 목표가 방향 라벨과 확률)은 7.10과 같고, `year`도 실행과 같아야 한다. 어긋나면 저장하지 않는다(다시 시도하다 한도에서 `FAILED`).
- `summary.cites[]`: 문서 cite는 실행의 허용 문서(그 판의 그 회사 공용 문서, 기준 시점 이전), 표 셀 cite는 접수일(앞 8자리) ≤ 기준 시점, 뉴스 cite는 `[news:16자리 16진수]`만 범위 안이다. 대시보드 cite는 받지 않는다. `publishedDate`가 있고 기준 시점 이하여야 한다. 어긋난 cite만 빼고 `droppedCiteCount`에 센다. 본문에 남은 cite 밖의 cite가 있으면 저장하지 않는다.
- `evidenceTables[]`: 표 ID가 `접수번호14자리:표코드` 모양이고 접수일 ≤ 기준 시점, 행 · 열이 비지 않은 0 이상 정수 목록인 것만 남긴다.
- 현재 주가 · 아젠다 · 근거 유형 · 계약 밖 칸은 7.10과 같다.
- 가짜 모드(research 스텁, job-shell `PIPELINE_MODE=fake`)는 중립 투자의견 · 방향, 현재 주가 없음, 첫 허용 문서를 근거로 단 한 문장, 근거 표 셀 없음이다.

### 7.12 보고서 생성 [제안] (#829)

캔버스 헤더의 [생성하기]로, 메모와 이어진 카드 묶음마다 보고서 한 편을 만든다. 설계와 결정 이유는 `docs/ai/agent-report.md`, job-shell 호출 계약은 `ai-contract.md` 2.21. research는 결과만 저장하고 캔버스에 쓰지 않는다. 생성 한 번이 보고서(`report`) 하나와 묶음마다 실행(`report_run`) · 작업 하나를 만든다.

**시작** `POST /api/v1/reports` `{ "canvasId": 5, "bundles": [{ "cardIds": ["m1", "t1", "c1"] }, { "cardIds": ["m2", "d1"] }] }`

| 요청 | 필수 | 설명 |
|---|---|---|
| `canvasId` | ○ | 캔버스. 편집 권한(소유자 · 편집)이 있어야 한다 |
| `bundles` | ○ | 만들 묶음 1~5개. 묶음마다 `cardIds`(그 묶음의 카드 ID 전부) |

- **묶음 다시 계산**: research가 캔버스 스냅샷으로 묶음을 다시 계산하고(`ai-contract.md` 2.21 묶음 규칙), 요청 묶음마다 `cardIds` 집합이 계산한 묶음 하나와 같은지 본다. 같은 묶음의 비교는 정렬한 카드 ID를 줄바꿈으로 이은 글의 SHA-256(묶음 키)으로 한다. 묶음 이름도 research가 계산한다.
- 기준 시점은 받지 않고 캔버스 분기로 서버가 정한다. 허용 문서는 분석(7.5)과 같은 규칙으로 시작할 때 고정한다. 필터 결과가 비어도 전체로 되돌리지 않는다.
- **판이 없어도 시작한다.** 애널리스트 Agent(7.10)의 `409 P005`와 다르다. 그때 허용 문서는 업로드 문서뿐이고, 보고서의 참고 의견 칸이 `NO_DATA_VERSION`이 된다.
- 같은 캔버스에서 같은 묶음 키 집합(순서 무관)으로 끝나지 않은(`QUEUED` · `RUNNING`) 실행이 있는 보고서가 있으면 새로 만들지 않고 그 보고서의 응답을 `202`로 돌려준다.
- 보낸 곳(`createdSource`)은 요약(7.9)과 같은 규칙으로 남긴다.
- 결과는 쌓인다. 끝난 뒤 다시 누르면 새 보고서가 생기고 예전 보고서는 남는다.

| 응답 | 상황 |
|---|---|
| `202` + `{ reportId, runs: [{ runId, jobId, bundleIndex }] }` | 접수. `runs`는 요청 묶음 차례(`bundleIndex` 0부터). ai가 거절하면 그 작업만 `FAILED` |
| `400` `C001` | 형식 오류와 아래 메시지 |
| `401` `A002` | 로그인 안 됨 |
| `403` `K001` / `K002` | 캔버스 권한 없음 / 보기 권한 |
| `404` `C002` | 없는 캔버스 |
| `500` `C999` | 캔버스 분기 형식이 `YYYY년 N분기`가 아님(데이터 오류) |

`400 C001` 메시지(화면이 그대로 보인다):

| 상황 | 메시지 |
|---|---|
| 묶음 0개 또는 5개 초과 | 보고서를 만들 묶음을 1~5개 골라 주세요. |
| 같은 묶음 두 번 | 같은 묶음을 두 번 고를 수 없습니다. |
| 계산한 묶음과 다름(카드 · 선이 바뀜, 근거 카드 없는 덩어리 포함) | 캔버스가 바뀌었습니다. 새로 고친 뒤 다시 골라 주세요. |

**목록** `GET /api/v1/reports?canvasId=` — 최근 순. `{ reportId, createdAt, requestedBy, createdSource, runs: [{ runId, status, bundleName, title }] }`. `title`은 결과의 `report.title`이고 끝나기 전에는 `null`. 결과 본문은 싣지 않는다.

**하나** `GET /api/v1/reports/{reportId}` — `{ reportId, canvasId, asOfDate, canvasLastSeq, createdAt, requestedBy, createdSource, runs: [{ runId, jobId, status, errorMessage, bundleIndex, bundleName, bundleCardIds, result }] }`.

- `runs`는 `bundleIndex` 차례다. `status`는 작업 상태(`QUEUED` · `RUNNING` · `SUCCEEDED` · `FAILED`)이고 `errorMessage`는 `FAILED`일 때 작업의 사용자 문구다.
- `result`는 계약 2.21 결과의 `{ schemaVersion, report, meta }`를 아래 재확인을 거친 값이다. 끝나기 전에는 `null`.
- 목록 · 하나 모두 캔버스 보기 권한 이상(`K001`), 없는 보고서는 `C002`.

진행은 `GET /api/v1/jobs/{jobId}`(캔버스 보기 권한 이상, `ReportJobAccessPolicy`)로 본다.

**저장 때 재확인** (`ReportResultHandler`)

- `schemaVersion`이 1이 아니거나, `report.bundle.cardIds`가 실행의 묶음과 다르거나, 블록(`cardId`, `calc`의 `inputs[].cardId`) · `appendix` · `basis` · `aiCards`의 `cardId`가 묶음 밖이면 저장하지 않는다. 결과 저장 실패로 보고 다음 조회에서 다시 시도하다 한도(`app.job.result-save-max-attempts`)에서 작업을 `FAILED`로 둔다.
- `opinions[]`는 계약 칸만 남긴다: `company` · `status` · `opinion` · `targetDirection` · `agenda` · `model` · `message` · `currentPrice` · `evidenceTypes` · `missingInputs`(뒤의 셋은 #846). 목표가 금액 · 예상 상승률 같은 그 밖의 칸은 지우고 저장한다(`analyst-view.md` V6). `currentPrice`는 기준 시점의 실제 주가이며 목표가가 아니다.
- `schemaVersion` · `report` · `meta` 밖의 최상위 칸은 버린다. 숫자는 다시 계산하지 않는다(agent의 확인 단계가 한다).

## 8. 코드와의 대응

| 규약 | 코드 |
|---|---|
| 1.2 응답 형식, 1.3 목록 | `libs/backend-common`의 `response` |
| 2 에러 코드 | `libs/backend-common`의 `exception.ErrorCode`, `GlobalExceptionHandler` |
| 3 인증·사용자 | `services/auth`의 `user`, `libs/backend-common`의 `auth` |
| 4·5 캔버스와 실시간 | `services/canvas`의 `canvas`, `global.config.WebSocketConfig` |
| 6.1 공시·재무 조회 | `services/research`의 `filing`, `dashboard`, `infra.retrieval` |
| 7.2 작업 상태 | `services/research`의 `job` |
| 7.3 문서 | `services/research`의 `document` |
| 7.4 데이터 적재 | `services/research`의 `datasync` |
| 7.5 분석, 7.6 질문 생성, 7.8 예측 평가 | `services/research`의 `analysis`, `prediction` |
| 7.7 프롬프트 카드 구성 | `services/research`의 `cardplan` |
| 7.9 요약 | `services/research`의 `summary` |
| 7.10 애널리스트 Agent | `services/research`의 `analystview` |
| 7.11 둘러보기 연간 애널리스트 Agent | `services/research`의 `analystinsight` |
| 7.12 보고서 생성 | `services/research`의 `report` |

## 9. 프론트 명세와 다른 것

2026-12-07에 코드와 `docs/frontend/api-spec.md`를 비교했다(develop `12a32fe` 이후). 문서 응답의 `documentKey`(#399)는 양쪽에 있어 차이에서 뺐다. 화면이 지금 부르는 API는 모두 backend에 있다. 회사 재무 차트(`POST /dashboard/charts`, 화면 명세 4.5)는 #456에서 양쪽 명세를 함께 맞춰 차이가 없다.

**backend에 있는데 프론트 명세와 다른 것**

| API | 프론트 명세 | backend |
|---|---|---|
| `GET /filings/tables` (주석 번호로 찾기) | 아직 없음. 결과가 없으면 `data: null` | 있음(#418). 연결·별도(`basis`)가 필수이고, 결과는 목록이며 없으면 빈 목록 |
| `GET /documents/{id}/units`, `/units/{unitId}` | "backend 추가 예정"으로 정의됨(5.1). 목록 항목 `{ unitId, page, title, preview }`(`preview`는 앞 120자) | 있음(#436). 목록 항목은 `{ unitId, title, page }`로 **`preview`가 없다**. 본문 `{ unitId, title, page, text, tableIds }`는 같다 |
| `GET /filings/document-tables/{tableId}` | 없음 | 있음(#436) |
| 정정된 표의 응답 | 정해야 할 것으로 남아 있음 | `410 F001` |

**프론트 명세에만 있고 backend에 없는 것**

| API | 상태 |
|---|---|
| `GET /insights` (3사 비교 AI 분석) | MVP 밖(#323) |
| `GET /canvases/{id}/card-tags`, `GET /canvases/{id}/evidence` | 만들기로 한 이슈가 없음 |
| `GET /deliverables` | 화면에서 쓰지 않음 |

## 10. 정해야 할 것

| 항목 | 관련 | 제안 | 결정할 곳 |
|---|---|---|---|
| 평가의 동기·비동기 | 7.8 | **결정**(#289): 비동기 작업(`EVALUATION`). 리포트 PDF를 읽고 LLM을 불러 수십 초가 걸린다 | #289 |
| 업로드 허용 형식, 업로드 문서 정책 | 6, 7.3 | 허용 형식은 파서 지원 형식으로 임시 제한(#111). 보관·삭제·만료는 미정 | `AGENTS.md` 7장 |
| 액세스 토큰 만료 시간 | 3.2 | **결정**: 1시간(설정으로 조정) | #34 |
| 리프레시 토큰 | 3.2, 3.7 | **결정 변경(#541)**: 기본 14일, 한 번 쓰면 교체(1분 유예, 그 뒤 재사용은 그 로그인 전체 폐기, #920), 강퇴 때 모두 폐기. 예전 결정은 MVP 제외(#34). 웹 화면도 만료되면 재발급받아 로그인을 유지한다(#858) | #34, #541, #858 |
| 최초 관리자 계정, 회원가입 | 3.2~3.4 | **결정**(2026-11-27): 회원가입은 누구나(역할 `USER`), 첫 관리자는 배포 시 환경변수로 시드. (이전 제안 "회원가입 MVP 제외"는 기획에서 정한 것이 아니어서 바꿈) | #133 |
| 회원가입 응답, 비밀번호 규칙 | 3.3 | **결정**: 비밀번호 8자 이상, 72바이트 이하(#133). **변경**(2026-11-30): 가입은 승인 대기로 저장하고 토큰을 주지 않음(이전: 바로 로그인) | #133, #228 |
| 사용자 관리 API | 3 | 회원가입이 생겨 관리자용 생성은 필요 없어짐(#133). **결정**(2026-11-30): 관리자의 회원 목록 · 승인 대기 목록 · 승인 추가(3.6). **결정**(2026-12-07): 거절 · 강퇴 추가, 둘 다 재신청 가능(3.6). 삭제 · 역할 변경은 MVP 밖 | #133, #228, #515 |
| 에러 코드 접두사 | 2 | 표대로 (`C`, `J`, `A`, `K`, `S`) | 이 문서 |
| 작업 폴링 간격 | 7.2 | 2초, 1분 넘게 `RUNNING`이면 5초 | 이 문서 |

## 11. 기술 선정: 실시간 전달 방식

> 결정: **편집 저장은 HTTP, 다른 사람의 변경·커서·접속자는 WebSocket(STOMP)**. (2026-11-26, #83)

### 11.1 요구사항

| # | 요구사항 | 근거 |
|---|---|---|
| R1 | 다른 사람이 카드를 옮기거나 메모를 고치면 바로 보인다 | 실시간 동시 편집을 MVP에 포함 |
| R2 | 다른 사람의 커서가 바로 보인다. 사람마다 초당 최대 20번 움직임 | 커서 공유를 MVP에 포함 |
| R3 | 커밋된 변경만 전달하고, 놓친 변경은 `seq`로 알아채 다시 받는다 | 5.2, 5.4 |
| R4 | 권한(소유자·편집·보기)을 연결할 때와 메시지마다 확인하고, 공유가 풀리면 바로 막는다 | 4장 |
| R5 | 기존 인증(JWT)을 쓰고 토큰을 주소에 넣지 않는다 | 3장, 로그 노출 방지 |
| R6 | 배포 환경에서 동작한다: backend 파드 1개, Ingress(nginx, TLS), 경로 `/api` | `infra/k8s` |
| R7 | 지금 스택을 유지한다: Spring MVC(서블릿). WebFlux로 바꾸지 않는다 | `backend/AGENTS.md` 1번 |

### 11.2 후보

| 후보 | 동작 |
|---|---|
| A. WebSocket + STOMP | 연결 하나로 양방향. STOMP로 구독 주소(목적지)와 메시지 형식을 정한다 |
| A'. WebSocket 직접 | 연결 하나로 양방향. 메시지 형식·구독·라우팅을 직접 만든다 |
| B. SSE (Server-Sent Events) | 서버 → 화면 한 방향 스트림(HTTP 응답을 열어 둠) |
| C. 짧은 폴링 | 화면이 N초마다 `GET /canvases/{id}/events?after={seq}` |
| D. 긴 폴링 | 서버가 새 변경이 생길 때까지 요청을 붙잡았다가 응답 |

### 11.3 비교

| 기준 | A. WebSocket+STOMP | B. SSE | C. 짧은 폴링 | D. 긴 폴링 |
|---|---|---|---|---|
| R1 변경 반영 지연 | 거의 즉시 | 거의 즉시 | 평균 N/2초 (1초 주기면 최대 1초) | 거의 즉시 |
| R2 커서 (화면 → 서버, 초당 20번) | 같은 연결로 보냄 | 한 방향이라 커서마다 HTTP 요청이 따로 필요 (사람마다 초당 20번) | 불가에 가까움 | 불가에 가까움 |
| R3 놓친 변경 | `seq` 확인 후 재조회 (직접 구현) | `Last-Event-ID`로 이어받기 기본 제공 | `after={seq}`로 자연스러움 | `after={seq}`로 자연스러움 |
| R4 권한 회수 | 서버가 구독을 찾아 끊음. 구독·보내기마다 인터셉터로 확인 | 서버가 연결을 찾아 끊음 | 매 요청 확인 (자동) | 매 요청 확인 (자동) |
| R5 인증 | 브라우저 WebSocket은 헤더 불가 → STOMP `CONNECT` 헤더로 토큰 전달 (표준 방식) | 브라우저 `EventSource`는 헤더 불가 → fetch 기반 라이브러리 필요 | 일반 헤더 | 일반 헤더 |
| R6 Ingress(nginx) | 업그레이드 기본 지원. 60초 무응답 끊김 → 10초 하트비트로 해결 (Ingress 설정 변경 없음) | 버퍼링 끔(응답 헤더), 60초 → 핑으로 해결 | 신경 쓸 것 없음 | 타임아웃보다 짧게 대기 |
| R7 Spring MVC | `spring-boot-starter-websocket` (Boot 관리) | `SseEmitter` (기본 포함) | 기본 | 비동기 요청 |
| 구현 양 (서버) | 중간: 설정, 인터셉터, 구독 관리 | 작음~중간 | 가장 작음 | 중간 |
| 구현 양 (화면) | STOMP 라이브러리, 재연결 | 라이브러리, 자동 재연결 | 가장 작음 | 요청 반복 |
| 파드를 여러 개로 늘릴 때 | 파드 간 메시지 공유 필요 (외부 브로커 또는 DB 알림) | 같음 | 필요 없음 (DB만 봄) | 같음 |
| 부하 (사용자 20명) | 연결 20개, 변경·커서 있을 때만 전송 | 연결 20개 + 커서용 HTTP 요청 다수 | 변경이 없어도 초당 20번 DB 조회 (1초 주기) | 연결 20개 |

### 11.4 선정 이유

1. **커서 공유(R2)가 결정적이다.** 커서는 화면에서 서버로 자주 보내는 짧은 메시지다. SSE·폴링은 서버 → 화면 한 방향이라, 커서를 보내려면 움직일 때마다 HTTP 요청을 따로 만들어야 한다. WebSocket은 이미 열린 연결 하나로 보내고 받는다.
2. **편집 저장은 HTTP로 남긴다.** 저장에는 트랜잭션, `requestId` 재전송, 글 충돌(409) 응답이 필요하다. HTTP 요청 하나에 성공·실패가 바로 돌아와야 재전송 규칙(5.2)이 단순하다. WebSocket으로 저장까지 하면 요청-응답 짝 맞추기, 실패 재시도, 순서 보장을 직접 만들어야 한다.
3. **STOMP를 쓴다 (WebSocket 직접이 아니라).**
   - 캔버스별 구독 주소(`/topic/canvases/{id}/…`), 나에게만 오는 알림(`/user/queue/…`)을 Spring이 기본으로 제공한다.
   - 인증을 `CONNECT` 헤더로 넘기는 방식이 정해져 있어 토큰을 주소에 넣지 않아도 된다(R5).
   - 구독·보내기마다 권한을 확인하는 지점(채널 인터셉터)이 있다(R4).
   - 하트비트가 프로토콜에 있어 Ingress 60초 끊김을 설정 변경 없이 피한다(R6).
   - 메시지 형식·라우팅·하트비트를 직접 만들 필요가 없다.
4. **Spring MVC를 그대로 쓴다(R7).** `spring-boot-starter-websocket`은 Spring Boot가 버전을 관리하고 서블릿 스택에서 동작한다.

**고르지 않은 이유**

| 후보 | 이유 |
|---|---|
| B. SSE | 서버 → 화면만 필요했다면 가장 단순했다. 커서 공유가 들어오면서 화면 → 서버 경로를 따로 둬야 해서 탈락 |
| C. 짧은 폴링 | 반영이 최대 N초 늦어 동시 편집 느낌이 나지 않고 커서 공유가 사실상 불가. 변경이 없어도 DB를 계속 조회 |
| D. 긴 폴링 | 지연은 줄지만 구현 복잡도는 SSE와 비슷하고, 커서 공유 문제는 그대로 |
| A'. WebSocket 직접 | 구독·라우팅·인증·하트비트를 직접 만들어야 한다. STOMP가 이미 해결한 것을 다시 만드는 셈 |

### 11.5 결과와 주의할 점

- backend 의존성: `spring-boot-starter-websocket` (Boot BOM 관리, 버전 표기 없음).
- 화면 의존성: STOMP 클라이언트(`@stomp/stompjs` 7.5.0).
- 메시지 브로커: 지금은 canvas 서버 안 메모리 브로커(simple broker). 배포 매니페스트 [`infra/k8s/canvas.yaml`](../../infra/k8s/canvas.yaml)은 `replicas: 2`이며, canvas용 HPA(HorizontalPodAutoscaler)가 없어 접속자 수에 따른 자동 확장은 구성돼 있지 않다(`infra/k8s/`의 HPA는 retrieval용 `retrieval-hpa.yaml`뿐이다). 파드 수 변경은 인프라 담당자가 `replicas`를 수정해 배포하는 수동 작업이다.
- **다중 파드 전달은 Kafka로 중계한다 (결정: #226).** #201의 Kafka 인프라를 사용하고 #213의 공통 연동 기반 위에 구현한다. Kafka는 canvas 파드 사이 메시지를 중계하고, 화면과의 WebSocket·STOMP 규약(5.5, 5.6)은 유지한다. 선택 이유와 후속 범위는 [`canvas.md` 11장](canvas.md#11-다중-파드-실시간-전달은-kafka로-중계-226)에 기록한다.
- **파드 간 중계를 구현했다 (#294).** canvas에 `KAFKA_BOOTSTRAP_SERVERS`가 있으면 변경·커서·접속자·권한 회수를 다른 파드의 구독자에게도 전달하고, 처음 받는 접속자 목록은 모든 파드를 합친다. 주소가 없으면 예전처럼 파드 하나로 동작한다. 화면과의 주소·메시지 규약(5.5, 5.6)은 바뀌지 않는다. 설계는 `canvas.md` 11.1, 배포에 필요한 토픽·환경변수·`replicas`는 11.2. 자동 확장과 확장 기준은 #295.
- **롤링 배포 중에는 예전 파드와 새 파드가 함께 실행된다.** `canvas.yaml`은 `strategy`를 `RollingUpdate`, `maxSurge: 0`, `maxUnavailable: 1`로 둔다. 그래서 파드를 더 띄우지 않고 2개 중 1개씩 내리고 새로 올린다. 배포하는 동안 예전 파드 1개와 새 파드 1개가 함께 돌고, 구독자가 두 파드(서로 다른 코드 버전)에 나뉜다. 중계가 켜져 있으면 이 구간에도 두 파드의 구독자가 서로의 변경·커서·접속자·권한 회수를 받는다. 중계가 꺼진 배포(주소 없음)에서는 전달되지 않을 수 있다. 또 한 번에 1개씩 내려가므로 배포 중에는 파드 1개가 모든 연결을 잠시 받는다.
- 배포(롤링 업데이트)·재시작 때 연결이 끊긴다. 화면이 다시 연결하고 캔버스를 다시 조회하므로 상태는 잃지 않는다. 커서·접속자는 다시 연결되면 새로 채워진다.
- Ingress 설정(infra)은 바꾸지 않는다. 하트비트(10초)가 nginx 기본 타임아웃(60초)보다 짧기 때문이다. 하트비트를 늘리려면 Ingress 타임아웃도 같이 늘려야 한다.

### 11.6 다시 볼 시점

| 시점 | 확인할 것 |
|---|---|
| canvas 파드를 3개 이상으로 늘리기 전 | 확장 기준과 배포 환경 부하 테스트 결과(`canvas.md` 15장, #295) |
| 커서 메시지 때문에 서버 부하가 눈에 띌 때 | 보내기 간격(50ms)을 늘리거나 서버에서 묶어 보내기 |
| 글자 단위 공동 편집을 넣을 때 | 글 버전 충돌(409) 방식 대신 OT·CRDT 같은 병합 방식 검토 |
