"""가짜 모드의 검토(ANALYSIS)·질문 생성(PREDICTION)·카드 구성(CARD_PLAN)·예측 평가(EVALUATION)·정리(SUMMARY)·애널리스트 Agent
(ANALYST_VIEW·ANALYST_INSIGHT) 결과(#218, #219, #527, #289, #630, #657, #669).

실제 파이프라인이 붙기 전에 research의 시작 → 결과 저장(근거 확인) → 조회와 화면(#220)을 이어 볼 수 있도록,
계약(ai-contract 2.14, docs/ai/api-spec.md 2.4·2.6) 모양의 결과를 받은 요청으로 만든다.
근거는 요청의 캔버스 표 카드와 허용 문서에서만 골라, research의 근거 확인(C6·C10·C9)을 통과한다.
글에는 가짜 결과임을 밝혀 실제 분석으로 오해하지 않게 한다.
"""

from typing import Any

from job_shell.jobs.pipeline import JobContext

FAKE_NOTICE = "가짜 모드 결과입니다. 실제 ai 분석이 아닙니다."


def fake_analysis_result(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    """요청의 캔버스·허용 문서로 계약 모양의 검토 결과를 만든다. 근거 발행일은 기준 시점을 넘지 않는다."""
    cards = (payload.get("canvas") or {}).get("cards") or []
    documents = payload.get("allowed_documents") or []
    as_of = ctx.as_of_date.isoformat() if ctx.as_of_date else None

    table = next((c for c in cards if c.get("kind") == "table" and isinstance(c.get("tableId"), str)
                  and c["tableId"].strip() and c.get("rows") and c.get("cols")), None)
    evidence: list[dict[str, Any]] = []
    facts: list[dict[str, Any]] = []
    if table is not None and as_of is not None:
        cite = f"[{table['tableId']}#r{table['rows'][0]}c{table['cols'][0]}]"
        evidence.append({"cite": cite, "label": "캔버스 표 카드의 첫 셀", "source": "공시",
                         "publishedDate": as_of, "fit": "가짜 근거", "ok": True})
        facts.append({"text": "캔버스 표 카드의 첫 셀(가짜 사실)", "cite": cite, "publishedDate": as_of})
    if documents:
        doc = documents[0]
        evidence.append({"cite": f"[doc:{doc['document_version_id']}]", "label": "허용 문서", "source": "문서",
                         "publishedDate": doc["published_date"], "fit": "가짜 근거", "ok": True})

    skipped = [{"cardId": c.get("id"), "reason": "DASH_NOT_SUPPORTED"} for c in cards if c.get("kind") == "dash"]
    warnings = [FAKE_NOTICE]
    if payload.get("data_version") is None:
        warnings.append("재무 데이터 판이 없어 공시 표 카드를 펼치지 않았습니다.")

    return {
        "schemaVersion": 1,
        "review": {
            "overall": {"verdict": "보통", "text": FAKE_NOTICE},
            "memos": [],
            "claims": [{
                "id": "c1", "text": "가짜 주장", "from": "사용자 주장", "source": "사용자 주장",
                "tags": [], "verdict": "충분" if evidence else "부족", "evidence": evidence,
            }],
            "findings": ([{"cardId": table.get("id"), "level": "warn", "text": "가짜 지적입니다.", "ref": "c1"}]
                         if table is not None else []),
            "insights": [{"id": "moves", "title": "가짜 인사이트", "facts": facts, "ai": ""}],
            "note": f"## 가짜 검토\n\n{FAKE_NOTICE}",
        },
        "meta": {
            "skippedCards": skipped,
            "droppedCites": 0,
            "blankedTexts": [],
            "dataVersionId": (payload.get("data_version") or {}).get("id"),
            "warnings": warnings,
        },
    }


def fake_prediction_result(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    """요청의 고른 주장으로 계약 모양(ai-contract 2.14 PREDICTION, docs/ai/api-spec.md 2.5)의 질문 결과를 만든다(#219).
    질문 근거는 고른 주장의 근거에서만 고르고, 가정은 발행일이 있는 첫 근거로 만든다. 그래서 research의 근거 확인을 통과한다."""
    claims = ((payload.get("review") or {}).get("claims")) or []
    questions: list[dict[str, Any]] = []
    assumptions: list[dict[str, Any]] = []
    for claim in claims:
        cites = [e["cite"] for e in claim.get("evidence") or [] if isinstance(e, dict) and isinstance(e.get("cite"), str)]
        if not cites:
            continue
        questions.append({
            "topic": "가짜 주제", "tags": claim.get("tags") or [], "level": "높음" if not questions else "보통",
            "q": f"가짜 질문: {claim.get('text') or claim.get('id')}", "why": FAKE_NOTICE, "cite": cites,
        })
        if not assumptions:
            dated = next((e for e in claim.get("evidence") or []
                          if isinstance(e, dict) and isinstance(e.get("cite"), str) and e.get("publishedDate")), None)
            if dated is not None:
                assumptions.append({"tag": "fake", "name": "가짜 가정", "value": 0, "cite": dated["cite"],
                                    "period": "가짜", "publishedDate": dated["publishedDate"]})
    # 리포트 절도 질문과 같은 근거만 쓴다(research가 같은 규칙으로 거른다)
    report = {"title": "가짜 애널리스트 리포트", "summary": FAKE_NOTICE,
              "sections": [{"heading": "가짜 절", "body": q["q"], "cite": q["cite"]} for q in questions[:2]]}
    return {
        "schemaVersion": 1,
        "report": report,
        "questions": questions,
        "assumptions": assumptions,
        "meta": {"droppedCites": 0, "blankedTexts": [], "warnings": [FAKE_NOTICE],
                 "dataVersionId": (payload.get("data_version") or {}).get("id")},
    }


def fake_card_plan_result(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    """계약 모양(docs/backend/card-plan.md 7.2)의 카드 구성 배치안을 만든다(#527).

    가짜 모드는 실제 표를 찾지 못하므로, 캔버스에 이미 있는 첫 표 카드를 같은 표로 한 장 제안한다(활성 판이 있을 때만).
    접수일이 기준 시점 이하라 research의 범위 확인을 통과한다. 그런 표가 없으면 빈 배치안과 이유를 돌려준다(P10)."""
    cards = (payload.get("canvas") or {}).get("cards") or []
    table = next((c for c in cards if isinstance(c, dict) and c.get("kind") == "table"
                  and isinstance(c.get("tableId"), str) and c["tableId"].strip()
                  and c.get("rows") and c.get("cols")), None)
    if table is None or ctx.data_version is None:
        return {"cards": [], "links": [], "meta": {"warnings": [FAKE_NOTICE, "캔버스에 표 카드가 없어 제안할 표를 찾지 못했습니다."]}}
    return {
        "cards": [{"key": "p1", "kind": "table", "tableId": table["tableId"], "rows": list(table["rows"]),
                   "cols": list(table["cols"]), "reason": "캔버스에 있는 표와 같은 표(가짜 제안)"}],
        "links": [],
        "meta": {"warnings": [FAKE_NOTICE]},
    }


def fake_evaluation_result(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    """계약 모양(docs/ai/agent-evaluation.md 5장)의 평가 결과를 만든다(#289).

    가짜 모드는 리포트를 읽지 않으므로 리포트·쟁점·가정 대조 없이(`issueBasis: null`) 질문마다 빗나감 판정만 둔다.
    그래서 research의 근거 확인(리포트 기간, 셀 접수일)을 그대로 통과한다."""
    window = payload.get("window") or {}
    questions = (payload.get("prediction") or {}).get("questions") or []
    matches = [{"questionId": q["id"], "question": q.get("q") or "", "issueId": None, "verdict": "off",
                "reason": FAKE_NOTICE}
               for q in questions if isinstance(q, dict) and isinstance(q.get("id"), str)]
    return {
        "schemaVersion": 1,
        "target": {"quarter": window.get("quarter"), "label": window.get("quarter"), "from": window.get("start"),
                   "to": window.get("end"), "asOfDate": ctx.as_of_date.isoformat() if ctx.as_of_date else None},
        "issueBasis": None,
        "summary": FAKE_NOTICE,
        "reports": [],
        "issues": [],
        "matches": matches,
        "missed": [],
        "checks": [],
        "precision": None,
        "recall": None,
        "meta": {"warnings": [FAKE_NOTICE], "blankedTexts": [], "droppedIds": 0, "reportsRead": 0, "pdfRead": 0,
                 "dataVersionId": (payload.get("data_version") or {}).get("id")},
    }


def fake_summary_result(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    """고른 카드로 계약 v3(요약 Agent AI 인사이트 #660, #718) 모양의 정리 결과를 만든다. 인사이트는 늘 빈 목록이다.

    본문은 고른 표 카드마다 첫 셀 하나를 근거로 단 문장이다(고른 카드 밖 근거 없음, 발행일은 기준 시점이라 research의 cite
    재확인을 통과한다). 주장 목록은 없고 지시도 읽지 않는다. 뉴스·정리·애널리스트 Agent 카드는 건너뛴다."""
    selected = payload.get("selected_card_ids") or []
    cards = {c.get("id"): c for c in (payload.get("canvas") or {}).get("cards") or [] if isinstance(c, dict)}
    as_of = ctx.as_of_date.isoformat() if ctx.as_of_date else None
    sentences: list[str] = []
    cites: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for card_id in selected:
        card = cards.get(card_id) or {}
        kind = card.get("kind")
        if kind == "summary":
            skipped.append({"cardId": card_id, "reason": "SUMMARY_NOT_SUPPORTED"})
        elif kind == "analyst_view":
            skipped.append({"cardId": card_id, "reason": "ANALYST_VIEW_NOT_SUPPORTED"})
        elif kind == "doc" and str(card.get("docId") or "").startswith("news:"):
            skipped.append({"cardId": card_id, "reason": "NEWS_NOT_SUPPORTED"})
        elif (kind == "table" and as_of is not None and isinstance(card.get("tableId"), str)
              and card["tableId"].strip() and card.get("rows") and card.get("cols")):
            cite = f"[{card['tableId']}#r{card['rows'][0]}c{card['cols'][0]}]"
            sentences.append(f"고른 표 카드 {len(sentences) + 1}의 첫 셀(가짜 요약) {cite}.")
            cites.append({"cite": cite, "cardId": card_id, "label": "고른 표 카드의 첫 셀", "source": "공시",
                          "publishedDate": as_of})
    body = " ".join(sentences) or FAKE_NOTICE
    return {
        "schemaVersion": 3,
        "summary": {
            "title": "가짜 요약",
            "body": body,
            "cites": cites,
            "charts": [],
            "insights": [],
            "companies": [],
            "tags": [],
        },
        "meta": {
            "usedCardIds": [c["cardId"] for c in cites],
            "expandedSourceCardIds": [],
            "skippedCards": skipped,
            "droppedCites": 0,
            "blankedSentences": 0,
            "blankedInsights": 0,
            "opinionLines": 0,
            "droppedCharts": 0,
            "dataVersionId": ctx.data_version.id if ctx.data_version else None,
            "promptHash": "fake",
            "warnings": [FAKE_NOTICE],
        },
    }


def fake_analyst_view_result(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    """고른 카드로 계약 모양(docs/backend/ai-contract.md 2.19)의 애널리스트 Agent 결과를 만든다(#657).

    투자의견·목표가 방향은 중립(`HOLD`·`KEEP`, 확률 균등), 현재 주가는 없다. 요약은 고른 카드 중 허용 문서에 있는 첫
    문서 카드(뉴스 제외)를 근거로 단 한 문장이다. 그 문서의 발행일이 기준 시점 이하라 research의 cite 재확인을 통과한다.
    그런 카드가 없으면 근거 없이 가짜 안내만 쓴다."""
    selected = payload.get("selected_card_ids") or []
    cards = {c.get("id"): c for c in (payload.get("canvas") or {}).get("cards") or [] if isinstance(c, dict)}
    documents = {str(d.get("document_id")): d for d in payload.get("allowed_documents") or []}
    cites: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for card_id in selected:
        card = cards.get(card_id) or {}
        kind = card.get("kind")
        doc_id = str(card.get("docId") or "")
        if kind == "analyst_view":
            skipped.append({"cardId": card_id, "reason": "ANALYST_VIEW_NOT_SUPPORTED"})
        elif kind == "doc" and not doc_id.startswith("news:") and doc_id in documents and not cites:
            doc = documents[doc_id]
            cites.append({"cite": f"[doc:{doc['document_version_id']}]", "cardId": card_id,
                          "publishedDate": doc["published_date"]})
    body = f"고른 문서 카드를 근거로 쓴 가짜 요약입니다. {FAKE_NOTICE} {cites[0]['cite']}" if cites else FAKE_NOTICE
    return {
        "schemaVersion": 1,
        "company": payload.get("company"),
        "opinion": {"label": "HOLD", "probs": {"BUY": 1 / 3, "HOLD": 1 / 3, "SELL": 1 / 3}},
        "targetDirection": {"label": "KEEP", "probs": {"UP": 1 / 3, "KEEP": 1 / 3, "DOWN": 1 / 3}},
        "currentPrice": None,
        "agenda": [],
        "evidenceTypes": [],
        "summary": {"title": "가짜 애널리스트 Agent 결과", "body": body, "cites": cites},
        "evidenceCardIds": [c["cardId"] for c in cites],
        "meta": {
            "model": {"name": "fake", "revision": None},
            "missingInputs": ["주가"],
            "warnings": [FAKE_NOTICE],
            "skippedCards": skipped,
            "usedCardIds": [c["cardId"] for c in cites],
        },
    }


def fake_analyst_insight_result(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    """둘러보기 연간 애널리스트 Agent의 계약 모양(docs/backend/ai-contract.md 2.20) 가짜 결과(#669).

    투자의견·목표가 방향은 중립(확률 균등), 현재 주가는 없다. 요약은 첫 허용 문서를 근거로 단 한 문장이고, 근거 표 셀은 없다.
    그 문서의 발행일이 기준 시점 이하라 research의 cite 재확인을 통과한다."""
    documents = payload.get("allowed_documents") or []
    cites = []
    if documents:
        doc = documents[0]
        cites.append({"cite": f"[doc:{doc['document_version_id']}]", "publishedDate": doc["published_date"]})
    body = f"허용 문서를 근거로 쓴 가짜 요약입니다. {FAKE_NOTICE} {cites[0]['cite']}" if cites else FAKE_NOTICE
    return {
        "schemaVersion": 1,
        "company": payload.get("company"),
        "year": payload.get("year"),
        "opinion": {"label": "HOLD", "probs": {"BUY": 1 / 3, "HOLD": 1 / 3, "SELL": 1 / 3}},
        "targetDirection": {"label": "KEEP", "probs": {"UP": 1 / 3, "KEEP": 1 / 3, "DOWN": 1 / 3}},
        "currentPrice": None,
        "agenda": [],
        "evidenceTypes": [],
        "summary": {"title": "가짜 애널리스트 Agent 결과", "body": body, "cites": cites},
        "evidenceTables": [],
        "meta": {"model": {"name": "fake", "revision": None}, "missingInputs": ["주가"], "warnings": [FAKE_NOTICE]},
    }


REPORT_UNNAMED = "제목 없는 묶음"


def fake_report_result(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    """보고서 생성(#830) 가짜 결과(ai-contract 2.21 가짜 모드). 첫 메모의 첫 줄을 제목으로 한 글 블록 하나만 담는다.

    참고 의견은 싣지 않고(회사를 정하지 않음), 묶음 카드는 모두 바탕 묶음(`basis`)에만 둔다. 가짜임을 `meta.warnings`에 밝힌다."""
    bundle_ids = [str(c) for c in payload.get("bundle_card_ids") or []]
    cards = {c.get("id"): c for c in (payload.get("canvas") or {}).get("cards") or [] if isinstance(c, dict)}
    memo_ids = [cid for cid in bundle_ids if (cards.get(cid) or {}).get("kind") == "memo"]
    first_line = next((ln.strip() for ln in str((cards.get(memo_ids[0]) or {}).get("text") or "").splitlines() if ln.strip()),
                      "") if memo_ids else ""
    name = payload.get("bundle_name") or REPORT_UNNAMED
    canvas = payload.get("canvas") or {}
    return {
        "schemaVersion": 1,
        "report": {
            "title": first_line or name,
            "lead": FAKE_NOTICE,
            "bundle": {"name": name, "cardIds": bundle_ids, "memoCardIds": memo_ids},
            "quarter": canvas.get("quarter"),
            "asOfDate": ctx.as_of_date.isoformat() if ctx.as_of_date else None,
            "sections": [{"heading": "가짜 보고서", "blocks": [{"id": "b1", "type": "text", "text": FAKE_NOTICE}]}],
            "notes": [],
            "opinions": [],
            "opinionsSkippedReason": FAKE_NOTICE,
            "aiCards": [],
            "appendix": [],
            "basis": [{"cardId": cid, "kind": (cards.get(cid) or {}).get("kind"), "label": cid, "usedInBody": False}
                      for cid in bundle_ids],
        },
        "meta": {"warnings": [FAKE_NOTICE], "resubmits": 0, "toolCalls": 0, "forced": False},
    }
