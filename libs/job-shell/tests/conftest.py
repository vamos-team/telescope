import time
from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient

from job_shell.config import Settings
from job_shell.jobs.models import JobType
from job_shell.jobs.pipeline import PipelineFn
from job_shell.jobs.registry import PipelineRegistry
from job_shell.main import create_app

API_KEY = "test-key"
HEADERS = {"X-Internal-Api-Key": API_KEY}

# 계약 ai-contract.md 2.14의 검토 요청. 허용 문서 둘(근거 하나, 예산서 하나), 기준 시점 이전에 발행
ANALYSIS_BODY = {
    "analysisRunId": "run-1",
    "asOfDate": "2026-06-30",
    "userInput": "설비투자 위주로",
    "dataVersion": {"id": 3, "duckdbPath": "duckdb/finance-7.duckdb"},
    "allowedDocuments": [
        {"documentId": "d1", "documentVersionId": "v1", "role": "EVIDENCE", "company": "SKT", "publishedDate": "2026-05-10"},
        {"documentId": "d2", "documentVersionId": "v2", "role": "BUDGET", "publishedDate": "2026-06-01"},
    ],
    "canvas": {"canvasId": 5, "lastSeq": 12, "quarter": "2026년 2분기", "cards": [], "links": []},
}

PREDICTION_BODY = {
    "predictionRunId": "pred-1",
    "analysisRunId": "run-1",
    "asOfDate": "2026-06-30",
    "dataVersion": None,
    "allowedDocuments": [],
    "review": {"overall": {"verdict": "보통", "text": "…"}},
}


def make_settings(db_path: str, max_concurrent_jobs: int = 2, **overrides) -> Settings:
    values = {
        "internal_api_key": API_KEY,
        "db_path": db_path,
        "max_concurrent_jobs": max_concurrent_jobs,
        "shutdown_timeout_seconds": 5.0,
        "store_retry_attempts": 2,
        "store_retry_delay_seconds": 0.01,
        "pending_retry_interval_seconds": 0.05,
        **overrides,
    }
    return Settings(_env_file=None, **values)


def wait_until(condition: Callable[[], bool], timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError("timeout waiting for condition")
        time.sleep(0.01)


def registry_with(fn: PipelineFn) -> PipelineRegistry:
    registry = PipelineRegistry()
    for job_type in JobType:
        registry.register(job_type, fn)
    return registry


@pytest.fixture
def db_path(tmp_path) -> str:
    return str(tmp_path / "jobs.db")


@pytest.fixture
def make_client(db_path) -> Iterator[Callable[..., TestClient]]:
    clients: list[TestClient] = []

    def _make(fn: PipelineFn, max_concurrent_jobs: int = 2, **overrides) -> TestClient:
        app = create_app(make_settings(db_path, max_concurrent_jobs, **overrides), registry_with(fn))
        client = TestClient(app)
        client.__enter__()
        clients.append(client)
        return client

    yield _make
    for client in clients:
        client.__exit__(None, None, None)


def wait_for(client: TestClient, job_id: str, statuses: set[str], timeout: float = 5.0) -> dict:
    deadline = time.monotonic() + timeout
    while True:
        body = client.get(f"/internal/v1/jobs/{job_id}", headers=HEADERS).json()
        if body["status"] in statuses:
            return body
        if time.monotonic() > deadline:
            raise AssertionError(f"timeout: last={body}")
        time.sleep(0.02)
