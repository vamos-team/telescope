# 업로드 자료 준비 (#786)

사용자가 캔버스에 올린 파일 한 건을 읽어 문서 카드 데이터를 만드는 자료 준비 함수다. #134가 AI 서버 분리(#200) 뒤 구조가 바뀌어 닫힌 뒤, 남은 일을 이 이슈에서 구현했다.

- 코드: `services/ingestion-worker/preparation/pipeline.py`
- 등록: `PIPELINE_ENTRYPOINT=preparation:register` (`JobType.DOCUMENT_PREPARATION`만 붙인다)
- 반환 모양: `docs/backend/ai-contract.md` 2.15
- 앞뒤 처리(job-shell): 원본을 로컬 경로(`file_path`)로 준비하고, 결과를 확인해 `prepared/{documentVersionId}.json`에 저장한다(`libs/job-shell/job_shell/jobs/files.py`, `prepared.py`)

## 1. 흐름

1. `parsers.parse(file_path)`로 제목·문단·표 셀을 읽는다. VLM 처리기는 붙이지 않는다(그림·글자 없는 쪽은 건너뛴다).
2. 읽지 못하면 `PipelineError("파일 내용을 읽지 못했습니다.")`, 읽을 내용이 없으면 `PipelineError("파일에서 읽을 내용을 찾지 못했습니다.")`. 로그에는 예외 종류만 남기고 원문·경로는 남기지 않는다.
3. 요약: 파서 결과를 마크다운으로 바꿔 요약기에 넣는다. 마크다운 머리의 파일 이름은 job-shell이 붙인 임시 이름(`source.csv` 등)이라, 요청의 문서 제목으로 바꾼다.
4. 수치: 표 셀에서 고른다(3장).
5. 반환: `{ summary, summaryVersion, figures, tags: [] }`

## 2. 요약

| # | 정할 것 | 후보 | 선택과 이유 | 버린 대안 |
|---|---|---|---|---|
| U1 | 요약 방식 | (a) LLM 요약 (b) 제목·첫 문단 앞부분 발췌 | **(a)** — 업로드 원문의 외부 LLM 전송이 #290에서 허용돼, #134가 "1단계는 LLM 없이"로 나눈 근거가 없어졌다. 공시 요약기(`loaders/summaries.py`의 `Summarizer`·`write`)를 그대로 써서, 원문에 없는 숫자가 든 문장을 코드가 빼는 검증까지 같이 얻는다 | (b): 요약이 아니라 "AI 요약" 표시도 붙일 수 없고, 예산서처럼 표가 대부분인 파일은 앞부분이 비어 있다 |
| U2 | 요약 지시 | 공시 지시 재사용 / 업로드 전용 지시 | **업로드 전용** — 공시 지시는 "정기공시 원문 일부"를 전제한다. 업로드 지시는 자료의 목적·주요 항목과 금액·대상 기간·변화와 위험을 담게 하고, 숫자·지시문 규칙은 공시와 같다. `write()`에 지시 인자(`instruction`)를 더하고 기본값은 공시 지시라 적재 쪽 동작은 그대로다 | 공시 지시 재사용: 사업보고서용 항목(사업 구성 등)을 업로드 자료에서 찾게 된다 |
| U3 | 요약 버전 | — | **`upload-summary-1:모델`** — 공시(`dart-summary-1:모델`)와 같은 모양이다. 화면은 이 값이 있으면 AI 요약으로 표시한다(#782·#783). 지시를 바꾸면 버전 숫자를 올린다 | — |
| U4 | 요약이 안 될 때 | (a) 작업 실패 (b) 요약만 비우고 성공 | **(b)** — API 키가 없거나, 호출이 실패하거나, 검증을 통과한 문장이 없으면 `summary`·`summaryVersion`을 `null`로 두고 수치는 그대로 낸다. 카드와 분석 근거는 수치만으로도 쓸 수 있다 | (a): 외부 LLM 장애 하나로 업로드 전체가 실패한다 |

## 3. 수치

| # | 정할 것 | 후보 | 선택과 이유 | 버린 대안 |
|---|---|---|---|---|
| F1 | 고르는 기준 | (a) 값·단위·기간이 다 있는 셀, 합계 행 먼저, 문서 순서로 최대 20개 (b) 수치 없이 빈 목록 | **(a)** — 값은 파서가 읽은 그대로라 LLM이 숫자를 만들지 않는다(루트 `AGENTS.md` 4장). 합계 행이 자료의 핵심 숫자인 경우가 많아 먼저 둔다. 20개는 카드 표와 분석 근거(`[doc:ID#f번호]`)에 쓰기에 충분하고 카드가 넘치지 않는 수다 | (b): 분석 에이전트가 업로드 문서의 수치를 근거로 쓰지 못한다 |
| F2 | 통과 조건 | — | 분석 에이전트의 `DocFigure` 검사와 같다: 이름·단위가 비지 않고, 값은 유한한 숫자(참/거짓 제외), 기간은 `2026` 또는 `2026Q1`. 파서의 회계연도(`2026FY`)는 연도로 읽고, 반기(`2026H1`)·상대 기간(`당기`)은 뺀다. 같은 항목·기간·값·단위는 한 번만 넣는다 | — |
| F3 | 이름 | — | 셀의 행 이름(`row_label`), 없으면 행 경로를 ` > `로 이은 것 | — |
| F4 | 단위 | 원문 단위 / 원 환산(`value_base`) | **원문 단위** — 카드에서 원문과 바로 대조할 수 있다. 환산이 필요하면 코드가 한다(LLM에 맡기지 않는다) | 원 환산: 원문 표기와 숫자가 달라 보인다 |

알려진 한계: 머리글에 단위가 없고 행 이름에만 단위가 있는 표에서는 합계 행처럼 단위를 못 읽은 행이 빠진다(예: `설비투자(억원)`은 나오고 `합계`는 빠진다).

## 4. 태그

`tags`는 빈 목록이다. 주제 태그는 `agent-analysis.md` P8에서 보류 중이다. 계정 태그(retrieval 지표 ID, `canvas-cards.md` D29)를 넣으려면 retrieval의 지표 목록(`stores/duckdb/metrics.py` `METRICS`)을 ingestion-worker에 복제해야 해서, P8이 정해질 때 함께 정한다.

## 5. 운영 반영

- job-shell의 `summaryVersion` 확인·저장은 #785다. 값이 사라지지 않게 job-shell(#785) → research → ingestion-worker(#786) 순서로 배포한다.
- ingestion-worker 매니페스트(`infra/k8s/ingestion-worker.yaml`)는 아직 `PIPELINE_MODE=fake`다. `PIPELINE_MODE=real`과 `PIPELINE_ENTRYPOINT=preparation:register`를 넣어야 한다(infra). 파일 저장소 설정은 `s3-config`에서 받는다.
- CI의 ingestion-worker 테스트는 폴더를 이름으로 지정해 돌린다(`.github/workflows/ci.yml`). `preparation/tests`를 목록에 더해야 CI에서 돈다.
