# backend ↔ ai 호출 공통 규약

> 작성자 : 윤혜정 (이슈 #51)

> **상태: 초안.** backend 쪽에서 기존 코드(`job` 도메인, `PythonAiClient` 가칭 초안)와
> `docs/erd/entities.md`를 바탕으로 정리한 제안이다. ai 담당자의 확인을 거쳐야 이슈 #51의
> 체크리스트를 완료 처리할 수 있다. 항목별로 "제안"과 "열림(합의 필요)"을 구분해 표시했다.
>
> 이 문서는 **공통 규약**만 다룬다. 작업별(자료 준비/분석/예측/평가/재무 데이터 적재) 구체적인
> 요청·응답 필드는 각 작업의 입출력 이슈에서 ai 담당이 정한다. 여기서 쓰는 요청 예시는
> 공통 규약을 설명하기 위한 것이고, 필드 확정은 해당 이슈를 따른다.
>
> 전제: backend(HTTP 껍데기, job 관리)와 ai(구체적 API, 파이프라인)는 역할이 다르다.
> 분석·예측·ML 로직은 backend에 두지 않는다(`backend/AGENTS.md` 3번). ai는 결과를 backend가
> 저장할 수 있는 형태로 돌려주기만 한다. 결과 저장은 backend만 한다(루트 `AGENTS.md` 3번).

## 1. 전체 그림

```
backend                                   ai
  │                                        │
  │  Job.create (QUEUED, 트랜잭션 1)        │
  │                                        │
  │  POST /internal/v1/jobs/{jobType}      │
  │ ─────────────────────────────────────▶ │  (허용 문서·기준 시점은 backend가 확정해 전달)
  │ ◀───────────────────────────────────── │
  │   202 { jobId }                        │  jobId는 ai가 발급 (string)
  │                                        │
  │  성공 → markStarted                     │  ai는 실제 작업을 백그라운드로 시작
  │  (externalJobId=jobId, RUNNING)        │
  │  실패 → markFailed      (트랜잭션 2)     │
  │                                        │
  │  GET /internal/v1/jobs/{jobId}  ───────▶│  (클라이언트의 폴링마다, 종료 전까지 반복)
  │ ◀───────────────────────────────────── │
  │   200 { jobId, status, result,         │
  │         errorMessage }                 │
  │                                        │
  │  status == SUCCEEDED/FAILED            │
  │  → Job 갱신 + 대상 도메인이 result 저장 │
```

- `Job.create`가 **ai 호출보다 먼저**다(`JobService` 3단계 계약: `job/service/JobService.java` 상단
  문서, `job.md` 3.3 "다른 도메인이 작업을 시작하는 순서"). ai 시작 요청이 성공한 **뒤에**
  `Job`을 만들면, ai 작업은 이미 시작됐는데 그 직후 `Job` 저장이 실패할 경우 그 작업을 가리킬
  `jobId`가 어디에도 안 남아 추적할 수 없다. 그래서 반드시 QUEUED `Job`을 먼저 커밋하고,
  ai 호출은 트랜잭션 밖에서 하고, 성공/실패에 따라 `markStarted`/`markFailed`로 마무리한다.
- backend가 노출하는 `GET /api/v1/jobs/{id}`(클라이언트용, `docs/backend/job.md`)와 이 문서의
  `GET /internal/v1/jobs/{jobId}`(ai 호출용)는 **다른 API**다. 전자는 `Job.id`(숫자, PK)를 쓰고,
  후자는 ai가 발급한 `externalJobId`(문자열)를 쓴다. 섞어 쓰지 않는다.
- ai 쪽 엔드포인트의 기반 경로(`/internal/v1`)는 제안이다. backend의 공개 API(`/api/v1`)와
  헷갈리지 않도록 "내부 호출"임을 이름에 드러내자는 의도이며, ai 담당자가 FastAPI 껍데기를
  만들 때 원하는 경로로 바꿔도 된다. **열림.**

## 2. 결정 사항

### 2.1 jobId 형식과 발급 방식 — 제안

- jobId는 ai가 발급하는 **문자열**이다. 형식은 ai가 정하되, UUID v4를 권장한다
  (`PythonAiClientStub`이 이미 `UUID.randomUUID().toString()`을 쓴다).
- backend는 이 값을 그대로 `Job.externalJobId`(문자열 컬럼)에 저장한다. 의미를 해석하지 않고
  "같다/다르다"만 비교하므로, ai 쪽 형식이 바뀌어도 backend 코드는 영향받지 않는다.
- 클라이언트에게 노출되는 jobId는 이것과 **다르다**(1번 그림 참고). backend가 자체적으로
  발급하는 `Job.id`(bigint, PK)가 클라이언트용 jobId다. ai의 jobId는 backend 내부에서만 쓴다.
- **최대 길이 100자.** `Job.externalJobId` 컬럼이 `VARCHAR(100)`으로 이미 만들어져 있다
  (`V3__create_job.sql`). ai가 100자를 넘는 값을 돌려주면 `markStarted`가 그 값을 저장하지
  못해 막 시작한 작업의 jobId를 잃는다. UUID v4(36자)는 여유가 있지만, ai가 다른 형식을
  쓰기로 하면 이 상한을 반드시 지켜야 한다. 더 긴 값이 꼭 필요하면 컬럼 길이를 늘리는
  새 마이그레이션을 함께 만든다.

### 2.2 작업 상태 값과 전이 — 제안

- ai는 `QUEUED` / `RUNNING` / `SUCCEEDED` / `FAILED` 네 값만 돌려준다. 이미
  `AiJobStatus`(backend 쪽 변환용 enum)와 일치한다. 새 상태 값을 추가하지 않는다(필요하면
  2.3의 `progress`로 표현).
- 상태는 전이 규칙(`QUEUED → RUNNING → SUCCEEDED`, 또는 언제든 `FAILED`)을 따른다고
  **가정하지 않는다.** backend의 `Job.syncFrom`은 같은 상태 반복, 단계 건너뜀(`QUEUED`에서
  바로 `SUCCEEDED`)을 정상으로 보고 흡수한다(`docs/backend/job.md` 3.2). ai는 폴링 타이밍에
  따라 중간 상태를 못 보여줄 수 있다는 뜻이며, 이를 피하려고 애쓰지 않아도 된다.
- `FAILED`일 때는 `errorMessage`를 반드시 채운다. 2.5의 범위 규칙을 따른다.
- `SUCCEEDED`일 때는 `result`를 반드시 채운다. `result`의 모양은 작업별 이슈에서 정한다
  (이 문서에서는 다루지 않는다).

### 2.3 단계 표시(`step`, `progress`) — 제안: MVP에서 제외

- MVP에서는 두지 않는다. 클라이언트는 `QUEUED/RUNNING/SUCCEEDED/FAILED`만 보고 폴링하며,
  `job.md`도 진행률 표시를 요구하지 않는다. 필드를 추가하면 backend의 `Job` 엔티티·테이블에도
  컬럼이 늘어 두 쪽을 함께 바꿔야 한다.
- 나중에 필요해지면(사용자 체감 대기 시간이 길어지는 작업이 생기면) `progress`(0~100 정수)
  하나만 추가하는 쪽을 권장한다. `step`(문자열 단계명)은 ai 파이프라인 내부 구조를 노출하는
  것이라 API 계약에는 넣지 않는다.

### 2.4 호출 형태 (경로, 방식, 응답 코드) — 제안, ai 담당자 최종 확인 필요

| 호출 | 메서드/경로 | 성공 응답 | 용도 |
|---|---|---|---|
| 자료 준비 시작 | `POST /internal/v1/jobs/document-preparation` | `202` + `{ "jobId": "..." }` | `PythonAiClient.startDocumentPreparation` |
| 분석 시작 | `POST /internal/v1/jobs/analysis` | `202` + `{ "jobId": "..." }` | `PythonAiClient.startAnalysis` |
| 예측 시작 | `POST /internal/v1/jobs/prediction` | `202` + `{ "jobId": "..." }` | `PythonAiClient.startPrediction` |
| 상태 조회 | `GET /internal/v1/jobs/{jobId}` | `200` + `{ "jobId", "status", "result", "errorMessage", "startedAt", "finishedAt" }` | `PythonAiClient.getJobStatus`. 폴링마다 반복 호출됨. `startedAt`·`finishedAt`은 job-shell이 실제로 실행을 시작·종료한 시각(UTC, ISO 8601 `Z` 표기), 그 전이면 `null`. backend는 조회 시각이 아니라 이 값을 작업 시각으로 남긴다(#580, `job.md` D11) |

- 작업 종류별로 경로를 나눈 이유: 각 작업의 요청 바디(`AnalysisRequest`, `PredictionRequest`,
  `DocumentPreparationRequest`)가 서로 다르다. 하나의 경로(`POST /jobs`)에 `jobType`을 바디로
  받는 방식도 가능하지만, 요청 스키마가 작업마다 달라 OpenAPI 문서가 더 단순해지는 쪽(경로
  분리)을 제안한다. **열림 — ai 담당자가 FastAPI 라우팅 선호를 밝히면 그대로 맞춘다.**
- 응답 바디는 backend의 `ApiResponse`(`data`/`error` 포장) 형식을 **따르지 않는다.** 그 포장은
  backend가 "클라이언트"에게 보내는 응답 전용 규약이고, ai는 backend의 내부 호출 상대일
  뿐이라 `PythonAiClient`의 DTO(`JobStartResponse`, `JobStatusResponse`) 필드와 1:1로 맞는
  평평한 JSON이면 된다.
- 재무 데이터 적재(`DataSyncRun`)는 #135에서 `Job`(`DATA_SYNC`)을 쓰도록 바꿨다(2.13). 예측 평가는 #289에서 `Job`(`EVALUATION`)과
  이 문서의 "시작 → id 발급 → 상태 조회" 패턴을 그대로 쓰기로 정했다(2.17). 리포트 PDF를 읽고 LLM을 불러 수십 초가 걸린다.

### 2.5 오류 응답 규약

**없는 작업(404)과 일시 오류 구분 — 제안, 기존 코드와 일치**

- 모르는 `jobId`로 상태를 조회하면 ai는 HTTP `404`를 반환한다. `PythonAiClient`가 이를
  `AiJobNotFoundException`으로 변환하고, `JobService`가 `Job`을 `FAILED`로 기록한다
  (`docs/backend/job.md` 3.3).
- 그 외 오류(타임아웃, 5xx, 연결 실패 등)는 `404`가 아닌 다른 방식으로 구분되기만 하면 된다
  (지금 코드는 `AiJobNotFoundException`이 아닌 모든 예외를 "일시 오류"로 본다). backend는
  `Job` 상태를 유지하고 다음 폴링에서 다시 시도한다.
- 두 방향 모두 잘못 쓰면 문제가 생긴다(`JobService.getJob` 참고).
  - ai가 "실제로 없는 작업"에 **5xx**를 잘못 돌려주면 `AiJobNotFoundException`으로 변환되지
    않아 "일시 오류"로 처리된다. 상태가 유지된 채 다음 폴링에서 또 5xx를 받고, 그 다음도
    마찬가지로 — **영원히 끝나지 않고 계속 재시도만 하는 작업**이 된다.
  - 반대로 ai가 "진짜 일시 오류"(타임아웃 등)에 **404**를 잘못 돌려주면 `AiJobNotFoundException`
    으로 변환돼 `Job`이 곧바로 `FAILED`로 확정된다. 사실은 계속 진행 중이거나 나중에 성공할
    작업을 backend가 영구히 실패로 못박아버리는 것이다.
  - 그래서 **404는 정확히 "모르는 jobId"일 때만**, 그 외 모든 경우(일시 장애 포함)는 5xx/연결
    오류로만 응답해야 한다. 둘을 섞으면 "무한 재시도"와 "성급한 FAILED 확정" 중 하나로 반드시
    나타난다.
- ~~자료 준비 시작 호출이 실패하면(4xx/5xx 무엇이든) backend는 `markFailed`로 끝내고
  자동 재시도하지 않는다.~~ **#861에서 바뀜**: 자료 준비도 아래 #64 규칙(응답 있는 거절만 실패, 응답 없음은 다시 보냄)을 따른다(`job.md` D14).
- **#64에서 바뀜**: 분석·질문 생성과 재무 데이터 적재는 응답 있는 거절(`4xx`/`5xx`)만 실패로 끝낸다. 응답을 못 받았거나
  접수 번호를 저장하지 못한 시작은 접수됐는지 모르므로 `QUEUED`로 두고, 같은 실행 번호로 다시 보낸다(분석·질문 생성은
  상태 조회 때, 재무 데이터 적재는 스케줄러가). ai는 같은 실행 번호에 같은 작업을 돌려준다(C8, 2.13). 세부는 `job.md` 4.2 D7·D8.

**오류 메시지 범위 — 제안**

- `errorMessage`는 backend가 그대로 저장하고(`Job.errorMessage`), 그대로 클라이언트 응답에도
  노출한다(`job.md` 2.4, `GET /api/v1/jobs/{id}`의 `data.errorMessage`). 즉 ai가 보낸 문자열이
  **필터링 없이 외부에 보인다.**
- 그래서 ai의 `errorMessage`는 다음을 포함하지 않아야 한다: 스택트레이스, 내부 파일 경로,
  문서 원문/발췌, 모델명·프롬프트 같은 내부 구성 정보.
- 길이는 500자 이내를 제안한다(근거: `Job.errorMessage` 컬럼 길이에 맞춰 Flyway에서 정할 값과
  맞춰야 하므로, 구체 숫자는 마이그레이션 작성 시 한 번 더 맞춘다). **열림(정확한 글자 수).**

### 2.6 작업 상태 저장 위치 (재시작해도 유지되는지) — 결정: A(SQLite 파일)

**ai 담당자와 합의해 A로 정했다.** ai 서비스는 작업 상태를 SQLite 파일에 저장하고, 단일
인스턴스로 운영한다. 재시작 시 미종료(`QUEUED`/`RUNNING`) 작업은 다시 실행하지 않고 `FAILED`
("서버 재시작으로 작업이 중단되었습니다.")로 확정한다 — backend는 다음 폴링에서 이를 받아
`Job`을 실패로 기록한다. 구현 상세는 `docs/backend/ai-server-design.md` 2.1, 2.7.

아래는 결정 전에 검토한 선택지다.

| 방식 | 장점 | 단점 |
|---|---|---|
| A. ai도 영구 저장 (자체 DB/파일) | ai 재시작·재배포에도 진행 중 작업이 살아남는다 | ai 쪽에 저장소가 하나 더 생긴다(구현·운영 비용) |
| B. ai는 메모리만 유지 (`PythonAiClientStub`과 동일한 방식) | 구현이 단순하다 | ai가 재시작하면 모든 진행 중 작업의 `jobId`가 사라져 backend는 2.5의 "없는 작업"(404)으로 보고 `FAILED` 처리한다. 사용자가 재요청해야 한다 |

- **B를 고르면 ai는 단일 인스턴스이거나, 같은 jobId를 매번 같은 인스턴스로 보내는 라우팅
  (sticky routing)이 있어야 한다.** ai가 여러 인스턴스로 떠 있고 요청이 아무 인스턴스로나
  분산되면, 작업을 시작한 인스턴스 A의 메모리에만 그 jobId가 있고 다른 인스턴스 B는 모른다.
  이어지는 상태 조회가 B로 가면 B는 그 jobId를 모르니 404를 돌려주고, backend는 실제로는
  멀쩡히 실행 중인 작업을 `FAILED`로 확정해버린다. 이 조건(단일 인스턴스 또는 sticky
  routing)을 지키지 못하면 B는 선택지에서 제외해야 한다.
- backend 쪽은 어느 쪽이든 영향받지 않는다(`Job`은 이미 PostgreSQL에 영구 저장되고, "ai에 없는
  작업"을 `FAILED`로 처리하는 경로가 있다). 그래서 이 선택은 **ai 담당자의 운영 편의와 재배포
  빈도, 그리고 인스턴스를 여러 개 띄울 계획이 있는지에 달려 있다.**
- 제안하지는 않지만 참고: K8s 전환(#43) 이후 ai/파이프라인 쪽 파드가 아직 없어(`infra/k8s`에
  ai 매니페스트 없음) 재배포 빈도·재시작 패턴을 가늠하기 어렵다. 그 매니페스트가 나오는
  시점에 다시 논의하는 게 맞다.

### 2.7 결과 보관 기간, backend가 결과를 가져가는 시점의 책임 — 제안 + 열림

- backend는 결과 본문을 `Job` 테이블에 두지 않는다(`job.md` "작업 결과 본문은 담지 않는다").
  `Job`이 `SUCCEEDED`로 바뀔 때 호출한 `getJobStatus`의 `result`를 대상 도메인(예:
  `AnalysisService`)이 그 자리에서 읽어 자신의 테이블(`AnalysisFinding` 등)에 영구 저장하는
  모양을 전제로 한다.
- **문제**: `JobService.getJob`은 작업이 이미 종료 상태면 ai를 다시 호출하지 않는다
  (`job.md` 3.3 "종료됐거나 externalJobId가 없으면 그대로 반환"). 즉 `SUCCEEDED`로 전이되는
  **그 한 번의 호출에서** 대상 도메인이 결과 저장까지 성공해야 한다. 그 저장이 실패하면
  (DB 오류 등) 재시도할 방법이 지금 설계에는 없다. 이 흐름을 어떻게 안전하게 만들지는
  작업별 이슈(분석/예측)에서 정할 몫이지만, 공통 규약 차원에서 ai에게 다음을 요구한다.
- **요구(제안)**: ai는 `SUCCEEDED`/`FAILED`가 된 뒤에도 같은 `jobId`로 같은 `result`를
  최소 보관 기간 동안 **반복 조회 가능**해야 한다(멱등 조회). backend가 저장에 실패해 다음
  폴링에서 다시 같은 결과를 받아 재시도할 여지를 남기기 위함이다.
- 보관 기간의 정확한 값은 **열림**(제안: 24시간, ai 쪽 저장 비용과 함께 확정). 보관 기간이
  지난 뒤 조회하면 2.5의 "없는 작업"(404)과 같게 처리한다.
- **더 근본적인 문제**: backend는 "조회할 때만 갱신"한다(`job.md` "MVP 선택", `JobService`
  상단 문서). 즉 클라이언트가 폴링을 멈추면(브라우저를 닫는 등) `getJobStatus`를 다시 호출할
  일이 없다. ai가 이미 `SUCCEEDED`를 만들어놓고 보관 기간이 지나 결과를 지워버리면, backend는
  그 사실을 전혀 모른 채 나중에(보관 기간이 지난 뒤) 누군가 폴링했을 때 "없는 작업"(404)으로
  받아 `FAILED`로 확정한다 — **실제로는 성공한 작업을 영구히 실패로 기록하는 것**이다. 보관
  기간을 아무리 늘려도, 그 기간 안에 아무도 폴링하지 않으면 같은 일이 벌어진다.
- 이 문제는 이 문서만으로 닫을 수 없다. 둘 중 하나가 필요하다: (a) `job.md` 7번 미정 항목인
  **갱신 배치**(트리거 주체 미정, 스케줄러가 클라이언트 폴링과 무관하게 미종료 작업을 주기적으로
  확인)를 먼저 도입해 보관 기간 안에 backend가 반드시 한 번은 결과를 가져가게 하거나, (b) ai가
  결과를 backend의 명시적인 "확인(ack)" 없이는 지우지 않는 방식(보관 기간을 사실상 무기한에
  가깝게 둠)으로 바꾼다. **열림 — 갱신 배치 도입 여부가 먼저 정해져야 보관 기간도 의미가
  생긴다.**
- **갱신 배치를 도입해도 그것만으로는 안 풀린다.** 지금 `JobService.getJob`(`job/service/
  JobService.java`)은 `Job.status`만 `syncFrom`으로 동기화하고, `JobStatusResponse.result`를
  대상 도메인(`AnalysisService` 등)에 넘기는 경로가 코드 어디에도 없다. 즉 배치가 그냥 이
  메서드를 주기적으로 호출하도록만 만들면, `Job`은 `SUCCEEDED`로 바뀌지만 `result`는 아무도
  저장하지 않고 버려진다 — 그리고 한번 `SUCCEEDED`가 되면 `getJob`은 더 이상 ai를 호출하지
  않으므로(종료 상태) 그 뒤로는 그 `result`를 다시 받아올 방법도 없다.
- 그래서 **상태 동기화와 결과 저장은 한 묶음으로 설계해야 한다**: ai가 `SUCCEEDED`를 돌려주면
  (ㄱ) 먼저 대상 도메인이 `result`를 자신의 테이블에 저장하고, (ㄴ) 그 저장이 성공했을 때만
  `Job`을 `SUCCEEDED`(종료)로 확정한다. 저장이 실패하면 `Job`은 아직 비종료 상태로 남겨
  다음 배치/폴링에서 ai에 같은 `jobId`로 다시 물어 재시도할 수 있게 한다. 지금처럼 "조회 즉시
  `Job.status`부터 종료 확정"하는 순서로는, 배치를 도입해도 결과 저장 실패를 복구할 방법이
  없다. 이 재구성(`getJob`을 어떻게 나눌지, 대상 도메인과의 연결 지점을 어디에 둘지)은 공통
  `job` 도메인과 각 대상 도메인(분석/예측/자료 준비)이 함께 정할 몫이라 **후속 이슈로 올린다
  (4번).**
- **반영 (#63)**: `getJob`은 ai가 `SUCCEEDED`를 주면 작업 행을 잠근 한 트랜잭션에서 대상 도메인의
  `JobResultHandler`가 결과를 저장하고 완료를 확정한다. 저장이 실패하면 둘 다 되돌리고 다음 조회에서
  같은 `jobId`로 다시 받아 재시도한다(실패 횟수 한도 기본 5회, 넘으면 `FAILED`). ai/server는 끝난 작업의
  결과를 SQLite에 계속 보관하므로(#48) 재시도할 수 있다. 세부는 `job.md` 3.3.

### 2.8 중복 요청 처리, 동시 실행 개수 — 제안

> 아래 "멱등성" 두 항목은 #64 이전의 검토 기록이다. 지금 규칙은 이 절 끝의 "정리 (#64)"를 따른다.

- **멱등성**: "backend가 시작 요청을 자동 재시도하지 않는다"는 사실만으로 멱등성이 필요
  없다고 결론 내릴 수 없다. **자동 재시도가 없어도** 문제가 생기는 경우가 있다: backend가
  시작 요청을 보내고 ai가 작업을 큐에 올렸는데, 그 응답(`202`+jobId)이 네트워크 타임아웃 등으로
  backend에 돌아오지 못하면, backend는 `markFailed`로 끝낸다(`job.md` 3.3) — 하지만 ai 쪽
  작업은 이미 시작돼 계속 실행된다. 이 작업은 `externalJobId`가 backend 어디에도 저장되지
  않아 **추적할 수 없는 채로 남는다.** 이 상태에서 사용자가 같은 작업을 다시 요청하면 새
  `Job`과 새 시작 요청이 생겨 실제로는 두 개가 동시에 실행되고, 먼저 시작된 작업은 끝나도
  아무도 그 결과를 가져가지 않는다.
- 이건 자동 재시도 여부와 무관하게 **시작 호출 자체의 응답 유실**에서 생기는 문제라, 멱등성
  설계를 통째로 후속 과제로 미루지 않는다. 다음을 **열림**으로 남긴다.
  - **멱등키는 `Job.id`가 될 수 없다.** 사용자가 재요청하면 backend는 (실패로 끝난 첫
    `Job`과는 별개로) **새 `Job`을 새 id로 만든다.** 그 새 `Job.id`를 키로 보내면 ai 입장에서는
    "처음 보는 키"라서 중복으로 인식하지 못하고 그대로 또 시작해버린다 — 막으려던 중복 실행이
    그대로 재현된다. 키는 **같은 사용자 작업(의도)을 가리키는, 재요청에도 바뀌지 않는 값**이어야
    한다. 후보는 대상 식별자 자체(`documentVersionId`/`analysisRunId` 등 — 이미 `AnalysisRequest`,
    `PredictionRequest`, `DocumentPreparationRequest`에 들어있는 값) 쪽이 유력하지만, "같은
    대상에 같은 종류의 작업을 다시 요청하는 것"이 도메인별로 항상 1:1로 들어맞는지는 작업별
    이슈(분석/예측/자료 준비)에서 확인이 필요하다.
  - **키를 찾았을 때(ai가 기존 jobId를 돌려줬을 때) 어떻게 연결할지도 정해야 한다.** 첫 시도의
    `Job`은 이미 `FAILED`(종료 상태)로 남아 있고, `Job`의 상태 전이 규칙상 종료 상태에서는
    되돌릴 수 없다(`job.md` 3.1). 그러니 되살리는 대상은 첫 `Job`이 아니라 **재요청으로 새로
    만든 `Job`**이어야 한다 — 새 `Job`이 ai로부터 돌려받은(기존) `externalJobId`로 곧바로
    `markStarted`를 호출해 그 작업을 이어받는다. 첫 `Job`(이미 `FAILED`)은 고치지 않고 그냥
    고아 기록으로 남는다(`Job`은 애초에 수정 없이 쌓는 이력이라 `backend/AGENTS.md` 6번과도
    맞는다). 혹은 backend가 시작 호출 타임아웃 뒤 "ai 쪽에 이미 생겼는지" 확인할 별도 조회
    경로를 두는 방식도 대안이다. 이 중 어느 쪽으로 할지, 정확한 키는 무엇인지는 ai 담당자와
    후속 이슈(4번)에서 확정한다. (2.10의 타임아웃 설정과도 맞물린다: 타임아웃을 짧게 잡을수록
    "ai는 성공했는데 backend만 실패로 본" 상황이 더 자주 생긴다.)
- **정리 (#64, 2026-12-01)**: 멱등 키는 작업마다 실행 번호(`dataSyncRunId`, `analysisRunId`, `predictionRunId`, 자료 준비는
  `documentVersionId`)로 정했다(C8, 2.13). 키가 요청 본문에 있으므로 별도 헤더는 두지 않는다. "타임아웃 뒤 ai에 확인하는 경로"
  대안은 쓰지 않는다. 세부는 `job.md` 4.2. 작업 종류마다 키를 쓰는 방식이 다르다.

  | 작업 | 접수 불명 시작 | 키의 역할 |
  |---|---|---|
  | 분석·질문 생성 | 같은 `Job`이 저장한 요청을 상태 조회 때 다시 보내 이어받는다(새 `Job`을 만들지 않음) | 다시 보내도 한 번만 실행. 다시 분석하면 실행 번호가 새로 생겨 실패한 작업에 묶이지 않는다 |
  | 재무 데이터 적재 | 스케줄러가 같은 실행 번호로 다시 보낸다(`datasync.md` S12) | 위와 같다 |
  | 자료 준비 | 분석·질문 생성과 같다(#861부터, `job.md` D14). 그 전에는 다시 보내지 않고 `FAILED`였다 | 다시 보내도 같은 문서 버전이 두 번 준비되지 않는다. 같은 버전의 실패한 작업은 다시 시작되지 않으므로(같은 키는 처음 작업을 돌려줌), 사용자는 파일을 다시 올려 새 버전으로 준비한다. 같은 버전 재시도 기능을 만들면 키에 시도 번호를 더한다 |
- **동시 실행 개수**: 재무 데이터 적재는 이미 "한 번에 한 건"으로 backend가 제한한다
  (`entities.md` 3.3 "이미 실행 중인 적재가 있으면 건너뛴다"). 자료 준비/분석/예측은
  사용자별로 독립적인 작업이라 backend는 동시 실행 수를 제한하지 않는다. ai 서비스 자체의
  동시 처리 한도(워커 수, 큐 길이 등)는 ai 담당 영역이며 backend가 알 필요는 없다 — 다만
  한도를 넘겨 받은 요청을 어떻게 응답할지는 **열림**(예: `429` vs 큐에 쌓아두고 `202`).

### 2.9 허용 문서·기준 시점을 backend가 확정해 전달하고 ai가 바꾸지 못하게 하는 방식 — 제안 + 발견한 간극

- 원칙은 이미 세워져 있다(`backend/AGENTS.md` 6번, `entities.md` 5): 허용 문서 범위와
  기준 시점은 서버가 강제하고, LLM이 인자로 정하지 않는다. `AnalysisRequest`가 이미
  `allowedDocumentVersionIds`(목록)와 `asOfDate`를 갖고 있다(당시 모양. 2.14에서 `allowedDocuments`로 바뀜).
- **간극**: `PredictionRequest`(현재 초안)에는 `analysisRunId`와 `asOfDate`만 있고
  `allowedDocumentVersionIds`가 없다. 그런데 `entities.md` 3.5는 "ai는 기준 시점 이전에
  발행된 자료만 사용한다. 이후 발행 문서는 서버가 허용 문서에서 제외한다"고 적어, 예측도
  명시적 허용 목록이 필요함을 전제로 한다(예측 시점과 분석 시점 사이에 새로 들어온 문서가
  있을 수 있다). `PythonAiClient`/`PredictionRequest`에 `allowedDocumentVersionIds` 추가가
  필요해 보인다 — **후속 이슈로 올림(4번)**, 확정은 prediction 작업별 이슈에서.
- **ai가 바꾸지 못하게 하는 방식(제안)**: 전달은 "강제"지만 확인은 "검증"으로 한다.
  1. backend가 허용 문서 목록을 계산해 요청 바디에 통째로 넘긴다(이미 그렇다).
  2. ai/`mcp-server`의 조회 도구는 이 목록으로만 검색 범위를 제한한다(LLM이 날짜·범위를
     스스로 고르게 하지 않는다).
  3. ai가 돌려준 결과(`evidenceRef` 등)가 허용 목록 밖의 문서를 가리키면, **backend가 저장
     시점에 걸러낸다.** 숫자는 코드로 계산하고 공시와 대조한다는 원칙(`AGENTS.md` 4번)과
     같은 맥락이다 — ai의 응답이라도 그대로 믿지 않는다.
  - 걸러낸 뒤 분석 전체를 실패로 볼지, 그 항목만 버리고 나머지는 저장할지는 **열림**
    (제안: 그 항목만 버리고 경고 로그를 남긴다 — 전체 실패는 사용자 경험상 과하다).
- **2.14에서 정리(#216)**: 예측 요청에도 허용 문서를 싣고(간극 해소), 범위 밖 근거는 그 근거만 빼고 저장한다(C6).

### 2.10 호출 인증, 타임아웃 — 구현 (#114)

- **인증**: backend ↔ ai는 같은 신뢰 경계 안의 내부 호출이다(외부에 노출되지 않음). 공유
  비밀키를 헤더로 보내는 방식을 제안한다: `X-Internal-Api-Key: {값}`. 값은 환경변수로 주입하고
  (`.env.example`에는 변수명만, 루트 `AGENTS.md` 6번) backend·ai 양쪽에 같은 값을 둔다.
  변수명: backend `AI_SERVICE_API_KEY`, ai `INTERNAL_API_KEY`. mTLS 등 더 강한 방식은 MVP 범위를 넘는다고 본다.
- **backend 설정** (`infra.python-ai-client`, #114): `mode`(`AI_SERVICE_MODE`, 기본 `stub` / 실제 호출 `http`),
  `base-url`(`AI_SERVICE_BASE_URL`), `api-key`(`AI_SERVICE_API_KEY`). `http`인데 주소나 비밀키가 비어 있으면 기동 시점에 실패한다.
  구현은 `PythonAiClientHttp`(Spring `RestClient` + JDK HTTP 클라이언트).
- **HTTP/1.1 고정**: JDK HTTP 클라이언트 기본값(HTTP/2)은 `http://` 주소에 h2c 업그레이드를 시도하는데,
  ai/server(uvicorn)는 그 요청의 본문을 받지 못해 작업 시작이 `422`로 거절됐다(로컬 확인). backend는 HTTP/1.1로만 보낸다.
- **타임아웃(설정으로 조정 가능)**: 연결 타임아웃 2초(공통). 시작 호출(`startXxx`)은
  읽기 타임아웃 5초 — 작업을 큐에 올리는 것만 하므로 오래 걸리지 않아야 한다. 상태 조회는
  읽기 타임아웃 3초 — 폴링마다 호출되므로 더 짧게 잡는다. 분석·예측 자체의 실행 시간은
  비동기 처리로 가려지므로 이 타임아웃들과 무관하다.
- 타임아웃이 발생하면 2.5의 "일시 오류"로 처리한다(시작 호출은 `markFailed`, 상태 조회는
  상태 유지 후 재시도).
- **오류 구분(구현)**: 상태 조회 `404`만 `AiJobNotFoundException`이고, 그 밖의 실패(타임아웃·연결 실패·`5xx`·형식이 틀린 응답)는
  `AiCallFailedException`이다. 시작 호출의 `4xx`/`5xx`도 `AiCallFailedException`이며, 미등록 작업의 `501`(#86)은
  "ai 서비스가 아직 지원하지 않는 작업입니다."로 구분한다. 예외 메시지와 로그에는 요청·응답 본문과 비밀키를 넣지 않는다.

### 2.10.1 결정 기록: backend의 실제 HTTP 호출 구현 (#114, PR #118)

출발점: `PythonAiClient`에는 가짜 구현(`PythonAiClientStub`)뿐이라 ai/server가 떠 있어도 backend가 부르지 않았다.

#### H1. HTTP 클라이언트는 Spring `RestClient` + JDK HTTP 클라이언트

| 후보 | 판단 |
|---|---|
| **(a) `RestClient` + `JdkClientHttpRequestFactory`** (선택) | Spring Framework에 들어 있어 의존성 추가가 없다. 동기 호출이라 기존 `JobService` 흐름과 맞다 |
| (b) `WebClient` | 비동기·리액티브 의존성(webflux)이 필요하고, 호출하는 쪽이 모두 동기다 |
| (c) Boot의 자동 구성 `RestClient.Builder` | Boot 4에서는 별도 모듈(`spring-boot-restclient`)이라 의존성이 늘고, 이 클라이언트에만 쓸 설정이라 직접 만드는 편이 단순하다 |

- **클라이언트를 둘 두는 이유**: 시작 호출(읽기 5초)과 상태 조회(읽기 3초)의 타임아웃이 다르다(2.10). 주소·헤더는 같고 읽기 타임아웃만 다른 클라이언트 두 개를 만든다.

#### H2. 테스트는 `MockRestServiceServer`로 하되, 실제 연결 테스트를 하나 더 둔다

| 후보 | 장점 | 단점 |
|---|---|---|
| **(a) `MockRestServiceServer`** (선택, 주 테스트) | spring-test에 들어 있다. 경로·헤더·본문·응답 변환을 짧게 확인한다 | 실제 HTTP 클라이언트(요청 팩토리)를 바꿔 끼우므로 연결 수준의 문제를 보지 못한다 |
| (b) 로컬 HTTP 서버 | 타임아웃·연결까지 본다 | 테스트 코드가 길어진다 |

- 사용자 결정은 (a)였다. 그런데 (a)의 단점이 실제로 드러났다(H3). 그래서 JDK 내장 HTTP 서버(`com.sun.net.httpserver`, 의존성 추가 없음)로 실제 연결을 보는 테스트 하나(`PythonAiClientWireTest`)를 더 뒀다. 타임아웃은 로컬 확인으로 봤다.

#### H3. JDK HTTP 클라이언트를 HTTP/1.1로 고정한다 (로컬 확인에서 발견)

- **발견 과정**:
  1. 목 테스트는 모두 통과했다.
  2. 로컬에서 실제 ai/server(가짜 파이프라인 모드)를 띄우고 backend 구현체로 작업 시작을 불렀다.
  3. ai/server가 `422`(`body: Field required`)로 거절했다. 요청 본문이 도착하지 않았다.
  4. 원인: JDK HTTP 클라이언트의 기본 버전은 HTTP/2다. `http://` 주소에는 h2c 업그레이드(`Upgrade: h2c`)를 시도하는데, ai/server(uvicorn)는 그 요청의 본문을 받지 못했다.
  5. `HttpClient.Version.HTTP_1_1`로 고정하자 같은 확인이 모두 통과했다.
  6. 회귀 테스트(`PythonAiClientWireTest`)가 수정 전 코드에서 `Upgrade: h2c` 헤더 때문에 실패하는 것을 확인했다.
- **버린 대안**: ai/server 쪽에서 h2c를 받게 하기. uvicorn 설정을 바꿔야 하고, 내부 호출에 HTTP/2가 필요한 이유도 없다.

#### H4. 오류는 "없는 작업"과 "그 밖의 실패" 둘로만 나눈다

- 상태 조회 `404`만 `AiJobNotFoundException`(작업 `FAILED` 확정)이다. 타임아웃·연결 실패·`5xx`·형식이 틀린 응답은 모두 `AiCallFailedException`(일시 오류, 다음 폴링에서 재시도)이다. 둘을 섞으면 "무한 재시도"나 "성급한 실패 확정"이 생긴다(2.5).
- 시작 호출의 `4xx`/`5xx`는 모두 `AiCallFailedException`이고 호출한 쪽이 `markFailed`로 끝낸다. 그중 `501`(#86 미등록 작업)만 "ai 서비스가 아직 지원하지 않는 작업입니다."로 문구를 나눴다. 사용자가 "고장"과 "아직 없음"을 구분할 수 있게 하려는 것이다.
- `AiCallFailedException`을 새로 둔 이유: 기존 `JobService`는 `AiJobNotFoundException`이 아닌 `RuntimeException`을 일시 오류로 본다. 그 규칙을 바꾸지 않으면서, 호출 실패를 다른 런타임 오류(버그 등)와 로그에서 구분하려고 이름 있는 예외를 뒀다.
- 응답이 `2xx`여도 `jobId`나 `status`가 비어 있으면 실패로 본다.

#### H5. 설정 이름

- `AI_SERVICE_BASE_URL`, `AI_SERVICE_API_KEY`: 2.10의 제안 그대로다. 값은 ai/server의 `INTERNAL_API_KEY`와 같은 Secret에서 읽는다(infra PR #117).
- `AI_SERVICE_MODE`(`stub`/`http`)는 새로 붙였다. 없으면 배포에서 relaxed binding 이름(`INFRA_PYTHONAICLIENT_MODE`)을 써야 해서 다른 두 값과 이름이 어긋난다.
- `http`인데 주소나 비밀키가 비어 있으면 기동 시점에 실패한다. 설정이 잘못된 채 떠서 모든 작업이 시작 실패로 쌓이는 것보다 낫다.
- 모드 기본값은 `stub`이다. 로컬 개발과 테스트는 ai/server 없이 돌아간다.

#### H6. 비밀키와 본문을 남기지 않는다

- 예외 메시지와 로그에는 요청·응답 본문을 넣지 않는다. 상태 코드와 예외 종류만 쓴다. ai의 `422` 응답처럼 본문에 요청 필드 위치가 담길 수 있고, 작업 실패 사유는 사용자에게 그대로 보이기 때문이다.
- 설정 객체(`PythonAiClientProperties`)의 `toString`은 비밀키를 `****`로 가린다(설정 출력·디버그 로그 대비).

### 2.11 파일 접근 방식 (`fileStorageKey`) — 결정 (2026-11-26, #86)

| 자료 | 저장 위치 (배포) | 관리 |
|---|---|---|
| 사용자 입력 파일 (예산서, 근거자료 업로드) | S3 (`S3_BUCKET`) — backend `FileStorage` (#89) | backend |
| 공시 원본 (DART 등, `pipelines/collectors` 수집분) | ai 쪽 저장소 | ai |

- `fileStorageKey`는 backend `FileStorage`가 발급한 키다. 형식은 `<UUID><확장자>`이고, S3에서는 버킷
  최상위 키, 로컬에서는 backend 저장 폴더(`FILE_STORAGE_DIR`) 기준 파일 이름이다.
- 자료 준비 작업에서는 ai/server가 이 키로 원본을 로컬 경로로 준비해 파이프라인에 넘긴다
  (`ai-server-design.md` 2.6.1). ai 파이프라인 코드는 S3를 직접 다루지 않는다.
- 그래서 ai/server 실행 환경에는 S3 읽기 권한(IRSA)과 `S3_BUCKET`·`AWS_REGION`이 필요하다.
  ai/server의 K8s 매니페스트와 권한 구성은 infra 담당이다(아직 없음).
- backend는 공시 원본을 저장하거나 S3에 올리지 않는다.
- 이전 제안(backend·ai가 같은 공유 볼륨을 마운트)은 쓰지 않는다. 로컬 개발에서만 두 서버가 같은 폴더를 본다.
- 업로드 원본의 보관·삭제 정책은 아직 정하지 않았다(루트 `AGENTS.md` 7번).

### 2.12 파이프라인 호출 방식 (파이썬 함수 호출 여부) — 제안, ai 담당자 최종 합의 필요

- **제안: HTTP(FastAPI)**, 함수 직접 호출(JNI, 프로세스 내 Python 임베딩 등)은 채택하지 않는다.
- 이유:
  1. 언어가 다르다(backend는 Java/Spring, ai는 Python). 같은 프로세스에 묶으면 배포·장애
     격리가 모두 얽힌다.
  2. `PythonAiClient`는 이미 "구현체는 설정으로 교체"(`infra.python-ai-client.mode`,
     지금은 `stub`)하는 모양으로 설계돼 있다. 함수 호출은 이 교체 가능성(원격 HTTP 구현체로
     바꿔 끼우는 것)과 맞지 않는다.
  3. K8s 전환(#43)으로 backend/frontend는 이미 별도 파드가 됐다(DB는 #76부터 RDS). ai도 같은 방향으로
     갈 것이 자연스럽고, 별도 파드라면 네트워크 호출(HTTP)만 가능하다.
- **열림**: ai 담당자가 다른 이유로 함수 호출이나 다른 프로토콜(gRPC 등)을 선호하면 이 제안을
  바꿀 수 있다. 이 문서의 나머지 항목(2.4, 2.9, 2.10)은 HTTP를 전제로 적었다.

### 2.13 재무 데이터 적재 — 구현 (#135)

담당: 배치를 돌리는 일(스케줄·시작·결과 확인·이력·판 전환)과 ai/server 작업 추가는 **backend**, 수집기
(`pipelines/collectors/dart_xbrl.py`)·적재기(`pipelines/loaders/xbrl.py`) 코드는 **ai**(사용자 확인, 2026-11-27).
자료 준비 파싱 함수(#134)는 ai 담당이다. 설계와 결정 이유는 `docs/backend/datasync.md`.

| 호출 | 메서드/경로 | 요청 | 결과(`result`) |
|---|---|---|---|
| 적재 시작 | `POST /internal/v1/jobs/data-sync` → `202 { jobId }` | `{ dataSyncRunId, corpCodes: [DART 고유번호], start, end, activeVersion, force, companies }`(`yyyy-MM-dd`) | 새 판: `{ duckdbPath, filings, replaced, collected: { 고유번호: 수집 통계 }, failedSteps, rawOnly, parsePending, embed, documentList, loaded, stageFingerprints, stages, timings }`. 변경 없음: `{ unchanged: true, basedOnDataVersionId, filings, replaced, collected, failedSteps, rawOnly, parsePending, stageFingerprints, stages, timings }` |

- **대상 회사 목록(#902)**. 대상 회사는 research 회사 표의 켜진 회사다(`company-master.md`).
  - 요청 `companies`: `[{ corpCode, shortName, name, stockCode, newsQueries, irLinks }]`. `corpCodes`와 같은 회사를 같은 순서로 담는다. `stockCode`는 비상장이면 `null`(시세·애널리스트 리포트 수집 없음), `newsQueries`는 비면 수집기가 `name`을 쓴다. 없어도 된다(이전 backend). `corpCodes`는 예전 job-shell·수집기와 맞도록 그대로 둔다.
  - `irLinks`(#914): 관리자가 넣은 분기 IR 링크 `[{ fiscalPeriod: YYYYQn, url: http(s) 2,048자 이하, publishedDate: yyyy-MM-dd }]`. 분기 순서이고, 회사·분기마다 하나다(어긋나면 job-shell `422`). 링크가 없으면 `[]`. 수집기에는 `company["ir_links"]`(snake_case, 날짜는 `YYYY-MM-DD` 글자)로 간다. 링크 수집기(#915)의 규칙(중범님과 합의, #915 댓글)은 아래와 같다.
    - 주소가 바뀌면 다시 받아 덮어쓴다.
    - 관리자 발표일을 그대로 문서 `published_date`로 쓴다(메타 `date_source: "admin_link"`).
    - 받은 내용이 `%PDF-`로 시작하지 않으면 거절하고 적재 결과에 실패로 남긴다.
    - 링크가 없는 분기는 지금 사이트 수집기(3사)를 쓴다.
  - 결과 `collected[<고유번호>].ir.links`(#915·#945): `saved`·`exists`(개수), `redated`(발행일만 고친 분기), `failed: [{ fiscal_period, url, reason }]`. research는 적재가 끝나면 이 값으로 링크마다 마지막 결과(`OK`·`FAILED`·이유)를 남긴다. 판을 바꾸지 않는 결과(변경 없음 등)도 같다.
    - 요청 뒤에 넣거나 주소를 바꾼 링크(같은 주소로 되돌린 경우 포함)는 성공·실패 모두 반영하지 않는다.
    - `failed`에 같은 분기·같은 주소가 있으면 실패, 없으면 성공이다.
    - `links`·`failed`가 없거나 `failed`가 객체만 든 목록이 아니면(예전 수집기·수집 실패·모양이 틀림) 그 회사는 그대로 둔다. 수집기는 정상 결과에 늘 `failed` 목록(빈 목록 포함)을 넣는다.
    - 결과는 읽은 뒤 주소가 바뀌지 않았을 때만 조건부로 쓴다. 관리자 수정과 겹쳐도 그 수정을 되돌리지 않는다.
  - job-shell → 수집기: 회사 정보가 있고 수집기가 `company` 키워드 인자를 받으면 회사마다 `collectors.sync.collect(corp_code, start, end, raw_dir, company={ corp_code, short_name, name, stock_code, news_queries })`로 부른다. 받지 않으면 지금처럼 고유번호만 넘긴다.
  - job-shell → 적재기: 적재기가 `companies` 키워드 인자를 받으면 `loaders.sync.load(..., companies=[…])`로 넘긴다(새 판에 회사 표를 남길 때 쓴다, #904). `previous`와 함께 넘길 수 있다.
  - ai가 인자를 받기 전까지 동작은 같다. 받는 쪽 구현은 #904.
- **바뀌지 않은 단계 건너뛰기(#487·#488, 2026-12-07 ai 담당과 합의)**. 결정 이유는 `datasync.md` S22.
  - 요청 `activeVersion`: 비교 기준 판 `{ dataVersionId, duckdbPath(운영은 S3 키), stageFingerprints: { 단계 이름: 지문 } | null }`. 실행을 만들 때 활성이던 판이고, 다시 보낼 때도 같다. 활성 판이 없거나 `force`면 `null`이다.
  - 요청 `force`: 관리자 "다시 만들기"면 `true`. 바뀌지 않은 단계도 다시 만든다.
  - 두 값은 없어도 된다(이전 backend). 없으면 지금처럼 전체를 다시 만든다.
  - job-shell → 적재기: 기준 판과 지문이 있고 `force`가 아니면 `loaders.sync.load(..., previous=…)`를 부른다. `previous`는 `{ dataVersionId, stageFingerprints, fetchDuckdb }`이고, `fetchDuckdb()`는 지난 판 파일을 로컬로 받아 경로를 돌려준다(부를 때만 받고, 적재가 끝나면 지운다. 로컬은 그 파일을 그대로 쓴다). **돌려준 파일은 읽기 전용이다.** 로컬에서는 지금 활성 판 파일 그대로라 고치면 운영 중인 판이 바뀐다. 바뀐 부분은 새 판 파일(`out`)에만 쓴다. 적재기가 `previous` 인자를 받지 않으면 넘기지 않는다(건너뛰기를 붙이기 전 적재기는 그대로 동작).
  - 적재기 → job-shell: `stageFingerprints`(새 판의 **전체** 단계 지문, 건너뛴 단계는 이전 지문 그대로), `stages`(`{ 단계 이름: "skipped" | "rebuilt" }`), 모든 단계가 바뀌지 않았으면 `unchanged: true`(판 파일을 만들지 않아도 된다).
  - **문서만 건너뛴 날**(`stages.documents == "skipped"`, 재무 판 등은 다시 만듦): 워커는 이전 문서 목록을 모르므로 `documentList`·`embed`를 `null`로 보낸다. research가 기준 판의 문서 목록(`DataVersionDocument`, `validTo` 포함)과 `embed`를 새 판에 옮긴다. 원문 표(`doc.doc_table`)는 ai가 지난 판 DuckDB에서 새 판으로 옮긴다. 이때 문서 목록을 보내면 계약 위반으로 완료하지 않는다(옮길 목록과 섞이지 않게). 공시·IR이 비었다고 판을 유지(S20)하지 않는다.
  - job-shell → research: `unchanged`면 S3에 올리지 않고 `duckdbPath` 없이 `basedOnDataVersionId`(비교 기준 판 번호)를 돌려준다. 기준 판 없이 `unchanged`를 받으면 계약 위반으로 적재 실패다. 모양이 틀린 값은 버린다. 지문(`stageFingerprints`)이 틀리면 새 판은 지문 없이 저장되고 다음 적재가 전체를 다시 만든다. 단계 결과(`stages`)는 틀린 항목만 버리고 맞는 항목은 남긴다. research가 `documents: skipped`로 문서 승계를 정하므로, 다른 단계 값이 틀렸다고 이 표시까지 버리면 문서 연결 없는 판이 활성화될 수 있다. 지문이 맞으면 다음 적재는 그대로 건너뛸 수 있다(다시 만드는 범위는 지문만으로 정한다).
  - research: 새 판이면 `stageFingerprints`를 `data_version.stage_fingerprints`(JSONB)에 저장한다. 모양이 틀리면 완료하지 않는다. job-shell이 틀린 지문을 버려 `null`로 오면(또는 적재기가 지문을 주지 않으면) **새 판은 지문 없이 그대로 완료**하고, 다음 적재는 기준 판에 지문이 없어 전체를 다시 만든다. `unchanged`면 결과의 기준 판이 실행의 기준 판·지금 활성 판과 같고 `force`가 아닐 때만 판을 유지하고 성공으로 남긴다(`warnings.keptReason: unchanged`). 아니면 완료하지 않는다.
  - 단계 이름(확정, 2026-12-07 ai 담당): `financials`, `prelim`, `market`, `news`, `disclosures`(#512), `documents`. 대체 루프·원문 표(`doc_tables`)·잠정실적 글(`prelim_documents`)은 `documents`에 들어간다. 시간 기록(`timings`, S21)의 세부 단계와 지문 단계는 같은 이름을 쓰되, 시간 기록이 더 잘게 나뉜다.
- 통합 수집·적재 연결(#281): job-shell이 `collectors.sync.collect`와 `loaders.sync.load(out, zips, corp_codes)`를 호출한다(택소노미는 적재기가 코드 옆 JSON을 읽어 따로 받지 않는다, #708). 수집은 회사별, 적재는 한 실행의 회사 목록을 넘겨 한 번 호출한다.
- 문서 단계가 실패해도 유효한 DuckDB 판은 S3에 올리고 성공 결과를 반환한다. `failedSteps`는 고정 단계명(`documents`, `dart_documents`, `repair`, `prelim_documents`, `news`, `market`, `disclosures`, `links`), `rawOnly`·`parsePending`은 0 이상 정수다. job-shell은 개별 문서 실패(`failed_docs`)와 뉴스·시세·수시공시·선 판 적재 오류(`stats["news"|"market"|"disclosures"|"links"].error`, #506·#512)도 해당 단계 경고에 포함하고, 경고에는 예외 원문·원본 경로를 싣지 않는다. research는 이 요약을 실행 이력에 저장한다.
- 공용 문서 목록(#288·#325): `embed`는 판의 공용 문서 조각을 만든 임베딩 모델 `모델@커밋`(문서 적재가 없으면 `null`), `documentList`는 판에 들어간 문서(재사용 포함)다. 항목은 `documentKey`, `docVersion`(`문서 키@지문`), `corpCode`, `docType`(`DART`/`IR`/`PRELIM`), `title`, `publishedDate`, `validTo`, `sha256`, `parseStatus`, `ready`, `reason`, `chunks`·`units`·`storedChunks`·`storedUnits`, `sourceFile`·`docJson`(각각 `raw/`·`documents/` 기준 상대 위치, 절대 경로는 job-shell이 비움)이다. 정기공시(`DART`)에는 전체 요약 `summary`와 `summaryVersion`이 함께 올 수 있다. 둘 중 하나가 없거나 길이 제한(1만 자·100자)을 넘으면 요약만 버리고 문서는 등록한다. 요약은 `document_summary`에 문서 버전·요약 버전마다 한 번 쌓고, 이미 등록한 문서 버전에도 붙인다. research는 `ready=true`만 `Document`·`DocumentVersion`으로 등록해 새 판의 문서 목록(`DataVersionDocument`)에 묶고, 나머지는 `warnings.notReadyDocuments`(문서 키·사유 코드)로 남긴다. 받은 목록 전체는 `data_sync_run.documents`에 추적용으로 남긴다. 목록 모양이 다르거나 준비된 문서가 있는데 `embed`가 없으면 판을 올리지 않는다(job-shell)·완료하지 않는다(research). 설계는 `document.md` 8장.

- 상태 조회 규약은 다른 작업과 같다(2.4). 화면이 폴링하지 않으므로 backend 스케줄러가 1분마다 확인한다.
- **멱등(다른 작업과 다름)**: 같은 `dataSyncRunId`로 다시 오면 ai/server는 새로 만들지 않고 처음 작업의 `jobId`를 돌려준다(두 번째 요청 내용은 쓰지 않음). 그래서 backend는 시작 실패 중 **응답이 온 거절**(`4xx`/`5xx`)만 `markFailed`로 끝내고, 응답을 못 받았거나 받은 번호를 저장하지 못한 작업은 QUEUED로 두고 다음 확인 때 다시 보낸다(2.5·2.8과 다름, `datasync.md` S12).
- ai/server는 한 번에 적재 하나만 실행한다(원본 폴더를 나눠 쓰므로, `datasync.md` S13).
- job-shell은 `DATASYNC_DATA_DIR`이 있으면 `PIPELINE_MODE`와 상관없이 이 작업을 실제로 받는다(#215, `datasync.md` S16). 없으면 실제 모드는 `501`, 가짜 모드는 늘 실패한다(가짜 판을 만들지 않게).
- 새 파일은 `<DATASYNC_DATA_DIR>/duckdb/finance-<dataSyncRunId>.duckdb`(판마다 다른 파일). `S3_BUCKET`이 있으면(운영) S3 `duckdb/finance-<dataSyncRunId>.duckdb`에 올린 뒤에만 성공하고, `duckdbPath`는 그 **S3 키**다(#215, `datasync.md` S15). backend는 `duckdbPath`를 `DataVersion.filePath`로 남기고 파일을 열지 않는다. 업로드 실패 문구: "재무 데이터 판을 저장하지 못했습니다."
- 실패 문구: "DART API 키가 설정되지 않았습니다." / "DART에서 공시를 받지 못했습니다." / "적재할 공시가 없습니다." / "재무 데이터를 적재하지 못했습니다." (내부 경로·키·예외 원문 없음)
- 읽기 연결(#266): research가 조회 순간의 활성 판 `{ id, duckdbPath }`를 retrieval에 전달한다. `duckdbPath`는 업로드가 끝난 S3 키이며 retrieval이 같은 버킷에서 내려받아 읽기 전용으로 연다. 화면용 HTTP 계약·오류 변환은 [공시·재무 조회](filing.md)를 따른다. 분석의 기준 시점·허용 문서 계약(2.14)은 별도로 유지한다.
- 열린 것: 지난 판 보관 기간, ai/server 이미지의 수집·적재 의존성(#109와 함께)

### 2.13.1 뉴스 실시간 검색·기사 고르기 (#686·#687) — 구현됨

작업 큐를 거치지 않는 **동기 내부 경로**다. job-shell(`job_shell/news.py`)이 경로를 열고, 수집기(`collectors.news_live`의 `search`·`pin`, ai 코드)는 데이터 적재처럼 실행할 때 불러 부른다. 수집기가 있는 ingestion-worker에서만 동작하고, 없는 서버(agent)는 `501`이다. 화면 API는 `api-spec.md` 7.3, 결정은 `document.md` 12장.

| 경로 | 요청 | 응답 |
|---|---|---|
| `POST /internal/v1/news/live-search` | `{ query: 1~100자, corpCode: DART 고유번호 8자리, display: 1~50(기본 30), sort?: date(기본)·sim, asOfDate?: YYYY-MM-DD, company?: { shortName: 1~20자, name: 1~100자 } }` | `200 { items: [ 문서 카드(kind news) + item(네이버 원본) ] }` |
| `POST /internal/v1/news/live-thumbnails` | `{ urls: 1~50개(각 2048자 이하) }` | `200 { items: [ { url, imageUrl } ] }` — 요청 순서·중복 제거. 목록 밖 언론사·robots 불허·못 받은 주소는 `imageUrl: null`. 저장하지 않는다(#820·#821) |
| `POST /internal/v1/news/pins` | `{ corpCode, query?: 100자 이하, item: 네이버 원본, company?: { shortName, name } }` | `200 { articleId, selectedFile, page, publishedDate }` |
| `POST /internal/v1/news/pins/lookup` | `{ articleIds: 1~50개, asOfDate?: YYYY-MM-DD }` | `200 { articles: [ { article_id, title, publisher, published_date, url, description, body_text, image_url, corp_codes, cite, requested_ids } ], missing: [기사 ID] }` |

- `company`(#913): research가 회사 표에서 그 고유번호의 회사(꺼진 회사 포함)를 찾으면 싣는다. 수집기가 `company` 인자를 받을 때만 job-shell이 넘기고, 그때는 수집 설정(`news_sources.json`)에 없는 회사도 검색·고르기를 받는다. 카드의 `company`는 `shortName`이다. 없거나 예전 수집기면 지금처럼 수집 설정으로 회사를 확인한다(없는 회사는 `422`).

| 상태 | 뜻 | research |
|---|---|---|
| `422` | 입력 모양 오류(고르기 `item`에서 파서가 글자로 읽는 칸 `title` · `description` · `summary` · `pubDate` · `publishedAt` · `originallink` · `url` · `link`가 글자가 아님 포함, `raw` 감싸기는 안쪽 항목을 본다), 뉴스 수집 대상이 아닌 회사, 주소 없음 · 목록 밖 언론사(`detail`이 사유 문구. 입력 모양 오류는 `detail`이 목록이라 research는 고정 문구를 쓴다) | `400 C001`, 사유 문구면 그대로 |
| `501` | 수집기·적재 모듈이 없는 서버, 적재 원본 폴더(`DATASYNC_DATA_DIR`)가 없는 서버(고르기·고른 기사 읽기) | `503 D002` |
| `503` | 네이버 키(`NAVER_API_KEY_ID` · `NAVER_API_KEY`)가 없음 | `503 D002` |
| `502` | 네이버 호출 · 원본 저장 실패 | `503 D002` |

- `sort`는 네이버 정렬이다(#733). `asOfDate`를 주면 발행일(카드 `date`, KST)이 그 이하인 기사만 돌려준다. 발행일을 알 수 없는 기사는 뺀다(기준 시점을 확인할 수 없으므로). 사용자 실시간 검색(research)은 기준 시점 없이 부르고, 카드 구성 Agent의 네이버 검색(#735)은 캔버스 기준 시점을 넘겨 서버가 거르게 한다.
- 고르기 응답의 `publishedDate`와 고른 기사 읽기(`pins/lookup`)의 `published_date`는 **고를 때 원본에 고정한 발행 시각**(KST 날짜)이다(#758, #761). 처음 고를 때 원문 페이지를 받았으면 그 시각, 못 받았으면 네이버 `pubDate`이고, 다시 골라도 처음 값을 유지한다. 적재(`loaders/news.py`의 `published_at(fixed, page, item_time)`)도 고정 시각을 1순위로 쓰고, 회사 일부만 적재해도 다른 회사로 고른 원본의 고정 시각을 쓴다. 그래서 적재 전후로 발행일이 같다. 알 수 없으면 `publishedDate: null`, 고른 기사 읽기에서는 `missing`이다.
- 고른 기사 읽기는 판에 들어가기 전의 고른 기사를 판과 같은 칸(snake_case, retrieval `get_news_articles`와 같음)으로 준다. 고른 적 없는 ID·모양이 틀린 ID(16자리 16진수가 아님)·발행일을 알 수 없는 기사·`asOfDate`보다 뒤인 기사는 `missing`이다. `body_text`는 원문 페이지를 받았으면 본문, 아니면 `null`. 쓰는 곳: research 적재 전 기사 열기(#760)·카드 구성 확인(#759), retrieval `get_news_articles`(#735 D5). 설계는 `news-live-agent.md`(#735) D3·D4.
- 고르기의 `item` 칸 타입은 원본을 저장하기 **전에** job-shell이 본다. 잘못된 원본이 남으면 다음 뉴스 재생성(파서)이 깨지기 때문이다(#693 리뷰).
- 고르기는 원본을 `DATASYNC_DATA_DIR/raw/news_selected/`에 남긴다. 다음 적재 배치가 판에 넣는다(`docs/ai/news-market-loading.md` 8장).
- 인증은 다른 내부 경로와 같은 `X-Internal-Api-Key`다.

### 2.14 분석·예측 호출 계약 (#216) — 구현됨

> **구현 범위:** 요청·결과 봉투, 결과 확인, 근거 범위·발행일 검증은 구현됐다. 검토 Agent는 허용 문서 중 공용 문서(IR·공시 원문·잠정실적)의 원문 조각을 retrieval `search_documents`로 검색해 근거로 쓴다(#450, PR #492). 캔버스의 공용 문서 카드는 요약하지 않고 검색 범위로 써서, 이어진 주장의 문서 검색을 그 문서로 좁힌다. 허용 공용 문서가 없거나 판에 임베딩 모델(`embed`)이 없으면 검색을 끄고 경고를 남긴다. **뉴스 근거(`[news:{articleId}]`)는 아직 나오지 않는다**(agent에 뉴스를 읽는 경로가 없음). 확인 방식은 C10의 뉴스 행.

담당: `libs/job-shell`(작업 종류·경로·요청·결과 봉투)과 research(무엇을 보내고 어떻게 검증·저장할지)는 **backend**가 정한다. 파이프라인 함수 안쪽(분석·예측 로직, LLM, 근거 찾기)은 **ai**다. 그래서 이 절은 backend가 정하고 ai에는 "이 모양으로 만들 수 있는지"만 확인받는다(2026-11-30).

#### 결정

| # | 결정 | 후보 | 선택과 이유 | 버린 안 |
|---|---|---|---|---|
| C1 | 작업 종류 | (a) 하나(검토→질문 단계) (b) 둘 | **(b) `ANALYSIS`(검토), `PREDICTION`(질문)** — `JobType`과 테이블(`analysis_run`, `prediction_run`)이 이미 둘이고, 질문만 다시 돌리거나 실패를 나눠 볼 수 있다. 화면 진행 바(검토 → 질문)는 research가 두 작업을 이어 보여 준다 | (a): 질문만 다시 돌릴 수 없고 실패 위치가 섞인다 |
| C2 | 기준 시점(`asOfDate`) | (가) 캔버스 분기의 마지막 날 (나) 그 분기 실적 공시가 나온 뒤 | **(가)** — 이 서비스는 "그 분기가 끝난 시점까지의 정보로 이후를 예측하고, 이후 자료로 평가"한다. 화면 데모의 기준(발행일의 분기 ≤ 캔버스 분기)과 같다. 화면이 보내지 않고 **서버가 캔버스 분기에서 계산**한다(기준 시점은 서버가 강제, 루트 `AGENTS.md` 4장) | (나): 그 분기 실적을 근거로 쓸 수 있지만, 평가 기준(이후 자료)이 한 분기 밀리고 데모와 달라진다 |
| C3 | 사용자 컨텍스트 | (a) 화면 입력 (b) 캔버스 메모로 대신 (c) 둘 다 | **(c)** — "지시" 메모는 캔버스 스냅샷으로 가고, 이번 실행에만 쓸 기준은 선택 입력(`userInput`, 없으면 `null`)으로 받는다. 입력칸은 #220. 팀 프로필(`profileSnapshotJson`)은 MVP 제외라 `userInput`으로 바꾼다 | (a)만: 입력이 생기기 전엔 분석을 못 함 / (b)만: `analysis_run.user_input`과 규칙("요청마다 입력")이 따로 논다 |
| C4 | 활성 재무 데이터 판이 없을 때 | (a) 분석을 막음 (b) `null`로 보냄 | **(b)** — agent는 DuckDB 없이 하고 결과에 그 사실을 남긴다. 운영 적재(#215) 전이나 로컬에서도 분석이 막히지 않게 | (a): 적재가 한 번도 성공하지 않으면 분석 전체가 막힌다 |
| C5 | 허용 문서가 0개, 예산서(`BUDGET`) | (a) 거절(지금 job-shell은 최소 1개, ERD는 예산서 1개 필수) (b) 허용 | **(b)** — 캔버스의 공시 표만으로도 분석할 수 있다. **예산서는 MVP에서 선택**이다(있으면 최대 1개, `role=BUDGET`). 지금은 업로드 때 예산서로 지정하는 방법이 없고 예산서 파일 형식도 미정(루트 `AGENTS.md` 7장)이라, 필수로 두면 분석을 시작할 수 없다. 형식과 지정 방법이 정해지면 필수로 바꿀지 다시 정한다(ERD 4장 함께 고침). 비었다고 전체 문서로 되돌리지 않는다(루트 `AGENTS.md` 4장) | (a): 업로드 없는 캔버스와 예산서 지정 기능이 없는 지금은 분석을 못 한다 |
| C6 | 근거가 허용 범위 밖일 때 | (a) 작업 실패 (b) 그 근거만 빼고 저장 | **(b)** — research가 저장할 때 걸러내고 뺀 개수를 결과에 남긴다(2.9 제안 확정) | (a): 근거 하나 때문에 검토 전체를 잃는다 |
| C7 | 결과 저장 | (a) 항목별 테이블(`analysis_finding`) (b) JSON 통째로 | **(b) JSONB + `schemaVersion`** — 화면이 쓰는 결과(`claims`, `insights` 등)가 커서 지금 `analysis_finding`(지표·공시값·일치 여부) 모양과 맞지 않는다. 자료 준비 결과와 같은 방식. 테이블 변경은 #218 | (a): 결과 모양이 바뀔 때마다 마이그레이션이 필요하다 |
| C8 | 다시 보내기 | — | 실행 번호(`analysisRunId`, `predictionRunId`)를 멱등 키로 쓴다. 같은 번호로 다시 오면 job-shell은 처음 작업의 `jobId`를 돌려준다(2.13 적재와 같은 방식) | — |
| C9 | 기준 시점 이후 재무 수치·표 근거 | (a) 읽을 때만 거름 (b) 저장할 때만 거름 (c) 둘 다 | **(c)** — 활성 판(C4)에는 기준 시점 이후에 발행된 공시(예: 5월의 1분기 실적)도 들어 있어서, 판 단위로는 기준 시점을 지킬 수 없다. **읽을 때** retrieval과 근거 줄 만들기가 기준 시점 이전 것만 쓰고, **저장할 때** research가 근거의 발행일을 다시 확인한다(아래 "기준 시점 필터"). 기준 시점은 `JobContext`에서 오고 LLM이 정하지 않는다 | (a): ai 쪽 실수를 서버가 다시 잡지 못한다 / (b): 미래 수치를 본 채 글(`note`·`insights`)을 쓸 수 있다 |
| C10 | 근거 ID가 "있는 것"인지 어디까지 확인하나(C6) | 근거 종류별로 아래 | **표 셀 `[{tableId}#r{행}c{열}]`**: 스냅샷의 표 카드 중 `tableId`가 같고 행이 `rows`, 열이 `cols`에 있는 카드가 있으면 있음. 사용자가 고친 셀(`edits`)도 근거로 인정한다(캔버스에서 사람이 맞춘 값). 비교·시각화 카드는 원본 표 카드의 셀을 인용하므로 같은 규칙. **대시보드 `dash:{panelId}#…@{열}`**: 스냅샷에 그 `panel`의 대시보드 카드가 있으면 있음. 행 이름·열은 보지 않는다(캔버스에 패널 내용이 없다). **문서 `doc:{id}`·`doc:{id}#f{번호}`**: `id`는 문서 버전 번호(`documentVersionId`)이고 허용 문서에 있으면 있음. `#f{번호}`는 보지 않는다. 캔버스 문서 카드의 `docId`(문서 번호)와는 비교하지 않는다 (2026-11-30, #218) | 대시보드 행·열까지 확인: 패널 데이터를 따로 읽어야 해 MVP 범위를 넘는다 / 문서 번호로 확인: 같은 문서의 다른 버전을 구분하지 못한다 / 고친 셀 제외: 사용자가 맞춘 값을 근거로 쓸 수 없다 |
| C10 (뉴스) | 뉴스 근거 `[news:{articleId}]`가 "있는 기사"인지 어떻게 확인하나 (#322) | (a) 형식과 발행일 ≤ 기준 시점만 확인 (b) 저장할 때 retrieval 기사 열기(`POST /internal/v1/news/articles/{articleId}`)로 존재와 기준 시점 확인 | **(a)로 시작하고, 필요하면 (b)를 더한다** (2026-12-07, 뉴스·시세 적재 담당과 합의). 뉴스는 허용 문서 목록에 없어 다른 근거처럼 목록으로 확인할 수 없다. 지금은 agent에 뉴스 경로가 없어 이 근거가 나오지 않으므로 경로를 붙일 때 구현한다. 근거의 `publishedDate`는 retrieval 응답의 발행일을 그대로 싣는다. 기사 ID는 판이 바뀌어도 retrieval이 별칭 표(`news.article_alias`)로 찾으므로 예전 판의 ID도 열린다. 요약(`SUMMARY`, #703)과 애널리스트 Agent(`ANALYST_VIEW`, #663)는 **같은 기사의 고른 뉴스 카드**(`docId` = `news:{articleId}`)가 있고 근거의 `cardId`가 그 카드이며 발행일 ≤ 기준 시점이면 인정한다. 둘러보기 연간(`ANALYST_INSIGHT`, #669)은 고른 카드가 없어 형식(16자리 16진수)과 발행일만 본다. 검토(`ANALYSIS`)는 아직 뉴스 근거를 C6에 따라 범위 밖으로 빼고 저장한다 | (b)부터: 결과를 저장하는 트랜잭션 앞에 근거마다 외부 호출이 생기는데, 근거가 아직 나오지 않아 지금 필요하지 않다 / 확인 없이 인정: 없는 ID나 기준 시점 뒤 기사를 걸러내지 못한다 |

#### 회사 목록 (#917)

분석(`ANALYSIS`)·카드 구성·정리·보고서·애널리스트 Agent·둘러보기 애널리스트 Agent 요청은 `companies`를 함께 싣는다.
- 모양: `[{ corpCode, shortName, name, stockCode, industry, industryName, enabled }]`. research 회사 표 전체(꺼진 회사 포함, 목록 순서)다.
- agent는 하드코딩한 회사 표 대신 이 목록으로 고유번호·이름을 맞추고, `industryName`을 프롬프트 업종 전제에 넣는다(`company-master.md` 5.3·7.1).
- 없으면(예전 research) agent는 지금 회사 표로 동작한다. job-shell은 목록이 있을 때만 payload에 싣는다(없을 때 payload 모양이 예전과 같다).
- research는 목록이 없을 때 이 칸을 JSON에서 뺀다.
- job-shell 확인(어긋나면 `422`): `corpCode` 숫자 8자리, `shortName` 1~20자, `name` 1~100자, `stockCode`는 비우거나 숫자 6자리, `industry`·`industryName` 1~30자, 500곳까지.

#### 기준 시점 필터 (C9)

- **읽을 때(ai 쪽, 서버가 주는 값으로 강제)**
  - retrieval은 `dataVersion`의 판을 열되, **공시일(접수일)이 `asOfDate` 이하인 공시의 수치만** 돌려준다. `asOfDate`는 도구 인자가 아니라 `JobContext`에서 읽는다.
  - 캔버스 표 카드에서 근거 줄을 만들 때도, 그 표를 낸 공시의 공시일과 열의 기간이 `asOfDate` 이하인 값만 쓴다.
  - 문서는 `allowedDocuments`(이미 기준 시점으로 거른 목록) 안에서만 읽는다.
- **저장할 때(research)**
  - 결과의 근거마다 발행일(`publishedDate`, 공시는 공시일, 문서는 발행일)을 받는다.
  - `publishedDate`가 없거나 `asOfDate`보다 뒤인 근거는 빼고, 뺀 개수를 결과에 남긴다(C6과 같은 방식). `insights[].facts[]`도 같다.
- 문장(`note`, `insights[].ai`)에 섞인 숫자는 저장 단계에서 검사할 수 없어, 읽을 때 거르는 쪽으로 막는다.

#### 기준 시점 예 (C2)

캔버스 분기 "2026년 1분기" → `asOfDate = 2026-03-31`. 그날까지 **발행된** 자료만 분석·예측에 쓴다.

| 자료 | 발행일 | 분석·예측 | 평가 |
|---|---|---|---|
| 2025년 사업보고서 | 2026-03-10 | 씀 | — |
| 1분기 분기보고서(1Q26 실적) | 2026-05-14 | 쓰지 않음 | 씀 |
| 5월 애널리스트 리포트 | 2026-05-20 | 쓰지 않음 | 씀 |

#### `ANALYSIS` (`POST /internal/v1/jobs/analysis`, agent)

요청:

```json
{
  "analysisRunId": "12",
  "asOfDate": "2026-03-31",
  "userInput": "설비투자 증가가 비용에 주는 영향 위주로",
  "dataVersion": { "id": 3, "duckdbPath": "duckdb/finance-7.duckdb", "embed": "skala3-telescope/kf_deberta_ft-finale@<커밋>" },
  "allowedDocuments": [
    { "documentId": "17", "documentVersionId": "41", "role": "EVIDENCE", "company": "SKT", "publishedDate": "2026-02-10", "docVersion": null },
    { "documentId": "30", "documentVersionId": "88", "role": "EVIDENCE", "company": "SKT", "publishedDate": "2026-03-10",
      "docVersion": "dart:20260310000412@3f9a1c2b7d4e" }
  ],
  "canvas": { "canvasId": 5, "lastSeq": 120, "quarter": "2026년 1분기", "cards": [], "links": [] }
}
```

| 필드 | 정하는 곳 | 설명 |
|---|---|---|
| `analysisRunId` | research | 멱등 키(C8) |
| `asOfDate` | research(캔버스 분기에서 계산) | C2 |
| `userInput` | 사용자(선택) | C3. 없으면 `null` |
| `dataVersion` | research(그 순간의 활성 판) | C4. retrieval이 이 판을 연다. 없으면 `null`. `embed`는 그 판의 공용 문서 조각을 만든 임베딩 모델 `모델@커밋`으로, agent가 이 모델로 검색어 벡터를 만들어 `X-Scope-Embed`로 넘긴다(#288). 문서 적재가 없던 판은 `null` |
| `allowedDocuments` | research(서버가 거름) | 그 캔버스에 올려 기준 시점 이전에 발행되고 자료 준비가 끝난 문서와, `dataVersion` 판의 공용 문서 중 `발행일 ≤ 기준 시점 < 종료일`인 것(#288). 공용 문서는 `docVersion`(내용 버전 `문서 키@지문`)을 함께 싣고, agent는 `X-Scope-Allowed-Document-Keys: {documentVersionId}={docVersion}`으로 retrieval에 넘긴다. 업로드 문서의 `docVersion`은 `null`. 0개 허용(C5). 내용은 싣지 않고 ai가 retrieval로 이 목록 안에서만 읽는다. 문서마다 `documentId`(캔버스 문서 카드의 `docId`와 잇는 문서 번호, #216에서 추가)와 `documentVersionId`(근거 ID `doc:{id}`의 번호, C10)를 함께 싣는다 |
| `canvas` | research(canvas 서비스에서 받아 실음) | 캔버스 열기 응답의 카드·연결 그대로. `lastSeq`로 어느 상태를 분석했는지 남긴다 |

`asOfDate`·`allowedDocuments`·`dataVersion`(`embed` 포함)·공용 문서 `docVersion`은 job-shell이 `JobContext`로 고정해 넘겨 파이프라인이 바꾸지 못한다(2.9, #332). retrieval 범위 헤더는 `ctx.retrieval_scope_headers()`로 만들 수 있다. 공용 문서를 허용했는데 `dataVersion`이나 `embed`가 없으면 `422`다.

결과(`result`): 화면 명세(`docs/frontend/api-spec.md` 7.2)의 `review`와 같은 모양이다.

```json
{
  "schemaVersion": 1,
  "review": {
    "overall": { "verdict": "보통", "text": "…" },
    "memos": [{ "key": "…", "kind": "근거", "text": "…", "cardId": "…" }],
    "claims": [{ "id": "c1", "text": "…", "verdict": "충분",
                 "evidence": [{ "cite": "[SKT_2025Q4_is#r3c1]", "label": "…", "source": "공시", "publishedDate": "2026-03-10", "fit": "…", "ok": true }] }],
    "findings": [{ "cardId": "…", "level": "warn", "text": "…", "ref": "…" }],
    "insights": [{ "id": "moves", "title": "…", "facts": [{ "text": "…", "cite": "…", "publishedDate": "2026-03-10" }], "ai": "…" }],
    "note": "캔버스 정리 글(Markdown)"
  }
}
```

#### `PREDICTION` (`POST /internal/v1/jobs/prediction`, agent)

요청은 `predictionRunId`(멱등 키), `analysisRunId`, `asOfDate`, `dataVersion`, `allowedDocuments`(분석과 같은 스냅샷), `review`(research가 고른 검토 결과)다. 검토 결과를 실어 보내 agent가 따로 찾지 않게 한다. 결과(`result`)는 화면 명세 7.4와 같다.

- 질문 생성은 검토가 끝나도 자동으로 시작하지 않는다. 사용자가 질문 버튼(`POST /api/v1/analyses/{id}/questions`)을 눌러야 research가 이 요청을 보낸다(`analysis.md` A9).
- `review`는 분석 결과 그대로가 아니라 research가 고른 것이다(`analysis.md` A10, 2026-11-30 변경): `claims[]` 중 `verdict`가 "충분"이고 저장 때 근거 필터(C6·C10, C9)를 통과한 근거가 1개 이상 남은 것, 같은 필터를 통과한 `insights[].facts[]`만 담는다. 정리 글(`note`)과 전체 평가(`overall.text`)는 빼고, 고른 주장이 하나도 없으면 요청을 보내지 않는다.

```json
{
  "schemaVersion": 1,
  "report": { "title": "…", "summary": "…", "sections": [{ "heading": "…", "body": "…", "cite": ["…"] }] },
  "questions": [{ "topic": "…", "tags": ["capex"], "q": "…", "why": "…", "level": "높음", "cite": ["…"] }],
  "assumptions": [{ "tag": "capex", "name": "…", "value": 1234.5, "cite": "…", "period": "2025Q4", "publishedDate": "2026-03-10" }]
}
```

평가(`EVALUATION`, 기준 시점 이후 자료와 견주기)는 #289에서 정했다(2.17).

#### research가 저장할 때 하는 일

- 근거 ID(`cite`)가 다음 중 하나가 아니면 그 근거만 빼고 저장하고, 뺀 개수를 결과에 남긴다(C6): 캔버스 스냅샷에 있는 표 카드의 셀, 허용 문서의 `doc:{id}`, 스냅샷에 있는 대시보드 카드의 `dash:`. 확인 기준은 C10. 스냅샷은 분석을 시작할 때 저장한 것이다(`analysis.md` A13).
- 근거의 `publishedDate`가 없거나 `asOfDate`보다 뒤면 그 근거도 빼고 개수를 남긴다(C9). 가정(`assumptions`)도 같다.
- 확인 대상: `review.claims[].evidence[]`와 `review.insights[].facts[]`. 사실(`facts`)도 `cite`·`publishedDate`가 **필수**이고 없으면 뺀다(2026-12-01 에이전트 담당 확인, `analysis.md` A16). 여러 근거로 계산한 사실은 발행일이 가장 늦은 근거를 `cite`로 붙인다.
- `claims`·`insights`·`evidence`·`facts` 자리에 목록이 아닌 값(객체·문자열 등)이 오면 안을 확인할 수 없으므로 빈 목록으로 바꾸고 뺀 개수에 1을 더한다. 확인하지 않은 근거를 저장하지 않으려는 것이다(job-shell은 `review`가 객체인지만 본다).
- 뺀 개수는 `analysis_run.dropped_cite_count`에 둔다. ai가 뺀 수(`meta.droppedCites`)와 따로 센다. `meta`는 결과 JSONB에 그대로 둔다.
- 숫자: `facts`의 숫자·변화율은 DuckDB와 근거 줄에서 **코드로 계산한 값**이어야 한다(루트 `AGENTS.md` 4장). research는 다시 계산하지 않고, 이 조건을 계약으로 둔다.
- 질문 생성 결과(#219): 질문의 `cite`(근거 ID 목록)에는 발행일이 없으므로, 기준 시점(C9)을 이미 확인한 근거로만 인정한다: 허용 문서의 `doc:{id}`와 넘긴 주장의 근거로 분석 결과에 남은 ID. 그 밖의 ID는 빼고, 근거가 남지 않은 질문은 저장하지 않는다. 가정은 범위(C10)와 `publishedDate`(C9)를 확인한다. 남은 질문 · 가정에 `q1` · `a1` 같은 ID를 붙인다(`analysis.md` A11 · A21).
- 결과는 고치지 않고 새로 쌓는다. 다시 분석하면 새 `analysis_run`이다.

#### ai에 확인받을 것

1. 위 결과 모양(`review`, `questions`, `assumptions`)을 파이프라인이 만들어 낼 수 있는지
2. 요청에 빠진 입력이 있는지(개념 사전, 뉴스 등)
3. retrieval 도구가 허용 문서 ID 안에서만, `dataVersion`의 판으로, **공시일이 `asOfDate` 이하인 수치만** 읽을 수 있는지(C9)
4. 근거·가정마다 발행일(`publishedDate`)을 붙여 돌려줄 수 있는지(C9)
5. 질문 생성이 고른 `review`(정리 글·전체 평가 없음, 충분 판정 주장만)를 받아도 되는지(2026-11-30 추가)
6. 결과의 근거 ID에 예측모델 내부 `chunk_id`(`c_01` 등, PR #235)가 그대로 나오지 않고 C6의 근거 ID로 바뀌어 나오는지(2026-11-30 추가)
7. 파이프라인과 등록은 ai, 그 앞뒤 연결은 backend로 나누는 것과 2.15의 파이프라인 함수 입출력 초안(2026-11-30 추가)

#### 지금 코드에서 바뀌는 것

| 위치 | 변경 | 이슈 |
|---|---|---|
| `libs/job-shell` `AnalysisJobRequest` | `profileSnapshotJson` → `userInput`, `dataVersion`·`canvas` 추가, 허용 문서 최소 1개 검사 제거, `analysisRunId` 멱등 — **반영** | #216 |
| research 결과 처리기 | 근거 범위(C6)와 발행일(C9) 검증 — 검토 **반영**(`AnalysisResultHandler`, `EvidenceScope`, #218), 질문 생성 **반영**(`PredictionResultHandler`, #219) | #218, #219 |
| `docs/erd/entities.md` | 예산서 필수 규칙을 MVP 선택으로(C5), 재무 데이터 기준 시점 미정 항목 정리(C9) | #216 |
| `libs/job-shell` `PredictionJobRequest` | `predictionRunId`(멱등)·`dataVersion`·`allowedDocuments`·`review` 추가 — **반영** | #216 |
| research `AnalysisRequest`, `PredictionRequest` | 같은 모양으로(`DataVersionRef`, `AllowedDocument` 공용) — **반영**. 요청을 만들어 보내는 서비스 코드는 #218·#219 | #216 |
| research 마이그레이션 | `analysis_run`에 `canvas_id`·`canvas_last_seq`·`canvas_snapshot`·`canvas_warnings`·결과 JSONB·`dropped_cite_count`, `data_version_id` NULL 허용, `analysis_finding` 삭제 — **반영**(V20, #218). `prediction_run` 넘긴 주장 · 결과 JSONB · `dropped_cite_count` — **반영**(V21, #219) | #218, #219 |
| `libs/job-shell` `AllowedDocument`, research `AllowedDocument` | `documentId`(필수) 추가 — **반영**. ai 설계 PR #264 G2·K3 | #216 |
| `libs/job-shell` 실제 모드 등록 | 등록된 자료 준비·검토·질문 생성의 반환 모양 확인(`jobs/results.py`) — **반영**. 2.15 | #216 |

### 2.15 파이프라인과 등록은 ai, 그 앞뒤 연결은 backend (#216) — 구현됨

담당 구분: 사용자 결정(2026-11-30). 질문 생성(#284)과 분석(#428)이 이 방식으로 구현됐다.

#### 담당 결정

| 후보 | 판단 |
|---|---|
| **(a) ai가 파이프라인과 등록 함수를 맡고, backend는 job-shell에서 그 앞뒤를 감싼다** (선택) | 등록은 #86(`ai-server-design.md` 2.6.2 A1)에서 정한 등록 함수(`register(registry)`, `PIPELINE_ENTRYPOINT`) 그대로다. 등록 코드는 작업 종류마다 한 줄이라 누가 쓰느냐보다 job-shell이 어떻게 감싸느냐가 중요하고, 앞뒤 처리는 이미 job-shell에 있다. ai 설계 초안(PR #264)도 등록을 ai로 둔다 |
| (b) backend가 job-shell에 작업 종류별 연결 코드를 두고 ai 함수를 직접 부른다(재무 데이터 적재 #135 방식) | job-shell이 ai 모듈 경로·함수 이름을 알아야 해서 ai가 바꿀 때마다 backend도 고쳐야 한다(#86 A1이 버린 이유와 같다). 서비스별로 붙일 작업을 고르는 설정도 새로 필요하다. 등록을 backend가 해도 붙일 파이프라인이 없으면 #216은 풀리지 않는다 |

- 2026-11-30에 (b)로 초안을 썼다가 같은 날 (a)로 바꿨다. 지킬 것은 "파이프라인은 ai, 앞뒤 연결은 backend"이고, 누가 한 줄짜리 등록을 쓰는지는 그 취지와 상관없다고 판단했다.
- 재무 데이터 적재는 지금처럼 job-shell이 붙인다(`attach_data_sync`, `datasync.md` S9). 배치 실행 자체가 backend 담당이기 때문이다.
- 맡기는 쪽의 비용: 어떤 작업이 언제 켜질지가 ai 등록 함수에 달린다. 실제 모드에서 등록되지 않은 작업은 `501`로 거절되고(#86 A2), `PIPELINE_ENTRYPOINT` 배포 값은 backend가 infra에 요청하므로 통제할 수 있다.

#### 나누는 일

| 담당 | 하는 일 |
|---|---|
| ai (`services/agent`, `services/ingestion-worker`) | **파이프라인 구현 전체와 등록.** 자료 준비·검토·질문 생성의 안쪽 단계, LLM·모델 호출, retrieval로 근거 읽기(허용 문서·기준 시점 안에서만, C9), `chunk_id` → 근거 ID 변환, 근거·가정의 발행일 붙이기. 서비스마다 등록 함수 하나를 두고 구현한 작업 종류만 붙인다 |
| backend (`libs/job-shell`, research) | **앞뒤 연결.** 앞: 요청 검증, 기준 시점·허용 문서를 `JobContext`로 고정, 멱등, 자료 준비 원본을 로컬 경로로 준비(이미 있음). 뒤: 등록된 함수를 감싸 반환 모양 확인, 예외를 사용자 문구로 바꾸기(이미 있음), research의 결과 저장·근거 확인(C6·C9·C10). 서비스별 `PIPELINE_MODE`·`PIPELINE_ENTRYPOINT` 배포 요청 |

```python
# ai 담당 (예: PIPELINE_ENTRYPOINT=agent.pipelines:register)
def register(registry: PipelineRegistry) -> None:
    registry.register(JobType.ANALYSIS, review)              # 구현한 작업 종류만
    registry.register(JobType.PREDICTION, generate_questions)
```

#### 파이프라인 함수 입출력

파이프라인 함수는 지금과 같은 `(ctx, payload) -> dict` 모양이다. `ctx`는 `JobContext`(기준 시점, 허용 문서 ID, 데이터 판·임베딩 모델, 공용 문서 내용 버전, 읽기 전용)이고 `payload`는 작업별 요청에서 기준 시점을 뺀 나머지다(`jobs/pipeline.py`). 실패 사유를 사용자에게 보이려면 `PipelineError`를 던진다.

| 작업 | 파이프라인 함수(이름·위치는 ai가 정함) | `payload` | 반환 |
|---|---|---|---|
| 자료 준비 | 예: `prepare_document` (`ingestion-worker`) | `documentId`, `documentVersionId`, `title`, `publishedDate`, `filePath`(job-shell이 준비한 로컬 경로) | `{ summary, summaryVersion?, figures: [{ label, value, unit, period }], tags: [] }`(#431). `summary`는 없으면 `null`, `value`는 숫자, `period`는 `2026` 또는 `2026Q1`. 화면의 문서 카드(`docs/frontend/api-spec.md` `Doc`)와 같은 필드. `summaryVersion`(#785)은 요약을 만든 `프롬프트 버전:모델`로 선택 칸이다. 글자가 아니거나 비었거나 100자를 넘거나 `summary`가 `null`이면 job-shell이 작업을 실패시키지 않고 버전만 `null`로 바꿔 `prepared/` 파일과 research로 넘긴다(공시 적재 요약과 같은 규칙) |
| 검토 | 예: `review` (`agent`) | 2.14 `ANALYSIS` 요청(`analysisRunId`, `userInput`, `dataVersion`, `allowedDocuments`, `canvas`) | 2.14 `ANALYSIS` 결과(`schemaVersion`, `review`) |
| 질문 생성 | 예: `generate_questions` (`agent`) | 2.14 `PREDICTION` 요청(`predictionRunId`, `analysisRunId`, `dataVersion`, `allowedDocuments`, 고른 `review`) | 2.14 `PREDICTION` 결과(`schemaVersion`, `questions`, `assumptions`) |

- 함수 안을 몇 단계로 나눌지, 어떤 모델·도구를 쓸지는 ai가 정한다. backend는 함수의 입력과 반환만 본다.
- 반환의 근거 ID는 C6의 형식이어야 한다. 예측모델 내부 `chunk_id`는 파이프라인 안에서 바꾼다(`analysis.md` A1).
- job-shell은 실제 모드에서 등록된 함수를 감싸 반환을 확인한다(`jobs/results.py`, 자료 준비의 원본 준비 감싸기와 같은 방식). 검토는 `schemaVersion`(정수 1)·`review`(객체), 질문 생성은 `schemaVersion`·`report`(객체, #332)·`questions`(목록)·`assumptions`(목록)가 있어야 하고, 자료 준비는 위 표의 모양을 확인한 뒤 retrieval이 읽을 파일로 저장한다(`jobs/prepared.py`, 결정은 `document.md` 10장). 어긋나면 작업은 "결과 형식이 올바르지 않습니다."로 실패하고 이유(키·타입 이름만)는 서버 로그에 남는다. 가짜 모드는 감싸지 않는다. 가짜 모드의 검토 결과는 요청의 캔버스·허용 문서로 만든 계약 모양이라 이 확인도 통과한다(`analysis.md` A18, #218).
- 근거 범위(C6·C10)와 발행일(C9)은 지금처럼 research가 저장할 때 확인한다(서버 기준이 research에 있으므로 두 곳에 두지 않는다).
- 파이프라인 함수가 받는 `payload`의 키는 snake_case다(`allowed_documents`, `document_id`, `data_version` 등). HTTP 요청은 camelCase이고 job-shell이 바꿔 넘긴다(`jobs/router.py`). 반환 키는 계약대로 camelCase(`schemaVersion` 등)다.
- 평가(`EVALUATION`)도 같은 방식이다(2.17). 결과 확인은 `schemaVersion`(정수 1)·`target`(객체)·`matches`(목록)·`checks`(목록)다.

#### 열린 것

- 자료 준비의 등록 함수 위치(ingestion-worker). agent는 `prediction.register:register`로 정해졌다(#428)
- 검토·질문 생성 결과를 함수가 만들어 낼 수 있는지(위 "ai에 확인받을 것" 1번, PR #264 5.2에서 "만들 수 있다"로 답함)
- 각 함수가 필요한 의존성(torch, 임베더, LLM 키 등)을 어느 서비스 이미지에 넣을지(infra와 함께)

### 2.16 프롬프트 카드 구성 호출 계약 (#527) — job-shell 구현됨

설계와 결정 기록은 `docs/backend/card-plan.md`(PR #532). 여기에는 job-shell 쪽 구현만 적는다.

- 작업 종류 `CARD_PLAN`, 경로 `POST /internal/v1/jobs/card-plan` → `202 { jobId }`. 같은 `cardPlanRunId`면 처음 작업을 돌려준다(멱등, C8).
- 요청(`card-plan.md` 7.1): `cardPlanRunId`, `asOfDate`(필수), `prompt`(앞뒤 공백 제외 1~500자), `dataVersion`, `allowedDocuments`, `canvas`(필수). 허용 문서는 분석과 같은 규칙으로 다시 확인한다(기준 시점 이후 문서·중복 거절, 공용 문서 범위). 어기면 `422`.
- `JobContext`로 기준 시점·허용 문서·판을 고정한다. `prompt`와 캔버스 상태는 payload에만 있어 범위를 바꾸지 못한다.
- 결과 확인(`results.py`, 실제 모드에서만): `cards`·`links`가 목록, 카드마다 비지 않은 `key`·`kind`, 임시 키 중복 없음, 연결은 객체, 카드 30장·연결 60개 이하. 어기면 작업 실패("결과 형식이 올바르지 않습니다."). 종류별 필드·범위·`memo`·`reason`은 research가 저장할 때 확인한다(`card-plan.md` 3장).
- 시간 상한 `CARD_PLAN_TIMEOUT_SECONDS`(기본 300초, 임시).
- 가짜 모드: 캔버스에 있는 첫 표 카드를 같은 표로 한 장 제안한다(활성 판이 있을 때만). 없으면 빈 배치안과 이유를 `meta.warnings`에 싣는다.
- 실제 모드에서 ai 등록 함수가 `CARD_PLAN`을 붙이지 않으면 `501`(아직 지원하지 않는 작업)이다. 파이프라인은 ai(#526) 담당이다.

### 2.17 예측 평가 호출 계약 (#289) — 구현됨

설계는 `docs/ai/agent-evaluation.md`(ai, #299) 5~7장, research 쪽 결정은 `analysis.md` A28~A34, 화면 API는 `api-spec.md` 7.8.

- 작업 종류 `EVALUATION`, 경로 `POST /internal/v1/jobs/evaluation` → `202 { jobId }`(에이전트가 맡는다). 같은 `evaluationRunId`면 처음 작업을 돌려준다(멱등, C8).
- 요청(`EvaluationRequest` ↔ job-shell `EvaluationJobRequest`):

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `evaluationRunId` | string | ✓ | 평가 실행 번호. 멱등 키 |
| `predictionRunId` | string | ✓ | 평가할 질문 생성 실행(그 분석의 가장 최근 성공한 것) |
| `asOfDate` | date | ✓ | 평가 기준 시점 = min(기간 끝, 시작한 날). `JobContext`로만 넘긴다 |
| `predictionAsOfDate` | date | ✓ | 질문 생성의 기준 시점(캔버스 분기 말일) |
| `window` | `{ quarter, from, to }` | ✓ | 평가 분기 `YYYYQn`과 리포트 기간. payload에는 `{ quarter, start, end }`로 남는다(agent는 둘 다 읽는다) |
| `dataVersion` | `{ id, duckdbPath, embed? }` \| null | | 시작할 때의 활성 판. `_scope`로 고정한다. 없으면 agent가 가정 대조를 비운다 |
| `prediction` | object | ✓ | 저장된 질문 생성 결과 그대로(`questions[]`·`assumptions[]`에 `q1`·`a1` ID, `meta.signals`) |
| `review` | object | ✓ | `{ claims }`. 그 질문 생성에 넘긴 주장(A10 규칙) |

- `allowedDocuments`는 받지 않는다. 평가는 공용 문서 조각을 쓰지 않는다(리포트는 agent가 읽고 저장하지 않으며, 실적은 판에서 읽는다).
- job-shell은 `predictionAsOfDate < window.from ≤ asOfDate ≤ window.to`와 분기 형식을 다시 확인하고, 어기면 `422`.
- 결과 모양은 `agent-evaluation.md` 5장. 결과 확인(`results.py`, 실제 모드에서만): `schemaVersion`(정수 1)·`target`(객체)·`matches`(목록)·`checks`(목록). 리포트 기간·셀 접수일·ID는 research가 저장할 때 확인한다(`api-spec.md` 7.8).
- 새 근거 ID `[report:{nid}]`(네이버 리서치 리포트 번호). 평가 결과의 `reports[].cite`에서만 인정한다. 분석·질문 생성의 C6 형식에는 더하지 않는다.
- 시간 상한 `EVALUATION_TIMEOUT_SECONDS`(기본 600초, 질문 생성과 같게 둔 임시 값).
- 가짜 모드: 리포트·쟁점·가정 대조 없이(`issueBasis: null`) 질문마다 빗나감 판정만 둔 결과. 글에 가짜 결과라고 적는다.
- 실제 모드에서 ai 등록 함수가 `EVALUATION`을 붙이지 않으면 `501`. agent의 `evaluation.register`는 `JobType.EVALUATION`이 있으면 붙인다(#299).

### 2.18 요약 호출 계약 (#630) — 구현됨

설계는 `docs/ai/agent-summary.md`(ai, #627) 7·8장, 화면 API는 `api-spec.md` 7.9, 요약 카드는 `canvas.md` D32.

> **바뀜(#663, 요약 Agent 재설계 #660)**: `instruction`은 선택 칸이고 research는 보내지 않는다(`null`). 예전 요청이 보내도 거절하지 않고 payload에 두며 agent는 읽지 않는다. 결과 확인은 `schemaVersion` 1·2·3을 모두 받는다. 2는 `summary.claims`가 없고, 차트의 `claimIndexes`도 보지 않는다. 3(AI 인사이트, #718)은 2에 `summary.insights[]`(`{ key, text, cites[] }`, 0~3개)와 `meta.blankedInsights`·`meta.opinionLines`가 더해진다. research는 인사이트 cite를 본문 근거와 같은 규칙으로 다시 보고 어긋난 항목만 뺀다(`api-spec.md` 7.9). 가짜 모드와 research 스텁은 3을 돌려준다(인사이트는 빈 목록). 뉴스 근거 `[news:{articleId}]`는 같은 기사의 고른 뉴스 카드 근거면 research가 인정한다(#703, C10 뉴스). 남은 결과 칸(`gaps`, 차트와 본문 연결, `(메모)` 문장)은 #660에서 정한다. 그 전까지 research는 `gaps`가 있으면 그대로 저장한다. 아래 본문 중 `instruction` 확인(1~2,000자)과 가짜 모드의 주장은 이 변경 전 내용이다. 결정 이유는 `analyst-view.md` 3장.

- 작업 종류 `SUMMARY`, 경로 `POST /internal/v1/jobs/summary` → `202 { jobId }`(에이전트가 맡는다). 같은 `summaryRunId`면 처음 작업을 돌려준다(멱등, C8).
- 요청(`SummaryRequest` ↔ job-shell `SummaryJobRequest`): `{ summaryRunId, asOfDate, instruction, selectedCardIds, dataVersion, allowedDocuments, canvas }`. 모양은 설계 7.2.
- **범위 고정**: `asOfDate`·허용 문서 ID·`dataVersion`(판·`embed`·공용 문서 내용 버전)은 분석과 같이 `JobContext`로 고정한다(2.14). `instruction`·`selectedCardIds`·`canvas`는 payload에만 있어 범위를 바꾸지 못한다.
- **요청 확인**(어긋나면 `422`): `instruction`은 앞뒤 공백을 지운 뒤 1~2,000자, `selectedCardIds`는 1~50개·중복 없음·모두 `canvas.cards`의 `id`에 있어야 한다. 허용 문서는 분석과 같은 규칙(기준 시점 뒤 발행 금지, 예산서 하나까지, 중복 금지, 공용 문서면 판과 `embed` 필요)이다. research가 같은 조건을 먼저 확인해 화면에 `400 C001`로 돌려준다.
- **결과 확인**(`results.py`, 실제 모드에서만): `schemaVersion`(정수 1)과 `summary`(객체)가 있어야 한다. 칸별 확인, cite 재확인(C6·C9·C10), 차트 재확인은 research가 저장할 때 한다(`api-spec.md` 7.9). 차트 칸이 목록이 아니거나 어긋나도 작업을 실패시키지 않고 research가 그 차트만 뺀다(주장·본문은 살린다).
- **시간 상한** `SUMMARY_TIMEOUT_SECONDS`(기본 300초, 카드 구성과 같은 임시 값). 넘기면 `FAILED`.
- **가짜 모드**: 고른 표 카드마다 첫 셀 하나를 근거로 단 문장을 본문에 쓰고(발행일은 기준 시점), 뉴스·요약·애널리스트 Agent 카드는 `skippedCards`로 건너뛴다. 계약 칸 `title`("가짜 요약"), `charts`·`insights`(빈 목록)도 채운다. 가짜임을 `meta.warnings`에 밝힌다(`fake_summary_result`, v3 #718). research 스텁(`AI_SERVICE_MODE=stub`)도 같은 규칙이다.
- **등록**: 실제 모드는 ai 등록 함수(`summary/register.py`)가 `JobType.SUMMARY`가 있으면 붙인다(설계 7.1). 붙이지 않으면 `501`.
- **배포에서 실제로 도는 조건**: agent가 `PIPELINE_MODE=real`, `PIPELINE_ENTRYPOINT=prediction.register:register`(이 함수가 정리 등록을 부른다)이고, 이미지에 `JobType.SUMMARY`와 `services/agent/summary`가 함께 있으며, `OPENAI_API_KEY`가 있어야 한다(없으면 기동 실패). research는 `AI_SERVICE_MODE=http`여야 한다. 전용 실행 자리 `SUMMARY_CONCURRENT_JOBS`(기본 2). 로컬 compose와 함께 `ai-server-design.md` 2.6.3에 정리했다.

### 2.19 애널리스트 Agent 호출 계약 (#657) — 제안

설계와 결정 이유는 `analyst-view.md`, 화면 API는 `api-spec.md` 7.10, 카드는 `canvas.md` D33, 파이프라인은 ai #659.

- 작업 종류 `ANALYST_VIEW`(값 `analyst-view`), 경로 `POST /internal/v1/jobs/analyst-view` → `202 { jobId }`(에이전트가 맡는다). 같은 `analystViewRunId`면 처음 작업을 돌려준다(멱등, C8). Kafka 토픽은 처음에는 두지 않는다(`analyst-view.md` V10).
- **등록**: ai 등록 함수가 `JobType.ANALYST_VIEW`가 있으면 붙인다. 붙이지 않으면 `501`. 파이프라인은 `(JobContext, payload) -> dict`, 사용자에게 보일 실패는 `PipelineError`(2.15).
- **실행 자리와 시간 상한**: 전용 실행 자리 `ANALYST_VIEW_CONCURRENT_JOBS`(기본 2), `ANALYST_VIEW_TIMEOUT_SECONDS`(기본 300초). 요약과 같게 둔 임시 값이고 운영 측정 뒤 정한다.

**요청** (`AnalystViewRequest` ↔ job-shell `AnalystViewJobRequest`)

```json
{
  "analystViewRunId": "7",
  "asOfDate": "2026-03-31",
  "company": "SKT",
  "selectedCardIds": ["0d9f…", "a12…"],
  "dataVersion": { "id": 3, "duckdbPath": "duckdb/finance-7.duckdb", "embed": "skala3-telescope/kf_deberta_ft-finale@<커밋>" },
  "allowedDocuments": [{ "documentId": "17", "documentVersionId": "41", "role": "EVIDENCE", "company": "SKT", "publishedDate": "2026-02-10", "docVersion": "ir:…@…" }],
  "canvas": { "canvasId": 5, "lastSeq": 120, "quarter": "2026년 1분기", "cards": [], "links": [] }
}
```

- **범위 고정**: `asOfDate` · 허용 문서 ID · `dataVersion`(판 · `embed` · 공용 문서 내용 버전)은 분석 · 요약과 같이 `JobContext`로 고정한다(2.14). `company` · `selectedCardIds` · `canvas`는 payload에만 있다.
- **요청 확인**(어긋나면 `422`): `company`는 요청 `companies`(#917)의 켜진 상장사(`enabled` · `stockCode` 있음)의 `shortName`. `companies`가 없으면 `SKT` · `KT` · `LGU+`. `selectedCardIds`는 1~50개 · 중복 없음 · 모두 `canvas.cards`의 `id`에 있음. `dataVersion`은 `null`이 아님(재무 격자가 필요하다. research가 먼저 `409 P005`로 막는다). 허용 문서는 분석과 같은 규칙.
- **research가 먼저 확인한 것**: 고른 카드에 기준 시점 이전 발행 IR 문서 카드 또는 뉴스 카드(`docId` = `news:{articleId}`)가 1장 이상 있다. 뉴스 기사의 발행일은 research가 모르므로 agent가 기준 시점 이후 기사를 뺀다.
- **대상 회사**: `company`가 예측모델의 종목 · 재무 격자 회사다. 다른 회사 카드는 모델 입력에 넣지 않고 요약의 비교 근거로만 쓴다(#656).

**결과** (`result`)

```json
{
  "schemaVersion": 1,
  "company": "SKT",
  "opinion": { "label": "BUY", "probs": { "BUY": 0.82, "HOLD": 0.17, "SELL": 0.01 } },
  "targetDirection": { "label": "KEEP", "probs": { "UP": 0.21, "KEEP": 0.74, "DOWN": 0.05 } },
  "currentPrice": { "value": 52300, "unit": "원", "date": "2026-03-31" },
  "agenda": [{ "keyword": "감가상각비", "weight": 0.155 }],
  "evidenceTypes": [{ "type": "segment", "name": "사업부", "prob": 0.69 }],
  "summary": {
    "title": "B2B 성장 속 비용 관리 주목",
    "body": "문단. 사실 문장 끝에 근거 ID [doc:41]",
    "cites": [{ "cite": "[doc:41]", "cardId": "a12…", "publishedDate": "2026-02-10" }]
  },
  "evidenceCardIds": ["a12…"],
  "meta": {
    "model": { "name": "skala3-telescope/Jupeter-v1.1", "revision": "…" },
    "missingInputs": ["직전 리포트", "잠정실적"],
    "warnings": [],
    "skippedCards": [{ "cardId": "…", "reason": "MEMO_NOT_USED" }],
    "usedCardIds": ["…"]
  }
}
```

| 칸 | 규칙 |
|---|---|
| `opinion` | 모델 `tuple_prediction.opinion`. `label` ∈ `BUY` · `HOLD` · `SELL`, `probs` 값 0~1 |
| `targetDirection` | 모델 `target_price.direction`. `label` ∈ `UP` · `KEEP` · `DOWN` |
| `currentPrice` | 기준 시점 당일까지(이하)의 마지막 종가(코드). 기준 시점은 분기 말일·연말이라 그날 장 마감 종가를 포함한다(#692 리뷰, #703). 없으면 `null`이고 `meta.missingInputs`에 "주가" |
| `agenda` | 모델 `agenda_weights`, 8개까지 |
| `evidenceTypes` | 확률 상위 3개. `name`은 한글 이름 |
| `summary.title` | 공백 포함 28자 이하, 숫자 · cite 없음. 카드 머리 한 줄(`text`) |
| `summary.body` | 마크다운 없는 문단. 사실 문장 끝에 고른 카드 범위의 cite. 숫자는 근거에 있는 값만(코드 검사) |
| `summary.cites` | 본문에 쓴 cite 전부. `cardId`는 그 근거를 담은 고른 카드, `publishedDate` 필수 |
| `evidenceCardIds` | 요약 근거로 쓴 카드. 화면이 이 카드에서 의견 카드로 근거 선을 긋는다 |
| `meta` | 그대로 저장한다. `missingInputs` · `warnings` · `skippedCards`는 화면에 보인다 |

- **넣지 않는 것**: `predicted_price` · `predicted_return_pct` · `base_current_price`(`analyst-view.md` V6), 예상 질문, 모델 내부 `chunk_id`.
- **cite 모양**: 요약과 같다(K3). 여기에 뉴스 `[news:{articleId}]`가 더해진다. 확인 방식은 2.14 C10(뉴스) (a).
- **결과 확인**: job-shell(`results.py`, 실제 모드)은 `schemaVersion`(정수 1)과 `opinion` · `targetDirection` · `summary`(객체)가 있는지만 본다. 칸별 확인과 cite 재확인은 research가 저장할 때 한다(`api-spec.md` 7.10).
- **가짜 모드**: `HOLD` · `KEEP`(확률 균등), `currentPrice: null`, 첫 고른 문서 카드를 근거로 단 한 문장 요약. 가짜임을 `summary.body`와 `meta.warnings`에 밝힌다. research 스텁(`AI_SERVICE_MODE=stub`)도 같은 규칙이다.
- **분석 · 정리 입력에서 제외**: research는 분석(`ANALYSIS`) 요청의 캔버스 스냅샷에서 `analyst_view` 카드와 그 카드에 닿은 연결을 뺀다. 요약(`SUMMARY`)은 스냅샷 그대로 보내므로 agent가 이 카드를 고른 카드에서 건너뛴다(`ANALYST_VIEW_NOT_SUPPORTED`, #660). research의 요약 근거 범위에서도 뺀다.

### 2.20 둘러보기 연간 애널리스트 Agent 호출 계약 (#669) — 제안

설계와 결정 이유는 `analyst-view.md` 4장, 화면 API는 `api-spec.md` 7.11, 파이프라인은 ai #670. 캔버스 애널리스트 Agent(2.19)와 결과 칸이 거의 같고, **고른 카드와 캔버스가 없다**는 점이 다르다.

- 작업 종류 `ANALYST_INSIGHT`(값 `analyst-insight`), 경로 `POST /internal/v1/jobs/analyst-insight` → `202 { jobId }`. 같은 `analystInsightRunId`면 처음 작업(멱등, C8).
- **실행 자리와 시간 상한**: `ANALYST_INSIGHT_CONCURRENT_JOBS`(기본 1, 적재 뒤 배치로 3사 × 연도가 한꺼번에 와서 캔버스 작업과 자리를 나눈다), `ANALYST_INSIGHT_TIMEOUT_SECONDS`(기본 300초).

**요청** (`AnalystInsightRequest` ↔ job-shell `AnalystInsightJobRequest`)

```json
{
  "analystInsightRunId": "3",
  "asOfDate": "2025-12-31",
  "company": "KT",
  "year": 2025,
  "dataVersion": { "id": 9, "duckdbPath": "duckdb/finance-9.duckdb", "embed": "skala3-telescope/kf_deberta_ft-finale@<커밋>" },
  "allowedDocuments": [{ "documentId": "18", "documentVersionId": "42", "role": "EVIDENCE", "company": "KT", "publishedDate": "2025-11-12", "docVersion": "ir:…@…" }]
}
```

- **범위 고정**: `asOfDate` · 허용 문서 ID · `dataVersion`은 `JobContext`로 고정한다(2.14). `company` · `year`는 payload에만 있다.
- **요청 확인**(어긋나면 `422`): `company`는 2.19와 같은 규칙(요청 `companies`의 켜진 상장사, 없으면 3사), `year`는 2000~2100, `asOfDate`는 그해 12월 31일, `dataVersion`은 `null`이 아님, 허용 문서는 분석과 같은 규칙.
- **허용 문서**: research가 그 판의 공용 문서 중 그 회사 것으로, 기준 시점까지 발행된 것만 싣는다(0개일 수 있다. 비어도 다른 범위로 되돌리지 않는다). agent는 이 중 IR을 문장 입력으로 쓴다.
- **뉴스**: 허용 문서 목록에 없다. agent가 retrieval 뉴스 조회로 그 회사 · 기준 시점 이전 기사를 찾아 헤드라인으로 넣는다(cite `[news:{articleId}]`).

**결과** (`result`): 2.19와 같고 아래만 다르다.

| 칸 | 규칙 |
|---|---|
| `year` | 요청의 연도. 다르면 research가 저장하지 않는다 |
| `summary.cites[]` | `{ cite, publishedDate }`. 고른 카드가 없어 `cardId`는 없다 |
| `evidenceTables[]` | 요약 근거로 쓴 공시 표 셀 `{ tableId, rows, cols }`(`tableId`는 `접수번호:표코드`). 나중에 캔버스로 끌어 놓을 때 표 카드가 된다 |
| `evidenceCardIds` | 없다 |

- research가 저장할 때 하는 확인은 `api-spec.md` 7.11. job-shell(실제 모드)은 `schemaVersion`(1)과 `opinion` · `targetDirection` · `summary`(객체)만 본다.
- **가짜 모드**: 중립 투자의견 · 방향(확률 균등), `currentPrice: null`, 첫 허용 문서를 근거로 단 한 문장, `evidenceTables: []`.

### 2.21 보고서 생성 호출 계약 (#829) — 제안

설계와 결정 이유는 `docs/ai/agent-report.md`, 화면 API는 `api-spec.md` 7.12, backend는 #830, 파이프라인은 ai #831.

- 작업 종류 `REPORT`(값 `report`), 경로 `POST /internal/v1/jobs/report` → `202 { jobId }`(에이전트가 맡는다). 같은 `reportRunId`면 처음 작업을 돌려준다(멱등, C8). Kafka 토픽은 처음에는 두지 않는다.
- **작업 단위**: 작업 하나가 묶음 하나를 맡는다. 생성 한 번에 묶음이 여럿이면 research가 묶음마다 실행(`reportRunId`)과 작업을 하나씩 만든다. 한 묶음이 실패해도 다른 보고서는 남는다.
- **등록**: ai 등록 함수가 `JobType.REPORT`가 있으면 붙인다. 없으면 붙이지 않고 서버는 그대로 켜진다(요약과 같다). 붙이지 않으면 `501`.
- **실행 자리와 시간 상한**: 전용 실행 자리 `REPORT_CONCURRENT_JOBS`(기본 2), `REPORT_TIMEOUT_SECONDS`(기본 300초). 에이전트 안의 상한은 조회 도구 호출 30회, 도구 호출 반복 200초, 다시 제출 2회, 장 6개, 블록 24개(장 합계)다.

**요청** (`ReportRequest` ↔ job-shell `ReportJobRequest`)

```json
{
  "reportRunId": "11",
  "asOfDate": "2026-12-31",
  "dataVersion": { "id": 3, "duckdbPath": "duckdb/finance-7.duckdb", "embed": "skala3-telescope/kf_deberta_ft-finale@<커밋>" },
  "allowedDocuments": [{ "documentId": "17", "documentVersionId": "41", "role": "EVIDENCE", "company": "SKT", "publishedDate": "2026-11-10", "docVersion": "ir:…@…" }],
  "canvas": { "canvasId": 5, "lastSeq": 120, "quarter": "2026년 4분기", "cards": [], "links": [] },
  "bundleCardIds": ["m1", "t1", "c1"],
  "bundleName": "SKT 영업이익"
}
```

| 칸 | 규칙 |
|---|---|
| `reportRunId` | 보고서 실행 번호. 멱등 키 |
| `asOfDate` | 기준 시점. 캔버스 분기의 마지막 날. `JobContext`로만 넘긴다 |
| `dataVersion` | 활성 재무 데이터 판. **없으면 `null`이고 받는다**(애널리스트 Agent의 `409 P005`와 다르다). 그때 참고 의견 칸이 `NO_DATA_VERSION`이 된다 |
| `allowedDocuments` | 2.14 `AllowedDocument[]`. 분석과 같은 규칙(기준 시점 이후 문서 금지, C5) |
| `canvas` | 캔버스 열기 응답의 `cards` · `links` 그대로 |
| `bundleCardIds` | 묶음의 카드 ID 1~200개. 중복 없음, 모두 `canvas.cards`에 있음, 메모(`kind: memo`) 1장 이상 |
| `bundleName` | 1~41자. research가 묶음 이름 규칙(`agent-report.md` 4.2)으로 계산한다 |

- **범위 고정**: `asOfDate` · 허용 문서 ID · `dataVersion`은 `JobContext`로 고정한다(2.14). `canvas` · `bundleCardIds` · `bundleName`은 payload에만 있다. agent payload 키는 `report_run_id`, `bundle_card_ids`, `bundle_name`, `canvas`, `allowed_documents`, `data_version`이다.
- **research가 먼저 확인한 것**: 스냅샷으로 묶음을 다시 계산했고, `bundleCardIds`가 그중 한 묶음과 같다. 묶음에 근거 카드(`table` · `compare` · `chart` · `doc` · `dash`)가 있다.
- **묶음 규칙**: 카드를 점, `canvas.links`의 `source` · `target`과 `compare` · `chart` 카드의 `sources`를 선(방향 무시)으로 본 연결 덩어리 중 메모가 있는 것. 묶음 이름은 덩어리 안 첫 메모(스냅샷 `cards` 차례)의 첫 줄을 앞뒤 공백을 빼고 40자에서 자른 것이다. 잘렸으면 `…`를 붙이고, 비면 `제목 없는 묶음`이다.

**결과** (`result`)

```json
{
  "schemaVersion": 1,
  "report": {
    "title": "SKT 영업이익률은 2분기 연속 올랐습니다",
    "lead": "결론 요약 2~3문장 [[b2]]",
    "bundle": { "name": "SKT 영업이익", "cardIds": ["m1", "t1", "c1"], "memoCardIds": ["m1"] },
    "quarter": "2026년 4분기",
    "asOfDate": "2026-12-31",
    "sections": [
      { "heading": "영업이익 흐름", "blocks": [
        { "id": "b1", "type": "text", "text": "문단 [[b2]]" },
        { "id": "b2", "type": "table", "evidenceNo": 1, "cardId": "t1", "rows": [5, 6], "cols": [0, 1], "highlight": [{ "r": 5, "c": 1 }], "caption": "…",
          "filled": { "tableId": "20261114000100:D310000", "unit": "억원", "header": ["2026Q2", "2026Q3"], "rows": [{ "r": 5, "label": "영업이익", "values": [5523.1, 5840.0] }], "rceptDate": "2026-11-14" } }
      ] }
    ],
    "notes": ["확인하지 못한 것"],
    "opinions": [{ "company": "SKT", "status": "OK", "opinion": { "label": "BUY", "probs": { "BUY": 0.8, "HOLD": 0.18, "SELL": 0.02 } },
                   "targetDirection": { "label": "UP", "probs": { "UP": 0.6, "KEEP": 0.35, "DOWN": 0.05 } }, "agenda": ["감가상각비"],
                   "model": { "name": "skala3-telescope/Jupeter-v1.1", "revision": "…" }, "message": null,
                   "currentPrice": { "value": 53500, "unit": "원", "date": "2025-12-30" },
                   "evidenceTypes": [{ "type": "segment", "name": "사업부", "prob": 0.69 }], "missingInputs": ["직전 리포트", "잠정실적"] }],
    "opinionsSkippedReason": null,
    "aiCards": [{ "cardId": "s1", "kind": "summary", "runId": "30", "text": "카드 글 그대로" }],
    "appendix": [{ "cardId": "t2", "kind": "table", "label": "SKT 연결 재무상태표", "content": {} }],
    "basis": [{ "cardId": "m1", "kind": "memo", "label": "SKT 영업이익", "usedInBody": false }]
  },
  "meta": { "warnings": [], "resubmits": 0, "toolCalls": 12, "forced": false }
}
```

블록(`sections[].blocks[]`): `id`는 보고서 안에서 유일하다. 근거 블록(`table` · `quote` · `chart` · `calc`)에는 나온 차례대로 `evidenceNo`(1부터)가 붙고, 글은 `[[블록 id]]`로 가리킨다.

| `type` | LLM이 넣는 칸 | 코드가 채우는 칸 `filled` |
|---|---|---|
| `text` | `text` | — |
| `note` | `text` | — |
| `table` | `cardId`, `rows`, `cols`, `highlight[{r, c}]`, `caption` | `tableId`, `unit`(돈은 `억원`, 그 밖은 원래 단위), `header[]`, `rows[{r, label, values[]}]`, `rceptDate` |
| `quote` | `cardId`, `unitId`, `phrase`, `caption` | `documentVersionId`, `title`, `publishedDate`, `before`, `match`, `after` |
| `chart` | `chartId`, `caption` | `panel`, `args`, `spec`, `cites`(요약 차트와 같은 모양, 2.18) |
| `calc` | `op`(`ratio` · `diff` · `growth` · `sum`), `inputs[{cardId, r, c}]`, `caption` | `value`, `display`, `inputs[{label, period, value, display}]` |

| 칸 | 규칙 |
|---|---|
| `title` · `lead` · `text` · `note` | LLM이 쓴다. 숫자는 그 보고서 블록의 `filled` 값과 표기에 있는 것만(코드 검사) |
| `quote` | 공용 문서(IR · 잠정실적 · 공시 원문) 카드만. 뉴스 카드는 인용하지 않는다 |
| `opinions[]` | 묶음 카드에 나온 회사(`SKT` · `KT` · `LGU+`)마다 하나. `status`는 `OK`, `FAILED`(`message` "참고 의견을 받지 못했습니다."), `NO_DATA_VERSION`(`message` "재무 데이터 판이 없어 참고 의견을 받지 못했습니다."). `OK`이면 `currentPrice`(예측 입력의 현재 주가, 없으면 `null`), `evidenceTypes`(모델이 주로 본 근거 종류, 확률 차례), `missingInputs`(모델 입력에 없던 것, 주가가 없으면 맨 앞 `주가`)를 싣는다. 실패 상자는 `null` · `[]` · `[]`(#845). 목표가 금액 · 예상 상승률은 싣지 않는다 |
| `opinionsSkippedReason` | 회사를 정하지 못하면 "묶음에서 회사를 찾지 못해 참고 의견을 싣지 않았습니다."이고 `opinions`는 `[]` |
| `aiCards[]` | 묶음의 `summary` · `analyst_view` 카드. `text`는 스냅샷 카드 글 그대로이며 LLM에 주지 않는다 |
| `appendix[]` | 본문 근거 블록이 한 번도 쓰지 않은 근거 카드. 에이전트의 글 없이 카드 내용만 |
| `basis[]` | 묶음의 모든 카드. `usedInBody`는 본문 근거 블록이 그 카드를 썼는지 |
| `appendix[].label` · `basis[].label` | 사람이 읽는 카드 이름(#845): 표는 `회사 표 이름`, 공용 문서는 카드 · 문서 제목이나 IR 문서 키로 만든 이름("SKT 2025년 2분기 실적발표"), 뉴스는 기사 제목, 메모는 첫 줄. 대시보드 · 비교 · 시각화와 읽지 못한 카드는 종류 이름(화면이 캔버스 카드 이름으로 바꾼다). `quote`의 `filled.title`도 같은 문서 이름이며, 이름을 알 수 없으면 `null`(문서 키를 쓰지 않는다) |
| `meta` | 그대로 저장한다. `warnings`는 화면에 보인다 |

- **넣지 않는 것**: 목표가 금액 · 예상 상승률(`analyst-view.md` V6), Jupeter 결과에 대한 LLM의 글. LLM은 참고 의견 결과를 보지 않는다.
- **결과 확인**: job-shell(`results.py`, 실제 모드)은 `schemaVersion`(정수 1)과 `report` · `meta`(객체)가 있는지만 본다. research는 저장할 때 `report.bundle.cardIds`가 실행의 묶음과 같은지, 블록 · `appendix` · `basis` · `aiCards`의 `cardId`가 묶음 안인지 본다(`api-spec.md` 7.12). 숫자 다시 계산은 agent의 확인 단계가 한다.
- **가짜 모드**: 첫 메모를 제목으로 한 `text` 블록 하나, `opinions`는 회사마다 `FAILED`. 가짜임을 `meta.warnings`에 밝힌다. research 스텁(`AI_SERVICE_MODE=stub`)도 같은 규칙이다.

### 2.22 LLM 설정과 키 조회 (#986·#988) — 구현됨

설계와 결정 이유는 `admin-ai-settings.md`. 관리자가 화면에서 LLM 제공자·모델·키를 바꾸면 research가 작업마다 그 설정을 알린다.

**작업 요청의 `llm`** — 모든 AI 작업 요청(자료 준비·분석·질문 생성·카드 구성·평가·요약·애널리스트·보고서·재무 데이터 적재)에 선택 칸으로 싣는다.

```json
"llm": { "settingVersion": 12, "provider": "anthropic", "model": "claude-opus-5-5" }
```

- 관리자 설정이 꺼져 있으면 칸이 없다. ai는 env(#983)로 돈다.
- `model`은 research가 작업 종류의 기능(기능별 모델 → 기본 모델)으로 정한 값이다. ai는 그대로 쓴다.
- **API 키는 싣지 않는다.** 작업 요청은 `job.start_request`·`job_outbox.payload`·Kafka 요청 토픽(7일)·DLQ(30일)에 남기 때문이다.

**키 조회** `GET /internal/v1/ai-settings/{settingVersion}/key` (research, 내부 키 필요)

```json
{ "data": { "provider": "anthropic", "apiKey": "sk-ant-..." }, "error": null }
```

- `Cache-Control: no-store`. 없는 버전·끈 버전·폐기된 키(새 키로 바꾼 뒤의 옛 버전)는 `404 C002`. 그 작업은 실패로 끝낸다.
- ai는 받은 키를 메모리에만 버전별로 캐시하고 저장·로그에 남기지 않는다. 외부 Ingress로는 닿지 않고, 클러스터 안에서는 내부 키와 조회 로그로 막는다(경로 단위 NetworkPolicy는 할 수 없다, `admin-ai-settings.md` D6).

**ai 쪽 처리 (#988)**

- job-shell 요청 모델(`LlmSettings`, 모든 작업 요청)이 `llm`을 검증한다(제공자 `openai`·`anthropic`, 모델 글자 `A-Za-z0-9._:/-` 100자, 버전 1 이상). 틀리면 `422`. payload에는 값이 있을 때만 `llm`(`setting_version`·`provider`·`model`)으로 싣는다.
- 작업 실행기(`JobWorker`)가 작업마다 그 값을 contextvar에 담는다(`job_shell.llm.current()`). HTTP·Kafka 시작 모두 같다. 파이프라인 스레드와 그 안의 `copy_context` 스레드로 이어진다.
- agent(`llm_provider`)와 ingestion-worker(`vision.llm.settings`)는 LLM을 부를 때 이 값을 먼저 본다. 있으면 그 제공자·모델로, 키는 위 키 조회로 받는다(research 주소 `RESEARCH_SERVICE_BASE_URL`, 내부 키 `INTERNAL_API_KEY`, 버전별 10분 캐시). 없으면 env로 돈다.
- **키를 받지 못하면 env로 넘어가지 않고 작업을 실패시킨다.** 404면 "관리자 AI 설정의 키를 찾지 못했습니다(바뀌었거나 꺼졌습니다). 다시 시도해 주세요.", 그 밖(주소 없음·연결 실패·5xx)이면 "관리자 AI 설정의 키를 받지 못했습니다. 잠시 후 다시 시도해 주세요."
- env 키·모델이 없어도 서버는 뜬다. 작업에 관리자 설정도 env도 없으면 그 작업만 "AI 설정이 없어 실행할 수 없습니다. 관리자에게 AI 설정을 요청해 주세요."로 실패한다.
- **결과의 `llm` 칸**: 실행기가 작업이 실제로 부른 제공자·모델을 결과(dict)에 붙인다. LLM을 부르지 않은 작업은 붙이지 않는다. `settingVersion`이 `null`이면 env로 돈 것이다.

```json
"llm": { "settingVersion": 12, "used": [{ "provider": "anthropic", "model": "claude-opus-5-5" }] }
```

**연결 확인** `POST /internal/v1/llm/test` (에이전트, 내부 키 필요, #988)

```json
요청 { "provider": "anthropic", "model": "claude-opus-5-5", "apiKey": "sk-ant-..." }
응답 { "ok": false, "message": "invalid_request_error: credit balance is too low ..." }
```

- 관리자 화면의 "연결 확인"이 research를 거쳐 부른다. 키가 실리지만 HTTP로 한 번 가고 저장되지 않는다. 응답 `message`의 키 모양은 가린다.
- 에이전트가 짧은 호출(출력 16토큰)을 한 번 해 본다. thinking·추론 모델이 상한에 걸려 답이 잘려도 호출이 성공하면 `ok: true`다. 실패 사유는 공급자 오류 본문의 종류·메시지다.
- 공급자 모듈이 없는 서버(ingestion-worker)는 `501`이다. research는 에이전트로 보낸다. 경로가 없는 옛 에이전트(`404`)면 research는 "지원하지 않음"으로 화면에 돌려준다.

## 3. 아직 정해지지 않은 것 (요약)

| 항목 | 관련 절 | 비고 |
|---|---|---|
| 엔드포인트 경로·라우팅 방식 | 2.4 | ai 담당자의 FastAPI 설계 선호에 맞춤 |
| `errorMessage` 최대 길이 | 2.5 | Flyway 작성 시 함께 확정 |
| 결과 보관 기간 정확한 값, 갱신 배치 도입 여부 | 2.7 | 제안 24시간이지만 갱신 배치(`job.md` 7번) 없이는 보관 기간이 지나기 전 backend가 못 가져갈 수 있음 |
| ai 서비스 동시 처리 한도 초과 시 응답 | 2.8 | `429` vs 큐잉 |
| ~~시작 호출 응답 유실 시 멱등성(중복 실행 방지)~~ | 2.8 | #64에서 정리: 실행 번호 멱등 키 + 접수 불명은 같은 `Job`이 다시 보냄(`job.md` 4.2) |
| 결과를 "언제" 대상 도메인에 저장하는지(`getJob`과 결과 저장의 관계) | 2.7 | 지금 `getJob`은 `Job.status`만 동기화. 저장 성공 후에만 종료 확정하도록 재구성 필요 |
| ~~`PredictionRequest`에 `allowedDocumentVersionIds` 추가 여부~~ | 2.9, 2.14 | 2.14에서 추가로 정함(#216) |
| ~~허용 목록 밖 근거를 걸러낼 때 분석 전체 실패 여부~~ | 2.9, 2.14 | 2.14 C6: 그 근거만 뺌(#216) |
| ~~분석·예측 결과 모양을 파이프라인이 만들 수 있는지~~ | 2.14 | 구현됨(#284, #428) |
| ~~파이프라인과 등록은 ai, 앞뒤 연결은 backend로 나누는 것과 파이프라인 함수 입출력, agent 등록 위치~~ | 2.15 | 구현됨(#284, #428) |
| 자료 준비의 등록 함수 위치(ingestion-worker) | 2.15 | 열린 것. 배포된 ingestion-worker는 자료 준비가 가짜 모드다 |
| ~~retrieval의 기준 시점 필터~~ | 2.14 C9 | 구현됨(#300) |
| ~~K8s 매니페스트~~ | 2.11 | 배포됨(`infra/k8s/agent.yaml`, `ingestion-worker.yaml`) |
| 파이프라인 호출 방식(HTTP 최종 확정) | 2.12 | ai 담당자 합의 필요 |
| 보고서 에이전트 LLM 모델 이름 | 2.21 | 변수 `REPORT_LLM_MODEL`, 기본 `gpt-6.2-sol`(카드 구성과 같은 중간 등급). 운영 측정 뒤 정한다 |
| ~~재무 데이터 적재·예측 평가가 이 폴링 패턴을 그대로 쓸지~~ | 2.4 | 둘 다 쓴다(2.13 #135, 2.17 #289) |

## 4. 후속 이슈 목록 (제안)

합의가 끝나면 아래 작업이 필요하다. 실제 이슈 등록은 사용자 요청 시에만 한다(루트 `AGENTS.md` 5번).

| 영역 | 내용 |
|---|---|
| ai | FastAPI 껍데기 구현: 2.4의 엔드포인트, `X-Internal-Api-Key` 검증 미들웨어 |
| backend | ~~`PythonAiClient` 실제 HTTP 구현체 추가~~ → #114에서 완료(`mode=http`) |
| backend | ~~`PredictionRequest`에 `allowedDocumentVersionIds` 추가, `AnalysisRequest`의 `profileSnapshotJson` 정리~~ → 2.14(#216) |
| backend | ~~예측 평가, 재무 데이터 적재용 `PythonAiClient` 메서드 추가~~ → `startDataSync`(#135), `startEvaluation`(#289) |
| backend | ~~`job` 도메인 재구성: 결과 저장 성공 후에만 종료 확정~~ → #63에서 완료 |
| backend | ~~시작 요청 멱등키 설계~~ → #64에서 완료(분석·질문 생성 다시 보내기, 자료 준비 키) |
| infra | ai/server K8s 매니페스트, S3 읽기 권한(IRSA)·`S3_BUCKET`·`AWS_REGION` 전달 — backend/ai 양쪽과 협의 |
| backend/ai 공통 | `AI_SERVICE_API_KEY`/`INTERNAL_API_KEY` 환경변수를 `.env.example`에 추가 |

## 5. 다시 확인할 시점

| 시점 | 확인할 것 |
|---|---|
| ai 담당자 확인 후 | 이 문서의 "제안"·"열림" 표시를 실제 합의 결과로 갱신, 이슈 #51 체크리스트 반영 |
| ai/pipelines의 FastAPI 껍데기를 만들 때 | 2.4의 경로·응답 형식이 실제 구현과 일치하는지 |
| infra가 ai/server K8s 매니페스트를 만들 때 | 2.11의 S3 읽기 권한과 환경변수가 들어가는지 |
| prediction 작업별 이슈를 진행할 때 | 2.9의 `allowedDocumentVersionIds` 간극, 2.4의 평가 폴링 여부 |
| api-spec 문서가 만들어질 때 | 2.5의 에러 코드 접두사(`job.md` 미정 항목과 공유), 폴링 간격 권장값 |
