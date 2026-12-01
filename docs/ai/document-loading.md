# 경영실적·IR 적재 명세 (#275)

통신 4사(SKT `00159023`, KT `00190321`, LG유플러스 `00231363`, SK브로드밴드 `00243988`)의 분기 경영실적이
나오는 순서대로 적재한다. 숫자는 DuckDB, IR 원문은 원본 PDF + 캔버스용 JSON + ChromaDB 조각으로 둔다.

## 1. 전체 흐름

backend 스케줄러(cron)가 데이터 적재 작업을 시작하면 job-shell `jobs/datasync.py`가 아래를 차례로 부른다.

| 순서 | 함수 | 하는 일 |
|---|---|---|
| 1 | `collectors.sync.collect(corp, start, end, raw_dir)` (회사마다) | 정기공시 XBRL → 잠정실적 공정공시 → 공정공시가 나왔는데 IR PDF가 없는 분기의 IR |
| 2 | `collectors.dart_xbrl.collect_taxonomy(raw_dir)` | XBRL이 참조하는 택소노미 |
| 3 | `loaders.sync.load(out, zips, taxonomy_dir)` | 재무제표 판(`loaders/statements` `load_zips`, `docs/ai/statement-loading.md`) → 잠정실적 추정 수치 → IR 문서 ChromaDB |

시점별로 쓰는 숫자:

| 시점 | DuckDB 숫자 | 문서 |
|---|---|---|
| 잠정실적 공정공시 ~ 정기보고서 접수 전 | 잠정실적(`status = 'estimate'`) | IR(같은 날 공개되면) |
| 정기보고서 접수 후 | 정기보고서 XBRL | IR |

잠정실적은 정기보고서가 나와도 지우지 않는다. "그 날부터 안 씀"을 `superseded_on`에 남겨, 그 사이 기준 시점으로
다시 분석해도 같은 숫자가 나오게 한다(`docs/backend/ai-contract.md` C9). IR은 숫자로 바꾸지 않고 문서로만 쓴다.

## 2. 수집

| 원본 | 수집기 | 저장 위치 |
|---|---|---|
| 정기공시 XBRL | `collectors/dart_xbrl.py` | `data/raw/dart_xbrl/<corp>/<접수번호>_<보고서코드>.zip` |
| 잠정실적 공정공시 | `collectors/dart_prelim.py` | `data/raw/dart_prelim/<corp>/<접수번호>.zip`, `.json`(공시 목록 한 줄) |
| IR 개최 공시 | `collectors/ir_notice.py` | `data/raw/dart_ir_notice/<corp>/` (IR 발행일의 근거) |
| IR PDF | `collectors/ir_pdf.py` | `data/raw/ir/<corp>/<YYYY>Q<n>.pdf`, `.json`(발행일·출처) |

- 잠정실적: OpenDART `list.json`의 `pblntf_detail_ty=I002`(거래소 공정공시) 중 이름에 `영업(잠정)실적`이 있는 공시.
  연결·별도가 따로 나온다. SK브로드밴드는 비상장사라 없다.
- IR: 공정공시 접수월로 분기를 정하고(1~3월 접수는 전년 4분기), 그 분기 PDF가 없을 때만 회사 사이트를 조회한다.
  SK브로드밴드는 자체 IR이 없어 SKT IR 안의 SKB 부분에 표시를 붙인다(5장 `about_skb`).
- IR 수집이 실패해도 배치는 실패로 만들지 않고 `collected[corp].ir.error`에 남긴다. 회사 사이트 장애로 DART 적재까지
  멈추지 않게 하려고 정한 규칙이다.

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
| `status` | `estimate` |
| `superseded_by`, `superseded_on` | 이 수치를 더 쓰지 않게 된 공시와 그 날. 같은 회사·분기·기준의 다음 공정공시(정정)가 있으면 그것, 없으면 같은 기간 말 정기보고서의 최초 공시(`stmt.filing`에서 `amends`가 빈 것)와 그 접수일. `stmt.fact_as_of`가 정기보고서 수치를 보여 주기 시작하는 날과 같다 |
| `source_zip`, `source_sha256` | 원본 |

