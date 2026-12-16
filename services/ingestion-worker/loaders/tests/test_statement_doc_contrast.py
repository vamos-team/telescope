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


def mapped(label: str, entries: list[dict], scores: dict, threshold: float = 0.75) -> dict:
    with patch.object(from_doc, "_sim", fake_sim(scores)):
        return from_doc.match([label], entries, threshold)[0]


class ContrastTest(unittest.TestCase):
    def test_skips_current_candidate_for_noncurrent_row(self):
        entries = [entry("cur", "유동현금흐름위험회피파생자산"), entry("noncur", "비유동파생상품자산")]
        scores = {("비유동현금흐름위험회피파생자산", "유동현금흐름위험회피파생자산"): 0.88,
                  ("비유동현금흐름위험회피파생자산", "비유동파생상품자산"): 0.80}
        m = mapped("비유동현금흐름위험회피파생자산", entries, scores)
        self.assertEqual((m["concept"], m["method"]), ("noncur", "embedding"))

    def test_skips_noncurrent_candidate_for_current_row(self):
        entries = [entry("noncur", "비유동파생금융부채"), entry("cur", "유동파생상품부채")]
        scores = {("유동파생금융부채", "비유동파생금융부채"): 0.83, ("유동파생금융부채", "유동파생상품부채"): 0.79}
        self.assertEqual(mapped("유동파생금융부채", entries, scores)["concept"], "cur")

    def test_skips_associate_candidate_for_subsidiary_row(self):
        entries = [entry("assoc", "관계기업투자주식처분이익"), entry("sub", "종속기업투자자산처분이익")]
        scores = {("종속기업투자주식처분이익", "관계기업투자주식처분이익"): 0.83,
                  ("종속기업투자주식처분이익", "종속기업투자자산처분이익"): 0.78}
        self.assertEqual(mapped("종속기업투자주식처분이익", entries, scores)["concept"], "sub")

    def test_skips_equity_instrument_candidate_for_debt_instrument_row(self):
        entries = [entry("equity", "기타포괄손익-공정가치지분상품평가손익"), entry("debt", "기타포괄손익-공정가치채무상품의평가손익")]
        row = "기타포괄손익-공정가치 채무상품 평가손익"
        scores = {(row, "기타포괄손익-공정가치지분상품평가손익"): 0.85, (row, "기타포괄손익-공정가치채무상품의평가손익"): 0.80}
        self.assertEqual(mapped(row, entries, scores)["concept"], "debt")

    def test_skips_concept_whose_other_label_has_no_side(self):
        entries = [entry("noncur", "비유동파생금융부채", "파생금융부채"), entry("cur", "유동파생상품부채")]
        scores = {("유동파생금융부채", "파생금융부채"): 0.86, ("유동파생금융부채", "유동파생상품부채"): 0.79}
        self.assertEqual(mapped("유동파생금융부채", entries, scores)["concept"], "cur")

    def test_keeps_concept_holding_both_sides(self):
        entries = [entry("mixed", "기타포괄손익-공정가치지분상품평가손익", "기타포괄손익-공정가치채무상품평가손익"),
                   entry("other", "기타포괄손익-공정가치측정금융자산평가손익")]
        row = "기타포괄손익-공정가치 채무상품 평가손익(손실)"
        scores = {(row, "기타포괄손익-공정가치지분상품평가손익"): 0.9, (row, "기타포괄손익-공정가치측정금융자산평가손익"): 0.8}
        self.assertEqual(mapped(row, entries, scores)["concept"], "mixed")

    def test_label_naming_both_sides_does_not_set_concept_side(self):
        entries = [entry("assoc", "종속기업/관계기업/공동기업투자처분손실", "관계기업투자주식처분손실"),
                   entry("other", "유형자산처분손실")]
        row = "종속기업투자자산처분손실"
        scores = {(row, "종속기업/관계기업/공동기업투자처분손실"): 0.76, (row, "유형자산처분손실"): 0.5}
        self.assertEqual(mapped(row, entries, scores)["method"], "none")
        self.assertEqual(from_doc._held_sides(["종속기업/관계기업/공동기업투자처분손실"]), (set(), set(), set()))

    def test_opposite_candidate_is_left_out_of_top(self):
        entries = [entry("cur", "유동파생상품자산"), entry("noncur", "비유동파생금융자산")]
        scores = {("비유동파생상품자산", "유동파생상품자산"): 0.9, ("비유동파생상품자산", "비유동파생금융자산"): 0.7}
        m = mapped("비유동파생상품자산(주5)", entries, scores, threshold=0.95)
        self.assertEqual([c for c, _, _ in m["top"]], ["noncur"])

    def test_row_naming_both_sides_is_not_filtered(self):
        entries = [entry("all", "종속기업/관계기업/공동기업투자손상차손"), entry("other", "유형자산손상차손")]
        row = "종속기업, 관계기업 및 공동기업투자 손상차손"
        scores = {(row, "종속기업/관계기업/공동기업투자손상차손"): 0.9, (row, "유형자산손상차손"): 0.8}
        self.assertEqual(mapped(row, entries, scores)["concept"], "all")

    def test_row_without_contrast_word_keeps_best_score(self):
        entries = [entry("a", "단기차입금의증가"), entry("b", "장기차입금의증가")]
        scores = {("단기차입금의 순증가", "단기차입금의증가"): 0.92, ("단기차입금의 순증가", "장기차입금의증가"): 0.85}
        self.assertEqual(mapped("단기차입금의 순증가", entries, scores)["concept"], "a")

    def test_current_portion_counts_as_current(self):
        row = from_doc._sides("유동성장기차입금")
        self.assertTrue(from_doc._opposite(row, from_doc._held_sides(["비유동차입금"])))
        self.assertFalse(from_doc._opposite(row, from_doc._held_sides(["장기차입금"])))


if __name__ == "__main__":
    unittest.main()
