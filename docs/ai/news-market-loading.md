# 뉴스·시세·기업개황 적재 명세 (#322)

통신 4사(SKT `00159023`, KT `00190321`, LG유플러스 `00231363`, SK브로드밴드 `00243988`)의 뉴스, 일별 시세, 기업개황을
수집·적재한다. 공시·IR 적재(`document-loading.md`)와 같은 배치 안에서 돌고, 결과는 같은 DuckDB 판 파일에 들어간다.

## 1. 원칙

- 적재는 정보가 가장 많은 원본 상태로 한다. 원본 필드를 버리거나 자르지 않고, 원본 파일 위치를 행마다 남긴다.
- 캔버스는 적재된 원본 필드를 그대로 보여 준다(제목·언론사·발행 시각·요약·썸네일·원문 링크·본문).
- 예측모델 입력 모양으로 바꾸는 일(시세 → `price_history`, 외국인 비율, 업종 코드 자릿수, 청크 가리기 등)은 적재에서 하지 않는다.
  예측 파이프라인에 들어갈 때나 사용자가 입력 자료를 고를 때 따로 바꾼다(후속 이슈).
- 뉴스는 임베딩하지 않는다. 발행 시점과 낱말로만 조회한다.
- 기사의 회사는 수집할 때 쓴 검색어(회사명)로 정한다. 본문 낱말로 회사를 판별하지 않는다. 관련성은 거르지 않고, 사용자가 캔버스에서 보고 고른다.
- 언론사는 설정 파일(`collectors/news_sources.json`)에 있는 곳만 적재한다.

## 2. 출처

