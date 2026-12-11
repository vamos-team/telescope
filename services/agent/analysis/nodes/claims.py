"""③ extract_claims: 메모 분류와 주장 뽑기(LLM, 지침 prompts/extract_claims.md).

LLM이 낸 주장 중 뽑을 수 있는 곳(의견 메모, 문서 카드)에서 나온 것만 남긴다. 태그·회사는 입력 목록 안의 값만 둔다.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from analysis import companies
from analysis.llm import LLM, call_json
from analysis.sources import Sources
from analysis.state import AnalysisState

MemoKind = Literal["지시", "근거", "의견"]


class MemoOut(BaseModel):
    model_config = ConfigDict(extra="ignore")
    key: str
    kind: MemoKind


class ClaimOut(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    text: str = Field(min_length=1)
    tags: list[str] = Field(default_factory=list)
    company: str | None = None


class ExtractOut(BaseModel):
    model_config = ConfigDict(extra="ignore")
    memos: list[MemoOut]
    claims: list[ClaimOut]


def extract_claims(state: AnalysisState, llm: LLM, sources: Sources) -> dict[str, Any]:
    memo_sentences = state.get("memo_sentences") or []
    doc_cards = state.get("doc_cards") or []
    if not memo_sentences and not doc_cards:
        return {"memos": [], "claims": {}, "order": [], "pending": []}

    titles = state.get("cards") or {}
    links = (state["payload"].get("canvas") or {}).get("links") or []
    data = {
        "userInput": state["payload"].get("user_input"),
        "memoSentences": [{k: m[k] for k in ("key", "text", "where", "cardId", "linkId")} for m in memo_sentences],
        "docCards": [{k: d[k] for k in ("cardId", "source", "company", "title", "sentence", "titleOnly", "tags")}
                     for d in doc_cards],
        "links": [{"source": titles.get(link.get("source"), {}).get("title", "카드"),
                   "target": titles.get(link.get("target"), {}).get("title", "카드"),
                   "memo": link.get("memo")} for link in links],
        "tags": list(sources.tags),
        "companies": list(companies.names(sources.companies)),
    }
    keys = [m["key"] for m in memo_sentences]

    def check(out: ExtractOut) -> str | None:
        got = [m.key for m in out.memos]
        if sorted(got) != sorted(keys):
            return f"memos의 key는 입력의 모든 key가 한 번씩 나와야 합니다: {keys}"
        return None

    out = call_json(llm, "extract_claims", data, ExtractOut, check, "주장을 뽑지 못했습니다.")
    kinds = {m.key: m.kind for m in out.memos}
    memos = [{**{k: v for k, v in m.items() if v is not None}, "kind": kinds[m["key"]]} for m in memo_sentences]

    allowed_tags = {t["tag"] for t in sources.tags}
    by_id = {c.id: c for c in out.claims}
    claims: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for m in memo_sentences:  # 메모 주장이 먼저, 입력 순서대로
        c = by_id.get(m["key"])
        if c is None or kinds[m["key"]] != "의견":
            continue
        author = f" · 사용자 {m['author']}" if m.get("author") is not None else ""
        claims[c.id] = _claim(c, allowed_tags, companies.names(sources.companies), f"사용자 주장{author}", "사용자 주장",
                              m.get("cardId"), m.get("linkId"), origin_card=None)
        order.append(c.id)
    for d in doc_cards:
        cid = f"doc:{d['cardId']}"
        c = by_id.get(cid)
        if c is None or (d["titleOnly"] and d["source"] != "뉴스"):
            continue
        claims[cid] = _claim(c, allowed_tags, companies.names(sources.companies),
                             f"{d['source']}{' 제목' if d['titleOnly'] else ''} · {d['title']}", d["source"],
                             d["cardId"], None, origin_card=d["cardId"], company=d["company"])
        claims[cid]["originVersionId"] = d["versionId"]
        order.append(cid)

    dropped = len(out.claims) - len(order)
    warnings = [f"뽑을 수 없는 곳에서 나온 주장 {dropped}개를 뺐습니다."] if dropped > 0 else []
    return {"memos": memos, "claims": claims, "order": order, "pending": list(order), "warnings": warnings}


def _claim(c: ClaimOut, allowed_tags: set[str], companies: tuple[str, ...], frm: str, source: str,
           card_id: str | None, link_id: str | None, origin_card: str | None, company: str | None = None) -> dict[str, Any]:
    company = company if origin_card else (c.company if c.company in companies else None)
    return {
        "id": c.id, "text": c.text.strip(), "from": frm, "source": source, "cardId": card_id, "linkId": link_id,
        "originCard": origin_card, "tags": [t for t in dict.fromkeys(c.tags) if t in allowed_tags],
        "company": company if company in companies else None,
        "candidates": [], "flags": {}, "queries": [], "retries": 0,
        "verdict": None, "need": None, "evidence": [], "nextQuery": None, "dropped": 0, "estimate": None,
    }
