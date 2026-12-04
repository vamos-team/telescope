import re
import unittest

from parsers.loaders import load_html

XML = """<DOCUMENT><BODY>
<SECTION-1><TITLE ATOC="Y" AASSOCNOTE="D-0-7-0-0">VII. 주주에 관한 사항</TITLE>
<P>3. 최대주주 변동 내역&cr;</P>
<LIBRARY><TABLE-GROUP ACLASS="BSH_CHA"><TITLE ATOC="N">최대주주 변동 내역</TITLE>
<TABLE><TR><TD>최대주주명</TD><TD>소유주식수</TD></TR><TR><TD>SK</TD><TD>3&cr;8</TD></TR><TR><TD>합계</TD><TD>&cr;18,000</TD></TR></TABLE>
</TABLE-GROUP></LIBRARY>
<P>4. 주식의 분포</P>
</SECTION-1></BODY></DOCUMENT>"""


class TableGroupTitleTest(unittest.TestCase):
    def setUp(self):
        self.doc = load_html(XML.encode("utf-8"), "xml")

    def heading(self, text):
        return next(b for b in self.doc.blocks if b.kind == "heading" and b.text == text)

    def test_group_title_stays_inside_group(self):
        self.assertEqual(self.heading("최대주주 변동 내역").section_path, ["VII. 주주에 관한 사항", "3. 최대주주 변동 내역"])
        self.assertEqual(self.heading("4. 주식의 분포").section_path, ["VII. 주주에 관한 사항"])

    def test_cr_mark_left_out_of_heading(self):
        self.assertTrue(any(b.kind == "heading" and b.text == "3. 최대주주 변동 내역" for b in self.doc.blocks))


HEADER = """<DOCUMENT><DOCUMENT-HEADER><DOCUMENT-NAME ACODE="11014">분기보고서</DOCUMENT-NAME></DOCUMENT-HEADER>
<BODY><COVER><COVER-TITLE ATOC="Y">분 기 보 고 서</COVER-TITLE></COVER>
<SECTION-1><TITLE ATOC="Y">【 대표이사 등의 확인 】</TITLE><P>확인</P></SECTION-1>
<SECTION-1><TITLE ATOC="Y">I. 회사의 개요</TITLE></SECTION-1></BODY></DOCUMENT>"""


class DocumentTitleTest(unittest.TestCase):
    def test_title_from_document_name(self):
        self.assertEqual(load_html(HEADER.encode("utf-8"), "xml").title, "분기보고서")

    def test_title_from_cover_without_name(self):
        xml = re.sub(r"<DOCUMENT-HEADER>.*?</DOCUMENT-HEADER>", "", HEADER, flags=re.S)
        self.assertEqual(load_html(xml.encode("utf-8"), "xml").title, "분기보고서")


if __name__ == "__main__":
    unittest.main()