| 출처 | 쓰는 곳 | 닿는 범위 | 원본 위치(`data/raw/` 아래) |
|---|---|---|---|
| 네이버 뉴스 검색(NAVER API HUB) | 최근 기사, 실시간 검색, 시드 기사의 원문 주소 찾기 | 검색어당 최신 1,000건(KT는 약 이틀치) | `naver_news/<회사>/<수집시각>_q<n>_p<쪽>.json`, `news_link/<회사>/<키>.json` |
| 과거 시드(JSONL) | 과거 기사. 예전에 모아 둔 구글 뉴스 결과 | 2021-01 ~ 2026-08 (KT 1,274건, LG유플러스 566건, SKT 550건). SK브로드밴드는 비상장이라 종목 시드에 없어, 구글 뉴스 RSS에서 "SK브로드밴드"로 1주씩(2020-12-01 ~ 2026-10-28) 모은 기사 중 제목에 회사 이름이 든 965건을 `news_seed/skb_news_seed.jsonl`로 더한다(#843) | `news_seed/*.jsonl` (직접 넣는다) |
| 언론사 원문 페이지 | 본문·썸네일·기자·정확한 발행 시각 | 목록 언론사만 | `news_page/<주소 키>.html.gz` |
| 사용자가 고른 기사 | 실시간 검색에서 고른 것 | | `news_selected/<주소 키>.json` |
| 네이버 금융 일별 시세 | 종목 3개 + KOSPI | 2019-01-01부터 | `stock_price/<종목>/<수집시각>.txt` |
| OpenDART 기업개황 | 회사 4곳 | | `dart_company/<회사>/<수집시각>.json` |

- 시드 줄의 회사는 `corp_code`가 있으면 그 값을, 없으면 종목코드(`stock_code`·`item_code`)를 `news_sources.json`으로 바꾼 값을 쓴다. 적재 요청에 회사 목록이 오면 그 회사의 종목코드도 더한다(#913, 같은 종목코드면 요청 값). 둘 다 없으면 버린다.
- **대상 회사 정보(#904)**: 적재 요청에 회사 목록(#902, `ai-contract.md` 2.13 `companies`)이 오면, 네이버 뉴스 검색어는 그 회사의 `news_queries`(비면 정식 이름 `name`), 시세 종목은 그 회사의 `stock_code`(비상장이면 지수만)를 쓴다. 회사 목록이 없으면(예전 backend) 지금처럼 `collectors/news_sources.json`을 쓴다. 지금 4곳은 두 값이 같아 수집 결과가 같다. 실시간 검색·고르기(`news_live`)와 시드 회사 찾기도 요청의 회사 정보를 쓴다(#913, 아래).
- **시드 회사 찾기(#913)**: 수집 배치의 원문 주소 찾기·원문 받기(`news_pages.resolve_links`·`fetch_pages`)와 적재의 뉴스 단계(`loaders/news.load`)가 `stock_codes`(종목코드 → 고유번호)를 받아 `news_sources.json`의 대응에 더한다. 수집은 그 회사의 `stock_code`, 적재는 판의 대상 회사 목록 전체다. 뉴스 단계 지문에는 `news_sources.json`과 **다른** 종목코드만 넣어, 지금 4곳만이면 지문이 예전과 같다(다시 만들지 않음). 새 회사는 대상 고유번호 목록이 바뀌어 어차피 다시 만든다.
- **애널리스트 리포트(`collectors/naver_research.py`)는 적재 배치에 연결하지 않는다(#913 결정).** 판에 넣는 적재기가 없고(화면 카드 `ar`도 서버 미적재), 네이버 증권 robots가 모두 막혀 있어 팀 결정으로 평가에서만 접근을 줄여 쓰며(`agent-evaluation.md`), Chrome(selenium)이 필요해 수집 서버 이미지와 적재 시간·CPU가 늘어난다. 지금처럼 따로 돌리고, 대상 종목은 실행 인자(`python -m collectors.naver_research 종목코드 ...`)로 준다.
- 모든 원본 옆에 `.meta.json`(요청 주소·검색어·수집 시각·sha256·`file`)을 둔다.
- 공식 RSS는 쓰지 않는다. 일반 경제·IT 피드라 회사를 붙이려면 낱말 판별이 필요해서다.
- 네이버 키 이름: 환경변수 `NAVER_API_KEY_ID`, `NAVER_API_KEY`. 로컬은 저장소 루트 `.env`의 `X-NCP-APIGW-API-KEY-ID`,
  `X-NCP-APIGW-API-KEY`도 읽는다. 예전 개발자센터 주소(`openapi.naver.com`)와 키는 쓰지 않는다.
  배포에서는 `infra/k8s/ingestion-worker.yaml`이 `ai-server-secrets`의 같은 이름 키를 읽는다(`optional: true`). 키가 없으면 네이버 수집과
  원문 주소 찾기가 `{"skipped": "no_credentials"}`로 건너뛰어, 기사가 원문 주소·본문 없이 시드 것만 남는다.

## 3. 수집 순서와 상한

`collectors.sync.collect`가 회사마다 공시·IR 다음에 부른다. 단계마다 실패해도 다음 단계와 다음 회사로 넘어가고, 못 받은 것은 다음 실행에서 이어 받는다.

| 순서 | 함수 | 한 번 실행 상한 |
|---|---|---|
| 1 | `dart_company.fetch` | 마지막 확인 후 30일 지났을 때만 요청. 직전 수집본과 같으면 새 파일 없이 확인 시각만 남김 |
| 2 | `stock_price.collect` (종목 + KOSPI) | 직전 수집본과 응답이 같으면 저장 안 함. 시세 표로 읽히지 않거나 행이 없는 응답은 저장 안 함 |
| 3 | `naver_news.collect_corp` | 검색어당 10쪽(1,000건). 새 항목이 없는 쪽은 저장 안 함. 직전 실행이 끝까지 갔으면 이미 받은 항목에 닿을 때 멈추고, 중간에 끊겼으면 10쪽 끝까지 다시 훑음 |
| 4 | `news_pages.resolve_links` | 네이버 제목 검색 500회(실패 포함). 실패한 검색은 `failed`로 세고 다음 실행에서 다시 찾음 |
| 5 | `news_pages.fetch_pages` | 원문 500쪽. robots.txt를 지키고, 실패는 3번까지 다시 시도 |

- robots.txt는 수집기 User-Agent로, 시간 제한(20초)을 두고 받는다. 규칙이 막을 때만 영구히 건너뛴다(`robots: "disallow"`).
  robots.txt가 401·403·5xx이거나 연결이 안 되면 일시 실패로 보고(`error: "robots_unavailable"`) 시도 횟수에 넣는다.
  그 밖의 4xx는 robots.txt가 없는 것으로 본다. robots.txt 판단은 배치마다 새로 읽는다.
- 리다이렉트는 옮겨 가는 주소마다 http(s)·목록 언론사·robots.txt를 다시 확인하고, 하나라도 어긋나면 그 주소의 실패(`error: "RedirectBlocked"`)로 남긴다.
  응답은 5MB까지만 받고 넘으면 실패(`error: "PageTooLarge"`)로 남긴다.
- 네이버 수집은 검색어마다 실행이 끝나면 `naver_news/<회사>/<시각>_q<번호>.done.json`을 남긴다. 다음 실행은 이것으로 직전 실행이 끝까지 갔는지 본다.
- 원문 주소에 한글·공백이 있으면 요청할 때만 퍼센트 인코딩한다(저장 키는 원래 주소). 요청 단계의 어떤 오류도 그 주소 하나의 실패로 남고 다음 주소로 넘어간다.
- 읽을 수 없는 원본 파일(깨진 JSON)은 건너뛰고 `stats["news"]["unreadable_raw"]`에 경로를 남긴다.

- 구글 뉴스 RSS 기간 수집은 뺐다(#484). 기간 조건(`after:`·`before:`)이 듣지 않아 기간 창마다 같은 기사 100건이 돌아왔고
  (배포 원본 기준 SKT 기간 창 58개, 5,800건 중 서로 다른 기사 132건), 창을 쪼개며 같은 결과를 받다가 호출 제한으로 끝났다.
  이미 받아 둔 `google_news/` 원본은 읽지 않는다. 과거 기사는 시드로 채운다.
- 원문 주소 찾기: 시드 기사는 링크가 구글 리다이렉트라서, 제목으로 네이버를 검색해 정규화한 제목이 같고 언론사 도메인이
  같고 발행 시각이 이틀 안인 결과의 `originallink`를 쓴다. 표본 12건 중 6건이 바로 맞았고, 따옴표 모양 차이를 정규화해 더 맞춘다.
  못 찾으면 원문 주소 없이 제목·언론사·발행 시각·구글 링크로 적재한다.
- 구글 내부 API로 리다이렉트를 푸는 방법은 쓰지 않는다.

## 4. 언론사 범위

`news_sources.json`의 `publishers`(이름·묶음·도메인·이름 변형)와 `exclude_domains`(스포츠 하위 도메인)로 정한다.

| 묶음 | 언론사 |
|---|---|
| 종합일간 | 조선일보, 중앙일보, 동아일보, 한국일보, 경향신문, 한겨레, 국민일보, 서울신문, 세계일보, 문화일보 |
| 방송 | KBS, MBC, SBS, YTN, 연합뉴스TV |
| 종편 | TV조선, 채널A, JTBC, MBN |
| 통신사 | 연합뉴스, 뉴시스, 뉴스1 |
| 경제지 | 매일경제, 한국경제, 서울경제, 머니투데이, 이데일리, 파이낸셜뉴스, 아주경제, 헤럴드경제, 조선비즈 |
| IT·통신 전문지 | 전자신문, 디지털타임스, 지디넷코리아, 아이뉴스24, 디지털데일리, IT조선, 디일렉 |

- 도메인은 가장 긴 것부터 맞춘다(`biz.chosun.com` → 조선비즈, `it.chosun.com` → IT조선, `chosun.com` → 조선일보).
- 시드 원본처럼 주소가 없으면 언론사 이름(`aliases` 포함)이 정확히 같을 때만 맞춘다.
- 기업 뉴스룸(SK텔레콤 뉴스룸 등), 스포츠지, 지역지는 들어가지 않는다.

## 5. 기사 묶기

- 기사 ID(`article_id`): 원문 주소를 정규화(https, `www.` 제거, 끝 `/` 제거, `utm_*` 제거, `#` 제거)한 값의 sha256 앞 16자.
  실시간 검색 카드와 선택 기사도 같은 ID를 쓴다.
- 원문 주소가 없는 기사는 (언론사, 정규화한 제목, KST 발행일)로 같은 기사를 찾는다. 발행일은 그날, 전날, 다음날 순으로 본다
  (구글 시각이 언론사 시각과 몇 시간 달라 자정을 넘는 경우). 없으면 (언론사, 제목, 그날)의 sha256 앞 16자를 ID로 쓴다.
- 주소 없는 기사의 ID는 임시다. 나중 배치에서 원문 주소를 찾으면 ID가 주소 키로 바뀌고, 예전 ID는 `news.article_alias`에
  새 ID로 남는다. 조회 쪽은 ID가 `news.article`에 없으면 `news.article_alias`로 한 번 더 찾는다.
- 원본 항목은 `news.article_source`에 남는다(어느 파일의 몇 번째 항목인지, 원래 제목·요약·링크·발행 시각 문자열). 같은 항목이
  여러 수집본에 있으면 가장 늦게 받은 것 한 줄만 둔다. 원본 파일은 모두 남아 있다.
- 발행 시각은 고른 원본에 고정한 시각 → 원문 페이지 → 네이버·시드 순으로 고른다. 원문 페이지 시각은 시·분과 시간대가 모두 있을 때만 쓴다.
  규칙은 `loaders/news.py` `published_at` 한 곳에 있고, 적재·고르기·고른 기사 읽기(8장)가 같이 쓴다(#753).
  발행 시각이 전혀 없는 기사는 적재하지 않는다(`no_time`).

## 6. 적재 테이블

판 DuckDB에 들어간다. 배치마다 표를 비우고 원본 전체로 다시 채운다. 시각은 UTC `TIMESTAMP`이고, 날짜 필터용
`published_date`만 KST 날짜다(retrieval에 `pytz`가 없어 `TIMESTAMPTZ`를 쓰지 않는다).

`news.article` (기사 하나에 한 행)

| 열 | 설명 |
|---|---|
| `article_id` | 5장 |
| `url` | 원문 주소. 못 찾았으면 null |
| `publisher`, `publisher_group` | 설정 파일의 이름과 묶음 키(`daily`, `broadcast`, `cable`, `wire`, `economy`, `it`) |
| `published_at`, `published_date`, `modified_at` | UTC 시각, KST 날짜, 원문 페이지의 수정 시각 |
| `title`, `description` | 태그를 벗긴 제목, 네이버 요약(시드는 원문 페이지 `og:description`) |
| `body_text` | 원문 페이지 본문(문단은 줄바꿈). 못 받았으면 null |
| `image_url`, `author` | `og:image`, 기자 |
| `naver_link`, `google_link` | 네이버·구글 쪽 링크 |
| `page_file`, `page_status` | 원문 HTML 위치, `saved`·`unparsed`(받았지만 읽기 실패)·`failed`·`disallowed`·`none` |
| `page_title`, `page_description`, `site_name`, `canonical_url` | 원문 페이지 메타 태그 값 그대로 |
| `final_url`, `content_type`, `page_sha256` | 원문 받을 때 리다이렉트 뒤 주소, 응답 형식, 원문 해시 |

`news.article_corp` (`article_id`, `corp_code`, `queries`): 어느 회사 검색어로 나왔는지. 한 기사가 여러 회사에 걸릴 수 있다.

`news.article_alias` (`alias_id`, `article_id`): 예전 임시 ID → 지금 ID(5장).

`news.article_source`: 원본 항목 하나에 한 행. `source`(`naver`·`seed`·`selected`), `corp_code`, `query`, `raw_file`,
`raw_index`, `title_raw`, `description_raw`, `link_raw`, `pub_raw`, `source_name`, `source_url`, `collected_at`.

`market.company`: 기업개황 필드 전체(`corp_code`, `corp_name`, `stock_code`, `induty_code`, `acc_mt` 등 17개)와 응답 원문 `raw_json`,
가장 늦은 수집본의 `source_file`, `collected_at`.

`market.price_daily` (`symbol`, `trade_date`): 원본 열 그대로. `날짜`·`시가`·`고가`·`저가`·`종가`·`거래량`·`외국인소진율`을
`trade_date`·`open`·`high`·`low`·`close`·`volume`·`foreign_exhaustion_rate`로 두고, 모르는 열은 `extra_json`에 넣는다.
같은 날짜가 여러 수집본에 있으면 가장 늦게 받은 값을 쓰고 `source_file`, `collected_at`을 남긴다. KOSPI도 같은 표다(`symbol='KOSPI'`).
숫자 열에 숫자가 아닌 값이 오면 null로 두고 원래 값을 `extra_json`에 넣는다. 읽을 수 없는 수집본은 건너뛰고 `stats["market"]["bad_files"]`에 남긴다.

`market.target_company` (`corp_code`, #904): 판을 만들 때의 **대상 회사 목록**. `short_name`(화면·데이터 키, 예: `SKB`), `name`(정식 이름, 예: `SK브로드밴드`), `stock_code`(비상장이면 null), `news_queries`(`VARCHAR[]`), `position`(목록 순서). 적재 요청의 회사 목록 순서대로 넣고(같은 고유번호가 두 번 오면 첫 항목만), 요청에 목록이 없으면 `news_sources.json`의 회사 중 이번 대상을 설정 순서대로 넣는다. 표가 있는 판은 그때의 목록이 남아, retrieval이 그 판을 읽을 때 그 판의 회사 목록으로 읽는다(#904 (B), PR #910).

- 이 표는 **시세 단계(market)의 일부**다. 시세 단계 입력 지문에 이 목록을 넣어(`stages.fingerprints(..., targets)`), 회사 이름·종목코드·검색어만 바뀌어도 시세 단계를 다시 만들어 표를 갱신한다. 시세를 건너뛰는 날은 지난 판의 표를 그대로 옮긴다(`stages.CARRY`). 규칙 판을 `market-1` → `market-2`로 올려, 배포 뒤 첫 적재에서 시세 단계가 한 번 다시 만들어진다(만드는 시세 데이터는 같다). **표는 배포 뒤 시세 단계를 만든 판부터 생긴다.** 배포 전에 만든 판과 시세 단계가 실패한 판(`market.load`가 스키마 생성까지 되돌리고 판은 `{"error": ...}`만 남긴 채 쓰임)에는 표가 없다. retrieval은 표가 없는 판을 만나면 지금 고정 목록(`services/retrieval/stores/companies.py`)으로 읽는다(PR #910).
- `foreign_exhaustion_rate`는 외국인 **소진율**(한도 대비)이다. 보유 비중이 아니다. 모델이 어느 값을 쓰는지는 변환 단계에서 맞춘다.
- 업종 코드는 DART 값 그대로(KT `612`)다. 모델 입력의 자릿수는 변환 단계에서 맞춘다.

## 7. 원문 본문 추출

언론사마다 규칙을 두지 않는다. 문자셋(HTTP 헤더 → `<meta charset>` → UTF-8 → CP949)을 정하고, 메타 태그(`og:*`, `article:*`)와
JSON-LD를 읽은 뒤, 본문은 `itemprop="articleBody"`가 있으면 그것, 없으면 메뉴·머리·꼬리·옆 영역을 빼고 바로 아래 문단 글이
가장 긴 요소를 쓴다. 원문 HTML이 비었거나 읽다 실패하면 그 기사만 `page_status='unparsed'`가 되고 적재는 계속된다.

2026-12-04 언론사 17곳 표본: `og:image` 17곳, 발행 시각 16곳, 본문 15곳이 맞게 나왔다.

| 한계 | 내용 |
|---|---|
| robots.txt로 막힘 | MBC. 본문·썸네일 없이 제목·요약·링크만 남는다 |
| 접근 거부 | 한겨레(robots.txt·기사 모두 403). 3번 시도 후 `failed`로 남는다 |
| 본문을 못 잡음 | 뉴스1(본문이 스크립트 데이터 안에 있음), 뉴시스(앞뒤에 등록 시각·저작권 문구가 붙음) |

한국경제·매일경제·서울경제는 처음 표본에서 막힌 것으로 나왔지만, 파이썬 기본 User-Agent로 robots.txt를 받아 403이 난 것을
"전부 막음"으로 읽은 탓이었다. 수집기 User-Agent로 받으면 200이고 기사 주소를 허용한다(2026-12-04 확인).

원문 HTML을 그대로 보관하므로 추출 방식을 바꾸면 다시 받지 않고 다음 적재에서 반영된다.

## 8. 실시간 검색과 기사 고르기

`collectors/news_live.py`. job-shell 동기 내부 경로(`POST /internal/v1/news/live-search`·`/pins`, `docs/backend/ai-contract.md` 2.13.1)가 ingestion-worker에서 부르고, research가 화면 API(`GET /api/v1/news/live`, `POST /api/v1/news/live/pins`, #686·#687)를 둔다. 고르기의 `raw_dir`는 `DATASYNC_DATA_DIR/raw`다.

- `search(query, corp_code, display=30)`: 네이버 검색 결과를 목록 언론사만 남겨 문서 카드(`kind: "news"`) 배열로 돌려준다. 저장하지 않는다.
  카드마다 네이버 원본 항목을 `raw`에 같이 넣는다.
- `pin(item, corp_code, query, raw_dir=...)`: 사용자가 고른 기사 원본을 `news_selected/`에 저장하고 원문 페이지를 받는다. 판에는 다음 적재 배치에서 들어간다.
  - `item`은 `search`가 준 카드 그대로(또는 그 `raw`)를 넘긴다. 저장되는 것은 `raw`(네이버 원본)다.
  - `corp_code`는 `news_sources.json`에 있는 회사여야 한다. 회사 없는 고르기는 받지 않는다. 단 `company`(#913, research가 회사 표에서 보낸 `short_name`·`name`)가 있으면 설정에 없는 회사도 받는다. `search`도 `company`를 받으면 카드의 `company`를 그 짧은 이름으로 채운다.
  - 기사 주소는 http(s)이고 목록 언론사 도메인이어야 한다. 아니면 저장하지 않고 `ValueError`.
  - `raw_dir`는 기본값이 없다. 부르는 쪽이 배치와 같은 원본 폴더(`DATASYNC_DATA_DIR/raw`, 배포에서는 `/work/raw`)를 넘겨야 한다.
  - 고를 때 발행 시각을 정해 원본의 `published_at`에 남긴다(원문 페이지를 받았으면 그 시각, 못 받았으면 네이버 `pubDate`).
    적재는 이 값을 원문 페이지보다 먼저 쓴다. 고를 때 원문 페이지를 못 받고 새벽 적재 때 받아도 발행일이 바뀌지 않아, 적재 전후로
    기준 시점 판단이 같다(#735 L2). 같은 기사를 다시 골라도 처음 정한 시각을 그대로 둔다.
  - 돌려주는 값: `articleId`, `selectedFile`, `page`(원문 페이지 결과), `publishedDate`(KST 날짜, 알 수 없으면 `null`).
- `thumbnails(urls, raw_dir, ...)`: 실시간 검색 결과 카드에 보일 썸네일을 원문 페이지에서 찾아 `{주소: 썸네일 주소|null}`로 돌려준다(#820). `search`는 네이버 응답에 썸네일이 없어 카드에 넣지 못하므로, 화면이 검색 뒤 따로 부른다(검색 응답을 늦추지 않으려고 분리).
  - 썸네일 값은 `og:image` → `twitter:image` → JSON-LD `image` 순으로 고르며(적재·고른 기사 읽기와 같은 `parse.page_fields`), 없으면 `null`이다.
  - 목록 언론사(`publisher_for_url`) 기사만 받는다. 목록 밖 주소는 받지 않고 `null`.
  - robots.txt를 지킨다. 불허거나 확인 불가(`_allowed`가 `False`·`None`)면 받지 않고 `null`.
  - **이미 받아 둔 원문 페이지(`news_page/`)가 있으면 네트워크 없이 그 파일에서 읽는다.** 없을 때만 새로 받되, 고르기(`pin`)와 달리 raw에 저장하지 않는다(검색 결과는 아직 고른 기사가 아니다).
  - 메모리 캐시(`{주소: 썸네일|null}`, 프로세스 안에서만)를 둬 같은 주소를 되풀이해 받지 않는다.
  - 동시 처리·전체 제한 시간을 둔다. 제한 시간을 넘긴 주소는 `null`(카드가 썸네일만 비고 뜬다).
  - 기본값(결정, 실측 전 임시): 동시 `THUMBNAIL_WORKERS=8`, 제한 시간 `THUMBNAIL_DEADLINE_SECONDS=10s`, 캐시 `THUMBNAIL_CACHE_MAX=500`개·`THUMBNAIL_CACHE_TTL_SECONDS=600s`. 대안으로 (a) 캐시 없이 매번 받기 — 같은 검색 반복 시 원문 서버에 부담, (b) 검색 때 함께 받기 — 검색 응답이 느려짐을 버렸다. 전환·부하 측정 뒤 값을 조정한다.
- `loaders.news.selected_articles(raw_dir, article_ids, as_of)`: 판에 아직 없는 고른 기사를 원본에서 읽는다. 적재와 같은 함수로
  발행일·본문을 만들고, 모양은 retrieval `get_news_articles`와 같다. 여기에 화면 기사 열기용 썸네일 `image_url`(원문 페이지의
  `og:image` → `twitter:image` → JSON-LD `image` 순, 적재 열과 같은 값. 못 받았거나 이미지가 없으면 `null`)을 더한다(#777). 고른 원본이 없거나 기사 ID 모양이 아니거나 발행일 > `as_of`면
  `missing`이다. job-shell 고른 기사 읽기 경로(`POST /internal/v1/news/pins/lookup`, `docs/backend/news-live-agent.md` D4)가 부른다.

## 9. 배치 결과

- `loaders.sync.load`가 잠정실적 다음에 `stats["market"]`, `stats["news"]`를 남긴다. ChromaDB와 임베딩 모델이 없어도 돈다.
- 뉴스는 `documentList`(backend 문서 등록)에 올리지 않는다.
- 실패는 `stats["market"]["error"]`, `stats["news"]["error"]`에만 남는다. job-shell이 `failedSteps`를 정해진 4단계로만 받기 때문이다.

`stats["news"]` 키: `raw_items`, `unreadable_raw`(경로 목록), `outside_publishers`, `no_time`, `unresolved`, `unparsed_pages`,
`articles`, `with_body`, `corp_links`, `sources`, `aliases`. `stats["market"]` 키: `companies`, `symbols`, `price_rows`, `bad_files`.

수집 쪽 `collected[<회사>]["news"]`의 `naver`·`links`가 `{"skipped": "no_credentials"}`이면 네이버 키가 빠진 것이다.

## 10. 검증 (2026-12-04, 로컬)

- 단위 테스트: `collectors`(48), `parsers`, `loaders`(24) 모두 통과(새 테스트 `test_news_market_collect.py` 23개,
  `test_news_market.py` 15개, `test_news_market_load.py` 7개).
- 표본 실행(KT, 구글 요청 5회, 제목 검색 10회, 원문 10쪽, 시드 `news_legacy.jsonl`):
  원본 항목 2,725개 → 목록 밖 언론사 866개 제외 → 기사 1,581건. 시세는 KT·KOSPI 2019-01-02 ~ 2026-12-04 각 1,946일.
- 알려진 점: `KT` 검색어는 "KT 대전인재개발원"처럼
  회사가 장소로만 나오는 기사도 가져온다(거르지 않음).
- 빈 구간: 시드가 끝나는 2026-08 중순부터 네이버가 닿는 시점(회사별 2026-10-28 ~ 12-03)까지는 받을 출처가 없다.
  네이버 검색은 최신 1,000건까지만 주고 기간 인자가 없다.
- 시드 기사의 원문 주소 찾기는 회사당 배치마다 500건까지라, 주소와 본문이 다 붙으려면 배치가 2~3번 지나야 한다.
