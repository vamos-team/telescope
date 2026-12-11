"""관리자 IR 링크 수집기와 사이트 수집기 우선순위 (가짜 응답, 네트워크 없음)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from collectors import ir_link, ir_pdf, sync

PDF = b"%PDF-1.7 fake"
CORP = "00126380"


def company(*links):
    return {"corp_code": CORP, "short_name": "삼성전자", "name": "삼성전자", "ir_links": list(links)}


def link(period="2025Q3", url="https://ir.example.com/2025Q3.pdf", day="2025-10-30"):
    return {"fiscal_period": period, "url": url, "published_date": day}


class LinkCollectTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.raw = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def meta(self, period="2025Q3", corp=CORP):
        return json.loads((self.raw / "ir" / corp / f"{period}.json").read_text(encoding="utf-8"))

    def test_saves_pdf_with_admin_date_in_site_meta_shape(self):
        stats = ir_link.collect(CORP, company(link()), self.raw, fetch=lambda url: PDF)
        self.assertEqual(stats["saved"], 1)
        self.assertEqual((self.raw / "ir" / CORP / "2025Q3.pdf").read_bytes(), PDF)
        meta = self.meta()
        self.assertEqual((meta["published_date"], meta["date_source"], meta["url"], meta["file_name"], meta["source"]),
                         ("2025-10-30", "admin_link", "https://ir.example.com/2025Q3.pdf", "2025Q3.pdf", "ir"))
        self.assertEqual(set(meta), {"corp_code", "corp_name", "short_name", "fiscal_period", "published_date", "date_source", "site_date",
                                     "uploaded_date", "reuploaded", "url", "file_name", "collected_date", "source"})

    def test_same_link_is_not_downloaded_again_but_new_date_is_written(self):
        ir_link.collect(CORP, company(link()), self.raw, fetch=lambda url: PDF)
        fetch = mock.Mock(return_value=PDF)
        stats = ir_link.collect(CORP, company(link(day="2025-10-31")), self.raw, fetch=fetch)
        fetch.assert_not_called()
        self.assertEqual((stats["exists"], stats["redated"]), (1, ["2025Q3"]))
        self.assertEqual(self.meta()["published_date"], "2025-10-31")

    def test_changed_url_downloads_again_and_overwrites(self):
        ir_link.collect(CORP, company(link()), self.raw, fetch=lambda url: PDF)
        stats = ir_link.collect(CORP, company(link(url="https://ir.example.com/v2.pdf")), self.raw,
                                fetch=lambda url: b"%PDF-1.7 v2")
        self.assertEqual(stats["saved"], 1)
        self.assertEqual((self.raw / "ir" / CORP / "2025Q3.pdf").read_bytes(), b"%PDF-1.7 v2")
        self.assertEqual(self.meta()["url"], "https://ir.example.com/v2.pdf")

    def test_non_pdf_and_download_errors_are_failed_and_not_saved(self):
        def fetch(url):
            if "html" in url:
                return b"<html>login</html>"
            raise OSError("404")
        stats = ir_link.collect(CORP, company(link(url="https://ir.example.com/html"),
                                              link("2025Q2", "https://ir.example.com/gone.pdf", "2025-07-30")),
                                self.raw, fetch=fetch)
        self.assertEqual([(f["fiscal_period"], f["reason"]) for f in stats["failed"]],
                         [("2025Q3", "not_pdf"), ("2025Q2", "download:OSError")])
        self.assertFalse((self.raw / "ir" / CORP).exists())

    def test_bad_link_fields_are_failed_without_download(self):
        fetch = mock.Mock(return_value=PDF)
        stats = ir_link.collect(CORP, company(link(period="2025-3"), link(url="ftp://x/a.pdf"), link(day="2025-13-01")),
                                self.raw, fetch=fetch)
        fetch.assert_not_called()
        self.assertEqual([f["reason"] for f in stats["failed"]], ["bad_period", "bad_url", "bad_date"])

    def test_non_dict_link_and_broken_meta_do_not_stop_the_company(self):
        ir_link.collect(CORP, company(link()), self.raw, fetch=lambda url: PDF)
        (self.raw / "ir" / CORP / "2025Q3.json").write_text("{broken", encoding="utf-8")
        stats = ir_link.collect(CORP, company("2025Q3", link()), self.raw, fetch=lambda url: b"%PDF-1.7 again")
        self.assertEqual(([f["reason"] for f in stats["failed"]], stats["saved"]), (["bad_link"], 1))
        self.assertEqual(self.meta()["url"], "https://ir.example.com/2025Q3.pdf")

    def test_stop_between_pdf_and_meta_downloads_the_new_url_again(self):
        ir_link.collect(CORP, company(link()), self.raw, fetch=lambda url: PDF)
        new = link(url="https://ir.example.com/v2.pdf")
        with mock.patch.object(ir_link, "write_json", side_effect=OSError("stopped")):
            with self.assertRaises(OSError):
                ir_link.collect(CORP, company(new), self.raw, fetch=lambda url: b"%PDF-1.7 v2")
        self.assertEqual(self.meta()["url"], "https://ir.example.com/2025Q3.pdf")
        fetch = mock.Mock(return_value=b"%PDF-1.7 v2")
        ir_link.collect(CORP, company(new), self.raw, fetch=fetch)
        fetch.assert_called_once()
        self.assertEqual(self.meta()["url"], "https://ir.example.com/v2.pdf")


class PriorityTest(unittest.TestCase):
    SKT = "00159023"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.raw = Path(self.tmp.name)
        for day in ("20250807", "20251106"):
            p = self.raw / "dart_prelim" / self.SKT / f"{day}000001.json"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("{}", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def run_ir(self, company):
        with mock.patch.object(sync.dart_prelim, "fiscal_period", side_effect=lambda s: "2025Q2" if s < "20251" else "2025Q3"), \
                mock.patch.object(sync.ir_notice, "collect"), \
                mock.patch.object(ir_link, "_request", return_value=PDF), \
                mock.patch.object(sync.ir_pdf, "collect", return_value={"saved": 1, "missing": []}) as site:
            out = sync._collect_ir(self.SKT, "20250101", "20251231", self.raw, company)
        return out, site

    def test_without_links_the_site_collector_runs_as_before(self):
        out, site = self.run_ir({"corp_code": self.SKT, "ir_links": []})
        site.assert_called_once_with(self.SKT, "2025Q2", "2025Q3", self.raw, skip=set())
        self.assertNotIn("links", out)

    def test_linked_period_is_not_asked_from_the_site(self):
        out, site = self.run_ir({"corp_code": self.SKT, "name": "SK텔레콤",
                                 "ir_links": [link("2025Q3", "https://ir.example.com/3Q25.pdf", "2025-11-06")]})
        site.assert_called_once_with(self.SKT, "2025Q2", "2025Q2", self.raw, skip={"2025Q3"})
        self.assertEqual((out["links"]["saved"], out["saved"]), (1, 2))

    def test_site_collector_keeps_an_admin_link_file(self):
        ir_link.collect(self.SKT, {"name": "SK텔레콤", "ir_links": [link("2025Q3", "https://ir.example.com/3Q25.pdf")]},
                        self.raw, fetch=lambda u: PDF)
        item = {"period": "2025Q3", "url": "https://www.sktelecom.com/3Q25.pdf", "file_name": "3Q25.pdf"}
        with mock.patch.dict(ir_pdf.CORPS, {self.SKT: ("SK텔레콤", lambda years: [item])}), \
                mock.patch.object(ir_pdf, "load_dates", return_value={}), \
                mock.patch.object(ir_pdf, "first_dates", return_value={}), \
                mock.patch.object(ir_pdf, "_request") as request:
            stats = ir_pdf.collect(self.SKT, "2025Q3", "2025Q3", self.raw)
        request.assert_not_called()
        self.assertEqual((stats["exists"], stats["changed"]), (1, []))


class RetryTest(unittest.TestCase):
    def test_only_download_failures_wait_for_the_next_batch(self):
        with tempfile.TemporaryDirectory() as d:
            def fetch(url):
                if "html" in url:
                    return b"<html>"
                raise OSError("timeout")
            with mock.patch.object(ir_link, "_request", side_effect=fetch):
                out = sync._collect_ir(CORP, "20250101", "20251231", Path(d), company(
                    link("2025Q1", "https://ir.example.com/html"), link("2025Q2", "https://ir.example.com/down.pdf"),
                    link("2025-3"), {"url": "https://ir.example.com/x.pdf"}, "2025Q4"))
        self.assertEqual(out["missing"], ["2025Q1", "2025Q2"])
        self.assertEqual([f["reason"] for f in out["links"]["failed"]],
                         ["not_pdf", "download:OSError", "bad_period", "bad_period", "bad_link"])


class LoadTargetTest(unittest.TestCase):
    def test_company_with_ir_pdf_is_an_ir_target(self):
        from loaders import ir_documents
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "ir" / CORP).mkdir(parents=True)
            (Path(d) / "ir" / CORP / "2025Q3.pdf").write_bytes(PDF)
            self.assertEqual(ir_documents.ir_corps(d, ["00159023", "00243988", CORP]), ["00159023", CORP])

    def test_company_outside_the_four_gets_its_short_name_from_the_meta(self):
        from loaders import ir_documents
        meta = {"corp_code": CORP, "corp_name": "삼성전자", "short_name": "삼성전자", "fiscal_period": "2025Q3",
                "published_date": "2025-10-30", "date_source": "admin_link", "url": "https://ir.example.com/2025Q3.pdf"}
        enc = {"sha256": "x", "encoder": "e", "page_count": 1, "pages": [], "warnings": [], "blocks": [], "tables": []}
        with tempfile.TemporaryDirectory() as d:
            pdf = Path(d) / "2025Q3.pdf"
            pdf.write_bytes(PDF)
            with mock.patch.object(ir_documents, "encode_or_fallback", return_value=(enc, {})), \
                    mock.patch.object(ir_documents, "vision_tasks", return_value=[]):
                doc, _ = ir_documents._document(pdf, meta, Path(d) / "out.json")
        self.assertEqual(doc["card"]["company"], "삼성전자")
        chunk = {"page": 1, "section": "", "unit_id": "u1", "unit_title": "", "block_ids": [], "kind": "text", "text": "매출"}
        self.assertEqual(ir_documents._metadata({**doc, "doc_version": "v1"}, chunk)["company"], "삼성전자")


if __name__ == "__main__":
    unittest.main()
