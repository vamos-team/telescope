"""LLM 공급자 고르기(llm_provider)와 Claude 연결(llm_provider.claude) 시험(#983). 외부 API는 부르지 않는다."""

from types import SimpleNamespace as NS

import pytest
from job_shell.jobs.pipeline import PipelineError
from job_shell.jobs.registry import PipelineRegistry
from prometheus_client import REGISTRY

import llm_provider
from card_plan.llm import TOOL_LLM_FAILED, Reply, ToolCall
from llm_provider.claude import make_claude_llm, make_claude_tool_llm, to_messages, to_tools
from prediction.llm import LLM_FAILED

TOOLS = [{"type": "function", "function": {"name": "get_filing_table", "description": "표 읽기",
                                           "parameters": {"type": "object", "properties": {"id": {"type": "string"}}}}},
         {"type": "function", "function": {"name": "submit_plan", "description": "배치안 내기",
                                           "parameters": {"type": "object", "properties": {}}}}]


class FakeMessages:
    """client.messages.create를 흉내 낸다. 받은 요청을 남기고 정해 둔 답이나 오류를 돌려준다."""

    def __init__(self, content=None, error=None, stop_reason="end_turn", usage=None, stop_details=None):
        self.content, self.error, self.stop_reason, self.stop_details = content or [], error, stop_reason, stop_details
        self.usage = usage or NS(input_tokens=10, output_tokens=5, cache_read_input_tokens=0,
                                 cache_creation_input_tokens=0)
        self.kwargs = None

    def create(self, **kwargs):
        self.kwargs = kwargs
        if self.error:
            raise self.error
        return NS(content=self.content, stop_reason=self.stop_reason, usage=self.usage, stop_details=self.stop_details)


def _client(**kw):
    messages = FakeMessages(**kw)
    return NS(messages=messages), messages


def text(t):
    return NS(type="text", text=t)


def tool_use(id_, name, input_):
    return NS(type="tool_use", id=id_, name=name, input=input_)


# ─── 공급자·키·모델 고르기 ─────────────────────────────────────


def test_provider_defaults_to_openai_and_rejects_unknown_names(monkeypatch):
    assert llm_provider.provider() == "openai"
    monkeypatch.setenv("LLM_PROVIDER", " Anthropic ")
    assert llm_provider.provider() == "anthropic"
    monkeypatch.setenv("LLM_PROVIDER", "claude")  # 오타로 다른 공급자가 쓰이지 않게 멈춘다
    with pytest.raises(ValueError, match="LLM_PROVIDER"):
        llm_provider.provider()


