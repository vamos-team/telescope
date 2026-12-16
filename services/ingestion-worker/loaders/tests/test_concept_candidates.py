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


PAIRS = {frozenset(("상품구입원가", "상품및기타구입비용")): 0.85, frozenset(("상품구입원가", "단말기구입비")): 0.72,
         frozenset(("단말기구입비", "상품매출원가")): 0.95, frozenset(("상품구입원가", "기타영업비용")): 0.65}


def _pair_similarity(items, slots):
    return np.array([[1.0 if i["name"] == s["name"] else PAIRS.get(frozenset((i["name"], s["name"])), 0.0)
                      for s in slots] for i in items])


def _own(k, corp, name, code="D310", periods=("duration",)):
    return (k, corp, list(periods), "number", [name], "ifrs-full_OperatingExpense", [code])


class PeerCandidatesTest(unittest.TestCase):
    def test_mutual_top_concepts_of_other_companies_are_linked_both_ways(self):
        own = [_own("entity1_A", "1", "상품구입원가"), _own("entity2_B", "2", "상품및기타구입비용")]
        rows = xbrl._peer_candidates(own, _pair_similarity, "m")
        self.assertEqual(rows, [("entity1_A", "candidate", "peer_top", "entity2_B", "상품및기타구입비용", 0.85, "상품구입원가", "m"),
                                ("entity2_B", "candidate", "peer_top", "entity1_A", "상품구입원가", 0.85, "상품및기타구입비용", "m")])

    def test_same_company_other_table_and_other_period_are_not_peers(self):
        own = [_own("entity1_A", "1", "상품구입원가"), _own("entity1_C", "1", "상품및기타구입비용"),
               _own("entity2_B", "2", "상품및기타구입비용", code="D520"),
               _own("entity3_D", "3", "상품및기타구입비용", periods=("instant",))]
        self.assertEqual(xbrl._peer_candidates(own, _pair_similarity, "m"), [])

    def test_one_sided_and_below_floor_are_not_linked(self):
        own = [_own("entity1_A", "1", "상품구입원가"), _own("entity2_B", "2", "단말기구입비"),
               _own("entity3_C", "3", "상품매출원가"), _own("entity4_D", "4", "기타영업비용")]
        pairs = {(r[0], r[3]) for r in xbrl._peer_candidates(own, _pair_similarity, "m")}
        self.assertNotIn(("entity1_A", "entity2_B"), pairs)   # B의 1위는 C(0.95), A(0.72)는 0.2 넘게 뒤
        self.assertIn(("entity2_B", "entity3_C"), pairs)
        self.assertNotIn(("entity1_A", "entity4_D"), pairs)   # 0.65는 하한 0.7 아래

    def test_copies_with_one_name_take_one_slot_and_same_names_are_not_kept(self):
        own = [_own(f"entity1_Y{i}", "1", "상품구입원가") for i in range(6)]
        own += [_own("entity2_B", "2", "상품및기타구입비용"), _own("entity3_C", "3", "상품구입원가"),
                _own("entity3_D", "3", "단말기구입비")]
        rows = xbrl._peer_candidates(own, _pair_similarity, "m")
        self.assertEqual({r[3] for r in rows if r[0] == "entity2_B"}, {f"entity1_Y{i}" for i in range(6)} | {"entity3_C"})

        self.assertFalse([r for r in rows if r[4] == r[6]])    # 같은 이름표끼리('상품구입원가')는 후보가 아니다

    def test_other_name_of_a_peer_is_kept_when_one_name_is_shared(self):
        own = [_own("entity1_A", "1", "상품구입원가"),
               ("entity2_B", "2", ["duration"], "number", ["상품구입원가", "상품및기타구입비용"], "x", ["D310"])]
        rows = xbrl._peer_candidates(own, _pair_similarity, "m")
        self.assertEqual([(r[0], r[4]) for r in rows], [("entity1_A", "상품및기타구입비용")])

    def test_peer_names_come_after_same_table_candidates(self):
        con = _db()
        _match(con)
        con.execute("INSERT INTO concept_match VALUES (?, 'candidate', 'peer_top', 'entity2_B', '다른회사수수료', 0.99, 'q', 'm')",
                    [OWN])
        con.execute("CREATE SCHEMA stmt")
        con.execute("CREATE TABLE stmt.fact (rcept_no VARCHAR, seq INTEGER, concept VARCHAR)")
        con.execute("CREATE TABLE stmt.fact_annotation (rcept_no VARCHAR, seq INTEGER, role_code VARCHAR, "
                    "display_order INTEGER, candidate_names VARCHAR[])")
        con.execute("INSERT INTO stmt.fact VALUES ('r', 1, ?)", [OWN])
        con.execute("INSERT INTO stmt.fact_annotation VALUES ('r', 1, 'D431410', 1, [])")
        store.attach_candidates(con)
        self.assertEqual(con.execute("SELECT candidate_names FROM stmt.fact_annotation").fetchone()[0],
                         ["지급수수료", "수수료비용", "다른회사수수료"])


def _match_with_same(con):
    sql = f"SELECT '{OWN}', 'ifrs-full_FeeExpense', 3 WHERE ? > 0 AND ? > 0"
    with mock.patch.object(xbrl, "_SAME_VALUE", sql):
        return _match(con)


if __name__ == "__main__":
    unittest.main()
