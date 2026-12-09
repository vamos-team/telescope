from types import SimpleNamespace

import pytest
from job_shell.jobs.pipeline import PipelineError
from prometheus_client import REGISTRY

from card_plan.llm import make_openai_tool_llm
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
    make_openai_llm(client(lambda **_: reply), "m-chat")([], {})
    assert (calls("m-chat", "ok"), tokens("m-chat", "input"), tokens("m-chat", "output")) == (1, 120, 30)


def test_tool_call_records_responses_usage():
    reply = SimpleNamespace(output=[], usage=SimpleNamespace(input_tokens=7, output_tokens=3))
    make_openai_tool_llm(client(lambda **_: reply), "m-tool")([], [], "auto")
    assert (calls("m-tool", "ok"), tokens("m-tool", "input"), tokens("m-tool", "output")) == (1, 7, 3)


def test_failed_call_is_counted():
    def boom(**_):
        raise RuntimeError("down")

    with pytest.raises(PipelineError):
        make_openai_llm(client(boom), "m-fail")([], {})
    assert calls("m-fail", "error") == 1


def test_removed_items_are_counted_from_the_result():
    before = [value("prediction_removed_total", kind=k) for k in ("question", "text", "cite")]
    count_removed({"meta": {"droppedQuestions": 2, "blankedTexts": ["a", "b", "c"], "droppedCites": 1}})
    after = [value("prediction_removed_total", kind=k) for k in ("question", "text", "cite")]
    assert [a - b for a, b in zip(after, before)] == [2, 3, 1]
