# 재무제표 적재 명세

- 코드: `services/ingestion-worker/loaders/statements/`, 수집은 `services/ingestion-worker/collectors/dart_xbrl.py` · `dart_document.py`
- 관련 이슈: #248(XML만 있는 공시를 XBRL로 바꿔 적재), 읽는 쪽 #265 · #266 · #263
- 코드에는 설명을 달지 않는다. 규칙과 테이블의 뜻은 이 문서가 기준이다.

## 1. 한눈에 보기

명령 하나로 DuckDB 파일 하나를 만든다. 파일 안에는 두 층이 있다.

| 층 | 이름 붙이는 법 | 무엇인가 |
|---|---|---|
| 기존 테이블 | `filing`, `fact_numeric` … (schema `main`) | 기존 적재기(`loaders/xbrl.py`)가 만드는 것과 같은 테이블 · 같은 열 · 같은 뜻. 그 모듈의 코드로 넣는다. XBRL에 든 사실 전부(재무제표 본문, 주석, 글)가 들어간다 |
| 재무제표 층 | `stmt.fact`, `stmt.filing` … (schema `stmt`) | 재무제표 본문만 다시 정리한 것. 줄마다 annotation이 붙고, 정정공시를 최초 공시에 잇고, 기준 시점으로 조회할 수 있다 |

기존 적재기와 견주면 이렇다.

| | 기존 적재기 | 이 적재기 |
|---|---|---|
| XBRL의 본문 · 주석 · 글 | 넣는다 | 같은 테이블에 같은 내용으로 넣는다 |
| XBRL이 없는 보고서(원문 XML만 있는 것) | 넣지 못한다 | XBRL 모양으로 바꿔 같은 테이블에 넣는다 (①) |
| 2023년 3분기 이전 형식 XBRL의 표시 구조와 묶음 | 읽지 못한다(숫자만 들어감) | 기본 택소노미와 합쳐 채운다 (②) |
| 재무제표 줄 단위 annotation, 정정공시 연결, 기준 시점 조회 | 없다 | 재무제표 층에 있다 (③) |
| 정정공시 | 정정본만 넣고 앞 접수번호는 `filing.replaces` | 기존 테이블은 같은 규칙. 재무제표 층은 최초 공시가 기본이고 정정본을 잇는다 |

읽는 쪽이 기존 테이블로 쓴 조회문은 고치지 않아도 된다.

## 2. 실행

`services/ingestion-worker` 폴더에서 돌린다.

```bash
python -m collectors.dart_xbrl 00159023 00243988 00190321 00231363 --from 20210101 --to 20261130
python -m loaders.statements <새 DuckDB 경로> 00159023 00243988 00190321 00231363
```

| 옵션 | 뜻 |
|---|---|
| `--raw-dir` | 원본 폴더. 기본은 저장소 루트의 `data/raw` |
| `--no-embed` | 임베딩 모델 없이 돈다. 문서 줄은 이름이 같은 것만 붙이고, 후보 계정명 단계를 건너뛴다 |
| `--supplement-xml` | 유형자산 증감표 보충(5.9)을 DART 원문 XML에서 한다 |

- 임베딩 모델은 환경변수 `PARSER_EMBED_MODEL`로 정한다(`parsers/align.py`). OpenDART 키는 수집기만 쓴다.
- 보고서 기간은 2020.12 ~ 2026.09로 거른다(`plan.PERIOD_FROM`, `PERIOD_TO`).
- 새 파일은 `<경로>.tmp`에 만들고 검증(6장)을 통과해야 그 경로로 바꾼다. 실패하면 기존 파일은 그대로다.

재무 데이터 적재 배치는 `loaders.sync.load`를 거쳐 `loaders.statements.store.load_zips(out, zips, corp_codes)`를 부른다. 옛 적재기 `loaders.xbrl.load(out, zips)`도 같은 택소노미 JSON을 읽는다. zip이 놓인 원본 폴더에서 XBRL 없음 표시와 원문 XML도 함께 읽고, 보고서 기간으로 거르지 않는다. 반환에는 기존과 같은 키(`filings`, `replaced`, `skipped_private`, `path`)가 들어 있다. 배치가 이것을 부르게 바꾸는 일은 job-shell 담당의 몫이다(9장).

## 3. 입력 파일

받는 일은 수집기가 하고, 적재기는 받아 둔 파일과 코드 옆 택소노미 JSON(5.10)만 읽는다(네트워크를 쓰지 않는다).

| 파일 | 내용 |
|---|---|
| `raw/dart_xbrl/<고유번호>/<접수번호>_<보고서코드>.zip` | XBRL 원본. 보고서 기간은 XBRL의 기간 말에서 읽는다 |
| `raw/dart_xbrl/<고유번호>/<접수번호>_<보고서코드>.noxbrl` | XBRL이 없는 공시의 표시(JSON: 접수번호, 보고서코드, 기간, 보고서 이름, OpenDART 응답) |
| `raw/dart_document/<고유번호>/<접수번호>_<보고서코드>.zip` + `.json` | 원문 XML과 공시 정보 |
| `raw/dart_pdf/<고유번호>/<접수번호>*.pdf` | 원문 PDF. 사람이 넣는다(수집하지 않는다) |

수집기(`collectors/dart_xbrl.py`)가 하는 일:

- 보고서 종류 × 기간마다 **최초 공시와 정정공시를 모두** 요청해, XBRL이 있는 공시는 다 받는다. 최초 공시가 있어야 공시일 기준 조회가 맞는다.
- OpenDART가 "XBRL 없음"(013 · 014)으로 답한 공시에는 `.noxbrl` 표시를 남기고 다시 묻지 않는다. 표시를 지우면 다음 실행 때 다시 묻는다.
- 어느 공시에도 XBRL이 없는 보고서는 최초 공시의 원문 XML을 받아 둔다.
- 보고서코드: 11011 사업 / 11012 반기 / 11013 1분기 / 11014 3분기.

## 4. 결과 DuckDB

### 4.1 기존 테이블 (`main`)

