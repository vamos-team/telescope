import unittest
from unittest.mock import patch

import numpy as np

from loaders.statements import from_doc


def entry(concept: str, *labels: str) -> dict:
    return {"concept": concept, "labels": list(labels)}


def fake_sim(scores: dict[tuple[str, str], float]):
    def sim(queries, targets):
        return np.array([[scores.get((q, t), 0.0) for t in targets] for q in queries])
    return sim


def run(labels: list[str], entries: list[dict], scores: dict, threshold: float = 0.75, taken: set | None = None,
        embed: bool = True) -> list[dict]:
    with patch.object(from_doc, "_sim", fake_sim(scores)):
        return from_doc.match(labels, entries, threshold, taken, embed)


class MatchOrderTest(unittest.TestCase):
    def test_exact_name_wins_over_higher_embedding_score(self):
        entries = [entry("sales", "매출액"), entry("revenue", "영업수익")]
        m = run(["매출액"], entries, {("매출액", "영업수익"): 0.99})[0]
        self.assertEqual((m["concept"], m["method"], m["score"]), ("sales", "exact", 1.0))

    def test_embedding_maps_at_or_above_threshold(self):
        entries = [entry("rev", "영업수익")]
        m = run(["수익(매출액)"], entries, {("수익(매출액)", "영업수익"): 0.75})[0]
        self.assertEqual((m["concept"], m["method"], m["score"]), ("rev", "embedding", 0.75))

    def test_below_threshold_stays_none_with_top_candidates(self):
        entries = [entry("a", "기타수익"), entry("b", "기타이익"), entry("c", "금융수익"), entry("d", "잡이익")]
        scores = {("기타영업외수익", "기타수익"): 0.7, ("기타영업외수익", "기타이익"): 0.6,
                  ("기타영업외수익", "금융수익"): 0.5, ("기타영업외수익", "잡이익"): 0.4}
        m = run(["기타영업외수익"], entries, scores)[0]
        self.assertEqual((m["concept"], m["method"]), (None, "none"))
        self.assertEqual([(c, s) for c, _, s in m["top"]], [("a", 0.7), ("b", 0.6), ("c", 0.5)])

    def test_embed_off_leaves_unmatched_rows_none(self):
        entries = [entry("rev", "영업수익")]
        with patch.object(from_doc, "_sim", side_effect=AssertionError("임베딩을 부르면 안 된다")):
            m = from_doc.match(["수익(매출액)"], entries, 0.75, None, False)[0]
        self.assertEqual(m["method"], "none")

    def test_best_score_among_labels_of_one_concept(self):
        entries = [entry("rev", "영업수익", "매출"), entry("other", "기타수익")]
        scores = {("수익(매출액)", "영업수익"): 0.6, ("수익(매출액)", "매출"): 0.9, ("수익(매출액)", "기타수익"): 0.8}
        m = run(["수익(매출액)"], entries, scores)[0]
        self.assertEqual((m["concept"], m["score"]), ("rev", 0.9))


class NoiseTest(unittest.TestCase):
    def test_numbering_note_and_spaces_are_ignored_for_exact(self):
        entries = [entry("sales", "매출액")]
        for label in ["Ⅰ. 매 출 액 (주5)", "1. 매출액(주석 3,4)", "(1) 매출액 :"]:
            with self.subTest(label=label):
                self.assertEqual(run([label], entries, {})[0]["method"], "exact")

    def test_middle_dot_variants_match_exactly(self):
        entries = [entry("loss", "유·무형자산처분손실")]
        self.assertEqual(run(["유ㆍ무형자산처분손실"], entries, {})[0]["concept"], "loss")

    def test_quarter_profit_label_matches_period_profit(self):
        entries = [entry("ni", "당기순이익")]
        self.assertEqual(run(["분기순이익"], entries, {})[0]["concept"], "ni")