`prelim_value`: `rcept_no`, `metric`(`revenue`, `op_income`, `pretax_income`, `net_income`, `net_income_controlling`),
`span`(`quarter` 당해 / `cumulative` 누계), `value`, `prev_value`(전기), `yoy_base`(전년동기), `qoq_pct`, `yoy_pct`,
`qoq_note`, `yoy_note`(흑자전환 등).

읽지 못한 공시는 건너뛰고 결과의 `skipped`(`접수번호:오류 종류`)와 작업 로그에 남긴다. 공시 하나 때문에 판 전체가 실패하지 않게 한다.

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
| `to_table` | 차트(`chart`). 안 글자를 읽은 차트도 숫자 순서가 섞여 있어 표로 다시 만든다 | 영역 → 표 |
| `describe` | 읽지 못한 사진·도식(`picture` + `needs_vision`) | 영역 → 검색용 설명 |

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

## 5. 캔버스 JSON과 ChromaDB (`loaders/ir_documents.py`)

캔버스 JSON: `data/documents/ir/<corp>/<YYYY>Q<n>.json`

| 키 | 내용 |
|---|---|
| `document_key` | `ir:<corp>:<YYYY>Q<n>` |
| `card` | 문서 카드 `Doc`(`docs/frontend/api-spec.md`): `kind = "ir"`, 회사, 제목, 발행처, 발행일, 출처 주소. 요약·수치·태그는 비워 둔다 |
| `source` | 원본 경로·sha256·인코더 버전·쪽 수·쪽 크기·경고 |
| `blocks`, `tables` | 인코더 결과. 표는 원문 격자(`rows`)와 칸(`cells`), 놓인 블록(`block_id`) |
| `vision` | VLM 작업 목록과 결과(4.1) |
| `parents`, `chunks` | 아래 조각 |

같은 원본·같은 인코더 버전이면 다시 인코딩하지 않는다. 그 문서의 VLM 결과가 새로 생기지 않았고 ChromaDB에 조각이 있으면
ChromaDB도 다시 쓰지 않는다.

조각
- 부모: 한 쪽(슬라이드), 1,000자를 넘으면 줄(문단·표 행) 경계에서 나눈다. 한 줄이 1,000자를 넘으면 그 줄만 넘는다.
- 자식: 부모 안에서 250자 이하(임베딩 모델 최대 128토큰). 표는 행 단위로 나누고, 나뉜 조각 앞에 머리글 행을 붙이되 머리글까지 250자 안에 들게 묶는다. 표 행은 글자 수로 자르지 않으므로, 머리글+행 하나나 행 하나가 250자를 넘으면 그 조각만 넘는다. 긴 문단만 문장·글자 수로 나눈다.
- 빼는 것: 읽지 못한 영역(`needs_vision`), 빈 쪽·장식 쪽. 차트 안 글자는 `[차트 안 글자]`를 앞에 붙여 넣는다.
- 발행일이 없는 IR은 적재하지 않는다(C9).
- 문서 하나에서 오류가 나면 그 문서만 `failed_docs`에 남기고 다음 문서로 넘어간다.

ChromaDB(`chromadb==1.5.9`, 컬렉션 `documents`, 코사인)
- 임베딩: `PARSER_EMBED_MODEL`(`skala3-telescope/kf_deberta_ft-finale`)로 띄어쓰기를 되살리기 전 글(`embed_text`)을 넣는다.
- 문서 본문: 화면에 보일 글(`display_text` 기준).
- 메타데이터: `document_key`, `doc_type`(`IR`), `corp_code`, `company`, `period`, `published_date`(정수 `YYYYMMDD`),
  `page`, `section`, `parent_id`, `parent_text`, `block_ids`, `kind`(`text`/`table`), `vlm`(VLM 결과가 섞인 조각), `about_skb`, `source_file`, `sha256`, `encoder`, `chunks_hash`(그 문서 조각 전체의 지문).
