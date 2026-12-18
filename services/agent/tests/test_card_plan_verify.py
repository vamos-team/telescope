"""배치안 확인(#615): 조회 기록 밖 ID, 기준 시점, 회사, 행·열 범위, 캔버스 중복, 비교·연결, 상한."""

from datetime import date

from card_plan.models import Interpretation, Ledger, Plan, SeenArticle, SeenTable
from card_plan.verify import EMPTY, LIMITS, verify
from tests.card_plan_fakes import ALLOWED, ARTICLE, AS_OF, IS_TABLE, KT_TABLE, LATE_ARTICLE, LATE_TABLE, NOTE_TABLE

SKT = Interpretation(companies=["SKT"], periods=["2025Q3"], accounts=[], keywords=[], query="q", about="none")


def _ledger() -> Ledger:
    led = Ledger(docs={"30", "31"}, panels={"pl_op", "peer_opm"})
    for tid, company, d in ((IS_TABLE, "SKT", date(2025, 11, 14)), (NOTE_TABLE, "SKT", date(2025, 11, 14)),
                            (LATE_TABLE, "SKT", date(2026, 3, 10)), (KT_TABLE, "KT", date(2025, 11, 14))):
        led.tables[tid] = SeenTable(tid, company, d, n_rows=6, n_cols=2)
    led.news[ARTICLE] = SeenArticle(ARTICLE, "SKT", date(2025, 5, 2))
    led.news[LATE_ARTICLE] = SeenArticle(LATE_ARTICLE, "SKT", date(2026, 1, 5))
    led.news["1111111111111111"] = SeenArticle("1111111111111111", "KT", date(2025, 5, 2))
    return led


def _verify(cards, links=(), canvas=None, ledger=None, has_version=True, interp=SKT):
    plan = Plan.model_validate({"cards": cards, "links": list(links)})
    return verify(plan, ledger or _ledger(), {"allowed_documents": ALLOWED, "canvas": canvas}, interp, AS_OF,
                  has_version, [])


def _t(key, table_id, rows=(0,), cols=(0,)):
    return {"key": key, "kind": "table", "table_id": table_id, "rows": list(rows), "cols": list(cols), "reason": "r"}


def test_unread_late_and_other_company_tables_are_dropped():
    out = _verify([_t("a", IS_TABLE), _t("b", "20251114000100:D999999"), _t("c", LATE_TABLE), _t("d", KT_TABLE)])
    assert [c["tableId"] for c in out["cards"]] == [IS_TABLE]
    assert out["meta"]["droppedPicks"] == 3


def test_rows_and_cols_are_clipped_to_table_range():
    out = _verify([_t("a", IS_TABLE, rows=(5, 9, -1, 0, 0), cols=(1, 2)), _t("b", NOTE_TABLE, rows=(9,))])
    assert out["cards"] == [{"key": "p1", "kind": "table", "tableId": IS_TABLE, "rows": [0, 5], "cols": [1],
                             "reason": "r"}]


def test_docs_need_content_read_allowed_and_company():
    led = _ledger()
    led.docs = {"30"}
    out = _verify([{"key": "a", "kind": "doc", "document_id": "30"}, {"key": "b", "kind": "doc", "document_id": "31"},
                   {"key": "c", "kind": "doc", "document_id": "99"}], ledger=led)
    assert out["cards"] == [{"key": "p1", "kind": "doc", "documentId": "30"}]
    led.docs = {"30", "31"}
    kt_doc = _verify([{"key": "b", "kind": "doc", "document_id": "31"}], ledger=led)
    assert kt_doc["cards"] == []  # 문장에 없는 회사(KT)의 문서


