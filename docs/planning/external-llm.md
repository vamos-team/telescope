# 외부 LLM 전송 범위와 사용자 안내

> 작성자 : 윤혜정

> 사용자가 올린 자료(예산서·근거자료)와 캔버스에 쓴 내용을 외부 LLM API로 보내도 되는지, 보낸다면 무엇을 어떻게 알릴지 정한다. 이슈 #290 기준.
> 공급자·모델이 바뀌거나 사내 데이터를 넣기 전에는 이 문서를 다시 본다.

## 1. 결정 요약

- **MVP에서는 업로드 자료를 원문까지 외부 LLM에 보낼 수 있다.** 캔버스 메모와 검토 기준 입력(`userInput`)도 함께 보낼 수 있다.
- **화면에서 사용자에게 알린다.** 업로드 창과 분석 시작 위치에 외부 AI로 전송된다는 안내를 둔다(4장).
- **사내 데이터 적용 전에 다시 정한다.** 최종 목표인 사내 예산 검토에 실제 사내 자료를 넣기 전에 공급자(사내 LLM, 계약된 API 등)와 범위를 다시 결정한다.
- 공용 자료(공시·IR 등)는 원래 공개 자료라 이 결정과 상관없이 보낼 수 있다.

## 2. 외부 LLM·VLM으로 가는 경로 (2026-12-03 코드 기준)

