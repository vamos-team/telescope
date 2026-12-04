"""표 셀 단위 판정과 저장된 표의 단위 재계산 (#353)."""
import copy
import unittest

from parsers.model import RawCell
from parsers.numbers import currency_unit, is_ratio_label, measure_unit
from parsers.tables import analyze, recompute_units


def g(rows):
    return [[RawCell(x) for x in row] for row in rows]


def cell(ta, col, row=None):
    return next(c for c in ta.cells if c.col_path and c.col_path[-1] == col and (row is None or c.row_label == row))


class CellUnitTest(unittest.TestCase):
    def test_area_column_is_not_money(self):
        ta = analyze(g([["소재지", "면적(㎡)", "장부금액"], ["서울", "4,415", "1,200"]]), ["(단위: 백만원)"])
        self.assertEqual((cell(ta, "면적(㎡)").unit, cell(ta, "면적(㎡)").value_base), ("㎡", 4415.0))
        self.assertEqual((cell(ta, "장부금액").unit, cell(ta, "장부금액").value_base), ("백만원", 1.2e9))

    def test_percent_tail_label_is_ratio(self):
        ta = analyze(g([["구분", "제25기"], ["ROE(%)", "12.3"], ["매출액", "100"]]), ["(단위: 백만원)"])
        roe = cell(ta, "제25기", "ROE(%)")
        self.assertEqual((roe.unit, roe.value_base, roe.note), ("%", 12.3, "ratio_label"))
        self.assertEqual(cell(ta, "제25기", "매출액").value_base, 1e8)

    def test_percent_tail_column(self):
        ta = analyze(g([["발행일", "상환액", "이자율 (%)"], ["2020.01.17", "500", "1.760"]]), ["(단위: 백만원)"])
        self.assertEqual((cell(ta, "이자율 (%)").unit, cell(ta, "이자율 (%)").value_base), ("%", 1.76))

    def test_currency_mark_in_row_label(self):
        ta = analyze(g([["구분", "당기말"], ["외화금액 [JPY, 천]", "400,000"], ["원화금액", "3,600"]]),
                     ["(단위: 백만원)"])
        jpy = cell(ta, "당기말", "외화금액 [JPY, 천]")
        self.assertEqual((jpy.unit, jpy.value_base), ("JPY", 4e8))
        self.assertEqual(cell(ta, "당기말", "원화금액").unit, "백만원")

    def test_currency_in_column_header(self):
        ta = analyze(g([["계약일", "약정금액 (USD)"], ["2020.06.15", "13,500,000"]]), ["(단위: 백만원)"])
        self.assertEqual((cell(ta, "약정금액 (USD)").unit, cell(ta, "약정금액 (USD)").value_base), ("USD", 1.35e7))

    def test_label_helpers(self):
        self.assertEqual(currency_unit("사채, 명목금액, USD [USD, 천]"), ("USD", 1e3))
        self.assertEqual(currency_unit("차입금 [KRW, 백만]"), ("백만원", 1e6))
        self.assertEqual(currency_unit("매출액"), ("", 1.0))
        self.assertEqual(measure_unit("에너지 사용량(TJ)"), "TJ")
        self.assertEqual(measure_unit("온실가스 배출량(tCO₂eq)"), "tCO₂eq")
        self.assertTrue(is_ratio_label("YoY(%)"))
        self.assertFalse(is_ratio_label("매출액(주1)"))


class FormHeaderTest(unittest.TestCase):
    def test_employee_table(self):
        rows = [["사업부문", "직원", "직원", "소속 외근로자", "연간급여총액"],
                ["사업부문", "직 원 수", "평 균&cr;근속연수", "계", "연간급여총액"],
                ["전체", "4,271", "15.2", "13", "300"]]
        ta = analyze(g(rows), ["(단위: 백만원)"])
        got = {c.col_path[-1]: (c.unit, c.value_base, c.note) for c in ta.cells}
        self.assertEqual(got["직 원 수"], ("명", 4271.0, "form_label"))
        self.assertEqual(got["평 균&cr;근속연수"], ("년", 15.2, "form_label"))
        self.assertEqual(got["계"], ("명", 13.0, "form_label"))
        self.assertEqual(got["연간급여총액"], ("백만원", 3e8, ""))

    def test_company_count_row_and_partial_match(self):
        ta = analyze(g([["구분", "제40기"], ["연결에 포함된 회사 수", "49"], ["직원수 대비 매출", "7"]]),
                     ["(단위: 백만원)"])
        self.assertEqual(cell(ta, "제40기", "연결에 포함된 회사 수").unit, "사")
        self.assertEqual(cell(ta, "제40기", "직원수 대비 매출").unit, "백만원")


