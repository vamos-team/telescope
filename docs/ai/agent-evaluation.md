# 예측 평가(`EVALUATION`) 파이프라인

> 이슈 #299. 질문 생성(`PREDICTION`, [agent-prediction.md](agent-prediction.md))이 만든 예상 질문과 가정을
> 기준 시점 이후 자료와 견주어 맞았는지 평가한다. 호출 모양은 [api-spec.md](api-spec.md) 2.8 ~ 2.10, 백엔드가 만들 부분은 이 문서 7장.
>
> 표시: **[결정]** 이 설계에서 정함, **[제안]** 백엔드와 합의 전, **[미정]** 정하지 않음.

## 1. 한눈에 보기

```mermaid
flowchart LR
    S["화면<br/>평가하기"] --> R["research<br/>POST /analyses/{id}/evaluations"]
    R -->|"평가 기간·저장된 질문 결과"| A["agent EVALUATION"]
    A --> F["① 실적<br/>retrieval query_financials"]
    A --> N["② 리포트 읽기<br/>네이버 리서치 JSON"]
    F --> C["③ 가정 대조 (코드)"]
    N -->|리포트 있음| L["④ 쟁점 대조 (LLM)<br/>사용자 담당"]
    N -->|리포트 없음| X["④' 자체 평가<br/>동료 담당"]
    L --> K["⑤ 확인·지표 (코드)"]
    X --> K
    C --> K
    K --> O["결과<br/>총평·질문별 판정·놓친 쟁점·가정과 실적"]
```

| 단계 | 담당 | 하는 일 | LLM |
|---|---|---|---|
| ① 실적 | 코드 | 평가 분기와 가정 분기의 3개월 값을 retrieval에서 읽는다 | 아니오 |
| ② 리포트 읽기 | 코드 | 평가 기간에 발행된 대상 회사 애널리스트 리포트의 목록(증권사·발행일·요지·목표가·투자의견)과 PDF 본문을 읽는다. 저장소에 적재하지 않는다 | 아니오 |
| ③ 가정 대조 | 코드 | 가정 값과 실적의 차이율, 유지·재검토 판정 | 아니오 |
| ④ 쟁점 대조 | LLM + 코드 | 리포트에서 쟁점을 뽑고, 예상 질문과 짝짓고, 놓친 쟁점의 이유와 총평을 쓴다 | 예(1회, 형식이 틀리면 1회 더) |
| ④' 자체 평가 | 동료 | 리포트가 없을 때 쓰는 평가. 이 문서는 입출력 경계만 정한다(4.7) | — |
| ⑤ 확인·지표 | 코드 | LLM이 쓴 ID·근거·숫자를 확인하고, 정밀도·재현율을 계산한다 | 아니오 |

## 2. 평가 범위

### 2.1 생성 직후 품질 평가와 사후 평가 [결정]

| | 생성 직후 품질 평가 | 사후 평가(이 문서) |
|---|---|---|
| 언제 | 질문을 만들 때 | 평가 분기의 리포트·실적이 나온 뒤 |
| 무엇으로 | 기준 시점 이전 근거 | 기준 시점 **이후** 리포트·실적 |
| 보는 것 | 근거 일치, 숫자, 중복 | 맞힌 질문, 놓친 쟁점, 가정 오차, 정밀도·재현율 |
| 어디서 | 질문 생성 ⑥ 확인(`check_questions`, agent-prediction.md 3.6). 근거에 없는 cite·숫자를 걸러 낸다 | `EVALUATION` 작업 |

- 생성 직후 품질 평가는 이미 질문 생성 안에 있다. 근거가 없거나 숫자가 근거와 다른 질문은 결과에 남지 않는다.
  중복·구체성은 질문 프롬프트가 지시하고 따로 점수를 내지 않는다.
- 사후 평가는 질문 결과를 고치지 않는다. 평가 결과를 새로 쌓는다(루트 `AGENTS.md` 4장).

### 2.2 평가 분기와 기간 [결정]

평가 분기는 **캔버스 분기의 다음 분기**다(화면 데모와 같다, `docs/frontend/api-spec.md` 7.5).

