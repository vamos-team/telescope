# ERD — 엔티티 정리

> 기준은 Flyway 마이그레이션(`services/research/src/main/resources/db/migration`)이다. 이 문서와 마이그레이션이 다르면
> 마이그레이션이 맞고 이 문서를 고친다. 테이블은 서비스별 스키마에 있다(#193): `users`·`login_attempt`는 `auth`,
> 캔버스 테이블 7개는 `canvas`, 나머지는 `app`. 서비스를 넘는 외래키는 두지 않는다.
> 이 문서는 PostgreSQL(backend가 쓰는 운영 데이터)만 다룬다. DuckDB(재무 수치)와 ChromaDB(문서 검색)는
> backend가 열지 않으며, 여기에는 "어느 버전을 썼는가" 같은 메타데이터만 남긴다.

## 1. 한눈에 보기

엔티티 25개, 도메인 9개.

| 도메인 | 엔티티 | 한 줄 역할 |
|---|---|---|
| user | `User`, `LoginAttempt` | 로그인 사용자와 역할(ADMIN/USER). 결과의 소유자. 사번별 로그인 실패 횟수·잠금 |
| document | `Document`, `DocumentVersion`, `DocumentPreparationResult` | 문서(공시, IR, 리포트, 뉴스, 예산서)와 그 버전, 업로드 문서의 파싱 결과 |
| job | `Job` | 오래 걸리는 작업(자료 준비, 분석, 예측)의 상태. 폴링 대상 |
| datasync | `DataSyncRun`, `DataVersion`, `DataVersionDocument` | 재무 데이터(DuckDB)·공용 문서 적재 이력과 데이터 버전, 판에 들어간 공용 문서 목록 |
| analysis | `AnalysisRun`, `AnalysisRunDocument` | 분석 실행(입력 스냅샷 + 결과 JSON), 사용 문서 스냅샷 |
| prediction | `PredictionRun`, `EvaluationRun` | 애널리스트 질문 예측(결과 포함), 사후 평가(#289) |
| summary | `SummaryRun` | 캔버스 AI 요약 실행(고른 카드·지시·캔버스 스냅샷 + cite를 다시 확인한 결과, #630) |
| analystinsight | `AnalystInsightRun` | 둘러보기 연간 애널리스트 Agent 실행(회사·연도·기준 시점·판 + 다시 확인한 결과, #669) |
| analystview | `AnalystViewRun` | 캔버스 애널리스트 Agent 실행(고른 카드·대상 회사·캔버스 스냅샷 + 다시 확인한 결과, #657) |
| chat | `ChatSession`, `ChatMessage` | 대화와 메시지 |
| canvas | `Canvas`, `CanvasShare`, `CanvasCard`, `CanvasLink`, `CanvasMapping`, `CanvasEvent`, `CanvasRequest` | 협업 캔버스, 공유 권한, 카드·연결 상태, 편집 이벤트 기록 |

MVP에서 제외한 것: 팀 단위 프로필(설정), 팀 개념(`Team`), 콜백(작업 상태는 폴링), 사내 SSO.

## 2. 관계도

> `Job`은 공통 테이블이지만 대상을 범용으로 가리키지 않는다. 자료 준비/분석/예측/데이터 적재를 시작하는
> 쪽(`DocumentVersion`/`AnalysisRun`/`PredictionRun`/`DataSyncRun`)이 각자 `jobId` FK로 `Job`을 가리키는
> 일대일 관계로 통일했다. `jobType`은 조인용이 아니라 필터링·표시용 메타데이터로만 쓴다.
>
> 관계 표기: 대상(`DocumentVersion`/`AnalysisRun`/`PredictionRun`)은 `jobId`로 `Job`을 반드시 하나 가진다.
> 반대로 `Job` 하나는 세 대상 중 **`jobType`에 맞는 정확히 하나**에만 연결된다(나머지 둘에는 연결되지 않는다).
> Mermaid로는 "셋 중 하나만"을 표현할 수 없어서 `Job` 쪽을 선택(`o|`)으로 표시하고 이 규칙은 서버가 검증한다.

```mermaid
erDiagram
    USER {
        bigint id PK
        string employeeNo
        string passwordHash
        string name
        string dept
        string job
        string role
        string status
        datetime removedAt
        datetime reappliedAt
    }

    DOCUMENT {
        bigint id PK
        string company
        string documentType
        string title
        string documentKey
    }
    DOCUMENT_VERSION {
        bigint id PK
        bigint documentId FK
        bigint jobId FK
        bigint uploadedBy FK
        bigint canvasId FK
        int versionNo
        date publishedDate
        string source
        string fileStorageKey
        string docVersion
        string sha256
    }
    DOCUMENT_PREPARATION_RESULT {
        bigint id PK
        bigint documentVersionId FK
        jsonb result
    }
    DOCUMENT ||--o{ DOCUMENT_VERSION : "has"
    USER ||--o{ DOCUMENT_VERSION : "uploads"
    DOCUMENT_VERSION ||--o| DOCUMENT_PREPARATION_RESULT : "parsed into"

    JOB {
        bigint id PK
        string jobType
        string status
        string externalJobId
        string errorMessage
        datetime startedAt
        datetime finishedAt
        int resultSaveFailures
    }
    JOB ||--o| DOCUMENT_VERSION : "자료 준비 작업"

    DATA_SYNC_RUN {
        bigint id PK
        string source
        bigint jobId FK
        bigint requestedBy FK
        jsonb warnings
        jsonb documents
    }
    DATA_VERSION {
        bigint id PK
        bigint dataSyncRunId FK
        boolean isActive
        string filePath
        string embed
    }
    DATA_VERSION_DOCUMENT {
        bigint id PK
        bigint dataVersionId FK
        bigint documentVersionId FK
        date validTo
    }
    DATA_SYNC_RUN ||--o{ DATA_VERSION : "produces"
    DATA_VERSION ||--o{ DATA_VERSION_DOCUMENT : "includes"
    DOCUMENT_VERSION ||--o{ DATA_VERSION_DOCUMENT : "공용 문서"
    JOB ||--o| DATA_SYNC_RUN : "적재 작업"
    USER |o--o{ DATA_SYNC_RUN : "requests (예약 실행은 없음)"

    ANALYSIS_RUN {
        bigint id PK
        bigint canvasId
        bigint canvasLastSeq
        json canvasSnapshot
        json canvasWarnings
        date asOfDate
        bigint dataVersionId FK
        bigint jobId FK
        bigint requestedBy FK
        string userInput
        json result
        int droppedCiteCount
    }
    ANALYSIS_RUN_DOCUMENT {
        bigint id PK
        bigint analysisRunId FK
        bigint documentVersionId FK
        string role
    }
    ANALYSIS_RUN ||--o{ ANALYSIS_RUN_DOCUMENT : "snapshots"
    DOCUMENT_VERSION ||--o{ ANALYSIS_RUN_DOCUMENT : "referenced by"
    JOB ||--o| ANALYSIS_RUN : "분석 작업"
    USER ||--o{ ANALYSIS_RUN : "requests"
    DATA_VERSION ||--o{ ANALYSIS_RUN : "재무 데이터 버전"

    PREDICTION_RUN {
        bigint id PK
        bigint analysisRunId FK
        date asOfDate
        bigint jobId FK
        bigint requestedBy FK
    }
    EVALUATION_RUN {
        bigint id PK
        bigint analysisRunId FK
        bigint predictionRunId FK
        string quarter
        date windowFrom
        date windowTo
        date asOfDate
        bigint dataVersionId FK
        bigint jobId FK
        bigint requestedBy
        json result
    }
    ANALYSIS_RUN ||--o{ PREDICTION_RUN : "based on"
    PREDICTION_RUN ||--o{ EVALUATION_RUN : "evaluated by"
    ANALYSIS_RUN ||--o{ EVALUATION_RUN : "평가 목록"
    DATA_VERSION ||--o{ EVALUATION_RUN : "재무 데이터 버전"
    JOB ||--o| PREDICTION_RUN : "예측 작업"
    JOB ||--o| EVALUATION_RUN : "평가 작업"
    USER ||--o{ PREDICTION_RUN : "requests"

    SUMMARY_RUN {
        bigint id PK
        bigint canvasId
        date asOfDate
        bigint dataVersionId FK
        json selectedCardIds
        bigint jobId FK
        bigint requestedBy
        string createdSource
        json result
    }
    DATA_VERSION ||--o{ SUMMARY_RUN : "재무 데이터 버전"
    JOB ||--o| SUMMARY_RUN : "정리 작업"

    ANALYST_VIEW_RUN {
        bigint id PK
        bigint canvasId
        date asOfDate
        bigint dataVersionId FK
        string company
        json selectedCardIds
        bigint jobId FK
        bigint requestedBy
        string createdSource
        json result
    }
    DATA_VERSION ||--o{ ANALYST_VIEW_RUN : "재무 데이터 버전"
    JOB ||--o| ANALYST_VIEW_RUN : "애널리스트 Agent 작업"

    CHAT_SESSION {
        bigint id PK
        bigint userId FK
        string title
    }
    CHAT_MESSAGE {
        bigint id PK
        bigint chatSessionId FK
        string role
        string content
    }
    USER ||--o{ CHAT_SESSION : "owns"
    CHAT_SESSION ||--o{ CHAT_MESSAGE : "contains"

    CANVAS {
        bigint id PK
        string name
        string quarter
        bigint ownerId FK
        bigint lastSeq
        bigint lastEditedBy FK
        datetime lastEditedAt
        datetime deletedAt
        string createdSource
    }
    CANVAS_SHARE {
        bigint id PK
        bigint canvasId FK
        bigint userId FK
        string role
    }
    CANVAS_CARD {
        uuid id PK
        bigint canvasId FK
        string kind
        double x
        double y
        jsonb props
        string text
        int textVersion
        string memo
        int memoVersion
        bigint createdBy FK
    }
    CANVAS_LINK {
        uuid id PK
        bigint canvasId FK
        uuid sourceCardId FK
        uuid targetCardId FK
        string memo
        int memoVersion
        bigint memoBy FK
        bigint createdBy FK
    }
    CANVAS_MAPPING {
        bigint id PK
        bigint canvasId FK
        string conceptId
        string company
        jsonb cells
        boolean accepted
        bigint decidedBy FK
    }
    CANVAS_EVENT {
        bigint id PK
        bigint canvasId FK
        bigint seq
        uuid requestId
        bigint authorId FK
        string type
        jsonb payload
    }
    CANVAS_REQUEST {
        bigint id PK
        bigint canvasId FK
        uuid requestId
        bigint authorId FK
        bigint firstSeq
        bigint lastSeq
        jsonb response
    }
    USER ||--o{ CANVAS : "owns"
    CANVAS ||--o{ CANVAS_SHARE : "shared via"
    USER ||--o{ CANVAS_SHARE : "invited"
    CANVAS ||--o{ CANVAS_CARD : "contains"
    CANVAS ||--o{ CANVAS_LINK : "contains"
    CANVAS_CARD ||--o{ CANVAS_LINK : "source"
    CANVAS_CARD ||--o{ CANVAS_LINK : "target"
    CANVAS ||--o{ CANVAS_MAPPING : "decides"
    CANVAS ||--o{ CANVAS_EVENT : "logs"
    CANVAS ||--o{ CANVAS_REQUEST : "dedupes"
```

> 캔버스 테이블의 작성자 FK(`lastEditedBy`, `createdBy`, `memoBy`, `decidedBy`, `authorId`)도 모두 `User`를 가리킨다.
> 관계선이 너무 많아져 관계도에서는 소유자·공유만 그렸다.

## 3. 전체 흐름

### 3.1 인증

1. 사용자가 사번(`employeeNo`)과 비밀번호로 로그인하면 서버가 JWT를 발급한다. 계정은 회원가입(역할 `USER`)과 배포 시 첫 관리자 시드로 만든다(#133, `docs/backend/api-spec.md` 3.3·3.4). 가입한 계정은 승인 대기이며 관리자가 승인해야 로그인할 수 있다(#228, 같은 문서 3.6).
2. 같은 사번으로 연속 5회 틀리면 10분 동안 로그인을 막는다. 횟수와 잠금은 `LoginAttempt`에 둔다(#164, `docs/backend/auth.md`).
3. 이후 요청은 JWT로 사용자와 역할(`role`)을 판별한다. 권한은 서버가 강제한다.
4. 사내 SSO 연동은 MVP 이후 과제다.

### 3.2 자료 준비 (문서 업로드·수집)

1. 문서가 들어온다. 들어오는 경로는 두 가지다.
   - 적재 배치(3.3)가 공용 문서(공시·IR)를 넣는다. `uploadedBy`·`canvasId`는 비어 있다(#288).
   - 사용자가 캔버스에서 예산서나 근거자료를 올린다. `uploadedBy`에 올린 사용자가 들어간다. 올린 파일은 그 캔버스에 속한다.
2. 사용자 업로드는 `Document`와 `DocumentVersion`(항상 새 row)을 만들고, `Job`을 만들어 `jobId`로 연결한다.
   공용 문서는 적재 결과를 저장할 때 문서 키마다 `Document` 하나, 내용 버전(`docVersion`)마다 `DocumentVersion` 하나를 등록한다.
   이미 있는 내용 버전은 다시 만들지 않는다. `jobId`는 처음 등록한 적재 작업이다(`docs/backend/document.md` 8장).
3. 원본 파일의 보관 위치는 경로마다 다르다(`docs/backend/ai-contract.md` 2.11).
   - 사용자 업로드: backend가 `FileStorage`에 저장하고, 반환된 key를 `fileStorageKey`에 넣는다. 배포에서는 S3이며 원본 보관용이다.
   - 공용 문서(공시 등): 원본은 ai 쪽 저장소에 둔다. **backend는 공용 문서 원본을 `FileStorage`(S3)에 저장하지 않는다.** 그래서 `fileStorageKey`는 비어 있고, 내용 버전(`docVersion`)과 원본 지문(`sha256`)으로 추적한다(#288, `document.md` P2).
4. backend가 `PythonAiClient`로 ai 서비스에 자료 준비를 요청한다.
   - 사용자 업로드: ai가 원본을 파싱해 요약·수치·태그를 작업 결과로 돌려준다. **ChromaDB에 적재하지 않는다.**
   - 공용 문서(공시 등): 적재 배치(`DATA_SYNC`)가 수집하고 DuckDB 원문 표와 ChromaDB 조각으로 적재한다. 자료 준비 작업은 없다.
5. 클라이언트는 `GET /jobs/{id}`를 폴링한다. 연결된 `Job.status`가 `SUCCEEDED`이면 그 문서 버전은 준비가 끝난 것이다. 준비 상태를 `DocumentVersion`에 따로 저장하지 않으므로 문서 버전 row는 바뀌지 않는다.
   - 작업 응답(`GET /jobs/{id}`)에는 결과 본문이 없다. 사용자 업로드의 카드 데이터(요약·수치·태그)는 `SUCCEEDED` 뒤에 `GET /api/v1/documents/{id}`로 받는다(`docs/frontend/api-spec.md` 5.3).
   - backend는 작업이 `SUCCEEDED`가 될 때 ai 결과를 `DocumentPreparationResult`에 저장하고 그때 완료를 확정한다(#63, #111). 세부는 `docs/backend/document.md`.
6. 준비가 끝나지 않은 문서 버전(연결된 `Job`이 `SUCCEEDED`가 아닌 것)은 분석 허용 문서에 넣지 않는다.

### 3.3 재무 데이터 적재

1. Spring 스케줄러(cron, 서울 시간) 또는 관리자 수동 실행이 적재를 시작한다. 이미 실행 중인 적재가 있으면 건너뛴다(DB 잠금, 한 번에 한 건).
2. `Job`(`DATA_SYNC`)과 `DataSyncRun`을 만들고 ai/server에 적재를 요청한다. ai/server가 수집기로 DART에서 XBRL을 받고, 적재기로 판마다 다른 새 DuckDB 파일(`finance-<실행번호>.duckdb`)을 만든다.
3. 결과는 backend 스케줄러가 주기적으로 확인한다(화면이 폴링하지 않으므로). 성공하면 `DataVersion`을 새로 만들고 이전 판의 `isActive`를 끈다. 이 전환은 한 트랜잭션에서 한다.
   같은 트랜잭션에서 결과의 준비된 공용 문서를 등록하고(3.2) 새 판의 `DataVersionDocument`로 묶으며, 판의 임베딩 모델을 `DataVersion.embed`에 남긴다(#288).
4. 호출 계약은 `docs/backend/ai-contract.md` 2.13, 설계와 결정 이유는 `docs/backend/datasync.md`(#135).

전체 그림은 아래와 같다. `DataSyncRun`은 작업 일지이고, `DataVersion`은 쓸 수 있는 "판"에 붙는 이름표다.

```
[스케줄러] ─ 정해진 시간에 ─→ ① DataSyncRun 생성 (상태: 실행 중)
                                  │
                                  ▼
                      ② ai의 loader가 새 DuckDB 파일 생성·검증
                                  │ 성공
                                  ▼
                      ③ DataVersion 생성 (isActive = true)
                         이전 DataVersion은 isActive = false
                                  │
        (이후 사용자가 분석 요청)
                                  ▼
                      ④ AnalysisRun 생성
                         dataVersionId = 그 시점에 활성인 DataVersion
```

- ①: 이미 실행 중인 적재가 있으면 새로 시작하지 않는다. 이 row는 DuckDB 데이터가 아니라 작업 이력이다.
- ②: backend는 DuckDB를 열지 않고 ai에 요청만 한다. 기존 파일을 건드리지 않고 새 파일을 만들어 검증한 뒤 교체한다.
- ③: 성공했을 때만 `DataVersion`이 생긴다. 실패하면 `DataSyncRun`에만 실패가 남고 이전 버전이 계속 활성이다.
- ④: 이후 새 적재가 돌아도 `AnalysisRun.dataVersionId`는 바뀌지 않는다. 분석 결과가 어느 판의 수치로 만들어졌는지 설명할 수 있게 하는 기록이다. 다만 그 번호의 DuckDB 파일을 지우면 번호만 남으므로, 옛 파일 보관은 6장의 미정 항목이다.

### 3.4 분석 (근거 점검)

분석 입력은 세 가지다: 예산서 파일, 근거자료 파일, 검토 기준에 대한 사용자 컨텍스트(`userInput`).

1. 사용자가 캔버스에서 분석을 요청한다(`userInput`은 선택). 근거 문서는 위 3.2의 업로드 흐름으로 미리 올라와 있다.
2. 서버가 캔버스 상태(카드·연결, `lastSeq`, 경고)를 canvas 서비스에서 읽고, 캔버스 분기로 `asOfDate`를 계산한다.
3. 서버가 `AnalysisRun`을 만든다. 이때 `canvasId`, 캔버스 상태(`canvasSnapshot`·`canvasLastSeq`·`canvasWarnings`), `requestedBy`, `asOfDate`, `userInput`, 그 시점에 활성인 `dataVersionId`(없으면 비움)를 고정한다.
4. 허용 문서를 정해 `AnalysisRunDocument`로 스냅샷한다. 그 캔버스에 올려 기준 시점까지 발행되고 자료 준비가 끝난 문서와, 3번 판의 `DataVersionDocument` 중 `발행일 ≤ 기준 시점 < validTo`인 공용 문서이며, 문서마다 최근 버전 하나다. 지금은 모두 `EVIDENCE`다(예산서 지정 방법 없음).
5. `Job`을 만들고 ai 서비스에 분석을 요청한다(202와 `jobId`, `analysisId`). 허용 문서와 기준 시점은 서버가 강제로 주입한다.
6. ai 결과가 오면 서버가 근거마다 범위(저장한 캔버스 상태·허용 문서)와 발행일(기준 시점 이하)을 확인해 맞지 않는 근거를 빼고, 결과 JSON을 `AnalysisRun.result`에, 뺀 개수를 `droppedCiteCount`에 한 번 저장한다.
7. 같은 조건으로 다시 분석하면 기존 결과를 고치지 않고 새 `AnalysisRun`을 만든다.

### 3.5 예측 (애널리스트 질문 예측)

1. 사용자가 완료된 `AnalysisRun`에서 질문 버튼을 눌러 예측을 요청한다. 서버는 검토 결과에서 근거가 충분한 주장만 고르고, 없으면 거절한다(`409 P001`).
   - 구현(#219): `asOfDate` · 허용 문서 · 재무 데이터 판은 바탕 분석과 같다. 결과는 `PredictionRun.result`(JSON)에 질문 · 가정마다 `q1` · `a1` ID를 붙여 저장한다.
2. 서버가 `PredictionRun`을 만든다. `asOfDate`(필수)와 `requestedBy`를 고정하고 `Job`을 연결한다. 이때 예측의 `asOfDate`는 바탕이 되는 `AnalysisRun.asOfDate`보다 이르면 안 된다(`예측 ≥ 분석`). 어기면 서버가 거부한다. 분석에 쓰인 문서는 분석 기준 시점 이전 발행분뿐이라, 이 규칙이 있으면 예측 기준 시점 이후 정보가 분석 결과를 통해 섞이지 않는다.
3. ai는 기준 시점 이전에 발행된 자료만 사용한다. 이후 발행 문서는 서버가 허용 문서에서 제외한다. 결과가 비어도 전체 문서로 되돌아가지 않는다.
4. 결과로 질문(질문, 근거)과 가정이 `PredictionRun.result`에 저장된다(V7의 `PredictedQuestion` 테이블은 V32에서 지웠다).

### 3.6 예측 평가

구현(#289). 설계는 `docs/ai/agent-evaluation.md`, 결정은 `docs/backend/analysis.md` A28~A34.

1. 사용자가 질문이 있는 분석에서 평가하기를 누른다. 서버는 그 분석의 가장 최근 성공한 `PredictionRun`을 평가 대상으로 고른다. 없거나 남은 질문이 없으면 거절한다(`409 P003`).
2. 서버가 평가 분기(예측 기준 시점의 다음 분기)와 리포트 기간(평가 분기가 끝난 다음 날부터 한 분기), 평가 기준 시점(`asOfDate` = min(기간 끝, 오늘))을 정한다. 기간이 시작되기 전이면 거절한다(`409 P004`). 비교 자료는 예측 기준 시점 이후부터 평가 기준 시점까지 발행된 것으로 서버가 제한하고, 비어도 넓히지 않는다.
3. `EvaluationRun`을 만들고 `Job`(`EVALUATION`)을 연결한다. ai는 기간 안의 애널리스트 리포트(저장하지 않고 읽기만 한다)와 평가 분기 실적(시작할 때의 활성 판)으로 질문 · 가정을 견준다.
4. 결과가 오면 서버가 리포트 발행일과 표 셀 접수일(≤ 평가 기준 시점)을 확인해 어긋난 항목을 빼고 `EvaluationRun.result`(JSON)에 한 번 저장한다. 다시 평가하면 새 `EvaluationRun`을 쌓는다. 분석 조회에는 지금 보이는 질문(가장 최근 성공한 `PredictionRun`)을 평가한 것만 싣는다.

### 3.6.1 AI 요약

구현(#630). 설계는 `docs/ai/agent-summary.md`, API는 `docs/backend/api-spec.md` 7.9.

1. 사용자(또는 stella)가 캔버스에서 근거 카드를 고르고 지시를 적어 정리를 요청한다. 서버가 캔버스 분기로 기준 시점을, 분석과 같은 규칙으로 허용 문서·판을 정해 `SummaryRun`(캔버스 스냅샷·고른 카드·지시 고정)을 만들고 `Job`(`SUMMARY`)을 연결한다.
2. ai는 고른 카드(와 그중 비교 카드의 원본 표)만 펼쳐 주장 목록·정리 본문을 만든다. 지시는 범위를 바꾸지 못한다.
3. 결과가 오면 서버가 cite를 고른 카드 범위·허용 문서·발행일(≤ 기준 시점)로 다시 확인해 `SummaryRun.result`에 한 번 저장한다. 다시 생성하면 새 `SummaryRun`을 쌓는다.
4. 부른 쪽이 캔버스에 요약 카드(`CanvasCard`, `summary`: `summaryRunId`·첫 주장)를 놓는다. 다시 생성하면 같은 카드가 새 실행을 가리킨다.

### 3.6.2 애널리스트 Agent

제안(#657). 설계는 `docs/backend/analyst-view.md`, API는 `docs/backend/api-spec.md` 7.10.

1. 사용자가 캔버스에서 IR·뉴스 카드를 포함해 카드를 고르고 대상 회사를 정해 요청한다. 서버가 IR·뉴스 카드가 있는지 확인하고, 기준 시점·허용 문서·판을 정해 `AnalystViewRun`(캔버스 스냅샷·고른 카드·회사 고정)을 만들고 `Job`(`ANALYST_VIEW`)을 연결한다. 판이 없으면 만들지 않는다.
2. ai는 예측모델로 투자의견·목표가 방향과 확률을, 코드로 현재 주가를, LLM으로 아젠다를 담은 요약을 만든다.
3. 결과가 오면 서버가 라벨·확률 범위와 cite(고른 카드 범위·발행일 ≤ 기준 시점)를 다시 확인해 `AnalystViewRun.result`에 한 번 저장한다. 다시 생성하면 새 `AnalystViewRun`을 쌓는다.
4. 부른 쪽이 캔버스에 애널리스트 Agent 카드(`CanvasCard`, `analyst_view`: `analystViewRunId`·제목)를 놓는다. 분석 요청에는 서버가 이 카드와 닿은 연결을 빼고 보낸다.

### 3.7 채팅

1. 사용자가 `ChatSession`을 만든다(소유자 `userId`).
2. 주고받은 질문과 답변을 `ChatMessage`(role: USER/ASSISTANT)로 쌓는다.
3. 응답 방식(일반 JSON vs SSE)은 아직 정해지지 않았다.

### 3.8 협업 캔버스 편집

세부 규칙과 결정 이유는 `docs/backend/canvas.md`, API 규약은 `docs/backend/api-spec.md` 4·5장.

1. 사용자가 `Canvas`를 만들면 소유자(`ownerId`)가 된다. 소유자는 다른 사용자를 편집(`EDIT`) 또는 보기(`VIEW`)로 초대한다(`CanvasShare`). 소유자는 `CanvasShare`에 넣지 않는다.
2. 편집은 이벤트 묶음을 HTTP로 저장한다. 서버는 캔버스 행을 잠가 같은 캔버스의 요청을 한 줄로 세운다.
3. 같은 `requestId`가 다시 오면 `CanvasRequest`에 저장한 처음 응답을 그대로 돌려준다(중복 저장 없음).
4. 새 묶음이면 이벤트마다 캔버스 단위 `seq`를 1씩 올려 `CanvasEvent`로 쌓고, 현재 상태 테이블(`CanvasCard`, `CanvasLink`, `CanvasMapping`)을 갱신한 뒤 `Canvas.lastSeq`를 올린다.
5. 글(메모 카드 본문, 카드·선 메모)을 고칠 때는 화면이 본 버전(`baseVersion`)과 저장된 버전(`textVersion`, `memoVersion`)을 비교한다. 다르면 `409`로 거절한다.
6. 커밋된 뒤 같은 캔버스를 보고 있는 사람에게 WebSocket으로 변경을 보낸다. 커서와 접속자는 저장하지 않는다.
7. 캔버스 삭제는 `deletedAt`만 표시한다. 그 캔버스로 만든 결과물은 남는다.

## 4. 엔티티별 스키마

> 타입은 개념 타입이다. 제약(NOT NULL, 유니크, 인덱스)은 마이그레이션 파일이 기준이며, 여기에는 주요한 것만 적었다.
> 모든 엔티티는 `BaseTimeEntity`(`createdAt`, `updatedAt`)를 상속한다.

### 4.1 user

**User** — 로그인 사용자

| 필드 | 타입 | 설명 |
|---|---|---|
| `id` | bigint PK | |
| `employeeNo` | string | 사번. 로그인 식별자이며 고유하다. 다른 테이블은 사번이 아니라 `id`를 참조한다 |
| `passwordHash` | string | 비밀번호 해시(BCrypt). 원문은 저장하지 않는다 |
| `name` | string | 이름 |
| `dept` | string | 부서. 표시용이며 권한에 쓰지 않는다 |
| `job` | string | 직무. 표시용 |
| `role` | string | `ADMIN` / `USER` |
| `status` | string | 회원 상태 `PENDING` / `APPROVED` / `REJECTED`(거절) / `REMOVED`(강퇴). `APPROVED`만 로그인할 수 있다(`V18__add_users_approval_status.sql`, #228. 거절 · 강퇴는 `V25__add_users_rejected_removed_status.sql`, #515). V18 전에 있던 계정은 모두 `APPROVED`. 거절 · 강퇴는 행을 지우지 않고, 같은 사번으로 다시 가입하면 같은 행이 `PENDING`으로 돌아간다 |
| `removedAt` | datetime(시간대 포함) | 마지막으로 강퇴된 시각(`V26__add_users_removed_at.sql`, #516). 이 시각 이전(같은 초 포함)에 발급한 토큰은 다시 승인돼도 쓰지 못한다(`docs/backend/auth.md` 8장). 재신청 · 승인 뒤에도 지우지 않는다. 회원 관리 응답에 실려, 재신청이 강퇴 후(예전 캔버스를 이어받음)인지 거절 후인지 가른다(#535). 강퇴된 적이 없거나 V26 전에 강퇴됐으면 `NULL` |
| `reappliedAt` | datetime | 거절 · 강퇴된 사번으로 마지막으로 다시 가입 신청한 시각(`V28__add_users_reapplied_at.sql`, #535). 관리자가 승인 대기 목록에서 재신청을 처음 가입과 구분하게 한다. 승인 뒤에도 지우지 않는다. 재신청한 적이 없거나 V28 전에 재신청했으면 `NULL` |

- `ADMIN`만 공용 문서(공시 등)를 수집·삭제할 수 있다.
- 소유자 FK로 참조된다: `DocumentVersion.uploadedBy`, `AnalysisRun.requestedBy`, `PredictionRun.requestedBy`, `ChatSession.userId`, `Canvas.ownerId`.
- 캔버스 공유 대상(`CanvasShare.userId`)과 캔버스 작성자 FK(`lastEditedBy`, `createdBy`, `memoBy`, `decidedBy`, `authorId`)로도 참조된다.

**LoginAttempt** — 사번별 연속 로그인 실패 횟수와 잠금 (`V15__create_login_attempt.sql`, #164)

| 필드 | 타입 | 설명 |
|---|---|---|
| `employeeNo` | string PK | 로그인에 쓴 사번(앞뒤 공백 제거). 없는 사번도 저장한다 |
| `failedCount` | int | 연속 실패 횟수. 성공하면 0, 잠금 시간이 지난 뒤 틀리면 1부터 다시 센다 |
| `lockedUntil` | datetime | 이 시각 전까지 로그인을 막는다. 잠기지 않았으면 비어 있음 |

- `User`와 관계(FK)가 없다. 없는 사번도 같은 방식으로 세어야 응답으로 사번 존재 여부를 알 수 없기 때문이다. 그래서 관계도(2장)에도 그리지 않는다.
- 성공해도 행은 지우지 않고 횟수만 0으로 되돌린다. 값은 원자적 갱신 쿼리로만 바꾼다(동시 실패에도 횟수가 빠지지 않게).

**RefreshToken** — 리프레시 토큰 (`V29__create_refresh_token.sql`, #541 · `V45__refresh_token_family_and_used_at.sql`, #920)

| 필드 | 타입 | 설명 |
|---|---|---|
| `id` | bigint PK | |
| `userId` | bigint FK → User | 토큰 주인. 회원 행을 지우면 함께 지운다 |
| `tokenHash` | string | 토큰 원문의 SHA-256 해시(16진수 64자), 고유. 원문은 저장하지 않는다 |
| `familyId` | uuid | 한 번의 로그인에서 재발급으로 이어진 토큰 묶음 |
| `expiresAt` | datetime(시간대 포함) | 만료 시각(발급 + 기본 14일) |
| `usedAt` | datetime(시간대 포함), null | 처음 쓴(재발급한) 시각. 아직 안 썼으면 비어 있음 |
| `createdAt` | datetime | 발급 시각(`BaseTimeEntity`) |
| `updatedAt` | datetime | `BaseTimeEntity` 공통 필드. 쓰면(재발급) 바뀐다 |

- 한 번 쓰면(재발급) `usedAt`을 남기고 같은 묶음에 새 행을 만든다. 로그아웃하거나 유예(1분)가 지난 토큰이 다시 오면 그 묶음을, 강퇴하면 그 회원의 행을 모두 지운다. 규약은 `docs/backend/auth.md` 9장.
- 새 토큰을 줄 때 그 회원의 만료된 행을 함께 지운다. 기기마다 로그인하면 회원 한 명에 여러 행이 있을 수 있다.

### 4.2 document

**Document** — 문서 한 건(버전과 무관한 정체성)

| 필드 | 타입 | 설명 |
|---|---|---|
| `id` | bigint PK | |
| `company` | string | 기업 |
| `documentType` | string | 공시 / IR / 리포트 / 뉴스 / 예산서 |
| `title` | string | 제목 |
| `documentKey` | string | 공용 문서의 ingestion 문서 키(예: `dart:20260515000123`). 유니크. 업로드 문서는 비어 있다(#288) |

**DocumentVersion** — 문서의 버전. 실제 파일과 발행 정보를 가진다

| 필드 | 타입 | 설명 |
|---|---|---|
| `id` | bigint PK | |
| `documentId` | bigint FK | 어느 `Document`의 버전인지 |
| `jobId` | bigint FK | 업로드: 자료 준비 작업(`Job`), 1 : 1. 공용 문서: 이 내용 버전을 처음 등록한 적재 작업(여러 버전이 공유) |
| `uploadedBy` | bigint FK | 일회성 업로드의 소유자. 수집된 공용 문서는 비어 있다 |
| `versionNo` | int | 버전 번호 |
| `publishedDate` | date | 발행일. 모든 문서는 발행일과 출처를 가진다 |
| `source` | string | 출처 |
| `fileStorageKey` | string | `FileStorage`가 반환한 key. 업로드 문서만 있고 공용 문서는 비어 있다(#288) |
| `docVersion` | string | 공용 문서의 내용 버전 `문서 키@지문`. 유니크. ChromaDB 조각·DuckDB 원문 표와 같은 값이다. 업로드 문서는 비어 있다 |
| `sha256` | string | 공용 문서 원본 파일의 지문 |
| `canvasId` | bigint FK | 업로드 문서가 속한 캔버스. 만들 때 한 번 넣고 바꾸지 않는다. 공용 문서는 비어 있다(#111) |

- 불변이다. 새 버전은 새 row로 추가하고, 기존 row는 고치지 않는다. 모든 필드가 생성 시점에 정해지며 이후 바뀌지 않는다.
- 자료 준비 상태는 이 테이블에 두지 않고 `jobId`로 연결된 `Job.status`에서 읽는다(`SUCCEEDED` = 준비 완료).
- 예산서와 근거자료를 사용자가 올리면 여기에 저장된다(`uploadedBy` 있음).
- 업로드는 `fileStorageKey`가 있고 `docVersion`이 없다. 공용 문서는 반대이고 `uploadedBy`·`canvasId`가 없다(DB 검사 `ck_document_version_kind`).
- 공용 문서는 자료 준비 작업이 없다. 준비 여부는 적재 결과의 `ready`로 정하고, 준비된 것만 등록한다.

**DocumentPreparationResult** — 업로드 문서 버전의 자료 준비(파싱) 결과

| 필드 | 타입 | 설명 |
|---|---|---|
| `id` | bigint PK | |
| `documentVersionId` | bigint FK | 어느 문서 버전의 결과인지. 유니크(버전마다 하나) |
| `result` | jsonb | ai가 돌려준 결과 그대로. 형식 확정 전(#109). 화면은 `summary`, `figures`, `tags`를 쓴다 |

- 문서 버전이 불변이라 나중에 오는 결과는 여기에 따로 쌓는다. 고치지 않는다.
- 자료 준비 작업이 `SUCCEEDED`가 될 때 같은 트랜잭션에서 저장된다(#63).

### 4.3 job

**Job** — 비동기 작업 공통 테이블. 클라이언트가 `GET /jobs/{id}`로 폴링한다

| 필드 | 타입 | 설명 |
|---|---|---|
| `id` | bigint PK | |
| `jobType` | string | `DOCUMENT_PREPARATION` / `ANALYSIS` / `PREDICTION` / `DATA_SYNC`. 필터링·표시용 |
| `status` | string | `QUEUED → RUNNING → SUCCEEDED/FAILED`. 역방향 전이 금지. 시작하지 못하고 실패한 작업을 위해 `QUEUED → FAILED`만 예외로 허용 |
| `externalJobId` | string | ai 서비스가 발급한 jobId. `PythonAiClient.JobStartResponse.jobId`와 매핑 |
| `errorMessage` | string | 실패 사유 |
| `startedAt` | datetime | 시작 시각 |
| `finishedAt` | datetime | 종료 시각 |
| `resultSaveFailures` | int | 결과 저장 실패 횟수. 한도에 닿으면 `FAILED`로 끝낸다(#63) |

- `Job`은 대상을 가리키지 않는다. `DocumentVersion`/`AnalysisRun`/`PredictionRun`이 각자 `jobId` FK로 `Job`을 가리킨다. 대상은 `Job`을 반드시 하나 가지고, `Job` 하나는 `jobType`에 맞는 대상 정확히 하나에만 연결된다(서버가 검증).
- 재무 데이터 적재의 상태는 `DataSyncRun`이 따로 가진다.

### 4.4 datasync

**DataSyncRun** — 재무 데이터 적재 실행 1회의 이력

| 필드 | 타입 | 설명 |
|---|---|---|
| `id` | bigint PK | |
| `source` | string | 적재 원천(지금은 `dart_xbrl`) |
| `jobId` | bigint FK | 적재 작업(`Job`, `DATA_SYNC`). 1 : 1. 실행 상태·시각은 여기서 읽는다(V14) |
| `requestedBy` | bigint FK | 직접 실행한 관리자. 스케줄러가 시작했으면 비어 있다 |
| `warnings` | jsonb | 문서 단계 경고 `{ failedSteps, rawOnly, parsePending, notReadyDocuments: [문서 키·내용 버전·종류·사유 코드], versionKept }`(#281, V22, #288). 성공 결과와 함께 한 번 저장하며, 실행 전·기존 이력은 비어 있다. 재무 판 활성화 여부와 별도로 조회한다 |
| `documents` | jsonb | 받은 공용 문서 목록 전체(준비·실패, 원본·문서 JSON 상대 위치). 추적용 기록이라 API에는 싣지 않는다. 성공 결과와 함께 한 번 저장한다(#288, V23) |

**DataVersion** — 적재 결과로 생긴 데이터 버전

| 필드 | 타입 | 설명 |
|---|---|---|
| `id` | bigint PK | |
| `dataSyncRunId` | bigint FK | 이 버전을 만든 적재 실행 |
| `isActive` | boolean | 현재 활성 여부. 활성 판은 최대 하나다(부분 유일 색인). 첫 적재가 성공하기 전에는 없다 |
| `filePath` | string | 이 판의 DuckDB 파일 위치. 판마다 다른 파일이라 지난 판도 남는다 |
| `embed` | string | 이 판의 공용 문서 조각을 만든 임베딩 모델 `모델@커밋`. 문서 적재가 없던 판은 비어 있다(#288) |

- 적재 결과 하나가 데이터 버전 하나다. 활성 여부는 바뀌지만 row 자체가 그 버전의 식별자라서 `AnalysisRun.dataVersionId`가 가리킨다.
- DuckDB 파일은 backend가 열지 않는다. "어떤 버전이 활성인지"만 PostgreSQL 메타데이터로 보관한다.

**DataVersionDocument** — 판에 들어간 공용 문서 버전(#288, V23)

| 필드 | 타입 | 설명 |
|---|---|---|
| `id` | bigint PK | |
| `dataVersionId` | bigint FK | 어느 판인지 |
| `documentVersionId` | bigint FK | 공용 문서 버전. `(dataVersionId, documentVersionId)` 유니크 |
| `validTo` | date | 이 판에서 문서가 더는 유효하지 않은 날(정정공시 접수일). 비어 있으면 종료일 없음 |

- 같은 배치의 DuckDB 원문 표·ChromaDB 조각과 짝이다. 분석은 보낼 판의 목록에서만 공용 문서를 고른다.
- `validTo`는 내용 버전이 같아도 나중에 생기는 값이라 문서 버전(불변)이 아니라 판마다 둔다. 만든 뒤 바꾸지 않는다.

### 4.5 analysis

**AnalysisRun** — 분석 실행 1회. 시작할 때 입력을 고정하고, 작업이 끝나면 결과를 한 번만 채운다. 이후 수정하지 않는다

| 필드 | 타입 | 설명 |
|---|---|---|
| `id` | bigint PK | |
| `canvasId` | bigint | 분석한 캔버스(canvas 서비스 소관이라 FK 없음). 캔버스별 목록 인덱스 |
| `canvasLastSeq` | bigint | 분석한 캔버스 상태의 마지막 편집 번호 |
| `canvasSnapshot` | json | 분석한 캔버스 상태(분기·카드·연결). 결과의 근거 확인에 쓴다(`analysis.md` A13) |
| `canvasWarnings` | json | 캔버스 일부를 복원하지 못한 이유(문자열 목록). 없으면 `[]`(A7, A14) |
| `asOfDate` | date | 기준 시점. 캔버스 분기의 마지막 날 |
| `dataVersionId` | bigint FK | 분석 시점에 활성인 재무 데이터(DuckDB) 버전. 없었으면 비어 있다(`ai-contract.md` 2.14 C4) |
| `jobId` | bigint FK | 분석 작업(`Job`). 1 : 1 |
| `requestedBy` | bigint | 요청한 사용자(만든 사람, auth 서비스 소관이라 FK 없음). 조회 범위는 5장 |
| `userInput` | string | 이번 실행의 검토 기준. 선택, 2,000자 이하 |
| `result` | json | ai 결과(`schemaVersion`·`review`·`meta`) 중 근거 확인을 통과한 것. 끝나기 전에는 비어 있다(C7) |
| `droppedCiteCount` | int | research가 근거 확인으로 뺀 근거 수. 끝나기 전에는 비어 있다 |

**AnalysisRunDocument** — 분석에 사용한 문서의 스냅샷(`AnalysisRun` ↔ `DocumentVersion` 다대다 연결)

| 필드 | 타입 | 설명 |
|---|---|---|
| `id` | bigint PK | |
| `analysisRunId` | bigint FK | |
| `documentVersionId` | bigint FK | |
| `role` | string | 이번 분석에서 맡은 역할. 현재 `BUDGET`(점검 대상 예산서) / `EVIDENCE`(근거자료). 이후 늘 수 있도록 열어 둔다 |

- 분석 1건에 `BUDGET`은 **최대 1개**다(MVP에서는 선택). 서버가 분석 시작 때 검증한다. 예산서 파일 형식과 업로드 때 지정하는 방법이 정해지면 필수로 바꿀지 다시 정한다(`docs/backend/ai-contract.md` 2.14 C5).
- 근거는 두 곳에서 온다: 사용자가 올린 파일(`uploadedBy` 있음)과 공용 공시(`uploadedBy` 없음). 둘 다 여기에 들어간다.
- 분석을 시작할 때 허용 문서를 고정하므로, 이후 문서가 추가되어도 이 분석의 범위는 바뀌지 않는다.
- `(analysisRunId, documentVersionId)`는 유니크다. 같은 분석에 같은 문서 버전이 두 번 들어가지 않는다.

- 예전 `AnalysisFinding`(지표별 근거 점검 결과 한 줄)은 쓰는 코드 없이 V20(#218)에서 지웠다. 결과 모양(`claims`·`insights` 등)이 표 한 줄과 맞지 않아 `AnalysisRun.result`에 JSON으로 둔다(`ai-contract.md` 2.14 C7).
- 숫자는 ai가 코드로 계산해 공시와 대조한다. LLM 응답을 그대로 신뢰하지 않는다. research는 근거의 범위와 발행일만 다시 확인한다.

### 4.6 prediction

**PredictionRun** — 질문 예측 실행 1회

| 필드 | 타입 | 설명 |
|---|---|---|
| `id` | bigint PK | |
| `analysisRunId` | bigint FK | 어느 분석을 바탕으로 했는지 |
| `asOfDate` | date | 기준 시점. 필수. `AnalysisRun.asOfDate`보다 이르면 안 된다(예측 ≥ 분석) |
| `jobId` | bigint FK | 예측 작업(`Job`). 1 : 1 |
| `requestedBy` | bigint | 요청한 사용자(만든 사람, auth 서비스 소관이라 FK 없음). 조회 범위는 5장 |
| `selectedClaimIds` | json | 질문 생성에 넘긴 주장 ID 목록(근거가 충분한 주장만, `analysis.md` A10) |
| `result` | json | ai 결과(`schemaVersion` · `questions` · `assumptions` · `meta`) 중 근거 확인을 통과한 것. 질문 · 가정마다 `q1` · `a1` ID. 끝나기 전에는 비어 있다(A11) |
| `droppedCiteCount` | int | research가 근거 확인으로 뺀 근거 · 질문 · 가정 수. 끝나기 전에는 비어 있다 |

- 한 분석에서 여러 번 만들 수 있다. 조회는 최근 실행의 진행 상태와 최근에 성공한 실행의 결과를 보인다(A22). V21(#219).
- V7의 `PredictedQuestion` · `PredictionEvaluation`은 V21부터 쓰지 않았고 V32(#289)에서 지웠다. 질문은 `result` JSON, 평가는 `EvaluationRun`에 둔다.

**EvaluationRun** — 예측 평가 실행 1회 (#289, V32)

| 필드 | 타입 | 설명 |
|---|---|---|
| `id` | bigint PK | |
| `analysisRunId` | bigint FK | 바탕 분석. 캔버스 권한은 이 분석의 캔버스로 본다 |
| `predictionRunId` | bigint FK | 평가한 질문 생성(시작할 때 그 분석의 가장 최근 성공한 것) |
| `quarter` | string | 평가 분기 `YYYYQn` |
| `windowFrom`, `windowTo` | date | 리포트 기간. 평가 분기가 끝난 다음 날부터 한 분기 |
| `asOfDate` | date | 평가 기준 시점 = min(`windowTo`, 시작한 날). 필수. 예측의 `asOfDate`와 구분된다. `windowFrom ≤ asOfDate ≤ windowTo`(CHECK) |
| `dataVersionId` | bigint FK | 시작할 때의 활성 판. 없으면 비어 있다(가정 대조가 빈다) |
| `jobId` | bigint FK | 평가 작업(`Job`, `EVALUATION`). 1 : 1. 평가를 실행한 시각은 작업의 끝난 시각(`evaluatedAt`) |
| `requestedBy` | bigint | 요청한 사용자(auth 서비스 소관이라 FK 없음) |
| `result` | json | ai 결과(`docs/ai/agent-evaluation.md` 5장: `target` · `reports` · `issues` · `matches` · `missed` · `checks` · 정밀도 · 재현율 · `meta`) 중 근거 확인을 거친 것. 끝나기 전에는 비어 있다 |
| `droppedCiteCount` | int | research가 근거 확인으로 뺀 리포트 · 쟁점 · 판정 · 가정 대조 수 |

- 평가는 `prediction`의 결과를 다루므로 별도 패키지 대신 `prediction`에 포함한다.
- 수정하지 않고 새로 쌓는다.

### 4.6.1 summary

**SummaryRun** — 캔버스 AI 요약 실행 1회 (#630, V34)

| 필드 | 타입 | 설명 |
|---|---|---|
| `id` | bigint PK | 요약 카드의 `summaryRunId` |
| `canvasId` | bigint | 정리한 캔버스(canvas 서비스 소관이라 FK 없음). 결과 조회 권한은 이 캔버스 권한을 따른다 |
| `canvasLastSeq` | bigint | 실행할 때 캔버스의 마지막 이벤트 번호 |
| `canvasSnapshot` | json | 실행할 때의 캔버스 상태(`quarter` · `cards` · `links`). cite 재확인 범위와 응답의 근거 카드 스냅샷(`evidenceCards` · `evidenceLinks`)을 여기서 만든다 |
| `asOfDate` | date | 기준 시점. 필수. 캔버스 분기 말일 |
| `dataVersionId` | bigint FK | 시작할 때의 활성 판. 없으면 비어 있다 |
| `allowedDocuments` | json | 허용 문서 `{ documentId, documentVersionId, publishedDate }` 목록(카드 구성과 같은 모양). 0개 허용 |
| `selectedCardIds` | json | 사용자가 고른 근거 카드 ID(고른 순서) |
| `jobId` | bigint FK | 정리 작업(`Job`, `SUMMARY`). 1 : 1 |
| `requestedBy` | bigint | 요청한 사용자(auth 서비스 소관이라 FK 없음) |
| `createdSource` | string | 시작 요청을 보낸 곳 `web` · `stela`(표시용, CHECK) |
| `instruction` | text | 정리 지시(앞뒤 공백을 지운 1~2,000자). 요약 Agent 재설계(#660, #663, V38) 뒤의 실행은 비어 있다 |
| `result` | json | ai 결과(`schemaVersion` · `summary`(제목·주장·본문·차트 포함) · `meta`) 중 cite·차트 재확인을 거친 것. 끝나기 전에는 비어 있다 |
| `droppedCiteCount` | int | 재확인에서 뺀 cite 수 |
| `droppedChartCount` | int | 재확인에서 뺀 차트 수(`summary.charts`) |

- 수정하지 않고 새로 쌓는다. 캔버스의 요약 카드에는 실행 번호와 첫 주장만 있고 주장 · 본문 · 근거는 여기서 읽는다.
- 정리 재설계(#660, #663)로 `instruction`의 `NOT NULL`을 풀었다(V38, 새 실행은 비어 있음, `docs/backend/analyst-view.md` S2).

### 4.6.2 analystview

**AnalystViewRun** — 캔버스 애널리스트 Agent 실행 1회 (#657·#663, V37, 제안)

| 필드 | 타입 | 설명 |
|---|---|---|
| `id` | bigint PK | 애널리스트 Agent 카드의 `analystViewRunId` |
| `canvasId` | bigint | 캔버스(canvas 서비스 소관이라 FK 없음). 결과 조회 권한은 이 캔버스 권한을 따른다 |
| `canvasLastSeq` | bigint | 실행할 때 캔버스의 마지막 이벤트 번호 |
| `canvasSnapshot` | json | 실행할 때의 캔버스 상태(`quarter` · `cards` · `links`). cite 재확인 범위와 근거 카드 스냅샷을 여기서 만든다 |
| `asOfDate` | date | 기준 시점. 필수. 캔버스 분기 말일 |
| `dataVersionId` | bigint FK | 시작할 때의 활성 판. 필수(없으면 시작하지 않음, `P005`) |
| `allowedDocuments` | json | 허용 문서 `{ documentId, documentVersionId, publishedDate }` 목록(요약과 같은 모양) |
| `selectedCardIds` | json | 사용자가 고른 카드 ID(고른 순서) |
| `company` | string | 대상 회사 `SKT` · `KT` · `LGU+`(CHECK) |
| `jobId` | bigint FK | 작업(`Job`, `ANALYST_VIEW`). 1 : 1 |
| `requestedBy` | bigint | 요청한 사용자(auth 서비스 소관이라 FK 없음) |
| `createdSource` | string | 시작 요청을 보낸 곳 `web` · `stela`(표시용, CHECK) |
| `result` | json | ai 결과(투자의견 · 목표가 방향 · 현재 주가 · 아젠다 · 요약 · `meta`) 중 재확인을 거친 것. 끝나기 전에는 비어 있다 |
| `droppedCiteCount` | int | 재확인에서 뺀 cite 수 |
| `sourceInsightId` | bigint FK | 둘러보기 연간 결과를 옮겨 만든 실행이면 그 연간 실행(#679, V40). 캔버스에서 실행한 것은 비어 있다 |

- 수정하지 않고 새로 쌓는다. 캔버스의 애널리스트 Agent 카드에는 실행 번호와 제목만 있고 나머지는 여기서 읽는다.

### 4.6.3 analystinsight

**AnalystInsightRun** — 둘러보기 연간 애널리스트 Agent 실행 1회 (#669, V39, 제안)

| 필드 | 타입 | 설명 |
|---|---|---|
| `id` | bigint PK | 실행 번호 |
| `company` | string | 회사 `SKT` · `KT` · `LGU+`(CHECK) |
| `year` | int | 연도 |
| `asOfDate` | date | 기준 시점. 그해 12월 31일 |
| `dataVersionId` | bigint FK | 만든 판. 필수. 조회는 지금 활성 판의 실행만 본다 |
| `allowedDocuments` | json | 허용 문서 `{ documentId, documentVersionId, publishedDate }` 목록(그 판의 그 회사 공용 문서, 기준 시점 이전) |
| `jobId` | bigint FK | 작업(`Job`, `ANALYST_INSIGHT`). 1 : 1 |
| `createdSource` | string | 만든 경로 `batch`(적재 뒤 배치) · `admin`(관리자 실행)(CHECK) |
| `requestedBy` | bigint | 관리자 실행이면 그 관리자, 배치면 비어 있다 |
| `result` | json | 다시 확인한 결과(`api-spec.md` 7.11). 끝나기 전에는 비어 있다 |
| `droppedCiteCount` | int | 재확인에서 뺀 cite 수 |

- 수정하지 않고 새로 쌓는다. 캔버스와 무관해 로그인한 사용자 모두가 본다.

### 4.7 chat

**ChatSession** — 대화

| 필드 | 타입 | 설명 |
|---|---|---|
| `id` | bigint PK | |
| `userId` | bigint FK | 소유자 |
| `title` | string | 제목 |

**ChatMessage** — 대화 안의 메시지

| 필드 | 타입 | 설명 |
|---|---|---|
| `id` | bigint PK | |
| `chatSessionId` | bigint FK | |
| `role` | string | `USER` / `ASSISTANT` |
| `content` | string | 내용 |

### 4.8 canvas

설계 이유(ID 방식, 위치·글 분리, 버전 비교, 행 잠금 등)는 `docs/backend/canvas.md` 4장 결정 기록을 따른다.

**Canvas** — 캔버스 한 장

| 필드 | 타입 | 설명 |
|---|---|---|
| `id` | bigint PK | |
| `name` | string | 이름 |
| `quarter` | string | 분기 |
| `ownerId` | bigint FK | 소유자(만든 사람). 한 명이며 바뀌지 않는다 |
| `lastSeq` | bigint | 마지막 이벤트 번호. 이벤트를 쌓을 때마다 올라간다 |
| `lastEditedBy` | bigint FK | 마지막으로 고친 사용자 |
| `lastEditedAt` | datetime | 마지막으로 고친 시각 |
| `deletedAt` | datetime | 삭제 표시. 값이 있으면 목록에서 숨긴다 |
| `createdSource` | string | 만든 곳 `web`(브라우저) · `stela`(telescope-cli). 표시용, 기본값 `web`(`V31__add_canvas_created_source.sql`, #570) |

**CanvasShare** — 직접 초대한 사람별 권한

| 필드 | 타입 | 설명 |
|---|---|---|
| `id` | bigint PK | |
| `canvasId` | bigint FK | |
| `userId` | bigint FK | 초대받은 사용자 |
| `role` | string | `EDIT` / `VIEW` |

- `(canvasId, userId)`는 유니크다. 소유자는 넣지 않는다(소유자는 `Canvas.ownerId`에만 있다).
- 공유 설정은 소유자만 바꾼다. 회사 전체 공개 같은 일반 액세스는 없다.

**CanvasCard** — 카드의 현재 상태

| 필드 | 타입 | 설명 |
|---|---|---|
| `id` | uuid PK | 화면이 만든 UUID |
| `canvasId` | bigint FK | |
| `kind` | string | `table` / `compare` / `doc` / `dash` / `chart` / `memo` / `summary`(AI 요약 카드, #630. `props`에 `summaryRunId`·`text`) / `analyst_view`(애널리스트 Agent 카드, #657. `props`에 `analystViewRunId`·`text`) / `stamp`(도장, #763. `props`에 `stamp`: 10종 중 하나, `size`: 크기를 바꿨을 때만 36~216(#886). 찍은 사람은 `created_by`, 분석 입력 · 카드 수에서 뺀다) |
| `x` | double | 위치(가로) |
| `y` | double | 위치(세로) |
| `props` | jsonb | 종류별 필드(`canvas.md` 2장의 카드 종류 표)와 만든 경로 `createdSource`(`web` · `stela`) · `cardPlanRunId`(카드 구성 실행 번호, #571). 예전 카드에는 만든 경로가 없고 응답에서 `web` · `null`로 채운다 |
| `text` | string | 메모 카드 본문(`memo` 종류만) |
| `textVersion` | int | `text`의 버전. 동시 수정 비교에 쓴다 |
| `memo` | string | 카드 메모(메모 카드 제외) |
| `memoVersion` | int | `memo`의 버전 |
| `createdBy` | bigint FK | 만든 사용자 |

**CanvasLink** — 카드 사이 연결선의 현재 상태

| 필드 | 타입 | 설명 |
|---|---|---|
| `id` | uuid PK | 화면이 만든 UUID |
| `canvasId` | bigint FK | |
| `sourceCardId` | uuid FK | 시작 카드 |
| `targetCardId` | uuid FK | 끝 카드 |
| `memo` | string | 선 메모. 관계 종류(근거·설명·반박)는 저장하지 않고 분석에서 판단한다(#123) |
| `memoVersion` | int | `memo`의 버전 |
| `memoBy` | bigint FK | 선 메모를 마지막으로 고친 사용자. 메모가 없으면 비어 있다 |
| `createdBy` | bigint FK | 만든 사용자 |

- 양 끝 카드가 지워지면 연결도 DB가 같이 지운다(`ON DELETE CASCADE`).

**CanvasMapping** — 계정 대응 확정 결과

| 필드 | 타입 | 설명 |
|---|---|---|
| `id` | bigint PK | |
| `canvasId` | bigint FK | |
| `conceptId` | string | 개념 ID |
| `company` | string | 회사 |
| `cells` | jsonb | 대응시킨 셀 목록 |
| `accepted` | boolean | 받아들였는지 |
| `decidedBy` | bigint FK | 결정한 사용자 |

- `(canvasId, conceptId, company)`는 유니크다. 마지막 결정 하나만 남는다(이력은 `CanvasEvent`).

**CanvasEvent** — 편집 이벤트 기록

| 필드 | 타입 | 설명 |
|---|---|---|
| `id` | bigint PK | |
| `canvasId` | bigint FK | |
| `seq` | bigint | 캔버스 단위 순번. 1씩 늘어난다 |
| `requestId` | uuid | 이 이벤트가 들어온 묶음 요청 |
| `authorId` | bigint FK | 작성자 |
| `type` | string | 이벤트 종류 |
| `payload` | jsonb | 이벤트 내용. 도장 지우기(`remove_card`)는 `"stamp": true`를 덧붙여 활동 로그에서 뺀다(#773) |
| `source` | string | 보낸 곳 `web`(브라우저) · `stela`(telescope-cli). 표시용, 기본값 `web`(`V30__add_canvas_event_source.sql`, #561) |

- `(canvasId, seq)`는 유니크다. 고치지 않고 쌓는다. 활동 로그도 여기서 만든다.

**CanvasRequest** — 처리한 이벤트 묶음 요청

| 필드 | 타입 | 설명 |
|---|---|---|
| `id` | bigint PK | |
| `canvasId` | bigint FK | |
| `requestId` | uuid | 화면이 만든 요청 ID |
| `authorId` | bigint FK | 요청한 사용자 |
| `firstSeq` | bigint | 이 묶음이 만든 첫 이벤트 번호. 저장할 이벤트가 없었으면 비어 있다 |
| `lastSeq` | bigint | 처리 직후 캔버스의 마지막 이벤트 번호 |
| `response` | jsonb | 처음 돌려준 응답. 재전송에 그대로 돌려준다 |
| `source` | string | 묶음을 보낸 곳 `web` · `stela`. 표시용, 기본값 `web`(#561) |

- `(canvasId, requestId)`는 유니크다.

## 5. 공통 규칙

- 문서 버전, 분석·예측·평가 결과는 수정하지 않고 새로 쌓는다.
- 캔버스와 그 하위 데이터는 소유자와 초대받은 사람(편집·보기)만 본다. 서버가 HTTP와 WebSocket 모두에서 강제한다.
- 캔버스에서 만든 결과물(초안·질문·평가)은 만든 사람만이 아니라 그 캔버스에 권한이 있는 사람 모두가 조회한다. 공유가 풀리면 볼 수 없다(`docs/backend/api-spec.md` 4장, #79). 결과물과 캔버스를 잇는 칼럼은 아직 없다(6장).
- 캔버스의 카드·연결·대응 확정은 현재 상태 테이블이라 갱신된다. 바뀐 이력은 고치지 않는 `CanvasEvent`에 남는다.
- 예측과 평가는 `asOfDate`가 필수이고, 기준 시점 이후에 발행된 문서는 서버가 허용 문서에서 제외한다.
- 예측의 `asOfDate`는 바탕이 되는 분석의 `asOfDate`보다 이르면 안 된다(예측 ≥ 분석). 서버가 검증한다.
- 평가는 예측의 `asOfDate`와 평가 자신의 `asOfDate`를 구분한다. 비교 문서는 예측 기준 시점 이후부터 평가 기준 시점까지 발행된 것만 쓴다.
- 허용 문서 범위와 기준 시점 필터는 서버가 강제한다. 필터 결과가 비어도 전체 문서로 되돌아가지 않는다.
- 모든 문서는 발행일(`publishedDate`)과 출처(`source`)를 가진다.
- 저장소 경계: PostgreSQL은 backend만 쓰고, DuckDB는 loader 배치만, ChromaDB는 자료 준비(ingest)와 데이터 적재 배치(공용 문서 조각, #288)만 쓴다. backend는 DuckDB·ChromaDB를 열지 않는다.
- 모든 엔티티는 `BaseTimeEntity`(`createdAt`, `updatedAt`)를 상속한다.

## 6. 아직 정해지지 않은 것

| 항목 | 내용 |
|---|---|
| 문서 보관·삭제 정책 | 공용 문서와 일회성 업로드 문서(예산서, 근거자료)의 보관 기간, 삭제 범위, 삭제된 문서를 참조하는 결과의 처리, 지난 `DataVersion` 파일의 보관 |
| 일회성 업로드 문서의 접근 범위 | 올린 파일은 캔버스에 속하고(`DocumentVersion.canvasId`), 지금은 그 캔버스 권한자 모두가 본다(#111). 보관·삭제 정책과 함께 최종 확정한다 |
| loader 호출 계약 | 적재 실행 방식, 결과 파일 경로·버전 id 수신 방식. `PythonAiClient`에 적재 메서드가 없다 |
| `DataSyncRun`과 `DataVersion`의 관계 수 | 지금은 1 : N으로 그렸다. 적재 한 번이 여러 버전을 만들지 않는다면 1 : 1이 된다. ai 담당자와 확인이 필요하다 |
| 분석이 읽을 데이터 버전 전달 | `dataVersionId`를 ai 서비스가 실제로 읽도록 하는 방법 |
| 예산서 지정 방법·필수 여부 | MVP에서는 선택(최대 1개, `role` 값을 서버가 검증). 업로드 때 예산서로 지정하는 방법과 필수 전환은 예산서 형식이 정해진 뒤(`ai-contract.md` 2.14 C5) |
| `PredictionRun` | 사용자 입력(`userInput`) 필요 여부 |
| 재무 데이터의 기준 시점 | 방식 결정(`ai-contract.md` 2.14 C9): 판에는 기준 시점이 없으므로, 읽을 때 retrieval이 공시일 ≤ `asOfDate`인 수치만 쓰고, 저장할 때 research가 근거의 발행일을 다시 확인한다. ai 담당자 확인 대기 |
| 채팅 응답 방식 | 일반 JSON vs SSE |
| 결과물과 캔버스 연결 | `AnalysisRun.canvasId`는 V20(#218)에서 더했다. `PredictionRun`(#219) · `EvaluationRun`(#289)은 바탕 `AnalysisRun`으로 캔버스를 찾는다 |
