"""보고서 참고 의견(docs/ai/agent-report.md 5.3, ai-contract 2.21 `opinions[]`).

묶음에 나온 회사마다 Jupeter를 AUTO 레버 하나로 부른다. 투자의견·목표가 방향 라벨과 확률, 아젠다 앞 5개, 모델 이름, 현재 주가, 주로 본 근거 종류, 입력에 없던 것만 싣는다(#845).
목표가 금액·예상 상승률은 싣지 않는다(analyst-view.md V6). LLM은 이 결과를 보지 않는다.
판이 없으면 부르지 않고 `NO_DATA_VERSION`, 회사 하나가 실패하면 그 회사만 `FAILED`다. 둘 다 보고서는 만든다.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from job_shell.jobs.pipeline import JobContext

from analyst.core import AnalystInput, PredictLevers, _direction, _opinion, missing_inputs, signals
from prediction.schema import Lever

log = logging.getLogger(__name__)

FAILED_MESSAGE = "참고 의견을 받지 못했습니다."
NO_DATA_MESSAGE = "재무 데이터 판이 없어 참고 의견을 받지 못했습니다."
NO_COMPANY_REASON = "묶음에서 회사를 찾지 못해 참고 의견을 싣지 않았습니다."
AGENDA_MAX = 5

BuildInput = Callable[[JobContext, dict[str, Any]], AnalystInput]


def _box(company: str, status: str, message: str | None = None, **fields: Any) -> dict[str, Any]:
    box = {"company": company, "status": status, "opinion": None, "targetDirection": None, "agenda": [],
           "model": None, "message": message, "currentPrice": None, "evidenceTypes": [], "missingInputs": []}
    box.update(fields)
    return box


def opinions(ctx: JobContext, payload: dict[str, Any], companies: list[str], build_input: BuildInput,
             predict_levers: PredictLevers) -> tuple[list[dict[str, Any]], str | None]:
    """회사마다 참고 의견 칸을 만든다. 회사가 없으면 `([], NO_COMPANY_REASON)`."""
    if not companies:
        return [], NO_COMPANY_REASON
    if ctx.data_version is None:
        return [_box(c, "NO_DATA_VERSION", NO_DATA_MESSAGE) for c in companies], None
    boxes: list[dict[str, Any]] = []
    for company in companies:
        try:
            ai = build_input(ctx, {**payload, "company": company})
            [out] = predict_levers(ai.inp, [Lever(mode="AUTO")])
            tp = out.tuple_prediction
            boxes.append(_box(company, "OK", opinion=_opinion(out), targetDirection=_direction(out),
                              agenda=[a.keyword for a in (tp.agenda_weights or [])[:AGENDA_MAX]],
                              model={"name": out.model.name, "revision": out.model.revision},
                              currentPrice=ai.current_price, evidenceTypes=signals([out])["evidenceTypes"],
                              missingInputs=missing_inputs(ai)))
        except Exception:  # noqa: BLE001 - 한 회사의 실패가 보고서 전체를 막지 않는다
            log.warning("참고 의견을 받지 못했다: job_id=%s, company=%s", ctx.job_id, company, exc_info=True)
            boxes.append(_box(company, "FAILED", FAILED_MESSAGE))
    return boxes, None