| 캔버스 분기 | 예측 기준 시점 | 평가 분기 | 평가 기간(리포트 발행일) |
|---|---|---|---|
| 1Q26 | 2026-03-31 | 2Q26 | 2026-07-01 ~ 2026-09-30 |
| 4Q25 | 2025-12-31 | 1Q26 | 2026-04-01 ~ 2026-06-30 |

- 평가 기간 = 평가 분기가 끝난 다음 날부터 한 분기. 평가 분기의 실적 프리뷰(분기 말 직후)와 실적 리뷰(실적 발표 뒤)가 이 안에 나온다.
- 평가 기준 시점(`asOfDate`) = 기간의 끝과 오늘 중 이른 날. research가 계산하고 화면은 보내지 않는다(C2와 같은 방식).
- 기간이 시작되기 전(오늘 ≤ 평가 분기 말일)에는 research가 `409`로 거절한다. 화면은 "다음 분기 자료를 기다리는 중"을 유지한다.
- 리포트 발행일은 `기간 시작 ≤ 발행일 ≤ asOfDate`만 쓴다. 비어도 기간을 넓히지 않는다(루트 `AGENTS.md` 4장).
- 기간 시작은 늘 예측 기준 시점보다 뒤다. agent는 `기간 시작 > 예측 기준 시점`을 한 번 더 확인하고 어기면 실패한다.

### 2.3 가정 대조의 기준 [결정]

질문 생성의 가정(`assumptions[]`)은 **연초부터의 누계** 값이다(`query_financials`의 `cumulative=true`, agent-prediction.md 3.3).
누계는 분기마다 길이가 달라(1분기 3개월, 4분기 12개월) 그대로 비교할 수 없다. 평가는 **3개월 값끼리** 비교한다.

| 칸 | 값 |
|---|---|
| 가정 | 가정 분기(`assumptions[].period`)의 3개월 값. "그 분기 값이 다음에도 이어진다"는 가정 |
| 실적 | 평가 분기의 3개월 값 |
| 차이 | `(가정 − 실적) / \|실적\| × 100`, 소수 첫째 자리 |
| 판정 | `\|차이\| ≤ 5`면 `유지`, 넘으면 `재검토` |

- 두 값 모두 retrieval `query_financials(cumulative=false)`에서 읽는다. 3개월 값을 따로 싣지 않은 분기는 retrieval이 `이번 누적 − 직전 누적`으로 계산해 준다(api-spec.md 3.4 `derived`).
- 금액은 십억원으로 코드가 바꾼다(`bn`). LLM에 맡기지 않는다.
- 평가 분기 실적이 아직 판에 없으면(리포트는 먼저 나올 수 있다) 가정 대조를 비우고 `meta.warnings`에 남긴다. 작업은 실패하지 않는다.
- 가정이 0개면(캔버스 검토 근거에 그 계정 칸이 없었다, agent-prediction.md 3.3) 대조할 것이 없다. 화면은 "캔버스에 기준 분기 공시값이 없어 가정을 대조하지 않았어요"를 보인다.

## 3. 리포트 읽기 (② 단계)

### 3.1 방식 [결정]

평가할 때마다 네이버 증권 종목 리서치 화면(`stock.naver.com/domestic/stock/{종목코드}/research`)이 쓰는 JSON(`/api/stockSecurity/researches/v2/company`)을 일반 HTTP로 읽는다. 브라우저는 띄우지 않는다.
리포트는 **저장소에 적재하지 않는다**. 결과에 쓴 리포트의 출처 정보와 쓴 글 일부를 남겨 나중에도 근거를 볼 수 있게 한다(3.4).

