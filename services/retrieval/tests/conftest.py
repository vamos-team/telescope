from pathlib import Path

import duckdb
import pytest
from fastapi.testclient import TestClient

from config import Settings
from main import create_app
from tests import xbrl_fixture

API_KEY = "test-internal-key"
FIXTURE = "finance-fixture.duckdb"
VERSION = {"id": 1, "duckdbPath": FIXTURE}


@pytest.fixture(scope="session")
def data_root(tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("duckdb")
    xbrl_fixture.build(root / FIXTURE)
    return root


@pytest.fixture
def cur(data_root: Path):
    con = duckdb.connect(str(data_root / FIXTURE), read_only=True)
    yield con.cursor()
    con.close()


@pytest.fixture
def api(data_root: Path):
    app = create_app(Settings(internal_api_key=API_KEY, duckdb_local_root=str(data_root)))
    with TestClient(app) as c:
        c.headers["X-Internal-Api-Key"] = API_KEY
        yield c
