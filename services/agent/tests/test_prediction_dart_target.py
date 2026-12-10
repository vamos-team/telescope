"""질문 생성의 #497 변경 시험: 공시 본문·주석 인용, 작업마다 정하는 대상 회사, 검토 분해추정의 숫자 허용."""

import copy
import json
from datetime import date

import pytest

from prediction import pipeline as P
from prediction.pipeline import COMPANY_TARGETS, DocChunk, Target, resolve_target
from test_prediction_pipeline import CLAIM_CITE, CTX, PAYLOAD, FakeLLM, FakeModel, _docs, _draft, _question, _run

DEFAULT = Target("000000", "기본", "00000", "99999999")
NOTE = "주석 12. AI 데이터센터 설비 취득액은 3,600억원이다."


def _with_note(ctx, allowed, claims):
    return [*_docs(ctx, allowed, claims),
            DocChunk(cite="[doc:42]", source_type="DART", published_date=date(2026, 3, 10), text=NOTE),
            # 기준 시점 뒤, 허용 문서 밖 공시 조각은 인용할 수 없다
            DocChunk(cite="[doc:41]", source_type="DART", published_date=date(2026, 4, 30), text="기준 시점 뒤 주석 999억원"),
            DocChunk(cite="[doc:7]", source_type="DART", published_date=date(2026, 3, 10), text="허용 밖 주석 777억원")]


def _citable(llm) -> dict[str, str]:
    return {c["cite"]: c["label"] for c in json.loads(llm.calls[0][1]["content"])["citable"]}


# ---------- 공시 본문 · 주석 ----------

def test_disclosure_chunk_is_citable_but_not_model_input():
    model = FakeModel()
    q = _question(cite=["[doc:42]"], why="AI 데이터센터 설비 취득액 3,600억원")
    llm = FakeLLM(_draft(q))
    result = _run(llm, model, docs=_with_note)

    assert NOTE not in [c.text for c in model.seen.input_2_chunks]  # 모델에는 넣지 않는다
    citable = _citable(llm)
    assert citable["[doc:42]"] == NOTE
    assert "999" not in citable.get("[doc:41]", "") and "[doc:7]" not in citable
    # 공시 주석을 인용한 질문이 남고, 그 숫자가 숫자 확인을 통과한다
    assert result["questions"][0]["cite"] == ["[doc:42]"]
    assert result["questions"][0]["why"] == "AI 데이터센터 설비 취득액 3,600억원"


def test_only_disclosure_text_is_not_enough_model_input():
    """공시 본문만 있으면 모델 입력 글이 없다. 다른 자료로 채우지 않고 실패한다."""
    payload = copy.deepcopy(PAYLOAD)
    payload["review"]["claims"][0]["evidence"] = [e for e in payload["review"]["claims"][0]["evidence"]
                                                 if e["source"] != "IR"]
    with pytest.raises(P.PipelineError, match="IR·뉴스 문장이 없어"):
        _run(FakeLLM(), payload=payload, docs=lambda c, a, cl: [DocChunk(cite="[doc:41]", source_type="DART",
                                                                          published_date=date(2026, 3, 1), text=NOTE)])


# ---------- 대상 회사 ----------

def _payload(claims=(), docs=()):
    return {"review": {"claims": [{"company": c} for c in claims]},
            "allowed_documents": [{"company": d} for d in docs]}


@pytest.mark.parametrize(("claims", "docs", "expected"), [
    (["KT", "KT", "SKT"], ["SKT"], "KT"),          # 주장 회사 최빈값이 먼저
    ([None], ["LGU+", "LG유플러스", "SKT"], "LGU+"),  # 주장에 회사가 없으면 허용 문서 회사
    (["SKT", "KT"], [], "SKT"),                     # 같은 수면 먼저 나온 회사
    (["SKB"], [], "SKB"),                            # SKB는 모회사 SKT로 예측
    (["모르는 회사"], [], None),
    ([], [], None),
])
def test_target_follows_review_then_documents_then_default(claims, docs, expected):
    got = resolve_target(_payload(claims, docs), DEFAULT)
    assert got == (COMPANY_TARGETS[expected] if expected else DEFAULT)


