"""재무제표 행 이름 벡터(#1006). 명세는 docs/ai/statement-loading.md 5.11."""
from __future__ import annotations

_NAMES = r"""
WITH s AS (SELECT DISTINCT child AS concept FROM main.presentation
           WHERE regexp_matches(role_uri, 'role-D[2-5][0-9]{4}[05]$')),
n AS (SELECT text AS name FROM main.label JOIN s USING (concept) WHERE lang = 'ko'
      UNION SELECT unnest(a.candidate_names) FROM main.fact_annotation a
            JOIN main.fact_numeric f USING (rcept_no, seq) JOIN s USING (concept)
      UNION SELECT match_label FROM main.concept_match JOIN s USING (concept) WHERE relation IN ('same', 'candidate'))
SELECT DISTINCT name FROM n WHERE coalesce(trim(name), '') <> '' ORDER BY name
"""


def build(con) -> dict:
    from parsers.align import MODEL_ENV, _embed, _setting, label_text, revision_of
    model = _setting(MODEL_ENV)
    names = [r[0] for r in con.execute(_NAMES).fetchall()]
    texts = [label_text({"path": [n]}) or n for n in names]
    vectors = _embed(texts, model) if names else []
    dim = int(vectors.shape[1]) if len(names) else 0
    con.execute("DROP TABLE IF EXISTS main.name_vector")
    con.execute("DROP TABLE IF EXISTS main.name_vector_model")
    con.execute(f"CREATE TABLE main.name_vector (name VARCHAR PRIMARY KEY, vector FLOAT[{max(dim, 1)}])")
    con.execute("CREATE TABLE main.name_vector_model (embed VARCHAR, dim INTEGER, names INTEGER)")
    if names:
        con.executemany("INSERT INTO main.name_vector VALUES (?, ?)", [(n, v.tolist()) for n, v in zip(names, vectors)])
    embed = f"{model}@{revision_of(model)}"
    con.execute("INSERT INTO main.name_vector_model VALUES (?, ?, ?)", [embed, dim, len(names)])
    return {"embed": embed, "dim": dim, "names": len(names)}
