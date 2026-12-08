# Backend 패키지 구조

Gradle 멀티 모듈이다. Gradle 루트(저장소 루트)에는 공통 빌드 설정만 두고, 코드는 모두 모듈에 둔다.
각 서비스는 base 패키지 아래를 기능(도메인) 단위로 나누고, 각 기능은 동일한 계층 구조를 따른다.

## 모듈 목록

```
backend-common  com.telescope.common    libs/backend-common  서비스들이 함께 쓰는 응답/예외 처리, 검증, JWT 검증, 보안 설정, 공통 Entity
auth            com.telescope.auth      services/auth        auth 서비스
canvas          com.telescope.canvas    services/canvas      canvas 서비스
research        com.telescope.research  services/research    research 서비스 (Flyway 마이그레이션 포함)
```

## 패키지 목록

```
com.telescope.auth
└── user                    사용자, 로그인과 JWT 발급

com.telescope.canvas
├── canvas                  캔버스, 공유 권한, 편집 이벤트, 실시간 전달
├── global                  canvas 서비스 설정 (WebSocket)
└── infra
    └── auth                auth 서비스 호출

com.telescope.research
├── global                  research 서비스 설정 (스케줄러)
├── document                문서 자료 관리
├── job                     비동기 작업(자료 준비/분석/예상 질문/카드 구성/평가/적재) 상태 관리
├── datasync                외부 데이터 수집·동기화
├── filing                  공시 표 조회·검색 (retrieval 호출)
├── dashboard               재무 지표 조회 (retrieval 호출)
├── analysis                문서 분석 결과 관리
├── prediction              예상 질문 생성과 사후 평가(#289)
├── chat                    채팅
└── infra                   외부 시스템 접근 인터페이스
    ├── python              Python(AI) 서버 연동 (docs/backend/ai-contract.md)
    ├── retrieval           공시 표·재무 지표 HTTP 조회. 인터페이스 RetrievalClient
    ├── storage             파일 저장소 연동 (docs/backend/file-storage.md)
    ├── ai                  LLM 등 AI 연동
    └── canvas              canvas 서비스 호출(권한 확인, 분석용 캔버스 상태). 인터페이스 CanvasClient
```

`global`, `infra`를 제외한 각 기능 패키지는 아래 계층 구조를 동일하게 갖는다.

```
<기능>
├── controller
├── service
├── repository
├── entity
└── dto
```

## 규칙

- Controller는 DTO만 주고받고 Entity를 외부에 노출하지 않는다.
- 기능 간 호출은 Service를 통해서만 한다. 다른 기능의 Repository를 직접 참조하지 않는다.
- 외부 시스템(Python, 파일, LLM, 다른 backend 서비스)은 `infra`의 인터페이스로만 접근한다. 기능 패키지는 구현체가 아니라 인터페이스에 의존한다.

## 결정 기록

### B1. canvas 서비스 호출 인터페이스는 `infra/canvas`에 둔다 (#241)

- 문제: 인터페이스(`CanvasAccessClient`)가 처음 쓴 기능인 `document/service`에 있었다. 분석(#218)도 권한 확인과 캔버스 상태가 필요한데, 그대로 쓰면 analysis가 document 패키지에 기댄다.

| 후보 | 판단 |
|---|---|
| **(a) 인터페이스를 `infra/canvas/CanvasClient`로 옮기고 document·analysis가 함께 쓴다** (선택) | 위 규칙과 맞고, ai 호출(`infra/python/PythonAiClient`)과 같은 방식이다. 인증·시간 제한·오류 변환이 한 곳에 있다 |
| (b) document에 두고 analysis가 `DocumentService`를 거쳐 호출한다 | 문서 기능이 캔버스 호출 창구가 되어 책임이 어긋난다 |
| (c) analysis에 인터페이스를 하나 더 만든다 | 같은 canvas 서비스를 부르는 인터페이스와 오류 처리가 두 곳이 된다 |

- 구현체 이름도 `HttpCanvasClient`로 맞췄다. 동작은 바꾸지 않았다(문서의 권한 확인 그대로).
- 캔버스 상태(`snapshot`)는 `infra/canvas/CanvasSnapshotResponse`로 받는다. 분석 요청의 `AnalysisRequest.CanvasSnapshot`(`infra/python`)으로 옮겨 담는 일은 분석 서비스(#218)가 한다. `infra/canvas`가 `infra/python`에 기대지 않게 하려는 것이다.
- 카드·연결은 모양을 canvas 서비스가 정하므로 `Map` 그대로 담고 해석하지 않는다.
- 오류: canvas가 준 `403 K001`·`404 C002`는 그대로 전하고, 그 밖의 실패(시간 초과·`5xx`·빈 응답)는 `500 C999`로 막는다(권한 확인과 같은 기준).

### B2. 공시·재무 조회는 `infra/retrieval`의 HTTP 클라이언트를 쓴다 (#266)

- `filing`·`dashboard`는 `DataSyncService.activeVersion()`으로 요청마다 활성 판을 한 번 고른다. 조회 트랜잭션이 끝난 뒤 `RetrievalClient`를 호출한다.
- 일반 HTTP 조회라 채팅용 `infra/ai`(Spring AI, MCP)와 분리한다. backend는 DuckDB를 열지 않고 `{ id, duckdbPath }`를 전달한다.
- 실제 구현은 `HttpRetrievalClient`, 미설정 구현은 `RetrievalClientStub`이다. 미설정·연결 장애에서는 `503 F002`를 반환하며 가짜 자료나 다른 판으로 대체하지 않는다.
- 연구용 공통 비율 계산은 후속으로 분리한다. 이번에는 retrieval 원본 값·기존 파생 계산·근거만 전달한다. 계약과 미지원 범위는 [공시·재무 조회](filing.md)를 따른다.

## 보류

- (해결, #135) 데이터 적재 스케줄러는 Spring `@Scheduled`로 정했다. `datasync.service.DataSyncScheduler`, 설계는 `docs/backend/datasync.md`.
