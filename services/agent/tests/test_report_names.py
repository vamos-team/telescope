"""보고서 카드 이름표(#845). 바탕 묶음·부록·인용 출처에 종류 이름("doc", "table") 대신 사람이 읽는 이름을 쓴다."""

from __future__ import annotations

from datetime import date
from typing import Any

from report.appendix import appendix_of
from report.names import card_names
from summary.documents import NewsArticle, public_title
from tests.test_report_fill import ARTICLE, CTX, DOC, scope


class Client:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    def call(self, ctx: Any, tool: str, args: dict[str, Any], **_: Any) -> dict[str, Any]:
        assert tool == "get_filing_table"
        if self.fail:
            raise RuntimeError("down")
        return {"table_id": args["table_id"], "company": "SKT", "title": "연결 손익계산서", "rows": []}


class Sources:
    def __init__(self, news: Any = None) -> None:
        self.news = news


def _article(ctx: Any, article_id: str) -> NewsArticle:
    assert article_id == ARTICLE
    return NewsArticle(article_id=article_id, title="SK텔레콤 2분기 영업이익 37% 감소", publisher="연합뉴스",
                       published_date=date(2025, 8, 6), description=None)


def test_table_doc_news_and_memo_get_real_names():
    s = scope()
    names = card_names(CTX, s, Client(), Sources(_article))
    assert names == {"m1": "질문", "t1": "SKT 연결 손익계산서", "d1": "SKT 4Q25 IR", "n1": "SK텔레콤 2분기 영업이익 37% 감소"}


def test_public_doc_without_card_title_uses_document_key_name():
    s = scope()
    s.cards["d1"] = {k: v for k, v in s.cards["d1"].items() if k != "title"}
    names = card_names(CTX, s, Client(), Sources(_article))
    assert names["d1"] == public_title(s.cards["d1"], DOC)
    assert names["d1"] not in ("doc", "")


def test_failed_reads_fall_back_to_card_label():
    names = card_names(CTX, scope(), Client(fail=True), Sources(None))
    assert names["t1"] == "table"
    assert names["n1"] == "doc"


def test_appendix_and_basis_use_names_and_news_title():
    s = scope()
    names = card_names(CTX, s, Client(), Sources(_article))
    appendix, basis, _ = appendix_of(s, [], names)
    assert [b["label"] for b in basis] == ["질문", "SKT 연결 손익계산서", "SKT 4Q25 IR", "SK텔레콤 2분기 영업이익 37% 감소"]
    news = next(a for a in appendix if a["cardId"] == "n1")
    assert news["label"] == "SK텔레콤 2분기 영업이익 37% 감소"
    assert news["content"]["title"] == "SK텔레콤 2분기 영업이익 37% 감소"


def test_non_ir_document_without_title_keeps_kind_for_screen_name():
    s = scope()
    s.cards["d1"] = {k: v for k, v in s.cards["d1"].items() if k != "title"}
    s.documents["41"] = {**DOC, "doc_version": "dart:20260318000532@89c6b70b5bc04b24"}
    names = card_names(CTX, s, Client(), Sources(_article))
    assert names["d1"] == "doc"


def test_ir_document_without_title_gets_quarter_name():
    s = scope()
    s.cards["d1"] = {k: v for k, v in s.cards["d1"].items() if k != "title"}
    s.documents["41"] = {**DOC, "doc_version": "ir:00159023:2025Q2@a"}
    assert "2분기 실적발표" in card_names(CTX, s, Client(), Sources(_article))["d1"]
