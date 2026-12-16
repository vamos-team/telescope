"""LLM 공급자 고르기(vision.llm)와 Claude VLM 처리기·적재 보정·공시 요약 연결 시험(#983). 네트워크 없음."""
import base64
import json
from types import SimpleNamespace as NS

import pytest

from loaders import repair, summaries
from parsers.vision import VisionRequest, VisionTask
from vision import OpenAIVisionHandler, VisionFormatError, from_env
from vision.claude_handler import ClaudeVisionHandler
from vision.llm import (CLAUDE_MIN_MAX_TOKENS, DEFAULT_MODEL, MODEL_ENV, Caller, Settings, claude_request,
                        openai_request, settings)

PNG = b"\x89PNG\r\n\x1a\nfake"


def env(**values):
    """설정 읽는 함수(get)를 흉내 낸다. 없는 이름은 빈 글."""
    return lambda name: values.get(name, "")


class FakeMessages:
    """client.messages.create(**kwargs)를 흉내 낸다."""

    def __init__(self, text="", stop_reason="end_turn", usage=None, error=None):
        self.calls, self.text, self.stop_reason, self.error = [], text, stop_reason, error
        self.usage = usage or NS(input_tokens=400, output_tokens=60, cache_read_input_tokens=100,
                                 cache_creation_input_tokens=0)
        self.messages = NS(create=self.create)

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        content = [NS(type="thinking", thinking="", signature="s"), NS(type="text", text=self.text)]
        return NS(content=content, stop_reason=self.stop_reason, usage=self.usage)


def _req(task=VisionTask.TO_TABLE):
    return VisionRequest(task, PNG, page=3, bbox=(1, 2, 3, 4), picture_class="bar_chart")


# ─── 설정 ─────────────────────────────────────────────────────


def test_no_key_turns_llm_off_for_either_provider():
    assert settings(env()) is None
    assert settings(env(OPENAI_API_KEY=" ")) is None
    assert settings(env(LLM_PROVIDER="anthropic", OPENAI_API_KEY="sk-openai")) is None  # 다른 공급자의 키로는 켜지 않는다


def test_openai_keeps_the_old_default_model():
    assert settings(env(OPENAI_API_KEY="sk")) == Settings("openai", "sk", DEFAULT_MODEL)
    assert settings(env(OPENAI_API_KEY="sk", **{MODEL_ENV: "gpt-y"})).model == "gpt-y"


def test_anthropic_needs_a_model_and_unknown_provider_stops():
    with pytest.raises(ValueError, match=MODEL_ENV):
        settings(env(LLM_PROVIDER="anthropic", ANTHROPIC_API_KEY="sk-ant"))
    got = settings(env(LLM_PROVIDER="Anthropic", ANTHROPIC_API_KEY="sk-ant", **{MODEL_ENV: "claude-x"}))
    assert got == Settings("anthropic", "sk-ant", "claude-x")
    with pytest.raises(ValueError, match="LLM_PROVIDER"):
        settings(env(LLM_PROVIDER="gemini", OPENAI_API_KEY="sk"))


# ─── 요청 모양 ───────────────────────────────────────────────


def test_openai_request_is_unchanged_responses_shape():
    body = openai_request("m", "지시", PNG, {"type": "object"}, "vision_x", 4000)
    assert body["store"] is False and body["max_output_tokens"] == 4000
    assert body["input"][0]["content"][1]["image_url"] == "data:image/png;base64," + base64.b64encode(PNG).decode()
    assert body["text"]["format"] == {"type": "json_schema", "name": "vision_x", "strict": True,
                                      "schema": {"type": "object"}}


def test_claude_request_puts_image_first_and_raises_small_limits():
    schema = {"type": "object", "properties": {"rows": {"type": "array", "items": {"type": "string"}}},
              "required": ["rows"], "additionalProperties": False}
    body = claude_request("claude-x", "지시", PNG, schema, 1000)
    image, text = body["messages"][0]["content"]
    assert image == {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                 "data": base64.b64encode(PNG).decode()}}
    assert text == {"type": "text", "text": "지시"}
    assert body["max_tokens"] == CLAUDE_MIN_MAX_TOKENS  # thinking이 상한을 함께 써서 바닥을 둔다
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert claude_request("claude-x", "지시", None, None, 30000)["max_tokens"] == 30000
    assert "output_config" not in claude_request("claude-x", "지시", None, None, 10)


# ─── Caller ──────────────────────────────────────────────────


def test_caller_reads_claude_text_tokens_and_stop():
    fake = FakeMessages('{"a": 1}')
    answer = Caller(Settings("anthropic", "k", "claude-x"), timeout=1, max_retries=0, client=fake)("p", max_output_tokens=10)
    assert (answer.text, answer.input_tokens, answer.output_tokens, answer.complete) == ('{"a": 1}', 500, 60, True)
    cut = Caller(Settings("anthropic", "k", "claude-x"), timeout=1, max_retries=0,
                 client=FakeMessages("{", stop_reason="max_tokens"))("p", max_output_tokens=10)
    assert not cut.complete and cut.reason == "max_tokens"


def test_caller_reads_openai_responses():
    resp = NS(output_text='{"a": 1}', status="incomplete", incomplete_details=NS(reason="max_output_tokens"),
              usage=NS(input_tokens=7, output_tokens=3))
    client = NS(responses=NS(create=lambda **kw: resp))
    answer = Caller(Settings("openai", "k", "gpt-x"), timeout=1, max_retries=0, client=client)("p", max_output_tokens=10)
    assert (answer.text, answer.input_tokens, answer.complete, answer.reason) == (
        '{"a": 1}', 7, False, "incomplete max_output_tokens")


