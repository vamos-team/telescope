# 프런트엔드 — AI 출력 계약 · 보고서 템플릿

> 기준 문서: `docs/ai/api-spec.md`(2.4·2.5), `docs/ai/agent-prediction.md`, `docs/backend/analysis.md`
> 반영 코드: `services/frontend/src/local/ai.ts`, `services/frontend/src/components/AnalysisView.vue`, `services/frontend/src/App.vue`
>
> 이 문서는 AI 에이전트(`ANALYSIS`, `PREDICTION`)가 생성한 JSON 결과를 프런트엔드가 **어떤 보고서 템플릿으로 렌더링·검증·내보내기**하는지 정한다.
> (backend ↔ ai 서버 간 HTTP/작업 호출 공통 규약은 [`docs/backend/ai-contract.md`](../backend/ai-contract.md)에서 다룬다.)

---

## 1. 공통 규약

### 1.1 근거 ID (`cite`)
| 종류 | 정식 표기 (AI · Backend) | 로컬 목업 표기 | 화면 동작 |
|---|---|---|---|
| 공시 표 셀 | `[{tableId}#r{행}c{열}]` | `{tableId}#r{행}c{열}` | 클릭 시 대괄호를 벗겨 해당 표 카드로 이동·강조 |
| 문서 본문 | `[doc:{documentVersionId}]` | `doc:{docId}` | 클릭 시 해당 문서 카드로 이동·강조 |
| 문서 수치 | `[doc:{documentVersionId}#f{번호}]` | `doc:{docId}#f{번호}` | 클릭 시 해당 문서 카드로 이동·강조 |
| 대시보드 값 | `[dash:{panelId}#{행}@{기간 라벨}]` | `dash:{panelId}#{행}@{기간 라벨}` (열 번호가 아니라 열 머리, 예 `@2025` · `@2025Q3`) | 클릭 시 해당 대시보드 카드로 이동·강조 |

- 프런트엔드는 대괄호 유무를 모두 수용한다(`stripCiteBrackets`).
- Markdown 내보내기에서는 `formatCiteBracket`으로 항상 단일 대괄호(`[...]`)로 정규화해 이중 대괄호(`[[...]]`)가 나오지 않게 한다.
- 모델 내부 조각 ID(`chunk_id`, 예: `c_01`)는 AI·Backend 단계에서 제거되며 화면에 노출하지 않는다.

### 1.2 숫자 · 단위 원칙
- 금액·변화율 등 숫자는 코드가 계산·단위 변환(기본 `십억원`)한 값만 사용한다.
- 숫자 검증(`check_report`, `check_questions`)을 통과하지 못해 AI가 비운 문자열이나 `NaN`/`null` 값은 화면이 추측해 채우지 않고 빈 상태 안내 또는 `—`로 표시한다.

---

## 2. 애널리스트 리포트 · 예상 질문 (`PREDICTION`) 계약 및 템플릿

### 2.1 입력 JSON 스키마 (프런트엔드 기대 모양)

```json
{
  "schemaVersion": 1,
  "report": {
    "title": "AI 데이터센터 성장에도 비용 부담 지속…수익성 방어가 관건",
    "summary": "3~4문장 투자 요지. 미반영 자료가 있으면 끝에 한 구절로만 표기.",
    "sections": [
      {
        "heading": "쟁점 제목",
        "body": "3~5문장 쟁점 본문",
        "cite": ["[20260318000532:D320000#r5c1]", "[doc:41]"]
      }
    ]
  },
  "questions": [
    {
      "topic": "AI DC 수익성",
      "tags": ["da", "capex"],
      "q": "애널리스트가 경영진·IR에 던질 구체적 질문 한 문장",
      "why": "애널리스트 관점에서 실적·수익성·현금흐름에 왜 중요한지 1~2문장",
      "level": "높음",
      "cite": ["[20260318000532:D320000#r5c1]", "[doc:41]"]
    }
  ],
  "assumptions": [
    {
      "tag": "da",
      "name": "감가상각비",
      "value": 590.7,
      "cite": "[20260318000532:D320000#r5c1]",
      "period": "2026Q1",
      "publishedDate": "2026-05-07"
    }
  ],
  "meta": {
    "signals": {
      "missingInputs": ["주가", "직전 리포트", "잠정실적"]
    }
  }
}
```

