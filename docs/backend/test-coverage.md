# research 테스트 커버리지

> 작성자 : 윤혜정

> research 서비스의 테스트 커버리지를 측정한 결과와 다시 재는 방법을 적는다. 이슈 #478 기준.
> 수치는 측정할 때마다 달라진다. 다시 재면 2장의 측정 정보와 함께 고친다.

## 1. 요약

- 테스트 394개가 모두 통과했다(실패·에러·건너뜀 0, 테스트 클래스 51개).
- 라인 커버리지 **93.3%**, 분기 커버리지 **76.7%**다.
- 가장 낮은 곳은 외부 연동(`infra`)의 분기 커버리지(66.9%)다. 대부분 외부 서버 오류·응답 형식 오류를 처리하는 분기다(4장).
- 규칙 시나리오(기준 시점 필터, 판이 없을 때 다른 판으로 되돌리지 않음)는 테스트로 확인하고 있다(5장).

## 2. 측정 정보

| 항목 | 값 |
|---|---|
| 측정일 | 2026-12-07 |
| 커밋 | `d47227b` (develop) |
| 대상 | `services/research` (`./gradlew :research:test`) |
| 도구 | Gradle JaCoCo 플러그인(Gradle 기본 버전), init script로 붙임(3장) |
| 실행 환경 | macOS, JDK 21, Docker 29 (Testcontainers PostgreSQL) |
| 소요 시간 | 약 1분 |

## 3. 측정 방법

저장소 빌드 파일에는 JaCoCo가 없다. 빌드 파일을 바꾸지 않고, 저장소 밖에 init script를 두고 붙여서 잰다.

1. Docker를 켠다. research 테스트는 Testcontainers로 PostgreSQL을 띄운다.
2. 저장소 밖(예: 임시 폴더)에 `jacoco.init.gradle`을 만든다.

   ```groovy
   allprojects {
     if (name in ['research', 'auth', 'canvas']) {
       apply plugin: 'jacoco'
       afterEvaluate {
         tasks.named('jacocoTestReport') { reports { xml.required = true; csv.required = true; html.required = true } }
         tasks.named('test') { finalizedBy 'jacocoTestReport' }
       }
     }
   }
   ```

3. 저장소 루트에서 실행한다.

   ```bash
   ./gradlew :research:clean :research:test --init-script <경로>/jacoco.init.gradle --no-daemon
   ```

4. 결과는 `services/research/build/reports/jacoco/test/`에 생긴다. `html/index.html`은 브라우저로 보고, `jacocoTestReport.csv`는 패키지·클래스별 수치를 합칠 때 쓴다.

auth·canvas도 같은 방법으로 `:auth:test`, `:canvas:test`를 돌리면 잴 수 있다. 이번에는 재지 않았다.

## 4. 결과

### 4.1 패키지별

괄호는 (실행된 수/전체 수)다. 라인은 실행 가능한 줄 기준이다.

| 패키지 | 라인 | 분기 |
|---|---|---|
| analysis | 97.5% (269/276) | 82.8% (111/134) |
| dashboard | 100% (74/74) | 94.8% (55/58) |
| datasync | 90.7% (214/236) | 75.0% (111/148) |
| document | 94.3% (264/280) | 83.9% (94/112) |
| filing | 100% (28/28) | 83.3% (10/12) |
| global | 100% (8/8) | - |
| infra | 90.0% (442/491) | **66.9% (238/356)** |
| job | 92.5% (210/227) | 88.9% (72/81) |
| prediction | 95.5% (193/202) | 76.4% (110/144) |
| (루트, `ResearchApplication`) | 33.3% (1/3) | - |
| **전체** | **93.3% (1,703/1,825)** | **76.7% (801/1,045)** |

`ResearchApplication`은 `main` 메서드라 테스트에서 실행되지 않는 것이 정상이다.

### 4.2 커버리지가 낮은 클래스

