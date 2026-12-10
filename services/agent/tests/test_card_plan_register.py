"""카드 구성 등록(card_plan/register.py) 시험. 외부 연결 없이 설정 확인과 등록만 본다."""

import pytest
from job_shell.jobs.models import JobType
from job_shell.jobs.registry import PipelineRegistry

from card_plan import register as reg

ENV = {"RETRIEVAL_SERVICE_BASE_URL": "http://retrieval:8000", "INTERNAL_API_KEY": "k", "OPENAI_API_KEY": "sk-test",
       "MODEL_SERVER_URL": "http://model-server:8000"}


@pytest.fixture
def env(monkeypatch):
    for k in ("CARD_PLAN_LLM_MODEL", "ANALYSIS_LLM_MODEL", "PREDICTION_LLM_MODEL", "CARD_PLAN_LLM_TIMEOUT_SECONDS",
              "CARD_PLAN_NEWS_LIVE"):
        monkeypatch.delenv(k, raising=False)
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    return monkeypatch


def test_register_attaches_card_plan_only(env):
    registry = PipelineRegistry()
    reg.register(registry)
    assert registry.supports(JobType.CARD_PLAN)
    assert not registry.supports(JobType.ANALYSIS)


def test_model_defaults_to_card_plan_model_not_other_agents(env):
    # 다른 에이전트 모델을 바꿔도 카드 구성 모델은 따라가지 않는다(#586)
    env.setenv("ANALYSIS_LLM_MODEL", "m-analysis")
    env.setenv("PREDICTION_LLM_MODEL", "m-prediction")
    assert reg.card_plan_model() == "gpt-6.2-sol"
    env.setenv("CARD_PLAN_LLM_MODEL", "m-card")
    assert reg.card_plan_model() == "m-card"


def test_bad_timeout_fails_at_startup(env):
    env.setenv("CARD_PLAN_LLM_TIMEOUT_SECONDS", "0")
    with pytest.raises(ValueError, match="CARD_PLAN_LLM_TIMEOUT_SECONDS"):
        reg.register(PipelineRegistry())


def test_prediction_register_also_attaches_card_plan(env):
    from prediction import register as pred
    env.setattr(pred, "load_predictor", lambda client=None: ("fake", lambda inp: None))
    registry = PipelineRegistry()
    pred.register(registry)
    assert registry.supports(JobType.CARD_PLAN)


@pytest.mark.parametrize("value,expected", [(None, False), ("", False), ("0", False), ("false", False),
                                            ("1", True), ("true", True), ("ON", True)])
def test_news_live_switch(env, value, expected):
    if value is None:
        env.delenv("CARD_PLAN_NEWS_LIVE", raising=False)
    else:
        env.setenv("CARD_PLAN_NEWS_LIVE", value)
    assert reg.news_live_enabled() is expected


def test_bad_news_live_switch_fails_at_startup(env):
    env.setenv("CARD_PLAN_NEWS_LIVE", "maybe")
    with pytest.raises(ValueError, match="CARD_PLAN_NEWS_LIVE"):
        reg.register(PipelineRegistry())
