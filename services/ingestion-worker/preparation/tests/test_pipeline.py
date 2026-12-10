"""업로드 자료 준비(#786). 결과 모양은 ai-contract 2.15, job-shell 확인은 libs/job-shell/tests/test_prepared.py."""
import logging

import pytest

from job_shell.jobs.models import JobType
from job_shell.jobs.pipeline import JobContext, PipelineError
from job_shell.jobs.prepared import PreparedResult
from preparation import pipeline

CTX = JobContext(job_id="j1", as_of_date=None, allowed_document_version_ids=None)
CSV = "항목,2025년,2026년\n설비투자(억원),1200,1500\n인건비(억원),300,320\n합계,1500,1820\n"


class FakeLLM:
    """요약기 대역. 받은 지시문을 남기고 정해진 문장을 돌려준다."""

    model = "test-model"

    def __init__(self, sentences=None, error=None):
        self.sentences, self.error, self.prompts = sentences or [], error, []

    def ask(self, prompt):
        self.prompts.append(prompt)
        if self.error:
            raise self.error
        return self.sentences


def run(tmp_path, content, name="source.csv", llm=None):
    """임시 파일을 만들어 job-shell이 넘기는 모양의 payload로 준비한다."""
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    payload = {"document_id": "1", "document_version_id": "51", "file_storage_key": "uploads/a.csv",
               "title": "2026 설비투자 예산서", "published_date": "2026-03-02", "file_path": str(path)}
    return pipeline.prepare(CTX, payload, summarizer=llm if llm is not None else False)


def test_result_passes_the_job_shell_contract(tmp_path):
    llm = FakeLLM(["2026년 설비투자는 1500억원이다.", "인건비는 320억원이다."])

    result = run(tmp_path, CSV, llm=llm)

    PreparedResult.model_validate(result)
    assert result["summary"] == "2026년 설비투자는 1500억원이다.\n인건비는 320억원이다."
    assert result["summaryVersion"] == "upload-summary-1:test-model"
    assert result["tags"] == []
    assert "2026 설비투자 예산서" in llm.prompts[0] and "source.csv" not in llm.prompts[0]


def test_figures_keep_source_values_in_document_order(tmp_path):
    result = run(tmp_path, CSV)

    assert result["figures"] == [
        {"label": "설비투자(억원)", "value": 1200.0, "unit": "억원", "period": "2025"},
        {"label": "설비투자(억원)", "value": 1500.0, "unit": "억원", "period": "2026"},
        {"label": "인건비(억원)", "value": 300.0, "unit": "억원", "period": "2025"},
        {"label": "인건비(억원)", "value": 320.0, "unit": "억원", "period": "2026"},
    ]   # 합계 행은 파서가 단위를 읽지 못해 빠진다


def test_total_rows_come_first():
    cells = [{"value": 1.0, "unit": "원", "period": "2026", "row_label": "설비투자"},
             {"value": 3.0, "unit": "원", "period": "2026", "row_label": "합계", "is_total": True}]

    assert [f["label"] for f in pipeline.figures({"tables": [{"cells": cells}]})] == ["합계", "설비투자"]


def test_figures_are_capped_and_deduplicated(tmp_path):
    rows = "\n".join(f"항목{i}(원),{i},{i}" for i in range(30))
    result = run(tmp_path, f"항목,2025년,2025년\n{rows}\n")

    assert len(result["figures"]) == pipeline.MAX_FIGURES
    assert len({(f["label"], f["period"]) for f in result["figures"]}) == pipeline.MAX_FIGURES


@pytest.mark.parametrize("cell", [
    {"value": None, "unit": "원", "period": "2026", "row_label": "a"},
    {"value": float("inf"), "unit": "원", "period": "2026", "row_label": "a"},
    {"value": True, "unit": "원", "period": "2026", "row_label": "a"},
    {"value": 1.0, "unit": "", "period": "2026", "row_label": "a"},
    {"value": 1.0, "unit": "원", "period": "current", "row_label": "a"},
    {"value": 1.0, "unit": "원", "period": "2026H1", "row_label": "a"},
    {"value": 1.0, "unit": "원", "period": "2026", "row_label": "", "row_path": []},
])
def test_cells_failing_the_agent_figure_rules_are_skipped(cell):
    assert pipeline.figures({"tables": [{"cells": [cell]}]}) == []


def test_fiscal_year_reads_as_year():
    cell = {"value": 3.0, "unit": "원", "period": "2026FY", "row_label": "매출"}
    assert pipeline.figures({"tables": [{"cells": [cell]}]})[0]["period"] == "2026"


def test_no_api_key_leaves_summary_empty_and_succeeds(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    path = tmp_path / "source.txt"
    path.write_text("설비투자 계획 문서", encoding="utf-8")

    result = pipeline.prepare(CTX, {"title": "t", "file_path": str(path)})

    assert result["summary"] is None and result["summaryVersion"] is None


def test_summary_failure_keeps_the_rest_and_hides_content(tmp_path, caplog):
    caplog.set_level(logging.WARNING)
    result = run(tmp_path, CSV, llm=FakeLLM(error=RuntimeError("설비투자 원문 일부")))

    assert result["summary"] is None and result["summaryVersion"] is None
    assert result["figures"]
    assert "RuntimeError" in caplog.text and "설비투자 원문" not in caplog.text


def test_summary_with_only_unknown_numbers_is_dropped(tmp_path):
    result = run(tmp_path, CSV, llm=FakeLLM(["설비투자는 9999억원이다."]))

    assert result["summary"] is None and result["summaryVersion"] is None


def test_unreadable_file_fails_with_a_safe_message(tmp_path, caplog):
    path = tmp_path / "source.xlsx"
    path.write_bytes(b"not an excel file")

    with pytest.raises(PipelineError) as e:
        pipeline.prepare(CTX, {"title": "t", "file_path": str(path)}, summarizer=False)
    assert e.value.user_message == pipeline.READ_FAILED_MESSAGE
    assert str(tmp_path) not in caplog.text


def test_empty_file_fails(tmp_path):
    with pytest.raises(PipelineError) as e:
        run(tmp_path, "", name="source.txt")
    assert e.value.user_message == pipeline.EMPTY_MESSAGE


def test_register_attaches_document_preparation_only():
    class Registry:
        def __init__(self):
            self.types = []

        def register(self, job_type, fn):
            self.types.append(job_type)

    registry = Registry()
    pipeline.register(registry)
    assert registry.types == [JobType.DOCUMENT_PREPARATION]
