"""실시간 뉴스·고르기·시드 회사 찾기가 요청의 회사 정보를 쓴다(#913). 회사 정보가 없으면 수집 설정(news_sources.json) 그대로다."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from collectors import naver_news, news_live, news_pages, sync
from collectors.tests.test_news_market_collect import CREDS, NOW, naver_page
from loaders import stages
from parsers import news as parse

SAMSUNG = {"short_name": "삼성전자", "name": "삼성전자"}
SAMSUNG_CODE = "00126380"


def _seed(root: Path, rows: list[dict]) -> None:
    path = root / "news_seed" / "seed.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")


SEED_ROWS = [{"stock_code": "005930", "title": "삼성전자 실적 - 전자신문", "link": "https://news.google.com/1",
              "pub_date": "2026-12-04T10:00:00+09:00", "source": "전자신문"},
             {"stock_code": "017670", "title": "SK텔레콤 요금 - 전자신문", "link": "https://news.google.com/2",
              "pub_date": "2026-12-04T10:00:00+09:00", "source": "전자신문"}]


class LiveCompanyTest(unittest.TestCase):
    def test_search_card_uses_the_request_company_name(self):
        raw = naver_page(1)
        card = news_live.search("삼성전자", SAMSUNG_CODE, creds=CREDS, fetch=lambda u, c: raw, company=SAMSUNG)[0]
        self.assertEqual(card["company"], "삼성전자")
        # 회사 정보가 없으면 수집 설정의 짧은 이름(설정에 없는 회사는 빈 값, 지금과 같음)
        self.assertEqual(news_live.search("삼성전자", SAMSUNG_CODE, creds=CREDS, fetch=lambda u, c: raw)[0]["company"], "")
        self.assertEqual(news_live.search("SK텔레콤", "00159023", creds=CREDS, fetch=lambda u, c: raw)[0]["company"], "SKT")

    def test_pin_accepts_a_company_outside_the_settings_only_with_company_info(self):
        item = json.loads(naver_page(1))["items"][0]
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                news_live.pin(item, SAMSUNG_CODE, raw_dir=Path(d), fetch_page=False, now=NOW)
            got = news_live.pin(item, SAMSUNG_CODE, "삼성전자", raw_dir=Path(d), fetch_page=False, now=NOW, company=SAMSUNG)
            rec = json.loads(Path(d, got["selectedFile"]).read_text(encoding="utf-8"))
        self.assertEqual(rec["corp_code"], SAMSUNG_CODE)


class SeedCompanyTest(unittest.TestCase):
    def test_seed_rows_find_request_companies_by_stock_code(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            _seed(root, SEED_ROWS)
            before = news_pages.raw_items(root)
            after = news_pages.raw_items(root, stock_codes={"005930": SAMSUNG_CODE})
        self.assertEqual([i["corp_code"] for i in before], ["00159023"])            # 지금처럼 설정의 회사만
        self.assertEqual([i["corp_code"] for i in after], [SAMSUNG_CODE, "00159023"])

    def test_collect_news_passes_the_request_stock_code_to_seed_lookup(self):
        company = {"corp_code": SAMSUNG_CODE, **SAMSUNG, "stock_code": "005930", "news_queries": ["삼성전자"]}
        with mock.patch.object(naver_news, "collect_corp", return_value={}), \
                mock.patch.object(sync.news_pages, "resolve_links", return_value={}) as links, \
                mock.patch.object(sync.news_pages, "fetch_pages", return_value={}) as pages:
            sync._collect_news(SAMSUNG_CODE, Path("raw"), company)
            sync._collect_news("00159023", Path("raw"))
        self.assertEqual(links.call_args_list[0].kwargs["stock_codes"], {"005930": SAMSUNG_CODE})
        self.assertEqual(pages.call_args_list[0].kwargs["stock_codes"], {"005930": SAMSUNG_CODE})
        self.assertIsNone(links.call_args_list[1].kwargs["stock_codes"])

    def test_stock_to_corp_keeps_the_settings_and_adds_extra(self):
        fixed = parse.stock_to_corp()
        self.assertEqual(parse.stock_to_corp({"005930": SAMSUNG_CODE}), {**fixed, "005930": SAMSUNG_CODE})


class NewsFingerprintTest(unittest.TestCase):
    def test_news_fingerprint_changes_only_for_stock_codes_outside_the_settings(self):
        current = [{"corp_code": c, "short_name": v["short"], "name": v["name"], "stock_code": v.get("stock_code"),
                    "news_queries": v["queries"]} for c, v in parse.sources()["corps"].items()]
        added = [*current, {"corp_code": SAMSUNG_CODE, "short_name": "삼성전자", "name": "삼성전자",
                            "stock_code": "005930", "news_queries": ["삼성전자"]}]
        corps = list(parse.sources()["corps"])
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(stages.ir_documents, "revision_of", return_value="r"):
            none = stages.fingerprints(Path(d), corps, "m")
            same = stages.fingerprints(Path(d), corps, "m", current)
            more = stages.fingerprints(Path(d), corps, "m", added)
        self.assertEqual(none["news"], same["news"])          # 지금 회사만이면 예전 지문과 같다(다시 만들지 않음)
        self.assertNotEqual(same["news"], more["news"])


if __name__ == "__main__":
    unittest.main()
