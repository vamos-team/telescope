import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

import duckdb

from collectors import news_pages
from loaders import market, news
from parsers import news as N


def put(root: Path, rel: str, data, meta: dict | None = None):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode())
    if meta is not None:
        p.with_suffix(".meta.json").write_text(json.dumps({**meta, "file": rel}, ensure_ascii=False))


NAVER = {"items": [
    {"title": "KT, 임원 25% <b>감축</b>", "originallink": "https://www.chosun.com/economy/2026/12/04/A/",
     "link": "https://n.news.naver.com/1", "description": "KT가 임원을 줄였다", "pubDate": "Fri, 04 Dec 2026 16:20:14 +0900"},
    {"title": "KT 홍보 글", "originallink": "https://www.sktnewsroom.com/1", "link": "", "description": "",
     "pubDate": "Fri, 04 Dec 2026 10:00:00 +0900"}]}
GOOGLE = ("<?xml version=\"1.0\"?><rss><channel>"
          "<item><title>KT, 임원 25% 감축 - 조선일보</title><link>https://news.google.com/rss/articles/G1</link>"
          "<pubDate>Fri, 04 Dec 2026 07:00:00 GMT</pubDate><source url=\"https://www.chosun.com\">조선일보</source></item>"
          "<item><title>KT 옛 기사 - 전자신문</title><link>https://news.google.com/rss/articles/G2</link>"
          "<pubDate>Tue, 02 Mar 2021 08:00:00 GMT</pubDate><source url=\"https://www.etnews.com\">전자신문</source></item>"
          "<item><title>KT 옛 기사2 - 전자신문</title><link>https://news.google.com/rss/articles/G3</link>"
          "<pubDate>Wed, 03 Mar 2021 08:00:00 GMT</pubDate><source url=\"https://www.etnews.com\">전자신문</source></item>"
          "</channel></rss>").encode()
LOOKUP = {"items": [{"title": "KT 옛 기사", "originallink": "https://www.etnews.com/2021", "pubDate": "Tue, 02 Mar 2021 17:00:00 +0900"}]}
PAGE = ("<html><head><meta property=\"og:image\" content=\"https://img/1.jpg\">"
        "<meta property=\"article:published_time\" content=\"2026-12-04T16:00:00+09:00\"></head>"
        "<body><article><p>KT가 상무보와 임원을 25% 줄였다.</p></article></body></html>").encode()
SEED = {"item_code": "030200", "item_name": "KT", "source": "전자신문", "pub_date": "Wed, 03 Mar 2021 08:00:00 GMT",
        "title": "KT 옛 기사2 - 전자신문", "link": "https://news.google.com/rss/articles/S3"}


def raw_dir(root: Path) -> Path:
    put(root, "naver_news/00190321/a_q0_p01.json", NAVER,
        {"corp_code": "00190321", "query": "KT", "collected_at": "2026-12-04T08:00:00+00:00"})
    put(root, "google_news/00190321/daily/x/20261201_20261204.xml", GOOGLE,
        {"corp_code": "00190321", "query": "KT", "collected_at": "2026-12-04T08:00:00+00:00"})
    g2 = [i for i in N.google_items(GOOGLE, {"corp_code": "00190321"}) if i["google_link"].endswith("G2")][0]
    put(root, f"news_link/00190321/{N.link_key(g2)}.json", LOOKUP, {"corp_code": "00190321"})
    url = NAVER["items"][0]["originallink"]
    news_pages.fetch_page(url, root, allowed=lambda u: True, fetch=lambda u: (200, u, "text/html; charset=utf-8", PAGE))
    (root / "news_seed").mkdir()
    (root / "news_seed" / "legacy.jsonl").write_text(json.dumps(SEED, ensure_ascii=False) + "\n", encoding="utf-8")
    return root


