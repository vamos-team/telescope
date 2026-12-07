"""수시공시 양식 칸 읽기: DART XML 칸 표시·날짜 원값, 거래소 HTML 값 칸, 줄·머리 이름, 숨은 글."""
import unittest
from datetime import date

from parsers import disclosure_form

DART = """<?xml version="1.0" encoding="utf-8"?>
<DOCUMENT>
<DOCUMENT-NAME ACODE="11333">주요사항보고서(자기주식 처분 결정)</DOCUMENT-NAME>
<BODY>
<TABLE><TBODY>
<TR><TD>회 사 명 :</TD><TD>주식회사 케이티</TD></TR>
</TBODY></TABLE>
<TABLE-GROUP ACLASS="TBL_SEL_STK">
<TABLE><TBODY>
<TR><TD ROWSPAN="2" COLSPAN="2">1. 처분예정주식(주)</TD><TD>보통주식</TD><TE COLSPAN="3" ACODE="SEL_OSTK">1,383</TE></TR>
<TR><TD>기타주식</TD><TE COLSPAN="3" ACODE="SEL_ESTK">-</TE></TR>
<TR><TD COLSPAN="2">4. 처분예정기간</TD><TD>시작일</TD><TU COLSPAN="3" AUNIT="SEL_BGN" AUNITVALUE="20260128">2026년 01월 28일</TU></TR>
<TR><TD COLSPAN="3">5. 처분목적</TD><TE COLSPAN="3" ACODE="SEL_PP">임직원 보상</TE></TR>
</TBODY></TABLE>
</TABLE-GROUP>
<TABLE><TBODY>
<TR><TD>구분</TD><TD>기초수량</TD><TD>기말수량</TD></TR>
<TR><TD>보통주식</TD><TE ACODE="OWN_BGN">10,926,622</TE><TE ACODE="OWN_END">10,925,239</TE></TR>
</TBODY></TABLE>
</BODY>
</DOCUMENT>""".encode("utf-8")

RESULT = """<?xml version="1.0" encoding="utf-8"?>
<DOCUMENT>
<DOCUMENT-NAME ACODE="00683">자기주식처분결과보고서</DOCUMENT-NAME>
<BODY>
<SECTION-2><TITLE ATOC="Y">1. 발행회사에 관한 사항</TITLE>
<SECTION-3><TITLE ATOC="Y">가. 명 칭 :</TITLE><P>주식회사 케이티</P></SECTION-3>
<SECTION-3><TITLE ATOC="Y">나. 주 소 :</TITLE><P>경기도 성남시</P></SECTION-3>
</SECTION-2>
<SECTION-2><TITLE ATOC="Y" AASSOCNOTE="D-0-1-2-0">2. 처분보고에 관한 내용</TITLE>
<SECTION-3><TITLE ATOC="Y">가. 주요사항보고서 제출일 :</TITLE><P>2026년 7월 14일&cr;</P></SECTION-3>
<SECTION-3><TITLE ATOC="Y">나. 처분기간 :</TITLE>
<TABLE><TBODY><TR><TU AUNIT="ACT_BGN_DT" AUNITVALUE="20260724">2026년 07월 24일</TU><TD>부터</TD></TR></TBODY></TABLE>
</SECTION-3>
</SECTION-2>
</BODY>
</DOCUMENT>""".encode("utf-8")

KRX = """<html><head><meta content="text/html; charset=euc-kr" http-equiv="Content-Type"><title>케이티/배당</title></head>
<body><div class="xforms">
<div class="xforms_title"><span class="noprint" style="display:none;">숨은 글</span><div><span>현금ㆍ현물배당 결정</span></div></div>
<table><tbody>
<tr><td colspan="2"><span>1. 배당구분</span></td><td><span class="xforms_input">결산배당</span></td></tr>
<tr><td rowspan="2"><span>3. 1주당 배당금(원)</span></td><td><span>보통주식</span></td><td><span class="xforms_input">600</span></td></tr>
<tr><td><span>종류주식</span></td><td><span class="xforms_input">-</span></td></tr>
<tr><td colspan="2"><span>6. 배당기준일</span></td><td><span class="xforms_input">2026-02-25</span></td></tr>
</tbody></table>
</div></body></html>""".encode("utf-8")


def by_code(form):
    return {f["code"]: f for f in form["fields"]}


