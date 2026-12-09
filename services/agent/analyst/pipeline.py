"""애널리스트 Agent 공통 단계 ②~⑤. docs/ai/agent-analyst-view.md."""

from __future__ import annotations

import logging
from typing import Any, Literal

from analysis.llm import LLM
from job_shell.jobs.pipeline import JobContext

from analyst.core import AnalystInput, PredictLevers, missing_inputs, run_model
from analyst.verify import Checked, check_body, evidence_tables, fallback_body, fallback_title, title_ok
from analyst.write import AnalystDraft, WriteFailed, write_draft

log = logging.getLogger(__name__)

SCHEMA_VERSION = 1
NO_CITED_WARNING = "근거로 확인되는 문장이 없어 요약에 의견만 담았습니다."
FALLBACK_WARNING = "요약 글을 만들지 못해 의견과 쟁점만 담았습니다."


def _summarize(ctx: JobContext, ai: AnalystInput, company: str, sig: dict[str, Any],
               llm: LLM) -> tuple[str, Checked, list[str], str | None]:
    warnings: list[str] = []
    try:
        draft, digest = write_draft(llm, company, sig, ai.evidence)
        checked = check_body(draft.body, ai.evidence)
        if not checked.cited and checked.notes:
            log.info("애널리스트 요약에 근거 문장이 없어 한 번 다시 씁니다(작업 %s)", ctx.job_id)
            try:
                second, digest = write_draft(llm, company, sig, ai.evidence, (draft, checked.notes))
                again = check_body(second.body, ai.evidence)
                if again.cited or (again.body and not checked.body):
                    draft, checked = second, again
            except WriteFailed:
                pass
    except WriteFailed:
        draft, digest, checked = AnalystDraft(), None, Checked(body="", cited=[])
    if not checked.body:
        checked = Checked(body=fallback_body(sig), cited=[], notes=checked.notes, dropped_cites=checked.dropped_cites)
        warnings.append(FALLBACK_WARNING)
    elif not checked.cited:
        warnings.append(NO_CITED_WARNING)
    title = draft.title.strip() if title_ok(draft.title) else fallback_title(company, sig)
    return title, checked, warnings, digest


def run_analyst(
    ctx: JobContext,
    ai: AnalystInput,
    *,
    company: str,
    kind: Literal["view", "insight"],
    predict_levers: PredictLevers,
    llm: LLM,
    year: int | None = None,
) -> dict[str, Any]:
    sig = run_model(ai, predict_levers)
    title, checked, warnings, digest = _summarize(ctx, ai, company, sig, llm)
    cites = [{"cite": c, "cardId": ai.evidence[c].get("cardId"), "publishedDate": ai.evidence[c]["publishedDate"]}
             for c in checked.cited]
    if kind == "insight":
        cites = [{k: v for k, v in c.items() if k != "cardId"} for c in cites]
    meta: dict[str, Any] = {
        "model": sig["model"],
        "missingInputs": missing_inputs(ai),
        "warnings": list(dict.fromkeys([*ai.warnings, *warnings])),
        "angles": sig["angles"],
        "droppedCites": checked.dropped_cites,
        "droppedSentences": len(checked.notes),
        "promptHash": digest,
    }
    result: dict[str, Any] = {
        "schemaVersion": SCHEMA_VERSION,
        "company": company,
        "opinion": sig["opinion"],
        "targetDirection": sig["targetDirection"],
        "currentPrice": ai.current_price,
        "agenda": sig["agenda"],
        "evidenceTypes": sig["evidenceTypes"],
        "summary": {"title": title, "body": checked.body, "cites": cites},
    }
    if kind == "view":
        result["evidenceCardIds"] = list(dict.fromkeys(c["cardId"] for c in cites if c.get("cardId")))
        meta["skippedCards"] = ai.skipped
        meta["usedCardIds"] = ai.used_card_ids
    else:
        result["year"] = year
        result["evidenceTables"] = evidence_tables(checked.cited)
    result["meta"] = meta
    return result
