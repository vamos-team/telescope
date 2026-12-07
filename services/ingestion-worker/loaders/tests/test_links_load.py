"""선 적재: 정기보고서 → 공시 링크, 알려진 날짜, 다시 적재, 읽지 못한 원문."""
import io
import json
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path

import duckdb

from loaders import links
from parsers.tests.test_report_links import REPORT

KT = "00190321"


def put(root: Path, rcept_no: str, code: str, original: bytes | None):
    folder = root / "dart_document" / KT
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{rcept_no}_{code}.json").write_text(json.dumps({"corp_code": KT, "rcept_no": rcept_no, "report_code": code}))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(f"{rcept_no}.xml", original or b"")
    (folder / f"{rcept_no}_{code}.zip").write_bytes(buf.getvalue() if original is not None else b"broken")


class LinksTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        put(self.root, "20260323001553", "11011", REPORT.encode("utf-8"))
        put(self.root, "20260515002674", "11013", None)
        self.db = str(self.root / "t.duckdb")

    def rows(self, sql):
        con = duckdb.connect(self.db, read_only=True)
        try:
            return con.execute(sql).fetchall()
        finally:
            con.close()

    def test_report_citations(self):
        stats = links.load(self.db, self.root)
        self.assertEqual(stats, {"report_cites_filing": {"reports": 1, "links": 4, "unreadable": 1}})
        got = self.rows("SELECT kind, src, seq, dst, corp_code, src_part, src_label, note, known_date FROM rel.link ORDER BY seq")
        self.assertEqual(got[1], ("report_cites_filing", "dart:20260323001553", 1, "dart:20260210000480", KT, "D-0-1-4-0",
                                  "4. 주식의 총수 등", "주요사항보고서(자기주식취득신탁계약체결결정)(26.2.10)", date(2026, 3, 23)))
        self.assertEqual(got[0][5:8], (None, None, "절 앞의 링크"))
        self.assertEqual(got[3][5:8], ("D-0-3-6-0", "6. 배당에 관한 사항", None))

    def test_reload_replaces_only_this_kind(self):
        links.load(self.db, self.root)
        con = duckdb.connect(self.db)
        con.execute("INSERT INTO rel.link VALUES ('other', 'a', 0, 'b', NULL, NULL, NULL, NULL, DATE '2026-01-01')")
        con.close()
        links.load(self.db, self.root)
        self.assertEqual(self.rows("SELECT kind, count(*) FROM rel.link GROUP BY 1 ORDER BY 1"),
                         [("other", 1), ("report_cites_filing", 4)])

    def test_company_filter(self):
        self.assertEqual(links.load(self.db, self.root, ["00159023"])["report_cites_filing"]["links"], 0)
        self.assertEqual(self.rows("SELECT count(*) FROM rel.link"), [(0,)])


if __name__ == "__main__":
    unittest.main()