20줄 이상인 클래스 중 라인 커버리지가 낮은 순서다.

| 클래스 | 패키지 | 라인 | 분기 | 실행되지 않은 부분 |
|---|---|---|---|---|
| `HttpRetrievalClient` | infra.retrieval | 83.3% | 63.5% | 원문 조각 조회(`documentUnits`)·원문 표 조회(`documentTable`) 호출 전체, 응답 형식 검사 실패 분기, 대기 중 인터럽트 |
| `LocalFileStorage` | infra.storage | 83.3% | 100% | 디스크 쓰기·삭제의 `IOException` 처리 |
| `S3FileStorage` | infra.storage | 85.2% | 50.0% | 임시 파일 쓰기 `IOException`, 임시 파일 정리 실패 분기 |
| `PythonAiClientHttp` | infra.python | 87.2% | 55.6% | 데이터 적재 시작 호출(`startDataSync`), 상태 응답 형식 오류, `RestClientException` 처리 |
| `JobService` | job.service | 88.1% | 87.8% | 시작 요청을 읽지 못하거나 거절·실패를 저장하지 못한 경우의 처리, 보낼 수 없는 작업 종류 예외 |
| `DataSyncService` | datasync.service | 88.9% | 78.6% | 폴링 중 상태 조회 예외, 실패 저장 실패 처리 |
| `DataSyncDocuments` | datasync.service | 91.7% | 73.4% | 일부 입력 검증 분기 |
| `PublicDocumentRegistrar` | document.service | 92.3% | 85.0% | 일부 예외 분기 |
| `PredictionResultHandler` | prediction.service | 92.3% | 76.4% | 일부 결과 검증 분기 |
| `DocumentService` | document.service | 93.4% | 82.4% | 일부 예외 분기 |

## 5. 해석

**외부 연동 분기가 낮은 이유**

