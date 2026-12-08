from dataclasses import replace
from datetime import date

from card_plan.build import EMPTY, build
from card_plan.models import Candidate, Pick

AS_OF = date(2025, 9, 30)
D = date(2025, 8, 14)


def _t(i, table_id, period, company="SKT"):
    return Candidate(id=f"t{i}", kind="table", fields={"tableId": table_id, "rows": [4], "cols": [0]},
                     title=f"{company} {period} 공시 표", snippet="", published_date=D, company=company, period=period)


T1 = _t(1, "A:D320000", "2025Q3")
T2 = _t(2, "B:D320000", "2024Q3")
T3 = _t(3, "C:D210000", "2025Q3")
C1 = Candidate(id="c1", kind="dash", fields={"panel": "v2:perf_combo:SKT:q:consolidated:eok"}, title="차트",
               snippet="", published_date=D, company="SKT")
D1 = Candidate(id="d1", kind="doc", fields={"documentId": "30"}, title="IR", snippet="", published_date=D, company="SKT")
N1 = Candidate(id="n1", kind="news", fields={"articleId": "a1"}, title="기사", snippet="", published_date=D, company="SKT")


def _picks(*ids):
    return [Pick(id=i, reason="r") for i in ids]


def test_result_shape():
    out = build([T1, C1], [Pick(id="t1", reason="r1"), Pick(id="c1", reason="r2")], None, AS_OF, [])
    assert set(out) == {"cards", "links", "meta"}
    assert out["cards"] == [{"key": "p1", "kind": "table", **T1.fields, "reason": "r1"},
                            {"key": "p2", "kind": "dash", **C1.fields, "reason": "r2"}]
    assert out["meta"] == {"warnings": [], "droppedPicks": 0, "skippedExisting": 0}


def test_unknown_picks_are_dropped_and_counted():
    out = build([T1, N1], _picks("x9"), None, AS_OF, [])
    assert out["meta"]["droppedPicks"] == 1 and out["cards"] == []


def test_news_pick_becomes_news_card_with_published_date():
    out = build([T1, N1], [Pick(id="n1", reason="해킹 경위")], None, AS_OF, [])
    assert out["cards"] == [{"key": "p1", "kind": "news", "articleId": "a1", "reason": "해킹 경위",
                             "publishedDate": "2025-08-14"}]
    assert out["links"] == []


def test_news_already_on_canvas_as_doc_card_is_skipped():
    canvas = {"cards": [{"kind": "doc", "docId": "news:a1"}]}
    out = build([N1], _picks("n1"), canvas, AS_OF, [])
    assert out["cards"] == [] and out["meta"]["skippedExisting"] == 1


def test_news_cap_is_three():
    news = [replace(N1, id=f"n{i}", fields={"articleId": f"a{i}"}) for i in range(1, 6)]
    out = build(news, _picks(*(c.id for c in news)), None, AS_OF, [])
    assert [c["articleId"] for c in out["cards"]] == ["a1", "a2", "a3"]


def test_duplicate_picks_make_one_card():
    out = build([T1], [Pick(id="t1", reason="a"), Pick(id="t1", reason="b")], None, AS_OF, [])
    assert [(c["key"], c["reason"]) for c in out["cards"]] == [("p1", "a")]


def test_caps_per_kind():
    tables = [_t(i, f"{i}:D210000", "2025Q3") for i in range(1, 7)]
    out = build(tables, _picks(*(c.id for c in tables)), None, AS_OF, [])
    assert len([c for c in out["cards"] if c["kind"] == "table"]) == 4


def test_reason_is_cut_to_100_chars():
    out = build([T1], [Pick(id="t1", reason="가" * 150)], None, AS_OF, [])
    assert len(out["cards"][0]["reason"]) == 100


def test_future_candidates_are_dropped():
    late = replace(T1, published_date=date(2025, 10, 1))
    assert build([late], _picks("t1"), None, AS_OF, [])["cards"][:1] == []


def test_compare_for_same_company_and_statement():
    out = build([T1, T2, T3], _picks("t1", "t2", "t3"), None, AS_OF, [])
    assert [c for c in out["cards"] if c["kind"] == "compare"] == [
        {"key": "p4", "kind": "compare", "sources": ["p1", "p2"], "reason": "SKT 2025Q3, 2024Q3 비교"}]


def test_doc_links_to_compare_else_first_table():
    with_cmp = build([T1, T2, D1], _picks("t1", "t2", "d1"), None, AS_OF, [])
    assert with_cmp["links"] == [{"source": "p3", "target": "p4"}]
    no_cmp = build([T3, D1], _picks("t3", "d1"), None, AS_OF, [])
    assert no_cmp["links"] == [{"source": "p2", "target": "p1"}]
    assert build([D1], _picks("d1"), None, AS_OF, [])["links"] == []


def test_doc_does_not_link_to_other_company():
    kt = _t(5, "K:D320000", "2025Q3", company="KT")
    assert build([kt, D1], _picks("t5", "d1"), None, AS_OF, [])["links"] == []


def test_links_never_have_memo():
    out = build([T1, T2, D1], _picks("t1", "t2", "d1"), None, AS_OF, [])
    assert out["links"] and all(set(link) == {"source", "target"} for link in out["links"])


def test_existing_canvas_material_is_skipped():
    canvas = {"cards": [{"id": "u1", "kind": "table", "tableId": "A:D320000"},
                        {"id": "u2", "kind": "doc", "docId": "30"},
                        {"id": "u3", "kind": "dash", "panel": C1.fields["panel"]}], "links": []}
    out = build([T1, D1, C1], _picks("t1", "d1", "c1"), canvas, AS_OF, [])
    assert out["cards"] == [] and out["meta"]["skippedExisting"] == 3


def test_existing_check_ignores_malformed_canvas_cards():
    canvas = {"cards": [{"id": "u1", "kind": "table"}, {"kind": "doc", "docId": 30}, "x"], "links": []}
    out = build([T1], _picks("t1"), canvas, AS_OF, [])
    assert [c["key"] for c in out["cards"]] == ["p1"]


def test_empty_result_warns():
    out = build([T1], [], None, AS_OF, ["w"])
    assert out["cards"] == [] and out["links"] == []
    assert out["meta"]["warnings"] == ["w", EMPTY]
    assert EMPTY == "문장과 관련된 공시 표·문서를 찾지 못했습니다."
