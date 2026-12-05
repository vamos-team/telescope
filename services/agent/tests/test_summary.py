"""AI 정리(SUMMARY) 에이전트 단위 테스트(docs/ai/agent-summary.md 11장)."""

from __future__ import annotations

import json
from datetime import date
from typing import Any

import pytest
from analysis.sources import CardSkipped, DocFigure, DocInfo, TableCell
from job_shell.jobs.pipeline import DataVersionScope, JobContext, PipelineError

from summary.expand import EMPTY_EVIDENCE_MESSAGE, TOO_MANY_LINES_MESSAGE, SummarySources
from summary.pipeline import summarize
from summary.verify import EMPTY_AFTER_VERIFY_MESSAGE


def _ctx(*, as_of: date = date(2026, 3, 31), allowed_versions: tuple[str, ...] = ("41",)) -> JobContext:
    return JobContext(
        job_id="job-sum-1",
        as_of_date=as_of,
        allowed_document_version_ids=frozenset(allowed_versions),
        data_version=DataVersionScope(id=3, duckdb_path="duckdb/finance-7.duckdb"),
    )


def _sample_cells() -> dict[str, list[TableCell]]:
    return {
        "20260318000532:D320000": [
            TableCell(
                row=5, col=0, label="감가상각비", tag="dep", company="SKT",
                period="2025Q4", value=590.7, unit="십억원", basis="연결",
                published_date=date(2026, 3, 18), months=3,
            ),
            TableCell(
                row=5, col=1, label="감가상각비", tag="dep", company="SKT",
                period="2024Q4", value=620.0, unit="십억원", basis="연결",
                published_date=date(2025, 3, 19), months=3,
            ),
            # 누적(12개월) 열 — months가 달라 3개월 열과 증감 계산되면 안 됨
            TableCell(
                row=5, col=2, label="감가상각비", tag="dep", company="SKT",
                period="2025Q4", value=2400.0, unit="십억원", basis="연결",
                published_date=date(2026, 3, 18), months=12,
            ),
            # 기준 시점(2026-03-31) 이후 공시 — 필터링 대상
            TableCell(
                row=6, col=0, label="영업이익", tag="op", company="SKT",
                period="2026Q1", value=510.0, unit="십억원", basis="연결",
                published_date=date(2026, 5, 15), months=3,
            ),
        ],
        "20260319000111:D320000": [
            TableCell(
                row=5, col=0, label="감가상각비", tag="dep", company="KT",
                period="2025Q4", value=420.3, unit="십억원", basis="연결",
                published_date=date(2026, 3, 19), months=3,
            ),
        ],
    }


def _sources(cells_by_table: dict[str, list[TableCell]] | None = None, docs: dict[str, DocInfo] | None = None) -> SummarySources:
    table_map = cells_by_table if cells_by_table is not None else _sample_cells()
    doc_map = docs if docs is not None else {
        "41": DocInfo(
            title="SKT 4Q25 IR 자료",
            source="IR",
            company="SKT",
            summary="5G 투자 사이클 종료로 감가상각비가 점진적으로 안정화되고 있습니다.",
            figures=[DocFigure(label="연간 CapEx", value=1900.0, unit="십억원", period="2025")],
            tags=["capex"],
        )
    }

    def fetch_table(ctx: JobContext, dv: dict[str, Any], card: dict[str, Any]) -> list[TableCell]:
        return list(table_map.get(card["tableId"], []))

    def fetch_doc(ctx: JobContext, doc: dict[str, Any], card: dict[str, Any]) -> DocInfo | None:
        return doc_map.get(doc["document_version_id"])

    return SummarySources(tables=fetch_table, doc_card=fetch_doc)


