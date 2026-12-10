"""보고서 묶음 규칙(docs/ai/agent-report.md 4.1·4.2).

카드는 점, 연결(`links[].source/target`)과 비교·차트 카드의 원본(`sources`)은 선이다. 방향은 보지 않는다.
메모가 한 장 이상이고 근거 카드도 한 장 이상인 덩어리만 묶음이 된다. research(`ReportBundles`)와 화면이 같은 규칙으로 계산한다.
에이전트는 research가 다시 계산해 보낸 묶음을 그대로 쓴다(`bundle_of`). `bundles_of`는 같은 규칙을 맞춰 보는 데 쓴다.
"""

from dataclasses import dataclass
from typing import Any

EVIDENCE_KINDS = ("table", "compare", "chart", "doc", "dash")
AI_KINDS = ("summary", "analyst_view")
NAME_MAX = 40
UNNAMED = "제목 없는 묶음"


@dataclass(frozen=True)
class Bundle:
    """묶음 하나. 목록은 모두 스냅샷 카드 차례다."""

    card_ids: list[str]
    memo_ids: list[str]
    evidence_ids: list[str]
    ai_ids: list[str]
    name: str


def bundle_name(memo_text: str | None) -> str:
    """메모의 비어 있지 않은 첫 줄을 다듬어 40자에서 자르고 "…"를 붙인다. 없으면 "제목 없는 묶음"."""
    line = next((ln.strip() for ln in (memo_text or "").splitlines() if ln.strip()), "")
    if not line:
        return UNNAMED
    return line if len(line) <= NAME_MAX else line[:NAME_MAX] + "…"


def bundle_of(canvas: dict[str, Any], card_ids: list[str], name: str) -> Bundle:
    """요청 묶음을 종류별로 나눈다. 다시 계산하지 않는다(research가 이미 대조했다). 차례는 스냅샷 카드 차례다."""
    wanted = set(card_ids)
    ordered = [c for c in canvas.get("cards") or [] if isinstance(c, dict) and c.get("id") in wanted]
    ids = [str(c["id"]) for c in ordered]
    return Bundle(
        card_ids=ids,
        memo_ids=[str(c["id"]) for c in ordered if c.get("kind") == "memo"],
        evidence_ids=[str(c["id"]) for c in ordered if c.get("kind") in EVIDENCE_KINDS],
        ai_ids=[str(c["id"]) for c in ordered if c.get("kind") in AI_KINDS],
        name=name,
    )


def bundles_of(cards: list[dict[str, Any]], links: list[dict[str, Any]]) -> list[Bundle]:
    """스냅샷 카드와 연결로 묶음 목록을 만든다. 첫 메모의 카드 차례 순이다. 스냅샷에 없는 카드를 가리키는 선은 무시한다."""
    by_id: dict[str, dict[str, Any]] = {}
    for c in cards:
        if isinstance(c, dict) and c.get("id") and str(c["id"]) not in by_id:
            by_id[str(c["id"])] = c
    parent = {cid: cid for cid in by_id}

    def root(cid: str) -> str:
        while parent[cid] != cid:
            parent[cid] = parent[parent[cid]]
            cid = parent[cid]
        return cid

    def join(a: Any, b: Any) -> None:
        a, b = str(a or ""), str(b or "")
        if a in parent and b in parent:
            ra, rb = root(a), root(b)
            if ra != rb:
                parent[rb] = ra

    for ln in links:
        if isinstance(ln, dict):
            join(ln.get("source"), ln.get("target"))
    for cid, c in by_id.items():
        if c.get("kind") in ("compare", "chart"):
            for source in c.get("sources") or []:
                if isinstance(source, str):
                    join(cid, source)

    groups: dict[str, list[str]] = {}
    for cid in by_id:
        groups.setdefault(root(cid), []).append(cid)
    bundles: list[Bundle] = []
    for cid, c in by_id.items():
        if c.get("kind") != "memo":
            continue
        group = groups.pop(root(cid), None)
        if group is None:
            continue
        canvas = {"cards": [by_id[g] for g in group]}
        split = bundle_of(canvas, group, bundle_name(c.get("text")))
        if split.evidence_ids:
            bundles.append(split)
    return bundles