- 주소: `CHROMA_URL`(예: `http://chroma:8000`)이 있으면 서버, 없으면 `<data_dir>/chroma` 파일.
- 그 `document_key`의 조각 수와 `chunks_hash`(카드·발행일·원본 경로·조각 글의 지문)가 캔버스 JSON과 같으면 다시 쓰지 않는다. 다르면 지우고 다시 넣는다(쓰다 실패한 문서도 다음 배치가 고친다).
- ChromaDB 적재가 실패해도 새 DuckDB 판은 성공으로 둔다. 잠정실적·IR 적재 통계와 오류는 작업 로그에 남긴다. 작업 결과 모양(`ai-contract.md` 2.13 `{ duckdbPath, filings, replaced, collected }`)은 바꾸지 않았다.

예측모델 `input_2_chunks`의 `IR`(문장)·`IR_TABLE`(표 행)은 캔버스 JSON의 `blocks`·`tables`에서 만든다.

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

- 배치 함수(`make_data_sync_pipeline`)를 4사·2020-12-01~2026-12-01로 실제 원본 폴더에서 끝까지 돌림: 재무제표 판(#248 `load_zips`) 공시 96건(XBRL 90·XML 11 중 정정 대체 5, `main.fact_numeric` 236,712개),
  잠정실적 공시 144건·수치 1,296개, 2020Q4 IR 3건 새로 받음.
- 잠정실적: 144건 모두 판의 정기보고서로 대체일이 기록됨. 대체일과 판의 정기보고서 접수일이 다른 행 0.
  공시의 증감률과 읽은 값으로 다시 계산한 증감률이 다른 15/1,234건은 억원 반올림 차이.
- IR: 71건(3사 2020Q4~2026Q3, KT 2022Q4는 발행일 없음으로 제외), 조각 7,813개(표 4,966). 250자를 넘는 조각 103개는
  머리글+행 하나가 긴 경우 90개, 한 행·한 줄이 긴 경우 13개.
- VLM: 827건 처리(쪽 옮기기·차트→표·그림 설명), 대기 0, 실패 0. 같은 설정으로 다시 돌리면 VLM 호출 0, ChromaDB 다시 쓰기 0.
- 대체 루프 시험: 잘못된 키 → 10건 대기, 시도 횟수 그대로 / 맞는 키 → 10건 처리, 그 문서만 다시 적재 / 다시 실행 → 호출 없음.

## 7. 남은 일

- 공용 문서의 `DocumentVersion` 번호: backend와 정한 뒤 조각 메타데이터에 `document_version_id`를 채운다
  (`docs/erd/entities.md` 6장 미정). 그 전까지 retrieval의 허용 문서 필터(`allowed_document_ids`)와 이을 수 없다.
- retrieval `ChromaStore.search`: 질의 임베딩에 같은 모델이 필요하다. retrieval 이미지에 모델을 넣을지 정해야 한다.
- 배포: `infra/k8s/ingestion-worker.yaml`에 `CHROMA_URL`(`http://chroma:8000`)과 `PARSER_EMBED_MODEL`이 없다. 없으면 IR은 파드 안 임시 폴더의 Chroma로 가거나 적재가 실패한다(로그에만 남음). `OPENAI_API_KEY`는 이미 있다. Docling 모델 가중치는 첫 실행 때 받는다.
- 저장소 경계: `docs/erd/entities.md`는 "ChromaDB는 자료 준비(ingest)만 쓴다"고 적었는데, 이 작업은 데이터 적재(`DATA_SYNC`) 배치가 공용 IR 조각을 쓴다. backend 문서(`entities.md` 3.3·678행, `datasync.md`)에 반영을 요청한다.
