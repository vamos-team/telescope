"""DuckDB 판 열기: 위치 검사, 한 번만 받기, 판별 분리, 읽기 전용, 상한 정리."""
import shutil
import threading
from pathlib import Path

import duckdb
import pytest

from config import Settings
from errors import Busy, DataVersionNotFound, InvalidDataVersion
from stores.duckdb.version import DataVersion, DataVersionStore, LimitedCursor


def _make_db(path: Path, marker: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(path))
    con.execute("CREATE TABLE marker AS SELECT ? AS v", [marker])
    con.close()
    return path


class FakeS3:
    """download_file만 흉내 낸다. 받은 횟수를 센다."""

    def __init__(self, objects: dict[str, Path]) -> None:
        self.objects = objects
        self.calls: list[str] = []
        self.lock = threading.Lock()

    def download_file(self, bucket: str, key: str, filename: str) -> None:
        with self.lock:
            self.calls.append(key)
        if key not in self.objects:
            raise RuntimeError("NoSuchKey")
        shutil.copy(self.objects[key], filename)


def _s3_store(tmp_path: Path, objects: dict[str, Path], **kw) -> tuple[DataVersionStore, FakeS3]:
    fake = FakeS3(objects)
    settings = Settings(internal_api_key="k", s3_bucket="bucket", aws_region="ap-northeast-2",
                        duckdb_cache_dir=str(tmp_path / "cache"), **kw)
    return DataVersionStore(settings, s3_client_factory=lambda: fake), fake


def _open(store: DataVersionStore, v: DataVersion):
    """빌렸다 바로 돌려준다. 상한 정리 전까지는 열린 채로 남는다."""
    with store.lease(v) as opened:
        return opened


def _marker(opened) -> str:
    return opened.cursor().execute("SELECT v FROM marker").fetchone()[0]


def test_data_version_accepts_camel_case_and_rejects_extra() -> None:
    v = DataVersion.model_validate({"id": 3, "duckdbPath": "duckdb/finance-7.duckdb"})
    assert (v.id, v.duckdb_path) == (3, "duckdb/finance-7.duckdb")
    with pytest.raises(ValueError):
        DataVersion.model_validate({"id": 3, "duckdbPath": "duckdb/finance-7.duckdb", "latest": True})
    with pytest.raises(ValueError):
        DataVersion.model_validate({"id": 0, "duckdbPath": "duckdb/finance-7.duckdb"})


@pytest.mark.parametrize("path", [
    "/duckdb/finance-7.duckdb",          # 절대 경로
    "duckdb/../secret/finance.duckdb",   # 경로 탈출
    "other/finance-7.duckdb",            # 허용 접두어 밖
    "duckdb/finance-7.csv",              # 판 파일이 아님
    "s3://bucket/duckdb/finance-7.duckdb",
])
def test_rejects_paths_outside_allowed_location(tmp_path: Path, path: str) -> None:
    store, fake = _s3_store(tmp_path, {})
    with pytest.raises(InvalidDataVersion):
        _open(store, DataVersion(id=1, duckdb_path=path))
    assert fake.calls == []


def test_downloads_once_and_reuses(tmp_path: Path) -> None:
    src = _make_db(tmp_path / "src" / "a.duckdb", "a")
    store, fake = _s3_store(tmp_path, {"duckdb/finance-7.duckdb": src})
    v = DataVersion(id=3, duckdb_path="duckdb/finance-7.duckdb")
    first, second = _open(store, v), _open(store, v)
    assert first is second
    assert fake.calls == ["duckdb/finance-7.duckdb"]
    assert _marker(first) == "a"