### 2.2 생성 주체별 역할 분담
| 영역 | 생성 주체 | 소스 위치 |
|---|---|---|
| `report` (`title`, `summary`, `sections[]`) | LLM (`SYSTEM_PROMPT` + Pydantic `Report`) + 코드 검증(`check_report`) | `services/agent/prediction/questions.py`, `pipeline.py` |
| `questions[]` (`topic`, `tags`, `q`, `why`, `level`, `cite`) | LLM (Pydantic `Question`) + 코드 검증(`check_questions`) | `services/agent/prediction/questions.py`, `pipeline.py` |
| `assumptions[]` (기준 재무 요약 표) | **코드 직접 생성** (LLM 미경유, 대상 회사 기준 분기 공시 원본값, 단위 `십억원`) | `services/agent/prediction/pipeline.py` `build_assumptions` |
| `meta.signals` | 예측모델(D7/htca) 신호. `llm_view()`로 정성 지침만 LLM에 전달 | `services/agent/prediction/signals.py` |

### 2.3 화면 렌더링 템플릿 (C22 질문 탭)

화면은 아래 순서와 규칙으로 문서를 구성한다.

| 순서 | 화면 블록 | 데이터 매핑 | 렌더링 · 빈 값 규칙 |
|---|---|---|---|
| 0 | 상단 바 오른쪽 액션 | — | `내보내기` 오른쪽에 `평가하기` 배치 (별도 `Markdown` 버튼은 두지 않음) |
| 1 | **헤드라인** (`h1.qtitle`) | `report.title` | 단독 1줄 말줄임(`title` 속성으로 전체 확인). 비어 있으면 `"애널리스트 질문"` |
| 2 | **메타 줄** | `quarter`, `at` | 다음 줄에 `기준 시점 {quarter} · 작성 일자 {yyyy-MM-dd}` |
| 3 | **투자 요지** | `report.summary` | `report`에 제목·요지·절 중 하나라도 있을 때 섹션 표시. `summary`가 숫자 검증으로 비었으면 `"근거가 확인된 투자 요지가 없어 핵심 쟁점과 예상 질문 중심으로 정리했어요."` |
| 4 | **기준 재무 요약** | `assumptions[]` | 4열 표: `항목` · `기준 분기` · `공시 값 (십억원)` · `근거`(cite 버튼). `assumptions`가 비면 섹션 생략. 숫자가 유한하지 않으면 `—` |
| 5 | **핵심 쟁점** | `report.sections[]` | 절마다 `h3(heading)` · 본문 `p(body)` · `근거(cite[] 버튼)`. `sections`가 비면 섹션 생략 |
| 6 | **예상 질문** | `questions[]` | `level === "높음"` 우선 정렬. 항목마다 `Q{n}` · `중요도 {높음\|보통}` · 주제 태그(`tag_names[tags[0]] ?? topic`) · 질문(`q`) · `애널리스트 관점`(`why`, 있으면 표시) · `미리 준비할 근거`(`cite[]`, 없으면 `"캔버스에 없어요"`). 질문이 0개면 빈 상태 안내 |
| 7 | **미반영 입력 각주** | 서버 응답: 최상위 `missingInputs`(#219, backend는 `meta.signals`를 내리지 않음) / 로컬 예측 브리지: `meta.signals.missingInputs`(또는 `meta.missingInputs`) | 값이 있을 때만 최하단 1줄: `※ {항목1} · {항목2} 자료는 이번 분석에 반영되지 않았습니다.` 영문 키(`price`, `prev_report`, `preliminary`, `consensus`)는 한국어 라벨로 매핑하고 중복 제거 |

### 2.4 기본 화면에서 숨기는 항목
- `meta.signals`의 모델 정보(`name`, `revision`), `expectedReturnPct`, 분류 라벨·확률(`surprise`, `opinion`, `targetDirection`, `evidenceTypes.prob`), 가중치(`agenda.weight`, `focusCells.weight`, `focusChunks.weight`)
- `meta.warnings`, `meta.blankedTexts`, `meta.droppedCites`, `meta.droppedQuestions` 등 내부 기술·검증 메타데이터
- 기존 신호 보고서 형태의 중복 총평 문구와 쟁점별 질문 수 집계 표

### 2.5 Markdown 내보내기 템플릿

상단 `내보내기` → `Markdown으로 내보내기`(`analysisMd`의 2장)는 아래 구조를 따른다. 예상 질문 순서와 `Q{n}` 번호는 화면과 같은 `sortQuestions`(중요도 `높음` 우선) 순서다.

```markdown
## 2. 애널리스트 리포트 · 예상 질문

### {report.title}

**투자 요지** {report.summary}

### 기준 재무 요약

| 항목 | 기준 분기 | 공시 값 (십억원) | 근거 |
|---|---:|---:|---|
| {name} | {period} | {value} | [{cite}] |

### {section.heading}

{section.body}

- 근거: [{cite1}] [{cite2}]

### 예상 질문

#### Q1. {topicName} (중요도 {level})

> {q}

- 애널리스트 관점: {why}
- 미리 준비할 근거: [{cite1}] [{cite2}]

> 참고: {missingInputs} 자료는 이번 분석에 반영되지 않았습니다.
```

---

## 3. 검토 결과 (`ANALYSIS`) 계약 및 템플릿 (C21 검토 탭)

| 화면 블록 | 데이터 매핑 | 비고 |
|---|---|---|
| 상단 바 오른쪽 액션 | — | `내보내기` 오른쪽에 `질문하기` 배치 (질문 전: `verdict === "충분"`이고 근거가 붙은 주장이 1개 이상 & 캔버스 미변경 시 활성 / 질문 후: 클릭 시 질문 탭 이동) |
| 머리 | `quarter`, `at` | 1줄 `검토 내역`, 다음 줄 `기준 시점 · 작성 일자` |
| 1. 총평 | `review.overall`, `review.claims[]` | 전체 판정 문구 + 출처별 주장 수·판정(`충분`/`보통`/`부족`) 집계 표 |
| 2. 근거 검토 | `review.findings[]`, `review.claims[]` | 카드별 지적 표 + 주장별 카드(출처·판정·문장·근거별 평가 `cite` 버튼·보완 안내 `need`) |
| 3. AI 인사이트 | `review.insights[]` | 사실 목록(`facts[]` + `cite` 버튼) · AI 해석(`ai`) · 관련 뉴스 링크 |
| 4. 보완하면 좋을 근거 | `review.claims[].need` | `verdict !== "충분"`인 보완 안내 중복 제거 목록 |
| 화면 미노출 (내보내기 전용) | `review.memos[]`, `review.note` | `프롬프트로 추출`·`Markdown으로 내보내기`에만 포함 |

---

## 4. 프런트엔드 검증 · 예외 처리 계약

- **응답 검증 (`normalizePredictionResult`)**:
  - 최상위가 객체가 아니거나 `questions`가 배열이 아니면 오류로 처리하고 세션에 결과를 붙이지 않는다.
  - `assumptions[]` 중 `value`가 유한 숫자가 아니거나 `name`/`cite`가 비어 있는 항목은 제외한다.
  - `report.sections[]` 중 제목과 본문이 모두 빈 항목은 제외한다.
- **경합 · 실패 처리**:
  - 로컬 목업 · 로컬 브리지: 요청 대기 중 캔버스가 변경(`s.sig !== cv.sig`)되거나 다른 캔버스로 이동하면 도착한 응답을 버리고 다시 분석 안내를 표시한다.
  - 서버 분석 · 질문(`VITE_ANALYSIS_SYNC=server`): 결과는 요청 시점 스냅샷 기준으로 서버에 이미 저장되므로 캔버스가 바뀌어도 버리지 않고 세션에 붙인다(낡음은 `캔버스가 변경되었습니다` 안내로 표시). 다른 캔버스로 이동했거나 화면을 떠났을 때만 버린다. 버리면 재시도가 같은 분석에 중복 요청이 되기 때문이다.
  - `409`(근거 충분 주장 없음, `analysis.md` A10), `403`(`K002` 보기 권한만 있음: "편집 권한이 있어야 분석·질문을 생성할 수 있습니다." / `K001` 캔버스 권한 없음: "이 캔버스를 볼 권한이 없습니다." / 그 밖(`A004` 작업 폴링 #279): "작업 상태를 확인할 권한이 없습니다."), `job FAILED`, 타임아웃(로컬 브리지 `VITE_PREDICTION_URL`: 90초 `PREDICTION_TIMEOUT_MS`, 서버 분석·질문 폴링 `waitJob`: 180초 `SERVER_JOB_TIMEOUT_MS`) 시 `window.alert` 대신 분석 화면 상단 알림 바에 사유를 표시하고 `doing` 상태를 정리해 검토 화면에서 재시도할 수 있게 한다. 서버 폴링 시간 초과 시에는 클라이언트 폴링만 중단하며 백엔드 작업 자체는 강제 취소하지 않는다.
