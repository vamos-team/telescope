"""보고서 묶음 규칙(#831, docs/ai/agent-report.md 4.1·4.2). research(ReportBundlesTest)·화면과 같은 경우를 본다."""

from report.bundles import bundle_name, bundle_of, bundles_of


def card(id_, kind, **fields):
    return {"id": id_, "kind": kind, **fields}


def link(source, target):
    return {"source": source, "target": target}


def test_two_topics_make_two_bundles_in_first_memo_order():
    cards = [card("m2", "memo", text="AIDC 계획\n둘째"), card("t1", "table"),
             card("m1", "memo", text="SKT 영업이익"), card("d1", "doc")]
    bundles = bundles_of(cards, [link("m1", "t1"), link("d1", "m2")])

    assert [b.name for b in bundles] == ["AIDC 계획", "SKT 영업이익"]
    assert bundles[0].card_ids == ["m2", "d1"]
    assert bundles[1].card_ids == ["t1", "m1"]


def test_card_without_memo_is_left_out():
    cards = [card("m1", "memo", text="a"), card("t1", "table"), card("t9", "table")]
    assert [b.card_ids for b in bundles_of(cards, [link("m1", "t1")])] == [["m1", "t1"]]


def test_compare_sources_join_the_bundle_and_unknown_ids_are_ignored():
    cards = [card("m1", "memo", text="a"), card("c1", "compare", sources=["t1", "t2", "없음"]),
             card("t1", "table"), card("t2", "table")]
    bundles = bundles_of(cards, [link("m1", "c1"), link("m1", "사라진카드")])
    assert [b.card_ids for b in bundles] == [["m1", "c1", "t1", "t2"]]


def test_two_memos_on_one_cluster_make_one():
    cards = [card("m1", "memo", text="첫 메모"), card("t1", "table"), card("m2", "memo", text="둘째")]
    [bundle] = bundles_of(cards, [link("m1", "t1"), link("t1", "m2")])
    assert bundle.memo_ids == ["m1", "m2"]
    assert bundle.name == "첫 메모"


def test_memo_with_only_ai_cards_is_not_a_bundle():
    cards = [card("m1", "memo", text="a"), card("s1", "summary"), card("a1", "analyst_view")]
    assert bundles_of(cards, [link("m1", "s1"), link("s1", "a1")]) == []


def test_name_is_cut_at_forty_chars():
    assert bundle_name("  " + "가" * 45 + "\n다음 줄") == "가" * 40 + "…"
    assert bundle_name("가" * 40) == "가" * 40
    assert bundle_name("\n  \n둘째 줄") == "둘째 줄"
    assert bundle_name("   ") == "제목 없는 묶음"
    assert bundle_name(None) == "제목 없는 묶음"


def test_bundle_of_splits_kinds_without_recomputing():
    canvas = {"cards": [card("m1", "memo", text="a"), card("t1", "table"), card("s1", "summary"),
                        card("x9", "table")], "links": []}
    bundle = bundle_of(canvas, ["m1", "t1", "s1"], "x")

    assert bundle.card_ids == ["m1", "t1", "s1"]
    assert bundle.memo_ids == ["m1"]
    assert bundle.evidence_ids == ["t1"]
    assert bundle.ai_ids == ["s1"]
    assert bundle.name == "x"
