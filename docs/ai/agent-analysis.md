# 검토(`ANALYSIS`) 에이전트 설계

> 이슈 #293. 검토 에이전트의 LangGraph 그래프와, 실행 중인 에이전트가 읽는 지침 md의 구성을 정한다.
> 이 문서는 [agent-pipeline.md](agent-pipeline.md)의 검토 부분(1.2, 2장)을 대체한다. 질문 예측은 [agent-prediction.md](agent-prediction.md)를 따른다.
>
> 표시: **[결정]** 이슈 담당자가 정함, **[제안]** 문서 작성 때 정한 것(검토 중 바꿀 수 있음), **[고정]** 다른 영역의 계약이나 루트 규칙으로 이미 정해짐, **[미정]** 정하지 않음.

## 1. 목적

검토 에이전트는 예산 검토 캔버스를 받아, 캔버스 안의 주장이 근거로 뒷받침되는지 점검한다.

- 사용자는 캔버스에 공시 표, IR·뉴스·사내 자료 카드, 메모, 연결을 모은다. 하단의 분석하기를 누르면 research가 검토 작업을 시작한다.
- 에이전트는 주장마다 근거를 찾고, 근거가 충분한지 판정한다. 근거가 부족하면 다른 검색어로 다시 찾는다.
- 결과는 분석 화면의 총평, 주장별 검토, 지적, 메모 분류, AI 인사이트가 된다.
- 결과는 질문 예측(`PREDICTION`)의 입력이기도 하다. research는 "충분" 판정을 받은 주장과 그 근거만 골라 질문 예측에 넘긴다(`docs/backend/ai-contract.md` 2.14). 그래서 검토의 근거 품질이 질문 품질을 정한다.

## 2. 목표와 범위

### 2.1 목표

1. 캔버스의 메모와 문서 카드에서 주장을 뽑는다.
2. 주장마다 허용 문서와 공시 수치 안에서 근거를 찾고, "충분 · 보통 · 부족"으로 판정한다.
3. 근거가 부족한 주장은 주장마다 최대 3번 다시 찾는다.
4. 계약 모양(`docs/ai/api-spec.md` 2.4)의 결과를 job-shell에 돌려준다.

### 2.2 하지 않는 것

