"""도구 호출 LLM의 OpenAI 연결(#615): Responses API 입력·도구 모양, 답 읽기, 실패."""

from types import SimpleNamespace as NS

import pytest
from job_shell.jobs.pipeline import PipelineError

from card_plan.llm import TOOL_LLM_FAILED, Reply, ToolCall, make_openai_tool_llm

TOOLS = [{"type": "function", "function": {"name": "get_filing_table", "description": "표 읽기",
                                           "parameters": {"type": "object", "properties": {}}}}]


class FakeResponses:
    def __init__(self, output=None, error=None):
        self.output, self.error, self.kwargs = output or [], error, None

    def create(self, **kwargs):
        self.kwargs = kwargs
        if self.error:
            raise self.error
        return NS(output=self.output)


def _client(**kw):
    responses = FakeResponses(**kw)
    return NS(responses=responses), responses


def test_history_and_tools_become_responses_input():
    client, responses = _client()
    prior = Reply(content=None, tool_calls=[ToolCall(id="c1", name="get_filing_table", arguments='{"table_id": "t"}')])
    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}, prior.as_message(),
                {"role": "tool", "tool_call_id": "c1", "content": '{"rows": []}'}]
    make_openai_tool_llm(client, "m")(messages, TOOLS, "submit_plan")
    sent = responses.kwargs
    assert sent["input"] == [
        {"role": "system", "content": "s"}, {"role": "user", "content": "u"},
        {"type": "function_call", "call_id": "c1", "name": "get_filing_table", "arguments": '{"table_id": "t"}'},
        {"type": "function_call_output", "call_id": "c1", "output": '{"rows": []}'},
    ]
    assert sent["tools"] == [{"type": "function", "name": "get_filing_table", "description": "표 읽기",
                              "parameters": {"type": "object", "properties": {}}, "strict": False}]
    assert sent["tool_choice"] == {"type": "function", "name": "submit_plan"}
    assert sent["store"] is False and sent["model"] == "m"


def test_reply_reads_function_calls_and_text():
    output = [NS(type="reasoning"),
              NS(type="message", content=[NS(type="output_text", text="생각")]),
              NS(type="function_call", call_id="c2", name="search_news", arguments='{"q": "x"}')]
    client, responses = _client(output=output)
    got = make_openai_tool_llm(client, "m")([{"role": "user", "content": "u"}], TOOLS, "auto")
    assert responses.kwargs["tool_choice"] == "auto"
    assert got == Reply(content="생각", tool_calls=[ToolCall(id="c2", name="search_news", arguments='{"q": "x"}')])


def test_api_error_becomes_pipeline_error():
    client, _ = _client(error=RuntimeError("sk-secret"))
    with pytest.raises(PipelineError, match=TOOL_LLM_FAILED):
        make_openai_tool_llm(client, "m")([{"role": "user", "content": "u"}], TOOLS, "auto")
