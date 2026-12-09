# 애널리스트 Agent (ai #659, #670)

> 상위 이슈 #656. 계약은 `docs/backend/ai-contract.md` 2.19(캔버스, `ANALYST_VIEW`)와 2.20(둘러보기 연간, `ANALYST_INSIGHT`), backend 결정은 `docs/backend/analyst-view.md`.
> 입력 준비 부품(주가·뉴스 조회 도구, 레버 묶음 추론, 카드 → 모델 입력)은 #673에서 만든다. 이 문서는 그 위에서 모델을 돌려 결과를 만드는 공통 단계와 두 작업의 차이를 정한다.
>
> 표시: **[결정]** 이 이슈에서 정함, **[고정]** 계약이나 다른 문서로 이미 정해짐, **[미정]** 정하지 않음.

## 1. 흐름

```mermaid
flowchart LR
  P[payload] --> I["① 입력 준비<br/>(#673 카드 / #670 회사·연도)"]
  I --> M["② 모델<br/>레버 9개로 Jupeter"]
  M --> S["③ 신호<br/>의견·방향·아젠다·관점별 아젠다"]
  S --> W["④ 요약 LLM<br/>제목·본문"]
  W --> V["⑤ 확인<br/>cite·숫자·모델 용어"]
  V --> R[결과 2.19 / 2.20]
```

- 두 작업은 ① 입력 준비만 다르고 ②~⑤는 같은 코드(`services/agent/analyst/`)를 쓴다 [결정].
- 분석 화면의 질문 생성(`PREDICTION`)은 바꾸지 않는다 [고정](analyst-view.md V1).

## 2. ① 입력 준비가 넘기는 것

`AnalystInput`(`analyst/core.py`)

| 칸 | 뜻 |
|---|---|
| `inp` | 레버를 뺀 Jupeter 입력(`PredictionInput`). 레버는 ②가 덮어쓴다 |
| `evidence` | 요약 근거 줄. `cite → {cite, cardId, company, source, publishedDate, text}`. 모델에 넣지 않은 다른 회사 카드·160개 상한 밖 문장도 들어간다 |
| `current_price` | `{value, unit, date}` 또는 `None` |
| `skipped` | `[{cardId, reason}]` (캔버스만) |
| `used_card_ids` | 근거로 펼친 카드 (캔버스만) |
| `missing_inputs` | 입력 준비에서 빠진 것 |
| `warnings` | 화면에 보일 경고 |

