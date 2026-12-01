"""정정공시의 사실을 기본 공시의 같은 줄에 잇는다. 명세: docs/ai/statement-loading.md 5.5"""
from __future__ import annotations

from .schema import use

_LINE_KEYS = """
CREATE TEMP TABLE amend_key AS
SELECT f.rcept_no, f.seq, f.context_id, f.value, coalesce(g.amends, g.rcept_no) AS root, g.amends IS NOT NULL AS amended,
       g.rcept_date,
       md5(concat_ws('|', f.concept, f.scope, f.period_type, coalesce(CAST(f.start_date AS VARCHAR), ''),
                     CAST(f.end_date AS VARCHAR), coalesce(array_to_string(list_sort(f.members), ','), ''),
                     coalesce(f.unit, ''))) AS line
FROM fact f JOIN filing g USING (rcept_no)
WHERE coalesce(g.amends, g.rcept_no) IN (SELECT amends FROM filing WHERE amends IS NOT NULL)
"""
_SAME_LINE = """
INSERT INTO fact_amendment
SELECT b.rcept_no, b.seq, a.rcept_no, a.seq, a.rcept_date, b.line, a.value <> b.value
FROM amend_key b JOIN amend_key a ON a.root = b.root AND a.line = b.line AND a.amended
WHERE NOT b.amended
QUALIFY row_number() OVER (PARTITION BY b.rcept_no, b.seq, a.rcept_no
                           ORDER BY (a.context_id = b.context_id) DESC, a.seq) = 1
"""
_ONLY_IN_AMENDMENT = """
INSERT INTO fact_amendment
SELECT a.root, NULL, a.rcept_no, a.seq, a.rcept_date, a.line, NULL FROM amend_key a
WHERE a.amended AND NOT EXISTS (SELECT 1 FROM amend_key b WHERE NOT b.amended AND b.root = a.root AND b.line = a.line)
"""
_SUMMARY = """
UPDATE amendment SET facts = n.facts, replaced = n.replaced, changed = n.changed, added = n.added FROM (
  SELECT g.rcept_no, (SELECT count(*) FROM fact f WHERE f.rcept_no = g.rcept_no) AS facts,
         count(DISTINCT m.default_seq) AS replaced,
         count(DISTINCT m.default_seq) FILTER (WHERE m.value_changed) AS changed,
         count(*) FILTER (WHERE m.rcept_no IS NOT NULL AND m.default_seq IS NULL) AS added
  FROM filing g LEFT JOIN fact_amendment m USING (rcept_no) WHERE g.amends IS NOT NULL GROUP BY g.rcept_no) n
WHERE amendment.rcept_no = n.rcept_no
"""
_TOTALS = """
SELECT count(*) FILTER (WHERE loaded), count(*) FILTER (WHERE NOT loaded), coalesce(sum(replaced), 0),
       coalesce(sum(changed), 0), coalesce(sum(added), 0) FROM amendment
"""


def link(con) -> dict:
    with use(con):
        for sql in (_LINE_KEYS, _SAME_LINE, _ONLY_IN_AMENDMENT, "DROP TABLE amend_key", _SUMMARY):
            con.execute(sql)
        row = con.execute(_TOTALS).fetchone()
    return dict(zip(("loaded", "link_only", "replaced", "changed", "added"), (int(v) for v in row)))
