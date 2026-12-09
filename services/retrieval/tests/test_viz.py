"""공통 시각화 스펙 ChartSpec v1과 회사 재무 프리셋(docs/ai/visualization.md)."""
from datetime import date

import pytest
from pydantic import ValidationError

from errors import InvalidQuery
from stores.duckdb import xbrl
from tests.conftest import VERSION
from viz.presets import PRESETS, V, _cell, _Ctx, build_preset, combine, ratio
from viz.spec import ChartSpec, schema_text, SCHEMA_PATH

REV_2025 = "[20260318000001:D320000#r0c0]"


def _build(cur, kind, company="SKT", period="y", basis="consolidated", unit="eok", as_of=None):
    return build_preset(cur, kind, company, period, basis, unit, as_of=as_of, same=xbrl.same_matches(cur),
                        data_version_id=1)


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


def _yoy(values: dict[str, float]) -> dict[str, float | None]:
    labels = sorted(values)
    ctx = _Ctx({"SKT": {"revenue": {k: V(v) for k, v in values.items()}}}, labels, "SKT", "eok")
    return {k: None if p.value is None else round(p.value, 6) for k, p in zip(labels, ctx.yoy("revenue"))}


def test_yoy_finds_year_ago_by_label_not_position() -> None:
    # 2023 사업보고서가 빠진 판: 2024는 2022와 견주지 않고 null
    assert _yoy({"2022": 100, "2024": 150, "2025": 165}) == {"2022": None, "2024": None, "2025": 10.0}
    # 2025Q2가 빠진 판: 2025Q3은 네 칸 앞(2024Q2)이 아니라 2024Q3과 견준다
    q = _yoy({"2024Q1": 100, "2024Q2": 100, "2024Q3": 200, "2024Q4": 100, "2025Q1": 110, "2025Q3": 300})
    assert q["2025Q1"] == 10.0 and q["2025Q3"] == 50.0
    assert _yoy({"2024": -5, "2025": 50})["2025"] is None    # 전년 값이 0 이하


def test_every_preset_builds_valid_spec(cur) -> None:
    for kind in PRESETS:
        for period in ("y", "q"):
            spec = _build(cur, kind, period=period)
            assert spec.kind == kind and spec.spec_version == 1


def test_yoy_heat_rows_match_the_dashboard_panel(cur) -> None:
    # 둘러보기 '주요 지표 전년 대비 증감' 패널의 행 이름과 같아야 요약·검토의 dash cite가 화면 행을 가리킨다
    spec = _build(cur, "yoy_heat", unit="eok")
    assert spec.chart_type == "kpis" and spec.labels == ["2025"]
    assert [s.name for s in spec.series] == ["매출", "영업이익", "영업이익률", "당기순이익", "영업활동 현금흐름",
                                             "부채비율", "자산총계", "현금및현금성자산"]
    assert _series(spec, "매출").points[0].cites == [REV_2025]
    assert _series(spec, "영업이익률").format == "percent"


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
    assert spec.chart_type == "hbars" and spec.labels == ["2025"]   # 마지막 기간 순위
    assert spec.series[0].name == "SKT"                    # 값 있는 회사가 앞, 값 없는 회사는 뒤
    assert len(_build(cur, "peer_opm", period="q").labels) == 1


def test_spec_rejects_inconsistent_shape(cur) -> None:
    data = _build(cur, "perf_combo").model_dump()
    with pytest.raises(ValidationError, match="점 수"):
        ChartSpec(**{**data, "labels": ["2024", "2025"]})
    with pytest.raises(ValidationError, match="오른쪽 축"):
        ChartSpec(**{**data, "chart_type": "bars"})
    bars = _build(cur, "bs_le").model_dump()
    with pytest.raises(ValidationError, match="오른쪽 축"):
        ChartSpec(**{**bars, "reference_lines": [{"value": 1, "label": "x", "axis": "right"}]})
    peer = _build(cur, "peer_opm").model_dump()
    with pytest.raises(ValidationError, match="hbars"):
        ChartSpec(**{**peer, "labels": ["2024", "2025"],
                     "series": [{**x, "points": x["points"] * 2} for x in peer["series"]],
                     "missing_count": peer["missing_count"] * 2})
    with pytest.raises(ValidationError, match="missing_count"):
        ChartSpec(**{**data, "missing_count": 99})


