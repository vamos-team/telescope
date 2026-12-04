"""④ 신호 보고서: 예측모델 출력(PredictionOutput) → 사람이 읽는 이름과 근거 ID(cite).

모델 내부 chunk_id는 여기서 cite로 바뀌고 보고서 밖으로 나가지 않는다(agent-pipeline.md A1).
"""

from typing import Any

from prediction.schema import PredictionOutput

EVIDENCE_NAMES = {
    "vs_expectation": "기대치 비교", "segment": "사업부", "volume_price_cost": "물량·가격·비용", "one_off": "일회성",
    "estimate": "추정치", "valuation": "밸류에이션", "shareholder_return": "주주환원",
    "orders_guidance_new": "수주·가이던스", "industry_macro": "업황·거시", "company_event": "회사 이벤트", "timing": "시점",
}
EVIDENCE_ANGLES = {
    "vs_expectation": "시장 기대치 대비 실적 수준과 괴리 원인",
    "segment": "사업부·신사업별 매출 기여도와 수익성 차별화",
    "volume_price_cost": "물량·단가·비용 구조 변화와 마진 영향",
    "one_off": "일회성 손익 여부와 경상 수익성 수준",
    "estimate": "향후 분기·연간 실적 추정치 변동 요인",
    "valuation": "밸류에이션 멀티플과 재평가 요인",
    "shareholder_return": "배당·자사주 등 주주환원 여력과 현금흐름",
    "orders_guidance_new": "연간 가이던스 달성률·수주 및 하반기 집행 계획",
    "industry_macro": "업황·경쟁 환경과 거시 변수 영향",
    "company_event": "신규 투자·구조 변화 등 회사 이벤트의 실적 반영 시점",
    "timing": "비용·매출 인식 시점과 분기별 추이",
}
_AGENDA_STOPWORDS = frozenset({
    "배로", "으로", "에서", "까지", "부터", "대비", "기준", "관련", "통해", "대한", "위해", "따른", "있는", "없는",
    "이번", "올해", "내년", "전년", "동기", "분기", "연간", "계획", "전망", "수준", "영향", "증가", "감소", "유지",
})
ACCOUNT_NAMES = {
    "revenue": "매출액", "op_income": "영업이익", "pretax_income": "세전이익", "net_income": "당기순이익",
    "cogs": "매출원가", "sga": "판매비와관리비", "depreciation": "감가상각비", "interest_expense": "이자비용",
    "ocf": "영업활동현금흐름", "capex": "설비투자", "total_assets": "자산총계", "total_liabilities": "부채총계",
    "total_equity": "자본총계", "cash": "현금성자산", "ppe": "유형자산", "borrowings": "차입금",
    "net_income_controlling": "지배주주순이익",
}
# 우회한 실행에서 missingInputs에 붙는 항목. 화면에는 보이지만 LLM 지침(scopeNote)에는 넣지 않는다(프롬프트가 금지한 시스템 용어)
MODEL_SIGNAL = "예측모델 신호"
EVIDENCE_TOP = 3
FOCUS_TOP = 3
# 이보다 가벼운 칸·조각은 모델이 사실상 보지 않은 것이라 보고서에 싣지 않는다
MIN_WEIGHT = 0.05


def build_report(
    out: PredictionOutput,
    chunks: dict[str, dict[str, Any]],
    cell_cites: dict[tuple[str, str], str],
    backend: str,
    missing_inputs: list[str],
) -> dict[str, Any]:
    """chunks: chunk_id → {cite, text}. cell_cites: (계정, 분기) → 재무 수치의 cite."""
    tp = out.tuple_prediction
    op = tp.opinion
    op_prob = op.non_buy_prob if op.label == "NON_BUY" else op.probs.get(op.label or "")
    direction = tp.target_price.direction

    evidence = sorted(((k, p) for k, p in (tp.evidence_types or {}).items()), key=lambda kv: -kv[1])[:EVIDENCE_TOP]

    cells = []
    for c in out.grounding_pointers.cell_pointer.top_cells:
        if c.weight < MIN_WEIGHT or len(cells) == FOCUS_TOP:
            continue
        cite = cell_cites.get((c.account, c.period)) if c.table == "fin_grid" and c.period else None
        cells.append({"table": c.table, "account": c.account, "name": ACCOUNT_NAMES.get(c.account, c.account),
                      "period": c.period, "cite": cite, "weight": round(c.weight, 3)})

    focus_chunks = [
        {"cite": chunks[p.chunk_id]["cite"], "text": chunks[p.chunk_id]["text"], "weight": round(p.weight, 3)}
        for p in out.grounding_pointers.context_pointer[:FOCUS_TOP]
        if p.weight >= MIN_WEIGHT and p.chunk_id in chunks
    ]

    def label_prob(lp: Any) -> dict[str, Any] | None:
        if lp is None or lp.label is None:
            return None
        return {"label": lp.label, "prob": round(p, 3) if (p := (lp.probs or {}).get(lp.label)) is not None else None}

    return {
        "model": {"backend": backend, "name": out.model.name, "revision": out.model.revision},
        "opinion": {"label": op.label, "prob": None if op_prob is None else round(op_prob, 3)},
        "targetDirection": label_prob(direction),
        "expectedReturnPct": tp.target_price.predicted_return_pct,
        "surprise": label_prob(tp.surprise),
        "analysisType": label_prob(tp.analysis_type),
        "evidenceTypes": [{"type": k, "name": EVIDENCE_NAMES.get(k, k), "prob": round(p, 3)} for k, p in evidence],
        "agenda": [{"keyword": a.keyword, "weight": round(a.weight, 3)} for a in tp.agenda_weights or []],
        "focusCells": cells,
        "focusChunks": focus_chunks,
        "missingInputs": missing_inputs,
        "warnings": list(out.model.warnings),
    }


