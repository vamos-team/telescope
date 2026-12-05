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
    _doc_tables(root / FIXTURE)
    return root


@pytest.fixture
def cur(data_root: Path):
    # 앱이 같은 파일을 열어 둔 채면 설정이 같아야 열린다(DuckDB 제약). 앱과 같은 상한으로 연다.
    s = Settings(internal_api_key=API_KEY)
    con = duckdb.connect(str(data_root / FIXTURE), read_only=True,
                         config={"memory_limit": s.duckdb_memory_limit, "threads": s.duckdb_threads})
    yield con.cursor()
    con.close()


@pytest.fixture
def api(data_root: Path):
    app = create_app(Settings(internal_api_key=API_KEY, duckdb_local_root=str(data_root)))
    with TestClient(app) as c:
        c.headers["X-Internal-Api-Key"] = API_KEY
        yield c


EMBED = "bge-m3@5617a9f6"
OTHER_EMBED = "e5-large@0000aaaa"
KEYS = {
    "41": "ir:skt-2025q4@aaaa11112222",
    "42": "ir:kt-2025q3@bbbb11112222",
    "43": "ir:lgu-2025q3@cccc11112222",
    "44": "ir:skt-2026q4@dddd11112222",   # 기준 시점(2026-12-31) 뒤 발행
    "45": "ir:skt-2024q4@eeee11112222",   # 다른 임베딩 모델로 적재
    "46": "ir:kt-2024q4@ffff11112222",    # 허용됐지만 조각이 없다
}
OLD_41 = "ir:skt-2025q4@0000aaaa0000"     # 41과 같은 문서의 옛 내용 버전
QUERY = [1.0, 0.0, 0.0]
CHUNKS = [
    (KEYS["41"], EMBED, 20260210, "00159023", 3, "AI 데이터센터 매출이 전년 대비 크게 늘었다", [1.0, 0.0, 0.0],
     "ir:skt-2025q4#t3"),
    (KEYS["41"], EMBED, 20260210, "00159023", 5, "무선 가입자 수는 정체되었다", [0.0, 1.0, 0.0], ""),
    (OLD_41, EMBED, 20260210, "00159023", 3, "AI 데이터센터 매출 옛 문장", [1.0, 0.0, 0.0], ""),
    (KEYS["42"], EMBED, 20251105, "00190321", 2, "AI 데이터센터 투자를 늘려 설비투자가 증가했다", [0.9, 0.1, 0.0], ""),
    (KEYS["42"], EMBED, 20251105, "00190321", 4, "배당 정책은 유지한다", [0.0, 0.0, 1.0], ""),
    (KEYS["43"], EMBED, 20251020, "00231363", 1, "AI 데이터센터 매출 성장", [1.0, 0.0, 0.0], ""),
    (KEYS["44"], EMBED, 20270115, "00159023", 1, "AI 데이터센터 매출 전망", [1.0, 0.0, 0.0], ""),
    (KEYS["45"], OTHER_EMBED, 20250210, "00159023", 1, "AI 데이터센터 매출 2024", [1.0, 0.0, 0.0], ""),
]


@pytest.fixture(scope="session")
def chroma_path(tmp_path_factory) -> Path:
    import chromadb

    from stores.chroma.documents import COLLECTION

    path = tmp_path_factory.mktemp("chroma")
    col = chromadb.PersistentClient(path=str(path)).get_or_create_collection(
        COLLECTION, embedding_function=None, configuration={"hnsw": {"space": "cosine"}}
    )
    n: dict[str, int] = {}
    ids = []
    for c in CHUNKS:
        n[c[0]] = n.get(c[0], -1) + 1
        ids.append(f"{c[0]}#c{n[c[0]]}")
    col.add(
        ids=ids,
        embeddings=[c[6] for c in CHUNKS],
        documents=[c[5] for c in CHUNKS],
        metadatas=[
            {"doc_version": v, "embed": embed, "document_key": v.split("@")[0], "published_date": d,
             "corp_code": corp, "company": corp, "doc_type": "IR", "period": "2025Q4",
             "unit_id": f"u{page}", "page": page, "section": "", "table_ids": tables, "parse_error": ""}
            for v, embed, d, corp, page, _, _, tables in CHUNKS
        ],
    )
    return path


DOC_TABLES = [
    # table_id, doc_version, published_date, origin, rows
    ("ir:skt-2025q4#t3", KEYS["41"], "2026-02-10", "code", [["구분", "2025"], ["AI 데이터센터", "3,500"], ["무선", "1,200"]]),
    ("ir:skt-2026q4#t1", KEYS["44"], "2027-01-15", "code", [["구분", "2026"]]),
    ("ir:skt-2023q4#v12-0", "ir:skt-2023q4@9999aaaa0000", "2024-02-10", "vlm", [["구분", "2023"]]),
]

