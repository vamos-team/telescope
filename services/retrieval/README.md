# retrieval

읽기 전용 조회 서비스. DuckDB·Chroma·파일 저장소는 retrieval만 열고, retrieval은 다른 서비스를 부르지 않는다.
어느 데이터 판·어떤 범위를 쓸지는 부르는 쪽이 요청에 실어 보낸다.

```
main.py                 앱 조립: lifespan, 두 입구, /health
auth.py  config.py  errors.py
screen/                 /internal/v1  화면용 HTTP (backend research). 범위는 요청 본문
  router.py
agent_mcp/              /mcp          agent용 MCP (FastMCP). 범위는 X-Scope-* 헤더
  server.py               FastMCP 생성, 도구 등록(전부 읽기 전용), 마운트
  deps.py                 헤더 → 범위, 범위 → 빌린 판 (도구에 주입)
  schemas.py              도구 응답 모델
  middleware.py           조회 오류 → 도구 오류
  http.py                 내부 API 키, 동시 처리 상한
  tools/__init__.py       도구 목록(TOOLS)
  tools/*.py              도구 하나에 파일 하나
stores/                 저장소별 조회 코드. 두 입구가 같이 쓴다
  companies.py            DART 고유번호 ↔ 회사 이름. 판의 대상 회사 표(market.target_company, #904)를 읽고, 없으면 고정 목록
  duckdb/                 공시 재무 수치 판: version.py(판 열기·캐시), tables·metrics·grid·search,
                          doc_tables.py(공용 문서 원문 표, doc 스키마)
  chroma/documents.py     문서 조각 벡터 검색
  files/prepared.py       올린 자료 준비 결과 읽기
viz/                    공통 시각화 스펙(ChartSpec v1)과 회사 재무 프리셋. 두 입구가 같이 쓴다
```

## agent용 MCP (`/mcp`)

streamable HTTP, stateless. agent는 작업마다 아래 헤더를 붙인 클라이언트를 만든다.

| 헤더 | |
|---|---|
| `X-Internal-Api-Key` | 필수. 틀리면 401 |
| `X-Scope-Job-Id` | 필수 |
| `X-Scope-As-Of-Date` | 필수, `yyyy-MM-dd`. 이 날짜 뒤에 공시된 자료는 나오지 않는다 |
| `X-Scope-Data-Version-Id`, `X-Scope-Duckdb-Path` | 함께. 판이 없는 작업은 둘 다 빼고 표·재무 도구를 부르지 않는다 |
| `X-Scope-Allowed-Document-Ids` | 쉼표로. 빈 값은 허용 문서 0개 |
| `X-Scope-Allowed-Document-Keys` | 공용 문서(공시 원문·IR)만 `번호=문서 내용 버전`을 쉼표로, 예 `88=dart:20260318000532@3f9a1c2b7d4e`. 번호는 허용 목록 안에 있어야 한다 |
| `X-Scope-Embed` | 판의 임베딩 모델 `모델@커밋`. 문서 검색에 필수 |

