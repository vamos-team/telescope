"""DuckDB 판 열기: 위치 검사, 한 번만 받기, 판별 분리, 읽기 전용, 상한 정리."""
import shutil
import threading
from pathlib import Path

import duckdb
import pytest

from config import Settings
from data_version import DataVersion, DataVersionStore
from errors import DataVersionNotFound, InvalidDataVersion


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
        store.open(DataVersion(id=1, duckdb_path=path))
    assert fake.calls == []


def test_downloads_once_and_reuses(tmp_path: Path) -> None:
    src = _make_db(tmp_path / "src" / "a.duckdb", "a")
    store, fake = _s3_store(tmp_path, {"duckdb/finance-7.duckdb": src})
    v = DataVersion(id=3, duckdb_path="duckdb/finance-7.duckdb")
    first, second = store.open(v), store.open(v)
    assert first is second
    assert fake.calls == ["duckdb/finance-7.duckdb"]
    assert _marker(first) == "a"


def test_concurrent_first_open_downloads_once(tmp_path: Path) -> None:
    src = _make_db(tmp_path / "src" / "a.duckdb", "a")
    store, fake = _s3_store(tmp_path, {"duckdb/finance-7.duckdb": src})
    v = DataVersion(id=3, duckdb_path="duckdb/finance-7.duckdb")
    threads = [threading.Thread(target=store.open, args=(v,)) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert fake.calls == ["duckdb/finance-7.duckdb"]


def test_versions_are_separate(tmp_path: Path) -> None:
    a = _make_db(tmp_path / "src" / "a.duckdb", "a")
    b = _make_db(tmp_path / "src" / "b.duckdb", "b")
    store, _ = _s3_store(tmp_path, {"duckdb/finance-1.duckdb": a, "duckdb/finance-2.duckdb": b})
    assert _marker(store.open(DataVersion(id=1, duckdb_path="duckdb/finance-1.duckdb"))) == "a"
    assert _marker(store.open(DataVersion(id=2, duckdb_path="duckdb/finance-2.duckdb"))) == "b"


def test_same_id_with_different_path_is_rejected(tmp_path: Path) -> None:
    a = _make_db(tmp_path / "src" / "a.duckdb", "a")
    store, _ = _s3_store(tmp_path, {"duckdb/finance-1.duckdb": a, "duckdb/finance-2.duckdb": a})
    store.open(DataVersion(id=1, duckdb_path="duckdb/finance-1.duckdb"))
    with pytest.raises(InvalidDataVersion):
        store.open(DataVersion(id=1, duckdb_path="duckdb/finance-2.duckdb"))


def test_opened_read_only(tmp_path: Path) -> None:
    src = _make_db(tmp_path / "src" / "a.duckdb", "a")
    store, _ = _s3_store(tmp_path, {"duckdb/finance-1.duckdb": src})
    opened = store.open(DataVersion(id=1, duckdb_path="duckdb/finance-1.duckdb"))
    with pytest.raises(duckdb.Error):
        opened.cursor().execute("INSERT INTO marker VALUES ('x')")


def test_missing_object_is_not_replaced_by_another_version(tmp_path: Path) -> None:
    store, _ = _s3_store(tmp_path, {})
    with pytest.raises(DataVersionNotFound):
        store.open(DataVersion(id=9, duckdb_path="duckdb/finance-9.duckdb"))
    assert not list((tmp_path / "cache").glob("*.part"))


def test_evicts_least_recently_used_and_deletes_file(tmp_path: Path) -> None:
    src = _make_db(tmp_path / "src" / "a.duckdb", "a")
    objects = {f"duckdb/finance-{i}.duckdb": src for i in range(1, 4)}
    store, _ = _s3_store(tmp_path, objects, duckdb_cache_max_versions=2)
    first = store.open(DataVersion(id=1, duckdb_path="duckdb/finance-1.duckdb"))
    store.open(DataVersion(id=2, duckdb_path="duckdb/finance-2.duckdb"))
    store.open(DataVersion(id=3, duckdb_path="duckdb/finance-3.duckdb"))
    assert not first.local_path.exists()
    assert sorted(p.name for p in (tmp_path / "cache").glob("*.duckdb")) == ["2.duckdb", "3.duckdb"]


def test_local_root_mode_reads_files_inside_root_only(tmp_path: Path) -> None:
    _make_db(tmp_path / "data" / "finance-local.duckdb", "local")
    store = DataVersionStore(Settings(internal_api_key="k", duckdb_local_root=str(tmp_path / "data")))
    assert _marker(store.open(DataVersion(id=1, duckdb_path="finance-local.duckdb"))) == "local"
    with pytest.raises(InvalidDataVersion):
        store.open(DataVersion(id=2, duckdb_path="../finance-local.duckdb"))
    with pytest.raises(DataVersionNotFound):
        store.open(DataVersion(id=3, duckdb_path="missing.duckdb"))
