"""애널리스트 Agent ① 입력 준비 단위 테스트(docs/ai/agent-analyst-view.md 2장, 가짜 retrieval)."""

from __future__ import annotations

import asyncio
from datetime import date
from typing import Any

import pytest
from job_shell.jobs.pipeline import DataVersionScope, JobContext, PipelineError

from analyst.input import (
    MAX_CHUNKS,
    NO_FIN_MESSAGE,
    NO_TEXT_MESSAGE,
    build_analyst_input,
    build_company_input,
)
from prediction.pipeline import FinRow, build_fin_grid
from prediction.retrieval import RetrievalError
from prediction.schema import FIN_ACCOUNTS

AS_OF = date(2026, 3, 31)
SKT_IR = "ir:00159023:2025Q4@aaaa1111"
KT_IR = "ir:00190321:2025Q4@bbbb2222"
OLD_IR = "ir:00159023:2024Q4@cccc3333"
DART = "dart:20260318000532@dddd4444"
NEWS_NEW = "aaaaaaaaaaaaaaaa"
NEWS_OLD_ID = "bbbbbbbbbbbbbbbb"
NEWS_OTHER = "cccccccccccccccc"
NEWS_LATE = "dddddddddddddddd"


def _ctx(**kw: Any) -> JobContext:
    keys = {"41": SKT_IR, "52": KT_IR, "43": OLD_IR, "44": DART}
    base: dict[str, Any] = {
        "job_id": "job-input-1", "as_of_date": AS_OF, "allowed_document_version_ids": frozenset({"41", "52", "43", "44", "90"}),
        "data_version": DataVersionScope(id=3, duckdb_path="duckdb/finance-7.duckdb"), "allowed_document_keys": keys}
    return JobContext(**{**base, **kw})


def _allowed() -> list[dict[str, Any]]:
    return [
        {"document_id": "d41", "document_version_id": "41", "role": "EVIDENCE", "company": "SKT",
         "published_date": "2026-02-10", "doc_version": SKT_IR},
        {"document_id": "d52", "document_version_id": "52", "role": "EVIDENCE", "company": "KT",
         "published_date": "2026-02-11", "doc_version": KT_IR},
        {"document_id": "d43", "document_version_id": "43", "role": "EVIDENCE", "company": "SKT",
         "published_date": "2025-02-10", "doc_version": OLD_IR},
        {"document_id": "d44", "document_version_id": "44", "role": "EVIDENCE", "company": "SKT",
         "published_date": "2026-03-18", "doc_version": DART},
        {"document_id": "d90", "document_version_id": "90", "role": "EVIDENCE", "company": "SKT",
         "published_date": "2026-03-01", "doc_version": None},
    ]


def _cards() -> list[dict[str, Any]]:
    return [
        {"id": "c-ir", "kind": "doc", "docId": "d41"},
        {"id": "c-kt", "kind": "doc", "docId": "d52"},
        {"id": "c-news", "kind": "doc", "docId": f"news:{NEWS_OLD_ID}"},
        {"id": "c-news-other", "kind": "doc", "docId": f"news:{NEWS_OTHER}"},
        {"id": "c-news-late", "kind": "doc", "docId": f"news:{NEWS_LATE}"},
        {"id": "c-up", "kind": "doc", "docId": "d90"},
        {"id": "c-dart", "kind": "doc", "docId": "d44"},
        {"id": "c-memo", "kind": "memo"},
        {"id": "c-sum", "kind": "summary"},
        {"id": "c-view", "kind": "analyst_view"},
        {"id": "c-table", "kind": "table", "tableId": "20260318000532:D320000"},
    ]


def _payload(selected: list[str] | None = None, company: str = "SKT") -> dict[str, Any]:
    cards = _cards()
    return {"company": company, "selected_card_ids": selected or [c["id"] for c in cards],
            "allowed_documents": _allowed(), "canvas": {"cards": cards, "links": []}}