`filing`, `context`, `context_dim`, `unit`, `fact_numeric`, `fact_text`, `label`, `presentation`, `calculation`, `definition`, `role`, `fact_annotation`, `concept_match`. 열과 뜻은 `loaders/xbrl.py`의 모듈 설명과 같다. 공시 하나를 넣는 순서도 그 모듈과 같고(`main_tables.put_filing`), annotation은 그 모듈의 `_annotations`가, 이름표 채우기와 후보 계정명은 그 모듈의 `_fill_labels` · `_concept_match`가, 검증은 그 모듈의 `_validate`가 한다.

- XBRL 공시: 보고서마다 XBRL이 있는 가장 늦은 공시 하나를 넣고, 앞 접수번호를 `filing.replaces`에 남긴다(기존 규칙).
- `filing.loader_version`은 `statements-0.2/<파서 판>`이다.

더하는 것 ① — XBRL이 없는 보고서 (`main_tables.doc_as_xbrl`)

문서에서 만든 재무제표(5.4)를 XBRL 공시와 같은 모양으로 바꿔 같은 코드로 넣는다.

| 항목 | 규칙 |
|---|---|
| 사실 | XBRL에서는 (개념, 맥락, 단위)가 같으면 한 사실이다. 문서에는 같은 숫자가 표마다 따로 적혀 있어(당기순이익이 손익계산서 · 현금흐름표 · 자본변동표에) 처음 나온 칸만 넣는다. 값이 다른 칸이 있어도 처음 것을 넣고 개수를 결과에 남긴다(`doc_same_fact_other_value`). 재무제표 층에는 칸마다 다 있다 |
| `seq` | 재무제표 층 `stmt.fact`의 `seq`와 같다 |
| 값 | 원 단위로 바꾼 숫자. `value_text`도 그 숫자다(문서에 적힌 글자는 `stmt.fact.value_text`) |
| 개념 이름 | 붙인 개념 그대로. 못 붙인 줄은 `entity<고유번호>_doc_<종류>_<이름 해시>`. 기존 테이블은 `entity<고유번호>_`로 시작하는 개념을 회사가 만든 개념으로 보므로, 기존 후보 계정명 단계가 이 줄에도 후보를 붙인다 |
| 맥락 | `doc_<연결/별도>_<시작일>_<끝일>_<구성요소>`. 연결/별도는 XBRL과 같은 축 · 구성요소로 `context_dim`에 넣는다 |
| 단위 | `KRW`(`iso4217:KRW`), 주당 금액은 `KRWEPS`(`iso4217:KRW` / `xbrli:shares`) |
| 묶음(`role`) | 주소와 이름은 그 회사의 기간이 가장 가까운 XBRL 공시에서 같은 묶음 코드의 것을 쓴다. 기준 공시가 없으면 `document:role-<코드>`, 이름은 `[<코드>] <문서의 표 제목>` |
| 이름표 | 표준 이름표가 있는 개념은 `label` = 표준 이름표, 문서에 적힌 줄 이름은 역할 `documentLabel`(다를 때만). 그 밖의 개념은 `label` = 문서의 줄 이름 |
| 표시 구조 | 묶음의 맨 위 개념(재무상태표는 `ifrs-full_StatementOfFinancialPositionAbstract` 등) 아래에 문서의 줄 순서로 놓는다. 기준 공시에서 읽은 깊이가 더 깊은 줄은 앞 줄 아래에 둔다. `preferred_label`은 `documentLabel`이 있는 줄만 그것을 가리킨다. 기존 annotation 코드가 사실을 묶음에 붙일 때 구성요소를 세므로, 연결/별도 축과 자본 구성요소 축도 구조에 넣는다(자본 전체가 기본 구성요소) |

문서에서 온 공시인지는 `stmt.filing.source`(`xml` · `pdf`)로 안다.

더하는 것 ② — 2023년 3분기 이전 형식의 XBRL

기존 적재기는 이 형식의 연결선 파일을 읽지 못해 `presentation` · `calculation` · `role`이 비고, `fact_annotation`의 `role_uri` · `display_order`도 빈다. 여기서는 5.2의 방법으로 구조를 채운 뒤 같은 코드로 넣는다. 기본 택소노미에서 가져온 이름표는 그 공시가 쓰는 개념 것만 넣는다(zip에 있던 이름표는 모두 넣는다). 올려 두지 않은 판의 기본 택소노미를 쓰는 공시는 기존 적재기처럼 구조 없이 사실만 넣는다.

### 4.2 재무제표 층 (`stmt`)

| 테이블 | 한 줄이 뜻하는 것 | 주요 열 |
|---|---|---|
| `report` | 보고서(종류 × 기간) | `rcept_no` 기본 공시, `filings` 그 보고서의 모든 공시, `has_xbrl` · `has_xml` · `has_pdf`, `route` 읽는 길, `source_rcept_no` 실제로 넣은 공시, `status`, `note`, `supplement` |
| `filing` | 넣은 공시 | `rcept_date` 그 공시의 접수일, `source`(xbrl · xml · pdf), `source_file`, `source_sha256`, `base_taxonomy` 구조를 채울 때 쓴 기본 택소노미 판, `amends` 정정공시면 기본 공시의 접수번호 |
| `amendment` | 정정공시 | `amends` 기본 공시, `rcept_date`, `loaded` 값을 넣었는지, `facts`, `replaced` 기본 공시와 같은 줄 수, `changed` 그중 값이 달라진 줄 수, `added` 정정본에만 있는 줄 수, `note` |
| `fact_amendment` | 정정공시의 사실 ↔ 기본 공시의 같은 줄 | `default_rcept_no`, `default_seq`(정정본에만 있는 줄은 NULL), `rcept_no`, `seq`, `rcept_date`, `value_changed` |
| `statement` | 공시의 재무제표 묶음 | `role_code`, `role_uri`, `kind`(BS · IS · CIS · CF · SCE), `scope`(consolidated · separate), `definition`, `sj_div` 표준 양식, `doc_table_no` 문서에서 바꾼 묶음이면 그 원문 표 번호(XBRL 묶음은 NULL). 원문 적재가 이 표를 공시 표 ID로 잇는다(`document-loading.md` 5.2) |
| `fact` | 재무제표 본문 사실(원본) | `concept`, `context_id`, `scope`, `period_type`, `start_date`, `end_date`, `members`, `unit`, `decimals`, `value_text`, `value`, `source`. XBRL 사실은 값 · 이름 · 단위를 바꾸지 않는다. `(rcept_no, seq)`는 `main.fact_numeric`의 같은 사실이다 |
| `label`, `presentation`, `calculation` | 재무제표 묶음의 이름표 · 표시 구조 · 계산 구조 | `origin`: zip에 있던 것(`filing`)인지 기본 택소노미에서 온 것(`base_taxonomy`)인지 |
| `fact_annotation` | 사실이 재무제표에 나온 자리 | 아래 표 |
| `fact_movement` | 보충으로 넣은 증감 · 잔액 사실(5.9) | `parsers.facts.extract`의 행 |