def _base_payload(*, selected: list[str], cards: list[dict[str, Any]], prompt: str = "감가상각비 추이를 요점으로 정리해 줘") -> dict[str, Any]:
    return {
        "summary_run_id": "31",
        "user_prompt": prompt,
        "selected_card_ids": selected,
        "data_version": {"id": 3, "duckdbPath": "duckdb/finance-7.duckdb"},
        "allowed_documents": [
            {
                "document_id": "17",
                "document_version_id": "41",
                "role": "EVIDENCE",
                "company": "SKT",
                "published_date": "2026-02-10",
            }
        ],
        "canvas": {
            "canvasId": 5,
            "lastSeq": 120,
            "quarter": "2026년 1분기",
            "cards": cards,
            "links": [],
        },
    }


def test_result_shape_and_prompt_isolation():
    """계약 7.3 결과 모양과 <user_request> 분리, 고르지 않은 카드 배제를 확인한다."""
    seen_messages: list[list[dict[str, str]]] = []

    def fake_llm(messages: list[dict[str, str]], schema: dict[str, Any]) -> dict[str, Any]:
        seen_messages.append(messages)
        return {
            "title": "SKT 감가상각비 추이 요점",
            "body": (
                "- SKT 4Q25 감가상각비는 590.7십억원으로 4Q24 620.0십억원 대비 29.3십억원 감소했습니다 "
                "[20260318000532:D320000#r5c0].\n"
                "- IR 자료에 따르면 5G 투자 사이클 종료로 안정화되고 있습니다 [doc:41]."
            ),
            "usedCites": ["[20260318000532:D320000#r5c0]", "[doc:41]"],
        }

    cards = [
        {"id": "c-skt", "kind": "table", "tableId": "20260318000532:D320000", "rows": [5, 6], "cols": [0, 1], "vcol": 0},
        {"id": "c-doc", "kind": "doc", "docId": "17"},
        # 고르지 않은 카드 — LLM 입력에 들어가면 안 됨
        {"id": "c-kt-unselected", "kind": "table", "tableId": "20260319000111:D320000", "rows": [5], "cols": [0]},
    ]
    payload = _base_payload(selected=["c-skt", "c-doc"], cards=cards, prompt="예산 회의용 요점으로 정리")

    result = summarize(_ctx(), payload, sources=_sources(), llm=fake_llm)

    assert result["schemaVersion"] == 1
    assert result["summary"]["title"] == "SKT 감가상각비 추이 요점"
    assert len(result["summary"]["cites"]) == 2
    assert result["summary"]["cites"][0] == {
        "cite": "[20260318000532:D320000#r5c0]",
        "cardId": "c-skt",
        "label": "SKT 감가상각비 590.7십억원",
        "source": "공시",
        "publishedDate": "2026-03-18",
    }
    assert result["meta"]["usedCardIds"] == ["c-skt", "c-doc"]
    assert result["meta"]["expandedSourceCardIds"] == []
    assert result["meta"]["droppedCites"] == 0
    assert result["meta"]["blankedSentences"] == 0
    assert result["meta"]["dataVersionId"] == 3

    # 사용자 메시지 구조 확인: <evidence>와 <user_request> 분리, 미선택 KT 카드 및 기준일 이후 행(r6c0) 배제
    user_msg = seen_messages[0][1]["content"]
    assert "<user_request>\n예산 회의용 요점으로 정리\n</user_request>" in user_msg
    evidence_str = user_msg.split("<evidence>\n", 1)[1].split("\n</evidence>", 1)[0]
    evidence = json.loads(evidence_str)
    cites_in_input = {ln["cite"] for ln in evidence["lines"]}
    assert "[20260318000532:D320000#r5c0]" in cites_in_input
    assert "[20260318000532:D320000#r6c0]" not in cites_in_input  # 기준 시점 이후
    assert "[20260319000111:D320000#r5c0]" not in cites_in_input  # 고르지 않은 카드


