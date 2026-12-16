import importlib
import unittest
from unittest import mock

import duckdb
import numpy as np

from loaders.statements import name_vectors

align = importlib.import_module("parsers.align")

_ROLE = "http://dart.fss.or.kr/role/ifrs/dart_2026-01-31_role-"


def _con():
    con = duckdb.connect()
    con.execute("CREATE TABLE presentation (role_uri VARCHAR, child VARCHAR)")
    con.execute("CREATE TABLE label (concept VARCHAR, lang VARCHAR, text VARCHAR)")
    con.execute("CREATE TABLE fact_numeric (rcept_no VARCHAR, seq INTEGER, concept VARCHAR)")
    con.execute("CREATE TABLE fact_annotation (rcept_no VARCHAR, seq INTEGER, candidate_names VARCHAR[])")
    con.execute("CREATE TABLE concept_match (concept VARCHAR, relation VARCHAR, match_label VARCHAR)")
    con.executemany("INSERT INTO presentation VALUES (?, ?)",
                    [(_ROLE + "D310000", "a"), (_ROLE + "D520000", "b"), (_ROLE + "D822100", "n")])
    con.executemany("INSERT INTO label VALUES (?, ?, ?)",
                    [("a", "ko", "영업수익"), ("a", "en", "Revenue"), ("b", "ko", "1. 유형자산의 취득"),
                     ("n", "ko", "주석 행"), ("b", "ko", " ")])
    con.execute("INSERT INTO fact_numeric VALUES ('r', 1, 'a'), ('r', 2, 'n')")
    con.execute("INSERT INTO fact_annotation VALUES ('r', 1, ['매출', '영업수익']), ('r', 2, ['주석 후보'])")
    con.executemany("INSERT INTO concept_match VALUES (?, ?, ?)",
                    [("b", "candidate", "설비투자"), ("b", "narrower", "투자활동현금흐름"), ("n", "same", "주석 같은 뜻")])
    return con


class NameVectorsTest(unittest.TestCase):
    def test_statement_row_names_are_embedded_one_by_one_with_the_model(self):
        con, seen = _con(), []

        def fake(texts, model):
            seen.append((list(texts), model))
            return np.array([[float(len(t)), 1.0] for t in texts], dtype=np.float32)

        with mock.patch.object(align, "_embed", fake), mock.patch.object(align, "_setting", return_value="m"), \
                mock.patch.object(align, "revision_of", return_value="abc"):
            got = name_vectors.build(con)
        self.assertEqual(got, {"embed": "m@abc", "dim": 2, "names": 4})
        self.assertEqual(seen, [(["유형자산의 취득", "매출", "설비투자", "영업수익"], "m")])   # 번호는 떼고 넣는다
        rows = con.execute("SELECT name, vector FROM name_vector ORDER BY name").fetchall()
        self.assertEqual([r[0] for r in rows], ["1. 유형자산의 취득", "매출", "설비투자", "영업수익"])
        self.assertEqual(con.execute("SELECT * FROM name_vector_model").fetchall(), [("m@abc", 2, 4)])