class NoteRefColumnTest(unittest.TestCase):
    def test_note_number_column(self):
        ta = analyze(g([["과목", "주 석", "제40기"], ["현금", "5", "1,200"], ["매출채권", "-", "300"]]),
                     ["(단위: 원)"])
        note = [c for c in ta.cells if c.col_path == ["주 석"]]
        self.assertEqual({(c.unit, c.value_base, c.note) for c in note}, {("", None, "note_ref")})
        self.assertEqual(cell(ta, "제40기", "현금").unit, "원")

    def test_not_note_numbers(self):
        for rows in ([["과목", "주석", "제40기"], ["현금", "1,500", "1,200"]],
                     [["과목", "주석", "제40기"], ["현금", "5.5", "1,200"]],
                     [["원재료", "주석"], ["가격", "12"]]):
            ta = analyze(g(rows), ["(단위: 원)"])
            self.assertEqual(cell(ta, "주석").unit, "원", rows)

    def test_excel_note_number_column(self):
        grid = [[RawCell("과목"), RawCell("주석"), RawCell("당기")],
                [RawCell("현금"), RawCell("5.0", number=5.0, number_format="General"),
                 RawCell("1200.0", number=1200.0, number_format="#,##0")]]
        ta = analyze(grid, ["(단위: 백만원)"])
        self.assertEqual((cell(ta, "주석").unit, cell(ta, "주석").note), ("", "note_ref"))
        self.assertEqual(cell(ta, "당기").unit, "백만원")

    def test_recompute_matches_analyze(self):
        rows = [["과목", "주석", "제40기"], ["현금", "5", "1,200"]]
        ta = analyze(g(rows), ["(단위: 백만원)"])
        cells = [{k: getattr(c, k) for k in ("r", "c", "row_label", "col_path", "text", "value", "value_base",
                                              "unit", "note", "number_format")} for c in ta.cells]
        stored = copy.deepcopy(cells)
        stored[0].update(unit="백만원", value_base=5e6, note="")
        t = {"context": ["(단위: 백만원)"], "header_paths": ta.header_paths, "rows": rows, "cells": stored,
             "warnings": []}
        self.assertEqual(recompute_units(t), 1)
        self.assertEqual(t["cells"], cells)


class RecomputeUnitsTest(unittest.TestCase):
    def _stored(self):
        ta = analyze(g([["소재지", "면적(㎡)", "장부금액"], ["서울", "4,415", "1,200"]]), ["(단위: 백만원)"])
        cells = [{k: getattr(c, k) for k in ("r", "c", "row_label", "col_path", "text", "value", "value_base",
                                              "unit", "note", "number_format")} for c in ta.cells]
        return {"unit": ta.unit, "context": ["(단위: 백만원)"], "header_paths": ta.header_paths,
                "rows": [["소재지", "면적(㎡)", "장부금액"], ["서울", "4,415", "1,200"]], "cells": cells, "warnings": []}

    def test_fixes_old_money_cell(self):
        t = self._stored()
        area = next(c for c in t["cells"] if c["col_path"] == ["면적(㎡)"])
        area.update(unit="백만원", value_base=4.415e9)
        self.assertEqual(recompute_units(t), 1)
        self.assertEqual((area["unit"], area["value_base"]), ("㎡", 4415.0))

    def test_same_rules_change_nothing(self):
        t = self._stored()
        before = copy.deepcopy(t)
        self.assertEqual(recompute_units(t), 0)
        self.assertEqual(t["cells"], before["cells"])

    def test_keeps_inline_unit_cells(self):
        t = self._stored()
        t["cells"].append({"r": 1, "c": 3, "row_label": "서울", "col_path": ["비고"], "text": "1,200억원",
                           "value": 1.2e11, "value_base": 1.2e11, "unit": "원", "note": "inline_unit",
                           "number_format": ""})
        recompute_units(t)
        self.assertEqual(t["cells"][-1]["unit"], "원")


if __name__ == "__main__":
    unittest.main()
