"""공통 시각화 스펙 ChartSpec v1과 회사 재무 프리셋(docs/ai/visualization.md)."""
from datetime import date

import pytest
from pydantic import ValidationError

from stores.duckdb import xbrl
from tests.conftest import VERSION
from viz.presets import PRESETS, V, build_preset, combine, ratio, yoy
from viz.spec import ChartSpec

REV_2025 = "[20260318000001:D320000#r0c0]"


def _build(cur, kind, **kw):
    kw.setdefault("as_of", None)
    return build_preset(cur, kind, same=xbrl.same_matches(cur), data_version_id=1, **kw)


def _series(spec, name):
    return next(s for s in spec.series if s.name == name)


def test_combine_keeps_all_cites_latest_date_and_drops_missing() -> None:
    a = [V(10, ("[a]",), "2026-03-18"), V(None), V(5, ("[a2]",), "2025-01-01")]
    b = [V(2, ("[b]", "[a]"), "2025-11-14"), V(3, ("[b2]",), "2025-01-01"), V(0, ("[b3]",), "2025-01-01")]
    out = ratio(a, b)
    assert out[0] == V(500.0, ("[a]", "[b]"), "2026-03-18")
    assert out[1].value is None and out[1].cites == ()      # 입력이 없으면 근거도 없다
    assert out[2].value is None                             # 분모 0
    assert combine(lambda x, y: x - y, a, b)[0].value == 8


def test_yoy_uses_lag_and_skips_non_positive_base() -> None:
    xs = [V(100), V(110), V(-5), V(50)]
    assert [round(v.value, 6) if v.value is not None else None for v in yoy(xs, 1)] == [None, 10.0, -104.545455, None]
    assert [v.value for v in yoy(xs, 4)] == [None] * 4


def test_every_preset_builds_valid_spec(cur) -> None:
    for kind in PRESETS:
        for period in ("y", "q"):
            spec = _build(cur, kind, period=period)
            assert spec.kind == kind and spec.spec_version == 1


def test_annual_combo_values_are_scaled_and_cited(cur) -> None:
    spec = _build(cur, "perf_combo", unit="eok")
    assert spec.chart_type == "combo" and spec.labels == ["2025"] and spec.unit_label == "억원"
    rev, opm = _series(spec, "매출"), _series(spec, "영업이익률")
    assert rev.points[0].value == pytest.approx(17_000 / 1e8)
    assert rev.points[0].cites == [REV_2025] and rev.points[0].published_date == "2026-03-18"
    assert opm.format == "percent" and opm.axis == "right" and opm.mark == "line"
    assert opm.points[0].value == pytest.approx(10.0)
    assert REV_2025 in opm.points[0].cites and len(opm.points[0].cites) == 2


def test_quarterly_q4_is_derived_and_missing_counted(cur) -> None:
    spec = _build(cur, "perf_combo", period="q", unit="eok")
    assert spec.labels == ["2025Q3", "2025Q4", "2026Q1"]
    rev, op = _series(spec, "매출"), _series(spec, "영업이익")
    q4 = rev.points[1]
    assert q4.value == pytest.approx((17_000 - 12_700) / 1e8)
    assert q4.cites == [REV_2025, "[20251114000001:D320000#r0c1]"]  # 계산 값은 원본 둘의 근거
    assert op.points[1].value == pytest.approx((1_700 - 1_300) / 1e8)
    assert op.points[2].value is None                      # 2026 1분기 영업이익 없음
    assert spec.missing_count == sum(p.value is None for s in spec.series for p in s.points) > 0


def test_as_of_excludes_later_filings_without_fallback(cur) -> None:
    spec = _build(cur, "perf_combo", as_of=date(2026, 3, 1))
    assert spec.labels == [] and all(s.points == [] for s in spec.series)
    assert spec.as_of_date == "2026-03-01"
    q = _build(cur, "perf_combo", period="q", as_of=date(2026, 3, 1))
    assert q.labels == ["2025Q3"]


def test_peer_preset_covers_three_companies_on_consolidated(cur) -> None:
    spec = _build(cur, "peer_opm", company="KT", basis="separate")
    assert spec.companies == ["SKT", "KT", "LGU+"] and spec.basis == "consolidated"
    assert [(s.name, s.highlight) for s in spec.series] == [("SKT", False), ("KT", True), ("LGU+", False)]
    assert _series(spec, "SKT").points[0].value == pytest.approx(10.0)
    assert _series(spec, "KT").points[0].value is None     # KT 영업이익 미적재


def test_spec_rejects_inconsistent_shape(cur) -> None:
    data = _build(cur, "perf_combo").model_dump()
    with pytest.raises(ValidationError, match="점 수"):
        ChartSpec(**{**data, "labels": ["2024", "2025"]})
    with pytest.raises(ValidationError, match="오른쪽 축"):
        ChartSpec(**{**data, "chart_type": "bars"})
    with pytest.raises(ValidationError, match="missing_count"):
        ChartSpec(**{**data, "missing_count": 99})


def test_screen_endpoint_returns_camel_case(api) -> None:
    r = api.post("/internal/v1/viz/chart", json={"dataVersion": VERSION, "kind": "perf_combo", "unit": "eok"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["chartType"] == "combo" and body["dataVersionId"] == 1 and body["asOfDate"] is None
    assert body["series"][0]["points"][0]["publishedDate"] == "2026-03-18"
    assert api.post("/internal/v1/viz/chart", json={"dataVersion": VERSION, "kind": "nope"}).status_code == 422
    assert api.post("/internal/v1/viz/chart",
                    json={"dataVersion": VERSION, "kind": "kpis", "company": "SK브로드밴드"}).status_code == 422
