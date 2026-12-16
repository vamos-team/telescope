"""재무제표 층의 검증과 품질 요약. 명세: docs/ai/statement-loading.md 6"""
from __future__ import annotations

from .schema import use

CHECKS = {
    "적재했다는데 공시 정보가 없는 보고서": """SELECT count(*) FROM report r WHERE status = 'loaded'
        AND NOT EXISTS (SELECT 1 FROM filing f WHERE f.rcept_no = r.source_rcept_no)""",
    "상태가 빈 보고서": "SELECT count(*) FROM report WHERE coalesce(status, '') = ''",
    "annotation 없는 사실": "SELECT count(*) FROM fact f ANTI JOIN fact_annotation a USING (rcept_no, seq)",
    "사실 없는 annotation": "SELECT count(*) FROM fact_annotation a ANTI JOIN fact f USING (rcept_no, seq)",
    "재무제표 묶음 없는 공시": "SELECT count(*) FROM filing f ANTI JOIN statement s USING (rcept_no)",
    "연결/별도를 모르는 사실": "SELECT count(*) FROM fact WHERE scope NOT IN ('consolidated', 'separate')",
    "숫자로 못 읽은 값": "SELECT count(*) FROM fact WHERE value IS NULL",
    "원문과 다른 XBRL 값": """SELECT count(*) FROM fact WHERE source = 'xbrl'
        AND value <> TRY_CAST(trim(value_text) AS DECIMAL(38, 6))""",
    "기존 테이블에도 replaces에도 없는 XBRL 공시": """SELECT count(*) FROM filing f WHERE f.source = 'xbrl' AND NOT EXISTS
        (SELECT 1 FROM main.filing m WHERE m.rcept_no = f.rcept_no OR list_contains(m.replaces, f.rcept_no))""",
    "기존 테이블에 없는 문서 공시": """SELECT count(*) FROM filing f WHERE f.source <> 'xbrl'
        AND NOT EXISTS (SELECT 1 FROM main.filing m WHERE m.rcept_no = f.rcept_no)""",
    "기존 테이블의 같은 사실과 다른 XBRL 사실": """SELECT count(*) FROM fact f JOIN main.filing m USING (rcept_no)
        LEFT JOIN main.fact_numeric n USING (rcept_no, seq)
        WHERE f.source = 'xbrl' AND (n.seq IS NULL OR n.value IS DISTINCT FROM f.value OR n.concept <> f.concept)""",
    "재무제표 층의 같은 칸과 값이 다른 문서 사실(기존 테이블)": """SELECT count(*) FROM main.fact_numeric n
        JOIN filing g USING (rcept_no) LEFT JOIN fact f USING (rcept_no, seq)
        WHERE g.source <> 'xbrl' AND (f.seq IS NULL OR f.value IS DISTINCT FROM n.value)""",
    "묶음에 붙지 않은 문서 사실(기존 테이블)": """SELECT count(*) FROM main.fact_annotation a JOIN filing g USING (rcept_no)
        WHERE g.source <> 'xbrl' AND (a.role_uri IS NULL OR a.display_order IS NULL)""",
    "기본 공시가 없는 정정공시": """SELECT (SELECT count(*) FROM filing a WHERE a.amends IS NOT NULL AND NOT EXISTS
        (SELECT 1 FROM filing b WHERE b.rcept_no = a.amends AND b.amends IS NULL))
        + (SELECT count(*) FROM filing a JOIN filing b ON b.rcept_no = a.amends WHERE a.rcept_no <= b.rcept_no)""",
    "기본 공시가 정정공시로 적힌 보고서": """SELECT count(*) FROM report r JOIN filing f ON f.rcept_no = r.source_rcept_no
        WHERE f.amends IS NOT NULL OR r.rcept_no <> r.source_rcept_no""",
    "적재했는데 연결이 없는 정정공시": """SELECT (SELECT count(*) FROM filing f WHERE f.amends IS NOT NULL AND NOT EXISTS
        (SELECT 1 FROM amendment a WHERE a.rcept_no = f.rcept_no AND a.amends = f.amends AND a.loaded))
        + (SELECT count(*) FROM amendment a WHERE a.loaded AND NOT EXISTS (SELECT 1 FROM filing f WHERE f.rcept_no = a.rcept_no))""",
    "어느 줄에도 이어지지 않은 정정공시 사실": """SELECT count(*) FROM fact f JOIN filing g USING (rcept_no)
        WHERE g.amends IS NOT NULL AND NOT EXISTS (SELECT 1 FROM fact_amendment m WHERE m.rcept_no = f.rcept_no AND m.seq = f.seq)""",
    "지금 기준 조회가 기본 공시의 사실 수와 다름": """SELECT (SELECT count(*) FROM fact f JOIN filing g USING (rcept_no) WHERE g.amends IS NULL)
        - (SELECT count(*) FROM fact_now WHERE NOT added)""",
    "XBRL 사실인데 문서 표시가 붙음": """SELECT count(*) FROM fact f JOIN fact_annotation a USING (rcept_no, seq)
        WHERE f.source = 'xbrl' AND (a.map_method <> 'xbrl' OR a.validated IS NOT NULL OR a.sign_fixed)""",
    "부호 표시 여부가 빈 annotation": "SELECT count(*) FROM fact_annotation WHERE sign_varies IS NULL",
    "표시 없는 줄에 붙은 합계 부호": "SELECT count(*) FROM fact_annotation WHERE NOT sign_varies AND sign_by_sum IS NOT NULL",
    "지금 쓰는 개념 근거가 빈 annotation": "SELECT count(*) FROM fact_annotation WHERE current_basis IS NULL",
    "줄의 태그 목록이 빈 annotation": "SELECT count(*) FROM fact_annotation WHERE line_tags IS NULL OR len(line_tags) = 0",
    "지금 쓰는 개념이 문서 임시 개념": "SELECT count(*) FROM fact_annotation WHERE current_concept LIKE 'doc%'",
}
_BY_SOURCE = "FROM fact f JOIN fact_annotation a USING (rcept_no, seq)"
_BS_IDENTITY = """
WITH v AS (SELECT f.rcept_no, f.source, f.scope, f.end_date,
                  max(f.value) FILTER (WHERE f.concept = 'ifrs-full_Assets') AS a,
                  max(f.value) FILTER (WHERE f.concept = 'ifrs-full_EquityAndLiabilities') AS le
           FROM fact f WHERE len(f.members) = 0 GROUP BY ALL)
SELECT source, abs(a - le) <= 1, count(*) FROM v WHERE a IS NOT NULL AND le IS NOT NULL GROUP BY ALL ORDER BY ALL
"""