# ─── VLM 처리기 ──────────────────────────────────────────────


def test_from_env_picks_the_handler_of_the_provider():
    assert isinstance(from_env(env(OPENAI_API_KEY="sk-test")), OpenAIVisionHandler)
    h = from_env(env(LLM_PROVIDER="anthropic", ANTHROPIC_API_KEY="sk-ant-test", **{MODEL_ENV: "claude-x"}))
    assert isinstance(h, ClaudeVisionHandler) and h.model == "claude-x"
    assert "sk-ant-test" not in repr(vars(h))  # 키를 속성으로 들고 있지 않음
    assert from_env(env(LLM_PROVIDER="anthropic")) is None


def test_claude_handler_reads_table_and_counts_tokens():
    rows = json.dumps({"rows": [["기간", "매출"], ["2Q26", " 1,674.9 "]]}, ensure_ascii=False)
    fake = FakeMessages(rows)
    h = ClaudeVisionHandler(model="claude-x", client=fake)
    res = h(_req())
    assert res.tables == [[["기간", "매출"], ["2Q26", "1,674.9"]]]
    assert (h.usage.calls, h.usage.input_tokens, h.usage.output_tokens) == (1, 500, 60)
    assert fake.calls[0]["model"] == "claude-x" and "output_config" in fake.calls[0]


def test_claude_handler_describe_has_no_schema_and_cut_answer_is_an_error():
    fake = FakeMessages("막대 차트 설명")
    assert ClaudeVisionHandler(model="m", client=fake)(_req(VisionTask.DESCRIBE)).description == "막대 차트 설명"
    assert "output_config" not in fake.calls[0]
    for stop in ("max_tokens", "refusal"):
        with pytest.raises(VisionFormatError, match=stop):
            ClaudeVisionHandler(model="m", client=FakeMessages("{", stop_reason=stop))(_req())


def test_claude_handler_requires_key():
    with pytest.raises(ValueError):
        ClaudeVisionHandler(api_key="", model="m")


# ─── 적재 보정·공시 요약 ─────────────────────────────────────


def test_repair_llm_asks_claude_with_image_and_schema():
    fake = FakeMessages('{"note": "표 그림"}')
    llm = repair.Llm(Settings("anthropic", "k", "claude-x"), client=fake)
    assert llm.ask("원인을 가려라", {"type": "object"}, "note", image=PNG) == {"note": "표 그림"}
    content = fake.calls[0]["messages"][0]["content"]
    assert [c["type"] for c in content] == ["image", "text"] and llm.model == "claude-x"


def test_summarizer_asks_claude_for_sentences():
    fake = FakeMessages(json.dumps({"sentences": ["매출액은 늘었다."]}, ensure_ascii=False))
    assert summaries.Summarizer(Settings("anthropic", "k", "claude-x"), client=fake).ask("요약하라") == ["매출액은 늘었다."]
    assert fake.calls[0]["output_config"]["format"]["schema"]["required"] == ["sentences"]


# ─── 잘린 답 (#983 리뷰) ───────────────────────────────────────


def test_cut_answer_is_retryable_not_a_parse_error():
    from vision.llm import IncompleteAnswer

    cut = FakeMessages('{"sentences": ["잘린', stop_reason="max_tokens")
    with pytest.raises(IncompleteAnswer) as e:
        summaries.Summarizer(Settings("anthropic", "k", "claude-x"), client=cut).ask("요약하라")
    assert not isinstance(e.value, ValueError)   # 요약은 ValueError만 영구 실패로 저장한다
    with pytest.raises(IncompleteAnswer):
        repair.Llm(Settings("anthropic", "k", "claude-x"), client=FakeMessages("{", stop_reason="max_tokens")).ask(
            "p", {"type": "object"}, "n")


def test_cut_summary_is_not_cached_as_permanent_failure(tmp_path):
    cut = FakeMessages('{"sentences": ["잘린', stop_reason="max_tokens")
    llm = summaries.Summarizer(Settings("anthropic", "k", "claude-x"), client=cut)
    item = {"documentKey": "doc-1"}
    result = summaries.attach([(item, "원문 123")], tmp_path, llm, log=lambda _: None)
    assert result["summary_failed"] == ["doc-1"]   # 다음 적재에서 다시 시도한다
    assert not list((tmp_path / "summaries").glob("*.json"))


# ─── 작업의 관리자 AI 설정 (#988) ───────────────────────────────


@pytest.fixture
def job_setting():
    """job-shell 실행기처럼 작업의 관리자 설정을 담고, research 키 조회를 흉내 낸다."""
    import httpx
    from job_shell import llm as job_llm

    job_llm.set_key_client(job_llm.KeyClient("http://research:8080", "k", transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json={"data": {"apiKey": "sk-ant-job-0000"}}))))
    tokens = job_llm.begin({"llm": {"setting_version": 5, "provider": "anthropic", "model": "claude-job"}})
    yield job_llm
    job_llm.end(tokens)
    job_llm.set_key_client(None)


def test_job_setting_wins_over_env(job_setting):
    got = settings(env(OPENAI_API_KEY="sk-env"))
    assert got == Settings("anthropic", "sk-ant-job-0000", "claude-job")
    assert isinstance(from_env(env(OPENAI_API_KEY="sk-env")), ClaudeVisionHandler)


def test_calls_are_recorded_for_the_result(job_setting):
    fake = FakeMessages(json.dumps({"sentences": ["요약"]}, ensure_ascii=False))
    summaries.Summarizer(settings(), client=fake).ask("요약하라")
    assert job_setting.annotate({})["llm"] == {"settingVersion": 5, "used": [{"provider": "anthropic", "model": "claude-job"}]}