def test_screen_endpoint_returns_camel_case(api) -> None:
    r = api.post("/internal/v1/viz/chart", json={"dataVersion": VERSION, "kind": "perf_combo", "company": "SKT"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["chartType"] == "combo" and body["asOfDate"] is None
    assert body["dataset"] == {"dataVersionId": 1} and "dataVersionId" not in body
    assert body["series"][0]["points"][0]["publishedDate"] == "2026-03-18"
    assert api.post("/internal/v1/viz/chart", json={"dataVersion": VERSION, "kind": "nope"}).status_code == 422
    no_company = api.post("/internal/v1/viz/chart", json={"dataVersion": VERSION, "kind": "kpis"})
    assert no_company.status_code == 422 and no_company.json()["code"] == "INVALID_QUERY"
    assert api.post("/internal/v1/viz/chart", json={"dataVersion": VERSION, "kind": "peer_opm"}).status_code == 200
    assert api.post("/internal/v1/viz/chart",
                    json={"dataVersion": VERSION, "kind": "kpis", "company": "SK브로드밴드"}).status_code == 422


def test_company_is_required_except_for_peer_presets(cur) -> None:
    with pytest.raises(InvalidQuery, match="회사"):
        _build(cur, "perf_combo", company=None)
    peer = _build(cur, "peer_opm", company=None)
    assert not any(s.highlight for s in peer.series)


def test_cites_complete_marks_partial_evidence(cur) -> None:
    q4 = _build(cur, "perf_combo", period="q").series[0].points[1]
    assert q4.cites_complete and len(q4.cites) == 2       # 4분기 계산 값: 원본 둘 다 근거가 있다
    row = {"value": 5, "cite": None, "rcept_date": "2026-03-18",
           "derived": {"inputs": [{"cite": "[a#r0c0]"}, {"cite": None}]}}
    assert _cell(row) == V(5, ("[a#r0c0]",), "2026-03-18", complete=False)
    assert not _cell({"value": 5, "cite": None, "rcept_date": "2026-03-18"}).complete   # 주석에만 있는 값
    assert ratio([_cell(row)], [V(10, ("[b]",))])[0].complete is False


def test_schema_file_matches_model() -> None:
    assert SCHEMA_PATH.read_text(encoding="utf-8") == schema_text(), "python -m viz.spec 으로 다시 만드세요"


def test_ppe_depreciation_uses_magnitude() -> None:
    from viz.presets import _capex_combo
    data = {"SKT": {"capex": {"2023": V(3e11, ("[c]",))}, "ppe_depreciation": {"2023": V(-2e11, (), complete=False)}}}
    series, _ = _capex_combo(_Ctx(data, ["2023"], "SKT", "bil"))
    dep, rat = series[1][-1][0], series[2][-1][0]
    assert dep.value == pytest.approx(200) and rat.value == pytest.approx(150) and rat.complete is False


def test_quarterly_cash_flow_uses_ytd_difference(cur) -> None:
    spec = _build(cur, "cf_act", period="q")
    p = _series(spec, "영업활동").points[spec.labels.index("2025Q3")]
    assert p.value == pytest.approx((9_000 - 5_500) / 1e8) and not p.cites_complete   # 원본에 표 셀 근거 없음


def test_cached_preset_reuses_same_args_and_separates_different_args(data_root, monkeypatch) -> None:
    from config import Settings
    from stores.duckdb.version import DataVersion, DataVersionStore
    from tests.conftest import API_KEY, FIXTURE
    from viz import presets

    calls = 0
    orig = presets.build_preset

    def spy(*args, **kwargs):
        nonlocal calls
        calls += 1
        return orig(*args, **kwargs)

    monkeypatch.setattr(presets, "build_preset", spy)
    store = DataVersionStore(Settings(internal_api_key=API_KEY, duckdb_local_root=str(data_root)))
    try:
        with store.lease(DataVersion(id=1, duckdb_path=FIXTURE)) as opened:
            first = presets.cached_preset(opened, "perf_combo", "SKT", "y", "consolidated", "eok", as_of=None)
            second = presets.cached_preset(opened, "perf_combo", "SKT", "y", "consolidated", "eok", as_of=None)
            assert first is second and calls == 1

            # 인자(kind·company·period·basis·unit·as_of) 중 하나라도 다르면 새로 계산한다
            presets.cached_preset(opened, "kpis", "SKT", "y", "consolidated", "eok", as_of=None)
            presets.cached_preset(opened, "perf_combo", "KT", "y", "consolidated", "eok", as_of=None)
            presets.cached_preset(opened, "perf_combo", "SKT", "q", "consolidated", "eok", as_of=None)
            presets.cached_preset(opened, "perf_combo", "SKT", "y", "separate", "eok", as_of=None)
            presets.cached_preset(opened, "perf_combo", "SKT", "y", "consolidated", "bil", as_of=None)
            presets.cached_preset(opened, "perf_combo", "SKT", "y", "consolidated", "eok", as_of=date(2026, 3, 1))
            assert calls == 7

            # peer_opm은 늘 연결이므로 separate·consolidated가 같은 저장 결과를 공유한다
            p1 = presets.cached_preset(opened, "peer_opm", "SKT", "y", "consolidated", "eok", as_of=None)
            p2 = presets.cached_preset(opened, "peer_opm", "SKT", "y", "separate", "eok", as_of=None)
            assert p1 is p2 and calls == 8
    finally:
        store.close()


def test_cached_preset_drops_with_open_version_and_caps_entries(data_root, monkeypatch) -> None:
    from config import Settings
    from stores.duckdb.version import DataVersion, DataVersionStore
    from tests.conftest import API_KEY, FIXTURE
    from viz import presets

    calls = 0
    orig = presets.build_preset

    def spy(*args, **kwargs):
        nonlocal calls
        calls += 1
        return orig(*args, **kwargs)

    monkeypatch.setattr(presets, "build_preset", spy)
    monkeypatch.setattr(presets, "CHART_CACHE_MAX", 3)
    store = DataVersionStore(Settings(internal_api_key=API_KEY, duckdb_local_root=str(data_root),
                                      duckdb_cache_max_versions=1))
    try:
        with store.lease(DataVersion(id=1, duckdb_path=FIXTURE)) as v1:
            for day in (1, 2, 3):
                presets.cached_preset(v1, "perf_combo", "SKT", "y", "consolidated", "eok", as_of=date(2026, 3, day))
            # day=1을 다시 읽어 최근 사용으로 올린 뒤 day=4를 넣으면 day=2가 빠진다
            presets.cached_preset(v1, "perf_combo", "SKT", "y", "consolidated", "eok", as_of=date(2026, 3, 1))
            presets.cached_preset(v1, "perf_combo", "SKT", "y", "consolidated", "eok", as_of=date(2026, 3, 4))
            chart_keys = [k for k in v1.cache if k.startswith(presets.CHART_CACHE_PREFIX)]
            assert len(chart_keys) == 3 and calls == 4
            assert "same_matches" in v1.cache          # 차트 상한 정리가 다른 memo 키는 지우지 않는다
            assert presets.chart_cache_key("perf_combo", "SKT", "y", "consolidated", "eok", date(2026, 3, 2)) not in v1.cache
            assert presets.chart_cache_key("perf_combo", "SKT", "y", "consolidated", "eok", date(2026, 3, 1)) in v1.cache
            assert v1.memo_locks == {}

        # 다른 판(id=2)을 열면 판 1은 닫히며 저장 결과가 함께 사라지고, 판 2는 새로 계산한다
        with store.lease(DataVersion(id=2, duckdb_path=FIXTURE)) as v2:
            assert v1.cache == {} and v1.memo_locks == {}
            spec = presets.cached_preset(v2, "perf_combo", "SKT", "y", "consolidated", "eok", as_of=date(2026, 3, 1))
            assert spec.data_version_id == 2 and calls == 5
    finally:
        store.close()


def test_memo_keeps_lock_while_waiters_exist_and_times_out_with_busy(data_root) -> None:
    import threading
    import time

    from config import Settings
    from errors import Busy
    from stores.duckdb.version import DataVersion, DataVersionStore
    from tests.conftest import API_KEY, FIXTURE
    from viz import presets

    store = DataVersionStore(Settings(internal_api_key=API_KEY, duckdb_local_root=str(data_root),
                                      duckdb_max_queries=1, duckdb_max_wait_seconds=0.25))
    try:
        with store.lease(DataVersion(id=1, duckdb_path=FIXTURE)) as opened:
            # 1) 빌드 실패 시 대기자가 남아 있으면 같은 잠금을 유지해 중복 동시 빌드를 막는다
            entered = threading.Event()
            release_fail = threading.Event()
            active = 0
            max_active = 0
            attempt = 0

            def flaky() -> str:
                nonlocal active, max_active, attempt
                active += 1
                max_active = max(max_active, active)
                attempt += 1
                cur_attempt = attempt
                try:
                    if cur_attempt == 1:
                        entered.set()
                        assert release_fail.wait(5)
                        raise RuntimeError("boom")
                    time.sleep(0.05)
                    return "ok"
                finally:
                    active -= 1

            outcomes: list[object] = []

            def run_flaky():
                try:
                    outcomes.append(opened.memo("flaky", flaky))
                except RuntimeError as e:
                    outcomes.append(str(e))

            t1 = threading.Thread(target=run_flaky)
            t1.start()
            assert entered.wait(5)
            t2 = threading.Thread(target=run_flaky)
            t2.start()
            # t2가 잠금 대기 진입할 시간
            time.sleep(0.05)
            release_fail.set()
            t3 = threading.Thread(target=run_flaky)
            t3.start()
            for t in (t1, t2, t3):
                t.join(5)
            assert max_active == 1 and attempt == 2
            assert sorted(map(str, outcomes)) == ["boom", "ok", "ok"]
            assert opened.memo_locks == {}

            # 2) 캐시 적중은 SQL 슬롯이 차 있어도 즉시 반환되고, 미캐시 동시 요청은 max_wait 안에 모두 Busy로 실패한다
            hit = presets.cached_preset(opened, "kpis", "SKT", "y", "consolidated", "eok", as_of=None)
            with opened.slots:
                assert presets.cached_preset(opened, "kpis", "SKT", "y", "consolidated", "eok", as_of=None) is hit

                errors: list[Exception] = []

                def miss():
                    try:
                        presets.cached_preset(opened, "perf_combo", "SKT", "y", "consolidated", "eok", as_of=None)
                    except Exception as e:
                        errors.append(e)

                t0 = time.monotonic()
                threads = [threading.Thread(target=miss) for _ in range(3)]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join(5)
                elapsed = time.monotonic() - t0
                assert len(errors) == 3 and all(isinstance(e, Busy) for e in errors)
                assert elapsed < 0.6            # 3 * 0.25s로 누적되지 않고 1회 max_wait 안에 끝난다
                assert opened.memo_locks == {}
    finally:
        store.close()


def test_chart_wait_budget_shared_across_same_matches_and_sql_slots(data_root, monkeypatch):
    """한 차트 요청의 대기 예산이 콜드 same_matches와 후속 SQL 슬롯 전체에서 공유된다."""
    import threading
    import time

    from config import Settings
    from errors import Busy
    from stores.duckdb import xbrl
    from stores.duckdb.version import DataVersion, DataVersionStore
    from tests.conftest import API_KEY, FIXTURE
    from viz import presets

    class _ControlledSlots:
        def __init__(self, clock: list[float], first_delay: float) -> None:
            self._clock = clock
            self._first_delay = first_delay
            self.calls: list[float] = []

        def acquire(self, timeout: float = -1) -> bool:
            self.calls.append(timeout)
            if len(self.calls) == 1:
                assert timeout >= self._first_delay
                self._clock[0] += self._first_delay
                return True
            self._clock[0] += max(0.0, timeout)
            return False

        def release(self) -> None:
            pass

    # 1) 콜드·웜 same_matches 모두 첫 슬롯 0.75초 대기 후 다음 슬롯이 막히면 남은 0.25초만 기다리고 총 1.0초에 Busy
    for warm_same_matches in (False, True):
        store = DataVersionStore(Settings(internal_api_key=API_KEY, duckdb_local_root=str(data_root),
                                          duckdb_max_queries=1, duckdb_max_wait_seconds=1.0))
        try:
            with store.lease(DataVersion(id=1, duckdb_path=FIXTURE)) as opened:
                if warm_same_matches:
                    xbrl.cached_same_matches(opened)
                clock = [100.0]
                slots = _ControlledSlots(clock, first_delay=0.75)
                monkeypatch.setattr(opened, "slots", slots)
                monkeypatch.setattr(time, "monotonic", lambda: clock[0])

                with pytest.raises(Busy):
                    presets.cached_preset(opened, "perf_combo", "SKT", "y", "consolidated", "eok", as_of=None)

                assert len(slots.calls) == 2
                assert slots.calls[0] == pytest.approx(1.0)
                assert slots.calls[1] == pytest.approx(0.25)
                assert clock[0] - 100.0 == pytest.approx(1.0)
                assert opened.memo_locks == {}
        finally:
            monkeypatch.undo()
            store.close()

    # 2) 콜드 same_matches 잠금이 다른 스레드에 잡혀 있어도 차트 요청은 max_wait 안에 Busy로 종료된다
    store = DataVersionStore(Settings(internal_api_key=API_KEY, duckdb_local_root=str(data_root),
                                      duckdb_max_queries=1, duckdb_max_wait_seconds=0.2))
    try:
        with store.lease(DataVersion(id=1, duckdb_path=FIXTURE)) as opened:
            entered = threading.Event()
            release = threading.Event()

            def slow_same():
                entered.set()
                assert release.wait(5)
                return {}

            holder = threading.Thread(target=lambda: opened.memo("same_matches", slow_same))
            holder.start()
            assert entered.wait(5)
            try:
                t0 = time.monotonic()
                with pytest.raises(Busy):
                    presets.cached_preset(opened, "perf_combo", "SKT", "y", "consolidated", "eok", as_of=None)
                assert time.monotonic() - t0 < 0.6
            finally:
                release.set()
                holder.join(5)
            assert opened.memo_locks == {}
    finally:
        store.close()