def test_concurrent_first_open_downloads_once(tmp_path: Path) -> None:
    src = _make_db(tmp_path / "src" / "a.duckdb", "a")
    store, fake = _s3_store(tmp_path, {"duckdb/finance-7.duckdb": src})
    v = DataVersion(id=3, duckdb_path="duckdb/finance-7.duckdb")
    threads = [threading.Thread(target=_open, args=(store, v)) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert fake.calls == ["duckdb/finance-7.duckdb"]


def test_versions_are_separate(tmp_path: Path) -> None:
    a = _make_db(tmp_path / "src" / "a.duckdb", "a")
    b = _make_db(tmp_path / "src" / "b.duckdb", "b")
    store, _ = _s3_store(tmp_path, {"duckdb/finance-1.duckdb": a, "duckdb/finance-2.duckdb": b})
    assert _marker(_open(store, DataVersion(id=1, duckdb_path="duckdb/finance-1.duckdb"))) == "a"
    assert _marker(_open(store, DataVersion(id=2, duckdb_path="duckdb/finance-2.duckdb"))) == "b"


def test_same_id_with_different_path_is_rejected(tmp_path: Path) -> None:
    a = _make_db(tmp_path / "src" / "a.duckdb", "a")
    store, _ = _s3_store(tmp_path, {"duckdb/finance-1.duckdb": a, "duckdb/finance-2.duckdb": a})
    _open(store, DataVersion(id=1, duckdb_path="duckdb/finance-1.duckdb"))
    with pytest.raises(InvalidDataVersion):
        _open(store, DataVersion(id=1, duckdb_path="duckdb/finance-2.duckdb"))


def test_opened_read_only(tmp_path: Path) -> None:
    src = _make_db(tmp_path / "src" / "a.duckdb", "a")
    store, _ = _s3_store(tmp_path, {"duckdb/finance-1.duckdb": src})
    opened = _open(store, DataVersion(id=1, duckdb_path="duckdb/finance-1.duckdb"))
    with pytest.raises(duckdb.Error):
        opened.cursor().execute("INSERT INTO marker VALUES ('x')")


def test_missing_object_is_not_replaced_by_another_version(tmp_path: Path) -> None:
    store, _ = _s3_store(tmp_path, {})
    with pytest.raises(DataVersionNotFound):
        _open(store, DataVersion(id=9, duckdb_path="duckdb/finance-9.duckdb"))
    assert not list((tmp_path / "cache").glob("*.part"))


def test_evicts_least_recently_used_and_deletes_file(tmp_path: Path) -> None:
    src = _make_db(tmp_path / "src" / "a.duckdb", "a")
    objects = {f"duckdb/finance-{i}.duckdb": src for i in range(1, 4)}
    store, _ = _s3_store(tmp_path, objects, duckdb_cache_max_versions=2)
    first = _open(store, DataVersion(id=1, duckdb_path="duckdb/finance-1.duckdb"))
    _open(store, DataVersion(id=2, duckdb_path="duckdb/finance-2.duckdb"))
    _open(store, DataVersion(id=3, duckdb_path="duckdb/finance-3.duckdb"))
    assert not first.local_path.exists()
    assert sorted(p.name for p in (tmp_path / "cache").glob("*.duckdb")) == ["2.duckdb", "3.duckdb"]


def test_local_root_mode_reads_files_inside_root_only(tmp_path: Path) -> None:
    _make_db(tmp_path / "data" / "finance-local.duckdb", "local")
    store = DataVersionStore(Settings(internal_api_key="k", duckdb_local_root=str(tmp_path / "data")))
    assert _marker(_open(store, DataVersion(id=1, duckdb_path="finance-local.duckdb"))) == "local"
    with pytest.raises(InvalidDataVersion):
        _open(store, DataVersion(id=2, duckdb_path="../finance-local.duckdb"))
    with pytest.raises(DataVersionNotFound):
        _open(store, DataVersion(id=3, duckdb_path="missing.duckdb"))


def test_version_in_use_is_closed_only_after_release(tmp_path: Path) -> None:
    src = _make_db(tmp_path / "src" / "a.duckdb", "a")
    objects = {f"duckdb/finance-{i}.duckdb": src for i in range(1, 4)}
    store, _ = _s3_store(tmp_path, objects, duckdb_cache_max_versions=1)
    with store.lease(DataVersion(id=1, duckdb_path="duckdb/finance-1.duckdb")) as first:
        _open(store, DataVersion(id=2, duckdb_path="duckdb/finance-2.duckdb"))   # 1이 목록에서 빠진다
        assert _marker(first) == "a" and first.local_path.exists()             # 쓰는 중이라 아직 열려 있다
    assert not first.local_path.exists()                                        # 다 쓰고 나서 닫고 지운다


def test_waiting_open_checks_path_again(tmp_path: Path) -> None:
    """같은 id를 처음 여는 중에 다른 위치로 들어온 요청은, 기다린 뒤에도 거절된다."""
    src = _make_db(tmp_path / "src" / "a.duckdb", "a")
    started, release = threading.Event(), threading.Event()

    class SlowS3(FakeS3):
        def download_file(self, bucket: str, key: str, filename: str) -> None:
            started.set()
            release.wait(5)
            super().download_file(bucket, key, filename)

    fake = SlowS3({"duckdb/finance-1.duckdb": src, "duckdb/finance-2.duckdb": src})
    settings = Settings(internal_api_key="k", s3_bucket="bucket", aws_region="ap-northeast-2",
                        duckdb_cache_dir=str(tmp_path / "cache"))
    store = DataVersionStore(settings, s3_client_factory=lambda: fake)
    errors: list[Exception] = []

    def other() -> None:
        try:
            _open(store, DataVersion(id=1, duckdb_path="duckdb/finance-2.duckdb"))
        except Exception as e:
            errors.append(e)

    first = threading.Thread(target=_open, args=(store, DataVersion(id=1, duckdb_path="duckdb/finance-1.duckdb")))
    first.start()
    started.wait(5)
    second = threading.Thread(target=other)
    second.start()
    release.set()
    first.join()
    second.join()
    assert len(errors) == 1 and isinstance(errors[0], InvalidDataVersion)


def test_broken_download_is_deleted(tmp_path: Path) -> None:
    broken = tmp_path / "src" / "broken.duckdb"
    broken.parent.mkdir(parents=True)
    broken.write_bytes(b"not a duckdb file")
    store, _ = _s3_store(tmp_path, {"duckdb/finance-1.duckdb": broken})
    with pytest.raises(DataVersionNotFound):
        _open(store, DataVersion(id=1, duckdb_path="duckdb/finance-1.duckdb"))
    assert list((tmp_path / "cache").iterdir()) == []


def test_opened_version_applies_memory_and_thread_limits(tmp_path: Path) -> None:
    """Pod 메모리 상한 안에서 돌도록 판마다 DuckDB 상한을 건다(#370)."""
    db = _make_db(tmp_path / "src" / "a.duckdb", "a")
    store, _ = _s3_store(tmp_path, {"duckdb/a.duckdb": db},
                         duckdb_memory_limit="128MB", duckdb_threads=1)
    opened = _open(store, DataVersion(id=1, duckdb_path="duckdb/a.duckdb"))
    con = opened.cursor()
    assert con.execute("SELECT current_setting('threads')").fetchone()[0] == 1
    limit = con.execute("SELECT current_setting('memory_limit')").fetchone()[0]
    assert limit.endswith("MiB") and float(limit.split()[0]) <= 128
    store.close()


def test_slow_memo_does_not_block_other_keys(tmp_path: Path) -> None:
    """검색 색인을 만드는 동안 다른 준비는 기다리지 않고, 같은 이름은 한 번만 만든다(#402)."""
    _make_db(tmp_path / "a.duckdb", "a")
    store = DataVersionStore(Settings(internal_api_key="k", duckdb_local_root=str(tmp_path)))
    with store.lease(DataVersion(id=1, duckdb_path="a.duckdb")) as opened:
        building, release, calls, results = threading.Event(), threading.Event(), [], []

        def slow() -> str:
            calls.append(1)
            building.set()
            assert release.wait(5)
            return opened.memo("inner", lambda: "색인")     # 준비 중에 다른 이름을 불러도 된다

        threads = [threading.Thread(target=lambda: results.append(opened.memo("slow", slow))) for _ in range(3)]
        for t in threads:
            t.start()
        assert building.wait(5)
        fast = threading.Thread(target=lambda: results.append(opened.memo("fast", lambda: "대시보드")))
        fast.start()
        fast.join(5)
        assert results == ["대시보드"]
        release.set()
        for t in threads:
            t.join(5)
        assert results == ["대시보드", "색인", "색인", "색인"] and calls == [1]
    store.close()


def test_limits_concurrent_queries(tmp_path: Path) -> None:
    """한 번에 정해진 수만 실행한다(#426). 넘치면 앞의 조회가 끝날 때까지 기다린다."""
    _make_db(tmp_path / "a.duckdb", "a")
    store = DataVersionStore(Settings(internal_api_key="k", duckdb_local_root=str(tmp_path), duckdb_max_queries=1))
    with store.lease(DataVersion(id=1, duckdb_path="a.duckdb")) as opened:
        done: list[str] = []
        with opened.slots:     # 실행 중인 조회가 자리를 쓰고 있다
            t = threading.Thread(target=lambda: done.append(opened.cursor().execute("SELECT v FROM marker").fetchone()[0]))
            t.start()
            t.join(0.3)
            assert t.is_alive() and done == []
        t.join(5)
        assert done == ["a"]
    store.close()


class _FakeCursor:
    """실행과 결과 읽기를 할 때 자리가 잡혀 있는지 적어 둔다."""

    def __init__(self, slots: threading.Semaphore, fail: bool = False) -> None:
        self.slots, self.fail, self.held = slots, fail, []

    def _note(self) -> None:
        free = self.slots.acquire(blocking=False)
        if free:
            self.slots.release()
        self.held.append(not free)

    def execute(self, *args) -> "_FakeCursor":
        self._note()
        return self

    def fetchall(self) -> list[tuple[int]]:
        self._note()
        if self.fail:
            raise duckdb.Error("late")
        return [(1,), (2,)]


def test_holds_slot_until_rows_are_read() -> None:
    """결과를 다 읽을 때까지 자리를 쓴다. 일부만 꺼내도 다음 조회가 멈추지 않는다(#426)."""
    slots = threading.Semaphore(1)
    fake = _FakeCursor(slots)
    cur = LimitedCursor(fake, slots, 1)
    rows = cur.execute("SELECT 1")
    assert fake.held == [True, True]
    assert slots.acquire(blocking=False)
    slots.release()
    assert rows.fetchone() == (1,)
    assert cur.execute("SELECT 1").fetchall() == [(1,), (2,)]
    assert rows.fetchall() == [(2,)] and rows.fetchone() is None


def test_releases_slot_when_reading_fails() -> None:
    """결과를 읽다가 오류가 나도 자리를 놓는다(#426)."""
    slots = threading.Semaphore(1)
    with pytest.raises(duckdb.Error):
        LimitedCursor(_FakeCursor(slots, fail=True), slots, 1).execute("SELECT 1")
    assert slots.acquire(blocking=False)


def test_rejects_when_waiting_too_long() -> None:
    """정해진 시간 안에 자리가 나지 않으면 거절하고, 남의 자리는 놓지 않는다(#426)."""
    slots = threading.Semaphore(1)
    with slots:
        with pytest.raises(Busy):
            LimitedCursor(_FakeCursor(slots), slots, 0.01).execute("SELECT 1")
        assert not slots.acquire(blocking=False)
