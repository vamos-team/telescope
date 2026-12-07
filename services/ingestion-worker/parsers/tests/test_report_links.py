"""정기보고서 원문의 공시 링크 읽기: 접수번호 링크만, 앞의 절, 문서 안 참조 제외, 옛 인코딩."""
import unittest

from parsers import report_links

REPORT = """<?xml version="1.0" encoding="utf-8"?>
<DOCUMENT>
<DOCUMENT-NAME ACODE="11011">사업보고서</DOCUMENT-NAME>
<BODY>
<P><A REFNO="20250101000001">절 앞의 링크</A></P>
<SECTION-1>
<TITLE ATOC="Y" AASSOCNOTE="D-0-1-4-0">4. 주식의 총수 등</TITLE>
<TABLE><TBODY><TR><TD><A REFNO="XII. 상세표|NEF-001|ADX-001|XII. Detailed Table">상세표 참조</A></TD></TR></TBODY></TABLE>
<P><SPAN>자세한 내용은 </SPAN>
<A REFNO="20260210000480" REFTYPE="DARTURL">주요사항보고서(자기주식취득신탁계약체결결정)(26.2.10)</A>
<SPAN> 공시를 참고바랍니다.</SPAN></P>
<TITLE>표시 없는 작은 제목</TITLE>
<P><A REFNO="20260128000350">  자기주식처분결과보고서
(26.1.28)</A></P>
</SECTION-1>
<SECTION-1>
<TITLE ATOC="Y" AASSOCNOTE="D-0-3-6-0">6. 배당에 관한 사항</TITLE>
<P><A REFNO="20260210000480" REFTYPE="DARTURL"></A></P>
</SECTION-1>
</BODY>
</DOCUMENT>"""


class ReportLinksTest(unittest.TestCase):
    def test_reads_filing_links_with_their_section(self):
        self.assertEqual(report_links.read(REPORT.encode("utf-8")), [
            {"rcept_no": "20250101000001", "text": "절 앞의 링크", "section_code": None, "section_title": None},
            {"rcept_no": "20260210000480", "text": "주요사항보고서(자기주식취득신탁계약체결결정)(26.2.10)",
             "section_code": "D-0-1-4-0", "section_title": "4. 주식의 총수 등"},
            {"rcept_no": "20260128000350", "text": "자기주식처분결과보고서 (26.1.28)",
             "section_code": "D-0-1-4-0", "section_title": "4. 주식의 총수 등"},
            {"rcept_no": "20260210000480", "text": "", "section_code": "D-0-3-6-0", "section_title": "6. 배당에 관한 사항"}])

    def test_reads_cp949_bytes(self):
        found = report_links.read(REPORT.replace('encoding="utf-8"', 'encoding="euc-kr"').encode("cp949"))
        self.assertEqual(found[1]["section_title"], "4. 주식의 총수 등")

    def test_empty(self):
        self.assertEqual(report_links.read(b""), [])


if __name__ == "__main__":
    unittest.main()
