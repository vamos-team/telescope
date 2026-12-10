import json
import unittest
from datetime import date, datetime, timedelta, timezone

from parsers import market as M
from parsers import news as N

KST = timezone(timedelta(hours=9))

NAVER = json.dumps({"items": [{
    "title": "<b>SK텔레콤</b>, AI &quot;에이전트&quot; 출시",
    "originallink": "https://www.etnews.com/20261204000309",
    "link": "https://n.news.naver.com/mnews/article/030/0001",
    "description": "SK텔레콤이 <b>AI</b> 에이전트를 내놨다.",
    "pubDate": "Fri, 04 Dec 2026 16:20:14 +0900"}]}, ensure_ascii=False).encode()

SEED = {"item_code": "030200", "item_name": "KT", "source": "조선비즈", "source_url": "https://biz.chosun.com",
        "pub_date": "Tue, 02 Mar 2021 08:00:00 GMT", "title": "KT, 임원 25% 감축 - 조선비즈",
        "link": "https://news.google.com/rss/articles/CBMiAAA?oc=5"}


def seed_item() -> dict:
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as d:
        path = Path(d, "s.jsonl")
        path.write_text(json.dumps(SEED, ensure_ascii=False) + "\n", encoding="utf-8")
        [item] = N.seed_items(path, "news_seed/s.jsonl")
    return item


PAGE = """<html><head><meta property="og:image" content="https://img.example/a.jpg">
<meta property="og:title" content="KT, 임원 25% 감축">
<meta property="article:published_time" content="2021-03-02T16:40:00+09:00">
<script>var x=1;</script></head><body><nav>메뉴</nav>
<article><p>KT가 임원을 25% 줄였다.</p><p>AX 조직은 키웠다.</p></article><footer>저작권</footer></body></html>""".encode()

SISE = """ [['날짜', '시가', '고가', '저가', '종가', '거래량', '외국인소진율', '새열'],
["20261120", 76300, 76300, 68800, 69200, 2184535, 35.15, 1],
["20261123", 0, 0, 0, 0, 0, 35.11, 2]] """.encode()


class PublisherTest(unittest.TestCase):
    def test_longest_domain_wins(self):
        self.assertEqual(N.publisher_for_url("https://biz.chosun.com/it/1")["name"], "조선비즈")
        self.assertEqual(N.publisher_for_url("https://it.chosun.com/news/1")["name"], "IT조선")
        self.assertEqual(N.publisher_for_url("https://www.chosun.com/economy/1")["name"], "조선일보")
        self.assertEqual(N.publisher_for_url("https://news.jtbc.joins.com/a")["name"], "JTBC")
        self.assertEqual(N.publisher_for_url("https://news.joins.com/a")["name"], "중앙일보")
        self.assertIsNone(N.publisher_for_url("https://www.sktnewsroom.com/a"))
        self.assertIsNone(N.publisher_for_url("https://sports.khan.co.kr/article/1"))

    def test_name_aliases(self):
        self.assertEqual(N.publisher_for_name("Chosunbiz")["name"], "조선비즈")
        self.assertIsNone(N.publisher_for_name("점프볼"))

    def test_excluded_host_is_not_matched_by_name(self):
        self.assertIsNone(N.item_publisher({"source_url": "https://sports.news1.kr", "source_name": "뉴스1"}))
        self.assertIsNone(N.item_publisher({"url": "https://sports.news1.kr/a", "source_name": "뉴스1"}))
        self.assertEqual(N.item_publisher({"source_url": "", "source_name": "뉴스1"})["name"], "뉴스1")


class NewsItemTest(unittest.TestCase):
    def test_naver_keeps_raw_and_clean(self):
        [i] = N.naver_items(NAVER, {"corp_code": "00159023", "query": "SK텔레콤", "file": "naver_news/x.json"})
        self.assertEqual(i["title"], 'SK텔레콤, AI "에이전트" 출시')
        self.assertIn("<b>", i["title_raw"])
        self.assertEqual(i["url"], "https://www.etnews.com/20261204000309")
        self.assertEqual(i["published_at"], datetime(2026, 12, 4, 16, 20, 14, tzinfo=KST))

    def test_seed_strips_publisher_suffix(self):
        i = seed_item()
        self.assertEqual(i["title"], "KT, 임원 25% 감축")
        self.assertEqual(i["url"], "")
        self.assertEqual(N.item_publisher(i)["name"], "조선비즈")

    def test_lookup_matches_title_publisher_and_date(self):
        g = seed_item()
        hit = {"title": "KT, 임원 25% <b>감축</b>", "originallink": "https://biz.chosun.com/it/2021/03/02/A/",
               "pubDate": "Tue, 02 Mar 2021 17:10:00 +0900"}
        other_pub = dict(hit, originallink="https://www.etnews.com/1")
        old = dict(hit, pubDate="Tue, 02 Mar 2020 17:10:00 +0900")
        raw = lambda *its: json.dumps({"items": list(its)}).encode()
        self.assertEqual(N.match_lookup(raw(other_pub, hit), g), hit["originallink"])
        self.assertEqual(N.match_lookup(raw(other_pub, old), g), "")

    def test_url_key_ignores_tracking(self):
        a = "https://www.edaily.co.kr/News/Read?newsId=1&mediaCodeNo=257&utm_source=naver&utm_medium=referral"
        self.assertEqual(N.url_key(a), N.url_key("http://edaily.co.kr/News/Read?newsId=1&mediaCodeNo=257"))
        self.assertNotEqual(N.url_key(a), N.url_key("https://edaily.co.kr/News/Read?newsId=2&mediaCodeNo=257"))

    def test_title_key_ignores_quote_shapes(self):
        self.assertEqual(N.title_key("KT '우리가족대표' 서비스"), N.title_key("KT ‘우리가족대표’ 서비스"))