`stmt.fact_annotation`의 열:

| 열 | 뜻 |
|---|---|
| `statement`, `role_code`, `display_order`, `depth` | 어느 재무제표의 몇 번째 줄, 깊이 |
| `label`, `negated` | 그 자리에 보이는 이름, 부호를 뒤집어 보여 주는 자리인지 |
| `period_label`, `is_primary` | 기간 이름(5.3), 그 보고서의 당기 값인지 |
| `unit_ko`, `precision`, `member_labels` | 단위, 반올림 단위, 구성요소 이름 |
| `std_status`, `std_label`, `std_parent` | 표준계정 여부, 표준 이름, 가장 가까운 표준 조상 |
| `candidate_names` | 후보 계정명(5.6). 줄 단위로 합쳐져 있다 |
| `source_label`, `map_method`, `map_score`, `validated` | (문서에서 온 사실) 원래 줄 이름, 붙인 방법, 점수, 크기 확인 결과(5.4) |
| `sign_fixed`, `sign_basis` | 차감 표시 계정이라 양수로 넣었는지(5.4) |
| `current_concept`, `current_basis`, `line_tags`, `line_names` | 지금 쓰는 개념과 근거, 그 줄이 시간에 걸쳐 가졌던 태그 · 이름 전부(5.7) |
| `sign_varies`, `sign_by_sum` | 부호 표기가 달라지는 줄인지, 합계가 맞는 부호(5.8) |

`std_status`: `standard` 표준계정 / `taxonomy_only` IFRS · DART 요소지만 재무제표 표준계정은 아님 / `company` 회사가 만든 개념 / `unmapped` 문서 줄을 어느 개념에도 못 붙임(개념은 `doc<고유번호>_<종류>_<이름 해시>`).

### 4.3 조회 예

```sql
-- 2022-06-30까지 접수된 공시만. 같은 줄은 그날까지의 가장 늦은 정정값, 정정본에만 있는 줄은 added = true
SELECT * FROM stmt.fact_as_of(DATE '2022-06-30');

-- 지금까지의 정정을 모두 겹친 것
SELECT * FROM stmt.fact_now;

-- 재무제표 한 장을 줄 순서대로
SELECT a.display_order, a.label, a.period_label, f.value
FROM stmt.fact f JOIN stmt.fact_annotation a USING (rcept_no, seq)
WHERE f.rcept_no = '20260318000123' AND a.role_code = 'D210000' AND len(f.members) = 0
ORDER BY a.display_order, f.end_date DESC;
```

`fact_as_of` · `fact_now`는 `stmt.fact`의 열에 `default_rcept_no` · `default_seq`(기본 공시의 사실), `original_value`(기본 공시의 값), `amended_by`(값이 온 정정공시), `added`를 더해 돌려준다.

## 5. 규칙

### 5.1 적재 계획 (`plan.py`)

보고서 = 종류 × 기간(`YYYY.MM`). 받아 둔 파일 중 하나라도 있는 공시가 그 보고서의 공시다.

- **기본 공시**: 읽을 원본이 있는 가장 앞선 공시. XBRL이 하나라도 있으면 XBRL이 있는 가장 앞선 공시, 없으면 원문 XML이 있는 가장 앞선 공시, 그것도 없으면 PDF가 있는 가장 앞선 공시. 보통 최초 공시다.
- **읽는 길(`route`)**: `xbrl` / `xml` / `pdf`(인코더가 없으면 대기) / `none`.
- **정정공시**: 기본 공시 뒤에 나온 같은 보고서의 공시. XBRL이 있으면 따로 넣어 잇고, 없으면 연결만 남긴다.
- 기본 공시보다 앞선 공시인데 읽을 원본이 없으면 `report.note`에 적는다.
- 기본 공시의 XBRL에서 재무제표를 읽지 못하면 다음 공시가 기본이 된다.

### 5.2 XBRL 읽기와 예전 형식 보완 (`from_xbrl.read`)

`parsers.xbrl_reader.read_xbrl`의 결과를 그대로 쓴다. 표시 구조가 비어 있으면 2023년 3분기 이전 형식으로 보고 채운다.

- 예전 zip은 연결선 파일 이름이 `pre_ifrs_for_<고유번호>_<날짜>.xml`이라 `read_xbrl`이 읽지 못한다.
- 그 파일에는 DART 기본 택소노미 구조에서 회사가 바꾼 부분만 있다. `use="prohibited"`는 기본 구조의 그 연결선을 지운다는 뜻이고 나머지는 추가다.
- 실제 구조 = 기본 택소노미 구조 − 금지된 (부모, 자식) + zip의 추가 연결선.
- 기본 택소노미의 26개 양식 중 zip의 표시 구조에 나온 묶음(회사가 고른 양식)만 쓴다.
- 표준 개념의 이름표와 묶음 이름도 zip에 없어 기본 택소노미에서 가져온다(zip의 이름표가 있으면 그것이 먼저).
- 기본 택소노미 판은 zip의 스키마가 가리키는 판(지금 올려 둔 것은 2019-10-01판)이다. 올려 두지 않은 판이면 그 공시는 재무제표 층에 넣지 않고 `report.status = 'failed'`로 남긴다.

### 5.3 재무제표 본문 사실 고르기 (`from_xbrl.extract`)

XBRL 사실은 재무제표에 직접 달려 있지 않고 개념과 맥락만 가진다. 재무제표 묶음(`role-D2…D6`)마다 아래를 모두 만족하면 그 묶음의 사실이다.

1. 사실의 개념이 그 묶음의 표시 구조에 있다.
2. 맥락의 연결/별도가 그 묶음과 같다.
3. 맥락의 나머지 축 · 구성요소가 모두 그 묶음의 표시 구조에 있다(자본변동표의 자본 구성요소. 주석의 내역 사실은 여기서 빠진다).
4. 현금흐름표 · 자본변동표의 기간 값은 누적 기간만(분 · 반기 손익계산서의 3개월 값이 같은 개념으로 딸려오지 않게).

