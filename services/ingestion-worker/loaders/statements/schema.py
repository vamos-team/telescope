"""재무제표 층(stmt)의 테이블과 조회 정의. 명세: docs/ai/statement-loading.md 4.2"""
from __future__ import annotations

from contextlib import contextmanager

SCHEMA = """
CREATE SCHEMA stmt;
CREATE TABLE stmt.report (
  corp_code VARCHAR, report_code VARCHAR, report VARCHAR, period VARCHAR, period_end DATE, rcept_no VARCHAR,
  filings VARCHAR[], expected BOOLEAN, has_xbrl BOOLEAN, has_xml BOOLEAN, has_pdf BOOLEAN, route VARCHAR,
  source_rcept_no VARCHAR, status VARCHAR, note VARCHAR, supplement VARCHAR,
  PRIMARY KEY (corp_code, report_code, period));
CREATE TABLE stmt.filing (
  rcept_no VARCHAR PRIMARY KEY, corp_code VARCHAR NOT NULL, report_code VARCHAR NOT NULL, period VARCHAR NOT NULL,
  period_end DATE NOT NULL, rcept_date DATE NOT NULL, source VARCHAR NOT NULL, source_file VARCHAR NOT NULL,
  source_sha256 VARCHAR NOT NULL, base_taxonomy VARCHAR, loaded_at TIMESTAMP NOT NULL, loader_version VARCHAR NOT NULL,
  amends VARCHAR);
CREATE TABLE stmt.amendment (
  rcept_no VARCHAR PRIMARY KEY, amends VARCHAR NOT NULL, corp_code VARCHAR NOT NULL, report_code VARCHAR NOT NULL,
  period VARCHAR NOT NULL, rcept_date DATE NOT NULL, loaded BOOLEAN NOT NULL, facts INTEGER, replaced INTEGER,
  changed INTEGER, added INTEGER, note VARCHAR);
CREATE TABLE stmt.fact_amendment (
  default_rcept_no VARCHAR NOT NULL, default_seq INTEGER, rcept_no VARCHAR NOT NULL, seq INTEGER NOT NULL,
  rcept_date DATE NOT NULL, line VARCHAR NOT NULL, value_changed BOOLEAN);
CREATE TABLE stmt.statement (
  rcept_no VARCHAR, role_code VARCHAR, role_uri VARCHAR, kind VARCHAR NOT NULL, scope VARCHAR NOT NULL,
  definition VARCHAR, sj_div VARCHAR, n_concepts INTEGER, n_in_form INTEGER, doc_table_no INTEGER,
  PRIMARY KEY (rcept_no, role_code));
CREATE TABLE stmt.fact (
  rcept_no VARCHAR, seq INTEGER, concept VARCHAR NOT NULL, context_id VARCHAR NOT NULL, scope VARCHAR NOT NULL,
  period_type VARCHAR NOT NULL, start_date DATE, end_date DATE NOT NULL, members VARCHAR[], unit_id VARCHAR,
  unit VARCHAR, decimals VARCHAR, value_text VARCHAR NOT NULL, value DECIMAL(38, 6), source VARCHAR NOT NULL,
  PRIMARY KEY (rcept_no, seq));
CREATE TABLE stmt.label (
  rcept_no VARCHAR, concept VARCHAR, lang VARCHAR, role VARCHAR, text VARCHAR, PRIMARY KEY (rcept_no, concept, lang, role));
CREATE TABLE stmt.presentation (
  rcept_no VARCHAR, role_code VARCHAR, parent VARCHAR, child VARCHAR, ord DOUBLE, preferred_label VARCHAR, origin VARCHAR);
CREATE TABLE stmt.calculation (
  rcept_no VARCHAR, role_code VARCHAR, parent VARCHAR, child VARCHAR, ord DOUBLE, weight DOUBLE, origin VARCHAR);
CREATE TABLE stmt.fact_annotation (
  rcept_no VARCHAR, seq INTEGER, statement VARCHAR NOT NULL, role_code VARCHAR, display_order INTEGER, depth INTEGER,
  label VARCHAR, negated BOOLEAN, period_label VARCHAR, is_primary BOOLEAN, unit_ko VARCHAR, precision VARCHAR,
  member_labels VARCHAR[], std_status VARCHAR, std_label VARCHAR, std_parent VARCHAR, candidate_names VARCHAR[],
  source_label VARCHAR, map_method VARCHAR, map_score DOUBLE, validated BOOLEAN, sign_fixed BOOLEAN, sign_basis VARCHAR,
  current_concept VARCHAR, current_basis VARCHAR, line_tags VARCHAR[], line_names VARCHAR[],
  sign_varies BOOLEAN, sign_by_sum VARCHAR,
  PRIMARY KEY (rcept_no, seq, role_code, display_order));
CREATE TABLE stmt.fact_movement (
  rcept_no VARCHAR, seq INTEGER, source VARCHAR, kind VARCHAR, scope VARCHAR, period VARCHAR, account VARCHAR,
  account_concept VARCHAR, member VARCHAR, member_concept VARCHAR, item VARCHAR, item_concept VARCHAR, value DOUBLE,
  unit VARCHAR, status VARCHAR, note VARCHAR, method VARCHAR, label VARCHAR, label_source VARCHAR, table_no INTEGER,
  r INTEGER, c INTEGER, section VARCHAR, PRIMARY KEY (rcept_no, seq));
CREATE MACRO stmt.fact_as_of(as_of) AS TABLE
  WITH m AS (
    SELECT * FROM stmt.fact_amendment WHERE rcept_date <= CAST(as_of AS DATE)
    QUALIFY rcept_no = max(rcept_no) OVER (PARTITION BY default_rcept_no, line)),
  pick AS (
    SELECT b.rcept_no AS default_rcept_no, b.seq AS default_seq, coalesce(m.rcept_no, b.rcept_no) AS rcept_no,
           coalesce(m.seq, b.seq) AS seq, b.value AS original_value, m.rcept_no AS amended_by, FALSE AS added
    FROM stmt.fact b JOIN stmt.filing g ON g.rcept_no = b.rcept_no
    LEFT JOIN m ON m.default_rcept_no = b.rcept_no AND m.default_seq = b.seq
    WHERE g.amends IS NULL AND g.rcept_date <= CAST(as_of AS DATE)
    UNION ALL
    SELECT m.default_rcept_no, NULL, m.rcept_no, m.seq, NULL, m.rcept_no, TRUE FROM m WHERE m.default_seq IS NULL)
  SELECT f.*, p.default_rcept_no, p.default_seq, p.original_value, p.amended_by, p.added
  FROM pick p JOIN stmt.fact f USING (rcept_no, seq);
CREATE VIEW stmt.fact_now AS SELECT * FROM stmt.fact_as_of(DATE '9999-12-31');
"""
_COLUMNS: dict[str, list[str]] = {}


def create(con) -> None:
    con.execute(SCHEMA)
    _COLUMNS.clear()


@contextmanager
def use(con, name: str = "stmt"):
    con.execute(f"SET schema = '{name}'")
    try:
        yield
    finally:
        con.execute("SET schema = 'main'")


def insert(con, table: str, rows: list[dict]) -> None:
    if not rows:
        return
    if table not in _COLUMNS:
        _COLUMNS[table] = [r[0] for r in con.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_schema = 'stmt' AND table_name = ? "
            "ORDER BY ordinal_position", [table]).fetchall()]
    cols = _COLUMNS[table]
    con.executemany(f"INSERT INTO stmt.{table} VALUES ({', '.join('?' * len(cols))})",
                    [[r.get(c) for c in cols] for r in rows])


def put(con, out: dict) -> None:
    for table in ("statement", "fact", "fact_annotation", "label", "presentation", "calculation"):
        insert(con, table, out.get(table) or [])