def test_missing_key_names_the_key_of_the_chosen_provider(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(ValueError, match="검토에는 OPENAI_API_KEY가 필요합니다"):
        llm_provider.require_key("검토")
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai")  # 다른 공급자의 키로는 통과하지 않는다
    with pytest.raises(ValueError, match="ANTHROPIC_API_KEY"):
        llm_provider.require_key("검토")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant")
    assert llm_provider.require_key("검토") == "sk-ant"


def test_model_uses_first_env_then_openai_default(monkeypatch):
    for k in ("A_MODEL", "B_MODEL"):
        monkeypatch.delenv(k, raising=False)
    assert llm_provider.model("A_MODEL", "B_MODEL", openai_default="gpt-x") == "gpt-x"
    monkeypatch.setenv("B_MODEL", "b")
    assert llm_provider.model("A_MODEL", "B_MODEL", openai_default="gpt-x") == "b"
    monkeypatch.setenv("A_MODEL", "a")
    assert llm_provider.model("A_MODEL", "B_MODEL", openai_default="gpt-x") == "a"


def test_anthropic_has_no_default_model(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.delenv("A_MODEL", raising=False)
    assert llm_provider.model("A_MODEL", openai_default="gpt-x") is None   # 관리자 설정이 실린 작업만 돈다(#988)
    monkeypatch.setenv("A_MODEL", "claude-x")
    assert llm_provider.model("A_MODEL", openai_default="gpt-x") == "claude-x"


def test_from_env_builds_the_chosen_client(monkeypatch):
    from anthropic import Anthropic
    from openai import OpenAI

    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai")
    assert isinstance(llm_provider.from_env("검토", 30).client, OpenAI)
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant")
    p = llm_provider.from_env("검토", 30)
    assert p.name == "anthropic" and isinstance(p.client, Anthropic) and p.client.max_retries == 1


def test_provider_hands_out_claude_functions():
    client, messages = _client(content=[text('{"a": 1}')])
    p = llm_provider.Provider("anthropic", client)
    assert p.json_llm("claude-x")([{"role": "user", "content": "u"}], {"type": "object"}) == {"a": 1}
    assert messages.kwargs["model"] == "claude-x"
    assert isinstance(p.tool_llm("claude-x")([{"role": "user", "content": "u"}], TOOLS, "auto"), Reply)


@pytest.fixture
def anthropic_env(monkeypatch):
    for k in ("SUMMARY_LLM_MODEL", "ANALYSIS_LLM_MODEL", "PREDICTION_LLM_MODEL", "OPENAI_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    for k, v in {"LLM_PROVIDER": "anthropic", "ANTHROPIC_API_KEY": "sk-ant",
                 "RETRIEVAL_SERVICE_BASE_URL": "http://retrieval:8000", "INTERNAL_API_KEY": "k"}.items():
        monkeypatch.setenv(k, v)
    return monkeypatch


def test_analysis_with_anthropic_but_no_model_fails_only_when_called(anthropic_env):
    from analysis import register as reg

    llm = reg.analysis_llm_from_env(45)   # 뜨기는 한다(#988)
    with pytest.raises(PipelineError):
        llm([{"role": "user", "content": "u"}], {})   # 관리자 설정도 env 모델도 없는 작업은 실패
    anthropic_env.setenv("PREDICTION_LLM_MODEL", "claude-x")
    assert reg.analysis_llm_from_env(45) is not None


def test_summary_registers_with_anthropic(anthropic_env):
    from summary import register as reg

    if not hasattr(reg.JobType, "SUMMARY"):
        pytest.skip("job-shell에 SUMMARY가 없다")
    assert reg.register(PipelineRegistry()) is True   # 모델 env가 없어도 뜬다(#988)
    anthropic_env.setenv("SUMMARY_LLM_MODEL", "claude-x")
    assert reg.register(PipelineRegistry()) is True


# ─── 대화 기록·도구 모양 바꾸기 ─────────────────────────────────


def test_history_becomes_messages_api_shape():
    history = [
        {"role": "system", "content": "규칙"},
        {"role": "user", "content": "질문"},
        Reply(content="표를 봅니다", tool_calls=[ToolCall("c1", "get_filing_table", '{"id": "t1"}'),
                                                 ToolCall("c2", "get_filing_table", '{"id": "t2"}')]).as_message(),
        {"role": "tool", "tool_call_id": "c1", "content": "표1"},
        {"role": "tool", "tool_call_id": "c2", "content": "표2"},
        {"role": "user", "content": "이제 submit_plan을 불러"},
        {"role": "assistant", "content": None},  # 빈 답은 뺀다
    ]
    system, messages = to_messages(history)
    assert system == "규칙"
    assert messages == [
        {"role": "user", "content": "질문"},
        {"role": "assistant", "content": [
            {"type": "text", "text": "표를 봅니다"},
            {"type": "tool_use", "id": "c1", "name": "get_filing_table", "input": {"id": "t1"}},
            {"type": "tool_use", "id": "c2", "name": "get_filing_table", "input": {"id": "t2"}}]},
        {"role": "user", "content": [  # 병렬 호출의 결과는 한 메시지에 모은다
            {"type": "tool_result", "tool_use_id": "c1", "content": "표1"},
            {"type": "tool_result", "tool_use_id": "c2", "content": "표2"}]},
        {"role": "user", "content": "이제 submit_plan을 불러"},
    ]


def test_broken_tool_arguments_become_an_empty_object():
    msg = Reply(content=None, tool_calls=[ToolCall("c1", "get_filing_table", "{깨짐")]).as_message()
    _, messages = to_messages([{"role": "user", "content": "u"}, msg])
    assert messages[1]["content"] == [{"type": "tool_use", "id": "c1", "name": "get_filing_table", "input": {}}]


def test_tools_become_input_schema_shape():
    assert to_tools(TOOLS)[0] == {"name": "get_filing_table", "description": "표 읽기",
                                  "input_schema": {"type": "object", "properties": {"id": {"type": "string"}}}}


# ─── JSON 호출 ───────────────────────────────────────────────


def test_json_call_sends_system_schema_and_parses_json():
    from pydantic import BaseModel, Field

    class Out(BaseModel):
        title: str = Field(min_length=1)

    client, messages = _client(content=[text('{"title": "제목"}')])
    llm = make_claude_llm(client, "claude-x")
    got = llm([{"role": "system", "content": "규칙"}, {"role": "user", "content": "u"}], Out.model_json_schema())
    assert got == {"title": "제목"} and llm.model == "claude-x"
    kw = messages.kwargs
    # 지침 끝에만 캐시 표시(#1007). 사용자 입력은 매번 달라 캐시하지 않는다(요청 전체 자동 표시 없음)
    assert kw["system"] == [{"type": "text", "text": "규칙", "cache_control": {"type": "ephemeral"}}]
    assert kw["messages"] == [{"role": "user", "content": "u"}] and "cache_control" not in kw
    assert kw["max_tokens"] > 0
    schema = kw["output_config"]["format"]["schema"]
    assert kw["output_config"]["format"]["type"] == "json_schema"
    # Claude가 받지 않는 제약(minLength)은 SDK가 설명 문구로 옮기고, 모든 객체에 additionalProperties: false를 붙인다
    title = schema["properties"]["title"]
    assert schema["additionalProperties"] is False and "minLength" not in title and "minLength" in title["description"]


def test_json_call_returns_text_when_output_is_not_json():
    client, _ = _client(content=[text("JSON이 아님")])
    assert make_claude_llm(client, "m")([{"role": "user", "content": "u"}], {}) == "JSON이 아님"


def test_json_call_failure_and_refusal_become_pipeline_errors():
    observed = []
    client, _ = _client(error=RuntimeError("boom sk-ant-secret"))
    with pytest.raises(PipelineError) as e:
        make_claude_llm(client, "m-fail", on_call=lambda *a: observed.append(a))([{"role": "user", "content": "u"}], {})
    assert e.value.user_message == LLM_FAILED and "sk-ant" not in str(e.value)
    assert observed[0][0] == "m-fail" and observed[0][2] is None

    client, _ = _client(content=[], stop_reason="refusal", stop_details=NS(category="cyber"))
    with pytest.raises(PipelineError):
        make_claude_llm(client, "m")([{"role": "user", "content": "u"}], {})


def test_usage_is_reported_with_openai_names_including_cached_tokens():
    usage = NS(input_tokens=100, output_tokens=20, cache_read_input_tokens=300, cache_creation_input_tokens=50)
    client, _ = _client(content=[text("{}")], usage=usage)
    observed = []
    make_claude_llm(client, "m-claude-usage", on_call=lambda *a: observed.append(a))([{"role": "user", "content": "u"}], {})
    got = observed[0][2]
    assert (got.input_tokens, got.output_tokens, got.input_tokens_details.cached_tokens) == (450, 20, 300)
    sample = REGISTRY.get_sample_value("llm_tokens_total", {"job_type": "unknown", "model": "m-claude-usage", "kind": "input"})
    assert sample == 450


# ─── 도구 호출 ───────────────────────────────────────────────


def test_tool_call_reads_tool_use_and_text():
    client, messages = _client(content=[NS(type="thinking", thinking="", signature="s"), text("찾아봅니다"),
                                        tool_use("toolu_1", "get_filing_table", {"id": "표 1"})],
                               stop_reason="tool_use")
    got = make_claude_tool_llm(client, "m")([{"role": "user", "content": "u"}], TOOLS, "auto")
    assert got == Reply(content="찾아봅니다", tool_calls=[ToolCall("toolu_1", "get_filing_table", '{"id": "표 1"}')])
    assert messages.kwargs["tools"] == to_tools(TOOLS) and messages.kwargs["tool_choice"] == {"type": "auto"}


def test_forced_tool_is_sent_as_auto_with_the_same_tools():
    client, messages = _client(content=[tool_use("toolu_2", "submit_plan", {})])
    make_claude_tool_llm(client, "m")([{"role": "user", "content": "u"}], TOOLS, "submit_plan")
    assert messages.kwargs["tool_choice"] == {"type": "auto"}  # 최신 모델은 도구 강제를 400으로 거절한다
    assert [t["name"] for t in messages.kwargs["tools"]] == ["get_filing_table", "submit_plan"]


def test_tool_call_failure_uses_tool_message():
    client, _ = _client(error=RuntimeError("boom"))
    with pytest.raises(PipelineError) as e:
        make_claude_tool_llm(client, "m")([{"role": "user", "content": "u"}], TOOLS, "auto")
    assert e.value.user_message == TOOL_LLM_FAILED


def test_failure_log_keeps_api_error_message_but_not_keys(caplog):
    import httpx2 as httpx
    from anthropic import BadRequestError

    from llm_provider.claude import error_detail

    body = {"type": "error", "error": {"type": "invalid_request_error",
                                       "message": "Your credit balance is too low (key sk-ant-api03-abcdef)"}}
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    err = BadRequestError("bad", response=httpx.Response(400, request=request), body=body)
    assert error_detail(err) == "invalid_request_error: Your credit balance is too low (key sk-***)"
    assert error_detail(RuntimeError("요청 내용 sk-ant-xyz")) == ""  # API 오류 본문이 아니면 남기지 않는다

    client, _ = _client(error=err)
    with caplog.at_level("WARNING"), pytest.raises(PipelineError):
        make_claude_llm(client, "m")([{"role": "user", "content": "u"}], {})
    assert "credit balance is too low" in caplog.text and "abcdef" not in caplog.text


def test_refusal_is_recorded_as_a_failed_call_but_keeps_tokens():
    client, _ = _client(content=[], stop_reason="refusal", stop_details=NS(category="cyber"))
    with pytest.raises(PipelineError):
        make_claude_llm(client, "m-refused")([{"role": "user", "content": "u"}], {})
    failed = REGISTRY.get_sample_value("llm_request_seconds_count", {"job_type": "unknown", "model": "m-refused", "outcome": "error"})
    tokens = REGISTRY.get_sample_value("llm_tokens_total", {"job_type": "unknown", "model": "m-refused", "kind": "input"})
    assert failed == 1 and tokens == 10


# ─── 프롬프트 캐시 (#1007) ───────────────────────────────────


def test_tool_loop_caches_system_and_the_whole_conversation():
    client, messages = _client(content=[tool_use("toolu_1", "get_filing_table", {"id": "t"})], stop_reason="tool_use")
    make_claude_tool_llm(client, "m")([{"role": "system", "content": "규칙"}, {"role": "user", "content": "u"}], TOOLS, "auto")
    kw = messages.kwargs
    assert kw["system"] == [{"type": "text", "text": "규칙", "cache_control": {"type": "ephemeral"}}]
    assert kw["cache_control"] == {"type": "ephemeral"}   # 다음 호출이 이번 대화 전체를 캐시에서 읽는다


def test_same_history_is_converted_to_the_same_request():
    """캐시는 앞부분이 한 글자라도 바뀌면 깨진다. 같은 기록은 늘 같은 요청이 되고, 덧붙인 기록은 앞부분이 그대로다."""
    history = [{"role": "system", "content": "규칙"}, {"role": "user", "content": "질문"},
               Reply(content=None, tool_calls=[ToolCall("c1", "get_filing_table", '{"id": "표 1", "rows": [1, 2]}')]).as_message(),
               {"role": "tool", "tool_call_id": "c1", "content": "표1"}]
    first = to_messages(history)
    assert to_messages(list(history)) == first
    longer = to_messages([*history, {"role": "user", "content": "더"}])
    assert longer[0] == first[0] and longer[1][:len(first[1])] == first[1]


def test_cache_reads_and_writes_are_reported():
    usage = NS(input_tokens=100, output_tokens=20, cache_read_input_tokens=3000, cache_creation_input_tokens=500)
    client, _ = _client(content=[text("{}")], usage=usage)
    observed = []
    make_claude_llm(client, "m-cache", on_call=lambda *a: observed.append(a))([{"role": "user", "content": "u"}], {})
    got = observed[0][2]
    assert (got.input_tokens, got.cache_read_input_tokens, got.cache_creation_input_tokens) == (3600, 3000, 500)
    assert REGISTRY.get_sample_value("llm_cache_write_input_tokens_total", {"job_type": "unknown"}) >= 500


# ─── 작업마다 관리자 AI 설정으로 고르기 (#988) ─────────────────


@pytest.fixture
def job_key(monkeypatch):
    """research 키 조회를 흉내 낸다. 버전 7은 키가 있고, 그 밖은 404(폐기·꺼짐)."""
    import httpx
    from job_shell import llm as job_llm

    def handler(request):
        if request.url.path == "/internal/v1/ai-settings/7/key":
            return httpx.Response(200, json={"data": {"provider": "anthropic", "apiKey": "sk-ant-job-key-0000"}})
        return httpx.Response(404, json={"data": None})

    job_llm.set_key_client(job_llm.KeyClient("http://research:8080", "k", transport=httpx.MockTransport(handler)))
    made = []

    def fake_make_client(name, api_key, timeout, max_retries=1):
        made.append((name, api_key))
        client, _ = _client(content=[text('{"by": "job"}')])
        return client

    monkeypatch.setattr(llm_provider, "make_client", fake_make_client)
    llm_provider._JOB_CLIENTS.clear()
    yield made
    job_llm.set_key_client(None)
    llm_provider._JOB_CLIENTS.clear()


def _payload(version=7, provider="anthropic", model="claude-job"):
    return {"llm": {"setting_version": version, "provider": provider, "model": model}}


def test_job_setting_overrides_env_and_is_recorded(job_key):
    from job_shell import llm as job_llm

    env_client, env_messages = _client(content=[text('{"by": "env"}')])
    llm = llm_provider.Provider("anthropic", env_client).json_llm("claude-env")
    assert llm([{"role": "user", "content": "u"}], {}) == {"by": "env"}   # 작업 밖은 env

    tokens = job_llm.begin(_payload())
    try:
        assert llm([{"role": "user", "content": "u"}], {}) == {"by": "job"}
        assert llm([{"role": "user", "content": "u"}], {}) == {"by": "job"}
        result = job_llm.annotate({"ok": True})
    finally:
        job_llm.end(tokens)
    assert job_key == [("anthropic", "sk-ant-job-key-0000")]   # 버전별 클라이언트를 한 번만 만든다
    assert result["llm"] == {"settingVersion": 7, "used": [{"provider": "anthropic", "model": "claude-job"}]}
    assert env_messages.kwargs["model"] == "claude-env"


def test_job_setting_without_key_fails_instead_of_falling_back_to_env(job_key):
    from job_shell import llm as job_llm

    env_client, _ = _client(content=[text('{"by": "env"}')])
    llm = llm_provider.Provider("openai", env_client).json_llm("gpt-env")
    tokens = job_llm.begin(_payload(version=9))
    try:
        with pytest.raises(job_llm.LlmKeyError) as e:
            llm([{"role": "user", "content": "u"}], {})
    finally:
        job_llm.end(tokens)
    assert "키" in e.value.user_message and job_key == []


def test_config_errors_are_recorded_for_the_job_even_when_pipelines_rewrap_them(job_key):
    """파이프라인이 LLM 오류를 자기 문구로 바꿔도 실행기가 원인 문구를 쓸 수 있게 작업에 기록한다(#1028)."""
    from job_shell import llm as job_llm

    no_key = llm_provider.Provider("openai", None).json_llm("gpt-env")
    tokens = job_llm.begin(_payload(version=9))
    try:
        with pytest.raises(job_llm.LlmKeyError):
            no_key([{"role": "user", "content": "u"}], {})
        assert job_llm.config_error() == job_llm.KEY_NOT_FOUND_MESSAGE
    finally:
        job_llm.end(tokens)

    tokens = job_llm.begin({})
    try:
        with pytest.raises(PipelineError):
            no_key([{"role": "user", "content": "u"}], {})
        assert job_llm.config_error() == llm_provider.NO_LLM_MESSAGE
    finally:
        job_llm.end(tokens)
    assert job_llm.config_error() is None   # 작업 밖에서는 기록하지 않는다


def test_no_job_setting_and_no_env_key_fails_with_clear_message():
    llm = llm_provider.Provider("openai", None).json_llm("gpt-env")
    with pytest.raises(PipelineError) as e:
        llm([{"role": "user", "content": "u"}], {})
    assert e.value.user_message == llm_provider.NO_LLM_MESSAGE


def test_from_env_without_key_still_builds_a_provider(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    p = llm_provider.from_env("검토", 30)
    assert p.name == "openai" and p.client is None


def test_connection_check_reports_api_error_without_keys(monkeypatch):
    import httpx2 as httpx
    from anthropic import AuthenticationError

    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    err = AuthenticationError("bad", response=httpx.Response(401, request=request),
                              body={"type": "error", "error": {"type": "authentication_error",
                                                               "message": "invalid x-api-key sk-ant-api03-abcdef"}})

    class Boom:
        class messages:  # noqa: N801
            @staticmethod
            def create(**kw):
                raise err

    monkeypatch.setattr(llm_provider, "make_client", lambda *a, **k: Boom())
    assert llm_provider.test_connection("anthropic", "m", "sk-ant-x") == (
        False, "authentication_error: invalid x-api-key sk-***")

    ok_client, messages = _client(content=[text("pong")])
    monkeypatch.setattr(llm_provider, "make_client", lambda *a, **k: ok_client)
    assert llm_provider.test_connection("anthropic", "claude-x", "sk-ant-x") == (True, None)
    assert messages.kwargs["max_tokens"] == 16