class DartXmlTest(unittest.TestCase):
    def setUp(self):
        self.form = disclosure_form.read(DART)

    def test_form_identity(self):
        self.assertEqual((self.form["format"], self.form["form_code"], self.form["form_name"]),
                         ("dart_xml", "11333", "주요사항보고서(자기주식 처분 결정)"))

    def test_only_marked_cells_become_fields(self):
        self.assertEqual([f["code"] for f in self.form["fields"]],
                         ["SEL_OSTK", "SEL_ESTK", "SEL_BGN", "SEL_PP", "OWN_BGN", "OWN_END"])

    def test_labels_follow_row_and_rowspan(self):
        f = by_code(self.form)
        self.assertEqual(f["SEL_OSTK"]["labels"], ["1. 처분예정주식(주)", "보통주식"])
        self.assertEqual(f["SEL_ESTK"]["labels"], ["1. 처분예정주식(주)", "기타주식"])

    def test_number_text_and_date_values(self):
        f = by_code(self.form)
        self.assertEqual((f["SEL_OSTK"]["value"], f["SEL_OSTK"]["text"]), (1383.0, "1,383"))
        self.assertIsNone(f["SEL_ESTK"]["value"])
        self.assertEqual((f["SEL_BGN"]["date"], f["SEL_BGN"]["text"], f["SEL_BGN"]["value"]),
                         (date(2026, 1, 28), "2026년 01월 28일", None))
        self.assertEqual((f["SEL_PP"]["text"], f["SEL_PP"]["value"], f["SEL_PP"]["date"]), ("임직원 보상", None, None))

    def test_heads_come_from_rows_without_values(self):
        f = by_code(self.form)
        self.assertEqual((f["OWN_BGN"]["labels"], f["OWN_BGN"]["heads"]), (["보통주식"], ["기초수량"]))
        self.assertEqual(f["OWN_END"]["heads"], ["기말수량"])
        self.assertEqual(f["SEL_OSTK"]["heads"], [])


class TitledParagraphTest(unittest.TestCase):
    def setUp(self):
        self.fields = disclosure_form.read(RESULT)["fields"]

    def test_title_and_paragraph_sections_become_fields(self):
        got = [(f["table_no"], f["r"], f["section"], f["labels"], f["text"], f["date"]) for f in self.fields]
        self.assertEqual(got, [
            (None, 0, None, ["가. 명 칭 :"], "주식회사 케이티", None),
            (None, 1, None, ["나. 주 소 :"], "경기도 성남시", None),
            (None, 2, "D-0-1-2-0", ["가. 주요사항보고서 제출일 :"], "2026년 7월 14일", date(2026, 7, 14)),
            (0, 0, "D-0-1-2-0", [], "2026년 07월 24일", date(2026, 7, 24))])

    def test_section_with_table_is_not_a_titled_paragraph(self):
        self.assertEqual([f["code"] for f in self.fields if f["table_no"] is not None], ["ACT_BGN_DT"])


class KrxHtmlTest(unittest.TestCase):
    def setUp(self):
        self.form = disclosure_form.read(KRX)

    def test_format_and_title_without_hidden_text(self):
        self.assertEqual((self.form["format"], self.form["form_code"], self.form["form_name"]),
                         ("krx_html", None, "현금ㆍ현물배당 결정"))

    def test_value_cells(self):
        got = [(f["labels"], f["text"], f["value"], f["date"]) for f in self.form["fields"]]
        self.assertEqual(got, [(["1. 배당구분"], "결산배당", None, None),
                               (["3. 1주당 배당금(원)", "보통주식"], "600", 600.0, None),
                               (["3. 1주당 배당금(원)", "종류주식"], "-", None, None),
                               (["6. 배당기준일"], "2026-02-25", None, date(2026, 2, 25))])

    def test_utf8_bytes_with_euckr_meta(self):
        self.assertEqual(self.form["fields"][0]["text"], "결산배당")


class OtherTest(unittest.TestCase):
    def test_unknown_document_has_no_fields(self):
        form = disclosure_form.read(b"<html><body><table><tr><td>a</td></tr></table></body></html>")
        self.assertEqual((form["format"], form["fields"]), ("unknown", []))

    def test_empty(self):
        self.assertEqual(disclosure_form.read(b"")["fields"], [])


if __name__ == "__main__":
    unittest.main()
