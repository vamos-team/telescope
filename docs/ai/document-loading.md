# 경영실적·IR 적재 명세 (#275, #306)

통신 4사(SKT `00159023`, KT `00190321`, LG유플러스 `00231363`, SK브로드밴드 `00243988`)의 분기 경영실적이
나오는 순서대로 적재한다. 숫자는 DuckDB, IR과 정기공시 원문 글은 원본 + 캔버스용 JSON + ChromaDB 조각으로 둔다.

## 1. 전체 흐름

backend 스케줄러(cron)가 데이터 적재 작업을 시작하면 job-shell `jobs/datasync.py`가 아래를 차례로 부른다.
job-shell은 #281부터 이 묶음 함수를 부른다(`ai-contract.md` 2.15: 배치 연결은 backend, 적재기는 ai).

| 순서 | 함수 | 하는 일 |
|---|---|---|
| 1 | `collectors.sync.collect(corp, start, end, raw_dir)` (회사마다) | 정기공시 XBRL → 정기공시 원문(정정 포함) → 잠정실적 공정공시 → 공정공시가 나왔는데 IR PDF가 없는 분기의 IR → 기업개황·시세·뉴스(`news-market-loading.md`) |
| 2 | `loaders.sync.load(out, zips, corp_codes=None)` | 재무제표 판(`loaders/statements` `load_zips`, `docs/ai/statement-loading.md`) → 잠정실적 추정 수치 → 시세·기업개황·뉴스 판 DuckDB(`news-market-loading.md`) → IR 문서·정기공시 원문 글 ChromaDB |

시점별로 쓰는 숫자:

| 시점 | DuckDB 숫자 | 문서 |
|---|---|---|
| 잠정실적 공정공시 ~ 정기보고서 접수 전 | 잠정실적(`status = 'estimate'`) | IR(같은 날 공개되면) |
| 정기보고서 접수 후 | 정기보고서 XBRL | IR |

잠정실적은 정기보고서가 나와도 지우지 않는다. "그 날부터 안 씀"을 `superseded_on`에 남겨, 그 사이 기준 시점으로
다시 분석해도 같은 숫자가 나오게 한다(`docs/backend/ai-contract.md` C9). IR은 숫자로 바꾸지 않고 문서로만 쓴다.