- 묶음의 종류는 코드 앞자리(D2 재무상태표, D3 손익계산서, D4 포괄손익계산서, D5 현금흐름표, D6 자본변동표), 연결/별도는 묶음 이름의 '연결' · '별도'(없으면 코드 끝자리 5 = 별도)로 정한다.
- 한 사실이 여러 재무제표에 나올 수 있다(당기순이익). `fact`에는 한 번, `fact_annotation`에는 나온 자리마다 한 줄 넣는다.
- 같은 개념이 기초 · 기말 이름표로 두 번 나오는 자리(현금흐름표의 현금, 자본변동표의 자본)는 사실의 날짜가 기간의 앞인지 끝인지로 가른다.

기간 이름(`period_label`):

| 종류 | 이름 |
|---|---|
| 시점 | 당기말 / 전기말(직전 사업연도 말) / 전전기말 / 전전전기말 / 전년동기말 |
| 기간 | 당기 / 전기 / 전전기(누적), 당기 3개월 / 전기 3개월(분 · 반기의 최근 3개월) |
| 못 정하면 | 날짜 그대로 |

문서 변환이 참조할 기준(`reference`)도 여기서 만든다: 재무제표 종류 · 연결/별도마다 실제 값이 있는 줄(표시 순서, 이름표, 깊이, 부호, 단위, 표준 조상)과 자본 구성요소.

### 5.4 문서 → XBRL 모양 (`from_doc.py`)

XBRL이 없는 공시에 쓴다. 문서의 표에는 개념 이름이 없으므로 줄 이름을 같은 회사의 XBRL(기준)과 표준계정에 맞춘다. 숫자는 표의 값만 쓴다. 사람이나 LLM이 숫자를 정하는 단계는 없다.

