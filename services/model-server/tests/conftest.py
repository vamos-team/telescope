import copy
import json
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from main import create_app

FIXTURE = Path(__file__).parent / "fixtures" / "sample_97703.json"


@pytest.fixture(scope="session")
def _sample() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


@pytest.fixture
def sample_input(_sample: dict) -> dict:
    return copy.deepcopy(_sample["input"])


class FakeEmbedders:
    device = "cpu"

    def __init__(self) -> None:
        self.calls: list[tuple[str, str | None, list[str]]] = []

    def encode(self, model: str, revision: str | None, texts: list[str]) -> np.ndarray:
        self.calls.append((model, revision, texts))
        out = np.zeros((len(texts), 4), dtype=np.float32)
        for i, t in enumerate(texts):
            out[i] = [len(t), i, 0.1, 1 / 3]
        return out


class FakePredictor:
    device = "cpu"
    info = {"name": "org/model", "revision": "a" * 40, "embed_model": "org/embed", "embed_revision": "b" * 40}

    def __init__(self) -> None:
        self.inputs: list[dict] = []
        self.lever_calls: list[tuple[dict, list[dict]]] = []

    def predict(self, payload: dict) -> dict:
        self.inputs.append(payload)
        if "bad" in payload:
            raise ValueError("입력이 올바르지 않습니다")
        return {"tuple_prediction": {"analysis_type": "x"}}

    def predict_levers(self, payload: dict, levers: list[dict]) -> list[dict]:
        self.lever_calls.append((payload, levers))
        if "bad" in payload or any("bad" in lever for lever in levers):
            raise ValueError("입력이 올바르지 않습니다")
        return [{"tuple_prediction": {"analysis_type": "x"}, "lever": lever} for lever in levers]


@pytest.fixture
def fakes():
    return FakeEmbedders(), FakePredictor()


@pytest.fixture
def api(fakes):
    embedders, predictor = fakes
    app = create_app(embedders=embedders, predictor=predictor)
    with TestClient(app) as client:
        embedders.calls.clear()
        yield client