`loaders.sync.load`의 반환값에는 `failedSteps`(고정 키, 실패한 단계 이름 목록, 없으면 `[]`)가 있다. 단계 이름은
`documents`(IR), `dart_documents`(정기공시 원문), `repair`(4.2 대체 루프), `prelim_documents`(읽지 못한 잠정실적 글).
재무제표 판과 잠정실적은 이 단계들이 실패해도 그대로 성공한다. 같은 반환값에 `rawOnly`(원본 글만 넣은 문서·잠정실적·그림 영역,
코드와 LLM으로 읽지 못한 재무제표 보고서, 원본이 없는 보고서 수)와 `parsePending`(다시 시도 대기 수, PDF 인코더를 기다리는 보고서와
LLM이 표를 골라 다음 배치의 적재를 기다리는 보고서 포함)도 정수로 넣는다. 재무제표 보고서별 상태는
`statements`(`llm_pending`·`llm_parsed`·`raw_only`·`waiting_load`·`waiting_encoder`·`no_source` 건수)에 따로 둔다. job-shell이 `failedSteps`·`rawOnly`·`parsePending`을 결과로 넘긴다(#281).

## 2. 수집

| 원본 | 수집기 | 저장 위치 |
|---|---|---|
| 정기공시 XBRL | `collectors/dart_xbrl.py` | `data/raw/dart_xbrl/<corp>/<접수번호>_<보고서코드>.zip` |
| 정기공시 원문(정정 포함) | `collectors/dart_document.py` | `data/raw/dart_document/<corp>/<접수번호>_<보고서코드>.zip`, `.json` |
| 잠정실적 공정공시 | `collectors/dart_prelim.py` | `data/raw/dart_prelim/<corp>/<접수번호>.zip`, `.json`(공시 목록 한 줄) |
| IR 개최 공시 | `collectors/ir_notice.py` | `data/raw/dart_ir_notice/<corp>/` (IR 발행일의 근거) |
| IR PDF | `collectors/ir_pdf.py` | `data/raw/ir/<corp>/<YYYY>Q<n>.pdf`, `.json`(발행일·출처) |
| IR PDF(관리자 링크, #915) | `collectors/ir_link.py` | 위와 같은 자리·같은 `.json` 모양 |

- 잠정실적: OpenDART `list.json`의 `pblntf_detail_ty=I002`(거래소 공정공시) 중 이름에 `영업(잠정)실적`이 있는 공시.
  연결·별도가 따로 나온다. SK브로드밴드는 비상장사라 없다.
- IR: 공정공시 접수월로 분기를 정하고(1~3월 접수는 전년 4분기), 그 분기 PDF가 없거나 발행일이 비어 있을 때만 회사 사이트를 조회한다.
  발행일이 비어 있던 분기는 PDF를 다시 받지 않고 `.json`의 발행일만 다시 찾는다(#337).
- IR 발행일(`published_date`, 출처 `date_source`): IR 개최 공시의 개최일(`dart_ir_notice`) → 회사 목록 날짜와 올린 날 중 늦은 날(`site`)
  → 같은 분기 잠정실적 공정공시의 첫 접수일(`dart_prelim`) 순으로 쓴다. 분기 끝 이전 날짜는 버린다. 모두 없으면 비워 두고 문서는 적재하지 않는다(`no_date`).
  LLM 추정 날짜는 쓰지 않는다(기준 시점 거르기에 쓰는 값). 2026-12-03 서버 원본 대조: 발행일이 있는 IR 71건 중 70건이
  잠정실적 첫 접수일과 같았고, 다른 1건(SKT 2021Q3)은 회사 목록 날짜가 틀려 올린 날을 쓴 경우다. KT 2022Q4는 개최 공시와
  회사 목록 날짜가 모두 없어 잠정실적 접수일(2023-02-09)을 쓴다.
  KT 회사 목록 날짜는 `11월 7일(화)`(연도 없음)과 `2022. 11. 8(화)`(연도 있음) 두 형식을 읽는다.
  잠정실적 분기는 접수월로 정한다(수집 대상 분기를 정하는 규칙과 같음). 다음 분기 접수 기간에 낸 정정 공정공시가 있으면
  그 분기의 대안 날짜가 실제보다 이를 수 있다. 2026-12-03 원본에는 이런 공시가 없다.
  SK브로드밴드는 자체 IR이 없어 SKT IR 안의 SKB 부분에 표시를 붙인다(5장 `about_skb`).
- IR 링크(#915): 적재 요청의 회사마다 `company["ir_links"] = [{"fiscal_period": "2025Q3", "url": ..., "published_date": "2025-10-30"}]`가 온다
  (#914, `company-master.md` 6장). 회사·분기마다 링크 하나다.
  - 링크가 있는 분기는 링크로 받고, 회사 사이트에 묻지 않는다. 링크가 없는 분기만 지금처럼 3사 사이트 수집기로 받는다.
    3사가 아닌 회사는 링크로만 받는다.
  - 발행일은 관리자가 넣은 값을 그대로 쓴다(`date_source: "admin_link"`). 개최 공시·잠정실적 날짜로 바꾸지 않는다.
  - 같은 주소면 다시 받지 않고, 발행일이 바뀌었으면 `.json`의 발행일만 고친다. 주소가 바뀌면 다시 받아 덮어쓴다.
    사이트 수집기는 링크가 있는 분기를 묻지 않고 `admin_link` 파일을 덮어쓰지 않는다. 링크를 지워도 받은 파일은 남는다.
  - PDF를 먼저 쓰고 `.json`을 나중에 쓴다. 주소를 바꾼 뒤 중간에 멈추면 `.json`에 예전 주소가 남아 다음 배치가 새 주소로 다시 받는다.
    `.json`을 읽지 못하면(깨진 파일) 없는 것으로 보고 다시 받는다.
  - 받은 내용이 `%PDF-`로 시작하지 않으면(로그인 화면·오류 페이지) 저장하지 않는다. 링크가 객체가 아니거나 분기·주소·날짜 형식이 틀리면
    받으러 가지 않는다. 실패한 링크는 모두 `collected[corp].ir.links.failed`(분기·주소·이유)에 남는다.
    대기 건수 `pending.ir`에는 다시 받으면 될 수 있는 실패(`download:*`, `not_pdf`)만 더한다. 형식 오류(`bad_link`·`bad_period`·`bad_url`·`bad_date`)는
    관리자가 고쳐야 하므로 더하지 않는다.
  - 적재 대상(5장, 8.1 `documents` 지문)은 3사와 `ir/<corp>/`에 PDF가 있는 회사다. 카드·조각의 회사 이름은 5장 "회사 이름"을 따른다.
- `corp_codes`: 실행 요청의 회사 목록. zip 폴더 이름에 없는 회사(원문 XML만 있는 회사)도 빠지지 않게 받는다.

수집 실패 처리(대체 루프):

| 실패 | 처리 |
|---|---|
| API 키 없음 | 배치 실패(설정 오류) |
| 정기공시 XBRL | 배치 실패(판의 핵심) |
| 원문·잠정실적이 DART에 없음(013·014) | `dart_document/<corp>/<접수번호>_<보고서코드>.nodoc`, `dart_prelim/<corp>/<접수번호>.nodoc` 표시를 남겨 다시 묻지 않는다 |
| 원문·잠정실적의 일시 오류(네트워크, 5xx, 요청 한도 020 등), 공시 목록 받기 실패 | 그 공시를 `raw/_pending/<corp>.json`에 남기고 건너뛴다. 다음 배치는 기간 밖이어도 대기 목록부터 다시 받는다 |
| IR 사이트 오류 | 건너뛴다. 공정공시는 있는데 PDF가 없는 분기는 다음 배치가 다시 찾는다 |
| IR 링크 받기 실패·PDF 아님 | 그 링크만 건너뛰고 실패로 남긴다. 다음 배치가 다시 받는다 |

대기 건수는 `collected[corp].pending`(`document`, `prelim`, `ir`)에 실린다. 결과 계약(`ai-contract.md` 2.13)은 그대로다.

## 3. 잠정실적 (DuckDB `main`)

`loaders/prelim.py`가 XBRL 판과 같은 파일에 넣는다.

`prelim_filing`

| 칼럼 | 내용 |
|---|---|
| `rcept_no` | 접수번호 |
| `corp_code`, `basis` | 회사, `consolidated`/`separate`(이름에 "연결"이 있으면 연결) |
| `period`, `period_end` | `YYYYQn`, 분기 말일. 실적기간 표 → 열 이름(`'26.3분기`) → 접수월 순으로 읽는다 |
| `published_date` | 접수일 |
| `unit` | 공시의 단위(지금은 모두 억원). 값은 원으로 바꿔 넣는다 |
| `status` | `estimate`(숫자를 씀) / `unresolved`(읽지 못함, 숫자 없음) |
| `parse_status`, `parse_note` | 4.2의 태그와 설명(읽은 방법·실패 이유·LLM 주석) |
| `superseded_by`, `superseded_on` | 이 수치를 더 쓰지 않게 된 공시와 그 날. 같은 회사·분기·기준의 다음 공정공시(정정)가 있으면 그것, 없으면 같은 기간 말 정기보고서의 최초 공시(`stmt.filing`에서 `amends`가 빈 것)와 그 접수일. `stmt.fact_as_of`가 정기보고서 수치를 보여 주기 시작하는 날과 같다 |
| `source_zip`, `source_sha256` | 원본 |

`prelim_value`: `rcept_no`, `metric`(`revenue`, `op_income`, `pretax_income`, `net_income`, `net_income_controlling`),
`span`(`quarter` 당해 / `cumulative` 누계), `value`, `prev_value`(전기), `yoy_base`(전년동기), `qoq_pct`, `yoy_pct`,
`qoq_note`, `yoy_note`(흑자전환 등).

코드로 읽지 못한 공시는 `unresolved` 행(숫자 없음)으로 남기고 4.2의 대체 루프에 넘긴다. 공시 하나 때문에 판 전체가 실패하지 않는다.
`prelim_as_of`는 `status = 'estimate'`만 돌려준다.

조회: `SELECT * FROM prelim_as_of(DATE '2026-11-05')` — 기준 시점에 공개됐고 아직 대체되지 않은 잠정실적.
예측모델 `prelim` 입력(`services/agent/prediction/README.md` 2.2)은 여기서 `basis = 'consolidated'`, `span = 'quarter'`를 쓴다.

## 4. IR 인코더 (`parsers/encoder.py`)

`encode(path)` 하나로 PDF를 읽는다. Docling `2.145.0`(OCR 끔, 표 구조 켬)의 `parsers.parse`를 감싼다.
버전은 `ENCODER_VERSION`. 사업보고서 원문 PDF(`loaders/statements/pdf.py`)는 아직 자체 인코더 자리만 있고, 이 함수를 붙이는 것은 다음 작업이다.

- 블록 ID: `p{쪽}-{쪽 안 순번}`. 같은 파일·같은 인코더 버전이면 같다.
- `bbox`: 쪽 왼쪽 위 기준 pt `(x0, y0, x1, y1)`. `pages[]`에 쪽 크기.
- `text`: Docling 글 그대로. `display_text`: 띄어쓰기를 되살린 글. IR PDF 글자 층에는 공백이 거의 없어서, pdfium 글자 상자
  (loose) 사이 간격이 글자 높이의 0.06배를 넘으면 띄운다. 숫자·기호 옆은 띄우지 않는다. 되살린 글의 공백을 뺀 글자가
  `text`와 맞지 않으면 `text`를 그대로 쓴다.
- 인코딩은 VLM 없이 한다(같은 파일이면 블록 ID가 늘 같다). VLM이 필요한 영역은 `vision_tasks(enc)`가 작업 목록으로 뽑는다.

| 작업 | 대상 블록 | VLM 처리(`vision/openai_handler.py`) |
|---|---|---|
| `page` | 글자 층이 없는 쪽(`image_page`) | 쪽 전체 → 문단·표 |
| `to_table` | 차트(`chart`). 안 글자를 읽은 차트도 숫자 순서가 섞여 있어 표로 다시 만든다. 칸이 어긋난 표(`column_misaligned`)도 같다 | 영역 → 표 |
| `describe` | 읽지 못한 사진·도식(`picture` + `needs_vision`) | 영역 → 검색용 설명 |

- 칸이 어긋난 표(`column_misaligned`): Docling 표의 칸 좌표(`bbox`)로 판단한다. 키워드는 쓰지 않는다. 아래 중 하나면 표시한다.
  - 같은 열의 숫자 칸끼리 가로로 겹치지 않는다(다른 기간 열의 값이 한 열에 섞임).
  - 머리글 칸이 자기 열보다 다른 열의 칸 범위에 더 가깝다(예: `(단위 : 십억 원)`이 두 칸으로 갈려 머리글이 한 칸씩 밀림).
  - 아래 칸이 모두 빈 열의 머리글이 다른 열의 칸 위에 있거나 옆 머리글과 거의 붙어 있다(예: `24년 12월말`이 두 칸으로 갈림).
    빈 `비고` 열처럼 떨어져 있는 머리글은 표시하지 않는다.
  - 왼쪽부터 글 열 → 숫자 열 → 글 열 → 숫자 열 순서가 나온다(좌우 두 표가 한 표로 합쳐져 오른쪽 값에 왼쪽 행 이름이 붙음).
    오른쪽 끝의 `비고` 같은 글 열은 표시하지 않는다.
  - 표시된 표는 VLM이 다시 읽는다(`to_table`). VLM 결과가 있으면 그 표를 쓰고, 없으면 코드 격자는 `doc.doc_table`에
    `parse_status = 'column_misaligned'`로 남기되 칸 해석(`doc.doc_cell`)과 수치 목록(`f` 번호)에는 넣지 않는다.
    VLM이 끝내 실패하거나 표 없이 설명만 돌려줘도 이 코드 격자와 조각의 원문 표 줄은 남는다.
  - 인코더 판이 바뀌어도 원본 sha256과 블록 ID·작업·쪽·위치가 같은 VLM 완료 결과는 이어서 쓴다(다시 부르지 않는다).
  - 근거(2026-12, 4사 표본 10개 문서·39개 표): 표시 12개는 모두 원본과 어긋난 표, 정상 표 표시는 0개.

높이 24pt 미만 영역(쪽 머리글의 문구 로고 등)은 VLM에 보내지 않는다. LG유플러스 IR의 머리글 로고가 선 차트로 분류돼
VLM이 빈 표를 돌려준 112건이 근거다(실제 차트·그림의 최소 높이 26pt, 로고 14~19pt).

### 4.1 VLM 대체 루프

- 작업은 캔버스 JSON의 `vision[]`에 `status`(`pending`/`done`/`failed`), `attempts`, `error`, `result`로 남는다.
- 적재할 때마다(배치 주기마다) `apply_vision`이 `pending`만 VLM에 보낸다. 영역은 원본 PDF를 2배로 그려 잘라 보낸다.
- 인증·연결·한도·서버 오류(`API_DOWN`)가 나면 그 실행의 VLM 호출을 멈추고 작업을 `pending`으로 둔다. 시도 횟수는 늘리지
  않는다. 다음 배치가 다시 시도한다.
- 그 밖의 오류(형식 오류 등)는 시도 횟수를 늘리고 3번이면 `failed`로 둔다.
- `pending`인 동안 조각은 Docling 결과(차트 안 글자 등)로 적재하고, `done`이 되면 그 블록을 VLM 결과로 바꿔
  조각을 다시 만들고 그 문서만 ChromaDB에 다시 넣는다. VLM 문단·표 첫 행·설명 앞에 `[VLM 판독, 확인 필요]`를 붙이고(설명은 `[그림 설명]`도), 조각 메타데이터 `vlm`을 켠다.
- 시도한 작업이 있으면 VLM 결과가 없어도 캔버스 JSON을 다시 저장해 시도 횟수를 남긴다. 통계(`done_now`, `attempted`, `done`, `pending`, `failed`, `api_down`)는 작업 로그에 남긴다.

### 4.2 파싱 대체 루프 (`loaders/repair.py`)

코드로 읽지 못한 자료를 실패로 끝내지 않는다. 태그를 붙여 원본 글로 먼저 적재하고, 배치 마지막 단계에서 LLM이 실패한
자료를 하나씩 원본과 함께 보고 원인을 가른 뒤 변환기를 고른다. 고른 변환기는 코드가 실행하고 검산한다.

태그 `parse_status`(ChromaDB 조각 메타데이터, 캔버스 JSON, `prelim_filing`, 수리 목록):

| 태그 | 뜻 |
|---|---|
| `parsed` | 코드 변환기로 읽음 |
| `vlm_parsed` | VLM으로 읽음(4.1) |
| `vlm_pending` | VLM 대기. Docling이 읽은 글(차트 안 글자 등)이나 글만 뽑은 내용으로 대신 적재 |
| `llm_pending` | 코드로 못 읽어 LLM의 판단 대기. 원본 글로 대신 적재 |
| `llm_parsed` | LLM이 고른 변환기·설정으로 코드가 읽고 검산을 통과함 |
| `raw_only` | 원본 글 그대로 적재하고 더 시도하지 않음(3번 실패했거나 LLM이 맞는 변환기가 없다고 판단). `parse_note`에 `[LLM 주석]` |

변환기 후보(`CONVERTERS`). LLM은 후보와 설정만 고르고 숫자를 직접 읽지 않는다. 실행과 검산은 코드가 한다.

| 후보 | 대상 | 코드 | LLM이 고르는 설정 |
|---|---|---|---|
| `prelim_form` | 잠정실적 | `loaders.prelim.read` | 배치(`turn`·`amount`·`plain`), 단위, 지표별 행 이름 |
| `doc_as_xbrl` | XML만 있는 정기보고서의 재무제표 | `loaders.statements.from_doc.convert` | 재무제표 종류·연결/별도마다 원문 표 번호(없으면 -1) |
| `encode` | IR PDF·정기공시 XML | `parsers.encoder.encode`(Docling, DART XML 파서) | 없음(같은 인코더로 다시) |
| `vlm_page` | IR PDF | `vision/openai_handler.py` PAGE | 없음(쪽마다 VLM이 글과 표로 옮김) |
| `vlm_to_table`, `vlm_describe` | VLM이 3번 실패한 그림 영역 | `vision/openai_handler.py` | 없음 |
| `plain_text` | 잠정실적·재무제표·문서 | `parsers.encoder.fallback` | 없음(구조를 포기하고 원본 글 그대로) |

공통 흐름:

1. 읽지 못한 자료는 원본 글로 먼저 적재하고 수리 목록에 올린다. 잠정실적·재무제표는 `raw/_repair/<종류>/<번호>.json`,
   문서는 캔버스 JSON `source`(`parse_status`, `encode_attempts`), 그림 영역은 캔버스 JSON `vision` 작업(4.1)이 목록이다.
2. LLM에게 자료마다 원본(잠정실적 표 글, 재무제표 절의 후보 표, 문서에서 뽑은 글, 그림 영역 이미지), 파서 오류,
   이미 해 본 변환기와 결과를 주고 답을 받는다(`choice_prompt`, `choice_schema`).
   - `diagnosis`: `parse_error`(변환기가 다루는 형식인데 파서가 잘못 읽음), `format_mismatch`(자료의 모양이 변환기가 아는 모양과 다름),
     `not_target`(이 변환기로 읽을 자료가 아님)
   - `converter`: 그 종류의 후보 중 하나 또는 `none`, 필요한 설정(`params`), 이유(`note`)
3. 코드가 고른 변환기를 실행하고 검산한다. 통과하면 `llm_parsed`. 실패하면 시도 횟수를 늘리고, 다음 배치에서 해 본 것을 붙여
   다시 묻는다. 3번 실패하면 `raw_only`와 `[LLM 주석]`. LLM이 `plain_text`나 `none`을 고르면 바로 `raw_only`이고 주석은 LLM이 적은 이유다.
4. LLM·VLM 연결이 안 되면(`API_DOWN`) 대기로 두고 시도 횟수를 늘리지 않는다. 다음 배치가 다시 묻는다. 키가 없어도 같다.
5. 수리 결과가 생기면 같은 배치 안에서 잠정실적 테이블과 문서 조각을 다시 적재한다. 이 두 번째 적재는 VLM을 다시 부르지 않는다.

자료 종류별:

- 잠정실적: `read`가 실패하면 `unresolved`·`llm_pending`으로 두고 목록에 올린다. `prelim_form` 설정은 코드가 먼저 검사한다:
  표에 적힌 단위와 같아야 하고(표에 단위가 없으면 고른 단위 글자가 표에 있어야 한다), 행 이름은 표에 있는 이름이고 서로 겹치지
  않아야 하며, 코드가 아는 다른 지표 이름(예: 영업이익을 매출로)으로 고르면 안 되고, 매출 행은 매출·영업수익이어야 한다.
  그 설정으로 읽고 증감률을 다시 계산해 공시의 증감률과 맞으면(1%p 또는 2% 이내) 숫자를 적재하고 `parse_note`에 고른
  변환기·설정을 남긴다. 읽지 못한 잠정실적은 원본 글과 LLM 주석을 ChromaDB에 `doc_type = "PRELIM"`으로 넣고(`prelim:<접수번호>`),
  나중에 읽히면 그 글을 지운다. 저장한 설정으로 다시 읽다가 실패하면 시도 횟수를 늘려 `llm_pending`으로 되돌린다.
  읽지 못한 공시도 접수월로 분기를 정해 두어, 같은 분기의 이전 추정을 대체한다.
- 재무제표: `load_zips` 뒤 `stmt.report`에서 `failed`·`no_statements`인 보고서를 목록에 올린다
  (`raw/_repair/statement/<고유번호>_<보고서코드>_<기간>.json`). 닫힌 항목(`parsed`)의 보고서가 다시 실패하면 새로 연다.
  XML만 있는 보고서는 LLM이 후보 표에서 종류별 표 번호를 고른다. 후보는 재무제표 절(절 코드 `D-0-3-2-0`, `D-0-3-4-0`)의 표이고,
  절 코드가 없는 원문은 단위와 기수 열(또는 자본변동표의 날짜 줄)이 읽히는 표 전체다.
  - 고를 때 코드가 확인하는 것: 후보에 있는 번호인지, 같은 표를 두 번 고르지 않았는지, 고른 표가 재무제표로 읽히는지(단위, 기수 열,
    값이 있는 줄). 통과하면 표 번호를 원문 sha256·파서 버전과 함께 저장하고 `llm_parsed`.
  - 변환과 DuckDB 적재는 다음 배치의 `load_zips`가 저장된 표 번호로 한다(그동안 `parsePending`에 센다). 원문이나 파서가 바뀌었거나
    번호가 범위를 벗어나면 저장된 번호를 쓰지 않고 되돌린다. 변환 결과에 재무제표마다 있어야 할 표준 개념이 없으면
    (`from_doc.DEFINING`: 재무상태표는 자산총계와 부채와자본총계, 손익계산서는 당기순이익, 포괄손익계산서는 총포괄이익, 자본변동표는 자본,
    현금흐름표는 기말 현금 또는 영업활동 현금흐름) 또는 같은 회사 XBRL과 겹치는 값이 맞는 것보다 틀린 것이 많으면 적재하지 않고
    시도 횟수를 늘려 되돌린다.
  - XBRL은 있는데 읽지 못했거나 원문이 없는 보고서는 고를 변환기가 없어 바로 `raw_only`다(원문의 표는 5.2 규칙대로 ChromaDB에 그대로 있다).
    `pdf_encoder_pending`은 `parsePending`, `no_source`는 `rawOnly`에 센다.
- IR·정기공시 문서: `encode`가 실패하면 `plain_text`로 글만 적재하고 `llm_pending`. 자동으로 다시 인코딩하지 않는다.
  LLM이 `encode`·`vlm_page`(PDF만)·`plain_text` 중 고르면 캔버스 JSON `source.repair`에 남기고, 두 번째 적재(`repair.redo`)가
  적용한다. `encode`가 또 실패하면 시도 횟수를 늘리고 다음 배치에 다시 묻는다(3번이면 `raw_only`). `vlm_page`는 글이 없는 쪽을 포함해 모든 쪽에 VLM
  작업을 만들고 처리될 때까지 글만 뽑은 내용을 `vlm_pending`으로 둔다. 글 추출까지 실패하는 원본은 조각 없이 `raw_only`로 끝낸다.
  LLM이 답을 주지 못한 횟수도 세어(`repair_failures`) 3번이면 `plain_text`로 끝낸다.
- 그림 영역: VLM이 3번 실패한 영역(4.1 `failed`)은 LLM이 그 그림을 보고 `vlm_to_table`·`vlm_describe`·`none`을 고른다.
  고른 변환기가 성공하면 `done`(`vlm_parsed`), 실패하거나 `none`이면 이유를 `[LLM 주석]`으로 남기고 그 조각은 `raw_only`.

LLM 주석은 기획서 값 유형의 "AI 해석"이다. 숫자로 쓰지 않는다.

- 숫자: DuckDB에 들어가는 숫자는 모두 코드 변환기가 원문에서 읽고 검산한 것이다(`AGENTS.md` 4장). LLM은 변환기와 설정만 고른다.
  예외는 VLM이 차트·이미지 쪽을 표로 옮긴 값(`vlm_parsed`)이다. 이 값은 ChromaDB 조각의 글로만 들어가고 `[VLM 판독, 확인 필요]`가
  붙으며 DuckDB에는 들어가지 않는다.
- 다시 돌릴 때: 수리 목록·VLM 작업·주석은 원본에 붙어 저장되므로, 같은 원본이면 `llm_parsed`·`raw_only`·`done`은 다시 부르지 않는다.
  다시 묻는 것은 `llm_pending`과 `failed` 영역(한 번)뿐이다.
- 범위: 이 루프와 VLM은 공용 문서 배치(`loaders.sync`)에만 쓴다. 사용자 업로드(자료 준비)는 이 경로를 지나지 않는다.

## 5. 캔버스 JSON과 ChromaDB (`loaders/ir_documents.py`)

**회사 이름** (#946): IR 카드와 IR·정기공시 원문·읽지 못한 잠정실적 글의 조각 메타 `company`는 아래 순서로 정한다(`ir_documents.company_name`).

1. `COMPANIES`(통신 4곳 고정: SKT·KT·LGU+·SKB). 지금 4곳은 늘 이 값이라 요청 이름과 달라도 조각·`doc_version`이 바뀌지 않는다.
2. 적재 요청의 회사 목록(`loaders/sync.py`의 `targets`, #904)의 `short_name`. 요청에 회사 목록이 없으면(예전 backend) 수집 설정의 회사로 채운 목록이다. 요청 항목에 이름이 없어 짧은 이름이 고유번호로 채워진 회사는 이름을 모르는 것으로 보고 빼서(`sync._names`), 고유번호를 회사 이름으로 적재하지 않는다.
3. IR은 링크 수집기가 메타에 남긴 `short_name`·`corp_name`(#915).

셋 다 없으면 그 문서는 `load_failed:ValueError`로 남는다. PDF가 그대로라 앞 결과를 다시 쓸 때도 카드의 회사 이름이 바뀌면 캔버스 JSON을 다시 쓴다(`changed`). `dart_documents.py`·`ir_documents.py`를 직접 실행할 때의 기본 대상(`COMPANIES`·`IR_CORPS`)은 손으로 돌릴 때만 쓰는 값이고, 배치는 요청의 회사를 넘긴다.

캔버스 JSON: `data/documents/ir/<corp>/<YYYY>Q<n>.json`

| 키 | 내용 |
|---|---|
| `document_key` | `ir:<corp>:<YYYY>Q<n>` |
| `card` | 문서 카드 `Doc`(`docs/frontend/api-spec.md`): `kind = "ir"`, 회사, 제목, 발행처, 발행일, 출처 주소. 요약·수치·태그는 비워 둔다 |
| `source` | 원본 경로·sha256·인코더 버전·쪽 수·쪽 크기·경고 |
| `blocks`, `tables` | 인코더 결과. 표는 원문 격자(`rows`)와 칸(`cells`), 놓인 블록(`block_id`) |
| `vision` | VLM 작업 목록과 결과(4.1) |
| `units`, `chunks`, `figures` | 카드 단위, 조각, 수치(`f`번호) — 아래 |

같은 원본·같은 인코더 버전이면 다시 인코딩하지 않는다. 그 문서의 VLM 결과가 새로 생기지 않았고 ChromaDB에 조각이 있으면
ChromaDB도 다시 쓰지 않는다.

카드 단위(`units`)와 조각(`chunks`)
- 카드 단위: 사용자가 캔버스에서 고르고 보는 정보 단위. IR은 슬라이드 한 장(`unit_id = <문서 키>#p<쪽>`), 정기공시는
  절 하나(`장 > 절`, `unit_id = <문서 키>#s<순번>`). 길이로 자르지 않는다. 제목만 있는 장 머리는 카드로 만들지 않는다.
  카드마다 제목, 원본 범위(`block_ids`, 쪽), 수치(`figure_ids`), 본문 글을 둔다.
- 숫자 표는 임베딩하지 않는다(5.3). 조각에는 표 자리에 `[원문 표 <표 ID>] <표 제목>` 한 줄만 남기고 표는 DuckDB 판에 넣는다.
  글이 대부분인 표(숫자 칸이 채워진 칸의 30% 미만: 이사회 구성, 제재 내역, 회사 개요 등)는 근거 문장 검색에 쓰이므로 조각으로도 넣는다.
- 조각: 카드 안에서만 만든다. 제목과 그 아래 글은 한 덩어리, 표는 표 하나가 한 덩어리이고 글과 섞지 않는다. 덩어리가
  250자(임베딩 모델 최대 128토큰)를 넘으면 문단은 문장, 표는 행 단위로 나누고 나뉜 표 조각마다 머리글 행을 붙인다. 표 행은 글자
  수로 자르지 않는다. 문장 하나가 250자를 넘으면 공백에서 나눠 숫자나 낱말 가운데를 자르지 않는다.
- 수치(`figures`): 코드가 해석한 표 칸(`tables[].cells`)에서 값이 있는 칸마다 `f<번호>`(문서 안 순번), 행 이름, 열, 값, 단위,
  기간, 원본 블록을 둔다. 근거 ID `doc:{문서 버전}#f{번호}`가 이 번호를 가리킨다. VLM이 옮긴 표와 공시 표로 바꾼 표(5.2)는 넣지 않는다.
- 검색: 조각으로 찾고 `unit_id`로 모아 카드 순위를 매긴다. 카드를 고른 뒤에는 `unit_id`로 걸러 그 카드 안에서만 다시 찾는다.
- 카드 본문은 ChromaDB 컬렉션 `document_units`에 카드 하나씩(`id = unit_id`, 문서 = 본문, 임베딩 = 제목) 넣는다. 조각에는
  본문을 복사하지 않는다.
- 빼는 것: 읽지 못한 영역(`needs_vision`), 빈 쪽·장식 쪽. 차트 안 글자는 `[차트 안 글자]`를 앞에 붙여 넣는다.
  `vlm_page`(4.2)로 쪽 전체를 맡긴 문서는 VLM 결과가 오기 전까지 글만 뽑은 내용을 넣는다.
- 발행일이 없는 IR은 적재하지 않는다(C9).
- 문서 하나에서 오류가 나면 그 문서만 `failed_docs`에 남기고 다음 문서로 넘어간다.

ChromaDB(`chromadb==1.5.9`, 컬렉션 `documents`, 코사인)
- 임베딩: `PARSER_EMBED_MODEL`(`skala3-telescope/kf_deberta_ft-finale`)로 띄어쓰기를 되살리기 전 글(`embed_text`)을 넣는다.
- 문서 본문: 화면에 보일 글(`display_text` 기준).
- 메타데이터: `embed`(임베딩 모델과 판 `<모델>@<커밋>`. 검색하는 쪽은 같은 모델·판으로 만든 검색어 벡터만 써야 하고, 이 값으로 거른다), `document_key`, `doc_type`(`IR`/`DART`), `corp_code`, `company`, `period`, `rcept_no`, `report_code`, `published_date`·`valid_to`(정수 `YYYYMMDD`),
  `page`, `section`, `unit_id`, `unit_title`, `block_ids`, `figure_ids`, `table_ids`(이어진 공시 표 ID, 5.2. 없으면 빈 문자열), `kind`(`text`/`table`), `vlm`(VLM 결과가 섞인 조각), `parse_status`·`parse_note`·`parse_error`(4.2, 조각 안에서 가장 나쁜 태그, 오류 종류, 없으면 빈 문자열), `about_skb`, `source_file`, `sha256`, `encoder`, `embed`, `text_hash`, `doc_version`(5.4).
- `text_hash`: 조각의 `embed_text`(카드는 본문)에서 연속 공백을 하나로 줄이고 앞뒤 공백을 지운 글의 SHA-256 앞 16자. 분기마다 되풀이되는
  문단(회계정책, 회사 개요 등)은 기간이 달라도 같은 값이 된다. retrieval이 검색 결과에서 같은 글을 하나로 묶는 데 쓴다(`api-spec.md` 3.5).
  2026-12-03 로컬 사전 적재 표본(정기공시 63건, 회사별로 고르지 않음, SKT 2건)에서 조각 86,983개 중 33,733개가 같은 회사의 앞선
  조각과 글이 같았다(31,743개는 다른 분기 보고서). 예: LG유플러스 「II. 사업의 내용 > 7. 기타 참고사항」의 UHD 방송 문단이 2020Q4~2026Q3
  24개 판에 그대로 있다. 30자 미만 표 머리 조각(`전기말 (단위 : 백만원)` 등) 3,598개도 여기에 든다.
  지문(5.4)에 넣지 않는다. `embed_text`가 이미 지문에 있어 같은 정보이고, 넣으면 모든 판이 새로 임베딩된다. 이미 적재된 판은 다음 배치의
  메타데이터 갱신(`_refresh`)이 벡터를 다시 만들지 않고 값만 채운다.
- #144에 적었던 다른 메타데이터는 아래 값으로 대신한다. 따로 두지 않는다.
  - `parser_version`: `encoder`(`docling-<판>/<PARSER_VERSION>/enc-<판>`)와 `doc_version`.
  - `has_table`: `kind = 'table'`(표만 든 조각) 또는 `table_ids`가 비어 있지 않음(표 자리 한 줄이 든 조각).
  - `note_table`: 따로 두지 않는다. 주석 표인지는 `table_ids`의 묶음 코드(`D8…`)나 DuckDB `doc.doc_table.note_no`(5.3)로 안다.
- 주소: `CHROMA_URL`(예: `http://chroma:8000`). `CHROMA_URL=local`일 때만 `<data_dir>/chroma` 파일을 쓴다. 배치(`loaders.sync.load`)에서
  값이 없으면 문서 적재 단계를 실패로 남긴다(배포의 작업 폴더는 파드가 재시작되면 지워지므로 조용히 로컬에 쓰지 않는다).
  임베딩 모델 환경변수(`PARSER_EMBED_MODEL`)가 없을 때도 같다. 문서 단계를 모두 건너뛰고 `embed`는 비우며 문서 목록은 빈 목록이다(#337).
- 그 `document_key`의 조각 수와 `chunks_hash`(카드·발행일·원본 경로·조각 글의 지문)가 캔버스 JSON과 같으면 다시 쓰지 않는다. 다르면 지우고 다시 넣는다(쓰다 실패한 문서도 다음 배치가 고친다).
- ChromaDB 적재가 실패해도 새 DuckDB 판은 성공으로 둔다. 잠정실적·IR 적재 통계와 오류는 작업 로그에 남긴다. 작업 결과 모양(`ai-contract.md` 2.13 `{ duckdbPath, filings, replaced, collected }`)은 바꾸지 않았다.

예측모델 `input_2_chunks`의 `IR`(문장)·`IR_TABLE`(표 행)은 캔버스 JSON의 `blocks`·`tables`에서 만든다.

### 5.2 정기공시 원문 글 (`loaders/dart_documents.py`)

사업·반기·분기보고서 원문 XML의 본문(`<접수번호>.xml`)을 IR과 같은 인코더(`encode`)와 같은 조각 규칙으로 적재한다.
첨부(감사보고서 `_00760`, `_00761` 등)는 넣지 않는다.

- 문서 키 `dart:<접수번호>`, 캔버스 JSON `data/documents/dart/<corp>/<접수번호>.json`. 문서 카드(`card`)는 없다
  (`Doc.kind`에 공시 원문 종류가 없다. 공시는 화면에서 공시 표 카드로 본다).
- 카드 단위는 절(`section_path` 앞 두 단계). 절 제목 블록은 자기 절 카드에 넣는다.
- 원문의 `&cr;`는 조각에서 공백으로 바꾸고, 절 제목에서는 지운다. 문단을 `&cr;`에서 나누지는 않는다(나누면 `(단위: 백만원)`
  문장이 표 문맥에서 밀려나 단위를 잃는다. KT 2021 사업보고서 표 6개로 확인).
- 절 경로: `SECTION-n`의 `TITLE`은 n단계 제목이다. `TABLE-GROUP` 안의 `TITLE`은 표 묶음의 제목이라, 그 자리의 바로 아래 단계로 두고
  묶음이 끝나면 앞의 경로로 되돌린다(`최대주주 변동내역`·`소액주주현황` 같은 표 제목이 장 제목을 덮어쓰지 않게).
- 긴 문단(주석의 회계정책은 한 문단이 2만 자를 넘는다)은 조각을 만들기 전에 250자 이하 문장 단위로 나눈다(IR도 같다).
- 원문의 표와 글은 모두 적재한다. 빼는 것은 숫자가 DuckDB에 그대로 있는 표뿐이고, 뺀 자리에는
  `[공시 표 <접수번호>:<묶음 코드>] <연결|별도> <재무제표 이름>`(주석은 `<연결|별도> 주석 <묶음 제목>`, 예 `연결 주석 12. 유형자산`) 한 줄을 남긴다. 이 ID는 retrieval 공시 표 조회의 `tableId`와 같은 형식이고,
  조각과 카드 메타데이터 `table_ids`에도 넣는다. 캔버스 JSON에는 `table_pointers`(바꾼 표), `table_links`(남기고 이은 표)로 남긴다.
- 표가 DuckDB에 있는지는 절 이름이 아니라 원문 XML에 DART가 붙여 둔 표시로 판단한다. 인코더가 이 표시를 남긴다.
  - 블록과 표의 `marks.group`: 표 묶음의 `TABLE-GROUP ACLASS`. XBRL에서 만들어진 묶음은 `{XBRL}`로 시작한다
    (재무제표 `{XBRL}BS_C`·`IS_C2`·`IS_C3`·`EF_C`·`CF_C`, 별도는 `_S`, 주석 `{XBRL}NT_C_D822100`처럼 뒤가 묶음 코드).
  - `marks.section_code`: 절 제목의 `TITLE AASSOCNOTE`(예: `D-0-3-2-0` 연결재무제표).
  - 칸의 `code`·`context`: `TE`의 `ACODE`(개념)·`ACONTEXT`(맥락). 2024년 이후 공시에 있다.
- 묶음 찾기: 재무제표 묶음 표시는 `stmt.statement`의 종류·연결/별도로(`BS`→BS, `IS2`→IS, `IS3`→CIS, `EF`→SCE, `CF`→CF),
  주석 묶음 표시는 `main.role`의 묶음 코드로 그 공시의 묶음을 찾는다. XML만 있는 공시는 변환기가 실제로 바꾼 표
  (`stmt.statement.doc_table_no`)가 그 묶음이다.
- 묶음이 그 공시의 `main.role`에 있어야 표를 빼거나 잇는다. retrieval은 `main`만 읽으므로, 정정으로 `main`에서 빠진 최초 공시는
  `stmt`에 재무제표가 있어도 표를 그대로 적재하고 표 ID를 붙이지 않는다.
- 표를 빼는 묶음은 retrieval이 표 ID로 돌려줄 수 있는 것뿐이다. 재무상태표·손익계산서·포괄손익계산서·현금흐름표(`D2`~`D5`, `_SERVED`)와
  표준 주석 중 끝자리가 0·5인 묶음(`D8xxxx0`·`D8xxxx5`, `_SERVED_NOTE`, #305·#423)이다. retrieval `stores/duckdb/xbrl.py`의
  `is_statement`·`is_note` 범위 안이다. 자본변동표(`D6`), 끝에 글자가 붙은 세부 묶음(`D822100a`), 회사가 만든 주석(`U8…`)은
  표를 그대로 적재한다. `D6`·`D8`의 나머지는 `table_ids`만 붙이고, `U…`는 retrieval이 표 ID로 돌려주지만 이번 범위가 아니라(적재 쪽 `_TABLE_ID`가 `D` 뒤 숫자 여섯 자리만 받는다) 잇지 않는다.
- 묶음을 찾았어도 표의 숫자 칸이 모두 retrieval 공시 표 조회가 그 표 ID로 돌려주는 칸에 있을 때만 표를 뺀다
  (`dart_documents.served`). DB에 사실이 있는 것만으로는 부족하다. retrieval `stores/duckdb/tables.py`와 같은 규칙으로 칸을 정한다.
  재무제표:
  연결/별도 축 말고 다른 축이 붙은 사실은 빼고, 표의 연결/별도와 같은 사실만, 그 묶음 표시 구조에 있는 개념의 행만, 그 묶음에 붙은
  기간의 열만(기간 표의 잔액 행은 기말 또는 기초 전날 값), 같은 개념·기간이 여러 번이면 앞의 것. 칸에 `context`가 있으면
  `(code, context)`로, 없으면 단위를 적용한 값으로 본다. 하나라도 없으면 표를 그대로 적재하고 `table_ids`만 붙인다
  (예: 부문·구성요소 축이 붙은 칸, XML 변환이 옮기지 않는 전기초 열, 주석 번호 열이 있는 재무제표).
  주석(`loaders/note_cells.py`, retrieval `_note_table`과 같은 규칙): 연결/별도 축으로 거르고 나머지 축의 멤버로 행을 나눈다. 합계(기본)
  멤버는 멤버 조합에서 빼 축이 없는 합계 행으로 보고, 하위 표(`…Table`)에 걸린 축과 멤버만, 그 묶음에 붙은 기간의 열에 어느 행에서도 읽히지 않는 시점 값의 열을 더한다.
  retrieval의 표 규칙이 바뀌면 `served`·`note_cells`도 같이 바꾼다. `loaders/tests/test_table_pointers.py`가 retrieval 코드와 테스트 적재본으로
  두 규칙이 같은 칸을 내는지 확인한다. 로컬 판(공시 96건)에서도 재무제표 768개, 주석 1,704개 묶음의 칸이 모두 같았다(2026-12-04).
- 묶음이 그 공시의 DuckDB에 없으면 표를 그대로 적재한다. XBRL에 주석이 없는 2023년 이전 공시의 주석 표, 정정으로 `main`에서
  빠진 공시의 재무제표·주석 표, 표시가 없는 표가 모두 여기에 든다.
- 수치 번호(`f<번호>`)는 표를 뺐는지와 상관없이 원문의 표 칸 순서로 매긴다. 뺀 표의 번호는 목록에만 없다.
- `statements_db`(이 배치가 만든 DuckDB 판) 없이 부르면 아무 표도 빼지 않는다.
- 기준 시점: `published_date` = 접수일. 같은 보고서(회사·보고서 종류·기간)의 정정공시가 나오면 이전 판의 `valid_to`에
  정정 접수일을 적는다. 검색은 `published_date <= 기준일 < valid_to`로 그 시점에 유효한 판 하나만 본다.
  원문 글은 줄 단위로 정정을 덮어쓸 수 없어 판 단위로 바꾼다(숫자는 #248처럼 최초 공시가 기본이고 정정된 줄만 바뀐다).
- 전체 요약(`loaders/summaries.py`): `ready`인 공시마다 OpenAI로 5~8문장 요약을 만든다. 입력은 `회사의 개요`·`사업의 내용`·`경영진단` 장과
  `요약재무정보` 절이고(`[원문 표 …]` 자리는 표 내용으로 채운다), 20만 자를 넘으면 절마다 같은 길이로 자른다.
  - 숫자는 입력 원문에 있는 것만 남긴다. 없는 숫자가 있으면 한 번 다시 쓰게 하고, 그래도 있는 문장은 지운다.
    숫자가 있는지만 보며, 항목이나 단위를 잘못 붙인 경우는 잡지 못한다.
  - `documents/summaries/<해시>.json`에 두고, 입력·프롬프트 버전·모델이 같으면 다시 만들지 않는다.
  - 문서 목록 항목의 `summary`·`summaryVersion`(`프롬프트 버전:모델`)으로 넘긴다. 조각·내용 버전에는 넣지 않는다.
  - 실패해도 원문은 적재한다. API 오류처럼 다시 하면 될 수 있는 실패는 `dart_documents.pending`에 세어 다음 배치가 문서 단계를 다시 한다.
    남는 문장이 없거나 응답이 잘렸거나 입력 한도를 넘은 실패는 `summaries/<해시>.json`에 표시해 두고, 입력·프롬프트 버전·모델이 바뀔 때만 다시 한다.
  - `OPENAI_API_KEY`가 없으면 요약하지 않는다. 키 유무·프롬프트 버전·모델은 문서 단계 지문에 들어가, 바뀌면 다음 배치가 문서 단계를 다시 한다.
  IR 조각은 `valid_to`가 `99991231`이다.
- 메타데이터는 IR과 같고 `doc_type = "DART"`, `rcept_no`, `report_code`, `valid_to`가 채워진다. 쪽이 없어 `page = 0`.

### 5.3 원문 표 (DuckDB `doc`, `loaders/doc_tables.py`)

숫자 표의 목적은 표를 찾아 숫자를 꺼내는 것이라 임베딩하지 않는다. 금액 크기는 임베딩이 잘 구분하지 못하고(기술 보고서 6장),
숫자 표가 조각의 60% 이상을 차지해 적재 부담만 크다. 대신 배치가 만드는 DuckDB 판에 원문 표를 그대로 넣어, 낱말로 찾고 표 ID로 꺼낸다.
DuckDB 판에 묶이므로 같은 판이면 같은 표가 나온다.

- 대상: 정기공시·IR 캔버스 JSON의 표 중 공시 표 ID로 바꾼 표(5.2)를 뺀 전부. VLM이 옮긴 IR 표도 넣는다(`origin = 'vlm'`).
- 표 ID: `<문서 키>#t<표 번호>`(예 `dart:20220316000250#t96`, `ir:00231363:2026Q3#t3`), VLM 표는 `<문서 키>#v<블록 ID>-<순번>`.
  조각과 카드 메타데이터 `table_ids`에 이 ID가 들어가, 근거 조각에서 표로 바로 이어진다. XBRL 묶음과 이어진 표는 `xbrl_table_id`도 둔다.
- `doc.doc_table`: 표 한 줄. `table_id`, `document_key`, `doc_type`, `corp_code`, `rcept_no`, `period`, `published_date`, `valid_to`,
  `block_id`, `table_no`, `page`, `section_path`, `title`, `unit`, `origin`(`code`·`vlm`), `xbrl_table_id`, `parse_status`(칸이 어긋난 표는 `column_misaligned`, 4장), 행·열 수,
  원문 격자 `rows`, 낱말 검색용 `row_labels`, 주석 키 `note_no`·`note_basis`(아래).
- `doc.doc_cell`: 코드가 해석한 칸(`tables[].cells`) 한 줄. `row_label`, `row_path`, `col_path`, `text`, `value`, `value_base`, `unit`, `period`, `src_ref`.
  VLM 표는 칸 해석이 없어 격자만 있다.
- 주석 키(#423): 정기공시 주석 절의 표에 주석 번호 `note_no`(`"12"`, `"19-1"`, 제목 하나가 두 주석이면 `"17, 18"`)와
  `note_basis`(`consolidated`·`separate`)를 둔다. retrieval이 XBRL 주석이 없는 공시(2023년 3분기까지, SK브로드밴드 전체)에서도
  `(접수번호, 주석 번호, 연결/별도)`로 원문 주석 표를 찾게 하려는 것이다. 그 밖의 표는 둘 다 `NULL`이다.
  - retrieval 쓰임(#425): 주석 찾기(`/filings/notes`)는 공시에 XBRL 주석 묶음이 하나도 없을 때만 이 키로 원문 표를 돌려주고,
    XBRL 주석이 있는 공시는 XBRL 표만 돌려준다(섞지 않는다). `note_basis`는 SQL로 거르고 번호는 `xbrl.note_matches`로 비교해
    `"17, 18"`은 17로도 18로도 찾는다. 원문 표 항목에는 `source: doc`과 `origin`을 붙인다(아래 숫자 쓰임).
    접수번호를 정한 조회라 기준 시점은 `published_date <= 기준일`만 보고 `valid_to`는 보지 않는다(정정본이 나온 뒤에도 그 접수번호의 표를 준다).
  - 연결/별도: 절 표준 코드 `marks.section_code`가 `D-0-3-3-0`(연결재무제표 주석)이면 연결, `D-0-3-5-0`(재무제표 주석)이면 별도.
  - 번호: 주석 절의 첫 블록(절 제목)을 뺀 블록을 차례로 읽으며, 글 첫머리나 문장 사이에 지금보다 주 번호가 1~3 큰 `N.`·`N-1`, 또는 같은
    주석의 하위 번호가 하나 큰 `N-M`이 나오면 다음 주석으로 넘어간다. 표에는 그 시점의 번호를 붙인다. 제목 블록 하나에 번호가 여럿이면 함께 쓴다. 앞 번호보다 작은 번호는 주석이 아니다
    (원문 변환에서 `21.`의 앞자리가 잘린 `1.` 등).
  - 다음 주석 번호가 1보다 크게 건너뛰면 그 사이 주석의 제목을 놓친 것이라, 건너뛰기 전 주석 구간의 표에는 키를 붙이지 않는다.
  - 다음 주석으로 넘어가지 못한 채 글 안에 지금보다 주 번호가 작은 `N.`·`N-M`이 나오면 번호 흐름을 잃은 것이라, 그 뒤 표에는 다음 주석이 나올
    때까지 키를 붙이지 않는다. 원문에 주석 묶음이 통째로 한 번 더 실린 공시(KT `20220516002517` 별도 주석)에서 마지막 주석 번호가 반복된
    묶음 전체에 붙던 것을 막는다.
  - 검증: XBRL 주석이 있는 공시에서 XBRL 표시를 가리고 뽑은 키가 표시된 주석 표 10,396개 모두 묶음 제목의 번호·연결/별도와 같았다.
    XBRL 주석이 없는 공시는 주석 절 표의 82~99%(KT 82, LG유플러스 94, SK브로드밴드 90, SKT 99%)에 키가 붙는다. 이 공시들에서 회사별
    40개씩 뽑은 표 160개를 원문만 보고 따로 판정한 번호와 비교하면 158개가 같았고, 다른 2개는 위 반복 묶음의 표로 지금은 키가 붙지 않는다
    (2026-12-04).
- 단위 재계산: 쓰기 직전에 표마다 `parsers.tables.recompute_units`로 칸의 `unit`·`value_base`·`note`만 현재 규칙으로 다시 정한다(#353).
  표 구조(머리글 행·라벨 열·칸 위치)와 원문은 저장된 그대로 두고, 캔버스 JSON 파일은 고치지 않는다. 그래서 단위 규칙이 바뀌어도
  다시 인코딩하거나 ChromaDB에 다시 넣지 않고 다음 배치의 DuckDB 판부터 반영된다.
  공시서식 머리글과 주석 번호 열의 예외는 `docs/ai/unit-keyword-exceptions.md`에 따른다. 저장된 격자로 표 전체를 다시 분석하지 않는 것은
  격자에 원본의 머리글 표시(TH 등)가 남지 않아 표 41,500개 중 1,055개의 머리글 행 수가 달라지기 때문이다(2026-12-03 측정).
- 숫자 쓰임: `doc`의 숫자는 원문 표를 코드가 읽은 그대로이고 XBRL처럼 검산된 사실이 아니다. 재무 숫자 질의(`main`·`stmt`)와
  섞지 않는다. VLM 표는 `[VLM 판독, 확인 필요]`와 같은 뜻으로 `origin = 'vlm'`을 꼭 같이 보인다.
- 기준 시점: `published_date <= 기준일 < valid_to`(IR은 `valid_to`가 비어 있음).
- 쓰는 때: 문서 적재와 대체 루프의 두 번째 적재가 끝난 뒤 배치 마지막에 한 번 쓴다. 실패하면 영향받은 문서의 단계(IR은 `documents`,
  정기공시는 `dart_documents`, 문서가 없으면 `dart_documents`)를 `failedSteps`에 남긴다(백엔드가 받는 단계 이름을 늘리지 않으려고, #337).
  `CHROMA_URL`이나 임베딩 모델이 없어 문서 적재를 건너뛴 배치는 원문 표도 쓰지 않는다.

### 5.1 화면 차트 모양 (선언만, 구현은 다음 작업)

IR 표·차트를 frontend 대시보드 차트 컴포넌트(`components/dash/SvgChart.vue`)로 그릴 수 있게, 캔버스 JSON의 표와
`done`인 VLM 결과마다 `chart`를 frontend `Chart` 타입(`local/dashboard.ts`) 중 데이터 부분만 담아 둔다.
색(`c`)·숫자 서식(`fmt`, `axfmt`)·폭(`W`, `bw`, `pr`)은 화면이 정하므로 넣지 않는다.

| 원본 | `chart` |
|---|---|
| 막대 차트(`picture:bar_chart`) | `{ "type": "bars", "labels": [기간…], "series": [{ "name", "v": [숫자…] }] }` |
| 선 차트(`picture:line_chart`) | `{ "type": "lines", "labels": [기간…], "series": [{ "name", "v": [숫자…] }] }` |
| 그 밖의 표·차트 | `{ "type": "table", "cols": [열…], "rows": [{ "n": 행 이름, "v": [숫자 또는 글…] }] }` |

- 함께 두는 값: `block_id`(원본 위치), `unit`(표의 단위, 모르면 `null`), `vlm`(VLM 결과면 `true`), `period_hint`.
- 숫자는 코드가 읽은 값 그대로다. 숫자로 읽히지 않는 칸이 있으면 `bars`·`lines` 대신 `table`로 둔다.
- 이 데이터를 화면에 어떤 카드·API로 내릴지는 frontend·backend와 정한다(지금 `Doc`에는 자리가 없다).

## 6. 적재 결과 (2026-12-01, 로컬)

카드 단위 규칙으로 실제 데이터 사본 전체를 job-shell 데이터 적재 함수(develop판)에 묶음 함수를 끼워 돌린 결과다.
임베딩은 0 벡터로 대신했다(실제 임베딩은 일회성 적재 때 한다).

- 재무제표 판(#248 `load_zips`) 공시 96건(정정 대체 5), 잠정실적 공시 144건·수치 1,296개(`unresolved` 0, 모두 정기보고서
  최초 공시일로 대체 기록).
- IR 71건(KT 2022Q4는 발행일 없음으로 제외): 조각 9,609개. 정기공시 원문 102건(정정 판 6건 포함): 조각 179,913개.
  카드 단위 9,407개(`document_units`). 조각 189,522개 모두 고정 키(`parse_status`, `parse_error`, `unit_id`, `published_date`,
  `valid_to` 등)를 가진다. 태그는 `parsed` 187,828개, `vlm_parsed` 1,694개, 나머지 0개.
- VLM 827건 처리(쪽 옮기기·차트→표·그림 설명), 대기·실패 0. 대체 루프 단계는 실패가 없어 LLM 호출 0.
- 결과 키: `failedSteps` `[]`, `rawOnly` 0, `parsePending` 0. `CHROMA_URL`이 없으면 `failedSteps`에
  `documents`, `dart_documents`, `repair`가 남고 재무제표 판은 그대로 성공(같은 날 확인).
- 실패 경로는 일부러 깨뜨린 사본으로 확인: 잠정실적 행 이름 변경 → `llm_parsed`(값이 원본과 같음), 표 없는 공시 → 3번 뒤
  `raw_only`와 주석, Docling 실패 → 3번째 배치에서 `raw_only`, VLM 3회 실패 영역 → 그림 설명 주석, 잘못된 단위·행을 고른
  LLM 설정은 거부, API 연결 실패 → 대기(시도 횟수 그대로), 수집 네트워크 오류 → 대기 목록에서 다음 실행에 받음.
- 첫 전체 적재 시간(로컬, Apple M5 GPU 임베딩): 재무제표·잠정실적 약 7분, IR 인코딩 약 11분, VLM 약 27분, 원문 파싱·임베딩
  약 46분.

### 6.1 #306 반영 뒤 (2026-12-02, 로컬)

같은 사본을 job-shell 데이터 적재 함수(#281 연결판)로 끝까지 돌렸다. 임베딩은 0 벡터다.

- 정기공시 원문 102건의 표 40,621개: 공시 표 ID로 바꾼 표 632개, 나머지는 그대로 적재(그중 일부는 표 ID를 함께 붙임),
  어느 쪽에도 없는 표 0개. 글 블록도 조각에 없는 것이 0개다. 바꾼 표 632개는 retrieval `get_table`이 그 표의 숫자를 모두 돌려준다.
- 정기공시 조각 268,742개(#306 전 179,913개), IR 조각 9,609개(그대로), 카드 단위 9,407개. 조각과 카드 모두 `table_ids` 키를 가진다.
- 재무제표 판은 #306 전과 사실 수와 값이 같다(`stmt.fact` 94,837개, `main.fact_numeric` 236,712개). XML에서 바꾼 묶음 110개에
  `doc_table_no`가 들어갔다.
- 결과 키: `failedSteps` `[]`, `rawOnly` 0, `parsePending` 0, `statements`는 모두 0.
- 대체 루프는 일부러 깨뜨린 사본과 실제 LLM으로 확인했다.
  - 잠정실적: 행 이름을 바꾼 공시 → `parse_error`·`prelim_form`으로 `llm_parsed`(값이 원본과 같음). 실적 자료가 아닌 공시 → `not_target`,
    바로 `raw_only`. 코드가 거부한 설정은 다음 물음에 해 본 것으로 전달됨.
  - 재무제표: 제목을 바꿔 코드가 못 찾게 한 XML 보고서 → LLM이 표 10개를 고름 → 다음 적재에서 사실 597개가 코드가 찾았을 때와 같음.
  - 문서: 인코딩 실패 뒤 `encode`(다시 실패하면 3번째에 `raw_only`, 살아나면 `parsed`), `vlm_page`(쪽 작업 대기 → `vlm_parsed`),
    `plain_text`(바로 `raw_only`). 글 추출도 안 되는 파일과 LLM이 답을 못 주는 경우도 `raw_only`로 끝남.
  - 그림 영역: 실패로 바꾼 막대 차트는 `vlm_to_table`, 흐름도는 `vlm_describe`로 골라 `done`.

## 7. 남은 일

- 표를 빼는 묶음 넓히기: retrieval이 자본변동표(`D6`)를 돌려주게 되면 `_SERVED`를 넓힌다. 회사가 만든 주석(`U8…`)은 retrieval이
  이미 돌려주므로, 칸 비교를 확인한 뒤 `_TABLE_ID`·`_SERVED_NOTE`를 `[DU]`로 넓힐지 정한다.

- 카드 단위 화면: 절·슬라이드 카드를 캔버스에 띄우는 방식과 retrieval 응답 모양(카드 순위, `unit_id`로 카드 본문 꺼내기)은
  frontend·backend와 정한다. 지금 화면 설계의 문서 카드(`Doc`)에는 절 카드 자리가 없다.

- 공용 문서의 `DocumentVersion` 번호: backend와 정한 뒤 조각 메타데이터에 `document_version_id`를 채운다
  (`docs/erd/entities.md` 6장 미정). 그 전까지 retrieval의 허용 문서 필터(`allowed_document_ids`)와 이을 수 없다.
- retrieval `ChromaStore.search`: 질의 임베딩에 같은 모델이 필요하다. retrieval 이미지에 모델을 넣을지 정해야 한다.
- 임베딩 모델 판: `PARSER_EMBED_REVISION`(비우면 agent `services/agent/models.env`의 `PREDICTION_EMBED_REVISION`과 같은 커밋 `7dbdb04…`)으로 고정한다.
- 배포: `infra/k8s/ingestion-worker.yaml`에 `CHROMA_URL`(`http://chroma:8000`)이 없다. 없으면 문서 적재 단계가 실패하고 `failedSteps`에 남는다. `OPENAI_API_KEY`는 이미 있다. Docling 모델 가중치는 첫 실행 때 받는다.
- 저장소 경계: `docs/erd/entities.md`는 "ChromaDB는 자료 준비(ingest)만 쓴다"고 적었는데, 이 작업은 데이터 적재(`DATA_SYNC`) 배치가 공용 IR 조각을 쓴다. backend 문서(`entities.md` 3.3·678행, `datasync.md`)에 반영을 요청한다.


## 5.4 내용 버전 (#325)

- `doc_version = <문서 키>@<내용 지문 16자>`. ChromaDB `documents`·`document_units` 메타데이터, `doc.doc_table.doc_version`, 배치 결과 목록에 같은 값을 쓴다.
- 저장 ID는 `<doc_version>|<조각 ID>`, `<doc_version>|<본문 ID>`. 조각과 본문은 `doc_version`과 `unit_id`로 이어진다.
- 지문 입력: 원본 sha256, 인코더 판, 조각 규칙 판(`CHUNK_RULE`), 파싱 상태, 조각의 화면 글·임베딩 글·표 참조, 본문 제목·글, 수치 목록(`f` 번호·값),
  원문 표(표 ID·출처·상태·격자·칸 값), `embed`. 발행일·`valid_to`·문서 카드(날짜 포함)는 넣지 않는다. 키 정렬 JSON으로 직렬화한다.
- 같은 버전의 조각·본문이 다 있으면 재사용하고, 빠진 것만 채운다. 다른 버전은 새로 추가한다. 이전 버전은 지우지 않는다(정리 정책은 별도 협의).
- 문서 JSON은 `data/documents/versions/<doc_version>.json`에 버전마다 한 번 쓰고 고치지 않는다. 작업용 JSON(`ir/…`, `dart/…`)은 그대로 갱신한다.
- 중간에 멈춘 배치의 재개(#337): 문서 JSON·수리 목록·수집 파일은 모두 임시 파일(`.part`)에 쓴 뒤 바꿔 끼운다(대체 루프 포함).
  저장된 문서 JSON을 읽지 못하면 없는 것으로 보고 원본에서 다시 만들고, 대체 루프는 그 문서를 건너뛴다.
- 정기공시의 처리 규칙 판은 `source.rule_version`이다(내용 버전과 다름).
- `doc.doc_table`은 이번 배치 문서 목록의 버전 JSON에서 만든다(재사용 문서 포함). 날짜는 목록의 값을 쓴다.
- 배치 결과: `embed`(`<모델>@<커밋>`)와 `documentList`. 문서마다 `documentKey`, `docVersion`, `corpCode`, `docType`, `title`, `publishedDate`, `validTo`,
  `sourceFile`, `sha256`, `docJson`, `parseStatus`, `ready`, `reason`, `chunks`·`units`(만든 수), `storedChunks`·`storedUnits`(저장 후 다시 읽은 수).
  `ready`는 저장 후 읽은 수가 만든 수와 같고 원문 표 적재가 성공했을 때만 참이다. 적재에 실패한 문서도 `ready = false`와 사유로 목록에 남는다.
  job-shell이 이 목록을 backend 응답에 싣는 것은 backend 담당이다.


## 8. 바뀌지 않은 단계 건너뛰기

적재기(`loaders/sync.py`)는 단계마다 입력 지문을 계산해, 지난 판의 지문과 같으면 그 단계를 다시 하지 않는다. 지문 계산과 판단은 `loaders/stages.py`다.

### 8.1 단계와 지문 입력

| 단계 | 지문 입력 |
|---|---|
| `financials` | 회사 목록, `LOADER_VERSION`, 택소노미 폴더와 `loaders/statements/taxonomy*.json`, 임베딩 `모델@커밋`, 회사별 `dart_xbrl`·`dart_document` zip·`dart_pdf` 원본의 sha256, 수리 목록의 재무제표 항목(상태·변환기·인자·주석) |
| `prelim` | `PARSER_VERSION`, `financials` 지문, `dart_prelim` 원본, 수리 목록의 잠정실적 항목 |
| `market` | `PARSER_VERSION`, 회사 목록, `dart_company`·`stock_price` 원본 |
| `news` | `PARSER_VERSION`, 회사 목록, 네이버·구글 뉴스 원본과 링크 해석 결과, 기사 페이지 메타(`*.meta.json`) |
| `disclosures` (#512) | `PARSER_VERSION`, 회사 목록, 회사별 `dart_disclosure` 원본(목록 JSON·원문 zip), 원문을 빌려 쓰는 `dart_prelim` 원본, 분기 끝 날짜를 정하는 `dart_company` 원본 |
| `documents` | `PARSER_VERSION`, `ENCODER_VERSION`, `CHUNK_RULE`, `RULE_VERSION`, 임베딩 `모델@커밋`, `financials` 지문, IR·정기공시·잠정실적 원본, 수리 목록 전체 |

- 대체 루프(`repair`), 원문 표(`doc_tables`), 읽지 못한 잠정실적 글(`prelim_documents`)은 `documents`에 속한다.
- 선(`links`, #512)은 단계가 아니다. 앞 단계 결과 전부를 읽으므로 판을 만드는 날에는 맨 뒤에서 늘 다시 계산한다(`disclosure-loading.md` 6.1).
- 지문은 키 정렬 JSON의 sha256 앞 16자다. 단계마다 `RULES`의 규칙 판을 넣는다. **단계 코드나 DuckDB 스키마를 바꾸면 해당 규칙 판(`stages.RULES`)이나 버전 상수를 올린다.** 올리지 않으면 바뀐 코드가 건너뛰어질 수 있다.
- `financials`가 바뀌면 `prelim`·`documents`도 다시 한다(지문에 `financials` 지문이 들어 있고, 코드에서도 한 번 더 강제한다).

### 8.2 판단

- 비교 기준은 research가 시작 요청에 실어 보내는 활성 판의 지문(`previous.stageFingerprints`)이다. 워커가 기억한 지난번이 아니다.
- `previous`가 없거나(첫 적재·다시 만들기·지문 없는 판) 지문이 다르면 그 단계를 다시 한다. 지문이 같으면 건너뛴다.
- 다시 만든 단계가 하나라도 있으면 `previous.fetchDuckdb()`로 지난 판 파일을 받는다. 지난 판에 건너뛸 단계의 표(`stmt.report`, `main.prelim_filing`, `market.company`, `news.article`, `disc.filing`, `doc.doc_table`)가 없으면 그 단계를 다시 한다(`stmt.report`가 없으면 전부).
- 지난 판을 받거나 읽지 못하면(저장소 일시 오류 등) 전부 다시 만든다.
- 모든 단계가 같으면 판 파일을 받지 않고 만들지도 않으며 `unchanged: true`를 돌려준다.

### 8.3 새 판 만들기

- `financials`를 건너뛰면 지난 판 파일을 `out`으로 **복사**하고, 바뀐 단계만 그 복사본에 다시 쓴다. 지난 판 파일은 고치지 않는다(원문 표·잠정실적·시세·뉴스도 복사본에 그대로 들어 있다).
- `financials`를 다시 하면 새 DuckDB를 만들고(기존 규칙대로 검증 후 교체), 건너뛰는 `market`·`news`·`disclosures`는 지난 판에서 표를 옮긴다. 옮기지 못하면 그 단계를 다시 한다. 이때 `prelim`·`documents`는 반드시 다시 한다.
- `documents`를 건너뛴 날의 결과: `documentList`와 `embed`는 `null`이다(research가 기준 판의 목록을 옮긴다). `failedSteps`는 비어 있다.

### 8.4 결과

- `stageFingerprints`: 새 판의 전체 지문 맵. 건너뛴 단계는 지난 판의 값 그대로다.
- `stages`: `{ 단계: "skipped" | "rebuilt" }`. 시간 기록(`timings`)에는 건너뛴 단계도 `{ seconds: 0, ok: true, skipped: true }`로 남고, 지난 판에서 복사·옮긴 일은 `reuse`·`reuse_<단계>`로 나온다. 지문 계산은 `fingerprint`다.
- **깨끗하지 않게 끝난 단계의 지문에는 끝에 `!`를 붙인다.** 비교에서 절대 같지 않아 다음 적재가 그 단계를 다시 한다. 깨끗하지 않은 경우는 시세·뉴스·수시공시의 적재 실패와, 문서 단계의 실패·`failedSteps`·파싱 대기(`parse_pending`)·VLM 대기·대체 루프 대기(`pending`)·API 중단이다.

### 8.5 알려진 한계

- 지문은 적재 **시작 때** 입력으로 계산한다. 대체 루프가 같은 배치에서 수리 목록을 바꾸면 다음 적재의 지문이 달라져 한 번 더 다시 한 뒤 안정된다(다시 하는 쪽으로만 어긋난다).
- 뉴스는 매일 새 원본이 쌓이므로 `news`는 거의 매일 다시 한다. 시세도 마찬가지다.
- 문서 적재의 `again=True` 두 번째 훑기와 `fingerprint` 비용은 시간 기록으로 확인한다. 지문은 매번 원본 전체의 sha256을 읽으므로, 운영 첫 배치의 `load.fingerprint` 시간이 길면 크기·수정 시각으로 해시를 재사용한다.