1. **재무제표 찾기**: 원문의 절 표준 코드(`TITLE AASSOCNOTE`, 파서가 `marks.section_code`로 남긴다)가 `D-0-3-2-0`(연결재무제표)인 절과 `D-0-3-4-0`(재무제표)인 절에서, 제목 문단('연결 재무상태표', '반기손익계산서' 등) 바로 다음에 오는 숫자 표. 연결/별도는 절 코드로, 종류는 제목의 재무제표 이름으로 정한다. 종류 · 연결/별도마다 처음 나온 표 하나. 찾지 못해 `no_statements`가 되면 대체 루프에서 LLM이 후보 표 번호를 고르고(`document-loading.md` 4.2 `doc_as_xbrl`), 다음 적재가 그 표 번호(`convert(picks=…)`)로 같은 변환을 한다.
2. **열 → 기간**: 열 머리글의 기수('제 27 기', '제27(당)기')가 큰 순서로 당기 · 전기 · 전전기, '3개월' · '누적'으로 기간 구분. 날짜는 머리글이 아니라 보고서 종류와 기간 말에서 계산한다(재무상태표의 전기 = 직전 사업연도 말). 자본변동표는 날짜로 시작하는 줄('2023.01.01 (기초자본)' … '2023.09.30 (기말자본)')이 한 기간의 처음과 끝이고, 열은 자본 구성요소다.
3. **줄 → 개념** (`map_method`)

   | 값 | 뜻 |
   |---|---|
   | `exact` | 줄 이름이 기준의 이름표와 같다(번호 · 주석 표시 · 공백을 뗀 뒤) |
   | `embedding` | 기준 줄 중 임베딩 점수가 가장 높은 것. 점수 ≥ 0.75, 한 표에서 한 개념은 한 줄에만 |
   | `taxonomy` | 기준에 없는 줄: 표준계정 중 점수가 가장 높은 것. 점수 ≥ 0.85 |
   | `none` | 못 맞춘 줄. 값을 버리지 않고 임시 개념으로 넣고 임베딩 점수가 가까운 이름을 5개까지 후보 계정명에 남긴다(0.3 이상, 1위와 0.2 이내, #985) |

   - 기준 = 그 회사의 XBRL 공시 중 기간이 가까운 것부터 3개를 합친 줄 목록. 같은 개념은 가까운 공시의 줄을 쓰고 이름표만 보탠다.
   - 재무상태표의 유동 · 비유동 '차입금'처럼 이름이 같은 줄이 있어 줄마다 따로 붙인다. 자본변동표만 같은 줄이 기간 묶음마다 되풀이되므로 (이름, 묶음 안에서 몇 번째)가 같으면 같은 줄로 본다. 자본변동표의 기초 · 기말 줄은 이름이 아니라 자리로 정한다.
   - 자본변동표의 열 이름은 자본 구성요소에 맞춘다(점수 ≥ 0.6). 합계 열은 그 위 묶음의 구성요소, 맨 위 합계는 자본 전체다. 기준에 없는 열은 값을 버리지 않고 `doc<고유번호>_member_<이름 해시>` 구성요소로 둔다.
4. **값**: 표의 숫자 × 단위 배수(원 · 천원 · 백만원 · 억원 · 십억원). 주당이익처럼 기준의 단위가 원/주인 줄은 배수를 곱하지 않는다.
5. **부호**: 보이는 값 그대로 둔다. 예외 하나: 손익계산서 · 현금흐름표에서 금감원 표준계정 양식이 차감 표시(`(X)`)로 정한 계정(금융원가, 법인세비용, 유형자산의 취득 등)은 양수로 넣는다. 이 계정들은 문서에 괄호로 나오든 아니든 XBRL 값이 양수다(통신 4사 XBRL에서 손익계산서 99.2%, 현금흐름표 99.5%). 이렇게 바꾼 사실에는 `sign_fixed = true`, `sign_basis = 'deduction_account'`를 남긴다. 자본변동표와 표준계정 밖의 줄은 손대지 않는다(5.8).
6. **크기 확인**(`reconcile`): 같은 회사의 다른 XBRL 공시에 같은 개념 · 기간 · 구성요소의 값(비교기간)이 있으면 크기를 견준다. 같으면 `validated = true`, 다르면 `false`, 견줄 값이 없으면 비운다. 값은 고치지 않는다. `false`가 변환 오류라는 뜻은 아니다 — 회사가 나중 공시에서 비교기간 숫자를 다시 써넣은 경우도 여기 들어온다.

정해 둔 값:

| 이름 | 값 | 근거 |
|---|---|---|
| `OWN_MIN` | 0.75 | 기준 줄과의 임베딩 점수 하한. XBRL이 있는 공시의 원문으로 변환해 본 시험(적재 결과가 아니다)에서 0.95까지 올려도 정확도가 오르지 않았다 |
| `STD_MIN` | 0.85 | 표준계정과의 점수 하한. 기준 없이 붙이므로 더 높게 둔다 |
| `MEMBER_MIN` | 0.6 | 자본변동표 열 ↔ 자본 구성요소. 후보가 열 개 안팎이라 낮춰도 엇갈리지 않는다('지배기업 소유주지분' ↔ '지배기업의 소유주에게 귀속되는 지분' 0.63, 다음 후보 0.40) |
| `REF_FILINGS` | 3 | 기준으로 합칠 XBRL 공시 수 |
| `DEDUCTION_KINDS` | IS, CF | 차감 표시 계정을 양수로 넣는 재무제표 |

### 5.5 정정공시 (`amend.py`, 재무제표 층)

- 기본 공시는 최초 공시다(5.1). `stmt.filing.rcept_date`가 최초 공시일이라 공시일 기준 조회가 맞는다. 기존 테이블은 정정본만 담으므로 정정된 보고서의 접수일이 정정일이다.
- 정정공시는 XBRL이 있으면 기본 공시와 똑같이 따로 넣어 `filing.amends`로 잇는다. XBRL이 없으면 `amendment`에 연결만 남긴다(`loaded = false`).
- 기본 공시의 값은 바꾸지 않는다. 조회할 때 겹친다(4.3).
- 같은 줄 = 개념 · 연결/별도 · 기간 · 구성요소 · 단위가 같은 사실. 여럿이면 맥락 ID가 같은 것이 먼저다.
- 정정본이 줄의 개념 자체를 바꾸면 같은 줄로 보지 않는다. 최초 공시의 줄은 남고 정정본의 줄은 `added`로 붙는다.
- `fact_as_of`는 줄마다 그날까지 접수된 정정공시 중 그 줄이 있는 가장 늦은 것을 쓴다.

### 5.6 후보 계정명

회사가 만든 개념에 표준 개념 후보를 붙이는 일은 기존 단계(`loaders/xbrl.py`의 `_concept_match`)가 기존 테이블에서 그대로 한다. 종류(`same_company_value`, `concept_id`, `shown_vote`, `parent`, `parent_in_id`, `same_table_top`)의 뜻은 그 모듈 설명을 따른다. 문서에서 온 못 붙인 줄도 회사 개념으로 들어가 있어 같이 다뤄진다.

`same_table_top`(#985)은 판정이 아니라 검색용 후보다(`relation = 'candidate'`). 회사 개념이 실린 공시·묶음(role)에 함께 나온 표준 개념 중 이름표 점수가 가장 가까운 5개 중 0.3 이상이고 1위와 0.2 이내인 것을 남긴다(`_CANDIDATE_MIN`, `_CANDIDATE_GAP`). 하한이 없으면 표준에 같은 뜻이 없는 계정('기타' 등)에 0.1 안팎의 엉뚱한 후보가 붙는다. 근거는 임베딩 평가의 표기 → 표준 개념 과제(P1, 후보 = 같은 표의 표준 요소, 중앙값 16개)다. `kf_deberta_ft-finale`(v2.1)의 글이 다른 문항에서 1위 정확도는 0.757(통신) / 0.835(dev150)이고, 상위 5개 안에 정답이 드는 비율은 0.947 / 0.966(학습에 없는 문항 0.919 / 0.929)이다(재순위기 비교 실험의 바이인코더 수치, `embedding-and-model-experiments.md` 3.3). 후보를 같은 표로 좁혀야 이 재현율이 성립하므로 택소노미 전체가 아니라 같은 표 안에서 고른다. 회사 개념은 표준에 같은 뜻이 없을 수도 있어, 이 후보는 "같은 표의 가장 가까운 표준 계정"이지 정답 보장이 아니다. 표준 개념 판정(`stdConceptId`)과 지표 계산은 `relation = 'same'`만 읽으므로 이 후보의 영향을 받지 않는다. 한 회사 개념에 같은 종류 후보가 여럿 붙으므로 `concept_match`의 키는 (개념, 종류, 표준 개념)이다.

`store.attach_candidates`는 그 결과(`main.concept_match`)의 표준 개념 이름을 `stmt.fact_annotation.candidate_names`에 붙인다. 같은 뜻(`same`) 후보가 먼저, 상위 개념(`narrower`)이 다음, 검색용 후보(`candidate`)가 맨 뒤다. 문서 줄을 변환할 때 이미 붙은 후보는 앞에 그대로 두고 뒤에 잇는다.

### 5.7 개념 잇기 (`continuity.py`)

XBRL은 원본 그대로 넣으므로 태그도 공시 당시 그대로다. 그런데 회사는 같은 줄의 개념을 바꾼다(2023년 3분기 택소노미 전환 때 통신 3사의 2023.09 앞 사실 20~35%가 그 뒤로는 나오지 않는 개념을 쓴다). 개념 이름으로 시계열을 조회하면 거기서 끊긴다. 원본 개념은 바꾸지 않고 annotation만 채운다. 임베딩을 쓰지 않고 같은 회사 공시들의 값과 이름만 견준다.

회사 · 재무제표 · 연결/별도마다:

- 지금 쓰는 개념(live) = 가장 최근 보고서 4건에 나오는 개념. 정정공시는 최초 공시와 같은 보고서로 세고, 정정본의 사실은 기본 공시 것으로 센다(같은 값이 두 표가 되지 않게).
- 개념 c가 live가 아니면 다음 개념을 찾는다.
  - `same_value`: c의 사실과 기간 · 구성요소 · 값이 같은 사실이 더 나중 공시(비교기간)에 다른 개념 하나로만 실려 있다. 그런 사실이 2개 이상이고 그중 60% 이상이 한 개념을 가리킬 때. 가장 늦은 공시의 개념을 본다. 같은 개념으로 실린 것은 표를 주지 않는다(아직 안 바뀐 중간 공시일 뿐이다).
  - `same_label`: 값으로 이을 수 없을 때, c가 마지막으로 쓰인 뒤의 공시에서 같은 이름의 줄이 개념 하나로만 나온다.
- 찾은 개념이 live가 아니면 거기서 다시 찾는다(최대 10번). 끝까지 간 개념이 `current_concept`다.
- 서로 다른 줄을 잇지 않게 두 가지를 막는다(값이 우연히 같은 줄이 있다: 중단영업이 없는 해의 계속영업이익 = 당기순이익).
  - 한 공시의 같은 재무제표에 함께 나온 적이 있는 두 개념은 다른 줄이므로 잇지 않는다.
  - 한 공시에 함께 나온 두 개념이 같은 개념으로 이어지면 근거가 강한 쪽(이름이 같은 쪽 → 겹친 값이 많은 쪽)만 남긴다.
- 문서 줄에 임시로 붙인 개념(`doc…`)은 지금 쓰는 개념이 될 수 없다(다른 개념으로 이어질 수만 있다).

`current_basis`: `same` 그 개념이 지금도 쓰인다 / `same_value` / `same_label` / `none` 이을 근거가 없다(`current_concept`는 비운다).

줄 단위 주석 — 줄 = 지금 쓰는 개념이 같은 개념들(못 이은 개념은 혼자). 기간과 상관없이 그 줄의 모든 사실에 똑같이 붙는다.

- `line_tags`: 그 줄이 시간에 걸쳐 가졌던 태그 전부(처음 나온 순서)
- `line_names`: 그 줄이 시간에 걸쳐 가졌던 이름 전부(처음 나온 순서)
- `candidate_names`: 후보 계정명도 줄 단위로 합친다

구성요소(자본변동표의 열)의 개념이 바뀐 것은 다루지 않는다.

### 5.8 부호 표시 (`signs.py`)

값은 바꾸지 않는다. 같은 줄인데 공시나 재무제표에 따라 부호 표기가 달라지는 줄이 있다(자본변동표의 배당, 현금흐름표의 취득 · 상환 · 지급). 회사가 부호를 뒤집어 보여 주는지를 공시마다 다르게 정하기 때문이다.

1. **표시**(`sign_varies`): 회사 · 재무제표 · 연결/별도 · 줄마다 아래 중 하나면 그 줄의 모든 사실에 단다.
   - XBRL 공시들 사이에 그 줄을 뒤집어 보여 주기도 하고 그대로 보여 주기도 한다.
   - 같은 기간 · 구성요소의 값이 공시에 따라 크기는 같고 부호만 반대다.
2. **합계가 맞는 부호**(`sign_by_sum`): 표시가 있는 사실마다, 그 사실이 들어 있는 합계 관계에서 값을 양수로도 음수로도 넣어 본다.
   - 합계 관계 = XBRL 계산 구조(가중치 포함) + 자본변동표의 기초 + 변동 = 기말(자본 구성요소마다).
   - 한쪽 부호로만 합계가 맞으면 그 부호. 둘 다 맞거나 둘 다 안 맞으면, 또는 견줄 합계가 없으면 비운다.
   - 한 합계에 표시된 줄이 여럿이면 부호 조합을 모두 넣어 보고 맞는 조합이 하나뿐일 때만 쓴다(8개까지). 합계 관계마다 답이 다르면 비운다.
   - `+` · `-`는 그 줄이 재무제표의 맨 위 합계에 더해지는지 빼지는지다. 값이 어떤 부호로 적혀 있든, 중간 합계가 어떻게 짜여 있든 같은 뜻이다(배당을 200으로 적은 공시와 -200으로 적은 공시 모두 `-`). 그래서 바로 위 합계에서 구한 방향에, 그 합계가 맨 위까지 올라가며 거치는 가중치의 부호를 곱한다.
   - 계산 구조는 그 공시의 것을 쓴다. 없으면(문서에서 변환한 공시 등) 같은 회사에서 기간이 가장 가까운 XBRL 공시의 것을 빌린다. 공시 사이에 태그가 바뀐 줄은 지금 쓰는 개념(5.7)으로 맞춘다.

### 5.9 PDF 인코더가 지킬 것과 유형자산 증감표 보충 (`pdf.py`)

PDF 인코더는 아직 없다. 인코더가 지킬 입출력과, 붙었을 때 도는 길만 정해 두었다.

```
encode(pdf_path: Path, meta: dict) -> bytes
  입력  pdf_path  원문 PDF (raw/dart_pdf/<고유번호>/<접수번호>*.pdf)
        meta      {"corp_code", "rcept_no", "report_code", "period_end"}
  출력  DART 원문 XML과 같은 모양의 XML 바이트(UTF-8)
```

`pdf.register(encode)`로 붙인다. 붙이지 않으면 PDF로만 읽을 수 있는 보고서는 `report.status = 'pdf_encoder_pending'`으로 남는다.

출력 XML이 지켜야 할 것(`pdf.check`가 확인한다):

1. 제목 계층: `<SECTION-1><TITLE>III. 재무에 관한 사항</TITLE>` 아래 `<SECTION-2><TITLE AASSOCNOTE="D-0-3-2-0">2. 연결재무제표</TITLE>`, `<SECTION-2><TITLE AASSOCNOTE="D-0-3-4-0">4. 재무제표</TITLE>`. 재무제표 절은 이 절 코드로 찾는다(주석은 `D-0-3-3-0`, `D-0-3-5-0`).
2. 재무제표마다 제목 문단 `<P>연결 재무상태표</P>`(분기 · 반기가 붙어도 된다) 바로 뒤에 숫자 표 하나. 제목과 표 사이에는 기간 · 단위 문단만 둔다.
3. 단위 문단 `<P>(단위 : 원)</P>` — 원 · 천원 · 백만원. 표 앞 네 문단 안에.
4. 표 머리글에 기수: '제 27 기', '제27(당)기 3분기말'. 분 · 반기 손익은 그 아래 줄에 '3개월' · '누적'.
5. 자본변동표는 날짜로 시작하는 기초 · 기말 줄과 자본 구성요소 열.
6. 음수는 괄호 `(1,234)`, 값 없음은 빈칸이나 `-`.

두 가지 쓰임:

- **A. XBRL도 원문 XML도 없는 보고서**: PDF → XML → 5.4의 변환으로 재무제표 본문 전체를 넣는다.
- **B. 보충**: XBRL로 넣은 보고서에서, XBRL에 없는 유형자산 장부금액 증감표를 원문에서 꺼내 `stmt.fact_movement`에 넣는다. XBRL은 2023 사업연도 전에는 본문만 담는다. 표를 읽는 일은 이미 있는 `parsers.facts.extract`가 한다(증감표를 찾아 계정 · 증감 항목 · 자산 종류를 XBRL 이름표에 맞추고 기초 + 증감 = 기말을 검산한다). 입력이 원문 XML 모양이기만 하면 되므로 `--supplement-xml`로 DART 원문 XML에도 같은 함수가 돈다. 보충할 계정은 `SUPPLEMENT_ACCOUNTS`(지금은 유형자산)다.

### 5.10 택소노미 파일 (`taxonomy.py`)

코드 옆에 세 파일을 둔다. 적재는 DART 사이트에서 택소노미를 받지 않고 이 파일만 읽는다(#708).

| 파일 | 내용 | 만드는 명령 |
|---|---|---|
| `taxonomy.json` | 금감원 DART 재무제표 표준계정과목체계(OpenDART `xbrlTaxonomy.json`) 26종. 어느 계정이 표준인지의 기준 | `python -m loaders.statements.taxonomy forms <xbrlTaxonomy JSON 폴더>` |
| `taxonomy_dart_2019-10-01.json` | DART 택소노미 2019-10-01판의 재무제표 묶음(`role-D2…D6`) 표시 · 계산 구조와 한글 이름표. 5.2에서 쓴다 | `python -m loaders.statements.taxonomy base <DART 택소노미 폴더>` |
| `taxonomy_concepts.json` | DART 택소노미 여러 판(지금 2019-10-01 · 2022-12-01 · 2024-06-30 · 2026-01-31)의 값 개념마다 기간 종류 · 값 형식 · 언어별 표준 이름표. 표준 이름표(`std_ko`)와 개념 잇기(`_concept_match`)에서 쓴다 | `python -m loaders.statements.taxonomy concepts <DART 택소노미 폴더>` |

- `taxonomy.json`의 원본은 양식(`sj_div`)마다 파일 하나(BS1 … SCE2)다. 값과 이름을 바꾸지 않고 한 파일로 합친다. 줄 순서는 원본(= 양식의 표시 순서) 그대로다.
  `{"source", "bsns_de", "statements": {sj_div: {"desc", "kind", "scope", "rows": [[account_id, label_kor, label_eng, data_tp, ifrs_ref], …]}}}`
- `account_id`는 `ifrs_Assets` · `dart_ShortTermTradeReceivable` 형식이다. XBRL 파일은 IFRS 요소를 `ifrs-full_Assets`로 쓰므로 맞출 때는 `taxonomy.concept()`로 바꾼다(JSON은 원본 그대로 둔다).
- `data_tp`: `X` 금액, `(X)` 차감 표시 금액, 없음 = 묶음 제목, `table` · `axis` · `member` · `line items` = 자본변동표 구조.
- 재무제표 종류의 표준계정은 여러 양식을 합쳐 본다(`POOL`): 손익계산서 줄은 손익계산서 · 단일 포괄손익계산서 · 포괄손익계산서 양식에서 찾는다.
- 묶음 코드 → 표준 양식 대응(`ROLE_FORM`)은 DART 택소노미의 묶음 이름으로 확인한 것이다.
- 개념 JSON: `{"versions", "source", "fields": ["period", "vtype", "labels"], "concepts": {개념: [기간 종류, 값 형식, {언어: 이름표}]}}`. `parsers.xbrl_reader.read_taxonomy(폴더)`와 같은 내용이다.
- 새 판: 공시가 저장소에 없는 판을 쓰면 적재는 멈추지 않고 경고 로그와 결과의 `taxonomy_missing`(판 목록)으로 알린다. 그 판의 개념은 표준 이름표 없이 들어간다. 그때 `python -m collectors.dart_xbrl`로 택소노미를 손으로 받고 위 명령으로 JSON을 다시 만들어 올린다. 판은 1~2년에 한 번 바뀐다.
- 기본 택소노미 JSON: `{"version", "source", "roles": {묶음 코드: 이름}, "presentation": {묶음 코드: [[부모, 자식, 순서, 이름표 역할], …]}, "calculation": {묶음 코드: [[합계, 항목, 순서, 가중치], …]}, "labels": {개념: {이름표 역할: 한글 이름표}}}`

## 6. 검증

적재가 끝날 때 아래를 모두 확인하고, 하나라도 걸리면 새 파일로 바꾸지 않는다.

기존 테이블 — `loaders/xbrl.py`의 `_validate` 그대로:
사실 개수가 읽은 원본과 같은지, 맥락 없는 사실, 단위 없는 숫자 사실, annotation 없는 사실, 이름 없는 표준 개념 사실, 숫자로 못 읽은 사실, 원문과 다른 숫자 값, 표준 개념이 아닌 후보, 개인정보 개념.

재무제표 층 — `checks.CHECKS`(이름이 곧 확인하는 내용이다). 묶으면:

| 묶음 | 확인하는 것 |
|---|---|
| 빠짐 없음 | 사실 개수가 읽은 수와 같다. 사실마다 annotation이 있고 annotation마다 사실이 있다. 넣은 공시마다 재무제표 묶음이 있다. 보고서마다 상태가 있다 |
| 값 | 숫자로 읽혔다. XBRL 값이 원문 글자와 같다. XBRL 사실에 문서용 표시가 붙지 않았다 |
| 두 층이 같은 것을 가리킴 | 재무제표 층의 XBRL 사실이 기존 테이블의 같은 `(rcept_no, seq)`와 개념 · 값이 같다. 문서 공시가 기존 테이블에도 있고 값이 같으며 묶음에 붙어 있다. 재무제표 층의 XBRL 공시는 기존 테이블에 있거나 `replaces`에 있다 |
| 정정공시 | 정정공시마다 기본 공시가 있다. 보고서의 기본 공시가 정정공시가 아니다. 넣은 정정공시의 사실은 모두 어느 줄에 이어져 있다. 지금 기준 조회의 줄 수가 기본 공시의 사실 수와 같다 |
| annotation | 부호 표시 여부, 지금 쓰는 개념의 근거, 줄의 태그 목록이 비지 않았다. 표시 없는 줄에 합계 부호가 없다. 지금 쓰는 개념이 문서 임시 개념이 아니다 |

테스트 코드와 변환기 시험 도구는 이 작업(#248)에 넣지 않았다.

## 7. 코드 지도

`loaders/statements/` — 괄호 안은 줄 수.

| 파일 | 하는 일 | 주요 함수 |
|---|---|---|
| `store.py` (306) | 적재 순서. 회사마다 XBRL → 문서 → 보충 → 정정공시 기록, 끝나면 기존 단계와 annotation, 검증 | `load`, `load_zips`, `_load_xbrl`, `_load_documents`, `_supplement`, `_record_amendments`, `_annotate`, `attach_candidates` |
| `plan.py` (112) | 받아 둔 파일로 보고서 목록과 기본 공시 · 읽는 길 · 정정공시를 정한다 (5.1) | `plan` |
| `from_xbrl.py` (297) | XBRL 읽기와 예전 형식 보완, 본문 사실 고르기 (5.2, 5.3) | `read`, `statements`, `extract`, `period_label` |
| `from_doc.py` (425) | 문서 표를 XBRL 모양으로 (5.4) | `find_statements`, `read_table`, `match`, `convert`, `reconcile`, `references`, `known_values` |
| `main_tables.py` (177) | 기존 테이블에 넣기, 문서 결과를 XBRL 모양으로 (4.1) | `put_filing`, `doc_as_xbrl`, `role_info`, `main_concept` |
| `schema.py` (99) | 재무제표 층의 테이블 · 조회 정의와 넣는 함수 (4.2) | `create`, `insert`, `put`, `use` |
| `amend.py` (49) | 정정공시의 사실을 기본 공시의 같은 줄에 잇기 (5.5) | `link` |
| `continuity.py` (170) | 개념 잇기 (5.7) | `link`, `lines`, `annotate` |
| `signs.py` (157) | 부호 표시 (5.8) | `flag`, `by_sum`, `annotate` |
| `checks.py` (87) | 재무제표 층 검증과 품질 요약 (6) | `validate`, `quality` |
| `pdf.py` (65) | PDF 인코더가 지킬 것, 증감표 보충 (5.9) | `register`, `to_doc`, `check`, `movement_rows` |
| `taxonomy.py` (144) + JSON 2개 | 표준계정과 기본 택소노미 (5.10) | `standard`, `base`, `best_form`, `build`, `build_base` |

기존 코드에서 가져다 쓰는 것: `loaders/xbrl.py`의 `SCHEMA`, `_insert`, `_annotations`, `_fill_labels`, `_concept_match`, `_validate`, `parsers/xbrl_reader.py`의 `read_xbrl`, `read_taxonomy`, `filing_key`, `parsers/facts.py`의 `_precision`, `extract`, `parsers/align.py`의 `similarity`. 기존 파일은 고치지 않았다.

긴 함수(나눌 여지가 있는 곳): `signs.by_sum` 76줄, `plan.plan` 57줄, `from_doc.read_table` 54줄. 전체는 파이썬 2,092줄과 JSON 2개다.

## 8. 통신 4사 적재 결과 (2026-12-01)

SKT(00159023), SKB(00243988), KT(00190321), LGU+(00231363), 보고서 기간 2020.12 ~ 2026.09. 검증을 모두 통과했다. 걸린 시간 456초.

| | 수 |
|---|---|
| 보고서 | 96건 (XBRL 85, 원문 XML 11 — SKB 2020.12 ~ 2023.06) |
| 기존 테이블의 공시 | 96건 (XBRL 85 + 문서 11). 정정본으로 교체된 공시 5건은 `replaces`에 |
| 기존 테이블의 사실 | 숫자 236,712개(그중 주석 146,756개, 문서에서 온 것 6,884개), 글 36,050개 |
| 표시 구조가 있는 공시 | 96건 모두 |
| 재무제표 층의 사실 | XBRL 87,773개(정정공시 5건의 5,458개 포함), 문서 7,064개 |
| 정정공시 | 6건. 값을 넣은 것 5건, 연결만 1건. 값이 달라진 줄 0, 정정본에만 있는 줄 0 |
| 후보 계정명 | `parent` 1,735 / `same_company_value` 377 / `shown_vote` 102 / `concept_id` 79 |

같은 zip 90개를 기존 적재기(`loaders/xbrl.py`)로 넣은 결과와 견준 것:

- `context`, `context_dim`, `unit`, `fact_numeric`, `fact_text`, `definition`: 한 줄도 다르지 않다.
- `label`, `presentation`, `calculation`, `role`: 빠진 줄이 없고, 2023년 3분기 이전 형식 공시 33건에만 줄이 더해졌다(표시 구조 10,867, 계산 구조 7,869, 묶음 330, 이름표 8,612).
- `fact_annotation`: 새 형식 공시는 같다. 예전 형식 공시의 사실 30,012개에 묶음과 표시 순서가 채워졌다.
- `filing`: 기존 85건은 같고 문서에서 온 11건이 더해졌다.
- `concept_match`: 2,296개 → 2,293개. 더해진 공시와 구조가 근거에 들어가 조금 달라진다.

문서에서 온 공시 11건에서 같은 (개념, 맥락, 단위)가 다시 나온 칸은 180개였고, 그중 값이 다른 것은 1개다(SKB 2019년 연결 당기순이익: 손익계산서 61,482,177,584 / 현금흐름표 61,486,522,429. 원문 자체가 다르다).

## 9. 남은 일과 정할 것

- 배치 연결: job-shell이 `loaders.xbrl.load` 대신 `loaders.statements.store.load_zips`를 부르게 바꾸는 일(담당: backend). 그 전까지 배포 동작은 수집기가 받는 파일이 늘어나는 것 말고는 그대로다.
- 정정공시 계약: 기존 테이블은 "정정본만", 재무제표 층은 "최초 공시 기본"이다. 읽는 쪽(#265, #263)이 어느 쪽을 쓸지 팀에서 정한다.
- PDF 인코더(5.9).
- #248의 할 일 중 "자연어 적재 플로우로 전달할 API 명세"는 하지 않았다.
