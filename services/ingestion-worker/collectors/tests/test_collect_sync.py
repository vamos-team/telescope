import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from collectors import dart_prelim, ir_pdf, sync


class PrelimDatesTest(unittest.TestCase):
    def test_period_and_first_date(self):
        self.assertEqual(dart_prelim.fiscal_period("20230209800234"), "2022Q4")
        self.assertEqual(dart_prelim.fiscal_period("20231107800100"), "2023Q3")
        d = Path(tempfile.mkdtemp())
        folder = d / dart_prelim.SOURCE / "00190321"
        folder.mkdir(parents=True)
        for rcept_no in ("20230209800236", "20230209800234", "20230110800001", "20230508800001"):
            (folder / f"{rcept_no}.json").write_text("{}", encoding="utf-8")
        self.assertEqual(dart_prelim.first_dates("00190321", d), {"2022Q4": "2023-01-10", "2023Q1": "2023-05-08"})


class CollectIrTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        prelim = self.dir / dart_prelim.SOURCE / "00190321"
        prelim.mkdir(parents=True)
        (prelim / "20230209800234.json").write_text("{}", encoding="utf-8")
        self.ir = self.dir / ir_pdf.SOURCE / "00190321"
        self.ir.mkdir(parents=True)
        (self.ir / "2022Q4.pdf").write_bytes(b"%PDF")

    def run_collect(self):
        with mock.patch.object(sync.ir_notice, "collect") as notice, \
                mock.patch.object(sync.ir_pdf, "collect", return_value={"saved": 0, "missing": []}) as pdf:
            out = sync._collect_ir("00190321", "20221201", "20231231", self.dir)
        return out, notice.called, pdf.call_args

    def test_undated_pdf_is_collected_again(self):
        (self.ir / "2022Q4.json").write_text(json.dumps({"published_date": None}), encoding="utf-8")
        out, notice_called, pdf_args = self.run_collect()
        self.assertTrue(notice_called)
        self.assertEqual(pdf_args.args[1:3], ("2022Q4", "2022Q4"))
        self.assertEqual(out["missing"], ["2022Q4"])                     # 날짜를 못 찾으면 대기로 남음

    def test_dated_pdf_is_skipped(self):
        (self.ir / "2022Q4.json").write_text(json.dumps({"published_date": "2023-02-09"}), encoding="utf-8")
        out, notice_called, pdf_args = self.run_collect()
        self.assertEqual(out, {"wanted": 1, "missing": []})
        self.assertFalse(notice_called)


if __name__ == "__main__":
    unittest.main()
