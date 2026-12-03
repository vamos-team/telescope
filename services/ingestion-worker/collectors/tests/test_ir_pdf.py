"""IR 자료 PDF 수집기: 회사별 목록 읽기, 발표일, 다시 올린 판, 저장 (가짜 응답, 네트워크 없음)."""
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from collectors import ir_pdf

SKT_PAGE = """<html><body><ul>
<li><div class="title-wrap"><span class="title" id="tit_1">2021년 연간 실적발표</span></div>
  <input type="hidden" value="2022년 2월 9일 수요일 16:00 KST" id="disp_date_1" />
  <a href="/img/kor/qua/20220209/4Q21InvestorBriefingKOR.pdf" class="invest-download-nor pdf">PDF</a>
  <a href="/img/kor/qua/20220209/2020년연간실적발표국문.pdf" class="invest-download-nor news">보도자료</a></li>
<li><div class="title-wrap"><span class="title" id="tit_2">2021년 3Q 실적발표</span></div>
  <input type="hidden" value="" id="disp_date_2" />
  <a href="/img/kor/qua/20211118/3Q21InvestorBriefing국문.pdf" class="invest-download-nor pdf">PDF</a></li>
</ul></body></html>""".encode()

LGU_ROWS = [{"titNm": "2026년 1분기 실적발표 ", "cmpyRfqAtclBaseDt": None, "dataInptDttm": "2026-05-07 09:31:48",
             "atclApndFiles": [
                 {"apndFileNm": "20260507-102620-822-9CVkWOAo.xlsx", "apndFileOcpyNm": "1Q26.xlsx",
                  "apndFilePathCntn": "/fcmm/cm/bm/pd/", "apndFilePlcyNm": "public-file"},
                 {"apndFileNm": "20260507-102611-905-Sgu0oZL7.pdf", "apndFileOcpyNm": "1Q26_ER_FF.pdf",
                  "apndFilePathCntn": "/fcmm/cm/bm/pd/", "apndFilePlcyNm": "public-file"}]}]

KT_DATA = {"returnCode": "ok", "data": {"achPreList": [
    {"yyInfo": "2025", "qtrType": "04", "ptDateInfo": "2월 10일(화) 오후 3시",
     "saveFilePath01": "/attach/record/2026", "saveFileNm01": "4Q25_KT_ER_PT_KOR.pdf", "upldFileNm01": "4Q25.pdf"},
    {"yyInfo": "2025", "qtrType": "03", "ptDateInfo": "11월 7일(금) 오후 3시",
     "saveFilePath01": "/attach/record/2025/", "saveFileNm01": "3Q25 KT ER.pdf"},
    {"yyInfo": "2025", "qtrType": "02", "saveFilePath01": None, "saveFileNm01": None},
    {"yyInfo": "2022", "qtrType": "03", "ptDateInfo": "2022. 11. 8(화)  오후 3시",
     "saveFilePath01": "/attach/record/2022", "saveFileNm01": "3Q22.pdf"},
    {"yyInfo": "2021", "qtrType": "04", "ptDateInfo": "2022.02.09(수) 오후 2시",
     "saveFilePath01": "/attach/record/2022", "saveFileNm01": "4Q21.pdf"},
    {"yyInfo": "2022", "qtrType": "04", "ptDateInfo": "",
     "saveFilePath01": "/attach/record/2023", "saveFileNm01": "4Q22.pdf"}]}}


