"""검토 등록(analysis/register.py) 시험. 외부 연결 없이 설정 확인과 등록만 본다."""

import pytest
from job_shell.jobs.models import JobType
from job_shell.jobs.pipeline import PipelineError
from job_shell.jobs.registry import PipelineRegistry

from analysis import register as reg

ENV = {"RETRIEVAL_SERVICE_BASE_URL": "http://retrieval:8000", "INTERNAL_API_KEY": "k", "OPENAI_API_KEY": "sk-test",
       "MODEL_SERVER_URL": "http://model-server:8000"}
KNOBS = ("ANALYSIS_LLM_MODEL", "PREDICTION_LLM_MODEL", "ANALYSIS_LLM_TIMEOUT_SECONDS", "ANALYSIS_DEADLINE_SECONDS",
         "ANALYSIS_MAX_CONCURRENCY", "ANALYSIS_TIMEOUT_SECONDS")


@pytest.fixture
def env(monkeypatch):
    for k in KNOBS:
        monkeypatch.delenv(k, raising=False)
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    return monkeypatch


def test_register_attaches_analysis_only(env):
    registry = PipelineRegistry()
    reg.register(registry)
    assert registry.supports(JobType.ANALYSIS)
    assert not registry.supports(JobType.PREDICTION)


def test_register_uses_given_embedder_for_search(env, monkeypatch):
    """질문 생성의 임베더를 넘기면 검색이 그 인스턴스를 쓴다. 등록할 때 모델을 올리지 않는다."""
    seen = {}
    monkeypatch.setattr(reg, "document_search", lambda client, embedder: seen.setdefault("embedder", embedder))
    monkeypatch.setattr(reg, "document_search_many", lambda client, embedder: seen.setdefault("many", embedder))
    shared = object()
    reg.register(PipelineRegistry(), shared)
    assert seen["embedder"] is shared and seen["many"] is shared


@pytest.mark.parametrize("missing", ["RETRIEVAL_SERVICE_BASE_URL", "MODEL_SERVER_URL"])
def test_missing_setting_fails_at_startup(env, missing):
    env.delenv(missing)
    with pytest.raises((ValueError, RuntimeError)):
        reg.register(PipelineRegistry())


def test_missing_llm_key_still_starts(env):
    """키가 없어도 뜬다(#988). 관리자 AI 설정이 실린 작업은 돌고, 설정도 env도 없는 작업만 그때 실패한다."""
    env.delenv("OPENAI_API_KEY")
    reg.register(PipelineRegistry())


@pytest.mark.parametrize(("name", "value"), [("ANALYSIS_DEADLINE_SECONDS", "0"), ("ANALYSIS_MAX_CONCURRENCY", "1.5"),
                                             ("ANALYSIS_LLM_TIMEOUT_SECONDS", "abc"), ("ANALYSIS_DEADLINE_SECONDS", "nan"),
                                             ("ANALYSIS_LLM_TIMEOUT_SECONDS", "inf"), ("ANALYSIS_TIMEOUT_SECONDS", "-inf")])
def test_bad_number_names_the_variable(env, name, value):
    env.setenv(name, value)
    with pytest.raises(ValueError, match=name):
        reg.register(PipelineRegistry())


def test_default_deadline_fits_job_timeout():
    # 기본값: 180 + 2단계 × 2호출 × 2시도 × 45초 = 540 ≤ 600
    reg.check_deadline(reg.DEFAULT_DEADLINE_SECONDS, reg.DEFAULT_LLM_TIMEOUT_SECONDS, reg.JOB_TIMEOUT_SECONDS)


def test_deadline_too_close_to_job_timeout_fails(env):
    env.setenv("ANALYSIS_DEADLINE_SECONDS", "300")
    with pytest.raises(ValueError, match="ANALYSIS_TIMEOUT_SECONDS"):
        reg.register(PipelineRegistry())
    env.setenv("ANALYSIS_TIMEOUT_SECONDS", "900")  # job-shell 상한을 늘리면 통과한다
    reg.register(PipelineRegistry())


def test_model_falls_back_to_prediction_model(env, monkeypatch):
    seen = {}
    monkeypatch.setattr("prediction.llm.make_openai_llm", lambda client, model: seen.setdefault("model", model))
    env.setenv("PREDICTION_LLM_MODEL", "pred-model")
    reg.analysis_llm_from_env(45)
    assert seen.pop("model") == "pred-model"
    env.setenv("ANALYSIS_LLM_MODEL", "analysis-model")
    reg.analysis_llm_from_env(45)
    assert seen["model"] == "analysis-model"


def test_llm_failure_message_is_for_analysis():
    def broken(messages, schema):
        raise PipelineError("질문을 만들지 못했습니다.")

    with pytest.raises(PipelineError) as e:
        reg.with_message(broken, reg.LLM_FAILED)([], {})
    assert e.value.user_message == "검토 결과를 만들지 못했습니다."