| 경로 | 위치 | 보내는 것 | 업로드 자료 | 상태 |
|---|---|---|---|---|
| ① 공용 문서 VLM(그림·차트·쪽을 표나 글로) | `services/ingestion-worker/vision/openai_handler.py`·`claude_handler.py`, `loaders/ir_documents.py` | IR PDF의 그림·쪽 이미지 | 없음. 공용 문서 배치에만 쓴다 | 운영 중 |
| ② 공용 문서 수리 루프(LLM이 표를 골라 읽음) | `services/ingestion-worker/loaders/repair.py` | 공시 원문 일부, 그림 영역 | 없음. `loaders/sync.py`(적재 배치)에서만 부른다 | 운영 중 |
| ③ 분석 에이전트 | `services/agent/analysis/nodes/claims.py`·`judge.py`·`write.py` | 업로드 문서 카드의 요약·수치, 캔버스 메모, `userInput`, 근거 줄(공시·재무 수치) | 있음(자료 준비 결과) | 연결 전(LLM 주입, 공급자 미정) |
| ④ 질문 생성 | `services/agent/prediction/questions.py` | 분석 결과(review)와 근거 | 있음(③을 거쳐) | 연결 전 |
| ⑤ 업로드 자료 준비(요약·수치·태그) | #134 | 업로드 원문 | 있음. 요약을 LLM으로 만들면 원문이 간다 | 구현 전 |
| ⑥ 요약 에이전트(AI 요약 카드) | `services/agent/summary/` (#627·#660) | 고른 카드의 근거만: 공시 값, 업로드 문서 요약·수치, IR·잠정실적 원문 문장·표 행(문서마다 앞 40쪽·12,000자까지), 뉴스 제목·요약 문장(본문 제외). 메모와 지시는 보내지 않는다 | 있음(업로드 문서 카드를 고르면) | 구현됨. 뉴스는 retrieval `get_news_articles`로 연 기사의 제목·요약 문장만 보낸다(본문 제외, #660) |

- 공급자는 `LLM_PROVIDER` 하나로 고른다(openai 기본 | anthropic, #983). 위 모든 경로가 같은 공급자로 간다. 설정은 6장.
- 2026-12-03 기준 운영에서 업로드 자료가 외부로 나가는 경로는 없다. ③·④가 실제 모드로 연결되고 ⑤가 구현되면 생긴다.
- 업로드 파일만이 아니라 **캔버스 메모와 `userInput`도 사용자가 쓴 사내 내용**이다. 같은 범위로 다룬다.

## 3. 결정 기록

### X1. MVP는 원문까지 허용한다 (C)

| 후보 | 외부로 보내는 것 | 판단 |
|---|---|---|
| (A) 보내지 않음 | 공용 자료만 | 유출 위험은 없지만 예산서 검토라는 핵심 기능이 크게 약해진다. 대신 쓸 사내 모델도 없다 |
| (B) 요약·수치·메모만 | ③·④에 준비 결과와 메모. ⑤는 로컬 파서·코드로만 | 원문은 나가지 않지만, ⑤ 요약을 LLM 없이 만들어야 해 품질과 #134 일정에 제약이 생긴다 |
| **(C) 원문까지 허용** (선택) | ⑤에서 원문을 LLM으로 요약하는 것까지 | 요약·분석 품질이 가장 좋고 구현이 단순하다. 원문 전체가 외부로 나간다 |
| (D) 숫자만 | 수치만 | 노출은 가장 적지만 주장 추출·판정이 글을 읽어야 해 분석이 거의 되지 않는다 |

- 고른 이유: MVP는 공개된 통신 3사 자료와 시연용 사내 자료(기획서 6.1의 가상 사내 자료)로 돈다. 그래서 원문 노출 위험보다 요약·분석 품질과 구현 단순함이 더 중요하다. 이슈 제안은 (B)였으나 팀 결정은 (C)다.
- 조건: 사용자에게 알리고(X2), 사내 데이터 적용 전에 다시 정한다(X3).

### X2. 전송 사실은 화면에서 알린다

- 업로드한 내용이 외부 AI로 간다는 사실을 사용자가 올리기 전과 분석 전에 볼 수 있어야 한다.
- MVP는 안내 문구만 둔다. 별도 동의 절차(체크박스 등)는 사내 적용 때 X3과 함께 다시 정한다.
- 캔버스 stella 입력창(카드 구성 · AI 정리)은 입력창 아래에 안내 줄을 늘 두지 않고, stella 말풍선이 같은 브라우저에서 **처음 한 번만** 알린다(#628 owner 결정). 실행 전에 보이게 입력창을 처음 열 때 말하고, 그 뒤에는 다시 띄우지 않는다.
- 화면 구현은 frontend 담당이다. 명세는 4장과 `docs/frontend/api-spec.md` 5.3 · 7.8.

### X3. 사내 데이터 적용 전에 다시 정한다

- 다시 볼 때: 실제 사내 예산서·내부 자료를 넣기 전, LLM 공급자나 모델이 바뀔 때, 보안·법무 검토 요구가 생길 때.
- 그때 볼 것: 사내 LLM이나 데이터 보관·학습 제외 계약이 있는 API로 바꿀지, (B)처럼 범위를 줄일지, 동의 절차를 둘지.

## 4. 사용자 안내 명세 (frontend 요청)

| 위치 | 문구 | 비고 |
|---|---|---|
| 데이터 입력 창(C16), 파일 고르는 곳 아래 | "올린 자료는 분석을 위해 외부 AI 서비스(OpenAI)로 전송될 수 있습니다. 민감한 자료는 올리지 마세요." | 업로드하기 전에 보이게 |
| 분석(검토) 시작 버튼 근처 | "분석 시 업로드 자료와 메모·입력한 검토 기준이 외부 AI 서비스로 전송됩니다." | 질문 생성도 같은 안내를 따른다 |

| 캔버스 stella 입력창의 말풍선 (카드 구성 · AI 정리) | "입력한 문장과 고른 카드 내용 · 메모는 외부 AI 서비스(OpenAI)로 전송돼요." | 같은 브라우저에서 처음 한 번만(#628). 한 번만 말하므로 어느 기능으로 처음 열든 두 기능의 전송 항목을 한 문장에 모두 담는다. 브라우저 저장소를 못 쓰면 입력창을 열 때마다 알린다 |

- 공급자 이름(OpenAI)은 공급자가 바뀌면 함께 바꾼다. 지금 화면 문구는 OpenAI로 고정되어 있어, 설정된 공급자를 따르게 하는 일은 #987에서 한다.
- 문구는 안내만 하고 업로드나 분석을 막지 않는다(X2).

## 5. 반영한 곳

- 루트 `AGENTS.md` 4장: 전송 규칙 한 줄
- `docs/planning/기획서.md` 6.3: 저장소 경계 아래 외부 LLM 전송 범위
- `docs/ai/agent-pipeline.md`: 업로드 자료를 LLM 근거로 쓰는 곳에 이 문서 링크
- `docs/frontend/api-spec.md` 5.3: 업로드 창 안내 문구

## 6. 공급자 바꾸기 (#983)

OpenAI 연결은 그대로 두고 Claude(Anthropic Messages API) 연결을 옆에 붙였다. `LLM_PROVIDER` 하나로 agent와 ingestion-worker의 모든 LLM 호출이 한 번에 바뀐다.

### 6.1 설정

| 이름 | openai (기본) | anthropic |
|---|---|---|
| `LLM_PROVIDER` | 비우거나 `openai` | `anthropic` |
| 키 | `OPENAI_API_KEY` | `ANTHROPIC_API_KEY` |
| agent 모델 | 기능별 env(`PREDICTION_LLM_MODEL`, `ANALYSIS_LLM_MODEL`, `SUMMARY_LLM_MODEL`, `CARD_PLAN_LLM_MODEL`, `REPORT_LLM_MODEL`, `ANALYST_LLM_MODEL`). 비면 기존 기본 모델 | 같은 env를 **모두 채워야 한다**. 비면 기동 실패(검토는 `PREDICTION_LLM_MODEL`을 따를 수 있다) |
| ingestion-worker 모델 | `INGEST_LLM_MODEL`. 비면 기존 기본 모델(`gpt-6.1-terra`) | `INGEST_LLM_MODEL`을 꼭 채운다. 비면 VLM·보정·요약을 만들 때 멈춘다 |

- 키가 없을 때: agent는 지금처럼 기동이 실패한다. ingestion-worker는 지금처럼 LLM 기능(VLM·보정·요약)만 끄고 나머지 적재를 한다.
- `LLM_PROVIDER`에 정해진 값이 아니면 두 서비스 모두 멈춘다. 다른 공급자로 넘어가지 않는다.
- 공급자를 바꾸면 공시 요약 지문이 바뀌어 다음 적재 때 요약을 다시 만든다. openai는 예전 지문과 같아 다시 만들지 않는다.
- 배포 연결(Secret·k8s env)은 #989, 관리자 화면에서 바꾸기는 #986~#988에서 한다.

### 6.2 결정 기록

**X4. 전체를 한 번에 바꾼다 (기능별 혼용은 뺀다)**
- 후보: (A) `LLM_PROVIDER` 하나로 전체 / (B) 기능별 `*_LLM_PROVIDER`.
- (A)를 골랐다. SKT 이관에서 필요한 것은 "Claude로 전환"이고, (B)는 env와 시험 조합이 늘어난다. 필요해지면 전체 설정 위에 덮는 방식으로 더한다.

**X5. Anthropic SDK로 직접 붙인다**
- 버린 대안: OpenAI SDK의 `base_url`을 Anthropic 호환 엔드포인트로 바꾸기. 호환 엔드포인트는 Chat Completions만 받아 우리가 쓰는 Responses API(카드 구성·보고서·VLM·적재)가 동작하지 않고, `json_schema` 구조화 출력도 보장되지 않는다.
- 버린 대안: 사용자 Claude 계정 로그인(OAuth) 연결. Anthropic 약관이 외부 서비스가 Claude.ai 로그인을 제공하거나 구독 계정으로 요청을 보내는 것을 허용하지 않는다(#986 코멘트).
- SDK 버전은 `anthropic==2.21.0`(2026-12-14 배포, 확인받아 고정). agent와 ingestion-worker가 같은 버전을 쓴다.

**X6. Claude 기본 모델을 코드에 두지 않는다**
- openai는 지금 배포를 그대로 두려고 기존 기본 모델을 남겼다. anthropic은 모델 env가 없으면 멈춘다.
- 이유: 관리자 설정 > env > 없으면 거절(#986 결정)로 가고, 코드에 박힌 모델명은 단종되면 낡는다. 기존 OpenAI 기본 모델 정리는 #988에서 한다.

**X7. 함수 모양은 그대로 두고 공급자 차이는 연결 코드에서 맞춘다**
- 파이프라인은 지금처럼 chat 모양 대화 기록과 `(messages, 스키마) → JSON`, `(messages, 도구, tool_choice) → Reply` 함수를 쓴다. Claude 연결(`services/agent/llm_provider/claude.py`)이 Messages API 모양으로 바꾼다.
- JSON 출력: `output_config.format`(json_schema). Claude가 받지 않는 제약(`minLength` 등)은 SDK `transform_schema`가 설명 문구로 옮긴다. 검증은 지금처럼 pydantic이 한다. agent의 pydantic 모델 63개가 모두 변환되는 것을 확인했다.
- 도구 강제: 최신 Claude 모델(Opus 5.5 등)은 특정 도구 강제(`tool_choice` any·tool)를 400으로 거절한다. 마감 단계의 강제 요청도 auto로 보내고, 루프가 이미 붙이는 "submit_…을 불러" 지시로 이끈다. 도구 목록은 바꾸지 않는다.
- thinking 블록: 대화 기록에 다시 넣지 않는다. 모두 빼는 것은 API가 허용하고, 기록을 다시 만들 때 블록 서명과 앞부분이 어긋나 400이 날 위험이 없다. 대가로 도구 호출 사이에 이전 추론이 이어지지 않는다. 실제 키로 품질을 본 뒤 블록을 그대로 돌려보내는 방식을 다시 검토한다.
- 출력 상한: Claude는 thinking이 `max_tokens`를 함께 쓴다. agent는 16,000, ingestion-worker는 작업별 상한과 16,000 중 큰 값을 쓴다.
- 토큰 지표: Claude 응답 usage를 OpenAI와 같은 이름(`input_tokens`·`output_tokens`·`input_tokens_details.cached_tokens`)으로 맞춰 넘겨 지표 코드를 고치지 않았다. Claude의 `input_tokens`에는 캐시로 읽고 쓴 토큰이 빠져 있어 더한다.
- 거절(`stop_reason: refusal`)은 실패로 다룬다. 다른 모델로 다시 보내는 fallback은 모델에 따라 지원이 달라 넣지 않았다.

### 6.3 아직 확인하지 못한 것

- 실제 Claude 키로 돌린 eval 비교(`prediction/eval.py`, `summary/eval.py`, `evaluation/judge_eval.py`)와 VLM 실호출 시험(`vision/tests/test_live.py`). 키가 생기면 양쪽 공급자로 돌려 결과를 이 장에 남긴다.
- 프롬프트는 GPT 기준으로 맞춰져 있다. 차이가 크면 프롬프트 조정은 별도 이슈로 나눈다.
- 트레이싱: anthropic SDK 2.x는 `httpx`가 아니라 `httpx2`를 써서 job-shell의 OpenTelemetry httpx 계측에 Claude 호출 구간이 잡히지 않는다. 호출 시간·토큰 지표(`llm_request_seconds`, `llm_tokens_total`)는 그대로 남는다.
