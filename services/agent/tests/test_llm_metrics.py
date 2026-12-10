from types import SimpleNamespace

import pytest
from job_shell.jobs.pipeline import PipelineError
from prometheus_client import REGISTRY

from card_plan.llm import make_openai_tool_llm
from card_plan.telemetry import begin_llm_usage, end_llm_usage, record_llm_call
from prediction.llm import make_openai_llm
from prediction.register import count_removed


def value(name, **labels):
    return REGISTRY.get_sample_value(name, labels) or 0.0


def client(create):
    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)),
                           responses=SimpleNamespace(create=create))


def calls(model, outcome):
    return value("llm_request_seconds_count", job_type="unknown", model=model, outcome=outcome)


def tokens(model, kind):
    return value("llm_tokens_total", job_type="unknown", model=model, kind=kind)


def test_chat_call_records_time_and_tokens():
    reply = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="{}"))],
                            usage=SimpleNamespace(prompt_tokens=120, completion_tokens=30))
    observed = []
    make_openai_llm(client(lambda **_: reply), "m-chat", on_call=lambda model, elapsed, usage: observed.append((model, elapsed, usage)))([], {})
    assert (calls("m-chat", "ok"), tokens("m-chat", "input"), tokens("m-chat", "output")) == (1, 120, 30)
    assert len(observed) == 1 and observed[0][0] == "m-chat" and observed[0][1] >= 0 and observed[0][2] is reply.usage


def test_tool_call_records_responses_usage():
    reply = SimpleNamespace(output=[], usage=SimpleNamespace(input_tokens=7, output_tokens=3))
    observed = []
    make_openai_tool_llm(client(lambda **_: reply), "m-tool", on_call=lambda model, elapsed, usage: observed.append((model, elapsed, usage)))([], [], "auto")
    assert (calls("m-tool", "ok"), tokens("m-tool", "input"), tokens("m-tool", "output")) == (1, 7, 3)
    assert len(observed) == 1 and observed[0][0] == "m-tool" and observed[0][1] >= 0 and observed[0][2] is reply.usage


def test_failed_call_is_counted():
    def boom(**_):
        raise RuntimeError("down")

    observed = []
    with pytest.raises(PipelineError):
        make_openai_llm(client(boom), "m-fail", on_call=lambda model, elapsed, usage: observed.append((model, elapsed, usage)))([], {})
    assert calls("m-fail", "error") == 1
    assert len(observed) == 1 and observed[0][0] == "m-fail" and observed[0][1] >= 0 and observed[0][2] is None


def test_chat_and_tool_adapters_feed_the_current_job_usage():
    chat = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="{}"))],
                           usage=SimpleNamespace(prompt_tokens=11, completion_tokens=2))
    tool = SimpleNamespace(output=[], usage=SimpleNamespace(input_tokens=17, output_tokens=3))
    usage, token = begin_llm_usage("job-42")
    try:
        make_openai_llm(client(lambda **_: chat), "m-chat", on_call=record_llm_call)([], {})
        make_openai_tool_llm(client(lambda **_: tool), "m-tool", on_call=record_llm_call)([], [], "auto")
    finally:
        end_llm_usage(token)

    assert (usage.job_id, usage.calls, usage.input_tokens, usage.output_tokens) == ("job-42", 2, 28, 5)


def test_removed_items_are_counted_from_the_result():
    before = [value("prediction_removed_total", kind=k) for k in ("question", "text", "cite")]
    count_removed({"meta": {"droppedQuestions": 2, "blankedTexts": ["a", "b", "c"], "droppedCites": 1}})
    after = [value("prediction_removed_total", kind=k) for k in ("question", "text", "cite")]
    assert [a - b for a, b in zip(after, before)] == [2, 3, 1]
