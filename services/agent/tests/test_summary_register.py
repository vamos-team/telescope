"""정리 에이전트 등록(summary/register.py) 시험. 외부 연결 없이 설정 확인과 등록만 본다."""

from enum import StrEnum

import pytest
from job_shell.jobs.registry import PipelineRegistry

from summary import register as reg

ENV = {"RETRIEVAL_SERVICE_BASE_URL": "http://retrieval:8000", "INTERNAL_API_KEY": "k", "OPENAI_API_KEY": "sk-test"}


class _JobType(StrEnum):  # job-shell에 SUMMARY가 생긴 뒤(backend #630)의 모양
    SUMMARY = "summary"


@pytest.fixture
def env(monkeypatch):
    for k in ("SUMMARY_LLM_MODEL", "SUMMARY_LLM_TIMEOUT_SECONDS", "ANALYSIS_LLM_MODEL", "PREDICTION_LLM_MODEL"):
        monkeypatch.delenv(k, raising=False)
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    return monkeypatch


def test_register_is_skipped_until_job_shell_has_summary(env):
    if hasattr(reg.JobType, "SUMMARY"):
        pytest.skip("job-shell에 SUMMARY가 이미 있다")
    env.delenv("OPENAI_API_KEY")  # 붙이지 않을 때는 설정도 읽지 않는다
    registry = PipelineRegistry()
    assert reg.register(registry) is False


def test_register_attaches_summary_when_job_type_exists(env):
    env.setattr(reg, "JobType", _JobType)
    registry = PipelineRegistry()
    assert reg.register(registry) is True
    assert registry.supports(_JobType.SUMMARY)


def test_model_does_not_follow_other_agents(env):
    env.setenv("ANALYSIS_LLM_MODEL", "m-analysis")
    env.setenv("PREDICTION_LLM_MODEL", "m-prediction")
    assert reg.summary_model() == "gpt-6.2-sol"
    env.setenv("SUMMARY_LLM_MODEL", "m-summary")
    assert reg.summary_model() == "m-summary"


def test_bad_settings_fail_at_startup(env):
    env.setattr(reg, "JobType", _JobType)
    env.setenv("SUMMARY_LLM_TIMEOUT_SECONDS", "0")
    with pytest.raises(ValueError, match="SUMMARY_LLM_TIMEOUT_SECONDS"):
        reg.register(PipelineRegistry())
    env.delenv("SUMMARY_LLM_TIMEOUT_SECONDS")
    env.delenv("OPENAI_API_KEY")
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        reg.register(PipelineRegistry())


def test_unified_entrypoint_attaches_summary_with_the_other_agents(env):
    """배포의 PIPELINE_ENTRYPOINT(prediction.register:register) 하나로 정리와 카드 구성·검토·질문 생성이 함께 붙는다.
    정리만 따로 붙이면 실제 모드에서 나머지가 501이 된다(docs/ai/agent-summary.md 14.2)."""
    from job_shell.jobs.models import JobType

    from prediction import register as pred

    env.setenv("MODEL_SERVER_URL", "http://model-server:8000")
    env.setattr(pred, "load_predictor", lambda client=None: ("fake", lambda inp: None))
    env.setattr(reg, "JobType", _JobType)
    registry = PipelineRegistry()
    pred.register(registry)
    assert registry.supports(_JobType.SUMMARY)
    assert all(registry.supports(t) for t in (JobType.PREDICTION, JobType.ANALYSIS, JobType.CARD_PLAN))
