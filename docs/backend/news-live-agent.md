# stella 카드 구성의 네이버 뉴스 찾기와 적재 전 기사 쓰기 (#735)

> 상태: **설계, 일부 구현**. L1~L4는 owner가 정했다(2026-12-10). D1~D8은 아래 진행 표대로 구현 중이다.
> 구현된 부분은 계약 문서(`ai-contract.md` 2.13.1, `api-spec.md` 7.3·기사 열기)에 옮겼다. 아직 구현되지 않은 부분은 이 문서가 기준이다.

| 제안 | 이슈 · PR | 상태(2026-12-10) |
|---|---|---|
| 내부 검색 정렬·기준 시점(D6 바탕) | #733 · PR #736 | 머지 |
| D3·D4 고르기 응답 발행일, 고른 기사 읽기 | #758 · PR #762, #753 · PR #761(고를 때 시각 고정) | 머지 |
| D1·D6 retrieval MCP `search_news_live` | #756 · PR #764 | 머지(배포 설정 `INGEST_SERVICE_BASE_URL` 포함) |
| D7 적재 전 기사 열기 | #760 · PR #768 | 머지 |
| D5 retrieval `get_news_articles` 이어 찾기 | #753 · PR #774 | 머지 |
| L1·L3·D2 카드 구성 Agent가 네이버 도구를 쓰고 결과 카드에 `source`·`item` | #765 · PR #793 | 머지 |
| D2·D3 research 카드 구성 결과 고르기·기준 시점 재확인 | #759 · PR #776 | 머지(결과 카드에 `source`·`company`·`item`, #765와 맞춤) |
| D7 적재 전 기사 썸네일 | #777(고른 기사 읽기 `image_url`) · PR #780, #778(기사 열기 `img`) · PR #781 | 머지 |
| 뉴스 카드 "적재 전" 표시 | #771 | 하지 않음(썸네일을 실어 적재 전후 화면이 같아짐, #778) |
| D9 실시간 검색 결과 썸네일 조회(검색과 분리) | #820(ingestion-worker 함수), #821(job-shell·research API) | 구현(아래 D9) |

## 1. 배경