def test_panels_need_listing_and_version():
    cards = [{"key": "a", "kind": "dash", "panel": "pl_op"}, {"key": "b", "kind": "dash", "panel": "capex"}]
    assert [c["panel"] for c in _verify(cards)["cards"]] == ["pl_op"]
    assert _verify(cards, has_version=False)["cards"] == []
    kt = Interpretation(companies=["KT"], periods=[], accounts=[], keywords=[], query="q", about="none")
    assert [c["panel"] for c in _verify(cards + [{"key": "c", "kind": "dash", "panel": "peer_opm"}],
                                         interp=kt)["cards"]] == ["peer_opm"]


def test_order_keys_compare_and_links():
    cards = [{"key": "cmp", "kind": "compare", "sources": ["t1", "t2", "zz"], "reason": "전년 비교"},
             {"key": "dash", "kind": "dash", "panel": "pl_op"}, _t("t1", IS_TABLE), _t("t2", NOTE_TABLE),
             {"key": "d", "kind": "doc", "document_id": "30"}, {"key": "bad", "kind": "compare", "sources": ["t1"]}]
    links = [{"source": "d", "target": "cmp"}, {"source": "d", "target": "cmp"}, {"source": "t2", "target": "t2"},
             {"source": "bad", "target": "t1"}, {"source": "t2", "target": "t1"}]
    out = _verify(cards, links)
    assert [(c["key"], c["kind"]) for c in out["cards"]] == [("p1", "doc"), ("p2", "table"), ("p3", "table"),
                                                             ("p4", "compare"), ("p5", "dash")]
    assert out["cards"][3]["sources"] == ["p2", "p3"]
    assert out["links"] == [{"source": "p1", "target": "p4"}, {"source": "p3", "target": "p2"}]
    assert out["meta"]["droppedPicks"] == 1


def test_existing_canvas_items_are_skipped_and_duplicates_dropped():
    canvas = {"cards": [{"kind": "table", "tableId": IS_TABLE}, {"kind": "doc", "docId": "30"}]}
    out = _verify([_t("a", IS_TABLE), {"key": "b", "kind": "doc", "document_id": "30"}, _t("c", NOTE_TABLE),
                   _t("d", NOTE_TABLE), _t("c", NOTE_TABLE)], canvas=canvas)
    assert [c["tableId"] for c in out["cards"]] == [NOTE_TABLE]
    assert (out["meta"]["skippedExisting"], out["meta"]["droppedPicks"]) == (2, 2)


def test_kind_limits_and_long_reason():
    led = _ledger()
    many = []
    for i in range(LIMITS["table"] + 2):
        tid = f"20251114000{i:03d}:D310000"
        led.tables[tid] = SeenTable(tid, "SKT", date(2025, 11, 14), 3, 2)
        many.append({**_t(f"k{i}", tid), "reason": "가" * 300})
    out = _verify(many, ledger=led)
    assert len(out["cards"]) == LIMITS["table"]
    assert len(out["cards"][0]["reason"]) == 200


def test_empty_result_warns():
    out = _verify([_t("a", "nope")])
    assert out["cards"] == [] and out["meta"]["warnings"] == [EMPTY]


def _n(key, article_id):
    return {"key": key, "kind": "news", "article_id": article_id, "reason": "사고 경위"}


def test_news_cards_need_seen_article_date_and_company():
    out = _verify([_n("a", "news:" + ARTICLE), _n("b", LATE_ARTICLE), _n("c", "1111111111111111"), _n("d", "nope")])
    assert out["cards"] == [{"key": "p1", "kind": "news", "articleId": ARTICLE, "publishedDate": "2025-05-02",
                             "reason": "사고 경위"}]
    assert out["meta"]["droppedPicks"] == 3
    assert _verify([_n("a", ARTICLE)], has_version=False)["cards"] == []


