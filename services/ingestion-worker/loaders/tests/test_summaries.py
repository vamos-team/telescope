from loaders import summaries


class FakeLlm:
    model = "fake"

    def __init__(self, *answers):
        self.answers, self.prompts = list(answers), []

    def ask(self, prompt):
        self.prompts.append(prompt)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


UNITS = [{"title": "I. 회사의 개요 > 1. 개요", "section_path": ["I. 회사의 개요", "1. 개요"], "text": "설립 1984년"},
         {"title": "III. 재무에 관한 사항 > 1. 요약재무정보", "section_path": ["III. 재무에 관한 사항", "1. 요약재무정보"],
          "text": "(단위: 백만원)\n[원문 표 dart:1#t7] 요약연결재무정보"},
         {"title": "III. 재무에 관한 사항 > 3. 연결재무제표 주석", "section_path": ["III. 재무에 관한 사항", "3. 연결재무제표 주석"],
          "text": "주석 999"}]
DOC = {"units": UNITS, "tables": [{"table_no": 7, "rows": [["구분", "당기"], ["매출액", "4,408,813"]]}]}


def test_source_text_takes_overview_and_financial_summary_tables_without_notes():
    text = summaries.source_text(DOC)

    assert "설립 1984년" in text and "매출액 | 4,408,813" in text
    assert "999" not in text


def test_sentence_with_a_number_missing_from_source_is_rewritten_then_dropped():
    llm = FakeLlm(["매출액은 4조 4,088억원이다."],
                  ["매출액은 4,408,813백만원이다.", "이익은 777백만원이다."])

    assert summaries.write(llm, summaries.source_text(DOC)) == "매출액은 4,408,813백만원이다."
    assert "4088" in llm.prompts[1]


def test_attach_reuses_saved_summary(tmp_path):
    llm = FakeLlm(["1984년에 설립했다."])
    first, second = {"documentKey": "dart:1"}, {"documentKey": "dart:1"}

    summaries.attach([(first, summaries.source_text(DOC))], tmp_path, llm)
    result = summaries.attach([(second, summaries.source_text(DOC))], tmp_path, llm)

    assert first["summary"] == second["summary"] == "1984년에 설립했다."
    assert second["summaryVersion"] == f"{summaries.PROMPT_VERSION}:fake"
    assert result == {"summaries": 1, "summary_failed": []} and len(llm.prompts) == 1


def test_attach_keeps_document_without_summary_when_generation_fails(tmp_path):
    item = {"documentKey": "dart:1"}

    result = summaries.attach([(item, summaries.source_text(DOC))], tmp_path, FakeLlm(RuntimeError("boom")), log=lambda _: None)

    assert "summary" not in item
    assert result == {"summaries": 0, "summary_failed": ["dart:1"]}


def test_failure_that_would_repeat_is_remembered_and_not_retried(tmp_path):
    llm = FakeLlm(["777이다."], ["777이다."])
    jobs = [({"documentKey": "dart:1"}, summaries.source_text(DOC))]

    first = summaries.attach(jobs, tmp_path, llm, log=lambda _: None)
    second = summaries.attach(jobs, tmp_path, llm, log=lambda _: None)

    assert first == second == {"summaries": 0, "summary_failed": []}
    assert len(llm.prompts) == 2 and "summary" not in jobs[0][0]


def test_stage_fingerprint_follows_key_and_model():
    from vision.llm import DEFAULT_MODEL, Settings

    assert summaries.fingerprint(None) == "off"
    # openai 기본 모델은 #983 전 지문과 같아 다시 요약하지 않는다
    assert summaries.fingerprint(Settings("openai", "key", DEFAULT_MODEL)) == f"{summaries.PROMPT_VERSION}:{DEFAULT_MODEL}"
    # 공급자나 모델을 바꾸면 지문이 바뀌어 다시 요약한다
    assert summaries.fingerprint(Settings("anthropic", "key", "claude-x")) == f"{summaries.PROMPT_VERSION}:anthropic:claude-x"