class OneConceptOneRowTest(unittest.TestCase):
    def test_higher_score_row_takes_the_concept_and_the_other_moves_on(self):
        entries = [entry("borrow", "차입금"), entry("bond", "사채")]
        scores = {("단기차입금", "차입금"): 0.9, ("장기차입금", "차입금"): 0.8, ("장기차입금", "사채"): 0.76}
        a, b = run(["단기차입금", "장기차입금"], entries, scores)
        self.assertEqual((a["concept"], b["concept"]), ("borrow", "bond"))

    def test_second_row_with_no_other_candidate_stays_none(self):
        entries = [entry("borrow", "차입금")]
        scores = {("단기차입금", "차입금"): 0.9, ("장기차입금", "차입금"): 0.8}
        a, b = run(["단기차입금", "장기차입금"], entries, scores)
        self.assertEqual((a["concept"], b["method"]), ("borrow", "none"))

    def test_exact_rows_take_concepts_before_embedding(self):
        entries = [entry("borrow", "차입금"), entry("bond", "사채")]
        scores = {("장기차입금", "차입금"): 0.95, ("장기차입금", "사채"): 0.8}
        a, b = run(["장기차입금", "차입금"], entries, scores)
        self.assertEqual((a["concept"], a["method"], b["concept"], b["method"]), ("bond", "embedding", "borrow", "exact"))

    def test_taken_concept_is_not_used_even_for_exact_name(self):
        entries = [entry("begin", "기초자본"), entry("other", "기초 자본 합계")]
        scores = {("기초자본", "기초 자본 합계"): 0.8}
        m = run(["기초자본"], entries, scores, taken={"begin"})[0]
        self.assertEqual((m["concept"], m["method"]), ("other", "embedding"))

    def test_taken_set_is_updated(self):
        taken: set = set()
        run(["매출액"], [entry("sales", "매출액")], {}, taken=taken)
        self.assertEqual(taken, {"sales"})


class ReferenceThenStandardTest(unittest.TestCase):
    def rows(self, *labels: str) -> list[dict]:
        return [{"label": lab, "r": i} for i, lab in enumerate(labels)]

    def test_standard_accounts_are_tried_when_reference_misses(self):
        own = [entry("own_sales", "매출액")]
        standard = [entry("std_grant", "정부보조금의 수취"), entry("std_other", "기타")]
        scores = {("국고보조금의 수취", "정부보조금의 수취"): 0.9}
        with patch.object(from_doc, "_sim", fake_sim(scores)), patch.object(from_doc, "_standard_entries", return_value=standard):
            mapped = from_doc._map_rows(self.rows("매출액", "국고보조금의 수취", "처음 보는 줄"), own, {}, "CF", True)
        got = {k[0]: (m["concept"], m["method"]) for k, m in mapped.items()}
        self.assertEqual(got, {"매출액": ("own_sales", "exact"), "국고보조금의 수취": ("std_grant", "taxonomy"),
                               "처음 보는 줄": (None, "none")})

    def test_reference_below_its_threshold_falls_to_standard(self):
        own = [entry("own_grant", "정부보조금수령")]
        standard = [entry("std_grant", "정부보조금의 수취")]
        scores = {("국고보조금의 수취", "정부보조금수령"): 0.74, ("국고보조금의 수취", "정부보조금의 수취"): 0.9}
        with patch.object(from_doc, "_sim", fake_sim(scores)), patch.object(from_doc, "_standard_entries", return_value=standard):
            mapped = from_doc._map_rows(self.rows("국고보조금의 수취"), own, {}, "CF", True)
        self.assertEqual([(m["concept"], m["method"]) for m in mapped.values()], [("std_grant", "taxonomy")])

    def test_standard_needs_the_higher_threshold(self):
        standard = [entry("std_grant", "정부보조금의 수취")]
        scores = {("국고보조금의 수취", "정부보조금의 수취"): 0.84}
        with patch.object(from_doc, "_sim", fake_sim(scores)), patch.object(from_doc, "_standard_entries", return_value=standard):
            mapped = from_doc._map_rows(self.rows("국고보조금의 수취"), [], {}, "CF", True)
        self.assertEqual([m["method"] for m in mapped.values()], ["none"])


if __name__ == "__main__":
    unittest.main()