- 외부 서버(retrieval, ai, S3)가 오류를 내거나 계약과 다른 응답을 줄 때의 분기가 대부분이다. 정상 응답과 대표 오류는 테스트하고, 나머지 오류 분기는 비어 있다.
- `HttpRetrievalClient`의 원문 조각·원문 표 조회는 HTTP 클라이언트 단에서 한 번도 호출되지 않는다. 이 두 호출은 원문 조회 API(#436)에서 쓴다. 상위 서비스 테스트는 가짜 클라이언트를 쓰므로, 요청 경로·본문 모양과 응답 검사는 테스트로 확인되지 않는다.
- `PythonAiClientHttp.startDataSync`도 HTTP 단 테스트가 없다. 분석·질문 생성 시작은 테스트가 있다.

**커버리지로 알 수 없는 것**

커버리지는 코드가 실행됐는지만 알려 준다. 규칙을 지키는지는 테스트 내용을 봐야 한다. AGENTS.md 4장의 규칙은 아래 테스트가 확인한다.

| 규칙 | 테스트 |
|---|---|
| 업로드 문서는 기준 시점까지 발행되고 준비가 끝난 것만 분석에 쓴다 | `DocumentServiceTest.분석_허용_업로드_문서는_이_캔버스에서_기준_시점까지_발행되고_준비가_끝난_것이다` |
| 공용 문서는 고른 판에 있고 기준 시점에 유효한 것만 쓴다(정정으로 대체된 것 제외) | `DocumentServiceTest.분석_허용_공용_문서는_고른_판에_들어_있고_기준_시점에_유효한_것이다` |
| 판을 고르지 않으면(`dataVersionId` 없음) 다른 판의 공용 문서로 되돌리지 않는다 | 위 테스트의 마지막 확인 |
| 범위 밖이거나 기준 시점 뒤인 근거는 결과에서 뺀다 | `AnalysisResultHandlerTest.범위_밖이거나_기준_시점_뒤이거나_근거가_없는_것만_빼고_나머지는_그대로_저장한다` |
| 조회 서버의 재무 검색(`client.search`) 응답이 비었거나 계약과 다르면 빈 검색 결과로 바꾸지 않는다 | `HttpRetrievalClientTest.빈_응답이나_틀린_계약은_빈_검색결과로_바꾸지_않는다`. 다른 조회 메서드의 응답 검사는 이 테스트가 확인하지 않는다 |

JPQL 쿼리(`DocumentVersionRepository`의 기준 시점 조건 등)는 JaCoCo가 재지 않는다. 위 테스트들이 실제 PostgreSQL에서 쿼리를 돌려 확인한다.

**테스트로 확인하지 않는 시나리오**

- **판을 골랐는데 기준 시점 필터 결과가 빈 경우:** 위 테스트들은 필터 뒤에 문서가 하나 이상 남는 경우와 판을 고르지 않은 경우만 확인한다. 판을 골랐지만 기준 시점에 맞는 업로드·공용 문서가 하나도 없을 때 전체 문서로 되돌아가지 않는지는 직접 확인하지 않는다.
- 지금 코드(`DocumentService.analysisDocuments`)는 두 쿼리 결과를 합치기만 하고 결과가 비었을 때 다른 쿼리를 부르는 분기가 없다. 그래서 동작은 규칙대로다. 다만 이 시나리오는 커버리지 수치와 상관없이 테스트로 고정되어 있지 않아서, 나중에 폴백이 추가돼도 테스트가 잡지 못한다. 7장의 후속 후보로 둔다.

## 6. 결정 기록 (#478)

### D1. 빌드 파일을 바꾸지 않고 init script로 잰다

| 후보 | 장점 | 단점 |
|---|---|---|
| **A. init script로 붙이기 (선택)** | 저장소 파일을 바꾸지 않는다. 누구나 같은 방법으로 잴 수 있다 | 측정할 때마다 직접 실행해야 한다. 수치가 자동으로 남지 않는다 |
| B. 루트 `build.gradle`에 JaCoCo 추가 | `./gradlew test`만으로 리포트가 생긴다 | 루트 빌드 파일은 infra 담당이라 이 이슈 범위 밖이다 |
| C. CI에서 커버리지 측정·게시 | PR마다 수치 변화를 본다 | B가 먼저 필요하고, 워크플로(`.github/`)도 바꿔야 한다 |

이번에는 현재 수치를 한 번 기록하는 것이 목적이라 A를 골랐다. B·C는 7장의 후속 후보로 둔다.

### D2. 기준 수치는 라인과 분기를 함께 적는다

라인 커버리지만 보면 93%로 충분해 보이지만, 오류 처리 분기가 빠진 곳(`infra`)이 가려진다. 그래서 분기 커버리지도 함께 적는다. 목표 수치(예: 분기 80%)는 정하지 않았다. CI에 넣을 때 함께 정한다.

## 7. 후속 작업 후보

이 이슈에서는 구현하지 않는다. 진행하려면 이슈를 따로 만든다.

- **원문 조회 HTTP 클라이언트 테스트:** `HttpRetrievalClient.documentUnits`·`documentTable`의 요청 경로·본문과 응답 검사를 기존 `HttpRetrievalClientTest` 방식으로 추가한다.
- **빈 필터 결과 테스트:** 판을 골랐지만 기준 시점에 맞는 문서가 없을 때 `analysisDocuments`가 빈 목록을 돌려주는지 `DocumentServiceTest`에 추가한다(5장).
- **외부 연동 오류 분기 테스트:** `PythonAiClientHttp`(`startDataSync`, 응답 형식 오류)와 `S3FileStorage`의 오류 분기를 보강한다.
- **CI 커버리지 측정:** 루트 `build.gradle`에 JaCoCo를 넣고 CI에서 리포트를 남길지 infra 담당과 정한다(D1의 B·C).
- **auth·canvas 측정:** 3장 방법으로 재서 이 문서에 이어 붙인다.