| 순서 | 하는 일 | 상한 |
|---|---|---|
| 1 | 목록을 `itemCodes`(종목)·`startDate`·`endDate`(기간)로 걸러 받는다. `index`는 0부터, `hasNext`가 거짓일 때까지 | 쪽당 50건, 10쪽 |
| 2 | 항목마다 번호(`nid`)·제목·발행일(`writeDate`)·요지(`content`, HTML)·증권사(`brokerName`)·목표주가(`goalPrice`)·투자의견(`opinionText`)을 읽는다. 다른 종목 항목은 버린다 | |
| 3 | 발행일이 기간 안인 것만 남긴다(API가 걸러도 코드가 다시 건다). 같은 번호는 한 번만 | 30건(최근 순) |
| 4 | 최근 리포트부터 상세 JSON(`…/company/{nid}`)의 `attachUrl`로 PDF를 받아 본문 문장만 뽑는다(쪽의 글 블록을 위→아래로 읽고, 표·차트 숫자와 마지막 쪽 고지문은 뺀다) | 8건, PDF 20MB, 본문 4,000자 |

- PDF는 `stock.pstatic.net`에서만 받는다. 다른 호스트 주소는 무시한다.
- PDF를 받지 못하면 그 리포트는 요지만 쓴다(`meta.warnings`). 목록 자체를 읽지 못하면 작업이 실패한다(3.5).
- 대상 회사는 질문 생성과 같은 설정(`PREDICTION_STOCK_CODE`, 기본 SKT `017670`)을 쓴다.

2026-12-07 로컬 확인: SKT 2026-07-01 ~ 09-30에 26건(헤드리스 크롬으로 화면을 읽었을 때와 같은 26건), PDF 8건 본문을 모두 읽어 약 6초. 크롬 방식(목록만 약 12초 + 상세 페이지마다 열기)보다 가볍고, base 이미지에 브라우저를 넣지 않아도 된다.

### 3.2 위험과 결정 기록 [결정]

| 위험 | 내용 | 대응 |
|---|---|---|
| robots.txt | `stock.naver.com`·`finance.naver.com` 모두 `User-agent: *`에 `Disallow: /`다 | 팀 결정으로 진행한다(2026-12-07). 기존 수집기(`collectors/naver_research.py`)와 같은 곳이다. 평가 한 번에 목록 1 ~ 2번 + 상세 8번 + PDF 8개 이내로 접근을 줄인다 |
| 구조 규칙 | 외부 원본 수집은 `collectors`만 한다는 규칙(루트 `AGENTS.md` 2장)의 예외다 | 리포트를 저장하지 않고 이 작업 안에서만 읽는다. 읽는 코드는 `services/agent/evaluation/reports.py` 한 곳에 둔다 |
| 기준 시점 강제 | 리포트는 retrieval 범위 헤더를 거치지 않는다 | 기간은 research가 보낸 값(payload `window`)과 `ctx.as_of_date`만 쓰고, 발행일 필터는 코드가 건다. LLM은 기간을 정하지 않는다 |
| 응답 모양 변경 | 공개 API가 아니라 필드·주소가 예고 없이 바뀔 수 있다 | 응답에 `items`가 없거나 항목을 하나도 읽지 못하면 실패 문구를 낸다(3.5). 바뀌면 `evaluation/reports.py`의 `to_report`·`list_items`만 고친다 |
| 실행 환경 | 클러스터에서 네이버(`stock.naver.com`, `stock.pstatic.net`)로 나가는 연결이 필요하다 | 배포 때 확인한다(9장). PDF 본문은 PyMuPDF로 읽는다 |
| 재현성 | 같은 평가를 다시 돌려도 네이버 목록이 바뀌면 결과가 다를 수 있다 | 결과는 고치지 않고 쌓는다. 결과의 `reports[]`에 쓴 리포트를 남긴다 |

### 3.3 리포트 한 건

| 필드 | 설명 |
|---|---|
| `id` | `r1`, `r2` … 발행일 최근 순 |
| `nid` | 네이버 리서치 번호(상세 주소 끝 숫자) |
| `cite` | `[report:{nid}]` |
| `broker` | 증권사 |
| `publishedDate` | 발행일 |
| `title`, `url` | 제목, 상세 주소 |
| `targetPrice`, `opinion` | 목표주가(원, 없으면 null), 투자의견(없으면 null) |
| `excerpt` | LLM에 넣은 글의 앞부분(요지, 최대 600자). 결과에 남기는 근거 |
| `hasPdf` | PDF 본문을 읽었는지 |