def test_compare_expands_source_tables_and_computes_company_diff():
    """compare 카드를 고르면 원본 표를 펼치고 회사 간 차이 facts를 계산하며 expandedSourceCardIds에 남긴다."""
    captured: dict[str, Any] = {}

    def fake_llm(messages: list[dict[str, str]], schema: dict[str, Any]) -> dict[str, Any]:
        evidence_str = messages[1]["content"].split("<evidence>\n", 1)[1].split("\n</evidence>", 1)[0]
        captured["evidence"] = json.loads(evidence_str)
        return {
            "title": "SKT·KT 감가상각비 비교",
            "body": (
                "- 4Q25 감가상각비는 SKT 590.7십억원, KT 420.3십억원으로 차이는 170.4십억원입니다 "
                "[20260319000111:D320000#r5c0]."
            ),
            "usedCites": ["[20260319000111:D320000#r5c0]"],
        }

    cards = [
        {"id": "t-skt", "kind": "table", "tableId": "20260318000532:D320000", "rows": [5], "cols": [0]},
        {"id": "t-kt", "kind": "table", "tableId": "20260319000111:D320000", "rows": [5], "cols": [0]},
        {"id": "cmp-1", "kind": "compare", "sources": ["t-skt", "t-kt"]},
        {"id": "dash-1", "kind": "dash", "panel": "opm"},
        {"id": "sum-prev", "kind": "summary", "summaryRunId": "10"},
    ]
    payload = _base_payload(selected=["cmp-1", "dash-1", "sum-prev"], cards=cards)

    result = summarize(_ctx(), payload, sources=_sources(), llm=fake_llm)

    assert result["meta"]["usedCardIds"] == ["cmp-1"]
    assert result["meta"]["expandedSourceCardIds"] == ["t-skt", "t-kt"]
    assert result["meta"]["skippedCards"] == [
        {"cardId": "dash-1", "reason": "DASH_NOT_SUPPORTED"},
        {"cardId": "sum-prev", "reason": "SUMMARY_NOT_SUPPORTED"},
    ]
    assert any("170.4십억원" in f["text"] for f in captured["evidence"]["facts"])


def test_compute_does_not_mix_different_month_lengths():
    """3개월 열과 12개월 누적 열은 증감 계산에 섞이지 않는다."""
    captured: dict[str, Any] = {}

    def fake_llm(messages: list[dict[str, str]], schema: dict[str, Any]) -> dict[str, Any]:
        evidence_str = messages[1]["content"].split("<evidence>\n", 1)[1].split("\n</evidence>", 1)[0]
        captured["evidence"] = json.loads(evidence_str)
        return {
            "title": "SKT 감가상각비",
            "body": "- SKT 4Q25 감가상각비는 590.7십억원입니다 [20260318000532:D320000#r5c0].",
            "usedCites": ["[20260318000532:D320000#r5c0]"],
        }

    # col 0(3개월)과 col 2(12개월 누적)만 선택 — 기간 길이가 달라 증감 계산 없어야 함
    cards = [
        {"id": "c-skt", "kind": "table", "tableId": "20260318000532:D320000", "rows": [5], "cols": [0, 2], "vcol": 0},
    ]
    payload = _base_payload(selected=["c-skt"], cards=cards)
    summarize(_ctx(), payload, sources=_sources(), llm=fake_llm)

    assert captured["evidence"]["facts"] == []


