# Telescope Backend

Spring Boot(Gradle, Java 21) 백엔드. `auth`·`canvas`·`research` 세 서비스로 나뉘며, Gradle 멀티 모듈 루트는 저장소 루트다. 기본 프로파일이 `local`이라 DB 없이는 빌드/기동이 되지 않는다.

## 사전 준비

- JDK 21
- Docker / Docker Compose (로컬 PostgreSQL용)

## 1. 환경변수 설정

저장소 루트(`telescope/`)의 `.env.example`을 복사해 `.env`를 만들고 PostgreSQL·JWT 관련 값을 채운다.

```bash
cp .env.example .env
```

```
# PostgreSQL (로컬 docker compose)
POSTGRES_PORT=5432
POSTGRES_DB=telescope
POSTGRES_USER=telescope
POSTGRES_PASSWORD=원하는값

# 호스트에서 ./gradlew bootRun 할 때 쓰는 데이터소스
SPRING_DATASOURCE_URL=jdbc:postgresql://localhost:5432/telescope
SPRING_DATASOURCE_USERNAME=telescope
SPRING_DATASOURCE_PASSWORD=원하는값

# JWT 서명 키(32바이트 이상 필수, 없으면 기동 실패)
JWT_SECRET=최소-32바이트-이상의-비밀키
```

이미 로컬에서 5432 포트를 쓰는 PostgreSQL이 있다면 `POSTGRES_PORT`와 `SPRING_DATASOURCE_URL`의 포트를 다른 값으로 맞춘다. 첫 관리자 계정을 시드하려면 `ADMIN_EMPLOYEE_NO`·`ADMIN_PASSWORD`(8자 이상)도 채운다.

> 아래 3장의 `source .env`는 값의 `$`·`${...}` 같은 셸 특수문자를 확장한다. `ADMIN_PASSWORD`나 `JWT_SECRET`에 그런 문자가 들어가면 작은따옴표로 감싸(`JWT_SECRET='a$b{c}'`) 원문 그대로 전달되게 한다.

## 2. 로컬 PostgreSQL 띄우기

저장소 루트에서:

```bash
docker compose up -d postgres
```

배포 환경(RDS PostgreSQL 18)과 같은 메이저 버전을 쓴다. Flyway 마이그레이션은 `research` 서비스가 소유하며, 처음 기동할 때 `app` 스키마와 테이블을 만든다.

## 3. 백엔드 실행

`docker compose`는 `.env`를 자동으로 읽지만, `./gradlew`로 직접 실행할 때는 Spring Boot가 `.env`를 자동으로 읽지 않는다. 쉘 환경변수로 먼저 내보낸 뒤 실행한다. 명령은 Gradle 루트인 **저장소 루트**에서 실행한다.

```bash
set -a; source .env; set +a
./gradlew :research:bootRun
```

`auth`·`canvas`도 같은 방식으로 `:auth:bootRun`·`:canvas:bootRun`으로 실행한다(`auth`·`canvas`는 `validate`라 `research`가 먼저 마이그레이션을 끝낸 뒤 떠야 한다). 세 서비스 모두 기본 포트 8080을 쓰므로, 직접 실행해 둘 이상을 동시에 띄울 때는 서비스마다 다른 포트를 `SERVER_PORT`로 지정한다(예: `SERVER_PORT=8081 ./gradlew :auth:bootRun`, `SERVER_PORT=8082 ./gradlew :canvas:bootRun` — `research`의 8080과도 겹치지 않게). 세 서비스를 한꺼번에 띄우려면 컨테이너로:

```bash
docker compose --profile msa up -d
```

IDE(IntelliJ 등)에서 실행한다면 Run Configuration의 Environment variables에 `.env`와 동일한 값을 넣는다.

## 4. 확인

```bash
curl http://localhost:8080/actuator/health
# {"status":"UP"}
```

## 참고

- `spring.profiles.default: local`이라 프로파일을 따로 지정하지 않으면 `local`이 적용되고 PostgreSQL 연결을 시도한다.
- `./gradlew build`, `./gradlew test`는 Testcontainers로 PostgreSQL을 띄워 컨텍스트를 검증하므로 Docker가 떠 있어야 한다.
- 원격 환경에서 다른 프로파일(`SPRING_PROFILES_ACTIVE=...`)을 쓰려면 해당 프로파일의 `application-{profile}.yml`을 추가한다.
