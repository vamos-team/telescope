# 관리자 AI 설정과 API 키 보안 설계 (#986)

> 작성자 : 윤혜정

> 관리자가 화면에서 LLM 제공자(OpenAI·Claude), 모델, API 키를 바꾸게 하고, 키를 안전하게 보관·전달하는 설계다.
> 결정은 이슈 #986 코멘트와 2026-12-16 설계 검토에서 확정했다.
> 관련: #983(env로 제공자 고르기), #987(화면), #988(ai가 작업마다 설정 쓰기), #989(KMS·IAM·NetworkPolicy), `docs/planning/external-llm.md` 6장.

## 1. 범위

- 관리자(ADMIN)만 AI 설정을 보고 바꾼다. 설정은 서비스 전체에 하나다(팀·사용자별 설정 없음).
- 설정 항목: 제공자(`openai` | `anthropic`), 기본 모델, 기능별 모델(선택), API 키.
- 기능: `prediction`(질문 생성), `analysis`(검토), `summary`(요약), `card_plan`(카드 구성), `report`(보고서), `analyst`(애널리스트), `ingest`(VLM·적재 보정·공시 요약).
- 우선순위 **[결정]**: 관리자 설정 > env(#983) > 둘 다 없으면 작업 거절. 관리자가 아무것도 하지 않으면 지금처럼 env로 돈다.

## 2. 전체 흐름

```
관리자 화면 ──PUT /api/v1/admin/ai-settings (키 + 비밀번호)──▶ research
                                                             │ ① auth에 비밀번호 확인
                                                             │ ② KMS Encrypt(키) → 암호문만 저장
                                                             │ ③ 새 설정 버전을 쌓는다
작업 시작 ──────────────────────────────────────────────────▶ research
                                                             │ 작업 요청에 {설정 버전, 제공자, 모델}만 싣는다(키 없음)
                                                             ▼
                                          job_outbox / Kafka / HTTP ──▶ ai(job-shell)
                                                                         │ 버전으로 키 요청
research ◀──GET /internal/v1/ai-settings/{version}/key (내부 키)──────────┘
   │ KMS Decrypt → 평문 키를 응답으로만 돌려준다(저장·로그 없음)
   ▼
ai: 메모리에 버전별 캐시 → #983 어댑터로 LLM 호출
```

## 3. 테이블 [결정]

`app` 스키마, 새 마이그레이션(지금 최신 V48).

**`ai_api_key`** — 등록한 키 하나. 수정하지 않는다.

| 컬럼 | 내용 |
|---|---|
| `id` | PK |
| `key_ref` | 앱이 만든 UUID. KMS EncryptionContext에 넣는다(행을 저장하기 전에 암호화하므로 `id`를 쓸 수 없다) |
| `provider` | `openai` · `anthropic` |
| `ciphertext` | KMS 암호문(bytea). 평문 키는 어디에도 저장하지 않는다 |
| `kms_key_id` | 암호화에 쓴 KMS 키 ARN(키 교체·감사용) |
| `last4` | 화면에 보여 줄 뒤 4자리 |
| `revoked_at` | 폐기 시각. 폐기된 키는 내부 API가 돌려주지 않는다 |
| `created_by`, `created_at` | 등록자·시각 |

**`ai_setting`** — 설정 버전. 바꿀 때마다 새 행을 쌓고 가장 최근 행이 지금 설정이다.

| 컬럼 | 내용 |
|---|---|
| `id` | PK = 설정 버전. 작업 요청에 싣는 값 |
| `provider`, `default_model` | 제공자, 기본 모델 |
| `models` | 기능별 모델(JSONB, 예 `{"report": "claude-opus-5-5"}`). 없는 기능은 기본 모델 |
| `api_key_id` | `ai_api_key` FK. 모델만 바꿀 때는 같은 키를 가리킨다 |
| `enabled` | `false`면 "관리자 설정 끄기"(env로 돈다) |
| `created_by`, `created_at` | 변경자·시각 |

- 감사 이력은 이 두 표가 곧 이력이다(누가 언제 무엇으로 바꿨는지, 키는 뒤 4자리만).
- 키 조회 기록은 표에 쌓지 않고 로그로 남긴다(7장).

## 4. API

### 4.1 관리자 API (`ADMIN`만, `@PreAuthorize("hasRole('ADMIN')")`)

| 메서드·경로 | 하는 일 | 응답에 키 |
|---|---|---|
| `GET /api/v1/admin/ai-settings` | 지금 설정(제공자, 기본·기능별 모델, 키 뒤 4자리·등록자·등록 시각, 설정 출처 `admin`·`env`) | 없음 |
| `PUT /api/v1/admin/ai-settings` | 새 설정 버전. `apiKey`는 바꿀 때만 넣는다(20자 이상, 짧으면 뒤 4자리가 원문이 되어 거절). **키를 넣거나 제공자를 바꾸면 `password` 필수**. 화면이 읽은 뒤 다른 관리자가 바꿨으면 `409 S005` | 없음 |
| `POST /api/v1/admin/ai-settings/disable` | 관리자 설정 끄기(`enabled=false` 버전을 쌓고 키 폐기). `password` 필수. 본문을 버리는 프록시가 있어 DELETE 대신 POST | 없음 |
| `POST /api/v1/admin/ai-settings/test` | 저장 전 연결 확인. 제공자·모델·키를 ai 내부 API로 보내 짧은 호출 결과(성공·실패 사유)만 돌려준다 | 없음 |
| `GET /api/v1/admin/ai-settings/history` | 설정 버전 목록(변경자·시각·제공자·모델·키 뒤 4자리) | 없음 |

- 요청 DTO는 `toString`에서 `apiKey`·`password`를 가린다(record 기본 `toString`이 모든 필드를 찍기 때문).
- 기능 이름은 1장의 7개만 받는다. 모델 이름은 글자·숫자·`.-_:/`만, 100자 이하.

### 4.2 키 조회 내부 API [결정]

`GET /internal/v1/ai-settings/{version}/key` → `{ "provider": "...", "apiKey": "..." }`

- 인증: `X-Internal-Api-Key`(기존 `InternalApiKeyFilter`). 외부 Ingress는 `/api`만 research로 보내 `/internal`은 클러스터 밖에서 닿지 않는다. 경로 단위 파드 제한은 NetworkPolicy로 할 수 없다(D6).
- 응답 헤더 `Cache-Control: no-store`. 폐기된 키·없는 버전은 404.
- 매 조회를 로그에 남긴다: 버전, 호출한 곳 IP, 결과. 키 값은 남기지 않는다.

## 5. 작업 요청에 싣는 것

- 모든 AI 작업 요청 DTO(`AnalysisRequest`, `CardPlanRequest`, … `infra/python`)에 `llm` 필드를 더한다.

```json
"llm": { "settingVersion": 12, "provider": "anthropic", "model": "claude-opus-5-5" }
```

- research가 작업 종류로 기능을 고르고(아래 표), 그 기능의 모델을 정해 **모델 하나**를 보낸다: 기능별 모델 → 기본 모델.
- 관리자 설정이 없거나 꺼져 있으면 `llm`을 보내지 않는다. ai는 env(#983)로 돈다.

| 작업 종류 | 기능 |
|---|---|
| analysis | analysis |
| prediction, evaluation | prediction |
| card-plan | card_plan |
| summary | summary |
| report | report |
| analyst-view, analyst-insight | analyst |
| document-preparation, data-sync | ingest |

> 카드 구성은 JSON 호출과 도구 호출을 같은 모델로 하고(#983과 같음), 검토의 env 대체(`PREDICTION_LLM_MODEL`)는 관리자 설정에서는 쓰지 않는다.

## 6. 키 암호화

- **KMS로 직접 암호화한다** [결정, D2]: 등록할 때 `KMS Encrypt(plaintext=키, EncryptionContext={purpose: "ai-api-key", keyRef: <ai_api_key.key_ref>, provider})`, 꺼낼 때 같은 context로 `Decrypt`. context가 다르면 KMS가 거절하므로 암호문을 다른 행으로 옮겨 쓸 수 없다.
- KMS 키는 #989에서 만든 전용 대칭 키, 권한은 research 전용 서비스 계정만(`Encrypt`, `Decrypt`).
- 평문 키는 요청 처리 중 메모리에만 있고, 응답·로그·예외 메시지에 넣지 않는다.
- KMS 키 ID(`AI_SETTINGS_KMS_KEY_ID`)가 없으면 키 등록 API는 `503`으로 막는다(로컬 개발 포함) [결정, D4]. 이때 작업이 env로 도는 것은 **관리자 설정이 없거나 꺼져 있을 때**다.
- 켜진 관리자 설정이 있는 채로 KMS 키 ID를 지우면 env로 넘어가지 않는다. 작업 요청에는 여전히 설정 버전이 실리고, 키 조회가 복호화에서 실패해 그 작업들이 실패한다. KMS 설정을 지우기 전에 관리자 화면에서 설정을 먼저 꺼야 한다(#999 리뷰).

## 7. 노출 방지

| 위치 | 하는 일 |
|---|---|
| research 요청 로그·예외 응답 | 관리자 API·내부 키 API는 요청 본문을 로그에 남기지 않는다. 검증 오류 메시지에 입력값을 넣지 않는다 |
| OTel 트레이싱 | 본문을 수집하지 않는 지금 설정을 유지한다(헤더 `X-Internal-Api-Key`도 수집 대상이 아님을 확인) |
| job_outbox·Kafka | 키가 실리지 않는다(5장). 시험으로 요청 JSON에 키가 없음을 확인한다 |
| job-shell `error_message` | 저장 전에 키 모양(`sk-…`, `sk-ant-…`)을 가린다. job-shell은 backend 담당이라 이 이슈에서 함께 한다 |
| ai 로그 | #988에서 SDK 예외 문구를 가린다. #983의 Claude 연결은 API 오류 본문만 남기고 `sk-…`를 가린다 |
| 화면 | password 입력, 저장 후 비움, store·localStorage에 두지 않음(#987) |

## 8. 결정 기록

### D1. 키는 작업 요청에 싣지 않고, ai가 내부 API로 받는다 [결정, 2026-12-16]

- **문제**: 처음에는 "작업 요청에 복호화한 키를 실어 보낸다"로 정했다. job-shell SQLite에 요청 본문이 남지 않는다고 봤기 때문이다. 하지만 research는 요청을 `job_outbox.payload`에 넣고 보낸 뒤에도 지우지 않으며(`markSent`), Kafka 요청 토픽은 7일·DLQ는 30일 보관한다. 키를 실으면 평문 키가 DB와 Kafka에 남는다.
- **선택지**: (A) 요청에 설정 버전만, ai가 research 내부 API로 키를 받음 / (B) 요청에 KMS 암호문, ai가 KMS로 직접 복호화 / (C) 요청에 평문(처음 결정)
- **결정**: (A)
- **이유**: 복호화가 research 한곳에만 있고 KMS 권한도 research 전용으로 둘 수 있다. (B)는 agent·ingestion-worker에도 KMS 권한이 필요한데, 지금 여러 서비스가 `s3-access` 서비스 계정을 함께 써서 권한이 넓게 퍼진다. (C)는 평문 저장이라 버린다.
- **대가**: 키 원문을 돌려주는 내부 API가 생긴다. 4.2·D6으로 막는다.

### D2. KMS로 키를 직접 암호화한다(봉투 암호화를 쓰지 않는다) [결정]

- **선택지**: (a) 봉투 암호화(KMS 데이터 키 + AES-256-GCM, #986 본문의 처음 안) / (b) KMS `Encrypt`·`Decrypt`로 직접
- **결정**: (b)
- **이유**: API 키는 수백 바이트라 KMS 직접 암호화 한도(4KB) 안이다. 봉투 암호화는 큰 데이터나 KMS 호출을 줄일 때 이득인데, 키 조회는 ai가 버전별로 캐시해 호출이 드물다. (b)는 직접 짜는 암호 코드(nonce·AAD 관리)가 없어 실수 여지가 적고, EncryptionContext가 AAD 역할을 하며 CloudTrail에 남는다.
- 확인받으면 #986 본문의 "KMS 데이터 키 + AES-256-GCM" 문구를 고친다.

### D3. 설정은 버전으로 쌓고, 키는 따로 둔다 [결정]

- **이유**: 작업 요청이 "어느 설정으로 돌았는지"를 버전으로 가리켜야 키 조회가 일관된다(설정이 바뀌어도 이미 보낸 작업은 그 버전의 키를 쓴다). 결과를 수정하지 않고 쌓는 저장소 원칙과도 맞고, 이력 표를 따로 만들 필요가 없다. 모델만 바꿀 때 키를 다시 암호화하지 않도록 키를 별도 표로 둔다.
- **지킬 것**: 키를 폐기하면(`revoked_at`) 그 키를 가리키는 옛 버전의 작업은 키 조회가 404가 되어 실패한다. 진행 중 작업이 이 때문에 실패할 수 있음을 화면에 알린다(#987).
- **동시 변경(#999 리뷰)**: 모델만 바꾸는 저장과 끄기(키 폐기)가 겹치면, 최신 켠 설정이 폐기된 키를 가리킬 수 있다. 그래서 저장·끄기는 같은 트랜잭션 잠금(`pg_advisory_xact_lock`)으로 한 줄로 세우고, 저장은 처음 읽은 설정 버전이 그대로일 때만 쌓는다(아니면 `409 S005`). 비밀번호 확인(auth)과 KMS 암호화는 잠금을 잡기 전에 트랜잭션 밖에서 한다(외부 호출을 DB 트랜잭션 안에서 기다리지 않는다).

### D4. KMS가 설정되지 않은 환경에서는 관리자 키 등록을 막는다 [결정]

- **선택지**: (a) 막고 env로만 / (b) 로컬 마스터 키(env)로 대신 암호화
- **결정**: (a)
- **이유**: (b)는 운영에서 실수로 켜지면 KMS 없이 키가 저장된다. 로컬 개발은 #983의 env로 충분하다.

### D5. 키 등록·제공자 변경·끄기는 비밀번호를 다시 확인한다 [결정]

- **문제**: 비밀번호는 auth 서비스에만 있다.
- **선택지**: (a) auth에 내부 비밀번호 확인 API를 두고 research가 묻는다 / (b) 최근 로그인(JWT `iat` 5분 안)만 허용
- **결정**: (a)
- **이유**: (b)는 탈취된 새 토큰을 막지 못한다. research는 이미 auth 내부 API(회원 상태 확인, #516)를 부르고 있어 같은 연결을 쓴다. 틀린 비밀번호가 잇따르면 막는 횟수 제한은 auth 로그인과 같은 규칙을 따른다.

### D6. 키 조회 내부 API는 기존 내부 키 + 조회 로그로 막는다 [결정, 2026-12-16 정정]

- **문제**: `INTERNAL_API_KEY` 하나를 모든 내부 호출이 함께 쓴다. 내부 키만으로 막으면 그 키를 가진 어느 서비스든 LLM 키를 꺼낼 수 있다.
- **처음 결정**: 내부 키 + NetworkPolicy(agent·ingestion-worker만) + 조회 로그. **정정**: NetworkPolicy는 파드·포트 단위라 `/internal/v1/ai-settings/{version}/key` 경로만 따로 막을 수 없고, research 8080은 Ingress·canvas 등이 함께 쓴다(#995 리뷰). 그래서 NetworkPolicy 몫은 뺀다.
- **선택지**: (a) 기존 내부 키 + 조회 로그 / (b) 이 API 전용 토큰(Secret 하나 더) / (c) 키 조회 API를 research의 별도 포트로 분리하고 그 포트만 NetworkPolicy로 agent·ingestion-worker에 연다
- **결정**: (a)로 시작한다. 보안 심사에서 요구하거나 클러스터의 NetworkPolicy 집행이 켜지면 (c)를 먼저 검토하고, (b)는 그다음이다.
- **이유**: 외부 Ingress는 `/api`만 research로 보내 `/internal`은 클러스터 밖에서 닿지 않는다. 클러스터 안에서는 내부 키가 있어야 하고, 조회마다 버전·호출한 곳을 로그로 남겨 이상 호출을 찾는다. (c)는 포트·Service·프로브를 하나 더 다뤄야 하고, 지금 클러스터는 NetworkPolicy를 집행하지 않아 당장 효과가 없다. (b)는 Secret이 하나 늘어 배포·교체 부담이 생긴다.

### D7. research가 작업마다 모델 하나를 골라 보낸다 [결정]

- **이유**: 작업 종류와 기능의 짝(5장 표)을 research가 알고 있고, 결과에 "어느 모델로 만들었는지"를 남길 때(#988) research가 이미 그 값을 들고 있게 된다. ai는 받은 모델을 그대로 쓴다.

### D8. 연결 확인은 ai가 한다 [결정]

- **이유**: backend는 LLM을 직접 부르지 않는다(분석·LLM 호출은 ai 담당). research는 관리자 입력을 ai 내부 API(#988 "연결 확인")로 넘기고 결과만 돌려준다. 이 호출에는 키가 실리지만 HTTP로 한 번 가고 outbox·Kafka를 거치지 않는다.

### D9. 설정 오류 문구는 job-shell이 작업 단위로 기억해 먼저 남긴다 [결정, 2026-12-18, #1028]

- **문제**: 키를 받지 못하거나(`LlmKeyError`) 관리자 설정도 env LLM도 없으면(`NO_LLM_MESSAGE`) 원인 문구로 실패시키지만, 파이프라인(카드 구성 `with_message`, 요약·보고서·질문 생성·자기 평가 등)이 LLM 오류를 잡아 자기 문구로 바꿔 던져 사용자에게 "관련 카드를 찾지 못했습니다"처럼 엉뚱한 안내가 나갔다.
- **선택**: `job_shell.llm.report_config_error`로 작업의 contextvar(파이프라인 스레드와 같은 목록)에 기록하고, 실행기는 작업이 실패하면(파이프라인 오류·예상 못 한 예외 모두) 기록된 첫 문구를 먼저 쓴다. 기록하는 곳은 `JobLlm.api_key()`(키 조회 실패)와 agent `llm_provider`(설정 없음) 두 곳이다.
- **버린 대안**: 파이프라인마다 `LlmKeyError`·설정 없음 오류를 다시 던지게 고치기. 고칠 곳이 여러 영역에 흩어져 있고, 새 파이프라인이 생기면 같은 실수가 다시 생긴다.
- 설정 오류가 있었어도 작업이 성공하면(선택 기능만 실패) 그대로 성공으로 둔다.

## 9. 구현 (backend, #986)

| 부분 | 위치 |
|---|---|
| 표 | `V49__create_ai_setting.sql` (`ai_api_key`, `ai_setting`) |
| 기능 패키지 | `research/aisetting`: `AiSettingService`(설정 버전·키 암호화·작업용 설정·키 조회), `AiFeature`(작업 종류 → 기능), 관리자·내부 컨트롤러 |
| KMS | `infra/kms`: `KmsSecretCipher`(키 ID가 있을 때), `DisabledSecretCipher`(없을 때, D4). 설정 `AI_SETTINGS_KMS_KEY_ID`, `AWS_REGION` |
| 비밀번호 재확인 | `infra/auth/HttpPasswordChecker` → auth `POST /internal/v1/users/{id}/password-check`(`auth.md` 10장) |
| 작업 요청 | 요청 레코드에 `llm`(`LlmRef`) 칸. `JobService.queueStartRequest`가 `JobLlmResolver`(= `AiSettingService`)로 채운다. 재무 데이터 적재는 `DataSyncService`가 직접 싣는다 |
| 연결 확인 | `PythonAiClient.testLlm` → 에이전트 `POST /internal/v1/llm/test`(ai 구현 #988, 없으면 "지원하지 않음") |
| 키 가림 | job-shell `_safe_message`가 실패 문구의 `sk-…`를 가린다 |
| 계약·명세 | `ai-contract.md` 2.22, `api-spec.md` 6.2 |

## 10. 다른 영역에 필요한 일

- **auth**(backend): 내부 비밀번호 확인 API(D5). 이 이슈에서 함께 했다(`auth.md` 10장).
- **ai**(#988): 요청의 `llm`을 읽고, 버전으로 키를 받아 캐시, 연결 확인 내부 API. 구현됨(`ai-contract.md` 2.22 "ai 쪽 처리"). agent·ingestion-worker 배포에 `RESEARCH_SERVICE_BASE_URL`이 필요하다(infra).
- **infra**(#989): KMS 키, research 전용 서비스 계정, `AI_SETTINGS_KMS_KEY_ID` env, agent·ingestion-worker로 들어오는 NetworkPolicy(#995). 키 조회 API 쪽 NetworkPolicy는 경로 단위로 할 수 없어 두지 않는다(D6).
- **frontend**(#987): 화면. API 명세는 구현 뒤 #987에 코멘트로 남긴다.
