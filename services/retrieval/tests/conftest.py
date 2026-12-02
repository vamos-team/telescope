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


QUERY = [1.0, 0.0, 0.0]
CHUNKS = [
    ("41", 20260210, "00159023", 3, "AI 데이터센터 매출이 전년 대비 크게 늘었다", [1.0, 0.0, 0.0]),
    ("41", 20260210, "00159023", 5, "무선 가입자 수는 정체되었다", [0.0, 1.0, 0.0]),
    ("42", 20251105, "00190321", 2, "AI 데이터센터 투자를 늘려 설비투자가 증가했다", [0.9, 0.1, 0.0]),
    ("42", 20251105, "00190321", 4, "배당 정책은 유지한다", [0.0, 0.0, 1.0]),
    ("43", 20251020, "00231363", 1, "AI 데이터센터 매출 성장", [1.0, 0.0, 0.0]),
    ("44", 20270115, "00159023", 1, "AI 데이터센터 매출 전망", [1.0, 0.0, 0.0]),
]


@pytest.fixture(scope="session")
def chroma_path(tmp_path_factory) -> Path:
    import chromadb

    from stores.chroma.documents import COLLECTION

    path = tmp_path_factory.mktemp("chroma")
    col = chromadb.PersistentClient(path=str(path)).get_or_create_collection(
        COLLECTION, embedding_function=None, configuration={"hnsw": {"space": "cosine"}}
    )
    col.add(
        ids=[f"c{i}" for i in range(len(CHUNKS))],
        embeddings=[c[5] for c in CHUNKS],
        documents=[c[4] for c in CHUNKS],
        metadatas=[
            {"document_version_id": v, "document_key": f"ir-{v}", "published_date": d,
             "corp_code": corp, "company": corp, "doc_type": "IR", "period": "2025Q4",
             "page": page, "section": "", "parse_error": ""}
            for v, d, corp, page, _, _ in CHUNKS
        ],
    )
    return path


PREPARED = {
    "51": {"schemaVersion": 1, "documentVersionId": "51", "publishedDate": "2026-03-02",
           "summary": "2026년 예산서", "tags": ["capex"],
           "figures": [{"label": "설비투자", "value": 1200000000000, "unit": "원", "period": "2026"},
                       {"label": "인건비", "value": 800000000000, "unit": "원", "period": "2026"}]},
    "52": {"schemaVersion": 1, "documentVersionId": "52", "publishedDate": "2027-01-10",
           "summary": None, "tags": [], "figures": []},
    "53": {"schemaVersion": 2, "documentVersionId": "53", "publishedDate": "2026-01-01",
           "summary": None, "tags": [], "figures": []},
    "54": {"schemaVersion": 1, "documentVersionId": "99", "publishedDate": "2026-01-01",
           "summary": None, "tags": [], "figures": []},
}


@pytest.fixture(scope="session")
def file_storage_dir(tmp_path_factory) -> Path:
    import json

    root = tmp_path_factory.mktemp("files")
    (root / "prepared").mkdir()
    for doc, body in PREPARED.items():
        (root / "prepared" / f"{doc}.json").write_text(json.dumps(body, ensure_ascii=False))
    (root / "prepared" / "55.json").write_text("{not json")
    return root
