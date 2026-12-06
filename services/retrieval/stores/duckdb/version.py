"""DuckDB 판(dataVersion) 열기. 판은 PostgreSQL(backend)이 관리하고, 부르는 쪽이 요청마다 알려 준다.

    화면:   research ─ 조회마다 지금 쓰는 판 ─▶ /internal/v1 (본문 dataVersion)
    agent:  backend ─ 작업 요청에 판 ─▶ agent ─ 작업 내내 같은 판 ─▶ retrieval

retrieval은 판을 고르지 않는다. 받은 판이 틀리면 거절하고, 최신 판이나 설정값으로 대신 열지 않는다.
처음 보는 판은 S3에서 Pod 로컬 폴더로 한 번만 받고 read_only로 연다. 판 id별로 열어 두고,
상한을 넘으면 오래 안 쓴 판부터 목록에서 뺀다. 그 판을 아직 쓰는 조회가 있으면 마지막 조회가 끝난 뒤 닫고 지운다.
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import duckdb
from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from config import Settings
from errors import Busy, DataVersionNotFound, InvalidDataVersion

logger = logging.getLogger(__name__)

_KEY = re.compile(r"[A-Za-z0-9._/-]+\.duckdb")


class DataVersion(BaseModel):
    """backend가 알려 주는 판. id는 data_version.id, duckdbPath는 그 판 파일의 S3 키."""
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid", frozen=True)

    id: int = Field(gt=0)
    duckdb_path: str = Field(min_length=1, max_length=512)


class Rows:
    """다 읽어 둔 조회 결과. DuckDB 커서처럼 fetchall()·fetchone()으로 꺼낸다."""

    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self._rows = iter(rows)

    def fetchall(self) -> list[tuple[Any, ...]]:
        """남은 행을 모두 돌려준다."""
        return list(self._rows)

    def fetchone(self) -> tuple[Any, ...] | None:
        """다음 행 하나를 돌려준다. 없으면 None."""
        return next(self._rows, None)


class LimitedCursor:
    """동시에 실행하는 조회 수를 제한하는 커서. 여러 조회가 겹치면 DuckDB 메모리 상한을 넘겨 실패한다(#426)."""

    def __init__(self, cursor: duckdb.DuckDBPyConnection, slots: threading.Semaphore, max_wait: float,
                 deadline: float | None = None) -> None:
        self._cursor, self._slots, self._max_wait, self._deadline = cursor, slots, max_wait, deadline

    def execute(self, *args: Any) -> Rows:
        """조회를 실행하고 결과를 다 읽은 뒤 자리를 놓는다. DuckDB는 결과가 크면 읽는 동안에도 조회를 계속 실행한다.
        정해진 시간 안에 자리가 나지 않으면 Busy로 거절한다."""
        if self._deadline is None:
            acquired = self._slots.acquire(timeout=self._max_wait)
        else:
            remaining = self._deadline - time.monotonic()
            acquired = remaining > 0 and self._slots.acquire(timeout=remaining)
        if not acquired:
            logger.warning("DuckDB 조회가 밀려 거절했습니다.")
            raise Busy("조회가 많아 지금은 처리할 수 없습니다.")
        try:
            return Rows(self._cursor.execute(*args).fetchall())
        finally:
            self._slots.release()


@dataclass
class OpenVersion:
    """열린 판. 조회마다 cursor()로 새 연결을 받아 쓴다(같은 판을 여러 스레드가 함께 읽는다)."""
    version: DataVersion
    local_path: Path
    connection: duckdb.DuckDBPyConnection
    downloaded: bool
    slots: threading.Semaphore = field(default_factory=lambda: threading.Semaphore(1))
    max_wait: float = 10.0
    cache: dict[str, Any] = field(default_factory=dict)   # 판마다 한 번 만드는 것(검색 색인 등)
    lock: threading.Lock = field(default_factory=threading.Lock)     # cache·memo_locks를 고칠 때만 잡는다
    memo_locks: dict[str, list[Any]] = field(default_factory=dict)  # key -> [Lock, waiters]
    users: int = 0          # 지금 이 판을 쓰는 조회 수(DataVersionStore._lock 안에서만 바꾼다)
    retired: bool = False   # 목록에서 빠졌다. 쓰는 조회가 끝나면 닫는다

    def cursor(self, max_wait: float | None = None, *, deadline: float | None = None) -> LimitedCursor:
        return LimitedCursor(self.connection.cursor(), self.slots,
                             self.max_wait if max_wait is None else max_wait,
                             deadline=deadline)

    def memo(self, key: str, build: Callable[[], Any], *,
             prefix_limit: tuple[str, int] | None = None,
             wait_timeout: float | None = None,
             wait_deadline: float | None = None) -> Any:
        """이름(key)마다 한 번만 만들어 다시 쓴다. 잠금도 이름마다 따로라, 오래 걸리는 것(검색 색인)을 만드는 동안
        다른 조회(대시보드 등)가 기다리지 않는다(#402). build 안에서 다른 이름의 memo를 불러도 된다.
        prefix_limit=(접두어, 상한)을 주면 그 접두어 키가 상한을 넘길 때 가장 오래 안 쓴 것부터 비운다(#461).
        wait_timeout이나 wait_deadline을 주면 같은 키의 계산을 기다리는 시간을 제한하고, 넘기면 Busy로 거절한다."""
        if prefix_limit is not None and prefix_limit[1] < 1:
            raise ValueError("prefix_limit 상한은 1 이상이어야 합니다.")
        deadline: float | None = wait_deadline
        if wait_timeout is not None:
            timeout_deadline = time.monotonic() + wait_timeout
            deadline = timeout_deadline if deadline is None else min(deadline, timeout_deadline)
        with self.lock:
            if key in self.cache:
                val = self.cache.pop(key)
                self.cache[key] = val
                return val
            entry = self.memo_locks.get(key)
            if entry is None:
                entry = [threading.Lock(), 0]
                self.memo_locks[key] = entry
            entry[1] += 1
        memo_lock: threading.Lock = entry[0]
        acquired = False
        try:
            if deadline is None:
                memo_lock.acquire()
                acquired = True
            else:
                remaining = deadline - time.monotonic()
                acquired = remaining > 0 and memo_lock.acquire(timeout=remaining)
                if not acquired:
                    logger.warning("DuckDB 캐시 계산 대기가 밀려 거절했습니다(key=%s).", key)
                    raise Busy("조회가 많아 지금은 처리할 수 없습니다.")
            with self.lock:
                if key in self.cache:
                    val = self.cache.pop(key)
                    self.cache[key] = val
                    return val
            if deadline is not None and time.monotonic() >= deadline:
                logger.warning("DuckDB 캐시 계산 대기 시간이 초과되어 거절했습니다(key=%s).", key)
                raise Busy("조회가 많아 지금은 처리할 수 없습니다.")
            value = build()
            with self.lock:
                self.cache[key] = value
                if prefix_limit is not None:
                    prefix, limit = prefix_limit
                    keys = [k for k in self.cache if k.startswith(prefix)]
                    excess = len(keys) - limit
                    for old_key in keys[:max(0, excess)]:
                        self.cache.pop(old_key, None)
            return value
        finally:
            if acquired:
                memo_lock.release()
            with self.lock:
                entry[1] -= 1
                if entry[1] == 0 and self.memo_locks.get(key) is entry:
                    self.memo_locks.pop(key, None)


class DataVersionStore:
    def __init__(self, settings: Settings, s3_client_factory: Callable[[], Any] | None = None) -> None:
        self._settings = settings
        self._s3_client_factory = s3_client_factory or self._default_s3_client
        self._open: OrderedDict[int, OpenVersion] = OrderedDict()
        self._lock = threading.Lock()
        self._id_locks: dict[int, threading.Lock] = {}

    @contextmanager
    def lease(self, version: DataVersion) -> Iterator[OpenVersion]:
        """판을 빌려 쓴다. 빌린 동안에는 상한 정리로 닫히지 않는다."""
        opened = self._acquire(version)
        try:
            yield opened
        finally:
            self._release(opened)

    def _acquire(self, version: DataVersion) -> OpenVersion:
        """판을 열어 쓰는 수를 하나 올려 돌려준다. 같은 id면 이미 연 판을 다시 쓴다."""
        source = self._source(version.duckdb_path)
        with self._lock:
            hit = self._hit(version)
            if hit is not None:
                return hit
            id_lock = self._id_locks.setdefault(version.id, threading.Lock())
        with id_lock:                      # 같은 판을 동시에 처음 열어도 한 번만 받는다
            with self._lock:
                hit = self._hit(version)   # 기다리는 동안 다른 요청이 열었으면 그 판(위치도 다시 검사)
                if hit is not None:
                    return hit
            opened = self._load(version, source)
            with self._lock:
                opened.users += 1
                self._open[version.id] = opened
                self._evict()
            return opened

    def _hit(self, version: DataVersion) -> OpenVersion | None:
        hit = self._open.get(version.id)
        if hit is None:
            return None
        if hit.version.duckdb_path != version.duckdb_path:
            raise InvalidDataVersion(
                f"판 {version.id}의 위치가 이전에 받은 것과 다릅니다.", dataVersionId=version.id)
        self._open.move_to_end(version.id)
        hit.users += 1
        return hit

    def _release(self, opened: OpenVersion) -> None:
        with self._lock:
            opened.users -= 1
            if opened.retired and opened.users == 0:
                self._drop(opened)

    def close(self) -> None:
        """앱 종료 때. 남은 판을 모두 닫는다."""
        with self._lock:
            while self._open:
                self._drop(self._open.popitem(last=False)[1])

    # ---- 내부 ----

    def _source(self, duckdb_path: str) -> str:
        """duckdbPath 검사. 상대 키만 받고, 허용 위치 밖이나 경로 탈출은 거절한다."""
        if not _KEY.fullmatch(duckdb_path) or duckdb_path.startswith("/") or ".." in duckdb_path.split("/"):
            raise InvalidDataVersion("duckdbPath 형식이 올바르지 않습니다.", duckdbPath=duckdb_path)
        if self._settings.duckdb_local_root:
            root = Path(self._settings.duckdb_local_root).resolve()
            path = (root / duckdb_path).resolve()
            if not path.is_relative_to(root):
                raise InvalidDataVersion("duckdbPath가 허용 위치 밖입니다.", duckdbPath=duckdb_path)
            return str(path)
        if not duckdb_path.startswith(self._settings.duckdb_s3_prefix):
            raise InvalidDataVersion("duckdbPath가 허용 위치 밖입니다.", duckdbPath=duckdb_path)
        if not self._settings.s3_bucket:
            raise DataVersionNotFound("판 저장소(S3_BUCKET)가 설정되지 않았습니다.", duckdbPath=duckdb_path)
        return duckdb_path

    def _load(self, version: DataVersion, source: str) -> OpenVersion:
        if self._settings.duckdb_local_root:
            local, downloaded = Path(source), False
            if not local.is_file():
                raise DataVersionNotFound("판 파일이 없습니다.", duckdbPath=version.duckdb_path)
        else:
            local, downloaded = self._download(version, source), True
        try:
            con = duckdb.connect(str(local), read_only=True, config={
                "memory_limit": self._settings.duckdb_memory_limit,
                "threads": self._settings.duckdb_threads,
            })
        except duckdb.Error as e:
            if downloaded:                 # 받은 파일이 깨졌으면 남기지 않는다
                local.unlink(missing_ok=True)
            raise DataVersionNotFound(f"판 파일을 열 수 없습니다: {e}", duckdbPath=version.duckdb_path) from e
        logger.info("DuckDB 판 %s를 열었습니다(%s).", version.id, version.duckdb_path)
        return OpenVersion(version, local, con, downloaded, threading.Semaphore(self._settings.duckdb_max_queries),
                           self._settings.duckdb_max_wait_seconds)

    def _download(self, version: DataVersion, key: str) -> Path:
        folder = Path(self._settings.duckdb_cache_dir)
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"{version.id}.duckdb"
        partial = folder / f"{version.id}.duckdb.part"
        try:
            self._s3_client_factory().download_file(self._settings.s3_bucket, key, str(partial))
        except Exception as e:   # boto3 오류 종류가 많아 한곳에서 바꾼다
            partial.unlink(missing_ok=True)
            raise DataVersionNotFound(f"판 파일을 받지 못했습니다: {e}", duckdbPath=version.duckdb_path) from e
        os.replace(partial, target)    # 다 받은 뒤에만 이름을 바꿔, 반쯤 받은 파일을 열지 않는다
        return target

    def _evict(self) -> None:
        while len(self._open) > self._settings.duckdb_cache_max_versions:
            _, old = self._open.popitem(last=False)
            old.retired = True
            if old.users == 0:             # 쓰는 조회가 있으면 _release에서 닫는다
                self._drop(old)

    @staticmethod
    def _drop(old: OpenVersion) -> None:
        with old.lock:
            old.cache.clear()
            old.memo_locks.clear()
        old.connection.close()
        if old.downloaded:
            old.local_path.unlink(missing_ok=True)
        logger.info("DuckDB 판 %s를 닫았습니다.", old.version.id)

    def _default_s3_client(self) -> Any:
        import boto3   # S3를 쓰지 않는 로컬·테스트에서는 불러오지 않는다
        return boto3.client("s3", region_name=self._settings.aws_region)