# 정기공시 원문 주석 표(적재 #423이 note_no · note_basis를 붙인 표).
#   20251114000001  XBRL에 재무제표만 있고 주석이 없는 공시 → 원문 표로 찾는다
#   20220316000250  XBRL이 없는 공시(filing에도 없다). 2022-05-01에 정정본이 나와 문서 전체에 valid_to가 있다
#   20260318000001  XBRL 주석이 있는 공시 → 원문 표는 섞지 않는다
NOTE_DOC_TABLES = [
    # table_id, rcept_no, published_date, valid_to, note_no, note_basis, origin
    ("dart:20251114000001#t40", "20251114000001", "2025-11-14", None, "12", "consolidated", "code"),
    ("dart:20251114000001#t12", "20251114000001", "2025-11-14", None, "12", "consolidated", "code"),
    ("dart:20251114000001#t41", "20251114000001", "2025-11-14", None, "12-1", "consolidated", "code"),
    ("dart:20251114000001#t42", "20251114000001", "2025-11-14", None, "12", "separate", "code"),
    ("dart:20251114000001#t50", "20251114000001", "2025-11-14", None, "17, 18", "consolidated", "code"),
    ("dart:20251114000001#v8-1", "20251114000001", "2025-11-14", None, "2", "consolidated", "vlm"),
    ("dart:20251114000001#t3", "20251114000001", "2025-11-14", None, None, None, "code"),
    ("dart:20220316000250#t9", "20220316000250", "2022-03-16", "2022-05-01", "9", "consolidated", "code"),
    ("dart:20220316000250#t10", "20220316000250", "2022-03-16", "2022-05-01", "9", "consolidated", "code"),
    ("dart:20260318000001#t30", "20260318000001", "2026-03-18", None, "12", "consolidated", "code"),
    ("dart:20260318000001#t31", "20260318000001", "2026-03-18", None, "13", "consolidated", "code"),
]


def _doc_tables(path: Path) -> None:
    con = duckdb.connect(str(path))
    con.execute("""
        CREATE SCHEMA doc;
        CREATE TABLE doc.doc_table(table_id VARCHAR PRIMARY KEY, doc_version VARCHAR, document_key VARCHAR,
            doc_type VARCHAR, corp_code VARCHAR, rcept_no VARCHAR, period VARCHAR, published_date DATE,
            valid_to DATE, block_id VARCHAR, table_no INTEGER, page INTEGER, section_path VARCHAR[],
            title VARCHAR, unit VARCHAR, origin VARCHAR, xbrl_table_id VARCHAR, parse_status VARCHAR,
            encoder VARCHAR, n_rows INTEGER, n_cols INTEGER, rows VARCHAR[][], row_labels VARCHAR[],
            note_no VARCHAR, note_basis VARCHAR);
        CREATE TABLE doc.doc_cell(table_id VARCHAR, r INTEGER, c INTEGER, row_label VARCHAR,
            row_path VARCHAR[], col_path VARCHAR[], text VARCHAR, value DOUBLE, value_base DOUBLE,
            unit VARCHAR, period VARCHAR, src_ref VARCHAR, PRIMARY KEY(table_id, r, c));""")
    for tid, version, published, origin, rows in DOC_TABLES:
        con.execute("""INSERT INTO doc.doc_table VALUES (?, ?, ?, 'IR', '00159023', NULL, '2025Q4', ?, NULL,
            NULL, 3, 7, ['실적', '사업별'], '사업별 매출', '억원', ?, NULL, 'ok', 'enc-1', ?, 2, ?, ?, NULL, NULL)""",
                    [tid, version, version.split("@")[0], published, origin, len(rows), rows,
                     [r[0] for r in rows]])
        for r, row in enumerate(rows):
            for c, text in enumerate(row):
                value = float(text.replace(",", "")) if r and c else None
                con.execute("INSERT INTO doc.doc_cell VALUES (?, ?, ?, ?, [?], [?], ?, ?, ?, '억원', '2025', NULL)",
                            [tid, r, c, row[0], row[0], rows[0][c], text, value,
                             value * 1e8 if value is not None else None])
    for tid, rcept_no, published, valid_to, no, basis, origin in NOTE_DOC_TABLES:
        document_key, table_no = tid.split("#")
        con.execute("""INSERT INTO doc.doc_table VALUES (?, ?, ?, 'DART', '00159023', ?, NULL, ?, ?,
            NULL, ?, NULL, ['연결재무제표 주석'], ?, '백만원', ?, NULL, 'ok', 'enc-1', 1, 1, [['구분']], ['구분'], ?, ?)""",
                    [tid, f"{document_key}@0000", document_key, rcept_no, published, valid_to,
                     int(table_no.lstrip("tv").split("-")[-1]), f"주석 {no} 표", origin, no, basis])
    con.close()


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
