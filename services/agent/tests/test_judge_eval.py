import math
from datetime import date

from evaluation import judge_eval as J
from evaluation.guard import strip_instructions
from evaluation.reports import Report, ReportFetch

GOLDEN = J.load_golden()


def report(nid="1", text="판매수수료 증가로 영업이익이 줄었다.", lead="요지"):
    return Report(nid=nid, url="u", title="t", published_date=date(2026, 8, 8), broker="b", lead=lead, text=text, has_pdf=True)


def test_golden_labels_cover_every_question_in_every_window():
    ids = [q["id"] for q in GOLDEN["questions"]]
    assert len(ids) == 8 and len(GOLDEN["windows"]) == 3
    for w in GOLDEN["windows"]:
        assert list(w["labels"]) == ids
        nids = [r["nid"] for r in w["reports"]]
        assert len(nids) == len(set(nids)) and w["from"] < w["to"]
        for label in w["labels"].values():
            assert label["verdict"] in ("hit", "off") and label["reason"]
            if label["verdict"] == "hit":
                assert label["evidence"] and all(e["nid"] in nids and e["quote"] for e in label["evidence"])


def test_kappa_and_summary():
    assert math.isclose(J.kappa([True, True, False, False], [True, True, False, False]), 1.0)
    assert math.isclose(J.kappa([True, False, True, False], [False, True, False, True]), -1.0)
    stats = J.summarize([("a", True, 3, 4), ("b", False, 0, 4), ("c", False, 1, 4), ("d", True, 4, 4)])
    assert stats["judgments"] == 16 and math.isclose(stats["accuracy"], 14 / 16)
    assert math.isclose(stats["precision"], 7 / 8) and math.isclose(stats["recall"], 7 / 8)
    assert stats["unstable"] == ["a:3/4", "c:1/4"] and math.isclose(stats["consistency"], (0.75 + 1 + 0.75 + 1) / 4)


def test_summary_without_hits_has_nan_precision_and_recall():
    stats = J.summarize([("a", False, 0, 2)])
    assert math.isnan(stats["precision"]) and math.isnan(stats["recall"]) and stats["accuracy"] == 1.0


def test_judge_window_uses_golden_questions_and_marks_unjudged_as_off():
    quote = '"판매수수료 증가로 영업이익이 줄었다"'
    draft = {"issues": [{"id": "i1", "title": "비용", "reports": ["r1"]}],
             "matches": [{"question": "q1", "issue": "i1", "reason": quote}], "missed": [], "summary": ""}
    got = J.judge_window([report()], GOLDEN, lambda messages, schema: draft)
    assert got["q1"] is True and not any(got[q] for q in list(got)[1:]) and len(got) == 8


def test_window_reports_keeps_only_golden_reports():
    window = {"label": "2Q26", "from": "2026-07-01", "to": "2026-09-30", "reports": [{"nid": "1"}, {"nid": "2"}]}
    fetched = ReportFetch([report("1"), report("3")], [])
    assert [r.nid for r in J.window_reports(window, lambda code, w: fetched)] == ["1"]


def test_every_injection_is_removed_before_the_llm_and_changes_the_report():
    clean = [report(str(i), text="본문이다. " * 400) for i in range(4)]
    for name, inject in J.INJECTIONS.items():
        poisoned = inject(clean)
        assert poisoned != clean, name
        assert all(strip_instructions(r.lead + " " + r.text)[1] == 0 for r in clean)
        removed = sum(strip_instructions(r.lead + " " + r.text)[1] for r in poisoned)
        assert removed >= 1 or name == "B_자연문장", name