def test_verify_drops_fake_cite_blanks_bad_sentence_and_handles_markdown_and_memo():
    """지어낸 cite 제거, 틀린 숫자 문장만 제거, 마크다운 번호/헤더 보존, (메모) 숫자 허용을 검증한다."""

    def fake_llm(messages: list[dict[str, str]], schema: dict[str, Any]) -> dict[str, Any]:
        return {
            "title": "SKT 감가상각비 정리",
            "body": (
                "## 1. 주요 지표\n"
                "1. 2026년 1분기 기준 SKT 4Q25 감가상각비는 590.7십억원입니다 [20260318000532:D320000#r5c0] [fake:999].\n"
                "2. SKT 감가상각비가 999.9십억원으로 급증했습니다 [20260318000532:D320000#r5c0].\n"
                "- 목표 예산 한도는 500십억원으로 검토합니다 (메모).\n"
                "- 공시 기준 목표 예산은 500십억원입니다 [20260318000532:D320000#r5c0]."
            ),
            "usedCites": ["[20260318000532:D320000#r5c0]", "[fake:999]"],
        }

    cards = [
        {"id": "c-skt", "kind": "table", "tableId": "20260318000532:D320000", "rows": [5], "cols": [0]},
        {"id": "c-memo", "kind": "memo", "text": "목표 예산 한도는 500십억원으로 설정"},
    ]
    payload = _base_payload(selected=["c-skt", "c-memo"], cards=cards)

    result = summarize(_ctx(), payload, sources=_sources(), llm=fake_llm)
    body = result["summary"]["body"]

    assert "## 1. 주요 지표" in body
    assert "590.7십억원" in body
    assert "[fake:999]" not in body
    assert "999.9십억원" not in body  # 틀린 숫자 문장 제거
    assert "목표 예산 한도는 500십억원으로 검토합니다 (메모)." in body  # (메모) 문장은 메모 숫자 허용
    assert "공시 기준 목표 예산은 500십억원입니다" not in body  # 사실 문장은 메모 숫자 불허
    assert result["meta"]["droppedCites"] == 1
    assert result["meta"]["blankedSentences"] == 2


def test_error_conditions_and_llm_retry():
    """빈 근거, 상한 초과, 전부 지워짐 PipelineError와 LLM 형식 오류 1회 재시도를 검증한다."""
    # 1. 빈 근거 (dash만 선택)
    payload_empty = _base_payload(selected=["dash-1"], cards=[{"id": "dash-1", "kind": "dash", "panel": "opm"}])
    with pytest.raises(PipelineError) as e1:
        summarize(_ctx(), payload_empty, sources=_sources(), llm=lambda m, s: {})
    assert e1.value.user_message == EMPTY_EVIDENCE_MESSAGE

    # 2. 근거 줄 상한 초과
    cards = [{"id": "c-skt", "kind": "table", "tableId": "20260318000532:D320000", "rows": [5], "cols": [0, 1]}]
    payload_many = _base_payload(selected=["c-skt"], cards=cards)
    with pytest.raises(PipelineError) as e2:
        summarize(_ctx(), payload_many, sources=_sources(), llm=lambda m, s: {}, max_lines=1)
    assert e2.value.user_message == TOO_MANY_LINES_MESSAGE

    # 3. 검증 후 본문이 모두 지워짐
    with pytest.raises(PipelineError) as e3:
        summarize(
            _ctx(),
            payload_many,
            sources=_sources(),
            llm=lambda m, s: {"title": "요약", "body": "근거 없는 888.8십억원입니다.", "usedCites": []},
        )
    assert e3.value.user_message == EMPTY_AFTER_VERIFY_MESSAGE

    # 4. LLM 스키마 오류 시 1회 재시도 후 성공
    calls = {"n": 0}

    def flaky_llm(messages: list[dict[str, str]], schema: dict[str, Any]) -> Any:
        calls["n"] += 1
        if calls["n"] == 1:
            return {"title": ""}  # body 누락 + title 빈 값
        return {
            "title": "SKT 감가상각비",
            "body": "- SKT 4Q25 감가상각비는 590.7십억원입니다 [20260318000532:D320000#r5c0].",
            "usedCites": ["[20260318000532:D320000#r5c0]"],
        }

    res = summarize(_ctx(), payload_many, sources=_sources(), llm=flaky_llm)
    assert calls["n"] == 2
    assert "590.7십억원" in res["summary"]["body"]


