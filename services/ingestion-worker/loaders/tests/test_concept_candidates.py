import unittest
from datetime import date, datetime
from unittest import mock

import duckdb
import numpy as np

from loaders import xbrl
from loaders.statements import store

OWN = "entity00000001_OtherFees"
FEES, COMMISSIONS, RARE = "ifrs-full_FeeExpense", "ifrs-full_FeeAndCommissionExpense", "ifrs-full_ServiceExpense"
TAXONOMY = {k: {"period": "duration", "vtype": "number", "labels": {"ko": ko}}
            for k, ko in ((FEES, "지급수수료"), (COMMISSIONS, "수수료비용"), (RARE, "용역비"))}


def _db(shown: dict[str, list[str]]):
    con = duckdb.connect()
    con.execute(xbrl.SCHEMA)
    filings = [("00000001", OWN, "기타지급수수료")] + [(corp, k, TAXONOMY[k]["labels"]["ko"])
                                                     for k, corps in shown.items() for corp in corps]
    for i, (corp, concept, text) in enumerate(filings):
        r = f"2026031800{i:04d}"
        con.execute("INSERT INTO filing VALUES (?, ?, '11011', ?, ?, 'z', 'h', ?, 'v', [])",
                    [r, corp, date(2026, 3, 18), date(2025, 12, 31), datetime(2026, 3, 18)])
        con.execute("INSERT INTO label VALUES (?, ?, 'ko', 'label', ?)", [r, concept, text])
        if concept == OWN:
            con.execute("INSERT INTO context VALUES (?, 'c0', 'duration', ?, ?)", [r, date(2025, 1, 1), date(2025, 12, 31)])
            con.execute("INSERT INTO fact_numeric VALUES (?, 1, ?, 'c0', 'KRW', '-6', '1', 1)", [r, concept])
            con.execute("INSERT INTO fact_annotation VALUES (?, 1, '', '', '', ?, [], [], [], "
                        "'http://dart.fss.or.kr/role/ifrs/dart_2024-06-30_role-D431410', 1, [], NULL)", [r, text])
        else:
            con.execute("INSERT INTO presentation VALUES (?, 'http://dart.fss.or.kr/role/ifrs/dart_2024-06-30_role-D431410',"
                        " 'ifrs-full_ProfitLossAbstract', ?, 1, NULL)", [r, concept])
    return con


def _match(con):
    with mock.patch("parsers.align.similarity", lambda items, slots: np.full((len(items), len(slots)), 0.95)), \
            mock.patch("parsers.align._setting", lambda name: "test-model"):
        xbrl._concept_match(con, TAXONOMY)
    return con.execute("SELECT relation, match_type, match_concept, score FROM concept_match "
                       "WHERE concept = ? ORDER BY ALL", [OWN]).fetchall()


class ConceptCandidatesTest(unittest.TestCase):
    def test_split_vote_keeps_candidates_without_judging(self):
        rows = _match(_db({FEES: ["00000002", "00000003"], COMMISSIONS: ["00000004", "00000005"], RARE: ["00000006"]}))
        self.assertEqual(rows, [("candidate", "shown_vote_rank", COMMISSIONS, 2.0),
                                ("candidate", "shown_vote_rank", FEES, 2.0)])

    def test_clear_winner_is_same_and_runner_up_is_candidate(self):
        winners = [f"0000001{i}" for i in range(5)]
        rows = _match(_db({FEES: winners, COMMISSIONS: ["00000004", "00000005"]}))
        self.assertEqual(rows, [("candidate", "shown_vote_rank", COMMISSIONS, 2.0),
                                ("same", "shown_vote", FEES, 5.0)])

    def test_candidates_come_after_same_in_candidate_names(self):
        con = _db({FEES: [f"0000001{i}" for i in range(5)], COMMISSIONS: ["00000004", "00000005"]})
        _match(con)
        con.execute("CREATE SCHEMA stmt")
        con.execute("CREATE TABLE stmt.fact (rcept_no VARCHAR, seq INTEGER, concept VARCHAR)")
        con.execute("CREATE TABLE stmt.fact_annotation (rcept_no VARCHAR, seq INTEGER, role_code VARCHAR, "
                    "display_order INTEGER, candidate_names VARCHAR[])")
        con.execute("INSERT INTO stmt.fact VALUES ('r', 1, ?)", [OWN])
        con.execute("INSERT INTO stmt.fact_annotation VALUES ('r', 1, 'D431410', 1, [])")
        store.attach_candidates(con)
        self.assertEqual(con.execute("SELECT candidate_names FROM stmt.fact_annotation").fetchone()[0],
                         ["지급수수료", "수수료비용"])


if __name__ == "__main__":
    unittest.main()