def _fin_resp(**kw: Any) -> dict[str, Any]:
    rows = [{"account": a, "quarter": q, "value": 1e11 * (i + 1), "rcept_date": "2026-03-18",
             "cite": f"[20260318000532:D320000#r{i}c{j}]"}
            for j, q in enumerate(("2025Q3", "2025Q4")) for i, a in enumerate(FIN_ACCOUNTS)]
    return {"rows": rows, **kw}


class FakeCall:
    def __init__(self, **over: Any) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.over = over
        self.price = over.get("price", {
            "data_version_id": 3, "corp_code": "00159023",
            "current_price": {"value": 52300.0, "unit": "원", "date": "2026-03-31"},
            "stock": [{"date": "2026-03-30", "close": 52000.0}, {"date": "2026-03-31", "close": 52300.0}],
            "kospi": [{"date": "2026-03-30", "close": 2700.0}, {"date": "2026-03-31", "close": 2710.0}]})
        self.sentences = over.get("sentences", ["B2B 매출이 전년보다 늘었다.", "AI 데이터센터 투자를 확대한다."])

    async def __call__(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((name, args))
        if name in self.over and isinstance(self.over[name], Exception):
            raise self.over[name]
        if name == "query_financials":
            return self.over.get("fin", _fin_resp())
        if name == "get_price_history":
            return self.price
        if name == "list_document_units":
            return {"units": [{"unit_id": "p1", "title": "1쪽", "page": 1}, {"unit_id": "p2", "title": "2쪽", "page": 2}]}
        if name == "get_document_unit":
            vid, unit = args["document_version_id"], args["unit_id"]
            if unit == "p1":
                marks = f"[원문 표 {vid}#t1] 연결손익계산서\n[VLM 판독, 확인 필요] [원문 표 {vid}#vp4-1-1] 영업이익 표"
                return {"text": "\n".join(self.sentences) + "\n" + marks, "table_ids": [f"{vid}#t1"], "truncated": False,
                        "next_start_char": None}
            return {"text": "2쪽 영업이익은 증가했다.", "table_ids": [], "truncated": False, "next_start_char": None}
        if name == "get_document_table":
            return {"doc_type": "IR", "published_date": "2026-02-10", "cite": "[doc:41]", "unit": "억원",
                    "row_labels": ["구분", "영업이익"], "rows": [["구분", "4Q25"], ["영업이익", "4,820"]], "cells": []}
        if name == "get_news_articles":
            by_id = {
                NEWS_OLD_ID: {"article_id": NEWS_NEW, "title": "SKT 해킹 여파 영업이익 감소", "publisher": "언론사",
                              "published_date": "2026-03-10", "url": None, "description": None, "body_text": None,
                              "corp_codes": ["00159023"], "cite": f"[news:{NEWS_NEW}]",
                              "requested_ids": [NEWS_OLD_ID]},
                NEWS_OTHER: {"article_id": NEWS_OTHER, "title": "KT 요금 인하 발표", "publisher": "언론사",
                             "published_date": "2026-03-12", "url": None, "description": None, "body_text": None,
                             "corp_codes": ["00190321"], "cite": f"[news:{NEWS_OTHER}]", "requested_ids": [NEWS_OTHER]},
            }
            found = [by_id[i] for i in args["article_ids"] if i in by_id]
            return {"data_version_id": 3, "articles": found,
                    "missing": [i for i in args["article_ids"] if i not in by_id]}
        if name == "search_news" and "recent_news" in self.over:
            return {"data_version_id": 3, "articles": self.over["recent_news"]}
        if name == "search_news":
            return {"data_version_id": 3, "articles": [
                {"article_id": "eeeeeeeeeeeeeeee", "title": "SKT 신규 요금제 출시", "publisher": "언론사",
                 "published_date": "2026-03-20", "url": None, "description": None, "image_url": None, "matched": 0,
                 "cite": "[news:eeeeeeeeeeeeeeee]"}]}
        raise AssertionError(name)


class FakeClient:
    def __init__(self, call: FakeCall) -> None:
        self.call = call

    def run(self, ctx: JobContext, work):
        return asyncio.run(work(self.call))


def _run_cards(call: FakeCall | None = None, payload: dict[str, Any] | None = None, ctx: JobContext | None = None):
    call = call or FakeCall()
    return build_analyst_input(ctx or _ctx(), payload or _payload(), FakeClient(call)), call


def _skip(ai) -> dict[str, str]:
    return {s["cardId"]: s["reason"] for s in ai.skipped}


def test_card_path_builds_model_input_from_selected_cards():
    ai, _ = _run_cards()

    kinds = {c.source_type for c in ai.inp.input_2_chunks}
    texts = {c.text for c in ai.inp.input_2_chunks}
    assert kinds == {"IR", "IR_TABLE", "NEWS"}
    assert {"B2B 매출이 전년보다 늘었다.", "영업이익", "SKT 해킹 여파 영업이익 감소"} <= texts
    assert ai.inp.stock_code == "017670" and ai.inp.as_of_date == AS_OF
    assert ai.inp.input_1_dashboard.quarters == ["2025Q3", "2025Q4"]
    assert ai.inp.lever.mode == "AUTO" and ai.inp.lever.angle_weights is None
    assert ai.inp.input_1_dashboard.current_price is None
    assert ai.inp.prev_report is None and ai.inp.input_1_dashboard.prelim is None


def test_table_placeholders_are_not_model_sentences():
    ai, _ = _run_cards()

    assert not any("원문 표" in c.text or "VLM" in c.text for c in ai.inp.input_2_chunks)
    assert "원문 표" not in ai.evidence["[doc:41]"]["text"]


def test_price_history_and_current_price_come_from_the_tool():
    ai, call = _run_cards()

    assert ai.current_price == {"value": 52300.0, "unit": "원", "date": "2026-03-31"}
    assert [p.close for p in ai.inp.price_history.stock] == [52000.0, 52300.0]
    assert [p.close for p in ai.inp.price_history.kospi] == [2700.0, 2710.0]
    assert all(p.foreign_ratio is None for p in ai.inp.price_history.stock)
    assert ("get_price_history", {"corp_code": "00159023", "days": 121}) in call.calls


def test_fixed_company_keeps_its_table_industry_code_over_the_version():
    call = FakeCall()
    call.price = {**call.price, "induty_code": "61299"}

    ai, _ = _run_cards(call)

    assert ai.inp.induty_code == "61220"


def test_missing_price_leaves_current_price_none():
    empty = {"data_version_id": 3, "corp_code": "00159023", "current_price": None, "stock": [], "kospi": []}

    ai, _ = _run_cards(FakeCall(price=empty))

    assert ai.current_price is None and ai.inp.price_history is None


def test_price_after_as_of_is_dropped():
    late = {"current_price": {"value": 1.0, "unit": "원", "date": "2026-04-01"}, "stock": [], "kospi": []}

    ai, _ = _run_cards(FakeCall(price=late))

    assert ai.current_price is None


def test_skipped_cards_carry_reasons():
    ai, _ = _run_cards()

    assert _skip(ai) == {
        "c-up": "UPLOAD_NOT_USED", "c-dart": "UNSUPPORTED_KIND", "c-memo": "MEMO_NOT_USED",
        "c-sum": "SUMMARY_NOT_SUPPORTED", "c-view": "ANALYST_VIEW_NOT_SUPPORTED", "c-table": "UNSUPPORTED_KIND",
        "c-news-late": "NEWS_NOT_FOUND"}


def test_unknown_not_allowed_and_late_cards_are_skipped():
    payload = _payload(["nope", "c-ir"])
    payload["canvas"]["cards"].append({"id": "c-x", "kind": "doc", "docId": "unknown-doc"})
    payload["canvas"]["cards"].append({"id": "c-late", "kind": "doc", "docId": "d-late"})
    payload["allowed_documents"].append({"document_id": "d-late", "document_version_id": "41", "role": "EVIDENCE",
                                         "company": "SKT", "published_date": "2026-05-01", "doc_version": SKT_IR})
    payload["selected_card_ids"] = ["nope", "c-x", "c-late", "c-ir"]

    ai, _ = _run_cards(payload=payload)

    assert _skip(ai) == {"nope": "CARD_NOT_FOUND", "c-x": "DOC_NOT_ALLOWED", "c-late": "DOC_AFTER_AS_OF"}


def test_other_company_cards_stay_out_of_the_model_but_in_evidence():
    ai, _ = _run_cards()

    model_cites = {ai.chunks[c.chunk_id]["cite"] for c in ai.inp.input_2_chunks}
    assert "[doc:52]" not in model_cites and f"[news:{NEWS_OTHER}]" not in model_cites
    assert ai.evidence["[doc:52]"]["company"] == "KT" and ai.evidence["[doc:52]"]["cardId"] == "c-kt"
    assert ai.evidence[f"[news:{NEWS_OTHER}]"]["company"] == "KT"
    assert {"c-kt", "c-news-other"} <= set(ai.used_card_ids)


def test_evidence_lines_have_card_company_source_and_date():
    ai, _ = _run_cards()

    ir = ai.evidence["[doc:41]"]
    assert ir["cardId"] == "c-ir" and ir["company"] == "SKT" and ir["source"] == "IR" and ir["publishedDate"] == "2026-02-10"
    assert "B2B 매출이 전년보다 늘었다." in ir["text"] and "영업이익" in ir["text"] and "4,820" in ir["text"]
    news = ai.evidence[f"[news:{NEWS_OLD_ID}]"]
    assert news["cardId"] == "c-news" and news["source"] == "뉴스" and news["text"] == "SKT 해킹 여파 영업이익 감소"
    assert set(ir) == {"cite", "cardId", "company", "source", "publishedDate", "text"}


def test_alias_news_card_keeps_the_card_news_id_as_cite():
    ai, _ = _run_cards()

    assert f"[news:{NEWS_OLD_ID}]" in ai.evidence and f"[news:{NEWS_NEW}]" not in ai.evidence
    assert ai.evidence[f"[news:{NEWS_OLD_ID}]"]["cardId"] == "c-news"
    assert any(v["cite"] == f"[news:{NEWS_OLD_ID}]" for v in ai.chunks.values())


def test_chunk_map_points_back_to_card_and_cite():
    ai, _ = _run_cards()

    ids = [c.chunk_id for c in ai.inp.input_2_chunks]
    assert set(ai.chunks) == set(ids) and len(ids) == len(set(ids))
    assert all(set(v) == {"cite", "cardId", "text"} for v in ai.chunks.values())
    assert {v["cardId"] for v in ai.chunks.values()} == {"c-ir", "c-news"}


def test_used_card_ids_keep_the_selection_order():
    ai, _ = _run_cards()

    assert ai.used_card_ids == ["c-ir", "c-kt", "c-news", "c-news-other"]


def test_sentences_over_the_cap_go_to_evidence_only():
    many = [f"IR 문장 {i}번은 매출이 늘었다는 내용이다." for i in range(MAX_CHUNKS + 20)]

    ai, _ = _run_cards(FakeCall(sentences=many), _payload(["c-ir"]))

    assert len(ai.inp.input_2_chunks) == MAX_CHUNKS
    assert any("나머지는 요약 근거로만" in w for w in ai.warnings)
    assert all(s in ai.evidence["[doc:41]"]["text"] for s in many[:5])


def test_no_model_sentence_fails():
    with pytest.raises(PipelineError) as e:
        _run_cards(payload=_payload(["c-kt", "c-memo"]))

    assert str(e.value) == NO_TEXT_MESSAGE


def test_news_after_as_of_is_skipped_and_not_used():
    ai, _ = _run_cards(payload=_payload(["c-ir", "c-news-late"]))

    assert _skip(ai) == {"c-news-late": "NEWS_NOT_FOUND"}
    assert all(not k.startswith("[news:") for k in ai.evidence)


def test_financial_grid_is_the_last_twelve_quarters_and_filters_after_as_of():
    rows = [{"account": "revenue", "quarter": f"{2022 + i // 4}Q{i % 4 + 1}", "value": float(i + 1),
             "rcept_date": "2026-03-18", "cite": None} for i in range(16)]
    rows.append({"account": "revenue", "quarter": "2026Q1", "value": 9.0, "rcept_date": "2026-04-30", "cite": None})

    ai, _ = _run_cards(FakeCall(fin={"rows": rows}), _payload(["c-ir"]))

    assert len(ai.inp.input_1_dashboard.quarters) == 12 and ai.inp.input_1_dashboard.quarters[-1] == "2025Q4"
    assert any("기준 시점 이후 공시된 재무 수치 1칸" in w for w in ai.warnings)


def test_no_financials_fails_instead_of_filling_in():
    with pytest.raises(PipelineError) as e:
        _run_cards(FakeCall(fin={"rows": []}), _payload(["c-ir"]))

    assert str(e.value) == NO_FIN_MESSAGE


def test_no_data_version_fails():
    with pytest.raises(PipelineError):
        _run_cards(ctx=_ctx(data_version=None))


def test_retrieval_failure_is_a_pipeline_error():
    from prediction.retrieval import RetrievalClient

    class Down(RetrievalClient):
        def run(self, ctx, work):
            raise RetrievalError("UNAVAILABLE", "연결 실패")

    with pytest.raises(PipelineError):
        build_analyst_input(_ctx(), _payload(["c-ir"]), Down("http://x", "k"))


def test_company_path_collects_target_ir_docs_and_recent_news():
    call = FakeCall()
    payload = {"company": "SKT", "year": 2026, "allowed_documents": _allowed()}

    ai = build_company_input(_ctx(), payload, FakeClient(call))

    cites = {ai.chunks[c.chunk_id]["cite"] for c in ai.inp.input_2_chunks}
    assert cites == {"[doc:41]", "[doc:43]", "[news:eeeeeeeeeeeeeeee]"}
    assert ai.skipped == [] and ai.used_card_ids == [] and all(v["cardId"] is None for v in ai.chunks.values())
    search = [a for n, a in call.calls if n == "search_news"]
    assert search == [{"corp_code": "00159023", "limit": 30, "date_from": "2025-03-31"}]
    assert all("keywords" not in a for a in search)
    docs_read = {a["document_version_id"] for n, a in call.calls if n == "list_document_units"}
    assert docs_read == {"41", "43"}
    assert ai.current_price["value"] == 52300.0


def test_company_path_adds_filing_values_as_evidence_only():
    payload = {"company": "SKT", "year": 2026, "allowed_documents": _allowed()}

    ai = build_company_input(_ctx(), payload, FakeClient(FakeCall()))

    fin = {c: line for c, line in ai.evidence.items() if line["source"] == "공시"}
    assert fin["[20260318000532:D320000#r0c1]"]["text"] == "매출액 2025Q4 누계 100.0십억원"
    assert fin["[20260318000532:D320000#r0c1]"]["publishedDate"] == "2026-03-18"
    assert len(fin) == len(FIN_ACCOUNTS) and all(c.endswith("c1]") for c in fin)
    model_cites = {ai.chunks[c.chunk_id]["cite"] for c in ai.inp.input_2_chunks}
    assert not model_cites & set(fin)


def test_company_path_without_target_text_fails():
    payload = {"company": "KT", "year": 2026, "allowed_documents": [d for d in _allowed() if d["company"] == "SKT"]}

    with pytest.raises(PipelineError) as e:
        build_company_input(_ctx(), payload, FakeClient(FakeCall(recent_news=[])))

    assert str(e.value) == NO_TEXT_MESSAGE


def test_build_fin_grid_standalone():
    rows = [FinRow(account="revenue", period="2025Q4", value=1.0, cite=None, published_date=date(2026, 2, 1)),
            FinRow(account="revenue", period="2025Q4", value=2.0, cite=None, published_date=date(2026, 3, 1)),
            FinRow(account="revenue", period="2025Q4", value=3.0, cite=None, published_date=date(2026, 4, 9))]

    grid = build_fin_grid(rows, AS_OF)

    assert grid.fin_grid["revenue"] == [2.0] and grid.periods == ["2025Q4"]
    assert grid.fin_grid["op_income"] == [None] and len(grid.warnings) == 1
    with pytest.raises(PipelineError):
        build_fin_grid([], AS_OF, "비었습니다")