def test_skb_maps_to_listed_parent():
    assert COMPANY_TARGETS["SKB"].stock_code == COMPANY_TARGETS["SKT"].stock_code == "017670"
    assert COMPANY_TARGETS["KT"].corp_code == "00190321" and COMPANY_TARGETS["LGU+"].corp_code == "00231363"


def test_register_builds_sources_for_each_jobs_target(monkeypatch):
    from job_shell.jobs.models import JobType
    from job_shell.jobs.registry import PipelineRegistry

    import prediction.register as R

    seen = []
    monkeypatch.setattr(R, "RetrievalClient", type("C", (), {"from_env": staticmethod(lambda: "client")}))
    monkeypatch.setattr(R, "openai_llm_from_env", lambda: "llm")
    monkeypatch.setattr(R, "ModelServerClient", type("M", (), {"from_env": staticmethod(lambda: "model")}))
    monkeypatch.setattr(R, "load_predictor", lambda m: ("fake", None))
    monkeypatch.setattr(R, "register_analysis", lambda registry, embedder=None: None)
    monkeypatch.setattr(R, "register_card_plan", lambda registry, embedder=None: None)
    monkeypatch.setattr(R, "register_summary", lambda registry: None)
    monkeypatch.setattr(R, "register_analyst", lambda registry, model, builders=None: None)
    monkeypatch.setattr(R, "register_report", lambda registry, client, model: None)
    monkeypatch.setattr(R, "make_fin_source", lambda client, target: seen.append(("fin", target.corp_code)))
    monkeypatch.setattr(R, "make_doc_source", lambda client, emb, target: seen.append(("doc", target.corp_code)))
    monkeypatch.setattr(R, "run_prediction", lambda ctx, payload, **kw: {"target": kw["target"].stock_name})
    registry = PipelineRegistry()
    R.register(registry)
    out = registry.get(JobType.PREDICTION)(CTX, _payload(["KT"]))
    assert out == {"target": "KT"}
    assert seen == [("fin", "00190321"), ("doc", "00190321")]


# ---------- 검토 분해추정 ----------

def _estimate_payload(operand_date="2026-03-18", cite=CLAIM_CITE):
    payload = copy.deepcopy(PAYLOAD)
    payload["review"]["claims"][0]["estimate"] = {
        "text": "SKT AI DC 연간 감가상각비 추정 362.1십억원(가정 1개 포함)", "value": 362.1, "unit": "십억원",
        "operands": [{"name": "q", "cite": cite, "label": "감가상각비", "value": 590.7, "unit": "십억원",
                      "publishedDate": operand_date}],
        "assumptions": [{"name": "share", "value": 10, "unit": "%", "reason": "가정"}]}
    return payload


def test_review_estimate_number_is_allowed_and_marked():
    q = _question(why="검토 추정 362.1십억원이 사실이면 부담이 크다")
    llm = FakeLLM(_draft(q))
    result = _run(llm, payload=_estimate_payload())
    assert f"{P.ESTIMATE_MARK} SKT AI DC 연간 감가상각비 추정 362.1십억원" in _citable(llm)[CLAIM_CITE]
    assert result["questions"][0]["why"] == q["why"]


@pytest.mark.parametrize("kw", [{"operand_date": "2026-04-30"}, {"cite": "[doc:7]"}], ids=["after-as-of", "outside"])
def test_estimate_with_unchecked_operand_is_not_citable(kw):
    q = _question(why="검토 추정 362.1십억원")
    result = _run(FakeLLM(_draft(q)), payload=_estimate_payload(**kw))
    assert result["questions"][0]["why"] == ""  # 숫자 확인에 걸려 비운다
