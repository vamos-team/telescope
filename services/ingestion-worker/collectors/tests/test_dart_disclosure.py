"""수시공시 수집기: 목록 합치기, 저장, 다시 받지 않기, 원문 없는 공시, 잠정실적과 겹침 (가짜 API, 네트워크 없음)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from collectors import dart_disclosure
from collectors.dart_xbrl import DartError

CORP = "00190321"
ZIP = b"PK\x03\x04fake"
ROWS = {
    "B": [{"rcept_no": "20260210000111", "report_nm": "주요사항보고서(자기주식취득신탁계약체결결정)", "rcept_dt": "20260210",
           "corp_code": CORP, "corp_name": "케이티", "flr_nm": "케이티", "rm": ""}],
    "I": [{"rcept_no": "20260210800222", "report_nm": "현금ㆍ현물배당결정", "rcept_dt": "20260210",
           "corp_code": CORP, "corp_name": "케이티", "flr_nm": "케이티", "rm": "유"},
          {"rcept_no": "20260210000111", "report_nm": "주요사항보고서(자기주식취득신탁계약체결결정)", "rcept_dt": "20260210",
           "corp_code": CORP, "corp_name": "케이티", "flr_nm": "케이티", "rm": ""}],
}


class DisclosureTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.asked, self.downloads, self.missing = [], [], set()
        for p in (mock.patch.object(dart_disclosure, "_api_key", return_value="test-key"),
                  mock.patch.object(dart_disclosure, "_json", side_effect=self.fake_json),
                  mock.patch.object(dart_disclosure, "download", side_effect=self.fake_download)):
            p.start()
            self.addCleanup(p.stop)
        self.out = self.dir / "dart_disclosure" / CORP

    def fake_json(self, endpoint, params, key):
        self.asked.append(params["pblntf_ty"])
        return {"status": "000", "total_page": 1, "list": ROWS.get(params["pblntf_ty"], [])}

    def fake_download(self, rcept_no, key):
        self.downloads.append(rcept_no)
        if rcept_no in self.missing:
            raise DartError("014", "파일이 존재하지 않습니다.")
        return ZIP

    def test_lists_every_type_once_per_filing(self):
        rows = dart_disclosure.filings(CORP, "20260101", "20261231", "test-key")
        self.assertEqual(self.asked, list(dart_disclosure.TYPES))
        self.assertEqual([(r["rcept_no"], r["pblntf_ty"]) for r in rows],
                         [("20260210000111", "B"), ("20260210800222", "I")])

    def test_saves_zip_and_list_row(self):
        stats = dart_disclosure.collect(CORP, "20260101", "20261231", self.dir)
        self.assertEqual(stats, {"saved": 2, "exists": 0, "no_file": 0})
        self.assertEqual((self.out / "20260210800222.zip").read_bytes(), ZIP)
        row = json.loads((self.out / "20260210800222.json").read_text(encoding="utf-8"))
        self.assertEqual((row["report_nm"], row["rcept_dt"], row["rm"], row["pblntf_ty"]),
                         ("현금ㆍ현물배당결정", "20260210", "유", "I"))
        self.assertEqual(row["file"], f"dart_disclosure/{CORP}/20260210800222.zip")
        self.assertNotIn("test-key", json.dumps(row))
        self.assertEqual(list(self.out.glob("*.part")), [])

    def test_skips_existing(self):
        dart_disclosure.collect(CORP, "20260101", "20261231", self.dir)
        self.downloads.clear()
        stats = dart_disclosure.collect(CORP, "20260101", "20261231", self.dir)
        self.assertEqual(stats, {"saved": 0, "exists": 2, "no_file": 0})
        self.assertEqual(self.downloads, [])

    def test_filing_without_file_keeps_list_row(self):
        self.missing.add("20260210800222")
        stats = dart_disclosure.collect(CORP, "20260101", "20261231", self.dir)
        self.assertEqual(stats, {"saved": 1, "exists": 0, "no_file": 1})
        row = json.loads((self.out / "20260210800222.json").read_text(encoding="utf-8"))
        self.assertIsNone(row["file"])
        self.assertFalse((self.out / "20260210800222.zip").exists())

    def test_other_errors_leave_nothing(self):
        with mock.patch.object(dart_disclosure, "download", side_effect=DartError("020", "요청 제한 초과")):
            with self.assertRaisesRegex(DartError, "020"):
                dart_disclosure.collect(CORP, "20260101", "20261231", self.dir)
        self.assertEqual(list(self.dir.rglob("*.json")), [])

    def test_reuses_prelim_zip(self):
        held = self.dir / "dart_prelim" / CORP / "20260210800222.zip"
        held.parent.mkdir(parents=True)
        held.write_bytes(ZIP)
        dart_disclosure.collect(CORP, "20260101", "20261231", self.dir)
        self.assertEqual(self.downloads, ["20260210000111"])
        row = json.loads((self.out / "20260210800222.json").read_text(encoding="utf-8"))
        self.assertEqual(row["file"], f"dart_prelim/{CORP}/20260210800222.zip")
        self.assertFalse((self.out / "20260210800222.zip").exists())


if __name__ == "__main__":
    unittest.main()
