import base64

import numpy as np

from conftest import FakeEmbedders


def _vectors(body: dict) -> np.ndarray:
    return np.frombuffer(base64.b64decode(body["vectors"]), dtype=np.float32).reshape(body["shape"])


def test_health(api):
    assert api.get("/health").json() == {"status": "ok"}


def test_embed는_float32_벡터를_그대로_돌려준다(api, fakes):
    embedders, _ = fakes
    texts = ["영업이익", "매출액 증가"]

    res = api.post("/embed", json={"model": "org/embed", "revision": "r1", "texts": texts})

    assert res.status_code == 200
    body = res.json()
    assert body["device"] == "cpu" and body["shape"] == [2, 4]
    expected = FakeEmbedders().encode("org/embed", "r1", texts)
    got = _vectors(body)
    assert got.dtype == np.float32 and np.array_equal(got, expected)
    assert embedders.calls == [("org/embed", "r1", texts)]


def test_embed는_요청한_문장_수_그대로_한_번에_처리한다(api, fakes):
    embedders, _ = fakes
    texts = [f"문장{i}" for i in range(300)]

    api.post("/embed", json={"model": "m", "texts": texts})

    assert len(embedders.calls) == 1 and embedders.calls[0][2] == texts


def test_embed_빈_목록과_모델_누락(api):
    assert api.post("/embed", json={"model": "m", "texts": []}).status_code == 200
    assert api.post("/embed", json={"texts": ["a"]}).status_code == 422


def test_predict는_출력과_모델_정보를_돌려준다(api, fakes):
    _, predictor = fakes

    res = api.post("/predict", json={"input": {"a": 1}})

    assert res.status_code == 200
    assert res.json()["output"] == {"tuple_prediction": {"analysis_type": "x"}}
    assert res.json()["model"]["revision"] == "a" * 40 and res.json()["device"] == "cpu"
    assert predictor.inputs == [{"a": 1}]


def test_predict_입력이_틀리면_422(api):
    res = api.post("/predict", json={"input": {"bad": True}})

    assert res.status_code == 422


def test_metrics는_요청과_임베딩_지표를_낸다(api):
    api.post("/embed", json={"model": "metrics-model", "texts": ["a", "b"]})
    body = api.get("/metrics").text

    assert 'http_server_requests_total{method="POST",route="/embed",status="200"}' in body
    assert 'model_embed_texts_total{device="cpu",model="metrics-model"} 2.0' in body
    assert "model_embed_seconds_bucket" in body


def test_predict_levers는_레버_순서대로_결과를_돌려준다(api, fakes):
    _, predictor = fakes
    levers = [{"mode": "AUTO"}, {"mode": "EARN_REVIEW"}, {"mode": "INITIATION", "broker_code": "B1"}]

    res = api.post("/predict/levers", json={"input": {"a": 1}, "levers": levers})

    assert res.status_code == 200
    body = res.json()
    assert [o["lever"] for o in body["outputs"]] == levers
    assert body["model"] == predictor.info and body["device"] == "cpu"
    assert predictor.lever_calls == [({"a": 1}, levers)]


def test_predict_levers는_하나라도_틀리면_전체_422(api):
    res = api.post("/predict/levers", json={"input": {"a": 1}, "levers": [{"mode": "AUTO"}, {"bad": True}]})

    assert res.status_code == 422 and "outputs" not in res.json()


def test_predict_levers는_레버_개수를_제한한다(api):
    assert api.post("/predict/levers", json={"input": {"a": 1}, "levers": []}).status_code == 422
    assert api.post("/predict/levers", json={"input": {"a": 1}, "levers": [{}] * 17}).status_code == 422
    assert api.post("/predict/levers", json={"input": {"a": 1}, "levers": [{}] * 16}).status_code == 200


def test_predict_는_그대로다(api, fakes):
    _, predictor = fakes
    api.post("/predict", json={"input": {"a": 1}})

    assert predictor.inputs == [{"a": 1}] and predictor.lever_calls == []


def test_metrics는_레버_묶음_지표를_낸다(api):
    from prometheus_client import REGISTRY

    before = REGISTRY.get_sample_value("model_predict_levers_total", {"device": "cpu"}) or 0.0
    api.post("/predict/levers", json={"input": {"a": 1}, "levers": [{}, {}, {}]})
    body = api.get("/metrics").text

    assert 'http_server_requests_total{method="POST",route="/predict/levers",status="200"}' in body
    assert REGISTRY.get_sample_value("model_predict_levers_total", {"device": "cpu"}) == before + 3
    assert "model_predict_levers_seconds_bucket" in body
