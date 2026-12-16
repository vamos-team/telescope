import copy
import json
from pathlib import Path

import pytest

FIXTURE = Path(__file__).parent / "fixtures" / "sample_97703.json"


@pytest.fixture(autouse=True)
def _default_llm_provider(monkeypatch):
    """셸에 LLM_PROVIDER·ANTHROPIC_API_KEY가 있어도 시험은 기본 공급자(openai)로 돈다(#983). 바꾸는 시험은 직접 넣는다."""
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


@pytest.fixture(scope="session")
def _sample() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


@pytest.fixture
def sample_input(_sample: dict) -> dict:
    """학습 데이터의 sample 97703을 입력 스키마로 옮긴 것(청크 없음)."""
    return copy.deepcopy(_sample["input"])