class ParseTest(unittest.TestCase):
    def test_skt_annual_is_q4_and_only_ir_pdf(self):
        items = ir_pdf.parse_skt(SKT_PAGE)
        self.assertEqual([i["period"] for i in items], ["2021Q4", "2021Q3"])
        self.assertEqual(items[0]["url"], "https://www.sktelecom.com/img/kor/qua/20220209/4Q21InvestorBriefingKOR.pdf")
        self.assertEqual((items[0]["site_date"], items[0]["uploaded_date"]), ("2022-02-09", "2022-02-09"))
        self.assertEqual((items[1]["site_date"], items[1]["uploaded_date"]), (None, "2021-11-18"))
        self.assertEqual(items[1]["url"],                               # 한글 파일 이름은 인코딩한다
                         "https://www.sktelecom.com/img/kor/qua/20211118/3Q21InvestorBriefing%EA%B5%AD%EB%AC%B8.pdf")
        self.assertEqual(items[1]["file_name"], "3Q21InvestorBriefing국문.pdf")

    def test_lgu_picks_pdf_attachment(self):
        [item] = ir_pdf.parse_lgu(LGU_ROWS)
        self.assertEqual(item["period"], "2026Q1")
        self.assertIn("fileName=20260507-102611-905-Sgu0oZL7.pdf", item["url"])
        self.assertEqual((item["site_date"], item["uploaded_date"]), ("2026-05-07", "2026-05-07"))

    def test_kt_url_and_year_of_q4_date(self):
        items = ir_pdf.parse_kt(KT_DATA)
        self.assertEqual([i["period"] for i in items], ["2025Q4", "2025Q3", "2022Q3", "2021Q4", "2022Q4"])
        self.assertEqual(items[0]["url"], "https://corp.kt.com/attach/record/2026/4Q25_KT_ER_PT_KOR.pdf")
        self.assertEqual(items[0]["site_date"], "2026-02-10")          # 4분기 발표는 이듬해
        self.assertEqual(items[1]["url"], "https://corp.kt.com/attach/record/2025/3Q25%20KT%20ER.pdf")
        self.assertEqual(items[1]["site_date"], "2025-11-07")
        self.assertEqual([i["site_date"] for i in items[2:]], ["2022-11-08", "2022-02-09", None])   # 연도가 적힌 형식

    def test_publication_without_notice_uses_later_valid_date(self):
        item = {"period": "2021Q3", "site_date": "2021-10-11", "uploaded_date": "2021-11-18"}
        self.assertEqual(ir_pdf.publication(item, {}), ("2021-11-18", "site"))
        item = {"period": "2021Q3", "site_date": "2021-09-30", "uploaded_date": None}   # 분기 끝 이전: 버림
        self.assertEqual(ir_pdf.publication(item, {}), (None, None))
        notice = {"2021Q3": {"event_date": "2021-11-10", "rcept_no": "x"}}
        self.assertEqual(ir_pdf.publication(item, notice), ("2021-11-10", "dart_ir_notice"))

    def test_publication_falls_back_to_prelim_filing(self):
        item = {"period": "2022Q4", "site_date": None, "uploaded_date": None}
        self.assertEqual(ir_pdf.publication(item, {}, {"2022Q4": "2023-02-09"}), ("2023-02-09", "dart_prelim"))
        item = {"period": "2022Q4", "site_date": "2023-02-10", "uploaded_date": None}
        self.assertEqual(ir_pdf.publication(item, {}, {"2022Q4": "2023-02-09"}), ("2023-02-10", "site"))
        self.assertEqual(ir_pdf.publication({"period": "2022Q4"}, {}, {"2022Q4": "2022-12-01"}), (None, None))

    def test_periods_and_last_quarter(self):
        self.assertEqual(ir_pdf.periods("2025Q3", "2026Q1"), ["2025Q3", "2025Q4", "2026Q1"])
        self.assertEqual(ir_pdf.last_quarter(date(2026, 11, 30)), "2026Q3")
        self.assertEqual(ir_pdf.last_quarter(date(2027, 2, 1)), "2026Q4")


class CollectTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.items = [
            {"period": "2026Q1", "url": "https://x/qua/20260804/1Q26.pdf", "file_name": "1Q26.pdf",
             "site_date": None, "uploaded_date": "2026-08-04"},
            {"period": "2026Q2", "url": "https://x/qua/20260805/2Q26.pdf", "file_name": "2Q26.pdf",
             "site_date": "2026-08-06", "uploaded_date": "2026-08-05"},
        ]
        self.response = b"%PDF-1.7 fake"
        self.requests = []
        lister = mock.Mock(side_effect=lambda years: list(self.items))
        for p in [mock.patch.dict(ir_pdf.CORPS, {"00159023": ("SK텔레콤", lister)}),
                  mock.patch.object(ir_pdf, "_request", side_effect=self.fake_request)]:
            p.start()
            self.addCleanup(p.stop)
        notice = self.dir / "dart_ir_notice" / "00159023"
        notice.mkdir(parents=True)
        (notice / "20260430800591.json").write_text(json.dumps(
            {"rcept_no": "20260430800591", "event_date": "2026-05-07", "fiscal_period": "2026Q1"}), encoding="utf-8")

    def fake_request(self, url, data=None):
        self.requests.append(url)
        return self.response

    def meta(self, period):
        return json.loads((self.dir / "ir" / "00159023" / f"{period}.json").read_text(encoding="utf-8"))

    def test_saves_with_dates_and_reupload_flag(self):
        stats = ir_pdf.collect("00159023", "2026Q1", "2026Q3", self.dir)
        self.assertEqual(stats, {"saved": 2, "exists": 0, "changed": [], "redated": [], "missing": ["2026Q3"]})
        q1, q2 = self.meta("2026Q1"), self.meta("2026Q2")
        self.assertEqual((q1["published_date"], q1["date_source"], q1["reuploaded"]),
                         ("2026-05-07", "dart_ir_notice", True))
        self.assertEqual((q2["published_date"], q2["date_source"], q2["reuploaded"]), ("2026-08-06", "site", False))
        self.assertTrue((self.dir / "ir" / "00159023" / "2026Q1.pdf").exists())

    def test_skips_existing_and_reports_changed_url(self):
        ir_pdf.collect("00159023", "2026Q1", "2026Q2", self.dir)
        self.requests.clear()
        self.items[0]["url"] = "https://x/qua/20261201/1Q26.pdf"
        stats = ir_pdf.collect("00159023", "2026Q1", "2026Q2", self.dir)
        self.assertEqual(stats, {"saved": 0, "exists": 2, "changed": ["2026Q1"], "redated": [], "missing": []})
        self.assertEqual(self.requests, [])
        self.assertEqual(self.meta("2026Q1")["url"], "https://x/qua/20260804/1Q26.pdf")   # 덮어쓰지 않음

    def test_undated_meta_is_redated_without_download(self):
        self.items[1]["site_date"] = self.items[1]["uploaded_date"] = None
        ir_pdf.collect("00159023", "2026Q2", "2026Q2", self.dir)
        self.assertIsNone(self.meta("2026Q2")["published_date"])
        self.assertFalse(ir_pdf.dated(self.dir / "ir" / "00159023" / "2026Q2.pdf"))
        prelim = self.dir / "dart_prelim" / "00159023"
        prelim.mkdir(parents=True)
        for rcept_no in ("20260807800100", "20260806800200"):
            (prelim / f"{rcept_no}.json").write_text("{}", encoding="utf-8")
        self.requests.clear()
        stats = ir_pdf.collect("00159023", "2026Q2", "2026Q2", self.dir)
        self.assertEqual((stats["redated"], self.requests), (["2026Q2"], []))
        q2 = self.meta("2026Q2")
        self.assertEqual((q2["published_date"], q2["date_source"]), ("2026-08-06", "dart_prelim"))
        self.assertTrue(ir_pdf.dated(self.dir / "ir" / "00159023" / "2026Q2.pdf"))

    def test_non_pdf_not_saved(self):
        self.response = b"<html>error</html>"
        with self.assertRaises(ValueError):
            ir_pdf.collect("00159023", "2026Q1", "2026Q1", self.dir)
        self.assertEqual(list((self.dir / "ir" / "00159023").glob("*")) if (self.dir / "ir").exists() else [], [])


if __name__ == "__main__":
    unittest.main()
