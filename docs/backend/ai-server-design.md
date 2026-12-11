# ai/server 설계 — FastAPI 껍데기

> 작성자 : 윤혜정 (이슈 #48)

> `ai/server`(FastAPI 껍데기, job 관리)의 구현 설계다. 담당은 backend다(`AGENTS.md` 2번 —
> `ai/server`는 예외적으로 backend 담당). `ai/server`를 제외한 `ai/`(분석·예측 로직, 파이프라인
> 연결)는 ai 담당 범위라 여기서 다루지 않는다.
>
> backend ↔ ai 호출 규약 자체는 `docs/backend/ai-contract.md`를 따른다. 이 문서는 그 규약을
> `ai/server` 코드로 어떻게 구현했는지를 다룬다.

> **지금 이름:** 본문의 `ai/server`는 `libs/job-shell`, `pipelines/`는 `services/ingestion-worker`, `mcp-server`는 `services/retrieval`로 옮겼다(#205). 단순 치환이 아니다. job-shell 코드는 패키지 폴더 안에 있어 `ai/server/main.py`는 `libs/job-shell/job_shell/main.py`, `ai/server/jobs/…`는 `libs/job-shell/job_shell/jobs/…`다. Dockerfile은 job-shell이 아니라 서비스마다 있다(`services/agent/Dockerfile`, `services/ingestion-worker/Dockerfile`). 1장의 디렉토리 구조는 옮기기 전 기록이다.

## 0. MSA 분리 (#194)

ai-server 하나가 맡던 일을 세 서비스로 나눴다. 작업 껍데기(`ai/server`)는 공유하고, 성격이 다른 일을 분리한다.

| 서비스 | 코드 | 맡는 일 | 주소 |
|---|---|---|---|
| 에이전트 `agent` | `libs/job-shell` + `services/agent` | 검토·질문 생성·예측 평가·카드 구성·정리 | `http://agent:8000` |
| 데이터 파이프라인 `ingestion-worker` | `libs/job-shell` + `services/ingestion-worker` | 문서 파싱·재무 적재(docling·torch·duckdb) | `http://ingestion-worker:8000` |
| 조회 `retrieval` | `services/retrieval` | DuckDB·Chroma 읽기 전용 조회 | `http://retrieval:8000` |

- 작업 종류 분배: `analysis`·`prediction`·`evaluation`·`card-plan`·`summary` → 에이전트, `document-preparation`·`data-sync` → ingestion-worker. backend가 `AI_SERVICE_BASE_URL`·`INGEST_SERVICE_BASE_URL`로 나눠 보낸다(상태 조회도 같은 기준).
- 서비스마다 등록 방식이 다르다.
  - agent: 실제 모드(`PIPELINE_MODE=real`)이고 `PIPELINE_ENTRYPOINT`(`prediction.register:register`)의 등록 함수를 불러 질문 생성·분석(검토)·예측 평가·카드 구성·요약(`SUMMARY`, #627)을 붙인다. 등록 함수는 이 하나뿐이고 안에서 차례로 붙인다. 정리는 job-shell의 `JobType`에 `SUMMARY`가 있을 때만 붙는다(`docs/ai/agent-summary.md` 14장).
  - ingestion-worker: 가짜 모드(`PIPELINE_MODE=fake`)라 `PIPELINE_ENTRYPOINT`를 주어도 등록 함수를 불러오지 않는다. 자료 준비는 가짜다. 데이터 적재만 `DATASYNC_DATA_DIR`이 있으면 모드와 상관없이 job-shell이 따로 등록해 실제로 돈다(`datasync.md` S16).

## 1. 디렉토리 구조

```
ai/server/
├── main.py              # create_app(): lifespan(DB 초기화, 재시작 정리, 워커 기동·종료), 오류 핸들러, /health
├── config.py            # 환경변수 설정 (Settings)
├── auth.py              # X-Internal-Api-Key 검증 (FastAPI Depends)
├── db.py                # sqlite3 연결, 스키마 생성
├── jobs/
│   ├── models.py        # JobStatus, JobType, Job
│   ├── pipeline.py      # ai 담당이 따르는 인터페이스: JobContext, PipelineError, PipelineFn
│   ├── registry.py      # job_type → 파이프라인 함수 매핑, 가짜/실제 등록(PIPELINE_MODE)
│   ├── files.py         # 자료 준비 원본을 로컬 경로로 준비(S3 내려받기 또는 로컬 폴더)
│   ├── repository.py    # SQLite CRUD, 상태 전이 조건
│   ├── service.py       # jobId 발급, 조회, 재시작 시 미종료 작업 정리
│   ├── worker.py        # asyncio.Queue + 워커 N개, 파이프라인 실행·결과 기록
│   └── router.py        # 요청·응답 스키마, POST/GET 엔드포인트
├── tests/               # pytest (sample_entrypoint.py: 실제 모드 테스트용 등록 함수)
├── pytest.ini
├── requirements.txt
├── Dockerfile           # 빌드 위치는 저장소 루트(pipelines/, ai/ 포함). compose·K8s 등록은 infra 이슈
├── Dockerfile.dockerignore  # 이 Dockerfile 전용 무시 목록
└── .env.example
```

## 2. 결정 사항

### 2.1 작업 상태 저장소 — SQLite (ai 담당자와 합의)

루트 `AGENTS.md` 7번에 미결로 있던 "ai 서비스의 작업 상태 저장 위치"를 ai 담당자와 합의해
SQLite 파일로 정했다.

- 재시작해도 상태가 남아, backend가 진행 중이던 작업을 "없는 작업"(404)으로 오판해 `FAILED`
  처리하는 사고(`ai-contract.md` 2.6)를 막는다. 종료된 작업의 결과도 반복 조회할 수 있다
  (`ai-contract.md` 2.7 멱등 조회).
- `docker-compose.yml`/K8s에 새 컨테이너(DB 서버)를 추가할 필요가 없다. 파이썬 표준 라이브러리
  `sqlite3`만 쓴다.
- 파일 경로는 `DB_PATH` 환경변수로 받고 **기본값을 두지 않는다.** 루트 `data/` 아래(예:
  `data/ai-server/jobs.db`)를 가리키게 한다. `data/`는 git 무시 대상이라 DB 파일이 커밋되지
  않는다. 상위 폴더는 기동 시 만든다.
- WAL 모드로 연다. 연결은 호출마다 새로 연다(쿼리가 작고, 연결을 스레드 간에 공유하지 않아도
  되도록).
- 전제: `ai/server`는 **단일 인스턴스**로만 돈다. SQLite는 여러 프로세스가 같은 파일에
  동시에 쓰는 상황에 적합하지 않다. K8s에 올릴 때는 파일을 둘 영구 볼륨(PVC)이 필요하다
  (infra 이슈). 4번(확장 가능성)에서 다룬다.

```sql
CREATE TABLE jobs (
  job_id        TEXT PRIMARY KEY,   -- uuid4 (36자, backend externalJobId 100자 상한 이내)
  job_type      TEXT NOT NULL,      -- document-preparation / analysis / prediction
  status        TEXT NOT NULL,      -- QUEUED / RUNNING / SUCCEEDED / FAILED
  result_json   TEXT,               -- SUCCEEDED일 때만
  error_message TEXT,               -- FAILED일 때만
  created_at    TEXT NOT NULL,      -- ISO 8601, UTC
  started_at    TEXT,
  finished_at   TEXT
);
```

- 요청 바디는 저장하지 않는다. 재시작 시 다시 실행하지 않으므로(2.7) 보관할 이유가 없다.
- 상태 변경은 허용된 이전 상태에서만 반영된다: `RUNNING`은 `QUEUED`에서만, `SUCCEEDED`/`FAILED`는
  `QUEUED`/`RUNNING`에서만. 종료된 작업은 바뀌지 않는다.

### 2.2 동시 실행 — in-process `asyncio.Queue`

- Redis/Celery 같은 외부 브로커를 쓰지 않는다. 단일 인스턴스에서 워커를 여러 서버로 분배할
  필요가 없고(Redis는 보통 여러 워커/인스턴스가 같은 큐·캐시를 공유해야 할 때 쓴다), 지금은
  공유할 상대가 없다.
- `asyncio.Queue` + `MAX_CONCURRENT_JOBS`(기본 2)개의 워커 코루틴으로 처리한다. 이 워커 수가 곧
  동시 실행 상한이다.
- 카드 구성(`CARD_PLAN`)은 전용 큐와 `CARD_PLAN_CONCURRENT_JOBS`(기본 2)개의 전용 워커로 따로 돈다(#579, A11).
  요약(`SUMMARY`, #630)도 같은 이유(사용자가 화면에서 기다리는 짧은 LLM 작업)로 `SUMMARY_CONCURRENT_JOBS`(기본 2)개의 전용 워커를 둔다.
  애널리스트 Agent(`ANALYST_VIEW`, #657)도 같은 이유로 `ANALYST_VIEW_CONCURRENT_JOBS`(기본 2)개의 전용 워커를 둔다(제안, `ai-contract.md` 2.19).
  공용 워커는 이 두 종류를 꺼내지 않고, 전용 워커는 자기 종류만 꺼낸다. 파이프라인 스레드 풀은 세 수를 합한 크기다.
- 파이프라인 함수는 동기 함수로 받고 `asyncio.to_thread`로 실행해 이벤트 루프를 막지 않는다.
  상태 기록(DB 쓰기)은 파이프라인 스레드가 아니라 워커 코루틴이 하고, 저장소 호출도
  `asyncio.to_thread`로 실행한다.
- 시작 요청 핸들러는 동기 함수라 스레드 풀에서 돈다. `asyncio.Queue`는 스레드 안전하지 않으므로
  워커 시작 시 이벤트 루프를 보관하고 `loop.call_soon_threadsafe`로 큐 삽입을 넘긴다.
- 워커는 작업 하나에서 예상하지 못한 오류가 나도 로그만 남기고 계속 돈다.

**저장소 오류** — 실행 전 실패와 실행 후 저장 실패를 구분한다.

| 시점 | 처리 |
|---|---|
| 실행 전(`mark_running`) | `STORE_RETRY_ATTEMPTS`번 재시도(지수 대기). 끝내 실패하면 파이프라인을 실행하지 않고 `FAILED`("작업을 시작하지 못했습니다.") |
| 실행 후 최종 저장 | 같은 횟수만큼 재시도. 끝내 실패하면 결과(또는 실패 사유)를 메모리에 보관하고, `PENDING_RETRY_INTERVAL_SECONDS`마다 저장만 다시 시도한다. **파이프라인은 다시 실행하지 않는다** |

보관 중인 동안 DB에는 `RUNNING`으로 보인다. 저장하지 못한 채 종료되면 재시작 정리(2.7)에서
`FAILED`가 된다.

**정상 종료** — 종료가 시작되면(lifespan shutdown) 다음 순서로 처리한다.

1. 새 작업을 받지 않는다. 시작 요청은 `503`.
2. 큐에서 기다리던 작업은 시작하지 않는다(DB에 `QUEUED`로 남아 재시작 시 `FAILED`).
3. 실행 중인 작업이 끝나고 최종 상태를 저장할 때까지 `SHUTDOWN_TIMEOUT_SECONDS`(기본 20초)
   기다린다.
4. 넘기면 그 작업을 `FAILED`("서버 종료로 작업이 중단되었습니다.")로 기록한다. 실행 스레드는
   취소로 멈추지 않으므로, 프로세스가 그 스레드를 기다릴 수 있다. 강제 종료(K8s grace period 초과
   등)로 기록하지 못한 작업은 재시작 정리(2.7)가 맡는다.
5. 보관 중인 최종 저장을 한 번 더 시도한다.

K8s에 올릴 때는 `terminationGracePeriodSeconds`를 `SHUTDOWN_TIMEOUT_SECONDS`보다 길게 잡는다
(infra 이슈).
- 큐 길이는 제한하지 않는다. 한도 초과 시 `429`로 응답할지는 `ai-contract.md` 2.8 열림 항목이라
  정해지면 추가한다.

### 2.3 엔드포인트 — `ai-contract.md` 2.4 그대로

| 메서드/경로 | 응답 | 비고 |
|---|---|---|
| `POST /internal/v1/jobs/document-preparation` | `202` + `{jobId}` | |
| `POST /internal/v1/jobs/analysis` | `202` + `{jobId}` | |
| `POST /internal/v1/jobs/prediction` | `202` + `{jobId}` | |
| `GET /internal/v1/jobs/{jobId}` | `200` + `{jobId, status, result, errorMessage}` / `404` | 없는 jobId만 404 |
| `GET /health` | `200` + `{status: "ok"}` | 인증 없음 |

- 시작 요청은 DB에 `QUEUED`로 저장하고 큐에 넣은 뒤 곧바로 `202`를 돌려준다. 파이프라인은
  워커가 뒤에서 실행한다.
- 상태 조회의 `result`는 `SUCCEEDED`일 때만, `errorMessage`는 `FAILED`일 때만 채운다. 나머지는
  `null`이다.
- 요청·응답 필드명은 camelCase다(backend `PythonAiClient` DTO와 1:1). 요청 바디는 이 이슈 범위가
  아니라 backend DTO 초안의 임시 필드를 그대로 쓴다. 작업별 입출력 이슈에서 확정되면 바꾼다.

| 작업 | 임시 요청 필드 |
|---|---|
| 자료 준비 | `documentId`, `documentVersionId`, `fileStorageKey`, `title`, `publishedDate` — 확정(`ai-contract.md` 2.15, #431) |
| 분석 | `analysisRunId`, `asOfDate`, `userInput`(선택), `dataVersion`(없으면 `null`), `allowedDocuments`(0개 이상), `canvas` — 확정(`ai-contract.md` 2.14, #216) |
| 예측 | `predictionRunId`, `analysisRunId`, `asOfDate`, `dataVersion`, `allowedDocuments`, `review` — 확정(2.14, #216) |

### 2.4 인증 — 공유 비밀키

`X-Internal-Api-Key` 헤더를 env의 `INTERNAL_API_KEY`와 비교하는 FastAPI `Depends` 하나
(`ai-contract.md` 2.10). `/internal/v1/jobs` 아래 모든 경로에 적용한다. 헤더가 없거나 다르면
`401`. 비교는 `secrets.compare_digest`로 한다.

### 2.5 오류 규약

| 상황 | 응답 |
|---|---|
| 없는 jobId 조회 | `404` (`ai-contract.md` 2.5 — 정확히 이 경우만) |
| 인증 실패 | `401` |
| 종료 중 시작 요청 | `503` |
| 요청 검증 실패 | `422`. 응답에는 필드 위치(`loc`), 종류(`type`), 사유(`msg`)만 담는다 |
| 그 밖의 서버 오류 | `500` + 일반 문구. 상세는 서버 로그에만 |

- FastAPI 기본 422 응답은 요청 입력값(`input`)을 그대로 되돌려준다. 문서 본문 등이 섞일 수
  있어 핸들러를 덮어써 입력값을 뺀다.
- 파이프라인 실행 중 실패는 HTTP 오류가 아니라 작업 상태 `FAILED` + `errorMessage`로 기록한다.
  - 파이프라인이 `PipelineError(user_message)`를 던지면 그 메시지를 500자로 잘라 기록한다.
    ai 담당 코드가 "보여도 되는 사유"를 직접 고르는 통로다.
  - 그 밖의 예외(결과가 JSON으로 직렬화되지 않는 경우 포함)는 "작업 처리 중 오류가
    발생했습니다."로 기록하고, 스택트레이스는 서버 로그에만 남긴다. 예외 문자열을 잘라서
    내보내지 않는 이유는 내부 경로·문서 원문이 섞일 수 있어서다.

### 2.6 가짜 파이프라인

실제 파이프라인이 붙기 전까지 모든 작업 종류에 가짜 구현을 등록한다. 동작은 환경변수로 고른다.

- `FAKE_PIPELINE_MODE`: `success`(기본, `{"fake": true}` 반환) 또는 `fail`(`PipelineError` 발생)
- `FAKE_PIPELINE_DELAY_SECONDS`: 끝나기 전 지연(기본 3초)

요청 플래그로 고르는 방식은 쓰지 않는다. 계약에 없는 필드가 API에 남기 때문이다. 테스트는
`create_app(settings, registry)`로 원하는 함수를 직접 등록한다.

### 2.6.1 실제 파이프라인 등록 (#86)

`PIPELINE_MODE=real`이면 `PIPELINE_ENTRYPOINT`("모듈경로:함수명")가 가리키는 ai 담당 등록 함수를 불러온다.

```python
# ai 담당 코드 (예: PIPELINE_ENTRYPOINT=ai.pipelines:register)
def register(registry: PipelineRegistry) -> None:
    registry.register(JobType.DOCUMENT_PREPARATION, prepare)   # 구현한 작업 종류만
```

- **등록하지 않은 작업 종류는 시작 요청을 `501`로 거절한다**("아직 지원하지 않는 작업입니다.").
  작업을 만들지 않으며, backend는 시작 실패를 `markFailed`로 끝낸다(`ai-contract.md` 2.5).
  가짜 구현을 섞어 쓰지 않는 이유: 배포에서 가짜 결과가 실제 결과처럼 저장될 수 있다.
  분석·예측 파이프라인(#66 등)이 등록 함수에 추가되면 거절이 자연히 풀린다.
- **자료 준비 원본은 서버가 준비한다.** 등록된 자료 준비 함수를 감싸, `fileStorageKey`의 원본을 로컬
  경로로 만든 뒤 payload의 `file_path`로 넘긴다. ai 코드는 저장소 방식을 모르고 경로만 읽는다.
  - `S3_BUCKET`이 있으면 S3에서 임시 폴더로 내려받고(확장자 유지), 작업이 끝나면(성공·실패 모두) 지운다.
    자격증명은 boto3 기본 체인(배포는 IRSA)이다.
  - 없으면 `FILE_STORAGE_DIR`(backend 로컬 저장소와 같은 폴더)에서 그 경로를 그대로 쓴다.
  - 키가 폴더를 벗어나거나(`../`, 절대 경로, 하위 폴더) 원본이 없으면 "원본 파일을 찾을 수 없습니다.",
    그 밖의 S3 오류는 "원본 파일을 읽지 못했습니다."로 실패한다. 키·버킷은 문구에 넣지 않는다.
- 잘못된 설정은 기동 시점에 막는다: 자료 준비가 등록됐는데 원본 위치(S3·로컬)가 없음, 버킷은 있는데 리전이 없음.
  (#135에서 바뀜: real 모드에서 등록 함수는 선택이다. 없으면 자료 준비·분석·예측은 `501`이고, 데이터 적재는
  `DATASYNC_DATA_DIR`이 있으면 ai/server가 직접 붙인다. 이유는 `docs/backend/datasync.md` S9)
- 이미지에는 `pipelines/`, `ai/` 코드만 넣고 **pipelines 의존성(docling, torch 등)과 모델 파일은 아직
  설치하지 않는다.** 실제 자료 준비 파이프라인(ai 담당, 별도 이슈)이 생길 때 ai 담당과 함께 정한다
  (모델을 이미지에 넣을지 기동 시 받을지, 그에 맞춘 `MAX_CONCURRENT_JOBS` 기본값). 그 전까지 이미지는 가짜 모드로만 쓴다.

### 2.6.2 결정 기록: 실제 파이프라인 등록 (#86, PR #110)

출발점: ai/server는 가짜 파이프라인만 등록했고, 이미지에는 `ai/server` 폴더만 들어갔다. 붙일 실제 자료 준비 함수(ai 담당)는 아직 없었다.

#### A1. ai 코드는 설정이 가리키는 등록 함수로 붙인다

| 후보 | 판단 |
|---|---|
| **(a) `PIPELINE_ENTRYPOINT="모듈경로:함수명"`의 `register(registry)`를 불러온다** (선택) | ai 폴더를 건드리지 않고 호출 규약만 정한다. ai 담당이 함수 하나만 만들면 붙는다 |
| (b) ai/server가 ai 모듈을 직접 import해 등록 | ai/server(backend 담당)가 ai 코드 구조를 알아야 하고, ai가 바뀔 때마다 ai/server도 고쳐야 한다 |

- `PIPELINE_MODE=fake`(기본)와 `real`로 나눠, 로컬 개발과 화면 연동은 지금처럼 가짜로 한다.

#### A2. 실제 모드에서 등록되지 않은 작업 종류는 `501`로 시작을 거절한다

| 후보 | 장점 | 단점 |
|---|---|---|
| **(a) 시작 거절 (`501`, 작업을 만들지 않음)** (선택) | 배포에서 가짜 결과가 실제 결과처럼 저장될 위험이 없다. backend는 규약대로 시작 실패(`markFailed`)로 끝낸다 | 분석·예측 화면은 파이프라인이 붙을 때까지 실패로 보인다 |
| (b) 가짜 유지 | 화면 흐름이 이어진다 | 배포에서 `{"fake": true}` 같은 결과가 진짜처럼 쌓인다 |

- 사용자 결정: (a)로 하되 TODO 주석을 남긴다(`jobs/registry.py`, `jobs/service.py`). 분석·예측이 등록 함수에 붙으면 거절은 자연히 풀린다.
- 응답 코드로 `501 Not Implemented`를 고른 이유: "서버가 이 기능을 아직 지원하지 않는다"는 뜻이 정확하고, `404`(모르는 jobId, 2.5에서 따로 쓰임)나 `422`(요청 형식 오류)와 섞이지 않는다.

#### A3. S3 원본은 ai/server 껍데기가 받아 로컬 경로로 넘긴다

| 후보 | 장점 | 단점 |
|---|---|---|
| **(a) 껍데기가 받아 payload의 `file_path`로 넘김** (선택) | ai 코드는 S3·로컬 구분 없이 경로만 읽는다. 저장소가 바뀌어도 ai 코드는 그대로다. 임시 파일 정리를 한 곳에서 한다 | ai/server에 boto3 의존성이 생긴다 |
| (b) `fileStorageKey`를 그대로 넘기고 ai 코드가 S3에서 직접 읽음 | 껍데기가 단순하다 | ai 코드가 저장소 방식과 자격증명을 알아야 한다. 로컬 개발에서는 다른 경로를 따로 짜야 한다 |

- `file_path`를 `JobContext`가 아니라 payload에 넣은 이유: `JobContext`는 기준 시점·허용 문서처럼 "서버가 고정해 바꿀 수 없는 값"을 담는 계약이다. 파일 경로는 자료 준비에만 있는 값이라 계약을 넓히지 않았다. 원래 payload는 바꾸지 않고 복사본에 더한다.
- 임시 파일은 원본 확장자를 유지한다. 파서(`pipelines.parsers.parse`)가 확장자로 형식을 고르기 때문이다.
- 키 검증: `../`, 절대 경로, 하위 폴더가 섞인 키는 "원본 파일을 찾을 수 없습니다."로 거절한다(backend 키 형식은 파일 이름 하나).
- 사용자 문구에 키·버킷을 넣지 않는다. 없는 키는 "원본 파일을 찾을 수 없습니다.", 그 밖의 S3 오류(권한 등)는 "원본 파일을 읽지 못했습니다."로 나눈다.

#### A4. pipelines 의존성과 모델 파일은 아직 설치하지 않는다

| 후보 | 판단 |
|---|---|
| **(a) 실제 파이프라인이 생길 때까지 보류** (선택) | 쓰지 않는 수 GB짜리 이미지(docling, torch, sentence-transformers)를 미리 만들지 않는다. 모델 처리 방식과 메모리 한도는 실제 함수가 있어야 잴 수 있다 |
| (b) 지금 설치, 모델은 기동 시 다운로드 | 이미지가 커지고 파드를 재시작할 때마다 모델을 다시 받는다 |
| (c) 지금 설치, 모델도 이미지에 포함 | 기동이 빠르지만 이미지가 가장 크고, 빌드 때 `HF_TOKEN`이 필요할 수 있다 |

- 이 항목은 #109로 넘겼다. 그 전까지 이미지는 가짜 모드로만 쓴다. 이미지 크기는 354MB였다.

#### A5. boto3는 1.44.0으로 고정하고, 테스트는 botocore `Stubber`로 한다

| 후보 (2026-11-26 기준) | 배포일 | 판단 |
|---|---|---|
| 1.44.12 | 11-25 | 최신, 배포 직후 |
| **1.44.0** (선택) | 11-10 | 배포 2주가 지났다. backend AWS SDK(2.58.0, 11-11)와 같은 기준 |
| 1.43.124 | 11-04 | 1.43 계열 마지막 |

- `botocore`는 boto3가 허용하는 1.44.x 범위에서 받아진다(로컬 설치 1.44.12).
- 테스트에는 botocore에 들어 있는 `Stubber`를 쓴다. moto 같은 패키지를 더하지 않는다. `download_file`은 내부에서 여러 요청을 보내 가짜 응답을 만들기 번거로워, `get_object` 응답 스트림을 직접 파일에 쓰는 방식으로 구현했다.

#### A6. 이미지는 저장소 루트에서 빌드하고, 무시 목록은 이 Dockerfile 전용으로 둔다

- `pipelines/`와 `ai/`를 함께 넣어야 하므로 빌드 위치를 저장소 루트로 바꿨다: `docker build -f ai/server/Dockerfile .`, `PYTHONPATH=/app`(#135에서 `/app:/app/pipelines`로. 수집기·적재기가 pipelines 폴더 기준으로 서로를 불러서, `datasync.md` S11).
- 무시 목록은 루트 `.dockerignore` 대신 `ai/server/Dockerfile.dockerignore`에 뒀다(BuildKit은 Dockerfile 이름 옆의 무시 목록을 먼저 쓴다). 루트 파일은 지시가 있을 때만 고치고(루트 `AGENTS.md` 2번), 루트 무시 목록은 다른 빌드에도 영향을 줄 수 있다.
- 무시 목록은 "전부 제외 후 `ai/`, `pipelines/`만 포함"으로 썼다. 이미지에 `tests/`, `.env`, `__pycache__`, `Icon` 파일이 들어가지 않는 것을 확인했다.

#### A7. `FILE_STORAGE_DIR`에는 기본값을 두지 않는다

- 로컬 원본 폴더는 backend의 `FILE_STORAGE_DIR`과 같은 곳이어야 한다. backend 기본값 `./data/files`는 backend 실행 폴더 기준이라, ai/server(`ai/server`에서 실행)에 같은 상대 경로를 두면 다른 폴더를 가리킨다.
- 그래서 기본값 없이, 실제 모드인데 `S3_BUCKET`도 `FILE_STORAGE_DIR`도 없으면 기동을 멈춘다. 잘못된 설정 조합(실제 모드인데 등록 함수 없음, 버킷은 있는데 리전 없음)도 같은 방식으로 막는다.

#### A8. `.env`에서 서버가 선언하지 않은 키는 무시한다 (CodeRabbit 지적 반영)

- 문제: 같은 `.env`에 ai 코드가 직접 읽는 키(`OPENAI_API_KEY` 등)를 채우면, pydantic-settings 기본값(`extra="forbid"`) 때문에 서버 기동이 실패했다(로컬에서 재현). 같은 키를 프로세스 환경변수로 주면 문제가 없었다.

| 후보 | 판단 |
|---|---|
| **(a) `extra="ignore"`** (선택) | 같은 `.env`를 공유해도 기동한다. 선언한 서버 키의 검증은 그대로다 |
| (b) 파이프라인 키를 서버 설정 필드로 선언 | 서버가 쓰지 않는 비밀 값을 서버 설정 객체가 들고 있게 된다 |
| (c) `.env`를 서버용·파이프라인용으로 나눔 | 로컬 개발에서 파일이 둘이 되어 실수하기 쉽다 |

- 대가: 서버 키 이름을 틀리게 쓰면(예: `MAX_CONCURENT_JOBS`) 오류 없이 무시되고 기본값이 쓰인다. 이름은 `.env.example`을 따른다고 주석에 적었다.
- 같은 리뷰에서 S3 응답 스트림을 실패 경로에서도 닫도록(`contextlib.closing`) 고쳤다. 쓰기 실패를 흉내 낸 테스트가 수정 전 코드에서 실패하는 것을 확인했다.

### 2.6.3 실제 모드로 도는 조건 (배포·로컬 compose, #630)

정리를 포함한 ai 작업이 가짜가 아닌 실제 파이프라인으로 돌려면 아래가 모두 맞아야 한다. 하나라도 빠지면 그 작업은 가짜 결과(research 스텁) 또는 `501`(agent가 붙이지 않음)이 된다.

| 조건 | 배포(`infra/k8s`) | 로컬 compose(`docker-compose.yml`) |
|---|---|---|
| research가 agent를 부른다 | `research.yaml` `AI_SERVICE_MODE=http`, `AI_SERVICE_BASE_URL=http://agent:8000` | 기본 `AI_SERVICE_MODE=stub`(가짜 결과, agent 없이 뜸). `AI_SERVICE_MODE=http`로 켜면 `http://agent:8000`으로 보낸다 |
| agent가 실제 모드·전체 등록 함수 | `agent.yaml` `PIPELINE_MODE=real`, `PIPELINE_ENTRYPOINT=prediction.register:register` | `--profile ai`의 `agent`(같은 값, `AGENT_PIPELINE_MODE=fake`로 바꿀 수 있음). 먼저 `docker build -f services/agent/base.Dockerfile -t telescope-agent-base:local .` |
| job-shell에 작업 종류가 있다 | 이미지가 같은 커밋의 `libs/job-shell`을 넣는다. 정리는 `JobType.SUMMARY`(#630)와 `services/agent/summary`(#627)가 둘 다 있어야 붙는다(없으면 등록 함수가 건너뛰고 `501`) | 같음 |
| LLM 키 | Secret `ai-server-secrets`의 `OPENAI_API_KEY` | `.env`의 `OPENAI_API_KEY`(셸의 같은 이름 값은 넘기지 않는다) |
| retrieval·모델 서빙 | `http://retrieval:8000`, `http://model-server:8000` | `--profile msa`의 `retrieval`. 모델 서빙은 compose에 없어 임베딩 검색·질문 예측 모델 단계는 실패할 수 있다 |

- **키가 없을 때**: 카드 구성·정리 등록 함수는 `OPENAI_API_KEY`가 없거나 틀리면 기동을 실패시킨다(가짜로 떨어지지 않는다). 배포는 파드가 뜨지 않아 바로 드러난다. 로컬은 키가 없으면 지금 관례대로 research 스텁(기본)이나 `AGENT_PIPELINE_MODE=fake`로 띄운다. 키가 틀려(만료 등) 기동은 됐는데 호출이 `401`이면 작업이 "정리를 만들지 못했습니다. 잠시 후 다시 시도해 주세요."로 실패한다.
- **agent가 꺼져 있을 때**: research는 시작 요청을 보내지 못한 작업을 `QUEUED`로 두고 조회 때마다 다시 보낸다. 연속으로 `JOB_RECONCILE_STALE_AFTER`(기본 1시간) 동안 닿지 못하면 실패로 끝낸다(`job.md`). 그동안 화면은 작업 중으로 보이므로, 로컬에서 agent를 끄면 진행 중이던 카드 구성·정리가 오래 멈춰 보인다.
- **확인**: CI의 "AI 서버 기동 확인"이 agent 이미지를 실제 모드·같은 등록 함수로 띄우고, 기동 로그에서 검토·질문 생성·예측 평가·카드 구성(정리 모듈과 `JobType.SUMMARY`가 있으면 정리까지)이 등록됐는지 본다. 빠지면 실패한다.

### 2.7 재시작 처리 — 미종료 작업은 `FAILED`로 확정

서버가 내려가면 메모리 큐와 실행 중이던 스레드가 사라진다. 그런데 DB에는 `QUEUED`/`RUNNING`이
남아, 그대로 두면 backend가 끝나지 않는 작업을 영원히 폴링한다(`ai-contract.md` 2.5의
"무한 재시도"와 같은 증상).

- 기동 시(lifespan) 미종료 작업을 모두 `FAILED` + "서버 재시작으로 작업이 중단되었습니다."로
  바꾼다. backend는 다음 폴링에서 이를 받아 `Job`을 실패로 기록하고, 사용자가 재요청한다.
- 다시 큐에 넣지 않는다. 같은 작업이 두 번 실행될 수 있고, 멱등성 설계(`ai-contract.md` 2.8)가
  정해지지 않았다.
- 종료된 작업(`SUCCEEDED`/`FAILED`)은 그대로 남아 계속 조회된다.

### 2.8 기준 시점·허용 문서 고정 주입

허용 문서 범위와 기준 시점은 서버가 강제한다(루트 `AGENTS.md` 4번). 파이프라인이 이 값을
바꾸거나 넓히지 못하게 다음 구조로 넘긴다.

```python
# jobs/pipeline.py
@dataclass(frozen=True)
class DataVersionScope:
    id: int
    duckdb_path: str
    embed: str | None = None                             # 판의 공용 문서 임베딩 모델 `모델@커밋`

@dataclass(frozen=True)
class JobContext:
    job_id: str
    as_of_date: date | None                              # 자료 준비는 None
    allowed_document_version_ids: frozenset[str] | None  # None = 이 작업 종류에 목록 없음(전체 허용 아님)
    data_version: DataVersionScope | None = None         # 판이 없으면 None (#332)
    # 공용 문서 버전 ID → `문서 키@지문`. 기본값은 빈 읽기 전용 매핑(MappingProxyType) (#332)
    allowed_document_keys: Mapping[str, str] = field(default_factory=_empty_keys, hash=False)

    def retrieval_scope_headers(self) -> dict[str, str]: ...  # retrieval `X-Scope-*` 헤더

PipelineFn = Callable[[JobContext, dict], dict]          # (ctx, payload) -> result
```

- 라우터가 요청의 `asOfDate`와 `allowedDocuments[].documentVersionId`로 `JobContext`를 만든다.
  `asOfDate`는 `payload`에서 빼고, `allowedDocuments`는 역할·발행일을 읽을 수 있게 `payload`에도 남긴다.
  기준 시점과 허용 범위는 `ctx` 값이 기준이다(2.14).
- `JobContext`는 frozen dataclass, 허용 목록은 `frozenset`이라 수정할 수 없다.
- 분석·예측 요청은 다음이면 `422`로 거절한다: 기준 시점이 없음, 공백 문서 ID, 같은 문서 두 번,
  기준 시점보다 뒤에 발행된 문서, 예산서(`BUDGET`) 2개 이상. 분석은 `canvas`도 필수다.
- 허용 문서 0개는 받는다(2.14 C5). 빈 목록은 "읽을 문서 없음"이고, "전체 허용"으로 해석하는 폴백은 없다.
- 같은 실행 번호(`analysisRunId`, `predictionRunId`)로 다시 오면 처음 작업의 `jobId`를 돌려준다(2.14 C8).
- 예측 요청에는 아직 허용 목록이 없다(`ai-contract.md` 2.9 간극). 계약에 추가되면 라우터에서
  `ctx`로 넘기기만 하면 된다.
- 판·임베딩 모델·공용 문서 내용 버전도 `ctx`에 고정한다(#332, 아래 A9).
  `ctx.retrieval_scope_headers()`가 이 값으로 retrieval MCP 범위 헤더를 만든다. 내부 API 키는 넣지 않는다.
- 공용 문서(`docVersion` 있음)를 허용했는데 판이나 `embed`가 없으면 `422`로 거절한다.

#### A9. 판·모델·공용 문서 내용 버전을 `JobContext`에 고정하고, 범위 헤더는 ctx에서 만든다 (#332)

- **문제**: #325에서 "판·문서 매핑·모델은 작업 내내 고정하고 LLM이 바꾸지 않는다"고 합의했는데, `JobContext`에는 기준 시점과
  허용 문서 ID만 있었다. 판(`dataVersion`)·`embed`·`docVersion`은 payload(일반 dict)에만 있어 파이프라인이 바꾸거나
  잘못 읽어도 서버가 막지 못했다.
- **결정**: `JobContext`에 `data_version`(`DataVersionScope`, frozen)과 `allowed_document_keys`(`MappingProxyType`, 읽기 전용)를
  더한다. 새 필드에 기본값을 둬 기존 생성 코드(agent 테스트 등)는 그대로 동작한다. payload에도 같은 값을 남겨 지금 코드가 깨지지 않게 한다.
- **헤더 만들기**: `retrieval_scope_headers()`가 retrieval이 읽는 형식(`services/retrieval/agent_mcp/deps.py`)으로 헤더를 만든다.
  헤더 형식이 agent마다 갈라지지 않고, 값은 늘 서버가 고정한 것이다. 쓸지는 ai 담당이 정한다(인계).

| 후보 | 판단 |
|---|---|
| **(a) ctx에 고정 + 헤더 만드는 함수** (선택) | 기준 시점·허용 문서와 같은 방식이라 일관된다. 헤더 형식이 한 곳에 있다 |
| (b) payload에만 두고 ai가 읽음 | 지금 상태. 고정이 서버에서 강제되지 않는다 |
| (c) job-shell이 MCP 클라이언트까지 만들어 넘김 | 범위는 가장 확실하지만 MCP 클라이언트·연결 관리가 backend로 넘어와 파이프라인 담당 구분과 어긋난다 |

- **확인한 근거**: `tests/test_jobs.py`(검토·질문 생성에서 ctx 고정과 수정 불가, 헤더 값, 판·공용 문서가 없을 때 헤더 생략, 기준 시점 없는 작업 거절, 판·모델 없이 공용 문서면 422).

#### A10. 분석·질문 생성은 10분을 넘기면 실패로 끝낸다 (#332, 임시 값)

- **문제**: LLM이나 retrieval 호출이 멈추면 작업이 `RUNNING`으로 계속 남았다.
- **결정**: job-shell이 실행 시간을 재서 상한을 넘으면 `FAILED`("작업 시간이 초과되었습니다. 다시 시도해 주세요.")로 끝내고, 늦게 온 결과는
  버린다. 대기열에서 기다린 시간은 세지 않는다. 상한은 분석·질문 생성 각각 환경변수로 바꾼다. 데이터 적재와 자료 준비에는 걸지 않는다.
- **실행 자리**: 파이썬 스레드는 강제로 끊을 수 없어, 파이프라인이 실제로 끝날 때 자리를 비운다. 멈춘 호출이 `MAX_CONCURRENT_JOBS`개면
  다음 작업이 기다린다. 파이프라인은 전용 스레드 풀에서 돌려, 모두 멈춰도 상태 저장은 막히지 않는다(PR #333 리뷰).

| 후보 | 판단 |
|---|---|
| **(a) job-shell이 상한을 강제** (선택) | 파이프라인이 협조하지 않아도 작업이 끝난다 |
| (b) research가 오래된 `RUNNING`을 실패 처리 | ai 작업은 계속 돌아 두 서비스의 상태가 어긋난다 |
| (c) 파이프라인 안에서만 확인(`deadline_seconds`) | 단계 사이에서만 확인해 호출 도중 멈춘 것은 끊지 못한다 |

- **남은 일**: 10분은 임시 값이다. ai팀의 실행 시간 측정이 끝나면 다시 정한다(`config.py` TODO). 실행 자리를 제때 비우려면 LLM 호출마다
  타임아웃이 필요하다(ai). 마감 시각을 `JobContext`로 넘길지도 그때 정한다.
- **#874에서 바뀜: 데이터 적재에도 4시간 상한**(`DATA_SYNC_TIMEOUT_SECONDS`, 기본 14400초). 자료 준비는 여전히 걸지 않는다.
  - 문제: 워커가 "진행 중"이라고 답하면서 적재가 끝나지 않으면 research는 끝내지 않으므로(`job.md` D12), 적재가 영영 `RUNNING`으로 남아
    새 적재가 막히고, 진행 중인 적재 조회(#871)를 보는 CD는 워커 배포를 계속 미룬다. 멈춘 워커를 고치는 배포도 나가지 못한다.
  - 값: 평소 적재는 1시간 30분~2시간, 첫 배치는 30~40분 더 걸려(`datasync.md` S21·S22) 평소 최대의 두 배로 둔다. 임시 값이고 ai팀 측정을 보고 다시 정한다(사용자 결정, 2026-12-11, 후속 #878).
  - 한계: 스레드는 끊을 수 없어 상한을 넘긴 적재는 끝날 때까지 실행 자리와 적재 잠금(`datasync.md` S13)을 쥔다.
    다음 적재가 잠금을 기한 없이 기다리면 남은 공용 자리까지 잡아 자료 준비가 멈추므로, 잠금은 1분까지만 기다리고 실패해 자리를 놓는다(`datasync.md` S6, PR #876 리뷰).
    research에는 `FAILED`로 보여 배포가 막히지 않으므로, 정말 멈춘 스레드는 워커를 다시 배포해 정리한다.

#### A11. 카드 구성은 전용 실행 자리에서 돌린다 (#579)

- **상황**: job-shell은 작업 종류와 관계없이 FIFO 큐 하나와 공용 워커(`MAX_CONCURRENT_JOBS`, 운영 4, agent 파드 1대)를 같이 썼다.
  카드 구성은 사용자가 입력창 앞에서 기다리는 짧은 작업(LLM 2번, 수 초~수십 초)이다. 배포 이미지에서 입력창이 켜지면서(#575) 실제 사용자가 쓴다.
- **문제**: 분석·질문 생성(상한 각 600초)이 공용 자리를 모두 차지하면 카드 구성이 그 뒤에 줄을 서서 최대 10분을 기다린다.
  #526 연결 점검(2026-12-08)에서 코드로 확인했다(`worker.py` 단일 큐).

| 후보 | 판단 |
|---|---|
| **(a) 종류별 전용 자리: 카드 구성 전용 큐와 전용 워커** (선택) | 긴 작업이 공용 자리를 모두 써도 카드 구성은 바로 시작한다. 기존 구조(큐 + 고정 워커)를 그대로 두고 큐와 워커를 하나 더 둘 뿐이라 종료·시간 상한·저장 재시도 동작이 그대로다. 카드 구성끼리 몰리면 그 안에서만 줄을 선다 |
| (b) 짧은 작업 우선 큐 | 대기열 순서만 바꾼다. 이미 실행 중인 긴 작업은 비켜 주지 않으므로, 공용 자리가 모두 차 있으면 여전히 최대 10분을 기다린다 |
| (c) 전용 자리 + 남는 공용 자리도 빌려 쓰기 | 카드 구성이 몰릴 때 조금 더 빨라진다. 대신 큐 두 개를 함께 기다리는 분배 로직이 필요하고(동시에 꺼낸 작업 되돌리기 등), 카드 구성은 짧아 이득이 작다. 실제로 몰리는지 지표로 본 뒤 정한다 |
| (d) 카드 구성 전용 agent 배포 | 파드 단위로 완전히 나뉜다. 대신 파드 하나 몫의 메모리(요청 1.5Gi)·배포 설정(infra)·모델 서버 연결이 더 들고, 한 이미지로 두 역할을 나누는 설정이 필요하다 |

- **값**: 기본 2. 카드 구성은 LLM·retrieval·모델 서버 HTTP 응답을 기다리는 작업이라 스레드 두 개를 더해도 CPU·메모리 부담이 작다.
  기본값이 들어 있어 배포 설정을 바꾸지 않아도 적용된다. `0`이면 전용 자리 없이 공용 자리를 같이 쓴다(이전 동작, 되돌리기용).
- **영향**: 동시에 도는 파이프라인 최대 수가 `MAX_CONCURRENT_JOBS + CARD_PLAN_CONCURRENT_JOBS + SUMMARY_CONCURRENT_JOBS`가 된다(운영 4 + 2 + 2, 정리 자리는 #630에서 더함).
  ingest-worker처럼 카드 구성을 등록하지 않은 서버는 전용 워커가 놀기만 한다(작업이 오지 않음).
- **확인**: `tests/test_dedicated_slots.py`
  - 공용 자리 1개를 분석이 쥐고 있어도 카드 구성이 바로 성공한다.
  - `0`이면 이전처럼 `QUEUED`로 기다린다.
  - 카드 구성이 전용 자리를 다 써도 분석은 공용 자리에서 바로 돌고, 두 번째 카드 구성은 공용 자리로 넘어가지 않는다.
  - 기본값은 2다.
  - 종료 대기 시간을 넘긴 전용 자리 작업도 `FAILED`(종료 사유)로 남는다.

#### A12. 작업 대기·실행을 지표로 내보낸다 (#295)

- **상황**: job-shell `/metrics`는 HTTP 요청 수·처리 시간·처리 중 요청만 셌다. 카드 구성 전용 실행 자리(A11)로 동시 실행이 운영 4개에서 6개로 늘었다. #580으로 research에서 ai 대기 시간(`startedAt - createdAt`)을 알 수 있게 됐지만, job-shell 안에서 큐에 몇 개가 쌓였고 얼마나 기다렸는지는 볼 수 없었다.
- **결정**: 작업 지표 5개를 같은 `/metrics`(prometheus_client 기본 레지스트리)에 더한다. 값은 프로세스(파드) 하나 기준이다.

| 지표 | 종류 | 라벨 | 재는 곳 | 보려는 것 |
|---|---|---|---|---|
| `job_queue_depth` | Gauge | `lane`, `job_type` | `submit`에서 +1, 워커가 꺼낼 때 −1 | 큐에 쌓인 작업 수. 전용 자리가 모자라는지 |
| `job_running` | Gauge | `lane`, `job_type` | 워커가 작업을 맡는 동안 +1 | 실행 자리 사용량. 시간 초과 뒤 자리를 붙잡은 동안도 센다 |
| `job_wait_seconds` | Histogram | `job_type` | 큐에 들어온 때 → 실행 시작(`mark_running` 성공 뒤) | job-shell 안에서 기다린 시간 |
| `job_run_seconds` | Histogram | `job_type`, `outcome`(`succeeded`·`failed`·`timeout`) | 실행 시작 → 결과가 정해진 때 | 실행 시간 분포. 시간 상한(A10)을 정할 근거 |
| `job_slot_held_after_timeout_seconds` | Histogram | `job_type` | 시간 초과로 실패 처리한 때 → 파이프라인이 실제로 끝난 때 | 멈춘 파이프라인이 자리를 더 붙잡은 시간(A10, #581) |

- `lane`은 `shared`(공용 자리)·`dedicated`(종류별 전용 자리, A11)다. `job_type`은 `analysis`·`prediction`·`card-plan`·`document-preparation`·`data-sync`다.
- 버킷은 `0.5, 1, 2.5, 5, 10, 30, 60, 120, 300, 600, 1200, 3600`초다. 작업은 수 초~수십 분이라 HTTP 버킷(최대 60초)과 따로 둔다.
- `timeout`의 실행 시간은 상한에 닿은 때까지만 잰다. 그 뒤 스레드가 자리를 붙잡은 시간은 `job_slot_held_after_timeout_seconds`로 따로 잰다. 한 숫자로 합치면 상한이 얼마나 지켜지는지와 멈춘 호출이 얼마나 오래 가는지를 구분할 수 없다.

| 정할 것 | 후보 | 선택과 이유 | 버린 대안 |
|---|---|---|---|
| 큐 길이를 재는 법 | (a) 넣고 뺄 때 Gauge를 올리고 내림 (b) 수집할 때 `asyncio.Queue.qsize()` 읽기(콜백 Gauge) | **(a)** — 수집은 이벤트 루프 밖 스레드에서 일어난다. 그 스레드가 asyncio 큐를 직접 읽지 않게 한다. prometheus_client의 Gauge 증감은 스레드 안전하다 | (b): 이벤트 루프 밖에서 큐를 읽는다. 큐가 종류별로 여러 개라 콜백도 늘어난다 |
| research 대기 시간과의 관계 | 둘 다 본다 | research `startedAt - createdAt`(#580)은 research → ai 전달을 포함한 대기다. `job_wait_seconds`는 job-shell 큐 안의 대기다. 둘의 차이가 전달 시간이다 | — |

- **수집**: Prometheus(#349, `infra/k8s/prometheus.yaml`)가 이미 `agent:8000`·`ingestion-worker:8000`의 `/metrics`를 모은다. 배포하면 따로 설정하지 않아도 모인다.
  - 예: 카드 구성 대기 p95는 `histogram_quantile(0.95, sum by (le) (rate(job_wait_seconds_bucket{job_type="card-plan"}[5m])))`.
- **남은 일**: #295의 배포 환경 측정에서 볼 파드 CPU 스로틀링(`container_cpu_cfs_throttled_periods_total`)은 지금 수집 대상(앱 `/metrics`만)에 없다. kubelet/cAdvisor 수집을 더할지, 측정 때 `kubectl top`으로 볼지 infra와 정한다.
- **확인**: `tests/test_metrics.py`
  - 대기·실행 중 수가 자리별로 오르내리고, 끝나면 원래대로 돌아온다(공용 자리의 분석, 전용 자리의 카드 구성).
  - 기다린 시간과 실행 시간을 성공·실패별로 남긴다.
  - 시간 초과는 실행 시간과 자리를 더 붙잡은 시간을 따로 남긴다.
  - `/metrics`에 작업 지표가 나온다.

### 2.9 설정 (환경변수)

| 변수 | 필수 | 기본값 | 설명 |
|---|---|---|---|
| `INTERNAL_API_KEY` | ○ | — | backend와 공유하는 비밀키 |
| `DB_PATH` | ○ | — | SQLite 파일 경로 (`data/` 아래 권장) |
| `MAX_CONCURRENT_JOBS` | | 2 | 공용 동시 실행 상한 (1 이상) |
| `CARD_PLAN_CONCURRENT_JOBS` | | 2 | 카드 구성 전용 실행 자리(0 이상, #579 A11). 공용 자리와 따로 센다. 0이면 공용 자리를 같이 쓴다 |
| `SUMMARY_CONCURRENT_JOBS` | | 2 | 요약 전용 실행 자리(0 이상, #630). 카드 구성과 같은 규칙 |
| `ANALYST_INSIGHT_CONCURRENT_JOBS` | | 1 | 둘러보기 연간 애널리스트 Agent 전용 실행 자리(0 이상, #669). 적재 뒤 배치가 한꺼번에 보내도 캔버스 작업이 밀리지 않게 따로 센다 |
| `ANALYST_VIEW_CONCURRENT_JOBS` | | 2 | 애널리스트 Agent 전용 실행 자리(0 이상, #657). 카드 구성과 같은 규칙 |
| `ANALYSIS_TIMEOUT_SECONDS` | | 600 | 분석 실행 시간 상한(초). 임시 값(A10) |
| `PREDICTION_TIMEOUT_SECONDS` | | 600 | 질문 생성 실행 시간 상한(초). 임시 값(A10) |
| `CARD_PLAN_TIMEOUT_SECONDS` | | 300 | 프롬프트 카드 구성 실행 시간 상한(초). 임시 값, 운영 측정 뒤 정한다(#527, `card-plan.md` 5장) |
| `EVALUATION_TIMEOUT_SECONDS` | | 600 | 예측 평가 실행 시간 상한(초). 질문 생성과 같게 둔 임시 값, 운영 측정 뒤 정한다(#289, `ai-contract.md` 2.17) |
| `SUMMARY_TIMEOUT_SECONDS` | | 300 | 요약 실행 시간 상한(초). 카드 구성과 같게 둔 임시 값, 운영 측정 뒤 정한다(#630, `ai-contract.md` 2.18) |
| `ANALYST_INSIGHT_TIMEOUT_SECONDS` | | 300 | 둘러보기 연간 애널리스트 Agent 실행 시간 상한(초). 캔버스와 같게 둔 임시 값(#669, `ai-contract.md` 2.20) |
| `ANALYST_VIEW_TIMEOUT_SECONDS` | | 300 | 애널리스트 Agent 실행 시간 상한(초). 요약과 같게 둔 임시 값, 운영 측정 뒤 정한다(#657, `ai-contract.md` 2.19) |
| `PIPELINE_MODE` | | `fake` | `fake`(모든 작업 가짜) / `real`(등록된 작업만, 나머지 `501`). 데이터 적재는 두 모드 모두 `DATASYNC_DATA_DIR`이 있으면 실제(#215) |
| `PIPELINE_ENTRYPOINT` | | — | ai 담당 등록 함수 `모듈경로:함수명`. 없으면 ai 파이프라인을 붙이지 않는다 |
| `DATASYNC_DATA_DIR` | | — | 재무 데이터 적재 작업 폴더(#135). 값이 있으면 모드와 상관없이 실제로 적재한다(#215). `S3_BUCKET`이 있으면 새 판을 S3 `duckdb/`에 올린다 |
| `OPENDART_API_KEY` | 적재 시 ○ | — | 수집기가 프로세스 환경변수(또는 저장소 루트 `.env`)에서 직접 읽는다. `ai/server/.env`로는 전달되지 않는다. 배포는 Secret(`datasync.md` 3장) |
| `S3_BUCKET` | | — | 있으면 자료 준비 원본을 S3에서 받는다 |
| `AWS_REGION` | `S3_BUCKET`이면 ○ | — | S3 리전 |
| `FILE_STORAGE_DIR` | real이고 S3가 없으면 ○ | — | 로컬 원본 폴더. backend의 `FILE_STORAGE_DIR`과 같은 곳 |
| `FAKE_PIPELINE_MODE` | | `success` | `success` / `fail` |
| `FAKE_PIPELINE_DELAY_SECONDS` | | 3.0 | 가짜 파이프라인 지연 |
| `SHUTDOWN_TIMEOUT_SECONDS` | | 20.0 | 종료 시 실행 중 작업을 기다리는 최대 시간 |
| `STORE_RETRY_ATTEMPTS` | | 3 | 저장소 호출 시도 횟수(첫 시도 포함) |
| `STORE_RETRY_DELAY_SECONDS` | | 0.5 | 재시도 첫 대기 시간(지수 증가) |
| `PENDING_RETRY_INTERVAL_SECONDS` | | 5.0 | 최종 저장 실패분을 다시 시도하는 주기 |
| `LOG_LEVEL` | | `INFO` | |
| `KAFKA_JOB_TYPES` | | — | Kafka로 받을 작업 종류(쉼표, 예: `card-plan,analysis`). 비어 있으면 소비자를 띄우지 않고 HTTP로만 받는다. 받을 수 있는 종류: `card-plan`·`analysis`·`prediction`(#214, `job-queue.md` Q4) |
| `KAFKA_BOOTSTRAP_SERVERS` | `KAFKA_JOB_TYPES`면 ○ | — | 브로커 주소(쉼표로 여러 개). 결과 본문을 쓸 `S3_BUCKET` 또는 `FILE_STORAGE_DIR`도 있어야 한다(Q5) |
| `POD_NAME` | | — | 파드 이름. 소비자 고정 ID(`{파드}-{종류}`)에 쓴다. 없으면 고정 ID 없이 붙는다(Q4) |
| `KAFKA_SESSION_TIMEOUT_MS` | | 45000 | 응답 없는 소비자를 그룹에서 빼기까지의 시간(6초~30분). 재배포 리밸런스를 피하려면 파드 재시작 시간보다 길게(Q4, 10장) |
| `KAFKA_REBALANCE_WAIT_SECONDS` | | 330 | 파티션을 넘겨주기 전에 실행 중 작업을 기다리는 상한(Q4) |

`.env`에서 위 표에 없는 키(ai 파이프라인용 `OPENAI_API_KEY` 등)는 서버 설정이 무시한다. 같은 `.env`를 공유해도 기동이 실패하지 않는다. 표의 키는 그대로 검증한다.

LLM 키(`OPENAI_API_KEY`), 임베딩 모델(`PARSER_EMBED_MODEL`), `HF_TOKEN`은 ai 코드가 직접 읽는다(`.env.example`에 이름만).
ChromaDB·MCP 주소는 그 값을 쓰는 파이프라인 코드가 붙을 때 추가한다.

### 2.10 실행과 테스트

```bash
cd ai/server
pip install -r requirements.txt
INTERNAL_API_KEY=... DB_PATH=../../data/ai-server/jobs.db uvicorn main:app --port 8000
pytest
```

이미지는 저장소 루트에서 빌드한다(`pipelines/`, `ai/`를 함께 넣는다).

```bash
# 저장소 루트에서
docker build -f ai/server/Dockerfile -t telescope-ai-server .
```

테스트 범위: 상태 전이, 즉시 반환, 없는 작업 404, 인증 401, `PipelineError` 메시지 전달, 일반
예외 숨김, 500자 자르기, 직렬화 불가 결과, 동시 실행 상한, `ctx` 고정·payload 분리, 허용
목록·기준 시점 누락 422, 422 응답의 입력값 제거, 작업 종류별 시작, 재시작 후 정리, 정상 종료 시
실행 중 작업 완료 저장, 종료 대기 초과 시 FAILED, 종료 후 제출 거부, 다른 스레드에서의 제출(디버그
모드 루프), 최종 저장 실패 시 즉시·백그라운드 재시도(파이프라인 1회), 실행 전 저장 실패 시 FAILED.

동시 실행처럼 타이밍이 걸린 테스트는 고정 지연 대신 `threading.Event`로 진입·해제를 제어한다.

## 3. 지금 안 하는 것 (추측성 설계 금지)

다음은 아직 정해지지 않았거나(`ai-contract.md`의 "열림") 필요하다고 확정되지 않아서, 코드에
미리 끼워 넣지 않는다. 결정되면 그때 추가한다.

| 항목 | 이유 |
|---|---|
| 멱등키 컬럼/로직 | backend가 멱등키를 아직 못 정했다(`ai-contract.md` 2.8). 안 쓸 컬럼을 미리 만들지 않는다 |
| 결과 보관 기간 정리(삭제) 배치 | 정확한 보관 기간이 안 정해졌다(`ai-contract.md` 2.7). MVP는 영구 보관 |
| 큐 길이 제한, `429` 응답 | 한도 초과 시 응답 방식이 안 정해졌다(`ai-contract.md` 2.8) |
| 재시작 후 작업 재실행 | 중복 실행 위험. 멱등성이 정해진 뒤 다시 검토(2.7) |
| Redis/외부 큐, 저장소 추상 인터페이스 | 지금 쓰지 않을 구현체를 미리 만들면 죽은 코드가 된다 |

## 4. 확장 가능성 (지금 구현하지 않음, 메모만)

`ai/server`가 여러 인스턴스로 늘어나야 하는 시점(사용자가 늘어 동시 사용이 많아질 때)이 오면
아래를 다시 설계한다. **지금은 코드에 이를 위한 추상화나 설정 분기를 넣지 않는다** — 모듈이
이미 역할별로 나뉘어 있어(`jobs/repository.py`, `jobs/worker.py`) 그때 가서 이 두 모듈만
바꾸면 된다.

| 지금 | 늘어나면 | 바꿀 곳 |
|---|---|---|
| SQLite 파일 하나 | 여러 인스턴스가 공유하는 DB(Postgres 등) | `jobs/repository.py` |
| in-process `asyncio.Queue` | Celery/RQ + Redis 같은 분산 큐 | `jobs/worker.py` |
| 단일 인스턴스 전제 | 로드밸런서 뒤 여러 인스턴스, sticky routing 불필요(공유 상태로 이전) | `main.py`, 배포 설정(infra 영역) |

이 표의 "늘어나면" 쪽은 결정된 사항이 아니라 참고용 방향이다. 실제로 그 시점이 오면 그때
요구사항(동시 사용자 수, 지연 허용치 등)을 보고 다시 정한다.

## 5. 참고

- 호출 규약: `docs/backend/ai-contract.md`
- backend 파일 저장소(키 형식, S3 구현): `docs/backend/file-storage.md`
- `Job`(backend 쪽) 전이 규칙: `docs/backend/job.md`
- 폴더 담당: `AGENTS.md` 2번
