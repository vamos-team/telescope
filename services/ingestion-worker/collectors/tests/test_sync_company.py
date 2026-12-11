"""적재 요청의 회사 정보로 수집(#904). 회사 정보가 없으면(예전 backend) 수집 설정 news_sources.json을 그대로 쓴다."""
import unittest
from pathlib import Path
from unittest import mock

from collectors import naver_news, stock_price, sync

SKT = {"corp_code": "00159023", "short_name": "SKT", "name": "SK텔레콤", "stock_code": "017670",
       "news_queries": ["SK텔레콤", "SKT 실적"]}
SKB = {"corp_code": "00243988", "short_name": "SKB", "name": "SK브로드밴드", "stock_code": None, "news_queries": []}


class SyncCompanyTest(unittest.TestCase):
    def test_market_uses_request_stock_code_or_only_indices_when_unlisted(self):
        with mock.patch.object(sync.dart_company, "fetch", return_value={}), \
                mock.patch.object(stock_price, "collect", return_value={}) as prices:
            sync._collect_market("00159023", "20261211", Path("raw"), "k", SKT)
            sync._collect_market("00243988", "20261211", Path("raw"), "k", SKB)
        self.assertEqual(prices.call_args_list[0].args[0], ["017670", *stock_price.INDICES])
        self.assertEqual(prices.call_args_list[1].args[0], list(stock_price.INDICES))

    def test_market_without_company_uses_the_collect_settings(self):
        with mock.patch.object(sync.dart_company, "fetch", return_value={}), \
                mock.patch.object(stock_price, "collect", return_value={}) as prices:
            sync._collect_market("00159023", "20261211", Path("raw"), "k")
        self.assertEqual(prices.call_args.args[0], [*stock_price.symbols_for(["00159023"]), *stock_price.INDICES])

    def test_news_uses_request_queries_or_the_name_when_empty(self):
        with mock.patch.object(naver_news, "collect_corp", return_value={}) as news, \
                mock.patch.object(sync.news_pages, "resolve_links", return_value={}), \
                mock.patch.object(sync.news_pages, "fetch_pages", return_value={}):
            sync._collect_news("00159023", Path("raw"), SKT)
            sync._collect_news("00243988", Path("raw"), SKB)
            sync._collect_news("00190321", Path("raw"))
        self.assertEqual(news.call_args_list[0].kwargs["queries"], ["SK텔레콤", "SKT 실적"])
        self.assertEqual(news.call_args_list[1].kwargs["queries"], ["SK브로드밴드"])
        self.assertIsNone(news.call_args_list[2].kwargs["queries"])  # 회사 정보 없음 → 수집 설정

    def test_naver_collect_corp_searches_the_given_queries(self):
        seen = []

        def request(query, start, creds=None, fetch=None):
            seen.append(query)
            return "https://openapi.naver.com/x?q", b"{}", {"items": [], "total": 0}

        with mock.patch.object(naver_news, "request", side_effect=request), \
                mock.patch.object(naver_news, "_write"):
            naver_news.collect_corp("00159023", Path("/tmp/none"), creds=("i", "s"), sleep=0, queries=["SKT 실적"])
            naver_news.collect_corp("00159023", Path("/tmp/none"), creds=("i", "s"), sleep=0)
        self.assertEqual(seen, ["SKT 실적", *naver_news.parse.corp_queries("00159023")])


if __name__ == "__main__":
    unittest.main()