class PageTest(unittest.TestCase):
    def test_page_fields(self):
        f = N.page_fields(PAGE)
        self.assertEqual(f["image_url"], "https://img.example/a.jpg")
        self.assertEqual(f["published_at"], datetime(2021, 3, 2, 16, 40, tzinfo=KST))
        self.assertEqual(f["body_text"], "KT가 임원을 25% 줄였다.\nAX 조직은 키웠다.")


    def test_empty_page_and_null_author_do_not_raise(self):
        self.assertEqual(N.page_fields(b"  \n"), {})
        raw = ('<html><head><script type="application/ld+json">{"datePublished": "2021-03-02T16:40:00+09:00",'
               ' "author": [{"name": null}], "image": {"url": null}}</script></head><body><p>x</p></body></html>').encode()
        self.assertEqual(N.page_fields(raw)["author"], "")

    def test_ld_image_becomes_one_url_string(self):
        # 메타 태그가 없으면 JSON-LD image를 쓰고, 어떤 모양이든 주소 글자 하나(없으면 빈 글자)로 정리한다(#777)
        cases = [('"https://img/a.jpg"', "https://img/a.jpg"), ('["https://img/a.jpg", "https://img/b.jpg"]', "https://img/a.jpg"),
                 ('{"url": "https://img/a.jpg"}', "https://img/a.jpg"), ('{"url": ["https://img/a.jpg"]}', "https://img/a.jpg"),
                 ('[{"url": "https://img/a.jpg"}]', "https://img/a.jpg"), ('{"url": 3}', ""), ("[]", ""), ("7", "")]
        for image, want in cases:
            raw = ('<html><head><script type="application/ld+json">{"datePublished": "2021-03-02T16:40:00+09:00",'
                   f' "image": {image}}}</script></head><body><p>x</p></body></html>').encode()
            self.assertEqual(N.page_fields(raw)["image_url"], want, image)

    def test_body_inside_form_or_marked_aside_is_kept(self):
        form = "<html><body><form><div><p>본문 첫 문단입니다.</p><p>둘째 문단.</p></div></form></body></html>".encode()
        aside = '<html><body><aside><div itemprop="articleBody">표시된 본문</div></aside><div>짧음</div></body></html>'.encode()
        self.assertIn("본문 첫 문단", N.page_fields(form)["body_text"])
        self.assertEqual(N.page_fields(aside)["body_text"], "표시된 본문")

    def test_page_time_needs_time_and_zone(self):
        for raw in ("2021-03-02", "2021.03.02 오후 3:10", "2021-03-02T16:40:00"):
            page = f'<html><head><meta property="article:published_time" content="{raw}"></head><body><p>x</p></body></html>'
            self.assertIsNone(N.page_fields(page.encode())["published_at"], raw)

    def test_page_time_tries_each_candidate(self):
        page = ('<html><head><meta property="article:published_time" content="2021-03-02">'
                '<script type="application/ld+json">{"@type": "NewsArticle", "datePublished": "2021-03-02T16:40:00+09:00"}'
                '</script></head><body><p>x</p></body></html>')
        self.assertEqual(N.page_fields(page.encode())["published_at"].hour, 16)

    def test_selected_card_keeps_time_and_summary(self):
        rec = {"corp_code": "00159023", "item": {"title": "t", "url": "https://www.etnews.com/1",
                                                 "publishedAt": "2026-12-04T16:20:14+09:00", "date": "2026-12-04",
                                                 "summary": "요약"}}
        it = N.selected_item(rec, "news_selected/x.json")
        self.assertEqual((it["published_at"].hour, it["description"]), (16, "요약"))

    def test_selected_date_only_has_no_time(self):
        rec = {"corp_code": "00159023", "item": {"title": "t", "url": "https://www.etnews.com/1", "date": "2026-12-04"}}
        self.assertIsNone(N.selected_item(rec, "news_selected/x.json")["published_at"])

    def test_bad_seed_line_is_skipped(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "s.jsonl")
            p.write_text('{"item_code": "030200", "title": "a", "pub_date": "Tue, 02 Mar 2021 08:00:00 GMT"}\n{broken\n',
                         encoding="utf-8")
            self.assertEqual(len(N.seed_items(p, "news_seed/s.jsonl")), 1)


    def test_seed_row_with_corp_code_is_kept_without_stock_code(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "s.jsonl")
            row = {**SEED, "item_code": "", "item_name": "SK브로드밴드", "corp_code": "00243988"}
            p.write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
            [item] = N.seed_items(p, "news_seed/s.jsonl")
        self.assertEqual((item["corp_code"], item["query"]), ("00243988", "SK브로드밴드"))


class MarketTest(unittest.TestCase):
    def test_sise_keeps_all_columns_and_rows(self):
        header, rows = M.sise_rows(SISE)
        self.assertEqual(header[-2], "외국인소진율")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["trade_date"], date(2026, 11, 20))
        self.assertEqual(rows[0]["foreign_exhaustion_rate"], 35.15)
        self.assertEqual(rows[0]["extra"], {"새열": 1})
        self.assertEqual(rows[1]["close"], 0)

    def test_company_keeps_raw(self):
        raw = json.dumps({"status": "000", "corp_code": "00159023", "corp_name": "SK텔레콤", "stock_code": "017670",
                          "induty_code": "612", "acc_mt": "12", "x": "y"}, ensure_ascii=False).encode()
        c = M.company(raw)
        self.assertEqual(c["induty_code"], "612")
        self.assertIsNone(c["ceo_nm"])
        self.assertEqual(json.loads(c["raw_json"])["x"], "y")


if __name__ == "__main__":
    unittest.main()