class NewsLoadTest(unittest.TestCase):
    def test_merges_sources_into_articles(self):
        with tempfile.TemporaryDirectory() as d:
            root = raw_dir(Path(d))
            con = duckdb.connect()
            stats = news.load_into(con, root)
            rows = {r[0]: r for r in con.execute(
                "SELECT title, url, publisher, body_text, image_url, page_status, google_link, CAST(published_date AS VARCHAR)"
                " FROM news.article").fetchall()}
            self.assertEqual(stats["outside_publishers"], 1)
            self.assertEqual(stats["articles"], 3)
            top = rows["KT, 임원 25% 감축"]
            self.assertEqual(top[1:6], ("https://www.chosun.com/economy/2026/12/04/A/", "조선일보",
                                        "KT가 상무보와 임원을 25% 줄였다.", "https://img/1.jpg", "saved"))
            self.assertEqual(rows["KT 옛 기사"][1], "https://www.etnews.com/2021")
            self.assertIsNone(rows["KT 옛 기사2"][1])
            self.assertEqual(rows["KT 옛 기사2"][7], "2021-03-03")
            n = dict(con.execute("SELECT a.title, count(*) FROM news.article_source s JOIN news.article a USING (article_id)"
                                 " GROUP BY 1").fetchall())
            self.assertEqual((n["KT, 임원 25% 감축"], n["KT 옛 기사2"]), (2, 2))
            self.assertEqual(con.execute("SELECT DISTINCT corp_code FROM news.article_corp").fetchall(), [("00190321",)])

    def test_bad_saved_page_only_marks_that_article(self):
        with tempfile.TemporaryDirectory() as d:
            root = raw_dir(Path(d))
            url = NAVER["items"][0]["originallink"]
            news_pages.page_path(root, url).write_bytes(__import__("gzip").compress(b"   "))
            con = duckdb.connect()
            stats = news.load_into(con, root)
            self.assertEqual(stats["articles"], 3)
            self.assertEqual(con.execute("SELECT page_status, page_file IS NOT NULL FROM news.article WHERE url = ?",
                                         [url]).fetchone(), ("saved", True))
            news_pages.page_path(root, url).write_bytes(b"not gzip")
            con = duckdb.connect()
            stats = news.load_into(con, root)
            self.assertEqual((stats["articles"], stats["unparsed_pages"]), (3, 1))

    def test_page_meta_columns_kept(self):
        with tempfile.TemporaryDirectory() as d:
            root = raw_dir(Path(d))
            con = duckdb.connect()
            news.load_into(con, root)
            got = con.execute("SELECT final_url, content_type, page_sha256 IS NOT NULL FROM news.article WHERE page_status='saved'").fetchone()
            self.assertEqual(got, (NAVER["items"][0]["originallink"], "text/html; charset=utf-8", True))

    def test_same_raw_item_twice_is_one_source_row(self):
        with tempfile.TemporaryDirectory() as d:
            root = raw_dir(Path(d))
            put(root, "naver_news/00190321/b_q0_p01.json", NAVER,
                {"corp_code": "00190321", "query": "KT", "collected_at": "2026-12-05T08:00:00+00:00"})
            con = duckdb.connect()
            news.load_into(con, root)
            rows = con.execute("SELECT raw_file FROM news.article_source WHERE source='naver'").fetchall()
            self.assertEqual(rows, [("naver_news/00190321/b_q0_p01.json",)])

    def test_unresolved_copy_across_midnight_merges_and_keeps_alias(self):
        naver = {"items": [{"title": "KT 자정 기사", "originallink": "https://www.chosun.com/x/1/", "link": "",
                            "description": "", "pubDate": "Thu, 03 Dec 2026 23:50:00 +0900"}]}
        google = ("<rss><channel><item><title>KT 자정 기사 - 조선일보</title><link>https://news.google.com/rss/articles/M</link>"
                  "<pubDate>Thu, 03 Dec 2026 15:30:00 GMT</pubDate><source url=\"https://www.chosun.com\">조선일보</source>"
                  "</item></channel></rss>").encode()
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            put(root, "naver_news/00190321/a.json", naver, {"corp_code": "00190321", "query": "KT"})
            put(root, "google_news/00190321/daily/x/a.xml", google, {"corp_code": "00190321", "query": "KT"})
            con = duckdb.connect()
            news.load_into(con, root)
            aid = N.url_key("https://www.chosun.com/x/1/")
            self.assertEqual(con.execute("SELECT article_id FROM news.article").fetchall(), [(aid,)])
            old = N.text_key("조선일보", N.title_key("KT 자정 기사"), "2026-12-04")
            self.assertEqual(con.execute("SELECT article_id FROM news.article_alias WHERE alias_id = ?", [old]).fetchone(), (aid,))

    def test_reload_replaces_rows(self):
        with tempfile.TemporaryDirectory() as d:
            root = raw_dir(Path(d))
            con = duckdb.connect()
            news.load_into(con, root)
            news.load_into(con, root)
            self.assertEqual(con.execute("SELECT count(*) FROM news.article").fetchone()[0], 3)


class MarketLoadTest(unittest.TestCase):
    def test_latest_snapshot_wins_and_columns_kept(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            put(root, "stock_price/017670/a.txt", "[['날짜','종가','외국인소진율'],[\"20261120\",69000,35.1]]".encode(),
                {"symbol": "017670", "collected_at": "2026-11-21T00:00:00+00:00"})
            put(root, "stock_price/017670/b.txt",
                "[['날짜','종가','외국인소진율'],[\"20261120\",69200,35.15],[\"20261123\",65500,35.11]]".encode(),
                {"symbol": "017670", "collected_at": "2026-11-24T00:00:00+00:00"})
            put(root, "stock_price/KOSPI/a.txt", "[['날짜','종가','외국인소진율'],[\"20261120\",4697.51,0.0]]".encode(),
                {"symbol": "KOSPI", "collected_at": "2026-11-24T00:00:00+00:00"})
            put(root, "dart_company/00159023/a.json", {"status": "000", "corp_code": "00159023", "stock_code": "017670",
                                                       "induty_code": "611"}, {"collected_at": "2026-01-01T00:00:00+00:00"})
            put(root, "dart_company/00159023/b.json", {"status": "000", "corp_code": "00159023", "stock_code": "017670",
                                                       "induty_code": "612"}, {"collected_at": "2026-02-01T00:00:00+00:00"})
            put(root, "stock_price/KT/a.txt", b"[]", {"symbol": "KT", "collected_at": "2026-11-24T00:00:00+00:00"})
            put(root, "stock_price/KT/b.txt", "[['날짜','종가'],[\"20261120\",'']]".encode(),
                {"symbol": "KT", "collected_at": "2026-11-25T00:00:00+00:00"})
            con = duckdb.connect()
            stats = market.load_into(con, root)
            rows = con.execute("SELECT symbol, trade_date, close, foreign_exhaustion_rate, source_file FROM market.price_daily"
                               " ORDER BY 1, 2").fetchall()
            self.assertEqual(stats, {"companies": 1, "symbols": 3, "price_rows": 4, "bad_files": ["stock_price/KT/a.txt"]})
            self.assertEqual(rows[0], ("017670", date(2026, 11, 20), 69200.0, 35.15, "stock_price/017670/b.txt"))
            self.assertEqual(con.execute("SELECT close, extra_json FROM market.price_daily WHERE symbol='KT'").fetchone(),
                             (None, '{"close": ""}'))
            self.assertEqual(con.execute("SELECT induty_code, source_file FROM market.company").fetchone(),
                             ("612", "dart_company/00159023/b.json"))


if __name__ == "__main__":
    unittest.main()
