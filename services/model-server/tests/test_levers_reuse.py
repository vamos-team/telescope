"""레버 묶음 예측의 임베딩 재사용(jupeter.py). 모델 없이 가짜 임베더·예측기로 돈다."""
import sys
import threading
import types

import numpy as np
import pytest

from jupeter import JupeterBackend, ReusableEmbedder


class CountingEmbedder:
    def __init__(self) -> None:
        self.calls: list[tuple[tuple, dict]] = []

    def encode(self, texts, **kwargs):
        self.calls.append((tuple(texts), kwargs))
        return np.array([[float(len(t)), 1.0] for t in texts], dtype=np.float32)


class FakeInput:
    def __init__(self, data: dict) -> None:
        self.data = data

    @classmethod
    def model_validate(cls, data: dict) -> "FakeInput":
        if data["lever"].get("bad"):
            raise ValueError("레버가 틀렸습니다")
        return cls(data)


class FakeOutput:
    def __init__(self, value) -> None:
        self.value = value

    def model_dump(self, mode: str = "json"):
        return self.value


class FakePredictor:
    """레버와 무관한 문장 임베딩을 하고, 결과에 레버와 임베딩 값을 담는다(Jupeter와 같은 호출 방식)."""

    def __init__(self, embedder) -> None:
        self.embedder = embedder

    def predict(self, req: FakeInput) -> FakeOutput:
        embs = self.embedder.encode(req.data["texts"], batch_size=64, normalize_embeddings=True)
        embs[0, 1] += 100.0  # 호출한 쪽이 결과를 바꿔도 다음 레버에 새지 않아야 한다
        return FakeOutput({"lever": req.data["lever"], "emb": embs.tolist()})


@pytest.fixture(autouse=True)
def fake_schema(monkeypatch):
    mod = types.ModuleType("jupeter_v1.schema")
    mod.PredictionInput = FakeInput
    monkeypatch.setitem(sys.modules, "jupeter_v1", types.ModuleType("jupeter_v1"))
    monkeypatch.setitem(sys.modules, "jupeter_v1.schema", mod)


def _backend():
    inner = CountingEmbedder()
    emb = ReusableEmbedder(inner)
    return JupeterBackend(FakePredictor(emb), {"name": "m"}, "cpu", emb), inner


def test_묶음은_임베딩을_한_번만_하고_결과는_단건과_같다():
    backend, inner = _backend()
    payload = {"texts": ["가나", "다라마"]}
    levers = [{"mode": "AUTO"}, {"mode": "EARN_REVIEW"}, {"mode": "INITIATION"}]

    outs = backend.predict_levers(payload, levers)

    assert len(inner.calls) == 1
    singles = []
    for lever in levers:
        singles.append(backend._p.predict(FakeInput({**payload, "lever": lever})).model_dump())
    assert outs == singles
    assert [o["lever"] for o in outs] == levers


def test_묶음_밖에서는_매번_임베딩한다():
    backend, inner = _backend()

    backend._p.predict(FakeInput({"texts": ["가"], "lever": {}}))
    backend._p.predict(FakeInput({"texts": ["가"], "lever": {}}))

    assert len(inner.calls) == 2


def test_레버가_하나라도_틀리면_아무것도_돌리지_않는다():
    backend, inner = _backend()

    with pytest.raises(ValueError):
        backend.predict_levers({"texts": ["가"]}, [{"mode": "AUTO"}, {"bad": True}])

    assert inner.calls == []


def test_재사용은_묶음_안에서만_끝나면_비운다():
    backend, inner = _backend()

    backend.predict_levers({"texts": ["가"]}, [{}, {}])
    backend.predict_levers({"texts": ["가"]}, [{}, {}])

    assert len(inner.calls) == 2


def test_동시에_들어온_묶음의_임베딩은_섞이지_않는다():
    inner = CountingEmbedder()
    emb = ReusableEmbedder(inner)
    seen: dict[str, list] = {}
    start = threading.Barrier(2)

    def run(name: str, texts: list[str]) -> None:
        start.wait()
        with emb.reuse():
            seen[name] = [emb.encode(texts).tolist() for _ in range(3)]

    threads = [threading.Thread(target=run, args=("a", ["가"])), threading.Thread(target=run, args=("b", ["가나다"]))]
    [t.start() for t in threads]
    [t.join() for t in threads]

    assert all(row == [[1.0, 1.0]] for row in seen["a"]) and all(row == [[3.0, 1.0]] for row in seen["b"])
    assert len(inner.calls) == 2


def test_다른_문장이나_옵션이면_다시_계산한다():
    inner = CountingEmbedder()
    emb = ReusableEmbedder(inner)

    with emb.reuse():
        emb.encode(["가"], batch_size=1)
        emb.encode(["가"], batch_size=2)
        emb.encode(["나"], batch_size=1)
        emb.encode(["가"], batch_size=1)

    assert len(inner.calls) == 3


def test_텐서처럼_clone만_있는_결과도_재사용한다():
    class Tensorish:
        def __init__(self, v):
            self.v = v

        def clone(self):
            return Tensorish(list(self.v))

    class Inner:
        calls = 0

        def encode(self, texts, **kwargs):
            type(self).calls += 1
            return Tensorish([1.0, 2.0])

    emb = ReusableEmbedder(Inner())

    with emb.reuse():
        first = emb.encode(["가"])
        first.v[0] = 99.0
        second = emb.encode(["가"])

    assert Inner.calls == 1 and second.v == [1.0, 2.0] and second is not first