def bypass_report(backend: str, missing_inputs: list[str], chunks: int, limit: int) -> dict[str, Any]:
    """예측모델을 건너뛴 실행의 신호 보고서. build_report와 같은 키에 값만 비운다.

    화면은 missingInputs를 "반영되지 않았습니다" 줄로 그리므로, 예측모델 신호가 빠진 것도 거기에 보인다.
    """
    return {
        "model": None, "opinion": None, "targetDirection": None, "expectedReturnPct": None, "surprise": None,
        "analysisType": None, "evidenceTypes": [], "agenda": [], "focusCells": [], "focusChunks": [],
        "missingInputs": [*missing_inputs, MODEL_SIGNAL],
        "warnings": [],
        "bypass": {"reason": "chunks_over_limit", "backend": backend, "chunks": chunks, "limit": limit},
    }


def _clean_agenda(agenda: list[dict[str, Any]]) -> list[str]:
    """의제 키워드에서 1글자·숫자·조사 파편과 중복을 뺀다."""
    out: list[str] = []
    seen: set[str] = set()
    for item in agenda:
        kw = str(item.get("keyword") or "").strip()
        if len(kw) < 2 or kw.isdigit() or kw in _AGENDA_STOPWORDS:
            continue
        key = kw.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(kw)
    return out


def _stance_guide(report: dict[str, Any]) -> str:
    """분류 라벨(opinion·targetDirection·surprise)을 애널리스트 질문 톤 지침으로 바꾼다. 라벨·확률은 노출하지 않는다."""
    if report.get("missingInputs"):
        return "단기 주가·서프라이즈 단정보다 비용 구조, 중장기 수익성, 투자 집행 계획의 정합성을 검증하는 톤으로 질문한다."
    surprise = (report.get("surprise") or {}).get("label")
    direction = (report.get("targetDirection") or {}).get("label")
    opinion = (report.get("opinion") or {}).get("label")
    if surprise == "MISS" or direction == "DOWN" or opinion in ("SELL", "NON_BUY"):
        return "실적 하방 리스크, 비용 부담 확대, 가이던스 보수화 가능성을 집중적으로 파고드는 검증 톤으로 질문한다."
    if surprise == "BEAT" or direction == "UP":
        return "실적 개선의 지속 가능성과 일회성 여부, 추가 수익성 상향 여력을 확인하는 톤으로 질문한다."
    return "실적 자체의 변동보다 핵심 비용·투자 가정의 타당성과 중장기 수익성 방어 논리를 확인하는 톤으로 질문한다."


def llm_view(report: dict[str, Any]) -> dict[str, Any]:
    """LLM에 줄 애널리스트 브리핑 지침.

    모델 정보·예상 수익률·확률·가중치·내부 텐서 경고를 모두 빼고, 애널리스트가 어떤 각도와 우선순위로
    질문할지에 대한 정성 지침만 넘긴다(확률 숫자가 본문에 섞여 검증에 걸리는 문제를 막는다).
    """
    view: dict[str, Any] = {
        "stanceGuide": _stance_guide(report),
        "focusAngles": [
            {"name": e["name"], "angle": EVIDENCE_ANGLES.get(e["type"], e["name"])}
            for e in report.get("evidenceTypes", [])
        ],
        "keyThemes": _clean_agenda(report.get("agenda", [])),
        "focusMetrics": [
            {"name": c["name"], "period": c.get("period"), "cite": c.get("cite")}
            for c in report.get("focusCells", [])
        ],
        "focusEvidence": [
            {"cite": c["cite"], "text": c["text"]}
            for c in report.get("focusChunks", [])
        ],
    }
    if scope := [m for m in report.get("missingInputs", []) if m != MODEL_SIGNAL]:
        view["scopeNote"] = f"{'·'.join(scope)} 미반영(공시·캔버스 자료 기준)"
    return view
