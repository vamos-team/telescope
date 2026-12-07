"""① 실적 공급원: retrieval `query_financials`(3개월 값) → QuarterValue.

범위(기준 시점·판)는 retrieval이 헤더로 강제한다. 판이 없는 작업은 부르지 않는다.
"""

import logging
from collections.abc import Callable
from typing import Any

from job_shell.jobs.pipeline import JobContext, PipelineError

from evaluation.pipeline import QuarterValue
from prediction.pipeline import Fetched, Target
from prediction.retrieval import Call, RetrievalClient, RetrievalError
from prediction.sources import RETRIEVAL_FAILED

log = logging.getLogger(__name__)

MAX_QUARTERS = 12
NO_DATA_VERSION = "재무 데이터 판이 없어 가정을 대조하지 않았습니다"


def to_quarter_values(resp: dict[str, Any]) -> list[QuarterValue]:
    """값이 없는 칸은 뺀다. 계산한 3개월 값(derived)은 차감에 쓴 칸을 모두 근거로 단다(cite는 그중 첫 칸)."""
    out = []
    for r in resp.get("rows") or []:
        if r.get("value") is None or not r.get("quarter") or not r.get("account"):
            continue
        cite = r.get("cite")
        inputs = ((r.get("derived") or {}).get("inputs")) or []
        cells = tuple(i["cite"] for i in inputs if isinstance(i, dict) and i.get("cite"))
        out.append(QuarterValue(account=r["account"], period=r["quarter"], value=float(r["value"]),
                                cite=cite or (cells[0] if cells else None), cites=() if cite else cells))
    return out


def make_quarter_source(client: RetrievalClient, target: Target) -> Callable[[JobContext, list[str]], Fetched]:
    def quarter_source(ctx: JobContext, accounts: list[str]) -> Fetched:
        if ctx.data_version is None:
            return Fetched([], [NO_DATA_VERSION])
        args = {"corp_code": target.corp_code, "accounts": accounts, "basis": "consolidated",
                "max_quarters": MAX_QUARTERS, "cumulative": False}

        async def work(call: Call) -> dict[str, Any]:
            return await call("query_financials", args)

        try:
            resp = client.run(ctx, work)
        except RetrievalError as e:
            log.warning("retrieval 조회 실패(작업 %s): %s %s", ctx.job_id, e.code, e.message)
            raise PipelineError(RETRIEVAL_FAILED) from None
        return Fetched(to_quarter_values(resp), [])

    return quarter_source
