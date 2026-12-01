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
ACCOUNT_NAMES = {
    "revenue": "매출액", "op_income": "영업이익", "pretax_income": "세전이익", "net_income": "당기순이익",
    "cogs": "매출원가", "sga": "판매비와관리비", "depreciation": "감가상각비", "interest_expense": "이자비용",
    "ocf": "영업활동현금흐름", "capex": "설비투자", "total_assets": "자산총계", "total_liabilities": "부채총계",
    "total_equity": "자본총계", "cash": "현금성자산", "ppe": "유형자산", "borrowings": "차입금",
    "net_income_controlling": "지배주주순이익",
}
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
        return {"label": lp.label, "prob": round(lp.probs[lp.label], 3) if lp.probs else None}

    return {
        "model": {"backend": backend, "name": out.model.name, "revision": out.model.revision},
        "opinion": {"label": op.label, "prob": None if op_prob is None else round(op_prob, 3)},
        "targetDirection": None if direction is None else {"label": direction.label, "prob": round(direction.probs[direction.label], 3)},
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


def llm_view(report: dict[str, Any]) -> dict[str, Any]:
    """LLM에 줄 부분. 모델 정보와 예상 수익률은 뺀다(수익률은 상수 예측보다 오차가 커서 질문 근거로 쓰지 않는다)."""
    return {k: v for k, v in report.items() if k not in ("model", "expectedReturnPct")}
