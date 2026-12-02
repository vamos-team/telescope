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
  companies.py            DART 고유번호 ↔ 회사 이름
  duckdb/                 공시 재무 수치 판: version.py(판 열기·캐시), tables·metrics·grid·search
  chroma/documents.py     문서 조각 벡터 검색
  files/prepared.py       올린 자료 준비 결과 읽기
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

| 도구 | 인자 | |
|---|---|---|
| `get_filing_table` | `table_id`, `max_rows` | 공시 재무제표 표 하나. 칸 cite는 `[table_id#r{r}c{c}]` |
| `query_financials` | `corp_code`, `accounts`, `basis`, `max_quarters`, `cumulative`, `compact` | 계정 × 최근 분기 값과 cite·공시일 |
| `search_documents` | `query_embedding`, `top_k`, `corp_code` | 허용 문서 안 문서 조각. cite는 `[doc:{document_version_id}]`, 쪽은 `page` |
| `read_uploaded_document` | `document_version_id` | 올린 자료의 준비 결과(요약·숫자·태그). 숫자 cite는 `[doc:{id}#f{번호}]`, 번호는 0부터 |

- 계정 키와 표준 계정 대응은 `stores/duckdb/grid.py`의 `ACCOUNTS`.
- 손익·현금흐름은 기본이 누적 값, `cumulative: false`면 분기 3개월 값(4분기는 `연간 − 3분기 누적`을 `derived`로).
- 문서 검색은 Chroma 벡터 검색이다. 허용 문서(`document_version_id`) ∩ 발행일 ≤ 기준 시점 안에서만 찾는다.
  retrieval에는 임베딩 모델이 없다. agent가 질의를 적재 때와 같은 모델·리비전(`PARSER_EMBED_MODEL`,
  `PARSER_EMBED_REVISION`)으로 임베딩해 `query_embedding`으로 넘긴다. 차원이 다르면 `INVALID_QUERY`.
  허용 문서 헤더가 없으면 `INVALID_SCOPE`, 빈 목록이면 결과 0건이다(폴백 없음).
- Chroma 조각에 아직 `document_version_id`가 없어(적재 #144) 실데이터 검색 결과는 0건이다.
- 올린 자료는 Chroma에 넣지 않는다. job-shell이 원본과 같은 파일 저장소에 남긴 `prepared/{documentVersionId}.json`을
  읽는다(backend와 합의). 허용 목록을 먼저 보고, 파일이 있어도 목록에 없거나 발행일이 기준 시점 뒤면 `DOCUMENT_NOT_ALLOWED`.
  파일 없음 `UPLOAD_NOT_READY`, 저장소 접근 실패 `UPLOAD_STORE_UNAVAILABLE`, 계약과 다른 JSON `UPLOAD_INVALID`.

  ```json
  {"schemaVersion": 1, "documentVersionId": "51", "publishedDate": "2026-03-02", "summary": "…",
   "figures": [{"label": "설비투자", "value": 1200000000000, "unit": "원", "period": "2026"}], "tags": ["capex"]}
  ```
- 오류는 도구 오류이고 본문은 `{"code", "message", ...}`다: `INVALID_SCOPE`, `INVALID_DATA_VERSION`,
  `DATA_VERSION_NOT_FOUND`, `TABLE_NOT_FOUND`, `TABLE_GONE`, `INVALID_QUERY`, `DOCUMENTS_UNAVAILABLE`,
  `DOCUMENT_NOT_ALLOWED`, `UPLOAD_NOT_READY`, `UPLOAD_STORE_UNAVAILABLE`, `UPLOAD_INVALID`.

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

`POST /filings/tables/{tableId}`, `POST /financials/metrics`, `POST /filings/search`.
본문에 `dataVersion {id, duckdbPath}`(필수)와 `asOfDate`(선택). 응답은 docs/frontend/api-spec.md 4.1·4.2·4.4.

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
| `MCP_MAX_CONCURRENCY` | 8 | `/mcp` 동시 처리 상한 |

```bash
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest -q
```