| 도구 | 인자 | |
|---|---|---|
| `get_filing_table` | `table_id`, `max_rows` | 공시 재무제표 표 하나. 칸 cite는 `[table_id#r{r}c{c}]` |
| `query_financials` | `corp_code`, `accounts`, `basis`, `max_quarters`, `cumulative`, `compact` | 계정 × 최근 분기 값과 cite·공시일 |
| `search_documents` | `query_embedding`, `top_k`, `corp_code`, `period` | 허용 공용 문서 안 문서 조각. cite는 `[doc:{document_version_id}]`, 쪽은 `page`, 조각 안 표는 `table_ids` |
| `search_documents_batch` | `query_embeddings`(최대 32), `top_k`, `corp_code`, `period` | 같은 범위의 질의 여러 개를 한 번에 찾는다. `results`는 질의 순서 |
| `get_document_table` | `table_id`, `max_rows` | 공용 문서 원문 표 하나(`{문서 키}#t{번호}`, `{문서 키}#v{블록}-{번호}`). cite는 `[doc:{document_version_id}]` |
| `read_uploaded_document` | `document_version_id` | 올린 자료의 준비 결과(요약·숫자·태그). 숫자 cite는 `[doc:{id}#f{번호}]`, 번호는 0부터 |
| `build_chart` | `kind`, `company`, `period`, `basis`, `unit` | 회사 재무 차트 스펙(ChartSpec v1). 점마다 값·cite·공시일. docs/ai/visualization.md |
| `search_news` | `corp_code`, `keywords`, `date_from`, `limit` | 판의 뉴스 기사를 회사·낱말로 찾는다(제목·요약만, 글자 그대로). `keywords`를 비우면 그 회사의 최근 기사를 최근 순으로 준다. 기준 시점 이후 기사는 빠진다. cite는 `[news:{article_id}]`. docs/ai/agent-card-plan.md 8장 |
| `get_news_articles` | `article_ids` | 기사 ID 여러 개(50개까지)의 제목·발행일·본문·관련 회사(`corp_codes`)·cite. 옛 ID는 별칭으로 풀어 새 ID로 주고 같은 기사는 한 번만 준다(화면 `news/articles`와 같은 규칙). 기사마다 `requested_ids`에 그 기사로 풀린 요청 ID(옛 ID 포함)를 요청 순서대로 담으니, 옛 ID로 만든 카드와 `article_id`·cite를 이을 때 쓴다. 판에 뉴스가 없으면 `NEWS_UNAVAILABLE` 오류다. 없는 기사·기준 시점 이후 기사는 `missing`에 요청 ID로 나온다 |
| `search_news_live` | `corp_code`, `query`, `sort`, `limit` | 판 밖 네이버 뉴스를 그 자리에서 찾는다(ingestion-worker `live-search`를 대신 부름, 저장 안 함, #756). 기준 시점은 범위 헤더로 넘기고 돌아온 기사도 다시 거른다. 판 헤더는 없어도 된다. `item`은 네이버 원본 항목(고르기에 씀), `published_date`는 임시 값이다. 호출 수 상한은 부르는 쪽이 센다. 실패하면 `NEWS_LIVE_UNAVAILABLE`. docs/ai/api-spec.md |
| `get_price_history` | `corp_code`, `days` | 판의 `market.price_daily`에서 종목·KOSPI 일별 종가(오래된 순, 기준 시점 이하 최근 `days`거래일, 기본 121)와 `current_price {value, unit, date}`(기준 시점 이하 마지막 종가, 단위 원, 없으면 `null`), `induty_code`(판의 DART 기업개황 업종코드 `market.company.induty_code`, 없으면 `null`. 애널리스트가 새 회사의 예측모델 입력에 쓴다, #943). 종가가 비었거나 0 이하인 날은 뺀다. 판에 시세(`market`)가 없으면 오류 없이 빈 결과(`current_price: null`, 빈 목록)이고, 에이전트가 `missingInputs`의 "주가"로 처리한다 |
| `search_document_tables` | `corp_code`, `keywords`, `limit` | 허용 문서(공시 원문·IR)의 원문 표에서 낱말이 든 행을 찾는다(글자 그대로, 대소문자 무시). 기준 시점 이후 문서는 빠진다. cite는 `[doc:{document_version_id}]`. docs/ai/agent-card-plan.md 8장 |
| `search_filing_tables` | `q`, `limit` | 공시 재무제표·XBRL 주석 표에서 계정 이름이 낱말과 맞는 행을 찾는다(화면 검색과 같은 색인). 기준 시점 이후 공시는 빠진다. docs/ai/agent-card-plan.md 8.3 |
| `list_note_tables` | `rcept_no`, `note_no`, `basis` | 공시 하나에서 주석 번호가 맞는 주석 표(XBRL 주석이 없으면 원문 주석 표). 기준 시점 이후 공시는 빈 목록. docs/ai/agent-card-plan.md 8.3 |
| `list_document_units` | `document_version_id` | 허용 공용 문서의 본문 단위 목차(공시 절 `s12`, IR 쪽 `p3`). docs/ai/agent-card-plan.md 8.3 |
| `get_document_unit` | `document_version_id`, `unit_id`, `start_char` | 허용 공용 문서의 본문 단위 하나(한 번에 6,000자, `next_start_char`로 이어 읽기). cite는 `[doc:{document_version_id}]`. docs/ai/agent-card-plan.md 8.3 |
| `find_in_document` | `document_version_id`, `keywords` | 허용 공용 문서 하나의 본문에서 낱말이 나온 단위와 줄(글자 그대로, 대소문자 무시). docs/ai/agent-card-plan.md 8.3 |

- 계정 키와 표준 계정 대응은 `stores/duckdb/grid.py`의 `ACCOUNTS`.
- 손익·현금흐름은 기본이 누적 값, `cumulative: false`면 분기 3개월 값(3개월 값이 없는 분기는 `이번 누적 − 직전 분기 누적`을 `derived`로).
- 공용 문서는 적재(#306)가 `doc_version = {문서 키}@{내용 지문 12자}`로 쌓는다. 버전은 바뀌지 않고, 내용이 바뀌면
  새 버전이 생긴다. 판에 어떤 버전이 들어가는지는 backend(PostgreSQL)가 정해 헤더로 알려 준다.
- 문서 검색은 Chroma 벡터 검색이다. 허용 문서 내용 버전(`doc_version`) ∩ 발행일 ≤ 기준 시점 안에서만 찾는다.
  같은 문서의 다른 버전은 나오지 않는다. retrieval 이미지에는 임베딩 모델을 두지 않는다. MCP 문서 검색은 agent가 질의를
  `X-Scope-Embed`의 모델로 임베딩해 `query_embedding`으로 넘기고(차원이 다르면 `INVALID_QUERY`), 화면 문서 검색과 공시 표
  검색의 뜻 일치(#1006)는 retrieval이 모델 서빙(`MODEL_SERVER_URL`)을 불러 임베딩한다(#592).
  - `period`(`2025Q3`, `2025`, `Q3`)를 주면 그 범위 안에서 조건에 맞는 가장 최근 분기의 문서만 찾는다. 맞는 문서가
    없으면 결과 0건이다(폴백 없음). 분기마다 비슷한 문장이 반복돼 벡터만으로는 기간이 갈리지 않는다
    (`docs/ai/document-search-eval.md`).
  - 허용 버전의 조각이 다른 모델로 적재됐으면 `EMBED_MISMATCH`(본문 `documents`에 번호·버전·모델).
  - 허용됐지만 조각이 없는 버전은 결과의 `missing_documents`에 `{document_version_id, doc_version}`으로 나온다.
  - 허용 문서 헤더가 없으면 `INVALID_SCOPE`, 빈 목록이면 결과 0건이다(폴백 없음).
- 원문 표는 판 DuckDB의 `doc.doc_table`·`doc.doc_cell`에서 읽는다. 허용되지 않은 버전의 표는 `DOCUMENT_NOT_ALLOWED`,
  기준 시점 뒤 발행이거나 없으면 `TABLE_NOT_FOUND`.
- 올린 자료는 Chroma에 넣지 않는다. job-shell이 원본과 같은 파일 저장소에 남긴 `prepared/{documentVersionId}.json`을
  읽는다(backend와 합의). 허용 목록을 먼저 보고, 파일이 있어도 목록에 없거나 공용 문서(키 헤더에 있음)이거나
  발행일이 기준 시점 뒤면 `DOCUMENT_NOT_ALLOWED`.
  파일 없음 `UPLOAD_NOT_READY`, 저장소 접근 실패 `UPLOAD_STORE_UNAVAILABLE`, 계약과 다른 JSON `UPLOAD_INVALID`.

  ```json
  {"schemaVersion": 1, "documentVersionId": "51", "publishedDate": "2026-03-02", "summary": "…",
   "figures": [{"label": "설비투자", "value": 1200000000000, "unit": "원", "period": "2026"}], "tags": ["capex"]}
  ```
- 오류는 도구 오류이고 본문은 `{"code", "message", ...}`다: `INVALID_SCOPE`, `INVALID_DATA_VERSION`,
  `DATA_VERSION_NOT_FOUND`, `TABLE_NOT_FOUND`, `TABLE_GONE`, `INVALID_QUERY`, `DOCUMENTS_UNAVAILABLE`,
  `EMBED_MISMATCH`, `DOCUMENT_NOT_ALLOWED`, `UPLOAD_NOT_READY`, `UPLOAD_STORE_UNAVAILABLE`, `UPLOAD_INVALID`, `BUSY`(조회가 밀림).

```python
from langchain_mcp_adapters.client import MultiServerMCPClient

client = MultiServerMCPClient({"retrieval": {
    "transport": "streamable_http", "url": "http://retrieval:8000/mcp/", "headers": scope_headers(job)}})
tools = await client.get_tools()
```

정해진 순서로 부를 때는 FastMCP 클라이언트로 직접 부른다.

```python
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

async with Client(StreamableHttpTransport("http://retrieval:8000/mcp/", headers=scope_headers(job))) as c:
    grid = (await c.call_tool("query_financials", {"corp_code": "00159023"})).structured_content
```

## 화면용 HTTP (`/internal/v1`)

`POST /filings/tables/{tableId}`, `POST /financials/metrics`, `POST /filings/search`, `POST /filings/notes`,
`POST /viz/chart`(ChartSpec v1, docs/ai/visualization.md).
본문에 `dataVersion {id, duckdbPath}`(필수)와 `asOfDate`(선택). 응답은 docs/frontend/api-spec.md 4.1·4.2·4.4.

`POST /filings/notes`는 행의 주석 번호로 주석 표를 찾는다(api-spec 4.2 `noteTable`). 본문에 `rceptNo`(14자리),
`noteNo`(번호 하나, `"12"` · `"15-1"`), `basis`(`연결` · `별도`, 한 공시에 같은 번호의 연결·별도 주석이 따로 있다).
행이 가리키는 주석 번호는 행의 `notes` 목록(번호 하나씩)이고, 지금은 비어 있다. 주석 표의 `noteNo`는 제목의 번호 그대로라
번호가 여럿이면 `"18, 19"`처럼 온다.
응답 `data`는 `[{tableId, title, noteNo, basis}]`(번호순, 같으면 코드순). 한 번호에 표가 여럿일 수 있다:
같은 번호의 표(예: `자본`, `자본 - 이익잉여금처분계산서`), 나뉜 묶음(`15` → `15-1` · `15-2`),
번호가 여럿인 묶음(`18, 19`는 `18`로도 `19`로도 찾는다). `15-1`로 찾으면 `15-1`만 나온다.
값이 있는 행이 없는 글 주석, 없는 공시, 기준 시점 뒤 공시는 빈 목록이다.

공용 문서(공시·IR)의 원문 조회(#436). 형식은 docs/backend/filing.md.

- `POST /documents/units` · `/documents/unit`: 절(공시)·쪽(IR) 목록과 본문. Chroma `document_units`에서 읽고 `docVersion`으로 고른다
- `POST /documents/table`: 원문 표를 글자 그대로. 판 DuckDB의 `doc.doc_table`에서 읽는다
- `POST /documents/search`: 문장으로 문서 조각 찾기(#568). 검색어를 model-server로 임베딩하고 `documents`(문서 버전 번호 → 내용 버전) 안에서만 찾는다

`GET /financials/metrics/keys`: 계정 키 목록(`METRICS` 순서). 판과 상관없다(#568).

판의 뉴스(`news` 스키마, #322) 조회(#611). 규칙은 docs/ai/api-spec.md 3.9.

- `POST /news/search`: 회사·낱말·기간·언론사 그룹으로 찾는다. 낱말은 모두 제목·요약·본문 중 한 곳에 있어야 한다(글자 그대로). 발행 최신순, `limit`·`offset`, `total`
- `POST /news/articles/{articleId}`: 기사 하나의 원문 필드 전체. 옛 ID는 `news.article_alias`로 다시 찾고 새 ID로 준다
- 없는 기사·기준 시점 뒤 기사는 `NEWS_NOT_FOUND`(404), 판에 `news` 스키마가 없으면 `NEWS_UNAVAILABLE`(422)

## 회사 목록 (#904)

회사는 판마다 **그 판의 대상 회사 표** `market.target_company`(적재기가 시세 단계에서 남김, `docs/ai/news-market-loading.md`)로 읽는다(`stores/companies.py` `Companies.of(cur)`). 판마다 그때의 목록이라, 지난 판은 그 판의 회사 목록으로 읽힌다.

- **표가 없는 예전 판**이면 지금 고정 목록(SKT·KT·LGU+·SK브로드밴드)과 같게 동작한다.
- **지금 4곳은 표가 있어도 예전 표기**를 쓴다: 재무·표·그리드 응답은 `SK브로드밴드`, 뉴스 화면은 `SKB`. 표에만 있는 새 회사는 표의 짧은 이름(`short_name`)을 쓴다.
- 표를 따르는 곳: 재무 지표 기본 회사·회사 이름 변환(`stores/duckdb/metrics.py`), 재무 격자(`grid.py`), 공시 표의 회사(`tables.py`), 표 검색의 질문 속 회사(`search.py`, 지금 4곳은 고정 패턴), 뉴스 화면 검색의 회사·검색어 속 회사·회사 칸(`news.py`).
- 실시간 뉴스 MCP 도구(`search_news_live`, #942): 판 헤더가 있을 때만 판을 열어(`optional_version`) 그 판의 목록으로 회사를 찾는다. 표에만 있는 회사는 ingestion-worker에 `company: { shortName, name }`(ai-contract 2.21)을 실어 수집 설정 밖 회사도 검색되게 한다. 지금 4곳은 싣지 않아 요청이 예전과 같다. 판 헤더가 없거나 표 없는 예전 판이면 고정 목록만 받는다. 판 헤더가 있으면 다른 판 도구처럼 판을 빌리므로, 처음 보는 판은 받는 시간이 붙고 판을 못 열면 `DATA_VERSION_NOT_FOUND`·`BUSY`가 그대로 난다. 판 열기에 실패했을 때 고정 목록으로 되돌리지 않는 것은, 새 회사가 조용히 `INVALID_QUERY`가 되지 않게 하려는 것이다.
- 요청 검증(#912): 화면 API의 회사(`screen/router.py` 뉴스 `company`, 차트 `company`)는 요청 모델에서 형식(1~20자)만 보고, 판을 연 뒤 그 판의 목록으로 확인한다. 뉴스는 `Companies.screen_names()`(고정 4곳 SKB 표기 + 표에만 있는 회사), 차트 회사·동종사(`peer_opm`)는 `Companies.listed_names()`(표의 상장사, 즉 종목코드 있는 회사의 짧은 이름을 표 순서로. research 차트 입구(#922)와 같은 이름이다. 표가 없으면 SKT·KT·LGU+). 모르는 회사는 **예전 `Literal` 검증과 같은 422 본문**(`{detail: [{type: literal_error, …}]}`)으로 거절해 research의 오류 처리가 그대로다. MCP `build_chart`는 계산 전에 `INVALID_QUERY`로 막는다. 동종사 차트 제목·부제의 `3사`는 상장사 수로 바뀐다(지금은 3사 그대로).
- 아직 고정 목록을 쓰는 곳: 문서 검색의 회사 이름 변환(`stores/chroma/documents.py`)은 판 커서가 없어 고정 목록을 쓴다.

## 설정

| 환경변수 | 기본 | |
|---|---|---|
| `INTERNAL_API_KEY` | | 필수 |
| `S3_BUCKET`, `AWS_REGION` | | 판 파일 저장소 |
| `CHROMA_URL` | | 문서 검색 Chroma 주소 |
| `CHROMA_LOCAL_PATH` | | 로컬 개발 전용. Chroma 서버 대신 이 폴더를 연다 |
| `FILE_STORAGE_S3_BUCKET` | | 업로드 원본·준비 결과 버킷(`prepared/`를 읽음) |
| `FILE_STORAGE_DIR` | | 로컬 개발 전용. `FILE_STORAGE_DIR/prepared/`를 읽는다 |
| `DUCKDB_S3_PREFIX` | `duckdb/` | 이 접두어 안의 판만 연다 |
| `DUCKDB_CACHE_DIR`, `DUCKDB_CACHE_MAX_VERSIONS` | `/tmp/retrieval-duckdb`, 3 | |
| `DUCKDB_LOCAL_ROOT` | | 로컬 개발 전용. S3 대신 이 폴더를 연다 |
| `DUCKDB_MAX_QUERIES` | 1 | 판마다 동시에 실행하는 조회 수. 화면과 agent가 함께 쓴다 |
| `DUCKDB_MAX_WAIT_SECONDS` | 10 | 조회가 자리를 기다리는 최대 시간. 넘기면 503 `BUSY` |
| `MCP_MAX_CONCURRENCY` | 8 | `/mcp` 동시 처리 상한 |
| `INGEST_SERVICE_BASE_URL` | | ingestion-worker 주소(research와 같은 값). 비우면 `search_news_live`는 `NEWS_LIVE_UNAVAILABLE` |
| `INGEST_TIMEOUT_SECONDS` | 15 | 실시간 검색 요청 시간 상한 |
| `MODEL_SERVER_URL` | `http://model-server:8000` | 문서 검색의 검색어 임베딩, 공시 표 검색의 뜻 일치(#1006) |
| `MODEL_SERVER_TIMEOUT_SECONDS` | 30 | 임베딩 요청 시간 상한. 넘기면 문서 검색은 503 `EMBED_UNAVAILABLE`, 공시 표 검색은 뜻 일치 없이 기존 결과 |

```bash
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest -q
```
