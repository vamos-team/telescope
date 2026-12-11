import json
import tempfile
import threading
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import duckdb

from collectors import news_live, news_pages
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
LOOKUP = {"items": [{"title": "KT 옛 기사", "originallink": "https://www.etnews.com/2021", "pubDate": "Tue, 02 Mar 2021 17:00:00 +0900"}]}
PAGE = ("<html><head><meta property=\"og:image\" content=\"https://img/1.jpg\">"
        "<meta property=\"article:published_time\" content=\"2026-12-04T16:00:00+09:00\"></head>"
        "<body><article><p>KT가 상무보와 임원을 25% 줄였다.</p></article></body></html>").encode()
def seed(title: str, link: str, pub: str, source: str = "전자신문") -> dict:
    return {"item_code": "030200", "item_name": "KT", "source": source, "pub_date": pub, "title": f"{title} - {source}",
            "link": f"https://news.google.com/rss/articles/{link}"}


SEEDS = [seed("KT, 임원 25% 감축", "S1", "Fri, 04 Dec 2026 07:00:00 GMT", "조선일보"),
         seed("KT 옛 기사", "S2", "Tue, 02 Mar 2021 08:00:00 GMT"),
         seed("KT 옛 기사2", "S3", "Wed, 03 Mar 2021 08:00:00 GMT")]


def put_seed(root: Path, rows: list[dict], name: str = "legacy.jsonl") -> Path:
    (root / "news_seed").mkdir(exist_ok=True)
    path = root / "news_seed" / name
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return path


def raw_dir(root: Path) -> Path:
    put(root, "naver_news/00190321/a_q0_p01.json", NAVER,
        {"corp_code": "00190321", "query": "KT", "collected_at": "2026-12-04T08:00:00+00:00"})
    s2 = [i for i in N.seed_items(put_seed(root, SEEDS), "news_seed/legacy.jsonl") if i["google_link"].endswith("S2")][0]
    put(root, f"news_link/00190321/{N.link_key(s2)}.json", LOOKUP, {"corp_code": "00190321"})
    url = NAVER["items"][0]["originallink"]
    news_pages.fetch_page(url, root, allowed=lambda u: True, fetch=lambda u: (200, u, "text/html; charset=utf-8", PAGE))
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
            self.assertEqual((n["KT, 임원 25% 감축"], n["KT 옛 기사2"]), (2, 1))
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
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            put(root, "naver_news/00190321/a.json", naver, {"corp_code": "00190321", "query": "KT"})
            put_seed(root, [seed("KT 자정 기사", "M", "Thu, 03 Dec 2026 15:30:00 GMT", "조선일보")])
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


PICK = {"title": "SKT 유심 정보 유출", "originallink": "https://www.etnews.com/2025063001", "link": "https://n.news.naver.com/9",
        "description": "SKT 해킹", "pubDate": "Mon, 30 Jun 2025 23:30:00 +0900"}
LATE_PAGE = ("<html><head><meta property=\"article:published_time\" content=\"2025-07-01T09:00:00+09:00\"></head>"
             "<body><article><p>SKT 유심 정보가 유출됐다.</p></article></body></html>").encode()


def _down(url):
    raise OSError("down")


def _page_ok(url):
    return 200, url, "text/html; charset=utf-8", LATE_PAGE


