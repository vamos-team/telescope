# 재무 데이터 적재 배치 (`datasync`)

> 작성자 : 윤혜정

> 공용 자료를 수집·적재하는 배치를 정해진 때에 실행하고, 실행 이력과 지금 쓰는 재무 판(버전)을 관리한다. #135의 배치에 #281 통합 수집·적재 연결을 반영했다. 운영 접속·저장 공간 설정과 실제 배포 확인은 별도다.
> 코드가 바뀌면 이 문서도 함께 고친다.

## 1. 역할과 담당

- **backend**: 배치를 돌리는 일. 언제 시작할지(스케줄), 시작 요청, 결과 확인, 실행 이력(`DataSyncRun`), 지금 쓰는 판(`DataVersion`) 전환. ai/server(backend 담당)에 "데이터 적재" 작업 추가
- **ai**: `services/ingestion-worker/collectors/sync.py`·`loaders/sync.py`의 통합 수집·적재 함수와 그 입출력. backend는 `libs/job-shell`에서 이를 연결하고, 저장소를 직접 열지 않는다.
- 담당 구분은 사용자 확인(2026-11-27). AGENTS.md 2장에는 폴더 담당만 있고 "배치를 누가 돌리나"는 없었다.

## 2. 흐름

```
[backend] 스케줄러(cron, 서울 시간) 또는 관리자 수동 실행
   │  ① DB 잠금 → 가장 최근 실행이 끝나지 않았으면 그것을 돌려주고 끝
   │  ② Job(DATA_SYNC, QUEUED) + DataSyncRun 만들기 (한 트랜잭션)
   │  ③ ai/server에 적재 작업 시작 요청 → 접수 markStarted / 거절 markFailed / 응답 못 받음 QUEUED로 두고 ⑥에서 다시 보냄(S12)
   ▼
[ai/server] (한 번에 적재 하나, S13)
            ④ 통합 수집기: 회사마다 XBRL·공시 원문·잠정실적·IR 받기 + 택소노미
            ⑤ 통합 적재기: 받아 둔 zip 전체로 새 DuckDB 파일 만들기 + 잠정실적, IR·공시 원문은 ChromaDB 적재
               → <DATASYNC_DATA_DIR>/duckdb/finance-<실행번호>.duckdb
            ⑤' 운영(S3_BUCKET 있음): S3 duckdb/finance-<실행번호>.duckdb로 올리고 파드 안 판 파일은 지움.
               다 올라간 뒤에만 성공, 판 위치(duckdbPath)는 S3 키(S15)
   ▼
[backend] ⑥ 결과 확인 스케줄러(1분마다): 접수 번호가 없는 작업은 같은 실행 번호로 다시 보내고(멱등),
             끝나지 않은 적재 작업의 ai 상태를 물음
          ⑦ 성공 → 문서 단계 경고 저장 + 이전 판 끄기 + 새 판 켜기(한 트랜잭션, #63·#281)
             실패 → 실패 사유만 남고 이전 판 유지
```

분석은 시작할 때 그 시점의 활성 판 번호를 `AnalysisRun.dataVersionId`로 남긴다(분석 이슈에서 연결, `DataSyncService.activeVersion()`).

## 3. 구성

