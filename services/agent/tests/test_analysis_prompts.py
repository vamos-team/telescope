"""지침 md의 출력 예시가 코드가 받는 모양과 맞는지 본다. 지침을 고쳐 모양이 어긋나면 여기서 잡힌다."""

import json
import re

import pytest

from analysis.llm import PROMPT_DIR, system_prompt
from analysis.nodes.claims import ExtractOut
from analysis.nodes.judge import JudgeOut
from analysis.nodes.write import WriteOut

BLOCK_RE = re.compile(r"```json\n(.*?)\n```", re.S)


def blocks(step: str) -> list[dict]:
    return [json.loads(b) for b in BLOCK_RE.findall((PROMPT_DIR / f"{step}.md").read_text(encoding="utf-8"))]


@pytest.mark.parametrize("step, model", [("extract_claims", ExtractOut), ("judge", JudgeOut), ("write", WriteOut)])
def test_output_example_matches_model(step, model):
    *_, output = blocks(step)  # 마지막 예시가 출력이다
    model.model_validate(output)


def test_judge_example_cites_come_from_candidates():
    data, output = blocks("judge")
    cites = {c["cite"] for c in data["candidates"]}
    assert {e["cite"] for e in output["evidence"]} <= cites


def test_system_prompt_joins_common_rules():
    text = system_prompt("judge")
    assert text.startswith("# 공통 규칙") and "# 단계: 판정과 다음 검색어" in text
