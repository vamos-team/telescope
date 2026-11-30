import copy
import json
from pathlib import Path

import pytest

FIXTURE = Path(__file__).parent / "fixtures" / "sample_97703.json"


@pytest.fixture(scope="session")
def _sample() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


@pytest.fixture
def sample_input(_sample: dict) -> dict:
    """학습 데이터의 sample 97703을 입력 스키마로 옮긴 것(청크 없음)."""
    return copy.deepcopy(_sample["input"])


@pytest.fixture
def expected(_sample: dict) -> dict:
    """같은 샘플의 학습 텐서(float16 저장본)."""
    return _sample["expected"]
