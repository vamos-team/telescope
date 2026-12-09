import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

from collectors import dart_company, naver_news, news_live, news_pages, stock_price

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
CREDS = ("id", "key")


def naver_page(n, start=1, total=150):
    items = [{"title": f"SK텔레콤 기사 {start + i}", "originallink": f"https://www.etnews.com/{start + i}",
              "link": f"https://n.news.naver.com/{start + i}", "description": "요약",
              "pubDate": "Fri, 04 Dec 2026 16:20:14 +0900"} for i in range(n)]
    return json.dumps({"total": total, "start": start, "display": len(items), "items": items}, ensure_ascii=False).encode()


def seed(n):
    return "".join(json.dumps({"item_code": "030200", "item_name": "KT", "source": "조선일보",
                               "pub_date": "Fri, 04 Dec 2026 07:00:00 GMT", "title": f"KT 기사 {k} - 조선일보",
                               "link": f"https://news.google.com/rss/articles/A{k}"}, ensure_ascii=False) + "\n" for k in range(n))


class NaverTest(unittest.TestCase):
    def test_pages_until_short_page_and_keeps_raw(self):
        calls = []

        def fetch(url, creds):
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            start = int(q["start"][0])
            calls.append(start)
            return naver_page(100 if start == 1 else 50, start)
        with tempfile.TemporaryDirectory() as d:
            stats = naver_news.collect_corp("00159023", Path(d), creds=CREDS, fetch=fetch, now=NOW, sleep=0)
            files = sorted(Path(d, "naver_news", "00159023").glob("*_p*.json"))
            self.assertEqual(stats, {"pages": 2, "items": 150})
            self.assertEqual(calls, [1, 101])
            self.assertEqual(Path(files[0]).read_bytes(), naver_page(100, 1))
            meta = json.loads(files[1].read_text())
            self.assertEqual((meta["query"], meta["start"], meta["sort"]), ("SK텔레콤", 1, "date"))

    def test_stops_at_known_items(self):
        with tempfile.TemporaryDirectory() as d:
            naver_news.collect_corp("00159023", Path(d), creds=CREDS, fetch=lambda u, c: naver_page(3, total=3),
                                    now=NOW, sleep=0)
            stats = naver_news.collect_corp("00159023", Path(d), creds=CREDS,
                                            fetch=lambda u, c: naver_page(3, total=3),
                                            now=datetime(2026, 12, 5, tzinfo=timezone.utc), sleep=0)
            self.assertEqual(stats, {"pages": 0, "items": 0})
            self.assertEqual(len(list(Path(d, "naver_news", "00159023").glob("*.meta.json"))), 1)

    def test_interrupted_run_resumes_past_known_pages(self):
        def broken(url, creds):
            start = int(urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["start"][0])
            if start > 1:
                raise OSError("끊김")
            return naver_page(100, start, total=300)

        def whole(url, creds):
            start = int(urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["start"][0])
            return naver_page(100, start, total=300)
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(naver_news.parse, "corp_queries", return_value=["SK텔레콤"]):
            with self.assertRaises(OSError):
                naver_news.collect_corp("00159023", Path(d), creds=CREDS, fetch=broken, now=NOW, sleep=0)
            later = datetime(2026, 12, 5, tzinfo=timezone.utc)
            self.assertEqual(naver_news.collect_corp("00159023", Path(d), creds=CREDS, fetch=whole, now=later, sleep=0),
                             {"pages": 2, "items": 200})
            self.assertEqual(naver_news.collect_corp("00159023", Path(d), creds=CREDS, fetch=whole,
                                                     now=datetime(2026, 12, 6, tzinfo=timezone.utc), sleep=0),
                             {"pages": 0, "items": 0})

    def test_credentials_from_hub_names_in_env(self):
        with mock.patch.dict("os.environ", {"NAVER_API_KEY_ID": "a", "NAVER_API_KEY": "b"}):
            self.assertEqual(naver_news.credentials(), ("a", "b"))

    def test_no_credentials_skips(self):
        with mock.patch.object(naver_news, "credentials", return_value=None):
            self.assertEqual(naver_news.collect_corp("00159023", Path("/nonexistent")), {"skipped": "no_credentials"})