def test_news_order_canvas_duplicate_and_no_links():
    cards = [_t("t", IS_TABLE), _n("n", ARTICLE), {"key": "d", "kind": "doc", "document_id": "30"}]
    out = _verify(cards, [{"source": "n", "target": "t"}, {"source": "d", "target": "t"}])
    assert [c["kind"] for c in out["cards"]] == ["doc", "news", "table"]
    assert out["links"] == [{"source": "p1", "target": "p3"}]
    canvas = {"cards": [{"kind": "doc", "docId": "news:" + ARTICLE}]}
    again = _verify([_n("n", ARTICLE)], canvas=canvas)
    assert again["cards"] == [] and again["meta"]["skippedExisting"] == 1


# ---- 네이버 뉴스 카드(#765) ----

LIVE = "aaaaaaaaaaaaaaaa"
ITEM = {"title": "SKT 해킹", "originallink": "https://www.yna.co.kr/view/1"}


def _live_ledger() -> Ledger:
    from card_plan.models import SeenLiveArticle

    led = _ledger()
    led.live[LIVE] = SeenLiveArticle(LIVE, "SKT", date(2025, 4, 22), ITEM)
    led.live[ARTICLE] = SeenLiveArticle(ARTICLE, "SKT", date(2025, 5, 2), ITEM)          # 판에도 있다
    led.live["cccccccccccccccc"] = SeenLiveArticle("cccccccccccccccc", "SKT", date(2026, 2, 1), ITEM)  # 기준 시점 뒤
    led.live["dddddddddddddddd"] = SeenLiveArticle("dddddddddddddddd", "KT", date(2025, 4, 1), ITEM)   # 다른 회사
    return led


def test_live_news_card_carries_source_and_item_from_ledger():
    out = _verify([_n("a", "news:" + LIVE), _n("b", ARTICLE), _n("c", "cccccccccccccccc"), _n("d", "dddddddddddddddd")],
                  ledger=_live_ledger())
    assert out["cards"] == [
        {"key": "p1", "kind": "news", "articleId": LIVE, "publishedDate": "2025-04-22", "source": "live", "company": "SKT", "item": ITEM,
         "reason": "사고 경위"},
        {"key": "p2", "kind": "news", "articleId": ARTICLE, "publishedDate": "2025-05-02", "reason": "사고 경위"},
    ]
    assert out["meta"]["droppedPicks"] == 2


def test_news_limit_counts_board_and_live_together():
    led = _live_ledger()
    from card_plan.models import SeenLiveArticle
    for x in "efgh":
        led.live[x * 16] = SeenLiveArticle(x * 16, "SKT", date(2025, 4, 22), ITEM)
    out = _verify([_n("a", ARTICLE)] + [_n(x, x * 16) for x in "efgh"], ledger=led)
    assert len(out["cards"]) == LIMITS["news"] and out["meta"]["droppedPicks"] == 2


def _verify_prompt(prompt, cards, canvas=None, has_version=True):
    plan = Plan.model_validate({"cards": cards, "links": []})
    return verify(plan, _live_ledger(), {"allowed_documents": ALLOWED, "canvas": canvas, "prompt": prompt}, SKT, AS_OF,
                  has_version, [])


def test_asked_for_news_but_none_found_warns():
    from card_plan.verify import NO_NEWS

    asked = "SKT 해킹 사태 관련 뉴스를 찾아 연결해줘"
    assert NO_NEWS in _verify_prompt(asked, [_t("a", IS_TABLE)])["meta"]["warnings"]
    assert NO_NEWS not in _verify_prompt(asked, [_t("a", IS_TABLE), _n("n", LIVE)])["meta"]["warnings"]
    assert NO_NEWS not in _verify_prompt("SKT 해킹 영향", [_t("a", IS_TABLE)])["meta"]["warnings"]
    on_canvas = {"cards": [{"kind": "doc", "docId": "news:" + LIVE}]}
    assert NO_NEWS not in _verify_prompt(asked, [_n("n", LIVE)], canvas=on_canvas)["meta"]["warnings"]
    assert NO_NEWS not in _verify_prompt(asked, [_t("a", IS_TABLE)], has_version=False)["meta"]["warnings"]