- 질문 예측과 예측모델(Jupeter) 호출. Jupeter는 "애널리스트가 무엇을 다룰지"를 예측하도록 학습한 모델이다. 주장이 근거로 뒷받침되는지 판정하는 용도가 아니다.
- 결과 모양(계약) 변경. research 저장과 화면이 지금 모양으로 개발되어 있다.
- 둘러보기 프리셋(visualization.md 4장) 밖 대시보드 카드 근거. 건너뛰고 `meta.skippedCards`에 남긴다(6장 ①, #454).
- retrieval 조회 로직 구현. 이 문서는 에이전트가 retrieval에 무엇을 요구하는지만 적는다(8장).

### 2.3 실패로 보는 것

아래 중 하나라도 일어나면 결과가 계약 모양이어도 실패로 본다.

- 결과의 숫자가 LLM이 만든 값이다. 숫자는 코드가 계산한다(루트 `AGENTS.md` 4장).
- 기준 시점 이후 자료나 허용 문서 밖 자료가 결과나 LLM 입력에 들어간다.
- 근거가 없는 주장이 "충분"으로 나온다.
- 결과의 cite가 근거 후보에 없는 값이다(LLM이 지어낸 cite).

## 3. 고정된 제약

| # | 제약 | 출처 | 상태 |
|---|---|---|---|
| K1 | 요청 모양은 `AnalysisJobRequest`(분석 실행 번호, 기준 시점, 사용자 입력, 데이터 판, 허용 문서, 캔버스 스냅샷)다 | `libs/job-shell/job_shell/jobs/router.py`, ai-contract 2.14 | [고정] |
| K2 | 파이프라인 함수는 `(JobContext, payload) -> dict`다. 기준 시점과 허용 문서 ID는 `JobContext`에서만 읽는다. 사용자에게 보일 실패는 `PipelineError`로 낸다 | `libs/job-shell/job_shell/jobs/pipeline.py` | [고정] |
| K3 | 결과 모양은 api-spec.md 2.4(`schemaVersion`, `review`, `meta`)다 | api-spec.md 2.4, `fake_analysis.py` | [고정] |
| K4 | 기준 시점은 캔버스 분기의 마지막 날이다. 그날까지 발행된 자료만 쓴다. 걸러서 비어도 다른 자료로 채우지 않는다 | ai-contract 2.14 C2·C9, 루트 `AGENTS.md` 4장 | [고정] |
| K5 | 근거 ID(cite)는 공시 표 셀 `[{tableId}#r{행}c{열}]`, 문서 `[doc:{documentVersionId}]`, 문서 수치 `[doc:{id}#f{번호}]` 중 하나다 | api-spec.md 1.1, ai-contract 2.14 C10 | [고정] |
| K6 | 사실(`insights[].facts[]`)은 `cite`와 `publishedDate`가 필수다. 여러 근거로 계산한 사실은 발행일이 가장 늦은 근거를 `cite`로 붙인다 | ai-contract 2.14 (2026-12-01) | [고정] |
| K7 | 숫자 계산과 단위 변환은 코드가 한다. LLM 응답의 숫자를 그대로 믿지 않는다 | 루트 `AGENTS.md` 4장 | [고정] |
| K8 | research는 저장할 때 cite 범위(C10)와 발행일(C9)을 다시 확인하고, 통과하지 못한 근거를 뺀다 | ai-contract 2.14 C6·C9·C10 | [고정] |
| K9 | agent는 DuckDB와 ChromaDB를 직접 열지 않는다. retrieval을 거친다 | 루트 `AGENTS.md` 3장 | [고정] |

## 4. 방법 선택

| 방법 | 내용 | 장점 | 단점 |
|---|---|---|---|
| **A. LangGraph 그래프** | 단계를 노드로, "부족하면 검색으로 돌아가기"를 조건 연결로 만든다 | 되돌아가는 흐름이 그래프로 보인다. 단계별 상태를 추적하기 쉽다 | 새 의존성이다. 질문 예측(일반 파이썬)과 방식이 다르다 |
| B. 일반 파이썬 | 질문 예측(`prediction/pipeline.py`)처럼 함수를 차례로 부른다. 다시 찾기는 반복문이다 | 서비스 안의 방식이 하나다. 테스트가 쉽다 | 흐름이 복잡해지면 코드가 길어진다 |
| C. 도구 호출 에이전트 | LLM에 검색 도구를 주고 검색 횟수를 제한한다 | LLM이 검색어를 가장 유연하게 고른다 | 실행마다 결과가 달라 테스트가 어렵다. 범위 강제를 도구에 모두 넣어야 한다 |

**A를 쓴다 [결정].** 다시 찾기라는 되돌아가는 흐름이 있고, 이슈 담당자가 LangGraph로 정했다.

- LangGraph 버전은 `1.2.21`로 고정했다(#314에서 확인, `services/agent/requirements.txt`). [결정]
- 질문 예측과 공통인 것(LLM 주입 방식, 글 속 숫자 검사)은 같은 코드를 쓴다(7.3). [제안]

## 5. 그래프

### 5.1 전체 모양

```mermaid
flowchart LR
  classDef io fill:#ffffff,stroke:#94a3b8,color:#334155
  classDef db fill:#fffbeb,stroke:#f59e0b,color:#b45309
  classDef code fill:#eff6ff,stroke:#3b82f6,color:#1d4ed8
  classDef llm fill:#f5f3ff,stroke:#8b5cf6,color:#6d28d9

  START([입력]):::io
  EXPAND[(① expand<br/>캔버스 펼치기<br/>retrieval → DuckDB)]:::db
  CALC[② compute<br/>숫자 계산]:::code
  CLAIM[③ extract_claims<br/>메모 분류 · 주장 뽑기]:::llm
  SEARCH[(④ search<br/>근거 검색<br/>retrieval → ChromaDB)]:::db
  JUDGE[⑤ judge<br/>주장마다 판정]:::llm
  WRITE[⑥ write<br/>총평 · 정리 글 · 인사이트 해석]:::llm
  CHECK[⑦ verify<br/>결과 확인]:::code
  END([결과 JSON]):::io

  START --> EXPAND --> CALC --> CLAIM --> SEARCH --> JUDGE
  JUDGE -- "다시 찾을 주장 있음" --> SEARCH
  JUDGE -- "다시 찾을 주장 없음" --> WRITE
  WRITE --> CHECK --> END
```

- ①·②·⑦은 코드, ③·⑤·⑥은 LLM, ①·④는 retrieval을 부른다.
- 이슈 #293 초안 그림과 다른 점: **⑥ write를 더했다 [제안].** 결과에는 총평(`overall`), 정리 글(`note`), 인사이트 해석(`insights[].ai`)이 필요하다. 이 글은 모든 판정이 끝난 뒤 한 번에 써야 판정과 어긋나지 않는다.
- 메모 분류(지시 · 근거 · 의견)는 ③이 함께 한다. 결과의 `memos[]`에 필요하다. [제안]

### 5.2 상태(State)

그래프가 노드 사이에 넘기는 값이다. 노드는 자기 칸만 채운다.

| 칸 | 채우는 노드 | 내용 |
|---|---|---|
| `ctx` | 입력 | `JobContext`(기준 시점, 허용 문서 ID). 아무 노드도 바꾸지 않는다 |
| `payload` | 입력 | 요청 본문(캔버스, 허용 문서 목록, 데이터 판, 사용자 입력) |
| `lines` | ① | 근거 줄 목록(5.3). 공시 표 셀과 문서 카드에서 만든다 |
| `memo_sentences` | ① | 메모 카드, 카드 메모, 선 메모를 문장으로 나눈 목록(`key`, `text`, `where`, `cardId`, `linkId`, `author`) |
| `skipped` | ① | 펼치지 못한 카드(`cardId`, `reason`) |
| `facts` | ② | 사실 후보(`text`, `cite`, `publishedDate`). `moves`(크게 움직인 계정) 최대 5개 |
| `code_findings` | ② | 코드가 찾은 지적(연결·별도 섞임, 사용자 수정값, 연결 없는 카드) |
| `memos` | ③ | 메모 문장별 분류 |
| `claims` | ③, ④, ⑤ | 주장 목록(5.4). 판정 상태와 다시 찾기 횟수를 함께 갖는다 |
| `texts` | ⑥ | `overall`, `note`, `insights[].ai`, LLM 지적 |
| `warnings`, `dropped_cites`, `blanked_texts` | 모든 노드 | `meta`에 들어갈 값 |

### 5.3 근거 줄

LLM 입력과 결과 확인이 함께 쓰는 기준 데이터다. LLM에는 `cite`, `label`, `value`, `unit`, `source`만 보인다. 발행일과 출처 식별자는 코드만 쓴다.

```json
{
  "cite": "[20260318000532:D320000#r5c1]",
  "cardIds": ["0d9f…"],
  "source": "공시",
  "company": "SKT",
  "tag": "da",
  "label": "감가상각비",
  "period": "2025Q4",
  "value": 590.7,
  "unit": "십억원",
  "edited": false,
  "text": null,
  "publishedDate": "2026-03-18",
  "origin": { "rceptNo": "20260318000532" }
}
```

| 칸 | 규칙 |
|---|---|
| `cardIds` | 이 근거 줄이 속한 캔버스 카드 ID 목록. 같은 표·패널·문서를 여러 카드로 올려도 cite를 중복 생성하지 않고 모든 소속 카드 ID를 모은다(#459). 검색으로만 찾은 문서 줄은 빈 목록이다 |
| `source` | `공시`, `IR`, `AR`, `뉴스`, `사내 자료` |
| `value`, `unit` | 코드가 단위를 바꾼 값(기본 십억원). 문서 문장 줄은 `null` |
| `text` | 문서 조각의 문장. 공시 셀 줄은 `null` |
| `edited` | 캔버스에서 사용자가 고친 셀이면 `true`. 근거로는 인정하지만 `ok: false`다. 같은 표 셀을 여러 카드가 올리면 카드별 수정값은 `cardEdits`에 분리 보관하고, 판정·검증·계산 단계에서 주장·대상 카드의 수정값을 적용한다(#459) |
| `publishedDate` | 공시는 접수일, 문서는 발행일. 모르면 줄을 만들지 않는다 |

### 5.4 주장 상태

```json
{
  "id": "m3.0",
  "text": "AI DC 감가상각 증가분은 하반기부터 반영된다",
  "from": "사용자 주장 · 김센터",
  "source": "사용자 주장",
  "cardId": "a12…",
  "tags": ["da", "ai_dc"],
  "company": "SKT",
  "candidates": ["[20260318000532:D320000#r5c1]", "[doc:41]"],
  "queries": ["AI DC 감가상각 증가분은 하반기부터 반영된다"],
  "retries": 0,
  "verdict": "부족",
  "need": "가동 시점과 회수 기간을 보여 줄 IR 자료가 필요합니다",
  "evidence": [ { "cite": "[doc:41]", "fit": "…", "ok": true } ],
  "nextQuery": "AI 데이터센터 가동 시점 감가상각 개시"
}
```

- `candidates`: 이 주장의 근거 후보 cite 목록. ④가 검색할 때마다 더한다(중복 제거).
- `queries`: 이미 쓴 검색어. 같은 검색어를 다시 쓰지 않는다.
- `retries`: 다시 찾은 횟수. 첫 검색은 세지 않는다.

### 5.5 다시 찾기 규칙

⑤ 뒤의 조건 연결 함수(코드)가 정한다.

1. 주장마다 따로 센다 [결정]. 주장 A의 다시 찾기는 주장 B에 영향을 주지 않는다.
2. 아래를 모두 만족하는 주장이 하나라도 있으면 ④로 돌아간다.
   - `verdict`가 "부족"이다.
   - `retries`가 3 미만이다 [결정].
   - `nextQuery`가 비어 있지 않고, `queries`에 없는 검색어다 [제안].
3. ④와 ⑤는 돌아온 뒤 위 조건을 만족하는 주장만 다시 처리한다. 판정이 끝난 주장은 다시 판정하지 않는다.
4. 주장 개수에 상한을 두지 않는다 [결정]. 모든 주장이 다시 찾기를 할 수 있다.
5. 다시 찾은 주장의 판정은 마지막 판정을 쓴다. 근거 후보는 모든 검색 결과를 합친 것이다.

새 근거가 나오지 않아도 바로 멈추지 않는다 [제안]. 다른 검색어로 찾으면 다른 조각이 나올 수 있기 때문이다. LLM이 더 찾을 검색어가 없다고 보면 `nextQuery`를 비우고, 그 주장은 거기서 멈춘다.

### 5.6 호출 수

주장이 N개일 때 LLM 호출은 최대 `1(③) + N(첫 판정) + 3N(다시 찾기) + 1(⑥)` = `4N + 2`번이다.

| 주장 수 | 최대 호출 |
|---|---|
| 5 (예시 캔버스) | 22 |
| 10 | 42 |
| 20 | 82 |

- job-shell은 작업마다 실행 시간 상한을 둔다(`ANALYSIS_TIMEOUT_SECONDS`, 기본 600초). 넘으면 결과 없이 실패한다.
- 그래서 에이전트 안에도 상한(`ANALYSIS_DEADLINE_SECONDS`, 기본 180초)을 두고, 넘으면 남은 다시 찾기를 멈춘 뒤 글을 쓴다. 결과에는 경고를 남긴다 [결정, #357]. 주장이 동시 호출 수보다 많아 한 회차가 여러 묶음으로 나뉘어도, 상한이 지난 뒤 시작하는 다시 찾기 판정은 LLM을 부르지 않고 이전 판정을 둔다. 첫 판정은 결과에 판정이 있어야 하므로 그대로 부른다(주장 수가 아주 많으면 첫 회차만으로 작업 상한을 넘을 수 있다).
- LLM 호출마다 시간 제한(`ANALYSIS_LLM_TIMEOUT_SECONDS`, 기본 45초, 연결 재시도 1번)을 건다. 상한이 지난 뒤에도 진행 중인 판정 회차와 ⑥이 끝나야 하므로, 서버를 켤 때 `상한 + 2단계 × 2호출 × 2시도 × LLM 시간 제한 ≤ 작업 상한`을 확인하고 넘으면 켜지 않는다(기본값 180 + 360 = 540초).
- 같은 회차의 판정은 주장마다 독립이므로 동시에 부른다(LangGraph `Send`) [제안]. 호출 수는 같지만 걸리는 시간이 줄어든다.

## 6. 노드별 입출력

### ① expand — 캔버스 펼치기 (코드 + retrieval)

| 입력 | 출력 |
|---|---|
| `payload.canvas`, `payload.allowed_documents`, `payload.data_version`, `ctx` | `lines`, `memo_sentences`, `skipped` |

| 카드 | 처리 |
|---|---|
| `table` | 고른 행·열의 셀마다 근거 줄 한 개. 값은 retrieval MCP `get_filing_table`로 받는다(`analysis/retrieval.py`). 공시일과 열의 기간이 기준 시점 이하인 값만. 셀마다 같은 행 · 같은 기간 길이(3개월·누적·시점)의 1년 전 값과 견준 증감(`change`: `vs`, `prev`, `diff`, `pct`, `direction`)을 코드로 계산해 붙인다. 견줄 값이 없거나 한쪽이 사용자 수정값이면 `null`이다(#434). `data_version`이 없으면 건너뛰고 `NO_DATA_VERSION`을 남긴다. 표가 없거나 정정공시로 빠졌으면 건너뛰고 `TABLE_NOT_FOUND`·`TABLE_GONE`을 남긴다. 그 밖의 retrieval 오류는 작업 실패다 |
| `compare`, `chart` | 근거 줄을 만들지 않는다. 원본 표 카드의 줄을 가리킨다 |
| `doc` | 카드의 `docId`를 허용 문서의 `documentId`와 맞춰 `documentVersionId`를 찾는다. 요약 한 줄(`[doc:{id}]`)과 수치마다 한 줄(`[doc:{id}#f{번호}]`). 문서는 발행일로만 거른다. 기준 시점 전에 발행된 계획·전망 수치는 기간(분기 또는 연도)이 기준 시점 뒤여도 쓴다. 허용 문서에 없으면 건너뛰고 `DOC_NOT_ALLOWED`를 남긴다. 내용은 올린 자료만 retrieval `read_uploaded_document`로 읽는다(#357). 준비 결과가 없거나 계약과 다르면 `UPLOAD_NOT_READY`·`UPLOAD_INVALID`, 공용 문서(`docVersion` 있음)는 요약 경로(P7)가 없어 `PUBLIC_DOC_NOT_SUPPORTED`로 건너뛴다. 저장소 연결 실패는 작업 실패다. 제목은 요청에 없어 `올린 자료 {documentId}`로 둔다 |
| `dash` | 패널 ID `v2:{kind}:{company}:{period}:{basis}:{unit}`를 풀어 retrieval MCP `build_chart`(visualization.md 5장)로 다시 계산하고, 값이 있는 점마다 근거 줄 한 개를 만든다(#454). 값·단위는 retrieval이 계산한 값 그대로다(금액은 십억원으로 부르고, 비율은 `%`). 패널 단위는 쓰지 않는다. `kind`가 `perf_combo`·`margin_lines`·`growth_rev_op`이면 패널의 기간을 따르고, 나머지 프리셋은 화면 둘러보기처럼 늘 연간(`y`)으로 부른다. cite는 `[dash:{패널 ID}#{계열 이름}@{기간 라벨}]`이다. 패널 ID는 카드 값 그대로, 계열 이름은 ChartSpec `series[].name`을 프론트 `dashCite`처럼 `encodeURIComponent`로 인코딩한 값, 기간 라벨은 그 점의 `labels` 원문(`2025`, `2025Q3`)이다(예 `[dash:v2:perf_combo:SKT:y:consolidated:bil#%EB%A7%A4%EC%B6%9C@2025]`). 화면은 기준 시점 없이 최신 스펙을, agent는 분석 기준 시점으로 거른 스펙을 써서 기간 수가 다를 수 있으므로 열 번호가 아니라 라벨로 가리킨다(#457·#458 결정). kpis 화면 표의 `전년 대비` 열은 인용하지 않는다. research A8(그 패널의 대시보드 카드가 있으면 인정)을 그대로 통과한다. 출처는 `공시`, 회사는 계열 회사(`peer_opm`은 계열 이름이 회사이고 이름표는 `영업이익률`), 태그는 계열 이름의 계정(비율·증감은 분자 계정), 기간은 라벨(`2025`, `2025Q3`), 증감(`change`)은 `null`이다. 줄에는 점의 공시 표 셀 근거(`cells`)와 조회한 차트 키(`group`: kind·회사·조회 기간·기준)를 남긴다. ⑤ 충분 조건의 "표나 기간이 다른" 근거는 원본 셀이 겹치지 않아야 한다. 그래서 같은 공시 셀을 다른 패널·단위로 보여 준 값이나 같은 셀의 표 카드 줄은 한 근거로 센다. 셀 근거가 없는 점은 차트 키로 가른다. 점의 접수일(`published_date`)과 기간 끝이 기준 시점 이하인 점만 쓰고, 값이나 접수일이 없는 점은 줄을 만들지 않는다. 프리셋 9종 밖이거나 `v2:` 형식이 아니면(회사·기간·기준·단위 값이 틀린 경우 포함) 부르지 않고 `DASH_NOT_SUPPORTED`, `data_version`이 없으면 `NO_DATA_VERSION`, retrieval이 `INVALID_QUERY`를 주면 그 코드로 건너뛴다. 그 밖의 retrieval 오류는 작업 실패다 |
| `memo`, 카드 메모, 선 메모 | 근거 줄이 아니다. 문장으로 나눠 `memo_sentences`에 넣는다 |

### ② compute — 숫자 계산 (코드)

| 입력 | 출력 |
|---|---|
| `lines`, 표 카드의 고른 열 전체 값 | `facts`, `code_findings` |

- 단위 변환(원 → 십억원), 증감률, 크게 움직인 계정(`moves`, 최대 5개)을 계산한다.
- 증감의 기준 값은 카드 열 순서대로 보아, 기준 열과 기간 길이(3개월·누적·시점)와 단위가 같고 기간이 다른 첫 열에서 고른다. 3개월 값과 누적 값을 서로 빼지 않는다.
- 사실의 `cite`는 비교 열 셀이다. 두 공시의 값을 섞으면 발행일이 가장 늦은 근거를 붙인다(K6).
- 연결·별도가 섞인 비교, 사용자 수정값, 연결이 없는 카드를 `code_findings`로 남긴다.

### ③ extract_claims — 메모 분류와 주장 뽑기 (LLM)

| 입력 | 출력 |
|---|---|
| `memo_sentences`, 문서 카드 요약의 첫 문장, 연결 목록, `payload.user_input` | `memos`(문장별 `kind`), `claims`(근거 없음) |

- 주장은 두 곳에서 나온다(화면 목업 `services/frontend/src/local/ai.ts`와 같다).
  1. "의견"으로 분류한 메모 문장
  2. 문서 카드 요약의 첫 문장. 요약이 없으면 뉴스만 제목을 쓴다
- 주장 순서는 메모 주장이 먼저, 문서 카드 주장이 나중이다 [제안].
- 주장마다 개념 태그(`tags`)와 회사(`company`)를 붙인다. 태그 목록은 코드가 입력으로 준다. LLM은 그 목록 밖의 태그를 쓰지 않는다.
- 숫자와 근거를 출력하지 않는다.
- 지침: `prompts/extract_claims.md`(7장).

### ④ search — 근거 검색 (코드 + retrieval)

| 입력 | 출력 |
|---|---|
| 처리할 주장(첫 회차는 모두, 이후는 5.5 조건을 만족하는 주장), `ctx` | 주장의 `candidates`, `queries`, `retries`, 새 문서 근거 줄 |

- 검색어: 첫 회차는 주장 문장, 이후는 `nextQuery`다.
- retrieval 문서 검색에 기준 시점과 허용 문서 ID를 넘긴다. 허용 문서가 0개면 검색하지 않는다(retrieval이 최소 1개를 요구하고, 전체 문서로 되돌리지 않는다).
- 실제 모드에서 문서 검색은 아직 빈 결과다(#357 범위 밖). 결과의 `meta.warnings`에 "문서 검색을 아직 연결하지 않아 캔버스 카드만 근거로 썼습니다."를 남긴다.
- 검색 결과의 조각마다 문서 근거 줄을 만든다(`[doc:{documentVersionId}]`, `text`, `publishedDate`). 발행일이 기준 시점보다 늦거나 허용 문서 밖이면 버린다. retrieval이 이미 거르지만 agent도 한 번 더 확인한다(C9 "둘 다").
- 공시 셀 후보: 주장의 `tags`와 같은 계정의 줄, 주장 카드와 연결된 카드의 줄을 `candidates`에 더한다. 회사가 있으면 그 회사 줄만 더한다(SKB 주장은 SKT 연결 값 포함).
- 문서 카드 주장은 그 카드 자신의 줄을 후보에서 뺀다(화면 목업과 같다). 카드 메모 주장은 메모를 단 카드의 줄을 후보로 둔다. 그 카드가 주장의 대상이기 때문이다(#314) [결정].
- 후보마다 `sameTag`(주장과 같은 태그), `linked`(주장 카드와 선으로 이어짐), `sameCompany`(주장과 같은 회사)를 계산해 ⑤에 넘긴다. LLM이 직접 근거를 가릴 때 쓴다.

### ⑤ judge — 판정 (LLM, 주장마다)

| 입력 | 출력 |
|---|---|
| 주장 하나, 그 주장의 근거 후보(`cite`, `label`, `value`, `unit`, `period`, `change`, `source`, `text`), `payload.user_input` | `evidence[]`(`cite`, `fit`, `ok`), `verdict`, `need`, `nextQuery` |

- 판정 기준은 화면 목업과 같다 [제안].
  - **충분**: 직접 근거인 공시 숫자가 있고, 다음 중 하나를 채운다 [결정, #434].
    1. 근거 출처가 두 종류 이상이다(여러 출처로 교차 확인).
    2. 직접 근거인 공시 숫자에 코드가 계산한 증감(`change`)이 있다(1년 전 같은 기간 값과 견줌).
    3. 직접 근거인 공시 숫자가 둘 이상이고, 서로 표나 기간이 다르다.
  - **보통**: 직접 근거(`ok: true`)가 있지만 "충분"의 조건을 채우지 못한다. 예: 공시 직접 근거가 없거나, 견줄 1년 전 값이 없는 공시 숫자 하나뿐이다.
  - 2·3번은 문서 검색이 연결되지 않아 근거가 공시뿐일 때도 공시 숫자로 확인된 주장을 "충분"으로 보아 질문 예측까지 이어지게 하려고 더했다. "충분"은 "여러 출처로 교차 확인됨"뿐 아니라 "공시 숫자의 기간 비교로 확인됨"도 뜻한다.
  - 판정 방안 실험(#434, SKT 2025 사업보고서 표 2개 · 메모 8개 · 방안마다 4~6번): 처음 안(3번만 더함)은 LLM이 증감 방향을 잘못 읽어 틀린 주장을 "충분"으로 넘긴 경우가 있었다(2/16). 증감을 코드로 계산해 넘기고(2번), 원인 주장 규칙을 지침에 넣은 뒤 사실 주장 24/24가 "충분", 틀린 주장 0/24가 "충분"이었다.
  - **부족**: 직접 근거가 없다. 간접 근거·비교 값만 있어도 부족이다. 그래야 다시 찾기로 핵심 근거를 찾는다(#314 실제 LLM 실험에서 바꿈, 화면 목업보다 엄격하다) [결정].
- 근거가 주장과 반대 방향이면(예: 주장은 "감가상각 증가", IR은 "감소 추세") 그 근거는 `ok: false`이고 `fit`에 반대 방향임을 적는다. 반대 근거만 있으면 "부족"이다 [제안].
- 공시 숫자의 방향은 LLM이 계산하지 않고 `change.direction`을 따른다(K7). 실험에서 LLM은 줄어든 값을 "늘었다"의 근거로 고른 적이 있다.
- 주장이 기간을 밝히지 않으면 후보 중 가장 최근 기간의 값을 말하는 것으로 본다. 앞 기간 값의 `change`(그 앞 해의 증감)를 근거로 삼지 않는다. 이 규칙이 없을 때 실험에서 "영업수익이 전년보다 늘었다"(실제는 감소)가 2024년 값의 증가를 근거로 6번 모두 "충분"이 됐다.
- 주장의 서술어가 원인을 말하면("A는 B 때문이다") 원인 B가 주된 내용이다. A만 보여 주는 근거는 `ok: false`다.
- 근거는 후보 목록의 cite로만 가리킨다. 최대 4개.
- "부족"이면 `nextQuery`에 다음 검색어를 쓴다. 더 찾을 것이 없으면 비운다.
- 지침: `prompts/judge.md`.

### ⑥ write — 글 쓰기 (LLM)

| 입력 | 출력 |
|---|---|
| 판정이 끝난 `claims`, `facts`, `code_findings`, `payload.user_input` | `overall`(`verdict`, `text`), `note`(Markdown, cite 포함), `insights[].ai`, LLM 지적 |

- 숫자는 입력에 있는 값만 쓴다. 새로 계산하지 않는다.
- 지침: `prompts/write.md`.

### ⑦ verify — 결과 확인 (코드)

1. 주장의 근거 cite가 그 주장의 `candidates`에 없으면 뺀다. 뺀 수를 `droppedCites`에 더한다.
2. 근거마다 `label`, `source`, `publishedDate`를 근거 줄에서 붙인다. LLM이 쓴 값을 쓰지 않는다.
3. 판정을 코드로 한 번 더 본다 [제안]. 남은 근거로 ⑤의 "충분" 조건(`ok: true`인 공시 근거가 있고, 출처 두 종류 · 증감 있는 공시 근거 · 표나 기간이 다른 공시 근거 둘 중 하나, `judge.py` `sufficient`)을 만족하지 않으면 "보통"으로 낮춘다. `ok: true` 근거가 없거나 근거를 모두 잃은 주장은 "부족"이다. LLM 판정이 더 높아도 따르지 않는다.
4. 글(`overall.text`, `note`, `insights[].ai`)의 숫자를 근거 줄 값·사실과 대조한다. 맞지 않으면 그 글을 비우고 `blankedTexts`에 위치를 남긴다. 글을 고쳐 쓰지 않는다.
5. 사실 중 `cite`나 `publishedDate`가 없는 것은 뺀다(K6).
6. `findings`는 `code_findings`와 LLM 지적을 합친다. `cardId`가 스냅샷에 없으면 뺀다. "부족" 주장의 카드에는 `bad` 지적을 더한다(화면 목업과 같다).
7. `meta`를 채운다: `skippedCards`, `droppedCites`, `blankedTexts`, `dataVersionId`, `warnings`.

## 7. 지침 md

### 7.1 파일 구성 [제안]

```
services/agent/analysis/prompts/
├── system.md           공통 규칙. 모든 LLM 노드의 시스템 프롬프트 앞부분
├── extract_claims.md   ③ 메모 분류와 주장 뽑기
├── judge.md            ⑤ 판정과 다음 검색어
└── write.md            ⑥ 총평 · 정리 글 · 인사이트 해석
```

- 노드는 `system.md` + 자기 지침 파일을 이어 붙여 시스템 프롬프트로 쓴다.
- 입력 데이터(주장, 근거 후보)는 시스템 프롬프트가 아니라 사용자 메시지(JSON)로 넘긴다. 지침은 실행마다 같고, 데이터만 바뀐다.
- 출력 JSON 스키마는 코드(pydantic)가 정하고 LLM 호출에 함께 넘긴다. 지침 md에는 입력·출력 칸의 뜻과 예시를 적는다. 스키마와 지침이 다르면 스키마가 맞고, 지침을 고친다.
- 지침 md의 예시 글에는 입력에 없는 숫자(예: "5G"의 5)를 넣지 않는다. LLM이 예시를 따라 쓰면 글 속 숫자 검사에 걸린다.
- 서비스가 시작할 때 파일을 한 번 읽는다. 결과 재현을 위해 파일 내용의 해시를 로그에 남긴다.

### 7.2 파일별 내용

| 파일 | 들어갈 내용 |
|---|---|
| `system.md` | 역할(재무기획 담당자의 근거 검토를 돕는 애널리스트), 입력의 뜻, 숫자를 만들지 않는다, 근거는 입력의 cite로만 가리킨다, 입력에 없는 사실을 지어내지 않는다, 기준 시점 이후 자료는 입력에 없으며 그 이유, 출력은 JSON만, 한국어 |
| `extract_claims.md` | 지시 · 근거 · 의견의 구분 기준과 예, 주장으로 뽑는 것과 뽑지 않는 것, 주장 문장을 다듬는 범위(뜻을 바꾸지 않음), 태그와 회사를 고르는 규칙 |
| `judge.md` | 충분 · 보통 · 부족 기준(6장 ⑤), 직접 근거와 간접 근거의 구분, 반대 방향 근거, 사용자 수정값, `fit` 문장 쓰는 법, `need` 문장 쓰는 법, `nextQuery` 쓰는 법(앞의 검색어와 다른 관점, 필요한 자료 종류를 담는다) |
| `write.md` | 총평 판정과 문장, 정리 글 구성(Markdown, 문장마다 cite), 인사이트 해석은 사실에 있는 숫자만, 지적을 쓰는 기준 |

`prompts/` 안의 md는 **에이전트가 읽는 지침**이다. 사람이 읽는 설계는 이 문서다. 지침 md에 설계 이유를 길게 쓰지 않는다.

### 7.3 질문 예측과 공유할 것 [제안]

- LLM 주입 방식: `Callable[[messages, json_schema], Any]`(`prediction/questions.py`의 `LLM`). 공급자를 코드에 고정하지 않는다.
- 글 속 숫자 검사: `prediction/pipeline.py`의 `numbers`, `unsupported`. 구현 이슈에서 두 파이프라인이 함께 쓰는 모듈로 옮긴다.
- retrieval 호출: 질문 예측처럼 함수로 주입한다. 테스트는 가짜 함수로 한다. 표 카드 함수는 retrieval MCP 클라이언트(`fastmcp==4.2.6`, 범위는 `X-Scope-*` 헤더)로 구현했다(#329).

## 8. 선행 조건

| # | 내용 | 막히는 곳 | 담당 |
|---|---|---|---|
| P1 | ~~retrieval 두 경로가 아직 `501`이다~~ → #300에서 MCP 도구 5개로 구현. 표 카드는 #329에서 연결했다. 문서 검색은 임베딩 모델과 `doc_version`이 작업 요청에 실려야 연결할 수 있다(api-spec 4장) | ④ 문서 검색 | ai + backend |
| P2 | ~~표 카드 cite와 DuckDB 셀의 대응~~ → `get_filing_table`의 행·열 번호가 표 카드의 `rows`·`cols`와 같다(#300, #329). 열 끝 날짜로 분기를, 열 길이로 3개월·누적을 정한다 | 해결 | — |
| P3 | ~~재무 수치 조회가 데이터 판을 받지 않는다~~ → `X-Scope-Data-Version-Id`·`X-Scope-Duckdb-Path` 헤더(#300) | 해결 | — |
| P4 | ChromaDB 조각 메타데이터에 `document_version_id`가 없다(document-loading.md "남은 것"). 그래서 허용 문서 필터와 `[doc:{id}]` cite를 만들 수 없다 | ④ | ai(ingest) + backend |
| P5 | 업로드한 사내 자료는 ChromaDB에 넣지 않는다. 읽는 경로가 없다 | ④ 사내 자료 근거 | ai + backend |
| P6 | 업로드 자료를 외부 LLM에 보낼 범위가 정해지지 않았다(#290) | ③, ⑤, ⑥ 입력 | docs(#290) |
| P7 | 문서 카드의 요약·수치(`figures`)를 agent가 얻을 경로가 없다. 요청의 허용 문서는 내용을 싣지 않고, 화면 목업은 브라우저 안의 목업 자료를 읽는다. 캔버스 스냅샷의 문서 카드에 요약이 실리는지, retrieval에 문서 요약 조회를 더할지 정해야 한다 | ① 문서 카드, ③ 문서 카드 주장 | ai(retrieval) + backend |
| P8 | 개념 태그 목록(`da`, `capex`, `ai_dc` 등)의 원본이 화면 목업(`data.json`의 `concepts`)에만 있다. agent가 같은 목록을 쓰려면 원본 위치를 정해야 한다 → **계정 태그는 retrieval `METRICS` ID**(`rev`, `op`, `dep`, `capex` 등, `canvas-cards.md` D29)로 맞췄다. 표 카드 셀의 태그도 행의 표준 계정을 `METRICS` ID로 바꾼 값이다(#357). 주제 태그(`ai_dc`, `network`)의 위치는 아직 보류다 | ③ 주제 태그 | ai + frontend |

P1~P8이 풀리기 전에도 그래프와 지침은 만들 수 있다. retrieval을 가짜 함수로 주입하고, 화면 목업 데이터(`services/frontend/src/local/data.json`)로 시험한다.

## 9. 예시 흐름

예시 캔버스(`예시 불러오기`, 2분기 캔버스로 가정)로 본 흐름이다. 주장 문장과 판정은 LLM이 정하므로 예상이다.

1. ③이 주장 5개를 뽑는다. 메모 "AI DC 감가상각 증가분은 하반기부터 반영될 것 같음"(의견, 주장 1)과 문서 카드 4장의 요약 첫 문장(주장 2~5)이다. "회수 기간 근거 보강 필요"는 지시로 분류되어 주장이 아니다.
2. ④가 5개 모두 주장 문장으로 검색한다. ⑤가 5개를 동시에 판정한다.
3. 주장 1은 사내 예산안("감가상각비 약 450억 증가 추정")만 있고 시점 근거가 없다. IR은 "감가상각비 감소 추세"라 반대 방향이다. 판정은 "부족"이고, 다음 검색어는 "AI 데이터센터 가동 시점 감가상각 개시"다.
4. 주장 1만 ④로 돌아간다. 3번 다시 찾아도 새 근거가 없으면 "부족"으로 끝난다.
5. ⑥이 총평과 정리 글을 쓰고, ⑦이 cite와 숫자를 확인한다.

## 10. 코드 위치와 시험 [제안]

- 코드: `services/agent/analysis/`(`graph.py` 그래프 조립, `state.py` 상태, `nodes/` 노드, `prompts/` 지침 md). 질문 예측(`services/agent/prediction/`)과 나란히 둔다.
- 등록 [결정, #357]: agent 서버의 등록 함수는 하나라 질문 예측 등록 함수(`PIPELINE_ENTRYPOINT=prediction.register:register`)가 `analysis.register.register`를 함께 부른다. `PIPELINE_ENTRYPOINT` 값은 그대로다. 검토 쪽 조립(LLM, 표·문서 자료 함수, 빈 문서 검색, 계정 태그, 시간 상한)은 `analysis/register.py`에 있다.
- 설정: `OPENAI_API_KEY`, `RETRIEVAL_SERVICE_BASE_URL`, `INTERNAL_API_KEY`(질문 예측과 같이 씀). 선택: `ANALYSIS_LLM_MODEL`(없으면 `PREDICTION_LLM_MODEL`), `ANALYSIS_LLM_TIMEOUT_SECONDS`, `ANALYSIS_DEADLINE_SECONDS`, `ANALYSIS_MAX_CONCURRENCY`. 틀리면 서버를 켤 때 실패한다.
- 시험(pytest):
  - 코드 노드(①②④⑦)는 입력과 출력을 고정해 시험한다.
  - LLM 노드는 가짜 LLM(고정 응답)으로 시험한다. 지어낸 cite, 틀린 숫자, 반대 방향 근거, 빈 `nextQuery`를 넣어 ⑦과 다시 찾기가 맞게 처리하는지 본다.
  - 다시 찾기: 항상 "부족"을 내는 가짜 LLM으로 주장마다 다시 찾기가 정확히 3번에서 멈추는지 본다.
  - 결과 모양: 계약 모양과 같은지 `fake_analysis.py`의 결과와 같은 시험으로 확인한다.

## 11. 남은 결정

| 항목 | 상태 | 정할 곳 |
|---|---|---|
| LangGraph 버전 | `1.2.21` [결정] | #314 |
| 전체 실행 시간 상한(5.6) | 기본 180초, LLM 호출마다 45초 [결정] | #357 |
| LLM 공급자와 모델 | OpenAI(팀 결정). 모델은 질문 예측과 같은 값이 기본이고 `ANALYSIS_LLM_MODEL`로 따로 정할 수 있다 [결정] | #357 |
| 판정 회차의 동시 호출 수 상한 | 기본 4 [결정] | #357 |
| 업로드 자료의 외부 LLM 전송 범위 | [미정] | #290 |