### 3.4 LLM에 넣는 글

리포트마다 `[r1] 증권사 · 발행일 · 제목 · 목표주가 · 투자의견` 머리 줄과 요지, PDF를 읽었으면 본문 앞 4,000자.
리포트 수 상한과 글자 상한으로 전체가 약 6만 자를 넘지 않는다.

### 3.5 실패

| 상황 | 처리 |
|---|---|
| 목록 페이지를 열지 못함, 시간 초과, 항목을 하나도 읽지 못함 | 실패: "애널리스트 리포트를 읽지 못했습니다." |
| 기간 안 리포트가 0건 | 실패가 아니다. ④' 자체 평가로 간다(4.7) |
| PDF를 받지 못함 | 그 리포트만 요지로. `meta.warnings` |

## 4. 쟁점 대조 (④ 단계, 리포트가 있을 때)

### 4.1 입력

| 입력 | 출처 | 설명 |
|---|---|---|
| 리포트 `r1…` | ② | 3.4의 글 |
| 예상 질문 `q1…` | payload `prediction.questions` | 저장된 순서대로 1부터 번호. `topic`·`q`·`why` |
| 주장 `c1…` | payload `review.claims` | 질문 생성에 넘긴 주장(충분 판정). 놓친 이유를 가를 때 쓴다 |

### 4.2 LLM 출력

```json
{
  "issues": [ { "id": "i1", "title": "2분기 마케팅비용 증가에 따른 이익 둔화", "reports": ["r1", "r3"] } ],
  "matches": [ { "question": "q1", "issue": "i1", "reason": "두 리포트 모두 판매수수료 증가를 2분기 이익 둔화의 원인으로 들었다." },
               { "question": "q2", "issue": null, "reason": "리포트는 배당만 다루고 CapEx 가이던스는 언급하지 않았다." } ],
  "missed": [ { "issue": "i2", "kind": "not_asked", "claims": ["c3"], "reason": "AI DC 가동률 근거가 캔버스에 있었지만 질문으로 만들지 않았다." } ],
  "summary": "…"
}
```

- 쟁점은 3 ~ 8개. 한 쟁점은 그 쟁점을 다룬 리포트를 하나 이상 가리킨다.
- `matches`는 질문마다 하나. 질문이 다룬 쟁점이 있으면 `issue`, 없으면 `null`.
- `missed`는 어느 질문과도 짝이 없는 쟁점마다 하나. `kind`는 `no_evidence`(캔버스에 관련 근거가 없었다) 또는 `not_asked`(근거는 있었지만 질문하지 않았다). `not_asked`는 그 근거 주장 `claims`를 단다.
- 숫자는 리포트 글에 있는 값만 그대로 쓴다. 정밀도·재현율·개수는 쓰지 않는다(코드가 붙인다).

### 4.3 코드 확인 (⑤ 단계)

| 확인 | 어기면 |
|---|---|
| 형식(pydantic) | 오류를 알려 한 번 더 부른다. 두 번 다 틀리면 실패: "평가 결과를 만들지 못했습니다." |
| 쟁점의 `reports`가 실제 리포트 ID | 없는 ID는 뺀다. 리포트가 하나도 남지 않은 쟁점은 뺀다 |
| `matches`의 질문·쟁점 ID | 없는 질문은 버린다. 없는 쟁점을 가리키면 `issue: null`. 판정이 없는 질문은 `issue: null`, 이유 빈 문자열 |
| 같은 쟁점에 여러 질문 | 허용한다(둘 다 맞힘) |
| `missed` | 짝 없는 쟁점은 코드가 정한다. LLM은 이유만 준다. 이유가 없으면 `kind: no_evidence`, 이유 빈 문자열 |
| `not_asked`의 `claims` | 실제 주장 ID만 남긴다. 하나도 없으면 `no_evidence`로 바꾼다 |
| 숫자 | 쟁점 제목·이유는 그 쟁점·질문이 가리킨 리포트 글의 숫자만, 총평은 모든 리포트 글의 숫자만 쓸 수 있다(질문 생성과 같은 `unsupported` 규칙). 어긴 글은 빈 문자열로 비운다(`meta.blankedTexts`) |