- stella(카드 구성 Agent)는 판(DuckDB)에 적재된 뉴스만 찾는다(retrieval `search_news`, #611).
- 배포 판의 뉴스는 수집을 시작한 날 이후분뿐이다(2026-12-10 확인: SKT 2026-11-26~, 과거 시드 미적재 #732).
  - 예: "SKT 해킹 사태로 영업이익이 감소한 원인과 관련 뉴스를 찾아 연결해줘" → 2025년 기사가 판에 없어 보고서·손익계산서만 연결됨
- 사용자가 무엇을 물을지 미리 알 수 없어, 적재(매일 03:00)만으로는 "지금 묻는 과거 사건"을 채울 수 없다.
- 네이버 뉴스 검색은 기간 인자가 없지만, 관련도순(`sort=sim`)으로 사건 낱말을 찾으면 과거 기사도 앞에 나온다(#733에서 내부 검색에 정렬·기준 시점 필터를 더함).

목표: stella가 판에 없는 뉴스를 네이버로 찾아 캔버스에 연결하고, 그 카드를 **고르자마자** 요약·애널리스트 Agent의 근거로 쓴다. 고른 기사는 새벽 적재 때 판에 들어간다.

## 2. 지금 구조 (2026-12-10)

| 부르는 쪽 | 받는 쪽 | 무엇 |
|---|---|---|
| research | ingestion-worker(job-shell 내부 경로) | 실시간 검색 `live-search`(정렬·기준 시점 #733), 고르기 `pins` |
| agent | retrieval(MCP 도구) | 판 조회 전부. 범위(기준 시점·허용 문서·판)는 `X-Scope-*` 헤더로만 받는다 |
| 새벽 적재 | ingestion-worker 원본 폴더 | `raw/news_selected/`(고른 기사)를 판에 넣는다 |

- **agent는 ingestion-worker에 연결돼 있지 않다**(주소·키 설정 없음). 네이버 키와 원본 폴더는 ingestion-worker에만 있다.
- 고른 기사의 기사 ID는 기사 주소 키다. 적재 뒤 판의 기사 ID와 같다.

## 3. 흐름

### 3.1 stella 카드 구성

1. 카드 구성 Agent가 판의 뉴스를 찾는다(`search_news`, 지금 그대로).
2. 판에 없거나 사건과 맞는 기사가 부족하면 `search_news_live`(관련도순)로 네이버를 찾는다(L1: 두 도구를 열어 두고 Agent가 판단).
   - 기준 시점 이후 기사는 서버가 뺀다(D6).
3. Agent는 고른 기사를 뉴스 카드로 결과에 싣는다. 네이버에서 찾은 기사는 `source: "live"`와 네이버 원본 항목(`item`)을 함께 싣는다(D2).
4. research가 결과를 저장할 때 네이버 기사를 **고르기로 저장**하고, 저장 결과의 발행일로 기준 시점을 다시 확인한다(D2·D3).
5. 캔버스에 뉴스 카드(`docId: news:{기사 ID}`)가 놓인다. 판에 아직 없으면 고른 원본으로 열린다. 썸네일도 고를 때 받은 원문 페이지로 보여 적재 전후 화면이 같다(D7).

### 3.2 요약·애널리스트 Agent

1. Agent는 지금처럼 retrieval `get_news_articles`로 기사를 읽는다.
2. 판에 없는 기사는 retrieval이 **고른 기사 읽기 경로**로 한 번 더 찾는다(D4·D5). 기준 시점은 같은 범위 헤더로 거른다.
3. 찾으면 판 기사와 같은 모양으로 돌려주고 `pending: true`를 붙인다. Agent는 **바로 근거로 쓴다**(L2).
4. 거기에도 없거나 기준 시점 뒤면 `missing` → 지금처럼 `NEWS_NOT_FOUND`로 건너뛴다.

### 3.3 새벽 적재

- 지금 그대로다. `raw/news_selected/`의 원본이 판에 들어간다(`docs/ai/news-market-loading.md` 8장).
- 기사 ID가 같아 캔버스 카드는 그대로이고, 그 뒤로는 판에서 읽힌다(retrieval이 고른 기사 읽기 경로까지 가지 않음).

## 4. 결정

### 4.1 정한 것 (owner, 2026-12-10)

| # | 정할 것 | 선택과 이유 | 버린 대안 |
|---|---|---|---|
| L1 | 언제 네이버를 부르나 | **두 도구를 열어 두고 Agent가 판단** — 판 먼저, 없거나 부족하면 네이버(지침). 조건부 폴백이 아닌 정식 근거 출처로 두고, 기준 시점은 어느 쪽이든 서버가 강제한다 | 판 0건일 때만 코드가 자동 호출: 관련성 낮은 판 기사 1건에 막혀 네이버를 못 부름 |
| L2 | 적재 전 기사를 근거로 쓰나 | **고르자마자 쓰고, 새벽 적재 때 판에 포함** | 적재 뒤부터: stella로 놓은 카드를 바로 요약하면 빠짐 · 고르면 뉴스만 바로 다시 적재: 몇 분 대기 · research가 payload에 본문을 실음: research가 뉴스 본문을 다루고 payload가 커짐 |
| L3 | 호출량·시간 | 질문당 네이버 검색 1~2회, 고르기 최대 3건(뉴스 카드 상한과 같게). 카드 구성 시간 상한(300초) 안 | 상한 없음: 네이버 일일 호출량·작업 시간 위험 |
| L4 | "필터가 비면 전체로 되돌아가는 폴백 금지"(루트 `AGENTS.md` 4장)와의 관계 | **해당하지 않는다 [결정, owner 2026-12-10]** — D5(판에 없는 ID만 고른 원본에서 이어 찾기)와 L1의 네이버 도구는 요청한 기사 ID나 사용자 질의의 결과만, 같은 기준 시점 안에서 찾는다. 허용 범위가 넓어지지 않는다. 조건: (1) 대상이 요청한 기사 ID 또는 질의 결과, (2) 기준 시점 필터를 서버가 똑같이 강제(retrieval 범위 헤더 · job-shell `asOfDate`), (3) 고르지 않은 다른 문서 · 다른 판으로 대신 찾지 않음. 하나라도 어기면 금지된 폴백이다 | 금지된 폴백으로 봄: 판에 없는 과거 사건 기사를 근거로 쓸 길이 없다(L2와 충돌) |

### 4.2 정할 것 [제안]

| # | 정할 것 | 추천과 이유 | 다른 안 |
|---|---|---|---|
| D1 | Agent가 네이버·고른 기사에 닿는 길 | **(b) retrieval MCP 도구가 ingestion-worker 내부 경로를 대신 부른다.** 기준 시점이 이미 범위 헤더(`X-Scope-As-Of-Date`)로 강제되고, Agent는 지금처럼 retrieval만 본다(agent에 ingestion-worker 주소·키를 새로 두지 않음). retrieval은 검색·읽기만 하고 저장하지 않는다(읽기 전용 유지) | (a) agent가 ingestion-worker를 직접 부름: 기준 시점을 도구 인자로 넘기게 되고(LLM이 범위를 정하는 구조), 연결 설정이 하나 더 생김 |
| D2 | 누가 고르기(저장)를 하나 | **research가 카드 구성 결과를 저장할 때.** Agent 결과의 뉴스 카드에 `source: "live"`와 `item`(네이버 원본)을 싣고, research가 사용자 고르기와 같은 경로(`NewsLiveClient.pin`)로 저장한다. 쓰기는 backend 경로에만 있고, item 칸 타입·주소·목록 언론사 검사가 사용자 고르기와 같다. 로그에는 실행을 요청한 사용자와 카드 구성 실행 번호를 남긴다 | Agent 도구가 바로 저장: retrieval이나 agent에 쓰기 권한이 생기고, 결과가 버려져도(검증 실패) 원본이 남음 |
| D3 | 네이버 기사의 기준 시점 재확인 | **고르기 응답에 서버가 계산한 발행일(`publishedDate`)을 더하고, research는 그 값으로 ≤ 기준 시점을 본다.** 넘으면 그 카드만 뺀다(저장된 원본은 다음 적재에 들어가도 해가 없음) | Agent가 보낸 발행일을 믿음: 기준 시점을 서버가 보장하지 못함(루트 `AGENTS.md` 4장) |
| D4 | 고른 기사 읽기 경로 | **job-shell `POST /internal/v1/news/pins/lookup` `{ articleIds, asOfDate? }` → `{ articles, missing }`.** 모양은 retrieval `get_news_articles`와 같다. 발행일·본문은 **적재(`loaders/news.py` `articles`)와 같은 규칙**으로 만든다: 고를 때 정해 원본에 남긴 발행 시각(원문 페이지 시각, 못 받았으면 네이버 `pubDate`)을 적재와 읽기가 같은 함수(`loaders.news.selected_articles`)로 쓰므로 **적재 전후로 발행일이 같다**(#753). `asOfDate`를 주면 발행일 > 기준 시점은 `missing` | 기사 하나씩 `GET`: 요약은 여러 기사를 한 번에 읽어 호출이 늘어남 |
| D5 | 요약·애널리스트가 적재 전 기사를 읽는 길 | **retrieval `get_news_articles`가 판의 `missing`만 D4로 한 번 더 찾는다.** 결과에 `pending: true`. Agent 코드는 거의 그대로다. 범위는 넓어지지 않는다(요청한 기사 ID만, 같은 기준 시점). "필터가 비면 전체로 되돌아가는 폴백"(루트 `AGENTS.md` 4장)과 다르다는 점을 결정 기록에 남긴다 | Agent가 `missing`을 보고 별도 도구를 부름: 요약·애널리스트 둘 다 고쳐야 하고 빠뜨리기 쉬움 |
| D6 | 카드 구성 네이버 검색 도구 | **retrieval MCP `search_news_live(corp_code, query, sort="sim")`.** 내부적으로 `live-search`를 `asOfDate`(범위 헤더)와 함께 부른다(#733). 결과는 카드 모양 + `item`. 한 작업의 호출 수는 retrieval이 센다(L3) | 카드 구성 Agent 안에서만 네이버를 부름: D1(a)와 같은 문제 |
| D7 | 적재 전 기사 열기(화면) | **research `GET /api/v1/documents/news:{id}`가 판에 없으면 D4(기준 시점 없이)로 찾아 `pending: true`로 준다.** 썸네일(`img`)은 고를 때 받은 원문 페이지의 썸네일(`og:image` → `twitter:image` → JSON-LD `image` 순, D4 `image_url`)를 실어 적재 전후가 같다(#778). 그래서 화면은 "적재 전"을 따로 표시하지 않는다(#771 하지 않음, `document.md` N10). 고른 적 없는 기사는 지금처럼 `404 C002` | 적재 전에는 열지 않음: stella가 놓은 카드가 열리지 않아 사용자가 확인할 수 없음 |
| D8 | 같은 기사를 여러 사람·여러 번 고름 | **지금 그대로.** 같은 원본을 덮어쓰고 같은 기사 ID다(#693 N5) | — |
| D9 | 실시간 검색 결과 카드의 썸네일 | **검색과 분리해 따로 받는다.** 검색(`GET /api/v1/news/live`)은 네이버 응답만 쓰고 썸네일을 넣지 않는다(네이버 응답에 썸네일이 없어, 넣으려면 30건의 원문 페이지를 기다려 목록이 늦어진다). 화면이 검색 결과를 먼저 보여 준 뒤 `POST /api/v1/news/live/thumbnails`로 썸네일을 받아 채운다. 썸네일 값은 D7·D4와 같은 `og:image` → `twitter:image` → JSON-LD `image`. 이미 받아 둔 원문 페이지가 있으면 쓰고, 없으면 그 자리에서 받되 저장하지 않는다(고르기와 달리 raw에 남기지 않는다. 검색 결과는 아직 고른 기사가 아니다) | 검색 응답에 끼움: 목록이 원문 30건을 기다려 느려짐(D7과 달리 검색은 고른 기사가 아니라 캐시·저장이 없다) |

**D9 SSRF·실패 처리 [결정, 2026-12-10, #821]**

- **SSRF 두 겹**: ① research가 http(s)이고 호스트 이름이 공개 도메인 모양인 주소만 ingestion-worker로 넘긴다(IP 리터럴·localhost·`.local`·`.internal`(끝의 점을 뗀 뒤 비교)·사용자정보(`user@host`)·단일 이름·다른 스킴은 거른다). **주소 문자열만 보는 검사라 DNS를 풀어 사설 IP인지 확인하지는 않는다.** 공개 도메인처럼 보이지만 사설 IP로 풀리는 이름은 ②가 막는다(목록 언론사 도메인만 받으므로). ② ingestion-worker가 목록 언론사(`publisher_for_url`)만 최종으로 받아 온다. 언론사 도메인 목록은 `news_sources.json`(ingestion-worker)에만 두고 research에 복제하지 않는다(#799 회사 정의 일원화와 같은 뜻) — 그래서 research는 "공개 도메인 모양"까지만 막고, 실제로 받아 올 곳(정확한 언론사)은 ingestion-worker가 정하는 역할 분담이다. 버린 대안: research에서 DNS를 풀어 사설 IP를 거름(research가 푼 IP와 ingestion-worker가 실제로 접속하는 IP가 다를 수 있어 완전하지 않고, ②가 이미 언론사 도메인만 받음). 거른 주소는 `imageUrl: null`.
- **빈도 제한은 요청마다 센다**: 걸러진 뒤 넘길 주소가 없어도(거부된 주소만 보낸 요청) 사용자별 1분 20번에 센다. 거부된 주소만 보내 제한을 피하지 못하게.
- **실패·시간 초과 → 모두 `null`(오류 아님)**: 썸네일이 없어도 목록은 쓸 수 있어야 한다. ingestion-worker 호출이 실패하거나 시간을 넘기면 research가 오류(`D002`)를 올리지 않고 `imageUrl`을 모두 `null`로 돌려준다. 버린 대안: 검색처럼 `D002`로 올리기(썸네일 때문에 목록 전체가 막혀 더 나쁨).
- **기본값(실측 전 임시)**: 조회 상한 50개, 사용자별 1분 20번(research). ingestion-worker 동시 8·제한 10초·캐시 500개·600초(`news-market-loading.md` 8장). 전환·부하를 보고 조정한다.

## 5. 계약 초안

### 5.1 카드 구성 결과의 네이버 기사 카드 (agent → research)

```json
{ "kind": "news", "articleId": "news:2226f8ed482eee86", "source": "live", "company": "SKT",
  "item": { "title": "…", "originallink": "https://…", "link": "https://n.news.naver.com/…", "pubDate": "Tue, 22 Apr 2025 09:00:00 +0900", "description": "…" },
  "reason": "…" }
```

- 판의 기사는 지금처럼 `source` 없이 `articleId`·`publishedDate`만 싣는다(#611).
- research는 `source: "live"`면 `item`으로 고르기를 하고(D2), 응답의 `articleId`·`publishedDate`로 카드를 만든다(D3). Agent가 보낸 `articleId`와 다르면 응답 값을 쓴다.
- `company`는 고르기에 쓰는 회사(짧은 이름)다. 없거나 모르는 회사면 그 카드는 빠진다. 고르기는 저장 트랜잭션 밖의 준비 단계에서 하고, 한 결과에서 3장까지다(#759, `card-plan.md` P9-2).

### 5.2 고르기 응답에 발행일 (job-shell `POST /internal/v1/news/pins`)

- 지금: `200 { articleId, selectedFile, page }`
- 추가: `publishedDate`(`YYYY-MM-DD`, KST, 적재와 같은 규칙. 알 수 없으면 `null` → research는 그 카드를 뺀다)

### 5.3 고른 기사 읽기 (job-shell `POST /internal/v1/news/pins/lookup`)

```json
// 요청
{ "articleIds": ["2226f8ed482eee86"], "asOfDate": "2025-06-30" }
// 응답 200
{ "articles": [ { "article_id": "2226f8ed482eee86", "title": "…", "publisher": "…", "published_date": "2025-04-22",
                  "url": "https://…", "description": "…", "body_text": "…", "image_url": "https://…", "corp_codes": ["00159023"],
                  "cite": "[news:2226f8ed482eee86]", "requested_ids": ["2226f8ed482eee86"] } ],
  "missing": [] }
```

- 칸 이름은 retrieval `get_news_articles`(snake_case)와 같다. retrieval이 그대로 섞어 돌려줄 수 있게 한다.
- `body_text`는 원문 페이지를 받았으면 본문, 못 받았으면 `null`(요약은 제목·요약으로 쓴다).
- `image_url`은 원문 페이지의 썸네일이다(#777). `og:image` → `twitter:image` → JSON-LD `image` 순으로 찾고(적재와 같은 값), 원문 페이지를 못 받았거나 이미지가 없으면 `null`. retrieval `get_news_articles`에는 없는 칸이라 화면 기사 열기(research, D7)만 쓰고, retrieval은 섞을 때 뺀다.
- 고른 적 없는 ID·기준 시점 뒤 기사는 `missing`.

### 5.4 retrieval 도구 (ai)

- `search_news_live(corp_code, query, sort="sim", limit=10)` → `{ articles: [ { article_id, title, publisher, published_date, url, description, cite, item } ] }`. 범위 헤더의 기준 시점으로 `live-search`를 부른다.
- `get_news_articles`: 판의 `missing`을 D4로 한 번 더 찾고, 찾은 기사에 `pending: true`.

### 5.5 화면 (research → frontend)

- `GET /api/v1/documents/news:{id}`: 판에 없고 고른 원본이 있으면 지금 `Doc` 모양 + `pending: true`. `img`는 고른 기사 읽기의 `image_url`(없으면 `null`, #778).

## 6. 담당과 하위 이슈 (안)

| 영역 | 할 일 |
|---|---|
| backend (job-shell) | 고르기 응답에 `publishedDate`(5.2), 고른 기사 읽기 경로(5.3) |
| backend (research) | 카드 구성 결과의 네이버 기사 카드 고르기·기준 시점 재확인(5.1, D2·D3), 적재 전 기사 열기(5.5, D7) |
| ai (retrieval) | `search_news_live` 도구, `get_news_articles`의 적재 전 기사 찾기(5.4, D5·D6) |
| ai (카드 구성 Agent) | 두 도구를 쓰는 지침(L1), 결과 카드에 `source`·`item`(5.1) |
| ai (적재) | 고른 기사 읽기 경로가 쓸 발행일·본문 함수가 적재와 같은지(D4) |
| frontend | 열기 화면(5.5). 뉴스 카드 "적재 전" 표시는 하지 않는다(#771, D7) |

순서: backend(5.2·5.3) → ai(retrieval 5.4) → ai(카드 구성)·backend(research 5.1·5.5) → frontend.

## 7. 열린 질문 (ai 팀과)

1. D1·D6: retrieval이 ingestion-worker를 부르는 것(읽기만)에 동의하는지. retrieval의 호출 상한(L3)을 어디서 셀지.
2. 카드 구성 지침: 사용자가 "뉴스"를 명시하면 공시가 있어도 뉴스를 최소 1장 찾을지. 사건 낱말을 바꿔 가며 찾을지.
3. 관련도순 결과의 무관한 옛 기사를 거르는 기준(제목·요약에 회사명과 사건 낱말이 함께 있을 때만 등).
4. ~~D4: 적재의 발행일·본문 규칙을 고른 기사 읽기 경로에서 같은 함수로 쓸 수 있는지~~ → **해결(적재 담당 답변, 2026-12-10).** 적재는 원문 페이지 시각 → 출처 순위(고른 원본 → 네이버 → 시드, `RANK`)로 발행일을 정한다. 고른 원본의 `pubDate`는 원문 페이지 시각이 없을 때만 쓰이고 시드보다 앞선다. 다만 고를 때 원문 페이지를 못 받고 새벽 적재 때 받으면 발행일이 네이버 시각에서 원문 페이지 시각으로 바뀔 수 있어, 고를 때 발행 시각을 원본에 고정하고 적재·읽기가 그 값을 먼저 쓰게 고쳤다(#753).
5. ~~시드(#732)와 고른 기사가 같은 기사일 때 ID가 합쳐지는지~~ → **해결(같은 답변).** 하나의 기사로 합쳐진다. 주소가 있는 항목(고른 원본)을 먼저 처리해 주소 키로 기사 ID를 만든다. 시드는 적재 때 원문 주소를 찾고, 찾으면 같은 주소 키라 같은 기사가 된다. 못 찾으면 언론사·제목·발행일(앞뒤 하루)이 같은 기사의 ID를 쓰고, 제목으로 만든 임시 ID는 `news.article_alias`에 남아 이어진다. 출처 기록(`news.article_source`)에는 두 출처가 모두 남는다. 그래서 캔버스의 적재 전 카드(`news:{주소 키}`)는 시드가 들어와도 그대로 열린다.