| 클래스 | 역할 |
|---|---|
| `DataSyncService` | 시작(중복 방지), 결과 확인(`pollUnfinished`), 이력, 활성 판 조회 |
| `DataSyncResultHandler` | `JobResultHandler`(`DATA_SYNC`). 결과의 `duckdbPath`로 새 판을 켜고 이전 판을 끔. 준비된 공용 문서를 등록해 새 판에 묶음(#288) |
| `DataSyncDocuments` | 결과의 `embed`·`documentList`를 읽고 계약을 확인(#288) |
| `DataVersionDocument` | 판에 들어간 공용 문서 버전(V23) |
| `DataSyncScheduler` | 시작 신호(cron)와 결과 확인(주기). 예외는 로그로만 남김 |
| `DataSyncController` | `POST`·`GET /api/v1/data-sync-runs` (관리자 전용) |
| `DataSyncRun`, `DataVersion` | 엔티티. 스키마는 `V5`, `V14`, 경고 JSON은 `V22` |
| `global/config/SchedulingConfig` | `@EnableScheduling`, 배치 전용 스케줄러 스레드 |
| ai/server `jobs/datasync.py` | 수집기 → 택소노미 → 적재기 순서로 부르는 연결 |

설정(backend `application.yml` `app.datasync`)

| 설정 | 환경변수 | 기본 | 설명 |
|---|---|---|---|
| `cron` | `DATASYNC_CRON` | `-`(꺼짐) | 시작 시각. 배포는 `0 0 3 * * *`(매일 03:00) |
| `poll-interval` | `DATASYNC_POLL_INTERVAL` | `PT1M` | 결과 확인 주기 |
| `corp-codes` | `DATASYNC_CORP_CODES` | 비어 있음 | 대상 회사 DART 고유번호(쉼표). 비어 있으면 시작하지 않음 |
| `years` | `DATASYNC_YEARS` | 5 | 오늘부터 몇 년 전 공시까지 받을지 |

job-shell(ingestion-worker): `DATASYNC_DATA_DIR`(작업 폴더. 값이 있으면 `PIPELINE_MODE`와 상관없이 실제로 적재, S16), `S3_BUCKET`·`AWS_REGION`(있으면 새 판을 S3에 올림, S15), `OPENDART_API_KEY`(DART API 키), 적재기의 `PARSER_EMBED_MODEL`·`CHROMA_URL`(운영 예: `http://chroma:8000`)을 쓴다. 파싱 수리·VLM은 AI 코드가 `OPENAI_API_KEY`를 사용한다. 키 값은 코드·문서에 넣지 않는다.

`OPENDART_API_KEY`는 **ai/server 설정(`ai/server/.env`)으로는 전달되지 않는다.** 수집기(`_api_key()`)가 ① 프로세스 환경변수, ② 저장소 루트 `.env` 순서로만 읽고, ai/server 설정은 이 키를 선언하지 않으며 `.env` 값을 환경변수로 올리지도 않는다.

| 실행 방식 | 키를 두는 곳 |
|---|---|
| 배포(K8s) | ai/server 컨테이너 환경변수(Secret). 이미지 안에는 루트 `.env`가 없다(`/app/.env` 없음) |
| 로컬 `uvicorn` | 실행 전에 셸에서 `export OPENDART_API_KEY=...`(권장). 또는 저장소 루트 `.env` |

## 4. 결정 기록 (#135)

### S1. 시작 신호는 Spring `@Scheduled`

| 후보 | 판단 |
|---|---|
| **(a) Spring `@Scheduled`** (선택) | backend 안 한 곳. 의존성 추가 없음. 중복 확인·이력 기록을 같은 서비스에서 한다 |
| (b) K8s CronJob이 backend의 수동 실행 API 호출 | backend가 여러 대여도 신호는 한 번. 대신 관리자 토큰을 CronJob에 넣어야 하고 시간 설정이 infra로 간다 |
| (c) Jenkins | 실행 화면이 생기지만 도구가 늘고 지금 프로젝트에 없다 |

- (a)의 약점(backend가 여러 대면 각자 신호를 줌)은 S5의 DB 잠금으로 막는다. 그 시각에 backend가 재시작 중이면 그날은 건너뛰므로 관리자 수동 실행을 함께 둔다.
- 기본값은 꺼짐(`-`). 배포 기본 프로필도 `local`이라 프로필로 켜고 끌 수 없어서, 배포에서만 `DATASYNC_CRON`을 넣어 켠다.

### S2. 실행은 ai/server의 작업으로

| 후보 | 판단 |
|---|---|
| **(a) ai/server 작업** (선택) | 업로드와 같은 "시작 → 작업 번호 → 폴링 → 결과 저장"(#63)을 쓴다. backend가 이력·판을 직접 기록한다 |
| (b) K8s CronJob으로 pipelines 이미지 실행 | 자원이 분리되지만, PostgreSQL은 backend만 쓰고(AGENTS.md 3장) 콜백도 없어서(1장) 결과를 받을 길이 없다 |

- 약점: ai/server가 무거워진다(duckdb, 적재기의 임베딩 모델). #109(파서 실행 환경)와 같은 일이라 함께 푼다.
- ai/server 쪽 연결(`jobs/datasync.py`)은 backend 담당이고, 수집기·적재기 함수를 그대로 부른다. 실행할 때만 불러와서(지연 import) 의존성이 없는 가짜 모드·테스트에는 영향이 없다.

### S3. 실행 상태는 공통 작업(`Job`)으로

| 후보 | 판단 |
|---|---|
| **(a) `Job` 재사용** (선택) | `JobType.DATA_SYNC`를 더하고 `DataSyncRun.jobId`가 작업을 가리킨다(문서 버전과 같은 모양). 상태 전이·폴링·일시 오류 재시도·결과 저장 후 완료·실패 횟수 제한(#63)을 그대로 쓴다 |
| (b) `DataSyncRun`이 ai 작업 번호를 직접 갖고 상태도 스스로 관리 | 이전 ERD("적재는 Job을 쓰지 않는다")와 맞지만, 폴링·재시도·실패 처리를 한 벌 더 만들어야 한다 |

- V14에서 `data_sync_run`의 `status`·`started_at`·`finished_at`을 지우고 `job_id`(고유)·`requested_by`를 더했다. 적재 코드가 없어 쌓인 행이 없었다.
- 화면이 폴링하지 않는 배치라 결과 확인은 S6의 스케줄러가 한다. `Job` 조회 API(`GET /jobs/{id}`)로도 진행을 볼 수 있다.

### S4. 판마다 다른 DuckDB 파일

| 후보 | 판단 |
|---|---|
| **(a) 판마다 다른 파일** `finance-<실행번호>.duckdb` (선택) | 지난 판이 남아 "분석이 어느 판의 숫자로 만들어졌나"를 다시 볼 수 있다. 읽는 쪽은 활성 판의 파일만 열면 된다. `DataVersion.filePath`에 위치를 남긴다 |
| (b) 한 파일을 갈아끼움 | 적재기 기본 동작이라 단순하지만, 지난 판이 사라져 분석이 기록한 판 번호가 빈 이름이 된다 |

- 활성 판은 DB 부분 유일 색인(`uk_data_version_active ... WHERE is_active`)으로 **최대 하나**다. 첫 적재가 성공하기 전에는 활성 판이 없다(`activeVersion()`이 비어 있음). 색인은 중복만 막고 존재는 강제하지 않는다. 새 판을 켤 때 이전 판 끄기를 먼저 DB에 보낸다(Hibernate는 한 번에 보낼 때 추가를 수정보다 먼저 해서, 그대로 두면 색인에 걸린다).
- 저장 위치는 우선 ai/server 작업 폴더(`DATASYNC_DATA_DIR`)다. 읽는 쪽(mcp-server, ai 영역, 아직 클러스터에 없음)과 같은 파일을 봐야 해서 S3·공유 저장소 등은 ai 담당과 정한다(7장).
- 지난 판 파일 보관 기간은 정하지 않았다(지금은 모두 남음).

### S5. 중복 실행은 DB 잠금으로 막는다

| 후보 | 판단 |
|---|---|
| **(a) PostgreSQL advisory lock** (`pg_advisory_xact_lock`) (선택) | 잠글 행이 없어도(첫 실행) 잠근다. 트랜잭션이 끝나면 풀린다. backend가 여러 대여도 한 줄로 선다 |
| (b) 가장 최근 실행 행을 `FOR UPDATE` | 첫 실행 전에는 잠글 행이 없다 |
| (c) ShedLock 같은 라이브러리 | 의존성과 잠금 테이블이 늘어난다 |

- 잠금 안에서 "가장 최근 실행의 작업이 끝났나"를 보고, 끝나지 않았으면 새로 만들지 않고 그 실행을 돌려준다(관리자 API는 `200`).
- 확인한 근거: 두 스레드가 같은 순간 시작해도 실행이 하나만 생기는 테스트. 잠금 줄을 빼면 이 테스트가 3번 중 3번 실패하는 것을 확인했다.

### S6. 결과 확인도 backend 스케줄러가 한다

- 업로드는 화면이 `GET /jobs/{id}`를 폴링해 결과가 저장되지만, 배치는 물어볼 화면이 없다. 스케줄러가 `PT1M`마다 끝나지 않은 `DATA_SYNC` 작업을 `JobService.getJob`으로 확인한다.
- 일시 오류는 다음 주기에 다시, ai에 없는 작업(404)은 실패, 결과 형식 오류는 실패 횟수로 센다(#63과 같은 규칙).
- 끝나지 않은 작업이 없으면 DB 조회 한 번으로 끝난다.

### S7. 배치 전용 스케줄러 스레드

- `@EnableScheduling`만 켜면 WebSocket 하트비트용 `messageBrokerTaskScheduler`가 유일한 `TaskScheduler`라 배치도 그 스레드에서 돈다. 결과 확인이 길어지면 하트비트가 늦는다.
- `SchedulingConfig`에서 배치 전용 `ThreadPoolTaskScheduler`(2개)를 두었다. 빈이라 종료 때 정리된다.

### S8. 가짜 구현은 적재를 하지 않는다

- backend 가짜 ai(`PythonAiClientStub`)는 적재 시작을 거절하고, ai/server 가짜 모드는 적재 작업을 늘 실패시킨다("가짜 모드에서는 재무 데이터를 적재하지 않습니다.").
- 이유: 가짜 성공을 내면 파일이 없는 판이 활성화되어, 분석이 존재하지 않는 숫자를 가리키게 된다.
- #215부터는 `DATASYNC_DATA_DIR`이 있으면 가짜 모드에서도 실제 적재가 붙는다(S16). 작업 폴더가 없을 때만 늘 실패한다.

### S9. ai/server 실제 모드에서 ai 등록 함수를 필수로 두지 않는다

- 전에는 `PIPELINE_MODE=real`이면 `PIPELINE_ENTRYPOINT`가 필수였다. 그런데 데이터 적재는 ai 등록 함수가 아니라 ai/server가 직접 붙이고, ai의 자료 준비 함수(#134)는 아직 없다. 필수로 두면 적재를 실제 모드로 돌릴 수 없다.
- 그래서 등록 함수는 선택으로 바꾸고, 자료 준비 원본 위치(S3·로컬) 확인은 자료 준비가 등록될 때만 한다. 등록 함수가 없으면 자료 준비·분석·예측은 `501`이다.
- 덕분에 배포에서 `PIPELINE_MODE=real`만 켜도 업로드가 가짜 결과 대신 "아직 지원하지 않는 작업"으로 실패한다.

### S10. 수집기의 `SystemExit`를 잡는다

- 수집기는 API 키가 없으면 `SystemExit`를 던진다(명령줄 도구로 만들어져서). `SystemExit`는 `Exception`이 아니라, 그대로 두면 ai/server 작업 실행기 스레드까지 올라간다.
- ai/server 연결에서 `SystemExit`까지 잡아 "DART API 키가 설정되지 않았습니다."로 바꾼다. ai 담당께는 라이브러리로 쓸 때 일반 예외를 던지도록 제안한다.

### S11. 이미지 모듈 경로에 `pipelines`를 더한다

- 수집기·적재기는 `pipelines` 폴더를 기준으로 서로를 부른다(`from parsers import ...`). 저장소 루트만 모듈 경로에 있으면 `collectors`를 찾지 못한다(로컬에서 확인).
- ai/server `Dockerfile`: `PYTHONPATH=/app:/app/pipelines`.

### S12. 접수됐는지 모르는 시작은 실패로 확정하지 않고, 같은 실행 번호로 다시 보낸다 (PR #141 리뷰)

문제: 처음 구현은 시작 호출이 어떤 이유로든 실패하면 `markFailed`였고, 커밋 뒤 ai 요청 전에 서버가 멈추는 경우는 다루지 않았다.
- 커밋 직후 backend가 멈추면 실행이 접수 번호 없는 QUEUED로 남는다. 결과 확인은 접수 번호가 없으면 건너뛰므로 영영 끝나지 않고, 그동안 새 적재가 모두 막힌다(S5가 "끝나지 않은 실행"을 돌려주므로).
- ai가 접수한 뒤 응답이 끊기거나 받은 번호를 저장하지 못하면 `markFailed`가 된다. 다음 시작이 새 실행을 만들어, ai에서는 두 적재가 함께 돌고 앞의 결과는 아무도 가져가지 않는다.

| 후보 | 장점 | 단점 |
|---|---|---|
| **(a) 접수 불명은 QUEUED로 두고 결과 확인 때 다시 보냄 + ai/server 멱등(선택)** | 멈춤·응답 유실·저장 실패를 한 방법으로 복구. 두 번 보내도 한 번만 돈다 | ai/server에 멱등 처리 추가 |
| (b) 오래된 QUEUED를 실패로 정리 | 단순 | ai가 이미 접수했으면 (a)의 두 번째 문제가 그대로 |
| (c) 보내기 전에 "보내는 중"을 따로 기록 | 멈춘 지점을 더 잘 앎 | 접수 여부는 여전히 모름. 결국 (a)가 필요 |

- 실패로 확정하는 것은 **ai가 응답하며 거절했을 때만**이다(`AiCallRejectedException`: `4xx`/`5xx`, 가짜 ai). 응답을 못 받았거나(타임아웃·연결 실패·형식 오류), 받은 번호를 저장하지 못했으면 QUEUED로 둔다.
- `pollUnfinished`가 먼저 접수 번호 없는 `DATA_SYNC` 작업(QUEUED, `externalJobId` 없음)을 같은 `dataSyncRunId`로 다시 보낸다. 나이 조건은 두지 않았다: 처음 보내는 중인 요청과 겹쳐도 ai가 같은 작업을 돌려주므로 안전하다. 겹치면 뒤쪽 `markStarted`가 상태 전이 오류로 실패하고 로그만 남는다.
- ai/server: `data-sync` 시작은 `dataSyncRunId`를 멱등 키로 쓴다. `job_id = uuid5(이름공간, "data-sync:<dataSyncRunId>")`, `INSERT OR IGNORE`로 만들고, 이미 있으면 새로 만들지 않고 그 `jobId`를 돌려준다(두 번째 요청 내용은 쓰지 않음). 같은 순간 두 요청이 와도 기본 키 때문에 하나만 만든다.
- ai/server가 재시작돼 작업이 `FAILED`가 됐으면, 다시 보내도 같은 실패 작업을 받고 결과 확인이 실패로 끝낸다(무한 대기 없음).
- 버린 것: 자료 준비·분석·예측에는 넣지 않았다. 그쪽은 사용자가 결과를 보고 다시 요청하는 흐름이고, 멱등 키를 무엇으로 할지가 열려 있다(`ai-contract.md` 2.8). → #64에서 분석·질문 생성에도 같은 기준을 넣었다(실행 번호 멱등 키, 상태 조회 때 다시 보냄, `job.md` 4.2). 자료 준비는 지금처럼 실패로 끝내되 job-shell에 `documentVersionId` 키를 붙였다.
- 한계: backend DB를 초기화하면(로컬) 실행 번호가 다시 1부터라 ai/server의 예전 작업과 겹친다. 로컬에서 backend DB를 지울 때는 ai/server DB(`DB_PATH`)도 함께 지운다. 운영 DB는 초기화하지 않는다.

### S13. ai/server에서 적재는 한 번에 하나 (PR #141 리뷰)

- 실행끼리 같은 원본 폴더(`<DATASYNC_DATA_DIR>/raw`)를 쓰고, 수집기는 같은 공시를 같은 임시 이름(`.part`)으로 받은 뒤 이름을 바꾼다. 두 실행이 겹치면 뒤쪽이 이름을 바꿀 파일을 못 찾아 수집 실패로 끝난다.
- backend가 한 번에 한 건만 시작하지만(S5), 응답 유실 등으로 앞 실행이 ai에 남은 채 다음 실행이 생길 수 있다. 그래서 ai/server에서도 막는다.
- 선택: 파이프라인 안의 프로세스 내 잠금(`threading.Lock`)으로 수집부터 새 판 파일까지 감싼다. ai/server는 한 프로세스로 돌고 작업은 그 안의 스레드에서 실행된다. 적재기 두 개가 메모리(임베딩 모델)를 함께 쓰는 일도 막는다.
- 기다리는 실행은 작업 자리 하나를 차지한다(S7과 같은 한계). 여러 프로세스나 여러 서버가 같은 폴더를 쓰게 되면 파일 잠금으로 바꿔야 한다.

### S14. 이력 응답은 작업과 판을 같은 스냅샷에서 읽는다 (PR #141 리뷰)

- 작업 상태(`Job`)와 판(`DataVersion`)을 두 번에 나눠 읽는다. PostgreSQL 기본(READ COMMITTED)에서는 문장마다 새 스냅샷이라, 그 사이 결과 확인이 성공과 새 판을 커밋하면 "RUNNING인데 판이 켜진" 응답이 나올 수 있다.
- 선택: `recentRuns`, `describe`를 `REPEATABLE READ` 읽기 전용 트랜잭션으로. 한 쿼리로 합치는 안은 다른 도메인(`job`)의 저장소를 직접 쓰게 돼 버렸다.

### S15. 운영의 판은 S3에 두고, 다 올라간 뒤에만 성공으로 본다 (#215)

- 읽는 쪽 retrieval은 판을 S3에서 받아 연다(`services/retrieval/stores.py`). 그래서 job-shell이 적재를 마치면 새 판을 S3 `duckdb/finance-<실행번호>.duckdb`에 올리고, 결과의 `duckdbPath`를 **S3 키**로 돌려준다. research는 이 값을 그대로 `DataVersion.filePath`에 남긴다(코드 변경 없음).
- **올리기가 끝난 뒤에만 성공**이다. 올리다 실패하면 "재무 데이터 판을 저장하지 못했습니다."로 작업이 실패하고 이전 판이 계속 쓰인다(없는 판이 켜지지 않게). 원인을 볼 수 있게 파드 안 판 파일은 하루 남긴다(S19).
- 성공하면 파드 안 판 파일은 지운다. S3가 원본이고, 판이 쌓여 작업 볼륨(PVC)이 차는 걸 막는다. 공시 원본(`raw/`)은 다음 적재 때 다시 받지 않도록 남긴다. 파드 안 파일을 지우지 못해도(권한·파일 시스템 오류) 판은 이미 S3에 있으므로 작업은 성공으로 끝내고 경고 로그만 남긴다(PR #222 리뷰).
- 같은 실행 번호로 다시 돌면 같은 키에 다시 올린다(S12 멱등과 맞음).
- 교체는 파일을 덮어쓰는 게 아니라 새 키에 올린 뒤 활성 판 표시를 옮기는 방식이다(S4). 진행 중인 분석은 시작할 때 받은 판 키를 계속 읽는다.
- `S3_BUCKET`이 없으면(로컬) 지금처럼 파드 안 파일 경로를 돌려준다.
- 버린 안: 파드 안 파일만 두고 retrieval이 공유 볼륨으로 읽기(gp3 볼륨은 한 파드만 붙음), 같은 키에 덮어쓰기(읽는 중인 판이 바뀜).
- 자격증명은 서비스 계정 `s3-access`(IRSA). `duckdb/` 경로 쓰기 권한은 인프라에 확인을 요청했다.

### S16. 작업 폴더가 있으면 모드와 상관없이 실제로 적재한다 (#215)

| 후보 | 판단 |
|---|---|
| **(a) `DATASYNC_DATA_DIR`이 있으면 `PIPELINE_MODE`와 상관없이 적재는 실제 (선택)** | 설정 하나로 끝난다. 가짜 적재는 원래 의미가 없고(S8), 작업 폴더를 준 것 자체가 실제로 적재하겠다는 뜻이다. 운영은 자료 준비를 가짜로 둔 채(ai 함수가 붙기 전) 적재만 실제로 돌린다 |
| (b) 실제로 돌릴 작업 목록(`REAL_JOB_TYPES`) | 명시적이지만 설정이 늘고, 자료 준비가 붙을 때 또 바꿔야 한다 |
| (c) 실제 모드에서 등록 안 된 작업은 가짜로 | 운영에서 가짜 결과가 진짜처럼 저장될 수 있다(S9에서 일부러 막음) |

- 구현: `registry.attach_data_sync`가 두 모드 모두에서 작업 폴더가 있으면 실제 적재를 붙인다.

## 5. 관리자 API

| API | 응답 |
|---|---|
| `POST /api/v1/data-sync-runs` | 새로 시작 `202`, 이미 진행 중 `200`(그 실행). 대상 회사가 없으면 `400 C001` |
| `GET /api/v1/data-sync-runs` | 최근 실행 20건: `{ id, source, requestedBy, createdAt, jobId, status, startedAt, finishedAt, errorMessage, dataVersionId, active, warnings }` |

두 API 모두 `ADMIN`만(아니면 `403 A004`). 진행은 `GET /api/v1/jobs/{jobId}`로도 본다.

## 6. 확인

- `DataSyncServiceTest`(PostgreSQL, 실제 커밋, 12개): 시작(대상 회사·5년 기간을 ai에 보냄, 작업 RUNNING), 진행 중이면 같은 실행, ai 거절 사유와 다음 시작, 응답을 못 받으면 QUEUED로 두고 새 실행을 막은 뒤 다음 확인 때 같은 실행으로 다시 보냄, 예상하지 못한 오류도 다시 보냄, 커밋 뒤 요청 전에 멈춘 실행도 다음 확인 때 보냄, 대상 회사 없음, 성공 시 새 판 켜고 이전 판 끔(활성 하나), 결과에 파일 위치 없음 → 완료 안 함, ai 실패 → 판 유지, **동시 시작 → 실행 하나**, 이력
- `DataSyncControllerTest`(실제 보안 설정): 관리자 `202`/`200`, `USER` `403 A004`, 토큰 없음 `401`, 이력
- `DataSyncSchedulerTest`: 예외를 올리지 않음, cron 설정 이름·서울 시간·기본 꺼짐
- ai/server `test_datasync.py`·`test_registry.py`(가짜 수집기·적재기): 회사마다 수집 → 택소노미 → 적재 순서, 판마다 다른 파일, API 키 없음(`SystemExit`)·수집·적재 실패 문구, 받은 것이 없으면 적재 안 함, 요청 검증(`start` > `end`, 빈 회사 목록 `422`), 같은 실행 번호는 같은 작업(한 번만 실행), 두 실행이 원본 폴더를 겹쳐 쓰지 않음(잠금을 빼면 실패하는 것 확인), 실제 모드 등록, 가짜 모드는 적재를 하지 않음
- `PythonAiClientHttpTest`: 응답이 온 거절은 `AiCallRejectedException`, 형식 오류는 거절이 아님
- 로컬 끝까지: PostgreSQL + backend(`AI_SERVICE_MODE=http`) + ai/server(`PIPELINE_MODE=real`, `DATASYNC_DATA_DIR`) → `USER` 시작 `403`, `ADMIN` 시작 `202`, 다시 `200`(같은 실행), 약 3초 뒤 결과 확인 스케줄러가 ai의 실패("DART API 키가 설정되지 않았습니다.")를 받아 이력에 `FAILED`. 실제 DART 호출은 하지 않았다(키 없이, 저장소 `.env`를 읽지 않게 pipelines 복사본으로 실행)

## 7. 알려진 한계와 남은 일

| 문제 | 영향 | 비고 |
|---|---|---|
| ~~ai/server 이미지에 수집·적재 의존성이 없다~~ | — | #207에서 ingestion-worker 베이스 이미지로 해결 |
| 적재기는 임베딩 모델(`PARSER_EMBED_MODEL`)이 꼭 필요하다 | 모델이 없으면 적재가 실패한다 | 모델 선택·메모리는 ai 담당과 |
| ~~DuckDB 파일 위치가 ai/server 작업 폴더다~~ | — | #215에서 S3로(S15). `duckdb/` 쓰기 권한은 인프라 확인 대기 |
| ~~대상 회사 고유번호가 설정에 없다~~ | — | 배포 매니페스트(`research.yaml`)에 SKT·SKB·KT·LGU+ 4곳이 들어감 |
| 적재가 오래 걸리면 ai/server 작업 자리 하나를 차지한다 | 그동안 업로드 파싱이 기다릴 수 있다 | 새벽에 돌아 겹치는 일이 드물다. 문제가 되면 전용 자리 |
| 지난 판을 지우지 않는다 | 판마다 S3에 쌓인다 | 보관 기간은 문서 보관 정책과 함께(루트 `AGENTS.md` 7장 미정) |
| `V14`는 두 테이블이 비어 있다고 본다(`job_id`, `file_path`를 기본값 없이 `NOT NULL`로 추가) | 행이 있으면 마이그레이션이 실패한다 | #135 전에는 이 테이블에 쓰는 코드가 없어(빈 `datasync` 패키지, 배치 없음) 모든 환경에서 비어 있다. 손으로 넣은 행이 있으면 먼저 지운다 |
| 애널리스트 리포트 수집은 배치에 없다 | 공시 원문·IR은 #281 통합 배치로 연결했지만 리포트 수집은 별도다 | 공용 문서 등록·근거 연결은 #288 |

## 8. 통합 수집·적재 연결 (#281)

### S17. AI 통합 함수는 job-shell이 호출하고 문서 경고는 재무 판과 따로 보여 준다

- **문제**: 배치가 옛 `collectors.dart_xbrl`·`loaders.xbrl`만 호출해 #283의 잠정실적·IR·공시 원문 적재가 실행되지 않았다. 문서 적재가 일부 실패했는지도 관리자 이력에 남지 않았다.
- **결정**: `_default_collect`는 `collectors.sync.collect`, `_default_load`는 `loaders.sync.load(out, zips, taxonomy_dir, corp_codes)`로 연결한다. 요청의 회사 목록을 적재 함수에도 넘긴다. DuckDB는 받아 둔 원본 전체로 새 판을 만들며 기존 판을 덮어쓰지 않는다.
- **문서 경고**: 결과의 `failedSteps`·`rawOnly`·`parsePending`을 전달한다. 단계 전체 오류뿐 아니라 `failed_docs`가 있는 단계도 `failedSteps`에 포함한다. 경고에 문서별 예외 원문·경로를 노출하지 않는다.
- **판과 경고의 관계**: 문서에 문제가 있어도 유효한 DuckDB의 S3 업로드·활성화는 진행하고, 작업 상태는 `SUCCEEDED`일 수 있다. `DataSyncRun.warnings`(JSONB, V22)에 경고를 한 번 저장하며 판 전환과 같은 트랜잭션이다. 관리자 이력 API의 `warnings`로 조회한다(화면 표시 구현은 frontend 담당).
- **호환**: 기존 실행의 `warnings`는 null로 남긴다. 아직 진행 중인 실행도 null이다. 새 코드가 이전 worker의 결과를 받으면 없는 경고 키는 `failedSteps: []`, `rawOnly: 0`, `parsePending: 0`으로 저장한다. 잘못된 단계명·음수·소수 등 계약 위반은 정상 완료로 확정하지 않는다.
- **보충: 뉴스·시세도 경고 단계로 둔다 (#506, 2026-12-07).** 판에 뉴스·시세(#322)가 들어가면서 두 단계의 판 적재가 예외로 끝나도 적재기는 `stats["news"]`·`stats["market"]`에 `{"error": 예외 이름}`만 남겨, 관리자 이력에 보이지 않았다. 경고 단계에 `news`·`market`을 더했다.
  - job-shell은 두 단계에 `error`가 있으면 `failedSteps`에 직접 넣는다(`failed_docs`로 문서 단계를 표시하는 것과 같은 방식). 적재기가 `failedSteps`에 넣어도(#484) 받는다. 예외 이름은 경고에 싣지 않는다.
  - 뉴스·시세가 실패해도 재무 판은 지금처럼 켠다. 판 유지 조건(S20)에는 넣지 않는다. 공시·IR과 달리 분석 근거의 허용 문서 목록에 들어가지 않아, 한 번 빠져도 근거가 한꺼번에 사라지지 않기 때문이다.
  - 이 변경 전에는 모르는 단계명이라 계약 위반으로 적재가 실패했다. 그래서 #484(적재기가 `failedSteps`에 넣는 변경)보다 먼저 배포해야 한다.

### S18. 같은 배치의 공용 문서를 판에 묶는다 (#288)

- **문제**: 적재기가 `embed`와 `documentList`를 돌려주는데 job-shell이 버려, 적재된 공시·IR이 PostgreSQL에 없었다. 그래서 허용 문서 필터를 통과하지 못해 분석 근거로 쓰이지 않았다.
- **결정**: job-shell은 두 값을 결과에 싣는다(원본 위치는 `raw/`, 문서 JSON 위치는 `documents/` 기준 상대 경로만, 절대 경로·상위 폴더는 비운다). research는 판 전환과 같은 트랜잭션에서 `ready=true` 문서를 등록하고 새 판의 `DataVersionDocument`로 묶으며, 모델을 `DataVersion.embed`에 남긴다.
- **판과 문서의 관계**: 판 하나 : 문서 버전 여러 개. 같은 내용 버전은 여러 판이 공유한다. 종료일(`validTo`)은 판마다 둔다. 등록 규칙과 결정 이유는 `document.md` 8장(P1~P8).
- **경고**: 준비되지 않은 문서는 `warnings.notReadyDocuments`에 문서 키·내용 버전·종류·사유 코드로 남긴다(S17과 같이 사유 원문·경로 없음). 이전 이력은 빈 목록으로 읽는다.
- **추적 기록**: 받은 목록 전체(준비·실패, 원본·문서 JSON 상대 위치)는 `data_sync_run.documents`(JSONB)에 한 번 남긴다. 관리자 API에는 싣지 않는다(`document.md` P9).
- **계약 위반**: job-shell은 목록 모양이 다르거나 준비된 문서가 있는데 모델이 없으면 판을 올리지 않는다(`LOAD_FAILED`). research도 같은 경우와 키·회사·종류·날짜가 다르면 완료하지 않는다. 이전 worker 결과처럼 목록이 없으면 빈 목록으로 받는다.
- **확인한 근거**: `test_datasync.py`(목록·모델·상대 위치 전달과 절대 경로 제외, 목록 없는 결과, 계약 위반 시 업로드 안 함), `DataSyncServiceTest`(등록·판 묶음·재사용·다음 버전·실패 목록·추적 기록·되돌림).

### S19. 실패한 실행이 남긴 판 파일은 하루 뒤 다음 적재가 지운다 (#339)

- **문제**: 적재가 실패하거나 파드가 멈추면 `<DATASYNC_DATA_DIR>/duckdb/finance-<실행번호>.duckdb`(약 250MB)가 남고, 다음 적재가 성공해도 지워지지 않았다. 몇 번 쌓이면 작업 볼륨(3Gi)이 차 이후 적재가 모두 실패한다.
- **결정**: S3를 쓰는 환경에서 적재를 시작할 때, 실행 번호 이름의 판 파일·임시 파일 중 하루 넘게 바뀌지 않은 것을 지운다. 지우지 못하면 경고만 남기고 적재는 계속한다. S3를 쓰지 않으면(로컬) 그 파일이 실제 판이므로 지우지 않는다.

| 후보 | 판단 |
|---|---|
| **(a) 다음 적재가 시작할 때 하루 지난 것만** (선택) | 파드가 멈춰 정리 코드를 못 돈 경우도 잡는다. 사람이 따로 돌리는 적재가 쓰는 중인 파일을 지우지 않는다 |
| (b) 실패하는 순간 바로 지움 | 파드가 멈추면 남는다. 실패 원인을 볼 파일이 사라진다 |
| (c) 시작할 때 모두 지움 | 따로 돌리는 적재의 파일을 지워 그 적재를 망칠 수 있다 |

### S20. 공시·IR 적재가 모두 실패하면 지금 판을 유지한다 (#339, 2026-12-03 AI팀과 합의)

- **문제**: 재무 수치는 성공하고 공시·IR이 전부 실패해도 새 판으로 바뀌었다. 새 판의 문서 목록이 비어, 다음 적재가 성공할 때까지 분석 근거에서 공시·IR이 모두 빠졌다.
- **결정**: 새로 적재한 공시(`DART`)·IR이 하나도 없고 지금 판에는 있으면 판을 바꾸지 않는다. 다음 적재에서 다시 시도한다. 일부만 실패하면 지금처럼 새 판으로 바꾼다(S17). 지금 판에도 공시·IR이 없으면 잃을 것이 없어 새 판을 켠다.
- 잠정실적 글(`PRELIM`)은 세지 않는다. 공시·IR이 모두 실패해도 잠정실적 글만 성공할 수 있다.
- **관리자 이력**: 작업은 `SUCCEEDED`이고 `dataVersionId`가 `null`이다. `warnings.versionKept`가 `true`다. 실패한 단계와 문서는 `failedSteps`, `notReadyDocuments`에 남는다.
- **대가**: 재무 수치도 다음 성공까지 이전 값이다. 이때 만든 DuckDB 파일은 S3에 남지만 쓰지 않는다.

| 후보 | 판단 |
|---|---|
| **(a) 지금 판 유지** (선택) | 재무 수치·공시·IR이 늘 같은 배치에서 나온다 |
| (b) 지금처럼 새 판으로 바꿈 | 재무 수치는 최신이지만 공시·IR 근거가 한꺼번에 사라진다 |
| (c) 새 판에 이전 문서 목록을 옮김 | 이전 문서의 원문 표가 새 DuckDB에 없어 표 조회가 깨진다 |

### S21. 적재 단계별 시간을 로그와 결과에 남긴다 (#487, #488 첫 항목, 2026-12-07 AI팀과 합의)

- **문제**: 새 자료가 없는 날에도 적재가 1시간 30분~2시간 걸리는데, 로그에 단계별 시간이 없어 어디가 오래 걸리는지 몰랐다. 바뀌지 않은 단계 건너뛰기(#488, ai)를 어느 단계부터 붙일지 정하려면 먼저 재야 한다.
- **결정**: job-shell(`datasync.py`)과 적재기(`loaders/sync.py`)가 단계마다 시작·종료 시각과 걸린 시간을 남긴다. 적재기는 단계 호출을 시간 재는 블록으로 감싸기만 하고 적재 로직·예외 처리는 바꾸지 않는다(ai 담당 동의 조건).
- **항목 모양**: `{ step, startedAt, finishedAt, seconds, ok, skipped }`. 시각은 UTC ISO-8601(초 단위). 실패한 단계도 시간은 남는다.
  - `ok`는 **예외가 그 단계 밖으로 나오지 않았다**는 뜻이다. 적재기 안에서 예외를 잡아 `stats[단계]["error"]`로 남기는 단계(`documents`·`documents_again`의 IR·공시 원문 등)는 실패해도 `ok: true`다. 실패 여부는 `failedSteps`와 각 단계의 `error`로 본다.
  - `skipped`는 바뀌지 않아 건너뛴 단계인지다(#488에서 적재기가 채움). 적재기가 주지 않으면 `false`이고, job-shell 단계는 늘 `false`다. 미리 칸을 둬서 건너뛰기를 붙일 때 job-shell을 다시 고치지 않아도 된다.
  - `financials`(재무 판 만들기)가 예외로 끝나면 적재기가 중단돼 결과에 `timings`가 없다. 이때는 적재기의 단계 로그와 job-shell의 `load` 단계(`ok: false`)로 본다.
- **단계 이름**

| 위치 | 단계 |
|---|---|
| job-shell | `collect`(회사별 수집 전체), `taxonomy`, `load`(적재기 전체), `upload`(S3, 운영만) |
| 적재기(`load.` 접두어로 붙음) | `financials`(재무 판), `prelim`, `market`, `news`, `documents`(IR·정기공시 문서), `repair`(대체 루프), `prelim_again`·`documents_again`(대체 루프가 처리한 날 다시 도는 것), `doc_tables`, `prelim_documents`. 문서 적재를 건너뛰는 설정이면 `statements` |

- **남는 곳**: 단계마다 로그 한 줄(`적재 단계 시간: step=… seconds=… ok=…`), 성공하면 요약 한 줄(`적재 단계 시간 요약: job_id=… collect=…s, load=…s, …`)과 작업 결과의 `timings`. 실패한 작업은 결과가 없으므로 단계 로그로 본다.
- **모양이 틀린 적재기 시간**: 진단용이라 판 적재를 실패시키지 않고 버린다(경고 로그).
- **research**: 지금은 결과의 `timings`를 저장하지 않는다(관리자 이력 API에 싣지 않음). 측정은 ingestion-worker 로그로 한다. 추세를 계속 봐야 하면 실행 이력에 저장하는 것을 다시 정한다.

| 후보 | 판단 |
|---|---|
| **(a) 로그와 작업 결과에만 남김** (선택) | 계약·DB 변경 없이 바로 잴 수 있다 |
| (b) research 실행 이력에 저장하고 관리자 이력 API에 싣기 | 추세를 볼 수 있지만 응답 모양·DB가 바뀐다. 원인을 찾은 뒤에도 필요하면 한다 |

### 운영 반영과 전체 적재 결과 인계

- `CHROMA_URL`·모델 다운로드·S3 권한·실행 자원은 인프라 확인이 필요하다. 이 이슈의 backend 코드에서 `infra/` 매니페스트는 바꾸지 않는다.
- 배포는 research에서 V22를 적용하고 경고 저장·조회가 가능한 상태를 먼저 만든 뒤 새 ingestion-worker를 연결한다. 이전 worker 결과의 경고 키가 없어도 research는 처리할 수 있다.
- `<DATASYNC_DATA_DIR>/raw`(원본·재시도 기록)와 `documents`(파싱·VLM 결과)를 보존해야 다음 실행이 재사용할 수 있다. `/work`가 `emptyDir`인 현재 구성은 파드 재생성 때 사라지므로 PVC 또는 S3 보관·복원 방식을 인프라와 정한다.
- 별도 환경에서 만든 DuckDB를 S3에 복사하는 것만으로 research의 `DataVersion`이 등록되지는 않는다. 오늘 전체 적재의 실행 방식과 DuckDB 위치, ChromaDB 대상, `raw`·`documents` 위치를 확인한 뒤 정상 배치로 이어받는 방법을 정한다. 외부 결과 자동 반입 기능은 이번 연결 코드에 포함하지 않는다.
- 운영 확인은 관리자 수동 실행으로 수집 → DuckDB·문서 적재 → S3 업로드 → 활성 판 전환 → 경고 조회까지 한다. 재처리 비용과 실패 경로는 소량 자료로 먼저 확인한다. 클러스터 확인 전에는 배포 완료로 간주하지 않는다.

### 확인 방법

- `libs/job-shell/tests/test_datasync.py`: 기본 연결이 실제로 통합 함수 경로를 사용하는지, 회사 목록 전달, 부분 문서 실패 후 S3 업로드·경고 반환, 잘못된 경고 형식의 업로드 차단, 작업 상태 API에서 결과 유지.
- `DataSyncServiceTest`: 문서 경고와 함께 재무 판 활성화, 이력에서 경고 조회, 이전 worker 결과 호환, 잘못된 결과가 기존 활성 판을 유지하는지 확인.
- `DataSyncControllerTest`: 관리자 이력 API가 `warnings`를 응답하는지 확인.
