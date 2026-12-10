import math

from prediction import eval as E
from prediction.questions import QuestionDraft

CASES = E.load_inputs()


def test_golden_inputs_are_complete_and_consistent():
    assert len(CASES) == 3 and len({c["id"] for c in CASES}) == 3
    for c in CASES:
        ctx = c["context"]
        cites = {x["cite"] for x in ctx["citable"]}
        assert len(cites) == len(ctx["citable"]) >= 4
        assert all(e["cite"] in cites for claim in ctx["claims"] for e in claim["evidence"])
        assert all(a["cite"] in cites for a in ctx["assumptions"])
        assert all(f["cite"] in cites for f in ctx["signals"]["focusEvidence"])


def _draft(cite, number="1,073.2십억원"):
    q = {"topic": "영업이익", "tags": ["opi"], "q": f"영업이익 {number}은 지속되나요?", "why": "수익성", "level": "높음", "cite": [cite]}
    sec = {"heading": "수익성", "body": f"영업이익 {number}.", "cite": [cite]}
    return QuestionDraft.model_validate({"report": {"title": "수익성 점검", "summary": "요지", "sections": [sec, sec]}, "questions": [q, q, q]})


def test_first_draft_rates_flag_unknown_cite_and_invented_number():
    citable = {"[a]": "SKT 영업이익 2025년 1,073.2십억원"}
    assert E.first_draft_rates(_draft("[a]"), citable) == (1.0, 1.0)
    cite_ok, _ = E.first_draft_rates(_draft("[zz]"), citable)
    assert cite_ok == 0.0
    _, number_ok = E.first_draft_rates(_draft("[a]", "9,999.9십억원"), citable)
    assert number_ok < 1.0


def test_summarize_and_verdict_separate_signal_from_noise():
    def runs(vals):
        return [E.Run(survived=v, cite_ok=1.0, number_ok=1.0, tokens_in=100, tokens_out=100) for v in vals]
    before = E.summarize([runs([4, 4, 4, 4]), runs([4, 4, 4, 4])])
    same = E.summarize([runs([4, 4, 4, 5]), runs([4, 4, 4, 4])])
    worse = E.summarize([runs([2, 2, 2, 2]), runs([2, 2, 2, 2])])
    assert math.isclose(before["survived"]["mean"], 4.0) and before["survived"]["noise"] == 0
    assert E.verdict(before, same, 4)["survived"] == "잡음 범위"
    assert E.verdict(before, worse, 4)["survived"] == "줄었다"
    assert "| survived |" in E.table(before, worse, 4)


def test_blind_judge_maps_position_back_to_before_after():
    before, after = [{"q": "전"}], [{"q": "후"}]
    for seed in range(6):
        def llm(messages, schema):
            a = __import__("json").loads(messages[1]["content"])["A"][0]
            return {"winner": "A" if a == "후" else "B", "reason": ""}
        assert E.blind_judge(before, after, llm, seed) == "after"
    assert E.blind_judge(before, after, lambda m, s: {"winner": "tie", "reason": ""}) == "tie"
