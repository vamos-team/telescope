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
from parsers.tests.test_disclosure_form import CORRECTION, DART, RESULT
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

    def test_link_to_a_later_filing_is_known_from_that_filing_date(self):
        put(self.root, "20260110000001", "11013", REPORT.encode("utf-8"))
        links.load(self.db, self.root)
        self.assertEqual(self.rows("SELECT DISTINCT known_date FROM rel.link WHERE src = 'dart:20260110000001' "
                                   "AND dst = 'dart:20260210000480'"), [(date(2026, 2, 10),)])
        self.assertEqual(self.rows("SELECT known_date FROM rel.link WHERE src = 'dart:20260110000001' "
                                   "AND dst = 'dart:20250101000001'"), [(date(2026, 1, 10),)])

    def test_reload_replaces_only_this_kind(self):
        links.load(self.db, self.root)
        con = duckdb.connect(self.db)
        con.execute("INSERT INTO rel.link VALUES ('other', 'a', 0, 'b', NULL, NULL, NULL, 'x', NULL, DATE '2026-01-01')")
        con.close()
        links.load(self.db, self.root)
        self.assertEqual(self.rows("SELECT kind, count(*) FROM rel.link GROUP BY 1 ORDER BY 1"),
                         [("other", 1), ("report_cites_filing", 4)])

    def test_company_filter(self):
        self.assertEqual(links.load(self.db, self.root, ["00159023"])["report_cites_filing"]["links"], 0)
        self.assertEqual(self.rows("SELECT count(*) FROM rel.link"), [(0,)])


def filing(root: Path, rcept_no: str, original: bytes | None, name: str = "공시", filer: str = "케이티"):
    folder = root / "dart_disclosure" / KT
    folder.mkdir(parents=True, exist_ok=True)
    if original is not None:
        with zipfile.ZipFile(folder / f"{rcept_no}.zip", "w") as z:
            z.writestr(f"{rcept_no}.xml", original)
    (folder / f"{rcept_no}.json").write_text(json.dumps({
        "rcept_no": rcept_no, "report_nm": name, "flr_nm": filer, "rcept_dt": rcept_no[:8], "pblntf_ty": "B",
        "file": f"dart_disclosure/{KT}/{rcept_no}.zip" if original is not None else None}, ensure_ascii=False), encoding="utf-8")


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


class CorrectionTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.db = str(self.root / "t.duckdb")

    def load(self):
        disclosures.load(self.db, self.root)
        stats = links.load(self.db, self.root)["corrects"]
        con = duckdb.connect(self.db, read_only=True)
        try:
            return stats, con.execute("SELECT src, dst, basis, note, known_date FROM rel.link WHERE kind = 'corrects' "
                                      "ORDER BY src").fetchall()
        finally:
            con.close()

    def test_stated_date_picks_the_original_not_the_nearest(self):
        filing(self.root, "20260310003058", DART, "주요사항보고서(자기주식처분결정)")
        filing(self.root, "20260401000001", DART, "주요사항보고서(자기주식처분결정)")
        filing(self.root, "20260415000003", CORRECTION, "[기재정정]주요사항보고서(자기주식처분결정)")
        stats, rows = self.load()
        self.assertEqual(stats, {"corrections": 1, "stated_date": 1, "same_name": 0, "no_original": 0})
        self.assertEqual(rows, [("dart:20260415000003", "dart:20260310003058", "stated_date", "2026-03-10", date(2026, 4, 15))])

    def test_without_file_falls_back_to_latest_same_name_and_filer(self):
        filing(self.root, "20260210000397", DART, "주요사항보고서(자기주식취득신탁계약체결결정)")
        filing(self.root, "20260210000399", DART, "주요사항보고서(자기주식취득신탁계약체결결정)", filer="다른 제출인")
        filing(self.root, "20260210000480", None, "[첨부정정]주요사항보고서(자기주식취득신탁계약체결결정)")
        stats, rows = self.load()
        self.assertEqual((stats["same_name"], rows[0][1:4]), (1, ("dart:20260210000397", "same_name", None)))

    def test_no_original_in_data(self):
        filing(self.root, "20260415000003", CORRECTION, "[기재정정]주요사항보고서(자기주식처분결정)")
        stats, rows = self.load()
        self.assertEqual((stats["no_original"], rows), (1, []))