- 캔버스 입력 준비는 `analyst/input.py`의 `build_analyst_input`(#673), 둘러보기 입력 준비는 `build_company_input`(#673 3번에서 만들고 #670에서 등록)이다. 둘 다 이 모양만 지키면 ②~⑤는 그대로 돈다.

### 2.1 둘러보기 입력 (#670)

- 모델 문장: 허용 문서 중 대상 회사 IR(기준 시점 이전)의 문장·표 행과, retrieval `search_news`로 찾은 그 회사의 최근 1년 기사 헤드라인(최대 30건). 허용 문서가 비어도 다른 범위로 되돌리지 않는다.
- 재무 격자: 대상 회사 연결 12분기. 현재 주가는 기준 시점 이하 마지막 종가.
- **공시 수치 근거 줄**: 격자에 넣은 칸 중 마지막 분기와 1년 전 같은 분기 값을 요약 근거로만 더한다(모델에는 넣지 않는다). cite는 그 값의 공시 표 셀(`[{접수번호}:{표코드}#r{행}c{열}]`), `source`는 "공시", 글은 `매출액 2025Q3 누계 4,312.3십억원`처럼 계정 · 분기 · 값(십억원)이다. 손익 · 현금흐름은 연초부터 누계라 "누계"를 붙이고, 재무상태표 계정은 붙이지 않는다. 표 셀을 찾지 못한 값(cite 없음)은 넣지 않는다.
- 요약이 이 줄을 인용하면 그 셀이 `evidenceTables`가 된다(6장). 두 분기로 줄인 이유는 연간 의견에 필요한 최근 수준과 전년 비교만 남기고 근거 줄이 수백 개로 늘지 않게 하려는 것이다.

## 3. ② 모델: 레버 9개

| # | 정할 것 | 선택과 이유 | 버린 대안 |
|---|---|---|---|
| A1 | 돌릴 레버 | **`AUTO` 1개 + 관점(angle) 8개를 하나씩 켠 것 [결정]** — 관점마다 아젠다가 뚜렷하게 달라진다(SKT 표본에서 사업부 → B2B·감가상각비, 밸류에이션 → PER·주주환원). 투자의견은 레버를 바꿔도 거의 BUY로 같다 | 증권사 레버: 화면에 실제 증권사 의견처럼 보일 수 있고 의견이 거의 같다. 분석 유형 레버: 분석 유형 출력이 넣은 값을 그대로 따라간다 |
| A2 | 대표 결과(`opinion`·`targetDirection`·`agenda`·`evidenceTypes`) | **`AUTO` 레버의 출력 [결정]** — 학습 때 평가 조건(`force_auto_lever_eval`)과 같다 | 관점 9개 평균: 학습에 없던 조합이라 확률의 뜻이 흐려진다 |
| A3 | 관점별 아젠다를 담는 곳 | **`meta.angles` [결정]** — 계약 2.19·2.20의 `agenda`는 한 목록이다. 화면에 보일지는 나중에 정한다 | 새 결과 칸: 계약을 바꿔야 한다 |
| A4 | 묶음 추론 | **#673의 `/predict/levers`가 오기 전에는 `/predict`를 레버마다 부른다 [결정]** — 결과는 같고 느릴 뿐이다. 묶음 경로가 생기면 `predict_levers`만 바꾼다 | — |
| A5 | 모델 호출 실패 | **작업 실패 [고정]**(#659) | — |

관점 이름(`meta.angles[].name`): numbers 실적 수치, segment 사업부, cause 원인, outlook 전망, valuation 밸류에이션, stock_view 주가 판단, event 이벤트, title_like 핵심 메시지.

## 4. ③ 신호 → 결과 칸

| 결과 칸 | 만드는 법 |
|---|---|
| `opinion` | `AUTO` 출력 `tuple_prediction.opinion`의 `label`·`probs`(BUY·HOLD·SELL) |
| `targetDirection` | `AUTO` 출력 `target_price.direction`의 `label`·`probs`. 직전 리포트가 없어 "직전 목표가 대비"의 기준이 없다. 화면은 참고로만 쓴다 |
| `currentPrice` | 입력 준비가 준 값. 없으면 `null`이고 `missingInputs`에 "주가" |
| `agenda` | `AUTO` 출력 `agenda_weights` 8개까지 |
| `evidenceTypes` | `AUTO` 출력 `evidence_types` 확률 상위 3개, `name`은 한글 이름(`prediction.signals.EVIDENCE_NAMES`) |
| `meta.angles` | 관점 8개마다 `{angle, name, agenda}`(아젠다 키워드 3개, 조사 파편 제외) |
| `meta.model` | `{name, revision}` |
| `meta.missingInputs` | "직전 리포트", "잠정실적"(공급원 없음)과 입력 준비가 넘긴 것 |

넣지 않는 것: `predicted_price`·`predicted_return_pct`·`base_current_price`, 모델 내부 `chunk_id` [고정](2.19).

## 5. ④ 요약 LLM

- 입력: 대상 회사, 투자의견·방향(한글 낱말: 매수·중립·매도, 상향·유지·하향), 아젠다 키워드, 근거 유형 이름, 관점별 아젠다, 근거 줄(`cite`, `company`, `source`, `publishedDate`, `text`).
- 출력: `title`(28자 이하, 숫자·cite 없음), `body`(마크다운 없는 문단).
- 지침은 `analyst/prompts/`. 핵심 규칙:
  - 애널리스트가 쓰는 말투로 의견·방향·쟁점을 쓴다. 의견 문장은 cite 없이 쓸 수 있다.
  - 사실 문장은 끝에 근거 줄의 cite를 단다. 숫자는 근거 줄에 있는 값만 그대로 쓴다.
  - 확률·가중치·모델 같은 모델 용어를 쓰지 않는다 [고정](#659).
  - 현재 주가는 카드에 따로 보이므로 본문에 쓰지 않는다.
- 모델: `ANALYST_LLM_MODEL`(기본 `gpt-6.2-sol`), 시간 제한 `ANALYST_LLM_TIMEOUT_SECONDS`(기본 45초).

## 6. ⑤ 확인

본문을 문장으로 나눠 하나씩 본다. 걸린 문장은 고치지 않고 지운다.

| 검사 | 걸리면 |
|---|---|
| 근거 줄에 없는 cite | 그 cite만 지운다 |
| 모델 용어(확률, 가중치, 모델, 신뢰도, 레버 등) | 문장을 지운다 |
| 숫자가 있는데 cite가 없음 | 문장을 지운다 |
| 숫자가 그 문장이 단 근거 줄의 숫자와 다름(값·단위·방향·기간, 요약 Agent와 같은 검사) | 문장을 지운다 |

| # | 정할 것 | 선택과 이유 | 버린 대안 |
|---|---|---|---|
| B1 | 근거를 단 문장이 하나도 안 남음 | **이유를 알려 한 번 다시 쓰게 하고, 그래도 없으면 남은 의견 문장만 두고 경고 [결정]** | 작업 실패: 카드의 핵심(의견·방향·아젠다)은 모델 출력이라 요약 글 때문에 버리지 않는다 |
| B2 | 본문이 모두 지워지거나 LLM 호출이 실패함 | **코드가 숫자·cite 없는 한 문단을 만든다 [결정]**("투자의견은 매수, 목표가 방향은 유지입니다. 주요 쟁점은 …입니다.") 그리고 경고 | 작업 실패: B1과 같은 이유 |
| B3 | 제목이 규칙을 어김(28자 초과, 숫자·cite·모델 용어) | **코드가 회사·의견·첫 아젠다로 만든다 [결정]** | — |

- `summary.cites`: 본문에 남은 cite 순서대로 `{cite, cardId, publishedDate}`(둘러보기는 `cardId` 없음).
- `evidenceCardIds`(캔버스): 그 cite의 카드, 중복 없이.
- `evidenceTables`(둘러보기): 본문에 남은 공시 표 셀 cite(`[{접수번호}:{표코드}#r{행}c{열}]`)를 표마다 묶은 `{tableId, rows, cols}`.
- 최종 범위 확인(고른 카드, 발행일 ≤ 기준 시점)은 research가 저장할 때 한 번 더 한다 [고정](api-spec 7.10·7.11).

## 7. 두 작업의 차이

| | 캔버스 `ANALYST_VIEW` | 둘러보기 `ANALYST_INSIGHT` |
|---|---|---|
| 입력 준비 | 고른 카드(#673) | 회사·연도, 허용 문서 IR·회사 뉴스, 공시 수치 근거 줄(2.1) |
| 결과에만 있는 칸 | `evidenceCardIds`, `meta.skippedCards`, `meta.usedCardIds` | `year`, `evidenceTables` |
| `summary.cites[]` | `{cite, cardId, publishedDate}` | `{cite, publishedDate}` |

## 8. 등록과 설정

- `analyst/register.py`가 job-shell에 `ANALYST_VIEW`·`ANALYST_INSIGHT`가 있을 때만 붙인다. 질문 생성 등록 함수(`prediction.register:register`)가 함께 부른다.
- 입력 준비 함수가 없는 작업은 붙이지 않는다(job-shell이 `501`). 지금은 두 작업 모두 붙는다(`ANALYST_VIEW` #673, `ANALYST_INSIGHT` #670).

| 변수 | 기본 | 뜻 |
|---|---|---|
| `ANALYST_LLM_MODEL` | `gpt-6.2-sol` | 요약 LLM 모델 |
| `ANALYST_LLM_TIMEOUT_SECONDS` | 45 | LLM 호출 한 번의 시간 제한 |

## 9. 시험

`services/agent/tests/test_analyst.py`(가짜 예측기·가짜 LLM)

- 레버 9개를 부르고 대표 결과가 `AUTO` 출력인지, 관점별 아젠다가 `meta.angles`에 들어가는지
- 결과가 2.19·2.20 모양이고 금지 칸(`predicted_price` 등)이 없는지
- 범위 밖 cite 제거, 모델 용어 문장 제거, cite 없는 숫자 문장 제거, 근거와 다른 숫자 문장 제거
- 근거 문장이 없을 때 한 번 다시 쓰기, 본문이 모두 지워지거나 LLM이 실패할 때 대신 문단
- 제목 규칙 위반 시 대신 제목
- 현재 주가가 없을 때 `null`과 `missingInputs`의 "주가"
- 둘러보기의 `evidenceTables` 묶기, 두 작업 등록

`services/agent/tests/test_analyst_input.py`(가짜 retrieval)

- 둘러보기 입력: 대상 회사 IR · 최근 뉴스로 모델 문장을 만들고, 공시 수치 근거 줄은 모델 문장에 넣지 않는다
