import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from collectors import dart_disclosure, dart_document, dart_prelim, dart_xbrl, ir_pdf, sync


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



CORP = "00159023"


class CollectOrderTest(unittest.TestCase):
    def setUp(self):
        self.raw = Path(tempfile.mkdtemp())
        self.order = []

        def listing(name, rows):
            return lambda *a, **k: self.order.append(f"{name}:list") or rows

        def fetch(name, fail=None):
            def run(corp, f, raw_dir, key):
                self.order.append(f"{name}:{f['rcept_no']}")
                if fail and f["rcept_no"] == fail:
                    raise dart_xbrl.DartError("020", "요청 제한")
                return True
            return run

        self.patches = [
            mock.patch.object(dart_xbrl, "collect", return_value={}),
            mock.patch.object(dart_xbrl, "_api_key", return_value="k"),
            mock.patch.object(dart_xbrl, "filings", listing("document", [{"rcept_no": "1"}])),
            mock.patch.object(dart_document, "fetch", fetch("document")),
            mock.patch.object(dart_prelim, "filings", listing("prelim", [{"rcept_no": "2"}])),
            mock.patch.object(dart_prelim, "fetch", fetch("prelim")),
            mock.patch.object(dart_disclosure, "filings", listing("disclosure", [{"rcept_no": "3"}, {"rcept_no": "4"}])),
            mock.patch.object(dart_disclosure, "fetch", fetch("disclosure", fail="4")),
            mock.patch.object(sync, "_collect_market", return_value={}),
            mock.patch.object(sync, "_collect_news", return_value={}),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    def test_disclosures_are_collected_after_prelim_and_failures_wait_for_next_run(self):
        stats = sync.collect(CORP, "20260101", "20261231", self.raw)

        # 잠정실적 뒤에 받아야 같은 원문을 두 번 받지 않는다(#512)
        self.assertEqual(self.order, ["document:list", "document:1", "prelim:list", "prelim:2",
                                      "disclosure:list", "disclosure:3", "disclosure:4"])
        self.assertEqual(stats["disclosure"]["saved"], 1)
        self.assertEqual(stats["pending"]["disclosure"], 1)
        waiting = json.loads((self.raw / "_pending" / f"{CORP}.json").read_text(encoding="utf-8"))
        self.assertEqual([f["rcept_no"] for f in waiting["disclosure"]], ["4"])


if __name__ == "__main__":
    unittest.main()