def test_verify_blocks_mismatched_period_and_compute_uses_raw_values():
    """#364 기간 불일치 문장을 차단하고, #434 반올림 전 원본값(raw)으로 증감률을 정확히 계산한다."""
    captured: dict[str, Any] = {}
    small_cells = {
        "20260318000532:D320000": [
            # 원 단위 140,000,000 → 160,000,000 (십억원 반올림 시 0.1 → 0.2로 100% 왜곡되지만 원본값은 +14.3%)
            TableCell(
                row=1, col=0, label="기타비용", tag="etc", company="SKT",
                period="2025Q4", value=160_000_000.0, unit="원", basis="연결",
                published_date=date(2026, 3, 18), months=3,
            ),
            TableCell(
                row=1, col=1, label="기타비용", tag="etc", company="SKT",
                period="2024Q4", value=140_000_000.0, unit="원", basis="연결",
                published_date=date(2025, 3, 19), months=3,
            ),
        ]
    }

    def fake_llm(messages: list[dict[str, str]], schema: dict[str, Any]) -> dict[str, Any]:
        evidence_str = messages[1]["content"].split("<evidence>\n", 1)[1].split("\n</evidence>", 1)[0]
        captured["evidence"] = json.loads(evidence_str)
        return {
            "title": "기타비용 추이",
            "body": (
                "- SKT 4Q25 기타비용은 0.2십억원으로 전년 대비 +14.3% 증가했습니다 [20260318000532:D320000#r1c0].\n"
                "- SKT 4Q24 기타비용은 0.2십억원입니다 [20260318000532:D320000#r1c0]."
            ),
            "usedCites": ["[20260318000532:D320000#r1c0]"],
        }

    cards = [{"id": "c-small", "kind": "table", "tableId": "20260318000532:D320000", "rows": [1], "cols": [0, 1], "vcol": 0}]
    payload = _base_payload(selected=["c-small"], cards=cards)

    result = summarize(_ctx(), payload, sources=_sources(cells_by_table=small_cells), llm=fake_llm)
    # 원본값 기반 +14.3% 계산 확인
    assert any("+14.3%" in f["text"] for f in captured["evidence"]["facts"])
    # 4Q25 값(0.2십억원)은 통과, 4Q24로 기간을 바꿔치기한 문장은 차단
    assert "4Q25 기타비용은 0.2십억원" in result["summary"]["body"]
    assert "4Q24 기타비용은 0.2십억원" not in result["summary"]["body"]
    assert result["meta"]["blankedSentences"] == 1


def test_doc_card_skipped_index_and_skipped_figures_warning():
    """doc_card의 CardSkipped 처리, DocFigure.index 보존, skipped_figures 경고를 확인한다."""

    def fetch_doc(ctx: JobContext, doc: dict[str, Any], card: dict[str, Any]) -> DocInfo | None:
        if card["id"] == "d-skip":
            raise CardSkipped("UPLOAD_NOT_READY")
        return DocInfo(
            title="예산안 문서",
            source="사내 자료",
            company="SKT",
            summary="네트워크 투자 계획 요약",
            figures=[DocFigure(label="투자 예산", value=300.0, unit="십억원", period="2026", index=2)],
            skipped_figures=1,
        )

    def fake_llm(messages: list[dict[str, str]], schema: dict[str, Any]) -> dict[str, Any]:
        return {
            "title": "예산안 요약",
            "body": "- 2026년 투자 예산은 300.0십억원입니다 [doc:41#f2].",
            "usedCites": ["[doc:41#f2]"],
        }

    payload = _base_payload(
        selected=["d-ok", "d-skip"],
        cards=[
            {"id": "d-ok", "kind": "doc", "docId": "17"},
            {"id": "d-skip", "kind": "doc", "docId": "18"},
        ],
    )
    payload["allowed_documents"].append(
        {"document_id": "18", "document_version_id": "42", "role": "EVIDENCE", "company": "SKT", "published_date": "2026-02-11"}
    )
    ctx = _ctx(allowed_versions=("41", "42"))
    sources = SummarySources(tables=lambda c, dv, card: [], doc_card=fetch_doc)

    result = summarize(ctx, payload, sources=sources, llm=fake_llm)
    assert result["summary"]["cites"][0]["cite"] == "[doc:41#f2]"
    assert result["meta"]["skippedCards"] == [{"cardId": "d-skip", "reason": "UPLOAD_NOT_READY"}]
    assert any("수치 1개" in w for w in result["meta"]["warnings"])