class SelectedNewsTest(unittest.TestCase):
    def test_date_fixed_at_pick_survives_later_page(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            got = news_live.pin(PICK, "00159023", "SK텔레콤", raw_dir=root, page_fetch=_down, allowed=lambda u: True)
            self.assertEqual((got["page"], got["publishedDate"]), ("failed", "2025-06-30"))
            news_pages.fetch_page(PICK["originallink"], root, fetch=_page_ok, allowed=lambda u: True)
            before, _ = news.selected_articles(root, [got["articleId"]], date(2025, 6, 30))
            con = duckdb.connect()
            news.load_into(con, root)
            after = con.execute("SELECT CAST(published_date AS VARCHAR), body_text FROM news.article").fetchall()
            self.assertEqual(before[0]["published_date"], "2025-06-30")
            self.assertEqual(after, [("2025-06-30", "SKT 유심 정보가 유출됐다.")])
            self.assertEqual(before[0]["body_text"], after[0][1])

    def test_pick_with_page_uses_page_time_like_load(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            got = news_live.pin(PICK, "00159023", raw_dir=root, page_fetch=_page_ok, allowed=lambda u: True)
            self.assertEqual(got["publishedDate"], "2025-07-01")
            again = news_live.pin(PICK, "00159023", raw_dir=root, fetch_page=False)
            self.assertEqual(again["publishedDate"], "2025-07-01")
            con = duckdb.connect()
            news.load_into(con, root)
            self.assertEqual(con.execute("SELECT CAST(published_date AS VARCHAR) FROM news.article").fetchone(), ("2025-07-01",))

    def test_lookup_filters_by_as_of_and_rejects_unknown_ids(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            aid = news_live.pin(PICK, "00159023", raw_dir=root, fetch_page=False)["articleId"]
            found, missing = news.selected_articles(root, [aid, "0123456789abcdef", "../../etc/passwd"], date(2025, 6, 29))
            self.assertEqual((found, missing), ([], [aid, "0123456789abcdef", "../../etc/passwd"]))
            found, missing = news.selected_articles(root, [aid, aid], date(2025, 6, 30))
            self.assertEqual(missing, [])
            self.assertEqual(found, [{"article_id": aid, "title": "SKT 유심 정보 유출", "publisher": "전자신문",
                                      "published_date": "2025-06-30", "url": PICK["originallink"],
                                      "description": "SKT 해킹", "body_text": None, "image_url": None,
                                      "corp_codes": ["00159023"],
                                      "cite": f"[news:{aid}]", "requested_ids": [aid]}])


class SelectedNewsReviewTest(unittest.TestCase):
    """#761 리뷰 반영: 동시 고르기, 회사 일부 적재, 깨진 원본."""

    def test_first_pick_time_survives_overlapping_first_picks(self):
        # A가 고정 시각을 계산하는 동안 B가 들어와도, B는 A가 저장한 시각을 읽어 유지한다(잠금이 없으면 B의 7월 1일로 덮인다)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            entered, release = threading.Event(), threading.Event()
            real = news.item_published_at
            calls = []

            def slow_first(raw_dir, item):
                calls.append(1)
                if len(calls) == 1:
                    entered.set()
                    release.wait(5)
                    return real(raw_dir, item)                      # A: 페이지 없음 → 6월 30일
                return news.published_at(None, {}, N.parse_time("Tue, 01 Jul 2025 09:00:00 +0900"))  # B가 계산했다면 7월 1일

            out = {}
            with mock.patch.object(news, "item_published_at", side_effect=slow_first):
                a = threading.Thread(target=lambda: out.setdefault("a", news_live.pin(
                    PICK, "00159023", raw_dir=root, fetch_page=False)))
                a.start()
                self.assertTrue(entered.wait(5))
                b = threading.Thread(target=lambda: out.setdefault("b", news_live.pin(
                    PICK, "00159023", raw_dir=root, fetch_page=False)))
                b.start()
                release.set()
                a.join(5)
                b.join(5)
            self.assertEqual((out["a"]["publishedDate"], out["b"]["publishedDate"]), ("2025-06-30", "2025-06-30"))
            self.assertEqual(len(calls), 1)  # B는 저장된 고정 시각을 읽어 다시 계산하지 않았다
            found, _ = news.selected_articles(root, [out["a"]["articleId"]])
            self.assertEqual(found[0]["published_date"], "2025-06-30")

    def test_fixed_time_applies_when_loading_only_another_company(self):
        # SKT로 고른 기사를 KT 원본도 수집했을 때 KT만 적재해도 고를 때 고정한 날짜를 쓴다
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            news_live.pin(PICK, "00159023", raw_dir=root, page_fetch=_down, allowed=lambda u: True)  # 6월 30일 고정
            put(root, "naver_news/00190321/b_q0_p01.json", {"items": [PICK]},
                {"corp_code": "00190321", "query": "KT", "collected_at": "2025-07-02T00:00:00+00:00"})
            news_pages.fetch_page(PICK["originallink"], root, fetch=_page_ok, allowed=lambda u: True)  # 7월 1일 페이지
            con = duckdb.connect()
            news.load_into(con, root, corp_codes=["00190321"])
            self.assertEqual(con.execute("SELECT CAST(published_date AS VARCHAR) FROM news.article").fetchall(), [("2025-06-30",)])
            self.assertEqual(con.execute("SELECT corp_code FROM news.article_corp").fetchall(), [("00190321",)])  # 회사 연결은 필터 그대로

    def test_broken_selected_raw_only_marks_that_id_missing(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            aid = news_live.pin(PICK, "00159023", raw_dir=root, fetch_page=False)["articleId"]
            broken = "ffffffffffffffff"
            (root / "news_selected" / f"{broken}.json").write_text("[]", encoding="utf-8")  # JSON은 맞지만 모양이 틀림
            found, missing = news.selected_articles(root, [broken, aid])
            self.assertEqual([a["article_id"] for a in found], [aid])
            self.assertEqual(missing, [broken])


class SelectedArticlesTest(unittest.TestCase):
    """고른 기사 읽기(#758): 적재 전 원본으로 판과 같은 칸·같은 발행일을 만든다."""

    ITEM = {"title": "SKT 유심 <b>해킹</b> 여파", "originallink": "https://www.etnews.com/2025/04/22/1",
            "link": "https://n.news.naver.com/9", "description": "SK텔레콤 유심 정보가 유출됐다",
            "pubDate": "Tue, 22 Apr 2025 23:30:00 +0900"}

    def pin(self, root: Path, item: dict, page: bytes | None) -> str:
        fetch = (lambda u: (200, u, "text/html; charset=utf-8", page)) if page else (lambda u: (404, u, "text/html", b""))
        return news_live.pin(item, "00159023", "유심 해킹", raw_dir=root, page_fetch=fetch, allowed=lambda u: True)["articleId"]

    def test_same_fields_and_date_as_the_loaded_article(self):
        page = PAGE.replace(b"2026-12-04T16:00:00+09:00", b"2025-04-21T15:00:00+00:00")  # KST 4월 22일 0시
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            aid = self.pin(root, {**self.ITEM, "pubDate": "Wed, 23 Apr 2025 10:00:00 +0900"}, page)  # 네이버 시각은 다음 날

            got, missing = news.selected_articles(root, [aid])
            loaded = {a["article_id"]: a for a in news.articles(root)[0]}[aid]

            self.assertEqual(missing, [])
            a = got[0]
            self.assertEqual(a["published_date"], loaded["published_date"].isoformat())  # 적재와 같은 발행일(원문 페이지 시각)
            self.assertEqual(a["published_date"], "2025-04-22")
            self.assertEqual((a["title"], a["publisher"], a["url"]), (loaded["title"], loaded["publisher"], loaded["url"]))
            self.assertEqual(a["body_text"], loaded["body_text"])
            self.assertEqual(a["description"], loaded["description"])
            self.assertEqual(a["image_url"], loaded["image_url"])  # 적재 전후 같은 썸네일(원문 페이지 og:image, #777)
            self.assertEqual(a["image_url"], "https://img/1.jpg")
            self.assertEqual((a["cite"], a["corp_codes"], a["requested_ids"]), (f"[news:{aid}]", ["00159023"], [aid]))

    def test_without_a_saved_page_uses_the_naver_pub_date_like_the_loader(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            aid = self.pin(root, self.ITEM, None)
            got, _ = news.selected_articles(root, [aid])
            loaded = {a["article_id"]: a for a in news.articles(root)[0]}[aid]
            self.assertEqual(got[0]["published_date"], "2025-04-22")
            self.assertEqual(got[0]["published_date"], loaded["published_date"].isoformat())
            self.assertIsNone(got[0]["body_text"])
            self.assertIsNone(got[0]["image_url"])  # 원문 페이지를 못 받으면 썸네일도 없다(적재 때 받으면 생긴다)

    def test_as_of_unknown_and_bad_ids_are_missing(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            aid = self.pin(root, self.ITEM, None)
            got, missing = news.selected_articles(root, [aid, "ffffffffffffffff", "../../etc/passwd", aid],  # 공백 ID는 job-shell 요청 검증이 막는다
                                                  as_of=date(2025, 4, 21))
            self.assertEqual(got, [])
            self.assertEqual(missing, [aid, "ffffffffffffffff", "../../etc/passwd"])  # 기준 시점 뒤·고른 적 없음·모양 틀림
            got, missing = news.selected_articles(root, [aid], as_of=date(2025, 4, 22))  # 기준 시점 당일은 들어간다
            self.assertEqual([a["article_id"] for a in got], [aid])


class MarketLoadTest(unittest.TestCase):
    def test_target_companies_from_the_request_are_kept_in_order(self):
        """적재 요청의 회사 목록(#902)을 판의 대상 회사 표로 남긴다(#904). 목록 순서·비상장(종목코드 없음)·검색어 그대로."""
        companies = [{"corp_code": "00243988", "short_name": "SKB", "name": "SK브로드밴드", "stock_code": None,
                      "news_queries": ["SK브로드밴드"]},
                     {"corp_code": "00159023", "short_name": "SKT", "name": "SK텔레콤", "stock_code": "017670",
                      "news_queries": []}]
        with tempfile.TemporaryDirectory() as d:
            con = duckdb.connect()
            stats = market.load_into(con, Path(d), ["00159023", "00243988"], companies)
            rows = con.execute("SELECT corp_code, short_name, name, stock_code, news_queries, position"
                               " FROM market.target_company ORDER BY position").fetchall()
        self.assertEqual(stats["targets"], 2)
        self.assertEqual(rows, [("00243988", "SKB", "SK브로드밴드", None, ["SK브로드밴드"], 0),
                                ("00159023", "SKT", "SK텔레콤", "017670", [], 1)])

    def test_without_request_companies_the_collect_settings_fill_the_table(self):
        """요청에 회사 목록이 없으면(예전 backend) 수집 설정의 회사 중 이번 대상만 남긴다."""
        with tempfile.TemporaryDirectory() as d:
            con = duckdb.connect()
            market.load_into(con, Path(d), ["00190321", "00159023"])
            rows = con.execute("SELECT corp_code, short_name, name, stock_code FROM market.target_company"
                               " ORDER BY position").fetchall()
        self.assertEqual(rows, [("00159023", "SKT", "SK텔레콤", "017670"), ("00190321", "KT", "KT", "030200")])

    def test_duplicate_company_in_the_request_keeps_the_first_and_does_not_fail(self):
        """같은 고유번호가 두 번 와도 첫 항목만 남기고 시세 단계를 끝낸다(PK 위반으로 시세·기업개황까지 잃지 않게)."""
        first = {"corp_code": "00159023", "short_name": "SKT", "name": "SK텔레콤", "stock_code": "017670",
                 "news_queries": ["SK텔레콤"]}
        with tempfile.TemporaryDirectory() as d:
            con = duckdb.connect()
            stats = market.load_into(con, Path(d), ["00159023"], [first, {**first, "name": "중복"}])
            rows = con.execute("SELECT corp_code, name FROM market.target_company").fetchall()
        self.assertEqual(stats["targets"], 1)
        self.assertEqual(rows, [("00159023", "SK텔레콤")])

    def test_reload_replaces_the_target_table(self):
        with tempfile.TemporaryDirectory() as d:
            con = duckdb.connect()
            market.load_into(con, Path(d), ["00159023"])
            market.load_into(con, Path(d), ["00190321"])
            self.assertEqual(con.execute("SELECT corp_code FROM market.target_company").fetchall(), [("00190321",)])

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
            # 대상 회사 표(#904): 회사 목록을 주지 않으면 수집 설정(news_sources.json)의 4곳
            self.assertEqual(stats, {"companies": 1, "symbols": 3, "price_rows": 4, "targets": 4,
                                     "bad_files": ["stock_price/KT/a.txt"]})
            self.assertEqual(rows[0], ("017670", date(2026, 11, 20), 69200.0, 35.15, "stock_price/017670/b.txt"))
            self.assertEqual(con.execute("SELECT close, extra_json FROM market.price_daily WHERE symbol='KT'").fetchone(),
                             (None, '{"close": ""}'))
            self.assertEqual(con.execute("SELECT induty_code, source_file FROM market.company").fetchone(),
                             ("612", "dart_company/00159023/b.json"))


if __name__ == "__main__":
    unittest.main()