class PageTest(unittest.TestCase):
    def test_robots_disallow_is_recorded_once(self):
        with tempfile.TemporaryDirectory() as d:
            got = news_pages.fetch_page("https://www.etnews.com/1", Path(d), fetch=None, allowed=lambda u: False, now=NOW)
            again = news_pages.fetch_page("https://www.etnews.com/1", Path(d), fetch=None, allowed=lambda u: False)
            self.assertEqual((got, again), ("disallowed", "exists"))

    def test_http_error_retried_up_to_limit(self):
        def fail(url):
            raise urllib.error.HTTPError(url, 503, "x", {}, None)
        with tempfile.TemporaryDirectory() as d:
            got = [news_pages.fetch_page("https://www.etnews.com/1", Path(d), fetch=fail, allowed=lambda u: True)
                   for _ in range(4)]
            self.assertEqual(got, ["failed", "failed", "failed", "exists"])

    def test_robots_unavailable_is_retried(self):
        with tempfile.TemporaryDirectory() as d:
            got = news_pages.fetch_page("https://www.etnews.com/1", Path(d), fetch=None, allowed=lambda u: None)
            meta = json.loads(news_pages.meta_path(Path(d), "https://www.etnews.com/1").read_text())
            self.assertEqual((got, meta["error"], meta.get("robots")), ("failed", "robots_unavailable", None))

    def test_robots_server_error_is_not_cached(self):
        def fail(url, **kw):
            raise urllib.error.HTTPError(url, 503, "x", {}, None)
        news_pages._ROBOTS.clear()
        with mock.patch.object(news_pages, "_fetch", fail):
            self.assertIsNone(news_pages._allowed("https://www.etnews.com/1"))
        self.assertNotIn("https://www.etnews.com", news_pages._ROBOTS)

    def test_bad_url_error_counts_as_attempt(self):
        def fail(url):
            raise UnicodeEncodeError("ascii", "가", 0, 1, "x")
        with tempfile.TemporaryDirectory() as d:
            got = news_pages.fetch_page("https://www.etnews.com/가", Path(d), fetch=fail, allowed=lambda u: True)
            self.assertEqual(got, "failed")

    def test_request_url_is_percent_encoded(self):
        self.assertEqual(news_pages._request_url("https://www.etnews.com/가 나?q=다"),
                         "https://www.etnews.com/%EA%B0%80%20%EB%82%98?q=%EB%8B%A4")

    def test_unreadable_raw_is_skipped(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d, "naver_news/00190321/a_q0_p01.json")
            f.parent.mkdir(parents=True)
            f.write_bytes(b"{broken")
            f.with_suffix(".meta.json").write_text(json.dumps({"corp_code": "00190321", "file": "naver_news/00190321/a_q0_p01.json"}))
            bad = []
            self.assertEqual(news_pages.raw_items(Path(d), bad=bad), [])
            self.assertEqual(len(bad), 1)

    def test_google_period_raw_is_not_read(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d, "google_news/00190321/daily/x/a.xml")
            f.parent.mkdir(parents=True)
            f.write_bytes(b"<rss><channel><item><title>KT - x</title></item></channel></rss>")
            f.with_suffix(".meta.json").write_text(json.dumps({"corp_code": "00190321", "file": "google_news/00190321/daily/x/a.xml"}))
            bad = []
            self.assertEqual(news_pages.raw_items(Path(d), bad=bad), [])
            self.assertEqual(bad, [])

    def test_redirect_target_is_checked(self):
        with mock.patch.object(news_pages, "_allowed", return_value=True):
            self.assertTrue(news_pages._fetchable("https://www.etnews.com/2", True))
            self.assertFalse(news_pages._fetchable("http://169.254.169.254/latest", True))
            self.assertFalse(news_pages._fetchable("file:///etc/passwd", False))
            with self.assertRaises(news_pages.RedirectBlocked):
                news_pages._Redirects(True).redirect_request(None, None, 302, "", {}, "https://example.com/x")
        with mock.patch.object(news_pages, "_allowed", return_value=False):
            self.assertFalse(news_pages._fetchable("https://www.etnews.com/2", True))
            self.assertTrue(news_pages._fetchable("https://www.etnews.com/robots.txt", False))

    def _seed_raw(self, d):
        f = Path(d, "news_seed/a.jsonl")
        f.parent.mkdir(parents=True)
        f.write_text(seed(2), encoding="utf-8")

    def test_lookup_failure_is_counted_and_rest_continue(self):
        def fail(url, creds):
            raise urllib.error.URLError("down")
        with tempfile.TemporaryDirectory() as d:
            self._seed_raw(d)
            stats = news_pages.resolve_links("00190321", Path(d), creds=CREDS, fetch=fail, sleep=0)
            self.assertEqual((stats["failed"], stats["saved"]), (2, 0))

    def test_broken_lookup_file_means_no_url(self):
        with tempfile.TemporaryDirectory() as d:
            self._seed_raw(d)
            item = news_pages.raw_items(Path(d))[0]
            path = Path(d, "news_link", "00190321", f"{news_pages.parse.link_key(item)}.json")
            path.parent.mkdir(parents=True)
            path.write_bytes(b"{broken")
            self.assertEqual(news_pages.resolved_url(item, Path(d)), "")

    def test_saved_page_has_meta(self):
        with tempfile.TemporaryDirectory() as d:
            got = news_pages.fetch_page("https://www.etnews.com/1", Path(d), allowed=lambda u: True,
                                        fetch=lambda u: (200, u, "text/html; charset=utf-8", b"<html></html>"))
            meta = json.loads(news_pages.meta_path(Path(d), "https://www.etnews.com/1").read_text())
            self.assertEqual((got, meta["status"], meta["content_type"]), ("saved", 200, "text/html; charset=utf-8"))
            self.assertEqual(news_pages.read_page(Path(d), "https://www.etnews.com/1"), b"<html></html>")