class ReportLinksTest(unittest.TestCase):
    def setUp(self):
        self.con = duckdb.connect()
        self.con.execute("""
            CREATE SCHEMA stmt;
            CREATE TABLE stmt.filing (rcept_no VARCHAR, corp_code VARCHAR, period VARCHAR, period_end DATE, rcept_date DATE,
                                      amends VARCHAR);
            CREATE TABLE prelim_filing (rcept_no VARCHAR, corp_code VARCHAR, basis VARCHAR, period VARCHAR, period_end DATE,
                                        published_date DATE);
            INSERT INTO stmt.filing VALUES
                ('20260323001553', '00190321', '2025.12', DATE '2025-12-31', DATE '2026-03-23', NULL),
                ('20260515002674', '00190321', '2026.03', DATE '2026-03-31', DATE '2026-05-15', NULL),
                ('20260601000001', '00190321', '2026.03', DATE '2026-03-31', DATE '2026-06-01', '20260515002674'),
                ('20260514000001', '00159023', '2026.03', DATE '2026-03-31', DATE '2026-05-14', NULL);
            INSERT INTO prelim_filing VALUES
                ('20260512800089', '00190321', 'consolidated', '2026Q1', DATE '2026-03-31', DATE '2026-05-12'),
                ('20270210800001', '00190321', 'consolidated', '2026Q4', DATE '2026-12-31', DATE '2027-02-10');
        """)

    def rows(self, kind):
        return self.con.execute("SELECT src, dst, src_part, basis, note, known_date FROM rel.link WHERE kind = ? ORDER BY src",
                                [kind]).fetchall()

    def test_report_follows_the_previous_original_report(self):
        self.assertEqual(links.report_sequence(self.con), {"links": 1})
        self.assertEqual(self.rows("follows_report"), [("dart:20260515002674", "dart:20260323001553", None, "sequence",
                                                        "2025.12", date(2026, 5, 15))])

    def test_prelim_links_to_the_report_of_its_quarter(self):
        self.assertEqual(links.earnings_releases(self.con), {"prelim": 1, "ir": 0})
        self.assertEqual(self.rows("release_of_report"), [("dart:20260512800089", "dart:20260515002674", "consolidated",
                                                           "same_quarter", "2026Q1", date(2026, 5, 15))])

    def test_ir_document_links_through_the_prelim_quarter_label(self):
        self.con.execute("""
            CREATE SCHEMA doc;
            CREATE TABLE doc.doc_table (document_key VARCHAR, corp_code VARCHAR, period VARCHAR, published_date DATE,
                                        doc_type VARCHAR);
            INSERT INTO doc.doc_table VALUES
                ('ir:00190321:2026Q1', '00190321', '2026Q1', DATE '2026-05-12', 'IR'),
                ('ir:00190321:2026Q1', '00190321', '2026Q1', DATE '2026-05-12', 'IR'),
                ('dart:20260515002674', '00190321', '2026Q1', DATE '2026-05-15', 'DART');
        """)
        self.assertEqual(links.earnings_releases(self.con), {"prelim": 1, "ir": 1})
        self.assertEqual(self.rows("release_of_report")[1][:2], ("ir:00190321:2026Q1", "dart:20260515002674"))


class NewsMentionTest(unittest.TestCase):
    def setUp(self):
        self.con = duckdb.connect()
        self.con.execute("""
            CREATE SCHEMA disc; CREATE SCHEMA news;
            CREATE TABLE disc.filing (rcept_no VARCHAR, corp_code VARCHAR, published_date DATE);
            CREATE TABLE disc.field (rcept_no VARCHAR, value DOUBLE, date DATE);
            CREATE TABLE news.article (article_id VARCHAR, published_date DATE, title VARCHAR, description VARCHAR,
                                       body_text VARCHAR);
            CREATE TABLE news.article_corp (article_id VARCHAR, corp_code VARCHAR);
            INSERT INTO disc.filing VALUES ('20260210000397', '00190321', DATE '2026-02-10');
            INSERT INTO disc.field VALUES ('20260210000397', 250000000000, NULL), ('20260210000397', NULL, DATE '2026-03-10'),
                                          ('20260210000397', 7, DATE '2026-02-10');
        """)

    def article(self, article_id: str, day: str, body: str, corp: str = "00190321"):
        self.con.execute("INSERT INTO news.article VALUES (?, ?, 'KT 자사주', NULL, ?)", [article_id, day, body])
        self.con.execute("INSERT INTO news.article_corp VALUES (?, ?)", [article_id, corp])

    def links(self):
        stats = links.news_mentions(self.con)
        return stats, self.con.execute("SELECT src, dst, basis, note, known_date FROM rel.link ORDER BY src").fetchall()

    def test_needs_both_a_value_and_a_date_of_the_filing(self):
        self.article("a1", "2026-02-11", "KT가 2,500억원 규모 자사주를 3월 10일부터 사들인다.")
        self.article("a2", "2026-02-11", "KT가 2500억원 규모 자사주를 사들인다.")
        self.article("a3", "2026-02-11", "KT가 3월 10일 주주총회를 연다.")
        stats, rows = self.links()
        self.assertEqual(stats, {"articles": 3, "links": 1})
        self.assertEqual(rows, [("news:a1", "dart:20260210000397", "same_value_and_date", "2,500억 / 3월 10일", date(2026, 2, 11))])

    def test_number_inside_a_longer_number_does_not_count(self):
        self.article("a1", "2026-02-11", "매출 12,500억원을 3월 10일 발표했다.")
        self.article("a2", "2026-02-11", "13월 10일은 없고 2,500억원이다.")
        self.assertEqual(self.links()[1], [])

    def test_only_articles_near_the_filing_date_and_of_the_same_company(self):
        body = "2,500억원 자사주를 3월 10일부터 매입"
        self.article("early", "2026-02-08", body)
        self.article("late", "2026-02-18", body)
        self.article("other", "2026-02-11", body, corp="00159023")
        self.article("eve", "2026-02-09", body)
        self.article("week", "2026-02-17", body)
        self.assertEqual([(r[0], r[4]) for r in self.links()[1]], [("news:eve", date(2026, 2, 10)), ("news:week", date(2026, 2, 17))])

    def test_number_texts(self):
        self.assertEqual(links.number_texts(250000000000), ["250,000,000,000", "2,500억", "2500억"])
        self.assertEqual(links.number_texts(2000000000000), ["2,000,000,000,000", "2조", "20,000억", "20000억"])
        self.assertEqual(links.number_texts(144657867600), ["144,657,867,600"])
        self.assertEqual(links.number_texts(600), [])
        self.assertEqual(links.number_texts(1.1), [])


if __name__ == "__main__":
    unittest.main()
