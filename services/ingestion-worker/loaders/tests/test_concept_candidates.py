import unittest
from datetime import date, datetime
from unittest import mock

import duckdb
import numpy as np

from loaders import xbrl
from loaders.statements import store

ROLE = "http://dart.fss.or.kr/role/ifrs/dart_2024-06-30_role-D431410"
OTHER_ROLE = "http://dart.fss.or.kr/role/ifrs/dart_2024-06-30_role-D210000"
OWN, OWN_TEXT = "entity00000001_OtherFees", "기타지급수수료"
LABELS = {"ifrs-full_FeeExpense": "지급수수료", "ifrs-full_FeeAndCommissionExpense": "수수료비용",
          "ifrs-full_ServiceExpense": "용역비", "ifrs-full_AdvertisingExpense": "광고선전비",
          "ifrs-full_RentalExpense": "임차료", "ifrs-full_UtilitiesExpense": "수도광열비",
          "ifrs-full_Assets": "자산총계", "ifrs-full_CashAndCashEquivalents": "현금및현금성자산"}
SCORES = {"지급수수료": 0.9, "수수료비용": 0.8, "용역비": 0.5, "광고선전비": 0.4, "임차료": 0.3, "수도광열비": 0.2,
          "자산총계": 0.95, "현금및현금성자산": 0.99}
TAXONOMY = {k: {"period": "instant" if k in ("ifrs-full_Assets", "ifrs-full_CashAndCashEquivalents") else "duration",
                "vtype": "number", "labels": {"ko": ko}} for k, ko in LABELS.items()}


def _db():
    con = duckdb.connect()
    con.execute(xbrl.SCHEMA)
    r = "20260318000001"
    con.execute("INSERT INTO filing VALUES (?, '00000001', '11011', ?, ?, 'z', 'h', ?, 'v', [])",
                [r, date(2026, 3, 18), date(2025, 12, 31), datetime(2026, 3, 18)])
    con.execute("INSERT INTO label VALUES (?, ?, 'ko', 'label', ?)", [r, OWN, OWN_TEXT])
    con.execute("INSERT INTO context VALUES (?, 'c0', 'duration', ?, ?)", [r, date(2025, 1, 1), date(2025, 12, 31)])
    con.execute("INSERT INTO fact_numeric VALUES (?, 1, ?, 'c0', 'KRW', '-6', '1', 1)", [r, OWN])
    con.execute("INSERT INTO fact_annotation VALUES (?, 1, '', '', '', ?, [], [], [], ?, 1, [], NULL)", [r, OWN_TEXT, ROLE])
    for i, k in enumerate(LABELS):
        role = OTHER_ROLE if k == "ifrs-full_CashAndCashEquivalents" else ROLE
        con.execute("INSERT INTO presentation VALUES (?, ?, 'ifrs-full_ProfitLossAbstract', ?, ?, NULL)", [r, role, k, i])
    return con


def _similarity(items, slots):
    return np.array([[SCORES.get(s["name"], 0.0) for s in slots] for _ in items])


def _match(con):
    with mock.patch("parsers.align.similarity", _similarity), mock.patch("parsers.align._setting", lambda name: "m"):
        xbrl._concept_match(con, TAXONOMY)
    return con.execute("SELECT relation, match_type, match_label, score FROM concept_match WHERE concept = ? "
                       "ORDER BY score DESC", [OWN]).fetchall()


class SameTableCandidatesTest(unittest.TestCase):
    def test_same_table_candidates_above_floor_and_near_the_top(self):
        rows = _match(_db())
        self.assertEqual([r[2] for r in rows], ["지급수수료", "수수료비용"])     # 용역비 0.5는 1위 0.9와 0.4 차이
        self.assertTrue(all(r[:2] == ("candidate", "same_table_top") for r in rows))

    def test_keep_candidates_floor_gap_and_top(self):
        ranked = [(f"c{i}", s) for i, s in enumerate([0.62, 0.6, 0.55, 0.5, 0.45, 0.44, 0.2])]
        self.assertEqual([c for c, _ in xbrl.keep_candidates(ranked)], ["c0", "c1", "c2", "c3", "c4"])
        self.assertEqual(xbrl.keep_candidates([("기타", 0.06), ("x", 0.04)]), [])
        self.assertEqual(xbrl.keep_candidates([]), [])

    def test_other_table_and_other_period_type_are_not_candidates(self):
        names = {r[2] for r in _match(_db())}
        self.assertNotIn("현금및현금성자산", names)   # 다른 묶음
        self.assertNotIn("자산총계", names)          # 시점 개념(회사 개념은 기간)

    def test_concept_already_same_is_not_repeated(self):
        rows = _match_with_same(_db())
        self.assertEqual([(r[0], r[2]) for r in rows], [("same", "지급수수료"), ("candidate", "수수료비용")])
        self.assertEqual(sum(r[2] == "지급수수료" for r in rows), 1)

    def test_candidates_come_after_same_in_candidate_names(self):
        con = _db()
        _match_with_same(con)
        con.execute("CREATE SCHEMA stmt")
        con.execute("CREATE TABLE stmt.fact (rcept_no VARCHAR, seq INTEGER, concept VARCHAR)")
        con.execute("CREATE TABLE stmt.fact_annotation (rcept_no VARCHAR, seq INTEGER, role_code VARCHAR, "
                    "display_order INTEGER, candidate_names VARCHAR[])")
        con.execute("INSERT INTO stmt.fact VALUES ('r', 1, ?)", [OWN])
        con.execute("INSERT INTO stmt.fact_annotation VALUES ('r', 1, 'D431410', 1, [])")
        store.attach_candidates(con)
        self.assertEqual(con.execute("SELECT candidate_names FROM stmt.fact_annotation").fetchone()[0][0], "지급수수료")


def _match_with_same(con):
    sql = f"SELECT '{OWN}', 'ifrs-full_FeeExpense', 3 WHERE ? > 0 AND ? > 0"
    with mock.patch.object(xbrl, "_SAME_VALUE", sql):
        return _match(con)


if __name__ == "__main__":
    unittest.main()