class LiveTest(unittest.TestCase):
    def test_search_returns_cards_for_listed_publishers_only(self):
        data = json.loads(naver_page(2))
        data["items"][1]["originallink"] = "https://www.sktnewsroom.com/1"
        raw = json.dumps(data).encode()
        cards = news_live.search("SK텔레콤", "00159023", creds=CREDS, fetch=lambda u, c: raw)
        self.assertEqual(len(cards), 1)
        self.assertEqual((cards[0]["kind"], cards[0]["publisher"], cards[0]["company"]), ("news", "전자신문", "SKT"))

    def test_pin_from_search_card_saves_raw_item(self):
        raw = naver_page(1)
        card = news_live.search("SK텔레콤", "00159023", creds=CREDS, fetch=lambda u, c: raw)[0]
        item = json.loads(raw)["items"][0]
        with tempfile.TemporaryDirectory() as d:
            got = news_live.pin(card, "00159023", "SK텔레콤", raw_dir=Path(d), fetch_page=False, now=NOW)
            rec = json.loads(Path(d, got["selectedFile"]).read_text())
            self.assertEqual(rec["item"], item)
            self.assertEqual(f"news:{got['articleId']}", card["id"])

    def test_pin_needs_listed_publisher_url(self):
        with tempfile.TemporaryDirectory() as d:
            for url in ("http://169.254.169.254/latest", "https://www.sktnewsroom.com/1", "file:///etc/passwd"):
                with self.assertRaises(ValueError):
                    news_live.pin({"originallink": url}, "00159023", raw_dir=Path(d), fetch_page=False)
            self.assertFalse(Path(d, "news_selected").exists())

    def test_pin_needs_registered_company(self):
        with tempfile.TemporaryDirectory() as d, self.assertRaises(ValueError):
            news_live.pin({"originallink": "https://www.etnews.com/1"}, None, raw_dir=Path(d), fetch_page=False)


