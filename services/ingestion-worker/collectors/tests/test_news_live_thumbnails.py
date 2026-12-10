"""news_live.thumbnails: 실시간 검색 결과의 썸네일을 원문 페이지에서 찾는 함수 테스트(#820)."""
import gzip
import itertools
import json
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path

from collectors import news_live, news_pages

ALLOWED = "https://www.etnews.com/20261204000001"   # 목록 언론사(전자신문)
ALLOWED2 = "https://www.etnews.com/20261204000002"
NOT_ALLOWED = "https://example.com/some-article"    # 목록 밖

PAGE = b'<html><head><meta property="og:image" content="https://img.etnews.com/pic.jpg"></head><body>hi</body></html>'
NO_IMG = b"<html><head></head><body>no image</body></html>"


def ok(raw):  # _fetch 반환: (status, final_url, content_type, raw)
    return lambda url: (200, url, "text/html; charset=utf-8", raw)


class ThumbnailsTest(unittest.TestCase):
    def setUp(self):
        news_live._thumb_cache.clear()
        self._tmp = tempfile.TemporaryDirectory()
        self.raw = Path(self._tmp.name)

    def tearDown(self):
        news_live._thumb_cache.clear()
        self._tmp.cleanup()

    def _save_page(self, url, raw, content_type="text/html; charset=utf-8"):
        news_pages.page_path(self.raw, url).parent.mkdir(parents=True, exist_ok=True)
        news_pages.page_path(self.raw, url).write_bytes(gzip.compress(raw))
        news_pages.meta_path(self.raw, url).write_text(
            json.dumps({"content_type": content_type}), encoding="utf-8")

    def _no_fetch(self):  # 네트워크를 쓰면 바로 실패시키는 가짜 fetch
        def f(url):
            raise AssertionError(f"네트워크를 쓰면 안 된다: {url}")
        return f

    def test_uses_saved_page_without_network(self):
        self._save_page(ALLOWED, PAGE)
        got = news_live.thumbnails([ALLOWED], self.raw, fetch=self._no_fetch(), allowed=lambda u: True)
        self.assertEqual(got, {ALLOWED: "https://img.etnews.com/pic.jpg"})

    def test_non_allowed_publisher_is_none_and_not_fetched(self):
        got = news_live.thumbnails([NOT_ALLOWED], self.raw, fetch=self._no_fetch(), allowed=self._no_fetch())
        self.assertEqual(got, {NOT_ALLOWED: None})

    def test_fetches_when_no_saved_page(self):
        calls = []

        def fetch(url):
            calls.append(url)
            return 200, url, "text/html", PAGE
        got = news_live.thumbnails([ALLOWED], self.raw, fetch=fetch, allowed=lambda u: True)
        self.assertEqual(got, {ALLOWED: "https://img.etnews.com/pic.jpg"})
        self.assertEqual(calls, [ALLOWED])
        self.assertFalse(news_pages.page_path(self.raw, ALLOWED).exists())  # raw에 저장하지 않는다

    def test_robots_disallow_or_unknown_is_none(self):
        for verdict in (False, None):
            got = news_live.thumbnails([ALLOWED], self.raw, fetch=self._no_fetch(),
                                       allowed=lambda u: verdict)
            self.assertEqual(got, {ALLOWED: None})
            news_live._thumb_cache.clear()

    def test_fetch_failure_is_none(self):
        def fetch(url):
            raise urllib.error.URLError("boom")
        got = news_live.thumbnails([ALLOWED], self.raw, fetch=fetch, allowed=lambda u: True)
        self.assertEqual(got, {ALLOWED: None})

    def test_non_200_is_none(self):
        got = news_live.thumbnails([ALLOWED], self.raw, fetch=lambda u: (404, u, "text/html", b""),
                                   allowed=lambda u: True)
        self.assertEqual(got, {ALLOWED: None})

    def test_no_image_is_none(self):
        got = news_live.thumbnails([ALLOWED], self.raw, fetch=ok(NO_IMG), allowed=lambda u: True)
        self.assertEqual(got, {ALLOWED: None})

    def test_cache_skips_second_fetch(self):
        counter = itertools.count()

        def fetch(url):
            next(counter)
            return 200, url, "text/html", PAGE
        first = news_live.thumbnails([ALLOWED], self.raw, fetch=fetch, allowed=lambda u: True)
        second = news_live.thumbnails([ALLOWED], self.raw, fetch=fetch, allowed=lambda u: True)
        self.assertEqual(first, second)
        self.assertEqual(next(counter), 1)  # 두 번째 호출은 캐시를 써서 fetch가 한 번만

    def test_cache_ttl_expires(self):
        t = [1000.0]
        calls = []

        def fetch(url):
            calls.append(url)
            return 200, url, "text/html", PAGE
        news_live.thumbnails([ALLOWED], self.raw, fetch=fetch, allowed=lambda u: True, clock=lambda: t[0])
        t[0] += news_live.THUMBNAIL_CACHE_TTL_SECONDS + 1  # 유지 시간 지남
        news_live.thumbnails([ALLOWED], self.raw, fetch=fetch, allowed=lambda u: True, clock=lambda: t[0])
        self.assertEqual(len(calls), 2)  # 다시 받는다

    def test_deadline_times_out_to_none(self):
        def slow(url):
            time.sleep(0.5)
            return 200, url, "text/html", PAGE
        got = news_live.thumbnails([ALLOWED], self.raw, fetch=slow, allowed=lambda u: True, deadline=0.05)
        self.assertEqual(got, {ALLOWED: None})

    def test_dedupes_and_mixes(self):
        self._save_page(ALLOWED, PAGE)
        got = news_live.thumbnails([ALLOWED, ALLOWED, NOT_ALLOWED, ALLOWED2], self.raw,
                                   fetch=ok(NO_IMG), allowed=lambda u: True)
        self.assertEqual(got, {ALLOWED: "https://img.etnews.com/pic.jpg",
                               NOT_ALLOWED: None, ALLOWED2: None})


if __name__ == "__main__":
    unittest.main()
