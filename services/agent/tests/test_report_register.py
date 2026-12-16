"""보고서 에이전트 등록(report/register.py). 외부 연결 없이 설정 확인과 등록만 본다."""

from enum import StrEnum

import pytest
from job_shell.jobs.models import JobType
from job_shell.jobs.registry import PipelineRegistry

from report import register as reg

ENV = {"RETRIEVAL_SERVICE_BASE_URL": "http://retrieval:8000", "INTERNAL_API_KEY": "k", "OPENAI_API_KEY": "sk-test"}


class _NoReport(StrEnum):  # #830 이전 job-shell의 모양
    SUMMARY = "summary"


class FakeModelClient:
    def predict(self, inp):  # pragma: no cover - 등록만 본다
        raise AssertionError


@pytest.fixture
def env(monkeypatch):
    for k in ("REPORT_LLM_MODEL", "REPORT_LLM_TIMEOUT_SECONDS"):
        monkeypatch.delenv(k, raising=False)
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    return monkeypatch


def test_register_skips_without_job_type(env):
    env.setattr(reg, "JobType", _NoReport)
    env.delenv("OPENAI_API_KEY")  # 붙이지 않을 때는 설정도 읽지 않는다
    assert reg.register(PipelineRegistry(), None, FakeModelClient()) is False


def test_register_attaches_report(env):
    registry = PipelineRegistry()
    assert reg.register(registry, None, FakeModelClient()) is True
    assert registry.supports(JobType.REPORT)


def test_register_without_llm_key_still_starts(env):
    """키가 없어도 붙는다(#988). 관리자 AI 설정이 실린 작업만 돈다."""
    env.delenv("OPENAI_API_KEY")
    assert reg.register(PipelineRegistry(), None, FakeModelClient()) is (hasattr(reg.JobType, "REPORT"))


def test_model_settings(env):
    assert reg.report_model() == "gpt-6.2-sol"
    env.setenv("REPORT_LLM_MODEL", "m-report")
    assert reg.report_model() == "m-report"
    env.setenv("REPORT_LLM_TIMEOUT_SECONDS", "0")
    with pytest.raises(ValueError, match="REPORT_LLM_TIMEOUT_SECONDS"):
        reg.register(PipelineRegistry(), None, FakeModelClient())
