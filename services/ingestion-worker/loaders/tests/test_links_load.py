"""선 적재: 정기보고서 → 공시 링크, 알려진 날짜, 다시 적재, 읽지 못한 원문."""
import io
import json
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path

import duckdb

from loaders import disclosures, links
from parsers.tests.test_disclosure_form import DART, RESULT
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
        self.assertEqual(stats["report_cites_filing"], {"reports": 1, "links": 4, "unreadable": 1})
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


def filing(root: Path, rcept_no: str, original: bytes):
    folder = root / "dart_disclosure" / KT
    folder.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(folder / f"{rcept_no}.zip", "w") as z:
        z.writestr(f"{rcept_no}.xml", original)
    (folder / f"{rcept_no}.json").write_text(json.dumps({
        "rcept_no": rcept_no, "report_nm": "공시", "rcept_dt": rcept_no[:8], "pblntf_ty": "B",
        "file": f"dart_disclosure/{KT}/{rcept_no}.zip"}, ensure_ascii=False), encoding="utf-8")


class DecisionResultTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.db = str(self.root / "t.duckdb")

    def load(self, decisions: list[str], results: dict[str, bytes]):
        for rcept_no in decisions:
            filing(self.root, rcept_no, DART)
        for rcept_no, original in results.items():
            filing(self.root, rcept_no, original)
        disclosures.load(self.db, self.root)
        stats = links.load(self.db, self.root)["result_of_decision"]
        con = duckdb.connect(self.db, read_only=True)
        try:
            return stats, con.execute("SELECT src, dst, src_label, note, known_date FROM rel.link "
                                      "WHERE kind = 'result_of_decision' ORDER BY src").fetchall()
        finally:
            con.close()

    def test_links_result_to_decision_filed_on_stated_date(self):
        stats, rows = self.load(["20260714000100", "20260601000100"], {"20260724000382": RESULT})
        self.assertEqual(stats, {"results": 1, "links": 1, "no_date": 0, "no_decision": 0})
        self.assertEqual(rows, [("dart:20260724000382", "dart:20260714000100", "가. 주요사항보고서 제출일 :",
                                 "2026년 7월 14일", date(2026, 7, 24))])

    def test_decision_received_the_next_day(self):
        _, rows = self.load(["20260715000001"], {"20260724000382": RESULT})
        self.assertEqual([r[1] for r in rows], ["dart:20260715000001"])

    def test_no_link_without_decision_or_date(self):
        undated = RESULT.replace("2026년 7월 14일".encode(), "제출의무는 없습니다.".encode())
        stats, rows = self.load(["20260601000100", "20260723000100"],
                                {"20260724000382": RESULT, "20260725000001": undated})
        self.assertEqual(stats, {"results": 2, "links": 0, "no_date": 1, "no_decision": 1})
        self.assertEqual(rows, [])


if __name__ == "__main__":
    unittest.main()
