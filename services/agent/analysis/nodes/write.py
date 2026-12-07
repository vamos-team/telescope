"""⑥ write: 총평·정리 글·인사이트 해석·지적(LLM, 지침 prompts/write.md). 판정을 바꾸지 않는다."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from analysis.common import evidence_label, overall_verdict, resolve_line
from analysis.llm import LLM, call_json
from analysis.nodes.compute import MOVES_TITLE
from analysis.nodes.search import near_cards
from analysis.state import AnalysisState

NO_CLAIMS_TEXT = "검토할 주장이 없습니다. 의견 메모나 IR · 뉴스 카드를 올리면 주장으로 검토합니다."


class OverallOut(BaseModel):
    model_config = ConfigDict(extra="ignore")
    verdict: Literal["충분", "보통", "부족"]
    text: str


class InsightOut(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    ai: str = ""


class FindingOut(BaseModel):
    model_config = ConfigDict(extra="ignore")
    cardId: str
    level: Literal["bad", "warn"]
    text: str = Field(min_length=1)
    ref: str | None = None


class WriteOut(BaseModel):
    model_config = ConfigDict(extra="ignore")
    overall: OverallOut
    note: str = ""
    insights: list[InsightOut] = Field(default_factory=list)
    findings: list[FindingOut] = Field(default_factory=list)


def insights_of(facts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"id": "moves", "title": MOVES_TITLE, "facts": facts}] if facts else []


def write(state: AnalysisState, llm: LLM) -> dict[str, Any]:
    claims = [state["claims"][cid] for cid in state.get("order") or []]
    lines = state.get("lines") or {}
    insights = insights_of(state.get("facts") or [])
    if not claims and not insights:
        return {"texts": {"overall": {"verdict": "부족", "text": NO_CLAIMS_TEXT}, "note": "", "insights": {}, "findings": []}}

    links = (state["payload"].get("canvas") or {}).get("links") or []
    cards = state.get("cards") or {}
    claims_data = []
    for c in claims:
        near = near_cards(c, links)
        claims_data.append({
            "id": c["id"], "text": c["text"], "source": c["source"], "cardId": c.get("cardId"),
            "verdict": c["verdict"], "need": c.get("need"),
            "evidence": [
                {
                    "cite": e["cite"],
                    "label": evidence_label(resolve_line(lines[e["cite"]], card_id=c.get("cardId"), near=near, lines=lines)),
                    "fit": e["fit"], "ok": e["ok"],
                }
                for e in c["evidence"]
            ],
            # 분해추정(#497). 사실이 아니라 추정이다. 숫자는 text에 코드가 쓴 값만 쓸 수 있다
            "estimate": ({"text": c["estimate"]["text"], "formula": c["estimate"]["formula"],
                          "assumptions": [{k: a[k] for k in ("name", "value", "unit", "reason")}
                                          for a in c["estimate"]["assumptions"]]}
                         if c.get("estimate") else None),
        })
    data = {
        "userInput": state["payload"].get("user_input"),
        "claims": claims_data,
        "insights": [{"id": i["id"], "title": i["title"], "facts": [{"text": f["text"], "cite": f["cite"]} for f in i["facts"]]}
                     for i in insights],
        "codeFindings": [{k: f[k] for k in ("cardId", "level", "text")} for f in state.get("code_findings") or []],
        "cards": [{"cardId": cid, "title": c["title"]} for cid, c in cards.items()],
    }
    out = call_json(llm, "write", data, WriteOut, fail_message="검토 글을 쓰지 못했습니다.")
    verdict = overall_verdict([c["verdict"] for c in claims])  # 총평 판정은 코드 규칙을 따른다
    return {"texts": {
        "overall": {"verdict": verdict, "text": out.overall.text.strip() if claims else NO_CLAIMS_TEXT},
        "note": out.note.strip(),
        "insights": {i.id: i.ai.strip() for i in out.insights},
        "findings": [f.model_dump() for f in out.findings],
    }}
