"""요약 에이전트의 공용 문서(IR·잠정실적)·뉴스 카드 펼치기(#660, docs/ai/agent-summary.md 6장 ①)."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from analysis.retrieval import RetrievalError
from analysis.sources import CardSkipped
from job_shell.jobs.pipeline import PipelineError

from summary import documents
from analysis.retrieval import RetrievalError
from summary.documents import DocUnit, NewsArticle, PublicDoc, news_source, public_doc_source
from summary.expand import SummarySources
from summary.pipeline import build_summary
from summary.verify import INSIGHT_EMPTY_WARNING
from test_summary import SKT, TABLE_SKT, _ctx, _evidence, _sample_cells

IR = {"document_id": "21", "document_version_id": "51", "role": "EVIDENCE", "company": "SKT",
      "published_date": "2026-02-05", "doc_version": "ir:00159023:2025Q4@ab12"}
PRELIM = {"document_id": "22", "document_version_id": "52", "role": "EVIDENCE", "company": "KT",
          "published_date": "2026-02-06", "doc_version": "prelim:9001@cd34"}
DART = {"document_id": "23", "document_version_id": "53", "role": "EVIDENCE", "company": "SKT",
        "published_date": "2026-03-10", "doc_version": "dart:20260310000412@ef56"}
LATE_IR = {**IR, "document_id": "24", "document_version_id": "54", "published_date": "2026-05-10"}
VERSIONS = ("51", "52", "53", "54")

IR_TABLE = {"published_date": "2026-02-05", "unit": "억원", "row_labels": ["구분", "영업이익"],
            "rows": [["구분", "4Q24", "4Q25"], ["영업이익", "2,400", "2,610"]], "cells": []}
LATE_TABLE = {**IR_TABLE, "published_date": "2026-05-10", "row_labels": ["구분", "매출"],
              "rows": [["구분", "1Q26"], ["매출", "9,999"]]}

IR_DOC = PublicDoc(units=[
    DocUnit("p1", "1쪽", "2025년 4분기 실적발표"),
    DocUnit("p2", "2쪽", "4Q25 영업이익은 2,610억원을 기록했습니다. 2026년 실적 개선이 기대됩니다.", [IR_TABLE, LATE_TABLE]),
    DocUnit("p3", "3쪽", "본 자료의 예측정보는 실제와 다를 수 있습니다."),
], total_units=3)
PRELIM_DOC = PublicDoc(units=[DocUnit("s1", "잠정실적", "4Q25 매출액은 6조 6,000억원입니다.")], total_units=1)

ARTICLE = NewsArticle(article_id="a1", title="SKT, 4분기 영업이익 2,610억원", publisher="한국일보",
                      published_date=date(2026, 2, 6), description="SKT가 4분기 실적을 발표했다. 하반기 실적 개선이 예상된다. 회사는 배당을…",
                      corp_codes=("00159023",))


def _payload(selected: list[str], cards: list[dict[str, Any]], docs=(IR, PRELIM, DART, LATE_IR)) -> dict[str, Any]:
    return {"selected_card_ids": selected, "allowed_documents": list(docs),
            "canvas": {"quarter": "2026년 1분기", "cards": cards, "links": []}}


def _sources(public: dict[str, PublicDoc] | None = None, news: dict[str, NewsArticle] | None = None, *,
             with_news: bool = True) -> SummarySources:
    public = {"51": IR_DOC, "52": PRELIM_DOC, "54": IR_DOC} if public is None else public
    news = {"a1": ARTICLE} if news is None else news

    def read_news(ctx, article_id):
        if article_id not in news:
            raise CardSkipped("NEWS_NOT_FOUND")
        return news[article_id]

    return SummarySources(
        tables=lambda ctx, dv, card: list(_sample_cells().get(card["tableId"], [])),
        doc_card=lambda ctx, doc, card: None,
        public_doc=lambda ctx, doc: public[doc["document_version_id"]],
        news=read_news if with_news else None,
    )


def _run(selected, cards, body, *, sources=None, docs=(IR, PRELIM, DART, LATE_IR)):
    seen: dict[str, Any] = {}

    def llm(messages, schema):
        seen["evidence"] = _evidence(messages)
        return {"body": body(seen["evidence"]) if callable(body) else body, "charts": []}

    result = build_summary(_ctx(allowed_versions=VERSIONS), _payload(selected, cards, docs),
                           sources=sources or _sources(), llm=llm)
    return result, seen["evidence"]


CARDS = [TABLE_SKT, {"id": "ir", "kind": "doc", "docId": "21", "title": "SKT 4Q25 실적발표"},
         {"id": "pre", "kind": "doc", "docId": "22"}, {"id": "dart", "kind": "doc", "docId": "23"},
         {"id": "late", "kind": "doc", "docId": "24"}, {"id": "n1", "kind": "doc", "docId": "news:a1"}]


def test_ir_prelim_and_news_become_evidence_lines_in_order():
    result, ev = _run(["ir", "pre", "n1", "c-skt", "dart", "late"], CARDS, lambda ev: " ".join(
        f"{ln['label']}을 옮겼다 {ln['cite']}." for ln in ev["lines"]))
    by_cite = {ln["cite"]: ln for ln in ev["lines"]}
    # 쪽마다 줄 하나, cite는 쪽 번호. 표 행이 먼저, 의견 문장("기대됩니다")과 면책 문구("예측정보")는 빠진다
    assert by_cite["[doc:51#p2]"]["text"] == "영업이익 4Q24 2,400.0억원, 4Q25 2,610.0억원 4Q25 영업이익은 2,610.0억원을 기록했습니다."  # 금액은 억원 소수 첫째 자리로(#775)
    assert "[doc:51#p3]" not in by_cite and "9,999" not in str(ev)  # 의견만 있는 쪽, 기준 시점 뒤 표는 없다
    assert by_cite["[doc:51#p1]"]["source"] == "IR" and by_cite["[doc:51#p1]"]["label"] == "SKT 4Q25 실적발표 1쪽"
    assert by_cite["[doc:52#s1]"]["source"] == "잠정실적"
    news = by_cite["[news:a1]"]
    # 헤드라인 + 요약의 완결 문장. 의견 문장과 잘린 끝 문장은 빠진다
    assert news["text"] == "SKT, 4분기 영업이익 2,610.0억원 SKT가 4분기 실적을 발표했다." and news["company"] == "SKT"
    assert news["source"] == "뉴스" and news["label"] == "한국일보 기사"
    # 묶음 순서: 공시 → IR → 잠정실적 → 뉴스(고른 순서와 무관)
    assert [ln["cite"].split("#")[0] if ln["cite"].startswith("[doc") else ln["cite"][:6] for ln in ev["lines"]][-4:] == [
        "[doc:51", "[doc:51", "[doc:52", "[news:"]
    assert ev["lines"][0]["source"] == "공시"

    meta = result["meta"]
    assert {"cardId": "dart", "reason": "DART_NOT_SUPPORTED"} in meta["skippedCards"]
    assert {"cardId": "late", "reason": "DOC_AFTER_AS_OF"} in meta["skippedCards"]
    assert meta["usedCardIds"] == ["ir", "pre", "n1", "c-skt"]
    assert meta["filteredDocSentences"] == 2  # 기대·예상. 예측정보 면책 쪽(p3)은 쪽째 빠진다
    assert documents.DART_WARNING in meta["warnings"]
    cites = {c["cite"]: c for c in result["summary"]["cites"]}
    assert cites["[news:a1]"] == {"cite": "[news:a1]", "cardId": "n1", "label": "한국일보 기사", "source": "뉴스",
                                  "publishedDate": "2026-02-06"}
    assert cites["[doc:51#p2]"]["publishedDate"] == "2026-02-05"


def test_numbers_in_ir_text_are_checked_against_the_cited_page_only():
    body = ("SKT 4Q25 영업이익은 2,610억원이다 [doc:51#p2]. "
            "SKT 4Q25 영업이익은 2,610억원이다 [doc:51#p1]. "  # 다른 쪽의 cite에 붙인 숫자
            "SKT 실적 개선이 기대된다 [doc:51#p2].")  # 의견 표현
    result, _ = _run(["ir"], CARDS, body)
    assert result["summary"]["body"] == "SKT 4Q25 영업이익은 2,610억원이다 [doc:51#p2]."
    assert result["meta"]["blankedSentences"] == 2


def test_news_after_as_of_missing_and_opinion_only_are_skipped():
    late = NewsArticle("a2", "KT 신사업", "연합", date(2026, 4, 2), None)
    opinion = NewsArticle("a3", "LGU+ 하반기 실적 개선 기대", "연합", date(2026, 2, 1), "호조가 예상된다.")
    cards = [TABLE_SKT, *({"id": f"n{i}", "kind": "doc", "docId": f"news:a{i}"} for i in (2, 3, 4))]
    result, ev = _run(["c-skt", "n2", "n3", "n4"], cards, f"SKT 감가상각비를 옮겼다 [{SKT}#r5c0].",
                      sources=_sources(news={"a2": late, "a3": opinion}))
    assert result["meta"]["skippedCards"] == [{"cardId": "n2", "reason": "NEWS_AFTER_AS_OF"},
                                              {"cardId": "n3", "reason": "NEWS_NO_FACT"},
                                              {"cardId": "n4", "reason": "NEWS_NOT_FOUND"}]
    assert documents.NEWS_NO_FACT_WARNING in result["meta"]["warnings"]
    assert all(not ln["cite"].startswith("[news:") for ln in ev["lines"])


def test_news_without_source_is_source_missing():
    result, _ = _run(["c-skt", "n1"], CARDS, f"SKT 감가상각비를 옮겼다 [{SKT}#r5c0].", sources=_sources(with_news=False))
    assert {"cardId": "n1", "reason": "SOURCE_MISSING"} in result["meta"]["skippedCards"]


class _NewsClient:
    def __init__(self, result):
        self.result, self.calls = result, []

    def call(self, ctx, tool, args):
        self.calls.append((tool, args))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def test_news_source_reads_article_and_skips_on_errors():
    """운영 뉴스 자료 함수는 retrieval get_news_articles로 연다(별칭이면 새 ID가 와도 cite는 카드 docId 값)."""
    client = _NewsClient({"data_version_id": 1, "missing": [], "articles": [
        {"article_id": "1111111111111111", "title": "통신 요금 인하", "publisher": "방송사", "published_date": "2025-07-01",
         "url": None, "description": "요금 경쟁", "body_text": "본문", "corp_codes": ["00159023"],
         "cite": "[news:1111111111111111]"}]})
    a = news_source(client)(_ctx(), "2222222222222222")
    assert client.calls == [("get_news_articles", {"article_ids": ["2222222222222222"]})]
    assert a == NewsArticle("1111111111111111", "통신 요금 인하", "방송사", date(2025, 7, 1), "요금 경쟁", ("00159023",))
    for err, reason in (({"data_version_id": 1, "articles": [], "missing": ["a1"]}, "NEWS_NOT_FOUND"),
                        (RetrievalError("NEWS_UNAVAILABLE", {}), "NEWS_UNAVAILABLE"),
                        (RetrievalError("INVALID_SCOPE", {}), "NEWS_READ_FAILED"), (TimeoutError(), "NEWS_READ_FAILED")):
        with pytest.raises(CardSkipped) as e:
            news_source(_NewsClient(err))(_ctx(), "a1")
        assert e.value.reason == reason


def test_uncited_cards_move_to_skipped_as_not_cited():
    result, _ = _run(["c-skt", "ir", "n1"], CARDS, f"SKT 감가상각비를 옮겼다 [{SKT}#r5c0].")
    meta = result["meta"]
    assert meta["usedCardIds"] == ["c-skt"]
    assert meta["skippedCards"] == [{"cardId": "ir", "reason": "NOT_CITED"}, {"cardId": "n1", "reason": "NOT_CITED"}]
    assert "요약 분량 때문에 2장의 카드 내용은 요약에 들어가지 못했습니다." in meta["warnings"]


def test_long_documents_are_cut_with_warning_and_too_long_fails(monkeypatch):
    many = PublicDoc(units=[DocUnit(f"p{i}", f"{i}쪽", f"{i}쪽의 매출은 {i}억원입니다.") for i in range(1, 51)],
                     total_units=50, skipped_tables=2)
    result, ev = _run(["ir"], CARDS, "1쪽 매출은 1억원이다 [doc:51#p1].", sources=_sources(public={"51": many}))
    assert len(ev["lines"]) == documents.DOC_UNITS
    assert result["meta"]["truncatedDocs"] == [{"cardId": "ir", "keptUnits": 40, "totalUnits": 50, "cutUnits": 0,
                                                "skippedTables": 2, "cutRows": 0}]
    warnings = result["meta"]["warnings"]
    assert "SKT 4Q25 실적발표는 길어 앞 40개 쪽·절만 요약에 넣었습니다." in warnings
    assert "SKT 4Q25 실적발표의 표 2개는 상한을 넘어 요약에 넣지 않았습니다." in warnings

    # 한 쪽은 UNIT_CHARS 안으로 자른다
    long_page = PublicDoc(units=[DocUnit("p1", "1쪽", " ".join(f"문장 {i}번은 사실입니다." for i in range(400)))], total_units=1)
    result, ev = _run(["ir"], CARDS, "문장 0번은 사실입니다 [doc:51#p1].", sources=_sources(public={"51": long_page}))
    assert len(ev["lines"][0]["text"]) <= documents.UNIT_CHARS
    assert "SKT 4Q25 실적발표의 쪽·절 1개는 길어 앞부분만 넣었습니다." in result["meta"]["warnings"]
    assert result["meta"]["truncatedDocs"][0]["cutUnits"] == 1

    monkeypatch.setattr("summary.expand.TOTAL_TEXT_CHARS", 50)
    with pytest.raises(PipelineError) as e:
        _run(["ir"], CARDS, "x [doc:51#p1].", sources=_sources(public={"51": many}))
    assert e.value.user_message == documents.TOO_LONG_MESSAGE


def test_empty_document_and_read_failure_are_skipped():
    empty = PublicDoc(units=[DocUnit("p1", "1쪽", "")], total_units=1)

    def failing(ctx, doc):
        raise CardSkipped(documents.READ_FAILED)

    src = _sources(public={"51": empty})
    result, _ = _run(["c-skt", "ir"], CARDS, f"SKT 감가상각비를 옮겼다 [{SKT}#r5c0].", sources=src)
    assert {"cardId": "ir", "reason": "DOC_EMPTY"} in result["meta"]["skippedCards"]
    src = SummarySources(tables=src.tables, doc_card=src.doc_card, public_doc=failing)
    result, _ = _run(["c-skt", "ir"], CARDS, f"SKT 감가상각비를 옮겼다 [{SKT}#r5c0].", sources=src)
    assert {"cardId": "ir", "reason": "DOC_READ_FAILED"} in result["meta"]["skippedCards"]
    assert documents.READ_FAILED_WARNING in result["meta"]["warnings"]


class _Client:
    def __init__(self, fail: str | None = None):
        self.calls: list[tuple[str, dict]] = []
        self.fail = fail

    def call(self, ctx, tool, args):
        self.calls.append((tool, args))
        if tool == self.fail:
            raise RetrievalError("DOCUMENT_NOT_ALLOWED", {})
        if tool == "list_document_units":
            return {"units": [{"unit_id": f"p{i}"} for i in range(1, 43)]}
        if tool == "get_document_unit":
            return {"unit_id": args["unit_id"], "title": "쪽", "text": "글", "table_ids": ["ir:x#t1", "ir:x#t2", "s5"]}
        return IR_TABLE


def test_public_doc_source_reads_units_and_caps_tables():
    client = _Client()
    doc = public_doc_source(client)(_ctx(), IR)
    assert len(doc.units) == documents.DOC_UNITS and doc.total_units == 42
    opened = [a for t, a in client.calls if t == "get_document_table"]
    assert len(opened) == documents.DOC_TABLES and opened[0] == {"table_id": "ir:x#t1", "max_rows": documents.TABLE_ROWS}
    assert doc.skipped_tables == 2 * documents.DOC_UNITS - documents.DOC_TABLES
    with pytest.raises(CardSkipped) as e:
        public_doc_source(_Client(fail="list_document_units"))(_ctx(), IR)
    assert e.value.reason == "DOCUMENT_NOT_ALLOWED"


def test_cut_table_rows_are_counted_in_warning_and_truncated_docs():
    """retrieval이 max_rows로 자른 표(truncated·total_rows)와 행 상한을 넘은 행은 경고와 truncatedDocs에 센다."""
    big = {**IR_TABLE, "rows": [["구분", "4Q25"]] + [[f"항목{i}", f"{i}"] for i in range(documents.TABLE_ROWS + 5)],
           "row_labels": [], "total_rows": 100, "truncated": True}
    doc = PublicDoc(units=[DocUnit("p1", "1쪽", "", [big])], total_units=1)
    result, _ = _run(["ir"], CARDS, "항목0 4Q25 0 [doc:51#p1].", sources=_sources(public={"51": doc}))
    assert "SKT 4Q25 실적발표의 표 행 60개는 상한을 넘어 요약에 넣지 않았습니다." in result["meta"]["warnings"]
    assert result["meta"]["truncatedDocs"][0]["cutRows"] == 60


def test_company_guidance_figures_are_kept_and_can_be_reported_when_attributed():
    """회사가 문서에 적은 가이던스 수치(전망·예상)는 사실로 남기고, 본문은 회사가 제시했다고 밝히면 옮길 수 있다.
    수치 없는 전망, 회사가 밝혔다고 적지 않은 전망 문장, 다른 의견 표현은 그대로 지운다."""
    table = {**IR_TABLE, "rows": [["구분", "2026년"], ["매출 전망", "178,000억원"], ["성장 전망", "긍정적"]],
             "row_labels": ["구분", "매출 전망", "성장 전망"]}
    doc = PublicDoc(units=[DocUnit("p1", "1쪽", "2026년 영업이익은 1조 9,000억원으로 예상됩니다. 2026년 실적 개선이 기대됩니다. "
                                                  "가입자는 늘 것으로 전망합니다.", [table])], total_units=1)
    body = ("SKT는 2026년 영업이익 가이던스를 1조 9,000억원으로 예상한다고 제시했다 [doc:51#p1]. "
            "SKT 2026년 영업이익은 1조 9,000억원으로 예상된다 [doc:51#p1]. "  # 회사가 밝혔다고 적지 않음
            "SKT는 2026년 영업이익 가이던스를 19,000.0억원으로 제시했다 [doc:51#p1]. "  # 조로 적은 금액은 글 그대로여야 한다(#775)
            "SKT는 2026년 매출 전망을 178,000.0억원으로 발표했지만 부진하다 [doc:51#p1].")  # 다른 의견 표현
    result, ev = _run(["ir"], CARDS, body, sources=_sources(public={"51": doc}))
    text = ev["lines"][0]["text"]
    assert "매출 전망" in text and "178,000.0억원" in text and "1조 9,000억원으로 예상됩니다" in text  # 억원은 소수 첫째 자리로, 조는 그대로(#775)
    assert "긍정적" not in text and "기대" not in text and "늘 것으로" not in text
    assert result["meta"]["filteredDocSentences"] == 3  # 표 행 1(긍정적) + 문장 2
    assert result["summary"]["body"] == "SKT는 2026년 영업이익 가이던스를 1조 9,000억원으로 예상한다고 제시했다 [doc:51#p1]."


def test_news_forecasts_are_not_exempt_as_guidance():
    from summary.opinion import opinion
    assert opinion("증권가는 영업이익을 3,000억원으로 예상했다")
    assert not opinion("2026년 매출 전망 17조원", guidance=True)
    assert opinion("2026년 매출 전망 17조원", guidance=True, attributed=True)
    assert not opinion("회사는 2026년 매출 전망 17조원을 제시했다", guidance=True, attributed=True)
    assert opinion("2026년 실적이 좋아질 것으로 전망", guidance=True)  # 수치 없음


def test_disclaimer_contents_and_cover_pages_are_not_evidence():
    """면책 고지·목차·표지 쪽은 근거 줄이 되지 않는다(쪽 제목 또는 면책 문구로 가른다). 읽은 쪽으로는 센다."""
    doc = PublicDoc(units=[DocUnit("p1", "Cover", "KT 2025년 4분기 실적발표"),
                           DocUnit("p2", "Disclaimer", "정보보호 투자 1조원 등은 회사의 계획입니다."),
                           DocUnit("p3", "Contents", "1. 실적 2. 배당"),
                           DocUnit("p4", "고객 신뢰회복", "정보보호에 5년간 1조원을 투자합니다."),
                           DocUnit("p5", "참고", "This presentation contains forward-looking statements.")], total_units=5)
    result, ev = _run(["ir"], CARDS, "SKT는 정보보호에 5년간 1조원을 투자한다고 밝혔다 [doc:51#p4].",
                      sources=_sources(public={"51": doc}))
    assert [ln["cite"] for ln in ev["lines"] if ln["cite"].startswith("[doc:")] == ["[doc:51#p4]"]
    assert result["meta"]["truncatedDocs"] == []


def test_ir_title_comes_from_document_key_when_card_has_no_title():
    """카드에 제목이 없으면 문서 키의 회사·분기로 이름을 짓는다('IR 자료 21'이 아니다). 근거 이름과 경고에 쓴다."""
    from summary.documents import public_title
    ir = {**IR, "doc_version": "ir:00190321:2025Q4@ab12", "company": "KT"}
    assert public_title({}, ir) == "KT 2025년 4분기 실적발표"
    assert public_title({"title": "카드 제목"}, ir) == "카드 제목"
    assert public_title({}, PRELIM) == "KT 잠정실적 자료(2026-02-06 발행)"
    many = PublicDoc(units=[DocUnit(f"p{i}", f"{i}쪽", f"{i}쪽 매출은 {i}억원입니다.") for i in range(1, 51)], total_units=50)
    cards = [{"id": "ir", "kind": "doc", "docId": "21"}]
    result, ev = _run(["ir"], cards, "1쪽 매출은 1억원이다 [doc:51#p1].", sources=_sources(public={"51": many}),
                      docs=(ir, PRELIM, DART, LATE_IR))
    assert ev["lines"][0]["label"] == "KT 2025년 4분기 실적발표 1쪽"
    assert result["summary"]["cites"][0]["label"] == "KT 2025년 4분기 실적발표 1쪽"
    assert "KT 2025년 4분기 실적발표는 길어 앞 40개 쪽·절만 요약에 넣었습니다." in result["meta"]["warnings"]


def test_extra_ir_page_cite_that_backs_no_number_is_dropped():
    """숫자 문장에 단 문서 쪽 cite 중, 빼도 숫자 검사가 그대로 통과하는 쪽(그 숫자가 없는 쪽)은 지운다."""
    body = "SKT 4Q25 영업이익은 2,610억원이다 [doc:51#p1] [doc:51#p2]."
    result, _ = _run(["ir"], CARDS, body)
    assert result["summary"]["body"] == "SKT 4Q25 영업이익은 2,610억원이다 [doc:51#p2]."
    assert [c["cite"] for c in result["summary"]["cites"]] == ["[doc:51#p2]"]


def _run_insights(insights: list[Any], body: str = "SKT 4Q25 영업이익은 2,610억원이다 [doc:51#p2]."):
    seen: dict[str, Any] = {}

    def llm(messages, schema):
        seen["evidence"] = _evidence(messages)
        return {"body": body, "charts": [], "insights": insights}

    result = build_summary(_ctx(allowed_versions=VERSIONS), _payload(["ir", "n1", "c-skt"], CARDS),
                           sources=_sources(), llm=llm)
    return result, seen["evidence"]


def test_opinion_sentences_go_to_insights_only():
    """펼칠 때 뺀 문서·기사의 의견 문장은 본문 근거 줄이 아니라 opinionLines(인사이트용)로 같은 cite에 붙어 간다."""
    result, ev = _run_insights([])
    assert ev["opinionLines"] == [{"cite": "[doc:51#p2]", "text": "2026년 실적 개선이 기대됩니다."},
                                  {"cite": "[news:a1]", "text": "하반기 실적 개선이 예상된다."}]
    assert all("기대됩니다" not in ln.get("text", "") for ln in ev["lines"])
    assert result["meta"]["opinionLines"] == 2 and result["meta"]["blankedInsights"] == 0
    assert result["summary"]["insights"] == [] and INSIGHT_EMPTY_WARNING not in result["meta"]["warnings"]


def test_insights_keep_interpretation_and_drop_banned_uncited_or_wrong_numbers():
    """인사이트(존댓말, #775): 원인 해석·관계 서술·문서가 밝힌 전망은 남고, cite 없음·투자의견·판정·권고·AI 전망·틀린 숫자는 그 문장만 지운다."""
    keep = [
        "SKT 4Q25 영업이익은 2,610억원으로 4Q24 2,400억원보다 늘었고, 회사는 이를 비용 효율화 때문이라고 설명했습니다 [doc:51#p2].",
        "회사는 2026년 실적 개선이 기대된다고 밝혔습니다 [doc:51#p2].",  # 문서가 밝힌 전망
        "IR의 이익 흐름과 기사가 전한 SKT 실적은 같은 방향입니다 [doc:51#p2] [news:a1].",  # 근거끼리의 관계
    ]
    banned = [
        "SKT 영업이익 흐름은 기사와 같은 방향입니다.",  # cite 없음
        "SKT 목표주가를 높일 근거입니다 [doc:51#p2].",
        "SKT 이익 규모는 예산을 뒷받침하기에 충분합니다 [doc:51#p2].",
        "SKT는 예산을 늘려야 합니다 [doc:51#p2].",
        "SKT 영업이익은 2026년에도 늘 것입니다 [doc:51#p2].",  # AI 전망
        "SKT 4Q25 영업이익은 3,000억원입니다 [doc:51#p2].",  # 근거와 다른 숫자
        "IR의 이익 흐름은 기사가 전한 SKT 실적과 함께 볼 만합니다 [doc:51#p2] [news:a1].",  # 권고형 시사점(#775)
    ]
    result, _ = _run_insights([keep[0], f"{keep[1]} {banned[4]}", *banned[:4], banned[5], banned[6], keep[2]])
    insights = result["summary"]["insights"]
    assert [i["text"] for i in insights] == keep[:3]  # 섞인 항목은 남은 문장만, 최대 3개
    assert [i["key"] for i in insights] == ["in1", "in2", "in3"]
    assert insights[2]["cites"] == ["[doc:51#p2]", "[news:a1]"]
    assert result["meta"]["blankedInsights"] == 7
    assert "[news:a1]" in {c["cite"] for c in result["summary"]["cites"]}  # 인사이트만 인용한 cite도 재확인 목록에 든다
    assert "n1" in result["meta"]["usedCardIds"]  # 인사이트만 인용한 카드도 쓴 카드다


def test_all_insights_dropped_warns_but_succeeds():
    result, _ = _run_insights(["SKT 매수 의견을 유지한다 [doc:51#p2].", "근거 없는 해석이다."])
    assert result["summary"]["insights"] == [] and result["meta"]["blankedInsights"] == 2
    assert INSIGHT_EMPTY_WARNING in result["meta"]["warnings"]
    assert result["summary"]["body"]  # 본문은 그대로


def test_body_still_drops_interpretation():
    """본문 규칙은 그대로: 원인 해석은 인사이트에만 쓴다."""
    result, _ = _run_insights([], body=("SKT 4Q25 영업이익은 2,610억원이다 [doc:51#p2]. "
                                        "SKT 영업이익은 비용 효율화 때문에 늘었다 [doc:51#p2]."))
    assert result["summary"]["body"] == "SKT 4Q25 영업이익은 2,610억원이다 [doc:51#p2]."
    assert result["meta"]["blankedSentences"] == 1


def test_insight_ban_words():
    from summary.opinion import insight_ban
    assert insight_ban("목표가를 올릴 만하다") and insight_ban("저평가 구간이다") and insight_ban("근거가 부족하다")
    assert insight_ban("내년에도 늘 것으로 보인다", doc_cited=True)  # 밝혔다는 말이 없으면 AI 전망
    assert not insight_ban("회사는 내년 매출 증가를 전망했다고 밝혔다", doc_cited=True)
    assert insight_ban("회사는 내년 매출 증가를 전망했다고 밝혔다")  # 문서·뉴스 cite가 없으면 풀지 않는다
    assert not insight_ban("감가상각비가 줄어든 영향으로 이익이 늘어난 흐름과 같은 방향이다")


def test_insight_ban_catches_polite_forecasts_and_recommendations():
    """#775: 존댓말 어미의 AI 전망과 권고형 시사점도 잡고, 존댓말 서술은 잡지 않는다."""
    from summary.opinion import insight_ban
    for text in ("영업이익은 내년에도 늘 것입니다", "격차는 더 커질 것입니다", "매출이 증가할 것으로 예상됩니다",
                 "회복세가 이어질 것으로 전망됩니다", "비용 부담이 줄 것으로 보입니다", "이익이 늘어나겠습니다",
                 "수익성이 나아질 듯합니다", "실적 개선이 기대됩니다"):
        assert insight_ban(text), text  # AI 전망
    for text in ("두 흐름을 함께 볼 만하다", "두 흐름을 함께 볼 만합니다", "설비투자와 이어 볼 필요가 있다",
                 "설비투자와 이어 볼 필요가 있습니다", "비용 통제가 필요합니다", "예산을 줄여야 합니다", "예산을 줄여야 됩니다",
                 "투자 축소를 권고합니다", "감가상각비 추이를 눈여겨봐야 합니다", "현금흐름을 살펴볼 대목입니다",
                 "이 점은 예산 검토에서 주목할 만합니다", "투자 계획을 검토할 필요가 있습니다"):
        assert insight_ban(text), text  # 권고·시사점
    for text in ("SKT는 영업수익이 늘었고 KT는 줄어 두 회사의 움직임이 엇갈렸습니다",
                 "감가상각비가 줄어든 영향으로 영업이익이 늘었습니다", "이는 비용이 줄어든 것입니다",
                 "설비투자가 줄어든 기간에 감가상각비는 늘었습니다", "영업이익률은 8.7%입니다"):
        assert not insight_ban(text), text
    assert not insight_ban("회사는 내년 매출이 늘 것이라고 밝혔습니다", doc_cited=True)  # 회사가 밝힌 전망은 그대로 풀어 준다
    assert insight_ban("회사는 예산을 늘려야 한다고 밝혔습니다", doc_cited=True)  # 권고는 출처를 밝혀도 쓰지 않는다


def test_polite_insight_sentences_are_split_and_number_checked():
    """존댓말 인사이트(#775)도 문장으로 나눠 숫자·방향을 본문과 같게 확인한다."""
    ok = "SKT 4Q25 영업이익은 2,610억원으로 4Q24 2,400억원보다 늘었습니다 [doc:51#p2]."
    wrong = "SKT 4Q25 영업이익은 2,900억원으로 집계됐습니다 [doc:51#p2]."
    result, _ = _run_insights([{"text": f"{ok} {wrong}", "paragraph": 0}])
    assert result["summary"]["insights"] == [{"key": "in1", "text": ok, "cites": ["[doc:51#p2]"], "paragraph": 0}]
    assert result["meta"]["blankedInsights"] == 1


def test_insight_cannot_state_forecast_numbers_as_fact():
    """리뷰 회귀: 의견 문장(증권가 예상)의 숫자는 문서가 밝혔다고 적은 인사이트에서만 쓸 수 있다."""
    article = NewsArticle("a2", "SKT 4분기 영업이익 2,610억원", "연합", date(2026, 2, 6),
                          "SKT가 4분기 실적을 발표했다. 증권가는 1분기 영업이익을 3,000억원으로 예상했다.", ("00159023",))
    seen: dict[str, Any] = {}

    def llm(messages, schema):
        seen["ev"] = _evidence(messages)
        return {"body": "SKT 4분기 영업이익은 2,610억원이다 [news:a2].", "charts": [],
                "insights": ["SKT 1분기 영업이익은 3,000억원이다 [news:a2].",
                             "연합은 증권가가 SKT 1분기 영업이익을 3,000억원으로 예상했다고 밝혔다 [news:a2]."]}

    result = build_summary(_ctx(allowed_versions=VERSIONS),
                           _payload(["n2"], [{"id": "n2", "kind": "doc", "docId": "news:a2"}]),
                           sources=_sources(news={"a2": article}), llm=llm)
    assert seen["ev"]["opinionLines"] == [{"cite": "[news:a2]", "text": "증권가는 1분기 영업이익을 3,000.0억원으로 예상했다."}]
    assert [i["text"] for i in result["summary"]["insights"]] == [
        "연합은 증권가가 SKT 1분기 영업이익을 3,000억원으로 예상했다고 밝혔다 [news:a2]."]
    assert result["meta"]["blankedInsights"] == 1


def test_non_evidence_title_matches_whole_title_or_leading_label_only():
    """면책·목차·표지는 제목 전체이거나 앞머리 라벨일 때만 거른다. 낱말 일부가 같은 실적 쪽은 근거로 남긴다."""
    from summary.documents import _non_evidence
    for title in ("Disclaimer", "Contents", "Table of Contents", "목차", "Cover", "표지", "면책 조항", "유의사항",
                  "Disclaimer - 유의사항", "Forward-looking statements"):
        assert _non_evidence(DocUnit("p1", title, "")), title
    for title in ("5G Coverage", "Media & Contents", "Recovery of ARPU", "고객 신뢰회복 1-2", "Contents Business"):
        assert not _non_evidence(DocUnit("p3", title, "무선 매출 2조원")), title


def test_text_money_is_converted_to_eok():
    """#775: 문서·기사 글 속 금액은 억원(소수 첫째 자리, 천 단위 쉼표)으로 바꾼다. 조로 적은 금액, 작은 금액, 금액이 아닌 단위는 그대로 둔다."""
    from summary.expand import text_to_eok
    for raw, want in (
        ("감가상각비 2025 4,592.8십억원, 전년 대비 -18.3%", "감가상각비 2025 45,928.0억원, 전년 대비 -18.3%"),
        ("3천억 원", "3,000.0억원"),
        ("매출 1,234,567백만원", "매출 12,345.7억원"), ("매출 1,234,567천원", "매출 12.3억원"),
        ("자산 1,234,567,890원", "자산 12.3억원"), ("영업손실 -1,234억원으로", "영업손실 -1,234.0억원으로"),
        ("영업이익 2,610.0억원", "영업이익 2,610.0억원"),
    ):
        assert text_to_eok(raw) == want, raw
    for same in ("주당 배당금 2,400원", "요금 5천원", "ARPU 35,000원", "영업이익률 8.7%", "가입자 1,234만명",
                 "2025년 4분기", "1조 9,000억 규모", "5억 달러",
                 # 조로 적은 금액은 그대로 둔다(owner 결정). 뒤의 억원 부분만 따로 바뀌지도 않는다
                 "별도 CAPEX 2조 1,439억원 집행", "매출 26조 4,312억 원", "정보보호에 5년간 1조원을 투자", "1조 5천억원", "0.5조원"):
        assert text_to_eok(same) == same, same


def test_document_money_is_reported_in_eok_and_other_units_are_dropped():
    """#775: 근거 줄·의견 문장의 금액이 억원으로 넘어가고, 확인은 바꾼 값과 대조한다. 원문 단위로 쓴 줄은 지운다."""
    table = {**IR_TABLE, "rows": [["구분", "2025"], ["감가상각비", "4,592.8십억원"]], "row_labels": ["구분", "감가상각비"]}
    doc = PublicDoc(units=[DocUnit("p1", "1쪽", "별도 CAPEX는 2조 1,439억원을 집행했습니다. 주당 배당금은 2,400원입니다. "
                                                  "2026년 CAPEX는 2조원을 넘을 것으로 기대됩니다.", [table])], total_units=1)
    body = ("KT 2025년 감가상각비 45,928.0억원 [doc:51#p1]\n"
            "KT 2025년 감가상각비 4,592.8십억원 [doc:51#p1]\n"   # 원문 단위
            "KT 별도 CAPEX 2조 1,439억원 집행 [doc:51#p1]\n"     # 조로 적은 금액은 글 그대로
            "KT 별도 CAPEX 21,439.0억원 집행 [doc:51#p1]\n"      # 글과 다른 표기
            "KT 주당 배당금 2,400원 [doc:51#p1]")
    result, ev = _run(["ir"], CARDS, body, sources=_sources(public={"51": doc}))
    text = ev["lines"][0]["text"]
    assert "45,928.0억원" in text and "2조 1,439억원" in text and "2,400원" in text
    assert "십억원" not in text and "21,439" not in text
    assert ev["opinionLines"] == [{"cite": "[doc:51#p1]", "text": "2026년 CAPEX는 2조원을 넘을 것으로 기대됩니다."}]
    assert result["summary"]["body"] == ("KT 2025년 감가상각비 45,928.0억원 [doc:51#p1]\n"
                                         "KT 별도 CAPEX 2조 1,439억원 집행 [doc:51#p1]\n"
                                         "KT 주당 배당금 2,400원 [doc:51#p1]")
    assert result["meta"]["blankedSentences"] == 2


def test_money_range_is_converted_as_a_whole_or_left_untouched():
    """리뷰: 범위는 양 끝을 함께 억원으로 바꾸거나 통째로 둔다. 한쪽만 바뀐 표기가 나오지 않는다."""
    from summary.expand import text_to_eok
    for raw, want in (
        ("투자 1,000~2,000백만원", "투자 10.0억원~20.0억원"),        # 앞쪽이 뒤쪽 단위를 물려받는다
        ("10~20십억원", "100.0억원~200.0억원"),
        ("3,000억~4,000억 원", "3,000.0억원~4,000.0억원"),
        ("100억원-200억원", "100.0억원-200.0억원"),
        ("매출 100억원 ~ 200억원", "매출 100.0억원 ~ 200.0억원"),
    ):
        assert text_to_eok(raw) == want, raw
    for same in ("1조~2조원", "1조원~5,000억원", "500억원~1조원",   # 한쪽이 조 표기
                 "1,000-2,000백만원",                              # 붙임표 앞의 단위 없는 숫자는 범위인지 알 수 없다
                 "2,400원~3,000원", "1,000천원~2,000,000천원"):     # 한쪽이 0.1억원에 못 미친다
        assert text_to_eok(same) == same, same
    assert text_to_eok("4Q25-2,400억원") == "4Q25-2,400.0억원"      # 기간 표기 뒤의 붙임표는 범위가 아니다
    assert text_to_eok("2025~2026년 3,000억원") == "2025~2026년 3,000.0억원"


def test_insight_ban_polite_recommendations_and_possibility_forecasts():
    """리뷰: 존댓말 권고("바랍니다", "요구됩니다", "~것이 좋습니다", "~할 대목입니다")와 가능성 전망("~ㄹ 수 있습니다")을 잡고,
    계정 이름·때를 나타내는 말·근거를 가리키는 말은 잡지 않는다."""
    from summary.opinion import insight_ban
    for text in ("현 수준을 유지하시기 바랍니다", "비용 관리가 요구됩니다", "두 수치를 함께 보는 것이 좋습니다",
                 "설비투자 추이는 주시할 대목입니다", "현금흐름은 유념할 부분입니다", "감소세가 이어질 수 있습니다",
                 "이익률이 높아질 수 있습니다", "비용 부담이 될 수 있다", "투자 확대가 필요합니다", "함께 볼 필요가 있습니다"):
        assert insight_ban(text), text
    for text in ("필요자본은 2024년보다 늘었습니다", "필요자금 조달 규모는 같습니다", "1월 만 해도 가입자가 늘었습니다",
                 "두 회사의 차이는 표에서 확인할 수 있습니다", "같은 흐름을 IR 자료에서도 볼 수 있습니다",
                 "늘어난 것은 감가상각비가 줄어든 부분입니다", "영업이익은 2024년보다 늘었습니다"):
        assert not insight_ban(text), text
    assert not insight_ban("회사는 감소세가 이어질 수 있다고 밝혔습니다", doc_cited=True)  # 회사가 밝힌 전망은 풀어 준다
