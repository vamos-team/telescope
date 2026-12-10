from types import SimpleNamespace

from card_plan.telemetry import begin_llm_usage, end_llm_usage, record_llm_call


def test_usage_accumulates_chat_and_responses_token_fields(caplog):
    usage, token = begin_llm_usage("job-1")
    with caplog.at_level("INFO", logger="card_plan.telemetry"):
        try:
            record_llm_call("chat-model", 0.25, SimpleNamespace(prompt_tokens=12, completion_tokens=4))
            record_llm_call("tool-model", 0.75, {"input_tokens": 8, "output_tokens": 3})
        finally:
            end_llm_usage(token)

    assert (usage.calls, usage.seconds, usage.input_tokens, usage.output_tokens) == (2, 1.0, 20, 7)
    assert "CARD_PLAN LLM_CALL job_id=job-1 call=1 model=chat-model" in caplog.text
    assert "input_tokens=12 output_tokens=4" in caplog.text


def test_usage_is_inert_outside_job_scope():
    record_llm_call("model", 1.0, SimpleNamespace(input_tokens=100, output_tokens=50))
