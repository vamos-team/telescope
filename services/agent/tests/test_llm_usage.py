import json
from types import SimpleNamespace

from prometheus_client import REGISTRY

from card_plan.llm import make_openai_tool_llm
from prediction import llm_usage as U
from prediction.llm import make_openai_llm


def value(name, **labels):
    return REGISTRY.get_sample_value(name, labels) or 0.0


def test_user_json_is_split_by_top_level_key_and_wrapper_is_not_lost():
    user = "<input>\n" + json.dumps({"company": "SKT", "evidence": [{"text": "가" * 100}]}, ensure_ascii=False) + "\n</input>"
    parts = U.input_parts([{"role": "system", "content": "지침"}, {"role": "user", "content": user}])
    assert parts["system"] == 2 and parts["user:evidence"] > parts["user:company"]
    assert sum(v for k, v in parts.items() if k.startswith("user")) == len(user)


def test_plain_or_unsafe_user_text_stays_one_part():
    assert U.input_parts([{"role": "user", "content": "그냥 글"}]) == {"user": 4}
    wide = json.dumps({f"k{i}": i for i in range(30)})
    assert list(U.input_parts([{"role": "user", "content": wide}])) == ["user"]
    odd = json.dumps({"한 글 키 with space": 1})
    assert list(U.input_parts([{"role": "user", "content": odd}])) == ["user"]


def test_tool_results_are_counted_by_the_tool_that_made_them():
    messages = [
        {"role": "user", "content": "x"},
        {"role": "assistant", "content": None, "tool_calls": [{"id": "a", "type": "function", "function": {"name": "search_news", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "a", "content": "n" * 50},
        {"role": "tool", "tool_call_id": "zz", "content": "u" * 5},
    ]
    parts = U.input_parts(messages)
    assert parts["tool:search_news"] == 50 and parts["tool:unknown"] == 5 and parts["assistant"] == 2


def test_record_call_counts_parts_turn_and_tokens():
    job = "t-usage"
    token = U.CURRENT_JOB_TYPE.set(job)
    try:
        U.record_call([{"role": "system", "content": "abc"}, {"role": "tool", "tool_call_id": "q", "content": "12"}],
                      SimpleNamespace(input_tokens=900, output_tokens=1, input_tokens_details=SimpleNamespace(cached_tokens=640)))
    finally:
        U.CURRENT_JOB_TYPE.reset(token)
    assert value("llm_input_chars_total", job_type=job, part="system") == 3
    assert value("llm_input_chars_total", job_type=job, part="tool:unknown") == 2
    assert value("llm_calls_by_turn_total", job_type=job, turn="1") == 1
    assert value("llm_cached_input_tokens_total", job_type=job) == 640
    assert value("llm_input_tokens_per_call_count", job_type=job) == 1
    assert value("llm_input_tokens_per_call_bucket", job_type=job, le="1000.0") == 1


def test_bad_messages_never_break_the_call():
    U.record_call([{"role": "user", "content": object()}, None], None)  # type: ignore[list-item]


def test_both_llm_clients_record_the_parts_after_a_successful_call():
    chat = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="{}"))], usage=SimpleNamespace(prompt_tokens=10, completion_tokens=1))
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **_: chat)))
    before = value("llm_input_chars_total", job_type="unknown", part="system")
    make_openai_llm(client, "m")([{"role": "system", "content": "12345"}], {})
    assert value("llm_input_chars_total", job_type="unknown", part="system") == before + 5

    resp = SimpleNamespace(output=[], usage=SimpleNamespace(input_tokens=7, output_tokens=3))
    tool_client = SimpleNamespace(responses=SimpleNamespace(create=lambda **_: resp))
    make_openai_tool_llm(tool_client, "m2")([{"role": "system", "content": "12"}], [], "auto")
    assert value("llm_input_chars_total", job_type="unknown", part="system") == before + 7