def validate(con, expected: dict[str, int]) -> list[str]:
    q = lambda sql: con.execute(sql).fetchall()
    with use(con):
        got = dict(q("SELECT rcept_no, count(*) FROM fact GROUP BY rcept_no"))
        problems = [f"{r}: 재무제표 사실 개수 {got.get(r)} ≠ 읽은 수 {n}" for r, n in expected.items() if got.get(r) != n]
        for name, sql in CHECKS.items():
            n = q(sql)[0][0]
            if n:
                problems.append(f"{name}: {n}")
    return problems


def quality(con) -> dict:
    q = lambda sql: con.execute(sql).fetchall()
    doc = f"{_BY_SOURCE} WHERE f.source <> 'xbrl'"
    with use(con):
        return {
            "std_status": {f"{s}:{st}": n for s, st, n in q(
                f"SELECT f.source, a.std_status, count(*) {_BY_SOURCE} GROUP BY ALL ORDER BY ALL")},
            "doc_method": dict(q(f"SELECT a.map_method, count(*) {doc} GROUP BY ALL ORDER BY ALL")),
            "doc_validated": {str(k): n for k, n in q(f"SELECT a.validated, count(*) {doc} GROUP BY ALL ORDER BY ALL")},
            "doc_sign_fixed": dict(q(f"SELECT a.sign_basis, count(*) {doc} AND a.sign_fixed GROUP BY ALL ORDER BY ALL")),
            "concept_match": dict(q("SELECT match_type, count(*) FROM main.concept_match GROUP BY ALL ORDER BY ALL")),
            "current_basis": {f"{s}:{b}": n for s, b, n in q(
                f"SELECT f.source, a.current_basis, count(*) {_BY_SOURCE} GROUP BY ALL ORDER BY ALL")},
            "nonstandard_with_candidates": q("""SELECT count(*) FILTER (WHERE len(candidate_names) > 0), count(*)
                FROM fact_annotation WHERE std_status <> 'standard'""")[0],
            "candidate_count": {str(n): c for n, c in q("""SELECT least(len(candidate_names), 5), count(*)
                FROM fact_annotation WHERE std_status <> 'standard' GROUP BY ALL ORDER BY ALL""")},
            "company_concepts_matched": q("""SELECT count(DISTINCT concept) FILTER (WHERE relation = 'same'),
                count(DISTINCT concept) FILTER (WHERE relation IN ('same', 'candidate')),
                (SELECT count(DISTINCT concept) FROM main.fact_numeric WHERE concept LIKE 'entity%')
                FROM main.concept_match""")[0],
            "bs_identity": {f"{s}:{'같음' if ok else '다름'}": n for s, ok, n in q(_BS_IDENTITY)},
        }
