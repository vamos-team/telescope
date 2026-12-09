# collectors

외부 원본을 받아 그대로 저장한다. 파싱·가공은 하지 않는다.

| 파일 | 받는 것 | 저장 위치 |
|---|---|---|
| `dart_xbrl.py` | 정기공시의 재무제표 XBRL zip, DART 택소노미(택소노미는 손으로만 받는다. 적재 배치는 코드 옆 JSON을 읽는다) | `data/raw/dart_xbrl/`, `data/raw/dart_taxonomy/` |
| `dart_document.py` | 정기공시의 원문 XML zip (문장과 모든 표. PDF와 내용이 같음) | `data/raw/dart_document/` |
| `dart_disclosure.py` | 수시공시 목록과 원문 zip (주요사항·지분·기타·외부감사·거래소·공정위). 명세: `docs/ai/disclosure-loading.md` | `data/raw/dart_disclosure/` |
| `naver_research.py` | 애널리스트 리포트 목록 페이지(HTML)와 상세 링크 | `data/raw/naver_research/` |
| `ir_notice.py` | DART 기업설명회(IR) 개최 공시 원문 (IR 자료의 발표일·분기) | `data/raw/dart_ir_notice/` |
| `ir_pdf.py` | 통신 3사 분기 실적발표 IR 자료 PDF (회사 공식 IR 사이트) | `data/raw/ir/` |

## 원문 XML (`dart_document.py`)

OpenDART 공시서류원본파일 API(`document.xml`)로 사업·반기·분기보고서의 원문 zip을 받는다.

```bash
cd pipelines
python -m collectors.dart_document 00159023 --from 20260301 --to 20261130
```

- API 키: 환경변수 또는 저장소 루트 `.env`의 `OPENDART_API_KEY`
- 기간 기본값: 작년 1월 1일 ~ 오늘 (접수일 기준)
- 저장 파일 (공시마다 2개)

  ```
  data/raw/dart_document/<고유번호>/<접수번호>_<보고서코드>.zip    원문 (받은 바이트 그대로)
  data/raw/dart_document/<고유번호>/<접수번호>_<보고서코드>.json   공시 목록 API의 정보
  ```

  보고서코드: `11011` 사업 / `11012` 반기 / `11013` 1분기 / `11014` 3분기

- `.json` 필드: `corp_code`, `rcept_no`, `report_code`, `period`(보고서 이름의 `YYYY.MM`), `report_nm`, `rcept_date`(접수번호 앞 8자리), `source`
- zip 안에는 본문 XML(`<접수번호>.xml`)이 있다. 사업보고서에는 첨부 XML(`<접수번호>_<번호>.xml`, 감사보고서 등)도 들어 있다.
- 정정공시도 모두 받는다. 문서 버전은 새로 쌓고, 어느 버전을 쓸지는 적재 단계에서 정한다.
- 이미 받은 파일은 다시 받지 않는다. zip이 아닌 응답(오류)은 저장하지 않고 `DartError`를 낸다.

## IR 자료 (`ir_notice.py`, `ir_pdf.py`)

통신 3사(SK텔레콤 `00159023`, LG유플러스 `00231363`, 케이티 `00190321`)의 분기 실적발표 IR 자료 PDF를 받는다.
DART IR 공시에는 PDF가 없고, DART 웹의 첨부 파일은 `robots.txt`가 수집을 막는다. 그래서 PDF는 회사 사이트에서 받고,
발표일은 DART IR 공시에서 얻는다.

1. IR 개최 공시를 받는다. 발표일을 정하는 데 쓰므로 먼저 실행한다.

   ```bash
   cd services/ingestion-worker
   python -m collectors.ir_notice 00159023 00231363 00190321 --from 20210101
   ```

2. PDF를 받는다. 회사를 적지 않으면 3사를 모두 받는다.

   ```bash
   python -m collectors.ir_pdf --from 2021Q1 --to 2026Q3
   ```

- 저장 파일

  ```
  data/raw/dart_ir_notice/<고유번호>/<접수번호>.zip    IR 공시 원문 (받은 바이트 그대로)
  data/raw/dart_ir_notice/<고유번호>/<접수번호>.json   공시 목록 정보 + 개최일(event_date)·개최 목적·분기(fiscal_period)
  data/raw/ir/<고유번호>/<연도>Q<분기>.pdf              IR 자료 (받은 바이트 그대로)
  data/raw/ir/<고유번호>/<연도>Q<분기>.json
  ```

- `ir/….json` 필드: `corp_code`, `corp_name`, `fiscal_period`, `published_date`, `date_source`, `site_date`, `uploaded_date`, `reuploaded`, `url`, `file_name`, `collected_date`, `source`
- `published_date`(발표일): 기준 시점 필터에 쓴다.
  - 그 분기의 IR 공시가 있으면 개최일을 쓴다 (`date_source: "dart_ir_notice"`). 같은 분기의 정정공시는 접수번호가 늦은 것을 쓴다.
  - 공시가 없으면 회사 목록 날짜(`site_date`)와 올린 날(`uploaded_date`) 중 늦은 날을 쓴다 (`date_source: "site"`).
    회사 목록 날짜는 틀린 경우가 있다. 늦은 날을 쓰면 자료를 늦게 허용할 뿐, 미래 자료가 섞이지 않는다.
  - 분기 끝 이전 날짜는 버린다. 쓸 날짜가 없으면 `null`이다.
- `reuploaded`: 올린 날이 발표일보다 늦으면 `true`다. 회사가 발표 뒤에 파일을 고쳐 다시 올렸을 수 있다.
  사이트에는 마지막 판만 있으므로, 이 파일이 발표 당시의 판과 다를 수 있다.
- 이미 받은 분기는 다시 받지 않는다. 사이트의 파일 주소가 받아 둔 것과 다르면 덮어쓰지 않고 `changed`로 알린다.
- 목록에 없는 분기는 `missing`으로 알린다. PDF가 아닌 응답은 저장하지 않는다.

| 회사 | 목록을 얻는 곳 | 올린 날 |
|---|---|---|
| SK텔레콤 | 실적발표 페이지(`/investor/lib/announce.do`)에 연도를 POST로 보내고 HTML에서 IR 자료 링크를 읽는다. "연간 실적발표"는 4분기다 | 파일 주소의 `/qua/YYYYMMDD/` |
| LG유플러스 | 실적자료 JSON API (`/uhdc/fo/fcmm/cmpyitdu/atcl/v1/wopip`) | 첨부 파일 이름의 앞 8자리 |
| 케이티 | 실적발표 JSON API (`rdi.kt.com/corp/announcements/v1.0/achievements`). 한 번에 전체 연도를 준다 | 알 수 없음 (`null`) |

- 회사 사이트는 구조가 바뀔 수 있다. 바뀌면 그 회사의 목록 함수(`list_skt`, `list_lgu`, `list_kt`)만 고친다.

## 테스트

```bash
cd pipelines
python -m unittest discover -s collectors/tests -t .   # 가짜 API, 네트워크 없음
```