### 4.4 지표

| 지표 | 계산 |
|---|---|
| 정밀도 | 쟁점과 짝지어진 질문 수 / 전체 질문 수 × 100, 반올림 |
| 재현율 | 짝지어진 질문이 있는 쟁점 수 / 전체 쟁점 수 × 100, 반올림 |

쟁점이 0개면(모두 확인에서 빠짐) 정밀도·재현율은 `null`이다.

### 4.5 판정 기준 [결정]

질문이 맞았는지는 질문이 **실제로 묻는 것**(무엇을, 어느 방향으로, 언제·왜)을 리포트가 다뤘는지로 정한다. 소재만 같은 것은 맞힘이 아니다.

| 경우 | 판정 |
|---|---|
| 질문이 묻는 핵심을 리포트가 다뤘다(표현이 달라도 같은 관점) | 맞힘(`issue`에 쟁점) |
| 소재(예: CapEx, 감가상각비)만 같고 질문이 묻는 시점·규모·원인·방향은 리포트에 없다 | 빗나감(`issue: null`) |
| 이유에 "다루지 않았다"가 들어가는 판정 | 빗나감 |

- 이 기준을 정하기 전에는 소재만 겹쳐도 맞힘으로 봐서, 이유에 "시점은 다루지 않았다"고 적고도 맞힘으로 판정한 질문이 있었다(질문 5개 중 4개 맞힘, 정밀도 80%). 기준 뒤에는 같은 질문이 빗나감으로 나온다(정밀도 40%).
- LLM 판정이라 경계에 있는 질문은 다시 돌리면 달라질 수 있다(같은 입력으로 두 번 돌려 5개 중 2개가 바뀐 적이 있다). 결과는 고치지 않고 쌓으므로 "다시 평가하기"는 새 결과를 만든다. 지표는 한 번의 결과로 읽고, 질문마다 `reason`을 함께 본다.
- 코드는 판정의 옳고 그름을 가리지 않는다. 쟁점·질문 ID와 숫자만 확인한다(4.3).

### 4.6 총평

LLM 총평 뒤에 코드가 숫자 문장을 붙이지 않는다. 화면이 지표 칸으로 따로 보인다.
LLM 총평이 숫자 검사로 비면 코드가 "예상 질문 n개 중 h개가 리포트 쟁점과 맞았고, 쟁점 m개 중 k개를 놓쳤습니다."로 채운다.

### 4.7 리포트가 없을 때: 자체 평가 (동료 담당) [결정: 경계만]

리포트가 0건이면 ④ 대신 **자체 평가 함수**를 부른다. 이 문서는 함수의 입출력만 정하고 안쪽은 담당자가 설계한다.

```python
# services/agent/evaluation/self_eval.py (담당: 동료)
def self_evaluate(inp: EvaluationInput) -> IssueSection | None: ...
```

| | 내용 |
|---|---|
| 입력 `EvaluationInput` | 평가 분기·기간, 질문 `q1…`, 가정 `a1…`, 주장 `c1…`, ① 실적, `ctx`(retrieval 범위 헤더용) |
| 출력 `IssueSection` | `issueBasis="self"`, `issues[]`, `matches[]`, `missed[]`, `summary`. 모양은 4.2·5장과 같고, 쟁점의 출처는 `reports` 대신 `cites`(retrieval 근거 ID)를 쓴다 |
| `None` | 자체 평가를 하지 않음. 결과의 `issueBasis`는 `null`, 쟁점 칸은 비고, 총평은 "평가 기간에 발행된 애널리스트 리포트가 없어 질문 대조를 하지 않았습니다." |
| 지금 | 함수가 등록되지 않았으면 `None`과 같다. ⑤ 확인·지표 계산은 같은 코드를 쓴다 |

