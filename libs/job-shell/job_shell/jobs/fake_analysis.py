"""가짜 모드의 검토(ANALYSIS)·질문 생성(PREDICTION) 결과(#218, #219).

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
