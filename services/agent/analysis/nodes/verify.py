"""⑦ verify: 결과 확인과 계약 모양 만들기(설계 문서 6장 ⑦, api-spec 2.4·2.6). LLM을 거치지 않는다.

글 속 숫자 검사는 질문 예측과 같은 코드(prediction.pipeline.numbers·unsupported)를 쓴다(설계 문서 7.3).
분해추정(#497)의 결과·피연산자·가정 숫자는 코드가 계산하거나 근거에서 확인한 값이라 글에 쓸 수 있다.
주장마다 `basis`로 근거 종류를 밝힌다: `fact`(직접 근거로 판정), `estimate`(직접 근거 없이 분해추정만), `none`.
"""

import re
from typing import Any

from prediction.pipeline import numbers, unsupported

from analysis.common import evidence_label, overall_verdict, resolve_line
from analysis.nodes.judge import recheck
from analysis.nodes.search import near_cards
from analysis.nodes.write import insights_of
from analysis.state import AnalysisState

SCHEMA_VERSION = 1
CITE_RE = re.compile(r"\[[^\[\]\s]+\]")
# numbers()는 '개'를 아는 단위로 보지 않아 '1개입니다'의 단위를 '개입니다'로 읽는다. 개수 단위 뒤를 띄워 '개'로 읽게 한다
COUNT_UNIT_RE = re.compile(r"(\d)\s*(개|건|명)(?=[가-힣])")


def _for_check(text: str) -> str:
    """숫자 검사용 글: cite 안의 숫자(접수번호, 행·열)는 글의 숫자가 아니므로 뺀다."""
    return COUNT_UNIT_RE.sub(r"\1\2 ", CITE_RE.sub(" ", text))


def _counts_text(verdicts: list[str]) -> str:
    """총평이 쓸 수 있는 개수. 코드가 센 값만 숫자 검사를 통과한다."""
    return (f"주장 {len(verdicts)}개, 충분 {verdicts.count('충분')}개, 보통 {verdicts.count('보통')}개, "
            f"부족 {verdicts.count('부족')}개")


def checked_estimate(est: dict[str, Any] | None, claim_lines: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    """피연산자 cite가 모두 이 주장의 근거 줄에 남아 있을 때만 추정을 낸다. 발행일은 근거 줄의 값을 다시 붙인다."""
    if not est or not est.get("operands"):
        return None
    if any(o["cite"] not in claim_lines for o in est["operands"]):
        return None
    return {**est, "operands": [{**o, "publishedDate": claim_lines[o["cite"]]["publishedDate"]} for o in est["operands"]]}


def basis_of(verdict: str, est: dict[str, Any] | None) -> str:
    if verdict != "부족":
        return "fact"
    return "estimate" if est else "none"


def estimate_texts(est: dict[str, Any]) -> list[str]:
    """추정에서 글에 쓸 수 있는 숫자의 출처: 결과 문장, 피연산자 값, 가정 값."""
    return [est["text"],
            *(f"{o['label']} {o['value']}{o['unit'] or ''}" for o in est["operands"]),
            *(f"{a['value']}{a['unit'] or ''}" for a in est["assumptions"])]


def verify(state: AnalysisState) -> dict[str, Any]:
    lines = state.get("lines") or {}
    cards = state.get("cards") or {}
    texts = state.get("texts") or {}
    links = (state["payload"].get("canvas") or {}).get("links") or []

    claims_out: list[dict[str, Any]] = []
    dropped = 0
    for cid in state.get("order") or []:
        c = state["claims"][cid]
        near = near_cards(c, links)
        candidates = set(c["candidates"])
        claim_lines = {cite: resolve_line(lines[cite], card_id=c.get("cardId"), near=near, lines=lines)
                       for cite in candidates if cite in lines}
        kept = [e for e in c["evidence"] if e["cite"] in claim_lines]
        dropped += c["dropped"] + len(c["evidence"]) - len(kept)
        verdict = recheck(c["verdict"] or "부족", kept, claim_lines)
        evidence = [{"cite": e["cite"], "label": evidence_label(claim_lines[e["cite"]]),
                     "source": claim_lines[e["cite"]]["source"],
                     "publishedDate": claim_lines[e["cite"]]["publishedDate"], "fit": e["fit"], "ok": e["ok"]}
                    for e in kept]
        est = checked_estimate(c.get("estimate"), claim_lines) if verdict == "부족" else None
        out = {"id": c["id"], "text": c["text"], "from": c["from"], "source": c["source"], "tags": c["tags"],
               "verdict": verdict, "evidence": evidence, "basis": basis_of(verdict, est)}
        if est:
            out["estimate"] = est
        if c.get("cardId"):
            out["cardId"] = c["cardId"]
        if c.get("company"):
            out["company"] = c["company"]
        if verdict != "충분" and c.get("need"):
            out["need"] = c["need"]
        claims_out.append(out)

    facts = [f for f in state.get("facts") or [] if f.get("cite") and f.get("publishedDate")]
    verdicts = [c["verdict"] for c in claims_out]
    allowed = set().union(
        *(numbers(t) for t in [
            _counts_text(verdicts),
            *(f["text"] for f in facts),
            *(e["label"] for c in claims_out for e in c["evidence"]),
            *(c["text"] for c in claims_out),
            *(c.get("need") or "" for c in claims_out),
            *(t for c in claims_out if c.get("estimate") for t in estimate_texts(c["estimate"])),
        ])
    )
    blanked: list[str] = []

    def checked(path: str, text: str) -> str:
        if text and unsupported(_for_check(text), allowed):
            blanked.append(path)
            return ""
        return text

    overall = texts.get("overall") or {"text": ""}
    overall_text = checked("review.overall.text", overall.get("text") or "")
    note = checked("review.note", texts.get("note") or "")
    ai_texts = texts.get("insights") or {}
    insights = [{**i, "ai": checked(f"review.insights[{n}].ai", ai_texts.get(i["id"], ""))}
                for n, i in enumerate(insights_of(facts))]

    claim_ids = {c["id"] for c in claims_out}
    findings: list[dict[str, Any]] = []
    for f in [*(state.get("code_findings") or []),
              *({**f, "ref": f.get("ref") if f.get("ref") in claim_ids else None} for f in texts.get("findings") or []),
              *({"cardId": c["cardId"], "level": "bad", "text": "근거 부족", "ref": c["id"]}
                for c in claims_out if c["verdict"] == "부족" and c.get("cardId"))]:
        if f["cardId"] not in cards:
            continue
        item = {k: f[k] for k in ("cardId", "level", "text")}
        if f.get("ref"):
            item["ref"] = f["ref"]
        if item not in findings:
            findings.append(item)

    return {"result": {
        "schemaVersion": SCHEMA_VERSION,
        "review": {
            "overall": {"verdict": overall_verdict(verdicts), "text": overall_text},
            "memos": state.get("memos") or [],
            "claims": claims_out,
            "findings": findings,
            "insights": insights,
            "note": note,
        },
        "meta": {
            "skippedCards": state.get("skipped") or [],
            "droppedCites": dropped,
            "blankedTexts": blanked,
            "dataVersionId": (state["payload"].get("data_version") or {}).get("id"),
            "warnings": list(dict.fromkeys(state.get("warnings") or [])),  # 판정마다 같은 경고가 올 수 있다
        },
    }}
