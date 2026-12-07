"""수시공시 적재: 목록 한 줄과 양식 칸, 원문 없는 공시, 읽지 못한 원문, 회사 고르기."""
import io
import json
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path

import duckdb

from loaders import disclosures
from parsers.tests.test_disclosure_form import DART, KRX

KT, SKT = "00190321", "00159023"


def put(root: Path, corp: str, rcept_no: str, ty: str, name: str, original: bytes | None, broken: bool = False):
    folder = root / "dart_disclosure" / corp
    folder.mkdir(parents=True, exist_ok=True)
    file = None
    if original is not None:
        file = f"dart_disclosure/{corp}/{rcept_no}.zip"
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr(f"{rcept_no}.xml", original)
        (folder / f"{rcept_no}.zip").write_bytes(b"not a zip" if broken else buf.getvalue())
    (folder / f"{rcept_no}.json").write_text(json.dumps({
        "corp_code": corp, "corp_name": "회사", "report_nm": name, "rcept_no": rcept_no, "flr_nm": "회사 ",
        "rcept_dt": rcept_no[:8], "rm": "유", "pblntf_ty": ty, "file": file}, ensure_ascii=False), encoding="utf-8")


class LoadTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        put(self.root, KT, "20260120000144", "B", "주요사항보고서(자기주식처분결정)", DART)
        put(self.root, KT, "20260210800384", "I", "현금ㆍ현물배당결정               ", KRX)
        put(self.root, KT, "20260210000480", "B", "[첨부정정]주요사항보고서(자기주식취득신탁계약체결결정)", None)
        put(self.root, KT, "20260211000850", "J", "지급수단별지급금액", DART, broken=True)
        put(self.root, SKT, "20260305000001", "B", "주요사항보고서(자기주식처분결정)", DART)
        self.db = str(self.root / "t.duckdb")

    def rows(self, sql):
        con = duckdb.connect(self.db, read_only=True)
        try:
            return con.execute(sql).fetchall()
        finally:
            con.close()

    def test_filings_and_fields(self):
        stats = disclosures.load(self.db, self.root)
        self.assertEqual(stats, {"filings": 5, "fields": 16, "no_file": 1, "unreadable": 1})
        got = self.rows("SELECT rcept_no, corp_code, pblntf_ty, report_nm, flr_nm, published_date, format, form_code, "
                        "n_fields, parse_status FROM disc.filing ORDER BY rcept_no")
        self.assertEqual(got[0], ("20260120000144", KT, "B", "주요사항보고서(자기주식처분결정)", "회사", date(2026, 1, 20),
                                  "dart_xml", "11333", 6, "parsed"))
        self.assertEqual(got[1][3:], ("[첨부정정]주요사항보고서(자기주식취득신탁계약체결결정)", "회사", date(2026, 2, 10),
                                      None, None, 0, "no_file"))
        self.assertEqual(got[2][3:], ("현금ㆍ현물배당결정", "회사", date(2026, 2, 10), "krx_html", None, 4, "parsed"))
        self.assertEqual(got[3][6:], (None, None, 0, "unreadable"))

    def test_field_values(self):
        disclosures.load(self.db, self.root)
        self.assertEqual(self.rows("SELECT code, labels, text, value, date FROM disc.field "
                                   "WHERE rcept_no = '20260120000144' AND code = 'SEL_BGN'"),
                         [("SEL_BGN", ["4. 처분예정기간", "시작일"], "2026년 01월 28일", None, date(2026, 1, 28))])
        self.assertEqual(self.rows("SELECT labels, value FROM disc.field WHERE rcept_no = '20260210800384' AND value IS NOT NULL"),
                         [(["3. 1주당 배당금(원)", "보통주식"], 600.0)])

    def test_raw_file_and_hash(self):
        disclosures.load(self.db, self.root)
        file, sha = self.rows("SELECT raw_file, raw_sha256 FROM disc.filing WHERE rcept_no = '20260120000144'")[0]
        self.assertEqual(file, f"dart_disclosure/{KT}/20260120000144.zip")
        self.assertEqual(len(sha), 64)

    def test_company_filter_and_reload(self):
        self.assertEqual(disclosures.load(self.db, self.root, [SKT])["filings"], 1)
        self.assertEqual(disclosures.load(self.db, self.root, [SKT])["filings"], 1)
        self.assertEqual(self.rows("SELECT count(*), count(DISTINCT corp_code) FROM disc.filing"), [(1, 1)])

    def test_quarter_end_follows_the_fiscal_year_end_month(self):
        self.assertEqual(disclosures.quarter_end(date(2026, 2, 10), 12), date(2026, 3, 31))
        self.assertEqual(disclosures.quarter_end(date(2026, 4, 1), 12), date(2026, 6, 30))
        self.assertEqual(disclosures.quarter_end(date(2026, 4, 1), 3), date(2026, 6, 30))
        self.assertEqual(disclosures.quarter_end(date(2026, 11, 5), 6), date(2026, 12, 31))
        self.assertEqual(disclosures.quarter_end(date(2024, 1, 15), 2), date(2024, 2, 29))

    def test_quarter_end_needs_company_info(self):
        folder = self.root / "dart_company" / KT
        folder.mkdir(parents=True)
        (folder / "a.json").write_text(json.dumps({"corp_code": KT, "acc_mt": "12"}))
        (folder / "a.meta.json").write_text(json.dumps({"file": f"dart_company/{KT}/a.json", "collected_at": "2026-12-01T00:00:00+00:00"}))
        disclosures.load(self.db, self.root)
        self.assertEqual(self.rows("SELECT corp_code, quarter_end FROM disc.filing WHERE rcept_no IN "
                                   "('20260120000144', '20260305000001') ORDER BY 1"),
                         [(SKT, None), (KT, date(2026, 3, 31))])

    def test_no_raw_folder(self):
        stats = disclosures.load(self.db, self.root / "none")
        self.assertEqual(stats["filings"], 0)
        self.assertEqual(self.rows("SELECT count(*) FROM disc.filing"), [(0,)])


if __name__ == "__main__":
    unittest.main()