class PriceTest(unittest.TestCase):
    def test_snapshot_kept_per_change(self):
        body = [b"[['\xeb\x82\xa0\xec\xa7\x9c'], [\"20261120\"]]"]
        with tempfile.TemporaryDirectory() as d:
            a = stock_price.fetch_symbol("017670", raw_dir=Path(d), fetch=lambda u: body[0], now=NOW)
            b = stock_price.fetch_symbol("017670", raw_dir=Path(d), fetch=lambda u: body[0], now=NOW)
            body[0] = body[0].replace(b"]]", b"], [\"20261123\"]]")
            c = stock_price.fetch_symbol("017670", raw_dir=Path(d), fetch=lambda u: body[0],
                                         now=datetime(2026, 12, 5, tzinfo=timezone.utc))
            self.assertEqual((a, b, c), ("saved", "unchanged", "saved"))
            self.assertEqual(len(list(Path(d, "stock_price", "017670").glob("*.txt"))), 2)

    def test_return_to_earlier_response_is_saved(self):
        a = b"[['\xeb\x82\xa0\xec\xa7\x9c'], [\"20261120\"]]"
        b = a.replace(b"]]", b"], [\"20261123\"]]")
        with tempfile.TemporaryDirectory() as d:
            got = [stock_price.fetch_symbol("017670", raw_dir=Path(d), fetch=lambda u, body=body: body,
                                            now=datetime(2026, 12, n, tzinfo=timezone.utc))
                   for n, body in ((1, a), (2, b), (3, a))]
            self.assertEqual(got, ["saved", "saved", "saved"])

    def test_unparseable_snapshot_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            for body in (b"[]", b"<html>", b"[['\xeb\x82\xa0\xec\xa7\x9c']]"):
                with self.assertRaises(stock_price.PriceCollectError):
                    stock_price.fetch_symbol("017670", raw_dir=Path(d), fetch=lambda u: body, now=NOW)
            self.assertFalse(Path(d, "stock_price").exists())

    def test_symbols_from_config(self):
        self.assertEqual(stock_price.symbols_for(["00159023", "00243988"]), ["017670"])


class CompanyTest(unittest.TestCase):
    def test_snapshot_per_change_with_meta(self):
        bodies = [b'{"status": "000", "corp_code": "00159023", "ceo_nm": "A"}']

        def get(path, params, key):
            return bodies[0]
        with tempfile.TemporaryDirectory() as d:
            day = lambda n: datetime(2026, 1, 1, tzinfo=timezone.utc) + __import__("datetime").timedelta(days=n)
            got = [dart_company.fetch("00159023", Path(d), "SECRETKEY", get, now=day(0)),
                   dart_company.fetch("00159023", Path(d), "SECRETKEY", get, now=day(1)),
                   dart_company.fetch("00159023", Path(d), "SECRETKEY", get, now=day(40))]
            bodies[0] = bodies[0].replace(b'"A"', b'"B"')
            got.append(dart_company.fetch("00159023", Path(d), "SECRETKEY", get, now=day(80)))
            self.assertEqual(got, ["saved", "exists", "unchanged", "saved"])
            metas = sorted(Path(d, "dart_company", "00159023").glob("*.meta.json"))
            self.assertEqual(len(metas), 2)
            self.assertNotIn("SECRETKEY", metas[0].read_text())



class WriteTest(unittest.TestCase):
    """같은 파일을 동시에 저장해도 모두 성공하는지(#709). 기사 고르기는 사용자 요청이라 겹칠 수 있다."""

    def test_concurrent_writes_to_the_same_file_all_succeed(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, "news_selected", "abc.json")
            start, errors = threading.Barrier(8), []

            def save(n):
                start.wait()
                try:
                    for _ in range(20):
                        news_pages._write(path, f"{n}".encode() * 1000)
                except Exception as e:  # noqa: BLE001 - 어떤 실패든 시험 실패로 본다
                    errors.append(e)
            threads = [threading.Thread(target=save, args=(n,)) for n in range(8)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

            self.assertEqual(errors, [])
            body = path.read_bytes()
            self.assertIn(body, [f"{n}".encode() * 1000 for n in range(8)])  # 그중 하나의 내용이 통째로 남는다
            self.assertEqual(list(path.parent.glob("*.part")), [])

    def test_partial_write_failure_removes_its_temp_file_and_raises(self):
        real_write = Path.write_bytes
        error = OSError("disk full")

        def write_half_then_fail(self_path, data):
            real_write(self_path, data[: len(data) // 2])  # 임시 파일에 일부만 쓴 뒤 실패
            raise error
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, "news_selected", "abc.json")
            with mock.patch.object(Path, "write_bytes", write_half_then_fail):
                with self.assertRaises(OSError) as raised:
                    news_pages._write(path, b"0123456789")
            self.assertIs(raised.exception, error)
            self.assertEqual(list(path.parent.glob("*.part")), [])
            self.assertFalse(path.exists())

    def test_failed_write_removes_its_temp_file_and_raises(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, "news_selected", "abc.json")
            with mock.patch.object(Path, "replace", side_effect=OSError("disk")):
                with self.assertRaises(OSError):
                    news_pages._write(path, b"x")
            self.assertEqual(list(path.parent.glob("*.part")), [])
            self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