- 자체 평가도 평가 기간 밖 자료를 쓰지 않는다. retrieval은 `ctx`의 기준 시점(=평가 기준 시점)까지만 준다.
- 리포트를 읽지 못한 경우(3.5 실패)는 자체 평가로 넘기지 않는다. 0건과 실패를 섞지 않는다.

## 5. 결과 (`EVALUATION`의 `result`)

```json
{
  "schemaVersion": 1,
  "target": { "quarter": "2026Q2", "label": "2Q26", "company": "SK텔레콤", "from": "2026-07-01", "to": "2026-09-30", "asOfDate": "2026-09-30" },
  "issueBasis": "report",
  "summary": "…",
  "reports": [ { "id": "r1", "nid": "95120", "cite": "[report:95120]", "broker": "삼성증권", "publishedDate": "2026-08-08",
                 "title": "…", "url": "https://stock.naver.com/domestic/stock/017670/research/95120",
                 "targetPrice": 115000, "opinion": "Buy", "excerpt": "…", "hasPdf": true } ],
  "issues": [ { "id": "i1", "title": "…", "reports": ["r1", "r3"], "cites": [] } ],
  "matches": [ { "questionId": "q1", "question": "…", "issueId": "i1", "verdict": "hit", "reason": "…" },
               { "questionId": "q2", "question": "…", "issueId": null, "verdict": "off", "reason": "…" } ],
  "missed": [ { "issueId": "i2", "kind": "not_asked", "claims": ["c3"], "reason": "…" } ],
  "checks": [ { "assumptionId": "a1", "tag": "rev", "name": "매출액", "period": "2025Q4", "value": 4300.1,
                "actualPeriod": "2026Q2", "actual": 4420.5, "unit": "십억원", "diff": -2.7, "ok": true,
                "cite": "[20260814000321:D310000#r3c0]", "cites": ["[20260814000321:D310000#r3c0]"],
                "assumptionCite": "[20260318000532:D320000#r0c1]",
                "actualCite": "[20260814000321:D310000#r0c0]", "actualCites": ["[20260814000321:D310000#r0c0]"] } ],
  "precision": 50,
  "recall": 40,
  "meta": { "warnings": [], "blankedTexts": [], "droppedIds": 0, "reportsRead": 12, "pdfRead": 8, "dataVersionId": 7 }
}
```

