# Kafka 연동 기반 (#213)

> backend가 Kafka를 쓰기 위한 공통 기반이다. 브로커는 인프라가 깔았다(#201, 클러스터 `kafka:9092`, 로컬 `localhost:29092`).
> 첫 사용처는 canvas 다중 파드 실시간 전달(#294, `canvas.md` 11장)이고, 작업 대기열(#214)이 그다음이다.

## 1. 구성

공통 코드는 `libs/backend-common`의 `com.telescope.common.event`에 있다.

| 클래스 | 역할 |
|---|---|
| `EventEnvelope` | 메시지 값(JSON)의 공통 봉투 |
| `EventJson` | 봉투와 JSON 사이 변환. 모르는 필드는 무시 |
| `Topics` | 토픽 이름 규약 |
| `EventPublisher` | 봉투로 이벤트를 보낸다(키·추적 ID 포함) |
| `TraceIdRecordInterceptor` | 받은 메시지의 추적 ID를 처리 동안 로그 문맥에 둔다 |
| `ConditionalOnKafka` | Kafka 주소가 있을 때만 켜는 조건 |
| `KafkaEventAutoConfiguration` | 위 빈과 프로듀서·컨슈머·리스너 기본값(자동 설정) |

## 2. 서비스에서 쓰는 법

1. `build.gradle`에 `implementation 'org.springframework.boot:spring-boot-starter-kafka'`(버전은 Boot가 관리)
2. `application.yml`에 `spring.kafka.bootstrap-servers: ${KAFKA_BOOTSTRAP_SERVERS:}`, 컨슈머가 있으면 `spring.kafka.consumer.group-id`
3. Kafka를 쓰는 빈·리스너 설정에 `@ConditionalOnKafka`를 붙인다. **붙이지 않으면 주소가 없을 때 리스너가 빈 주소로 연결하려다 기동이 멈춘다**(테스트로 확인).
4. 보낼 때는 `EventPublisher.publish(topic, key, eventType, eventVersion, payload)`, 받을 때는 `@KafkaListener`로 문자열을 받아 `EventJson.read(value)`
5. 토픽은 앱이 만들지 않는다. 인프라가 토픽 자동 생성을 꺼 두었으므로(`KAFKA_AUTO_CREATE_TOPICS_ENABLE=false`) 토픽 매니페스트를 infra에 요청한다.
6. 배포 환경변수 `KAFKA_BOOTSTRAP_SERVERS`(클러스터 `kafka:9092`)를 infra에 요청한다. 없으면 그 서비스는 Kafka 없이 뜬다.

지금 Kafka를 쓰는 서비스는 canvas다(#294, 파드 간 실시간 중계 `telescope.canvas.realtime`). 모든 파드가 모든 메시지를 받아야 해서 파드마다 다른 컨슈머 그룹을 쓰고, 지난 메시지는 읽지 않도록 그 리스너만 `auto.offset.reset=latest`로 덮어쓴다(`canvas.md` 11.1 M3). 작업 대기열(#214)처럼 한 파드만 가져가는 사용처는 서비스 공통 그룹을 쓴다.

## 3. 메시지 규약

**봉투** (값, JSON)

```json
{
  "eventId": "8f1c…(UUID)",
  "eventType": "job.requested",
  "eventVersion": 1,
  "occurredAt": "2026-12-01T00:00:00Z",
  "traceId": "요청의 X-Request-ID",
  "payload": { }
}
```

| 필드 | 규칙 |
|---|---|
| `eventId` | 메시지 하나의 UUID. 받는 쪽이 같은 메시지를 두 번 처리하지 않는 데 쓴다 |
| `eventType` | 무슨 일인지. 한 토픽 안에서 메시지 종류를 가른다 |
| `eventVersion` | `payload` 모양의 버전(1부터). 필드를 **더할 때는 올리지 않는다**(받는 쪽이 모르는 필드를 무시). 지우거나 뜻을 바꿀 때만 올린다 |
| `occurredAt` | 일이 일어난 시각(UTC, ISO-8601 문자열) |
| `traceId` | 보낸 쪽 요청의 추적 ID. 요청 밖(스케줄러 등)이면 새로 만든다 |
| `payload` | 이벤트 내용 |

- **키**: 순서를 지킬 대상의 식별자(예: 작업 번호). 같은 키는 같은 파티션에 들어가 보낸 순서대로 처리된다. 비어 있으면 보내지 않는다.
- **토픽 이름**: `telescope.<도메인>.<이벤트>`(예: `telescope.job.requested`). 도메인·이벤트는 영문 소문자로 시작하고 소문자·숫자·하이픈만 쓴다. `Topics.of(...)`로 만든다.
- **레코드 헤더** `traceId`: 봉투의 `traceId`와 같은 값. 봉투를 열지 않고도 추적할 수 있게 한다.

## 4. 기본값

자동 설정이 서비스 설정(`spring.kafka.*`)보다 우선해서 넣는다. 서비스마다 다르게 두지 않으려는 것이다.

| 대상 | 값 | 이유 |
|---|---|---|
| 프로듀서 | `enable.idempotence=true`, `acks=all` | 재시도해도 같은 메시지가 두 번 쌓이지 않고, 브로커가 받았다고 확인한 뒤 끝난다 |
| 프로듀서·컨슈머 | 키·값 문자열 직렬화 | 값은 `EventJson`이 봉투 JSON으로 바꾼다 |
| 컨슈머 | `enable.auto.commit=false` | 받기만 하고 처리하기 전의 메시지가 시간에 따라 커밋되지 않는다. 커밋은 리스너 컨테이너가 처리 뒤에 한다(아래 `RECORD`) |
| 컨슈머 | `auto.offset.reset=earliest` | 새 그룹은 처음부터 읽는다. 그룹이 생기기 전에 쌓인 메시지를 놓치지 않는다 |
| 리스너 컨테이너 | `AckMode.RECORD` | 메시지 하나를 처리한 뒤 커밋한다. 처리 중 죽으면 그 메시지를 다시 받는다 |
| 리스너 | `TraceIdRecordInterceptor` | 처리 동안 로그의 `requestId`가 보낸 쪽과 같다. 서비스가 다른 인터셉터를 두면 그것을 쓴다 |

- **지표**: Actuator가 있으면 Boot가 클라이언트 지표를 붙인다(`kafka.producer.*`, `kafka.consumer.*`, 컨슈머 지연 `kafka.consumer.fetch.manager.records.lag*`). 테스트로 확인했다.
- **다시 받는 메시지**: `RECORD` 커밋이어도 처리 뒤 커밋 전에 죽으면 같은 메시지를 다시 받는다(최소 한 번). 받는 쪽은 `eventId`나 대상 상태로 중복을 거른다.
- **처리에 계속 실패하는 메시지는 건너뛴다(지금 한계)**: 리스너가 예외를 던지면 spring-kafka 기본 오류 처리(`DefaultErrorHandler`)가 잠깐 쉬며 몇 번 다시 시도한 뒤, 그 메시지를 로그로 남기고 **건너뛴다**. 다음 메시지로 넘어가며 그 위치도 커밋되므로, 이 메시지는 다시 오지 않는다. 즉 "커밋하지 않는다"는 처리 중 죽은 경우에만 맞다. 실패한 메시지를 보존하려면 DLQ나 별도 오류 처리기가 필요하고, 첫 사용처(#214)에서 정한다(8장).

## 5. 로컬 실행

- `docker compose up kafka`로 브로커를 띄우고 서비스에 `KAFKA_BOOTSTRAP_SERVERS=localhost:29092`를 준다.
- 토픽은 직접 만든다: `docker compose exec kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9092 --create --topic telescope.<도메인>.<이벤트> --partitions 3`

## 6. 결정 기록

### K1. 공통 코드는 backend-common에 두고, Kafka 의존성은 쓰는 서비스만 넣는다

| 후보 | 판단 |
|---|---|
| **(a) backend-common은 `compileOnly`, 쓰는 서비스가 starter를 넣는다. 자동 설정은 클래스가 있을 때만 켜진다** (선택) | 규약·기본값은 한곳에 있고, Kafka를 쓰지 않는 서비스(auth 등)에는 의존성이 들어가지 않는다 |
| (b) backend-common이 starter를 `api`로 넣는다 | 모든 서비스에 Kafka 클라이언트와 자동 설정이 들어간다. 쓰지 않는 auth도 영향을 받는다 |
| (c) 서비스마다 따로 만든다 | 봉투·기본값이 서비스마다 달라질 수 있다 |

### K2. 주소가 비어 있으면 Kafka 없이 뜬다 (`@ConditionalOnKafka`)

- 서비스는 `spring.kafka.bootstrap-servers: ${KAFKA_BOOTSTRAP_SERVERS:}`로 받는다. 환경변수가 없으면 빈 문자열이다.
- Boot의 `@ConditionalOnProperty`는 빈 문자열도 "켜짐"으로 본다. 그래서 공백이 아닌지 보는 조건을 따로 뒀다.
- 주소는 `KafkaProperties`처럼 목록으로 묶어 읽는다. 쉼표로 이은 문자열과 YAML 목록(`bootstrap-servers[0]` 키만 생기고 부모 키는 없다) 모두 켜진다. 공백이 아닌 주소가 하나도 없으면 꺼진다(PR #272 리뷰).
- Boot의 Kafka 자동 설정 자체는 그대로 켜지지만, 연결은 실제로 보내거나 받을 때만 한다. 공통 빈(발행기·인터셉터)과 서비스의 리스너가 꺼져 있으면 연결하지 않는다.

### K3. 값은 봉투 JSON 문자열로 직접 변환한다

| 후보 | 판단 |
|---|---|
| **(a) 문자열 직렬화 + `EventJson`(Jackson)으로 봉투 변환** (선택) | 형식이 봉투 하나로 정해지고, job-shell(Python) 같은 다른 언어 소비자도 JSON만 읽으면 된다. 모르는 필드 무시를 한곳에서 보장한다 |
| (b) Spring Kafka의 JSON 직렬화기 | 자바 타입 헤더에 기대는 기본 동작이 다른 언어 소비자와 맞지 않고, 설정이 서비스마다 흩어진다 |
| (c) Avro 등 스키마 레지스트리 | 인프라(레지스트리)가 더 필요하다. 지금 규모에는 과하다 |

### K4. 기본값은 서비스 설정보다 우선한다

- 멱등·`acks=all`은 Kafka 3 이상의 기본값이기도 하지만, 명시해서 서비스 설정으로 꺼지지 않게 했다. 커밋 방식과 새 그룹의 시작 위치도 같다.

### K5. 메시지 하나를 처리한 뒤 커밋한다 (`AckMode.RECORD`)

| 후보 | 판단 |
|---|---|
| **(a) `RECORD`** (선택) | 처리 중 죽으면 그 메시지 하나만 다시 받는다. 첫 사용처인 작업 대기열(#214)은 메시지 하나가 오래 걸리는 작업이라 맞다 |
| (b) `BATCH`(spring-kafka 기본) | 한 번에 받은 묶음이 다 끝나야 커밋해, 긴 작업 중 죽으면 이미 끝난 것까지 다시 받는다 |
| (c) 자동 커밋 | 처리하지 않은 메시지가 커밋될 수 있다 |

### K6. 추적 ID는 기존 `X-Request-ID`를 헤더와 봉투로 넘긴다

| 후보 | 판단 |
|---|---|
| **(a) 지금 요청의 `requestId`(MDC)를 헤더·봉투에 싣고, 받는 쪽은 처리 동안 같은 MDC에 둔다** (선택) | HTTP 호출(`RequestIdInterceptor`)과 같은 ID로 로그가 이어진다. 의존성 추가가 없다 |
| (b) Micrometer Tracing(분산 추적) | 의존성과 수집기 설정이 더 필요하다. 추적 백엔드를 정할 때 다시 본다 |

### K7. Kafka 장애는 readiness에 넣지 않는다

- Boot 4.1은 Kafka 상태 점검(health indicator)을 두지 않고, 이 기반도 더하지 않았다.
- 넣으면 Kafka가 잠깐 끊겨도 모든 파드가 트래픽에서 빠져, Kafka와 무관한 HTTP API까지 막힌다. 클라이언트는 다시 연결하고, 보내야 할 것은 아웃박스(#214)가 쌓아 두었다가 보낸다.
- 대신 지표(컨슈머 지연)와 로그로 본다.

### K8. 토픽은 앱이 만들지 않는다

- 인프라가 브로커의 토픽 자동 생성을 꺼 두었다. 앱이 `NewTopic`으로 만들면 파티션 수·보관 기간 같은 운영 값이 코드와 인프라 두 곳에 생긴다. 토픽 매니페스트는 첫 사용처(#214)에서 infra와 맞춘다.

## 7. 테스트

| 테스트 | 확인하는 것 |
|---|---|
| `TopicsTest` | 이름 규약, 잘못된 이름 거절, 도메인·이벤트가 `null`이면 거절(문자열 `"null"`은 받음) |
| `KafkaConfiguredConditionTest` | 주소가 없음·빈 값·공백·빈 목록이면 끄고, 쉼표 문자열·YAML 목록이면 켠다 |
| `EventJsonTest` | 봉투 쓰기·읽기, 모르는 필드 무시(봉투·내용 모두), 시각은 ISO 문자열 |
| `KafkaEventIntegrationTest` | 실제 브로커(Testcontainers, 인프라와 같은 `apache/kafka:3.9.0`): 같은 키는 순서대로 도착, 봉투 필드와 추적 ID 헤더, 리스너 처리 중 로그 문맥의 추적 ID, 멱등 프로듀서·수동 커밋·`earliest`·`RECORD`, 클라이언트 지표(컨슈머 지연) |
| `KafkaDisabledTest` | 주소가 빈 값이거나 없으면 발행기·인터셉터가 생기지 않고 앱이 뜬다 |

- **Testcontainers와 Kafka 3.9**: Testcontainers 2.0.5의 `KafkaContainer`는 KRaft 컨트롤러 리스너를 `0.0.0.0`에 묶는데, Kafka 3.9는 그 광고 주소를 거절해 컨테이너가 종료한다. 테스트는 컨트롤러 리스너만 컨테이너 안 `localhost`에 묶도록 설정을 덮어쓴다(단일 브로커라 영향 없음). Testcontainers가 고쳐지면 지운다.
- **테스트 속성**: Testcontainers의 `@ServiceConnection`은 연결 정보 빈만 만들고 `spring.kafka.bootstrap-servers` 속성은 채우지 않아 `@ConditionalOnKafka`가 꺼진다. 그래서 `@DynamicPropertySource`로 주소를 속성에 넣는다.

## 8. 다시 볼 것

| 항목 | 지금 | 다시 볼 시점 |
|---|---|---|
| 실패 메시지 재시도·DLQ | 없음. 기본 오류 처리가 몇 번 다시 시도한 뒤 로그만 남기고 건너뛴다(4장) | 작업 대기열(#214). 설계 초안은 `job-queue.md` Q7(재시도·DLQ) |
| 아웃박스 | 없음 | #214. 설계 초안은 `job-queue.md` Q3 |
| 분산 추적(Micrometer Tracing) | 요청 ID만 전달 | 추적 백엔드를 정할 때 |
| 브로커 대수 | 1대, 복제본 1(2026-12-09 결정, 시연 단계). 앱은 `acks=all`·멱등이라 브로커가 늘어도 코드를 바꾸지 않는다 | 사내 운영 투입, 작업 종류를 Kafka로 켤 때 등. 늘릴 때와 고칠 곳은 `job-queue.md` 11장 |
| 보안(SASL/TLS) 설정 | 없음(클러스터 내부 평문) | 고객사 설치를 준비할 때(`job-queue.md` 11.3) |
| 서비스 테스트용 공통 Kafka 컨테이너 설정(testFixtures) | 없음. backend-common과 canvas(#294) 테스트가 같은 컨테이너 설정(컨트롤러 리스너 덮어쓰기)을 각자 둔다 | 세 번째 사용처가 생길 때 testFixtures로 옮긴다 |