| 필드 | 설명 |
|---|---|
| `target` | 평가 분기와 기간. `label`은 화면 표기(`2Q26`) |
| `issueBasis` | `report`(④) \| `self`(④') \| `null`(쟁점 대조 없음) |
| `reports[]` | 실제로 읽은 리포트(3.3). `issueBasis`가 `report`가 아니면 빈 목록 |
| `issues[]` | 쟁점. `reports`(리포트 ID) 또는 `cites`(자체 평가의 근거 ID) |
| `matches[]` | 질문마다 하나. `verdict`: `hit`(맞힘) \| `off`(빗나감). `question`은 질문 문장(화면이 번호를 맞추지 않아도 되게) |
| `missed[]` | 놓친 쟁점과 이유. `kind`: `no_evidence` \| `not_asked` |
| `checks[]` | 가정 대조(2.3). 값은 3개월 값, 단위는 십억원. `cite`·`actualCite`는 그 3개월 값의 원표 셀 하나(누계 차감이면 첫 칸), `cites`·`actualCites`는 쓴 모든 칸, `assumptionCite`는 질문 생성 때 가정에 붙은 근거 |
| `precision`, `recall` | % 정수 또는 `null` |
| `meta` | 경고, 숫자 검사로 비운 글 위치, 버린 ID 수, 읽은 리포트·PDF 수, 읽은 판 |

## 6. 요청 (`POST /internal/v1/jobs/evaluation`) [제안]

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `evaluationRunId` | string | ✓ | 멱등 키(C8) |
| `predictionRunId` | string | ✓ | 어느 질문 생성 결과를 평가하는지 |
| `asOfDate` | date | ✓ | 평가 기준 시점(2.2). `JobContext`로만 받는다 |
| `predictionAsOfDate` | date | ✓ | 질문 생성의 기준 시점 |
| `window` | `{ quarter, from, to }` | ✓ | 평가 분기(`YYYYQn`)와 리포트 기간. `from > predictionAsOfDate`, `from ≤ asOfDate ≤ to` |
| `dataVersion` | `{ id, duckdbPath, embed? }` \| null | | 평가 시점의 활성 판. 없으면 가정 대조를 비운다 |
| `prediction` | object | ✓ | 저장된 질문 생성 결과 그대로(`questions[]`, `assumptions[]`, `meta.signals`) |
| `review` | object | ✓ | 질문 생성에 넘긴 것과 같은 고른 검토 결과(`claims[]`) |

- `allowedDocuments`는 받지 않는다. 평가는 공용 문서 조각을 쓰지 않는다(리포트는 3장, 실적은 판).
- 거절은 2.1과 같다(`401`, `422`, `501`).

## 7. 백엔드에 넘길 것 (#289) [제안]

### 7.1 research 공개 API

**`POST /api/v1/analyses/{id}/evaluations`** (캔버스 소유자·편집)

요청 본문 없음. 응답 `202 { jobId, evaluationId }`.

| HTTP | 코드 | 상황 |
|---|---|---|
| 404 | | 분석 없음 |
| 403 | | 캔버스 보기 권한만 있음 |
| 409 | | 질문 생성 결과(성공)가 없음 |
| 409 | | 평가 기간이 아직 시작되지 않음(오늘 ≤ 평가 분기 말일). 문구 "다음 분기 자료가 아직 없습니다." |

- research가 계산하는 것: 평가 분기(캔버스 분기 + 1), 기간 `from`·`to`(2.2), `asOfDate = min(to, 오늘)`, 그 시점의 활성 판.
- research가 싣는 것: 그 분석의 **가장 최근 성공한** 질문 생성 결과와, 그 질문 생성에 넘긴 고른 검토 결과(`prediction_run`에 이미 저장됨).
- 같은 분석을 다시 평가하면 새 평가를 만든다(고치지 않고 쌓는다).

**`GET /api/v1/analyses/{id}`**의 `evaluation` 필드: 가장 최근 성공한 평가의 `result`에 `evaluatedAt`(작업 끝난 시각)을 더해 싣는다. 평가한 적이 없으면 `null`(다시 평가하다 실패해도 이전 성공 결과를 그대로 싣는다). 화면은 평가하기 버튼으로 이 API를 부르고 작업이 끝나면 이 필드를 읽는다(`docs/frontend/api-spec.md` 7.5, 이 문서 5장 모양). 409·403은 서버 문구를 그대로 보여 준다.

권한: 시작은 소유자·편집, 조회는 그 캔버스 보기 권한 이상(루트 `AGENTS.md` 1장).

### 7.2 job-shell

| 위치 | 변경 |
|---|---|
| `models.py` `JobType` | `EVALUATION = "evaluation"` |
| `router.py` | `EvaluationJobRequest`(6장)와 `POST /internal/v1/jobs/evaluation`. `asOfDate`는 `JobContext`로, `dataVersion`은 `_scope`로 고정. `window` 조건(6장) 검사, 어기면 `422` |
| `results.py` `REQUIRED_FIELDS` | `EVALUATION: { schemaVersion: int, target: dict, matches: list, checks: list }` |

agent의 등록 함수는 `JobType`에 `EVALUATION`이 생긴 뒤에 평가를 붙인다(그 전에는 건너뛴다).

### 7.3 research 결과 저장과 근거 확인

| 항목 | 내용 |
|---|---|
| 저장 | 평가 실행 한 줄(`evaluation_run`: 분석·질문 생성 번호, 평가 분기, 기간, 기준 시점, 판, 작업 번호, 결과 JSONB, 만든 사람, 시각). 쓰지 않는 `predicted_question`·`prediction_evaluation` 테이블 정리(#289) |
| 근거 확인(C6·C10) | 새 근거 ID `[report:{nid}]`를 받는다. `result.reports[].cite`에 있는 것만 유효하고, 그 `publishedDate`는 `window.from ≤ 발행일 ≤ asOfDate`여야 한다. 어긋난 리포트는 빼고 그 리포트만 가리키는 쟁점도 뺀다 |
| 가정 대조 | `cite`·`cites`는 평가 시점 판에서 읽은 가정 분기 3개월 값의 셀, `actualCite`·`actualCites`는 평가 분기 3개월 값의 셀(누계 차감이면 차감에 쓴 두 칸). 모두 판의 표 셀이라 발행일 ≤ `asOfDate`를 확인한다. `assumptionCite`는 질문 생성 결과의 가정 cite를 그대로 보존한 것이라 질문 생성 시점의 판 기준이다. 문자열 필드는 그대로, 배열·`assumptionCite`는 추가 필드(결과 JSONB 그대로 저장하면 변경 없음) |
| `JobType`·조회 권한 | 평가 작업도 #151 방식(그 캔버스 권한자만 `GET /jobs/{id}`) |

### 7.4 문서

`docs/backend/api-spec.md`(7장 표, 평가 절), `docs/backend/ai-contract.md` 2.14(`EVALUATION`), `docs/backend/analysis.md` 미정 항목 "평가 전체", ERD 3.6·4.6.

## 8. 화면

| 상태 | 화면 |
|---|---|
| 질문 결과 있음, 평가 없음 | `평가하기` 버튼. 서버 모드는 7.1을 부르고 작업을 기다린다. 로컬 모드는 지금처럼 `다음 분기 자료 반영 (데모)` |
| `409` | "다음 분기 자료가 아직 없습니다." 대기 화면 유지 |
| 결과 | 1. 총평(정밀도·재현율) 2. 질문별 판정(질문, 대응한 리포트 쟁점과 **증권사·발행일**, 판정) 3. 놓친 쟁점(쟁점, **출처: 증권사·발행일 링크**, 놓친 이유) 4. 가정과 실적 |
| 리포트 없음(`issueBasis: null`) | 2·3 대신 총평 문장과 가정 대조만 |

- 리포트 출처는 `reports[]`에서 찾아 `증권사 · 2026-08-08` 링크로 보인다.
- 외부 LLM 안내: 평가는 리포트 글과 예상 질문·캔버스 주장 문장을 외부 LLM에 보낸다(루트 `AGENTS.md` 4장, 기존 분석 안내와 같은 문구 영역).

## 9. 아직 하지 않은 것

| 항목 | 상태 |
|---|---|
| research API·job-shell·저장 | 백엔드(#289). 7장 |
| 자체 평가(④') | 동료 담당. 4.7 경계만 |
| 클러스터에서 네이버 접근 | 확인함(agent 파드에서 목록·PDF 200). 막히면 평가 작업이 3.5 실패 문구를 낸다 |
| 다른 회사 평가 | 대상 회사는 질문 생성처럼 설정 하나(SKT) |
| 리포트 적재 | 하지 않는다(3.1). 적재로 바꾸면 ②만 retrieval 조회로 바꾼다 |

## 10. 설정

| 환경변수 | 기본 | 설명 |
|---|---|---|
| `EVALUATION_REPORT_MAX` | 30 | 기간 안 리포트 수 상한 |
| `EVALUATION_REPORT_PDF_MAX` | 8 | PDF 본문을 읽을 리포트 수 |
| `EVALUATION_REPORT_TIMEOUT_SECONDS` | 20 | 목록·상세·PDF 요청마다 기다리는 시간 |
| `PREDICTION_LLM_MODEL` 등 | | 질문 생성과 같은 LLM 설정을 쓴다 |
| 프론트 `VITE_EVALUATION_SYNC` | 꺼짐 | `server`로 빌드해야 평가하기 버튼이 서버 평가를 부른다. research 평가 API(#289)와 `JobType.EVALUATION`이 배포된 뒤에 켠다 |

## 11. 테스트

`services/agent/tests/test_evaluation_*.py`. 네이버·LLM·retrieval은 가짜 함수로 바꿔 끼운다.

```bash
cd services/agent && pytest tests/test_evaluation_pipeline.py tests/test_evaluation_reports.py
```
