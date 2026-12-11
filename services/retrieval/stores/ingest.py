"""ingestion-worker 내부 경로(job-shell `/internal/v1/news/…`, ai-contract 2.21)를 부르는 클라이언트(#756).

retrieval은 읽기만 한다. 실시간 검색만 부르고, 고르기(원본 저장)는 부르지 않는다(#735 D1·D2: 저장은 research가 한다).
키는 이 서비스의 INTERNAL_API_KEY를 그대로 보낸다(배포에서 같은 비밀값을 쓴다).
"""
from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.request
from datetime import date
from typing import Any

from opentelemetry.propagate import inject

from errors import InvalidQuery, NewsLiveUnavailable

LIVE_SEARCH_PATH = "/internal/v1/news/live-search"
PINS_LOOKUP_PATH = "/internal/v1/news/pins/lookup"

# ingestion-worker가 주는 상태별 안내. 그 밖의 상태는 _FAILED
_MESSAGES = {
    401: "뉴스 실시간 검색 서버와 연결 설정(내부 키)이 맞지 않습니다. 다시 불러도 같은 결과입니다.",
    501: "이 서버는 뉴스 실시간 검색을 맡지 않습니다.",
    503: "네이버 뉴스 키가 없어 실시간 검색을 할 수 없습니다.",
}
_FAILED = "네이버 뉴스 실시간 검색에 실패했습니다. 판의 뉴스(search_news)는 그대로 쓸 수 있습니다."


class IngestClient:
    def __init__(self, base_url: str | None, api_key: str, timeout: float) -> None:
        self._base = (base_url or "").rstrip("/")
        self._key = api_key
        self._timeout = timeout

    def live_search(self, corp_code: str, query: str, sort: str, as_of: date, display: int,
                    company: dict[str, str] | None = None) -> list[dict[str, Any]]:
        """네이버 뉴스를 찾아 목록 언론사 기사 카드 목록을 돌려준다. 기준 시점 이후·발행일 모르는 기사는 ingestion-worker가 뺀다."""
        payload: dict[str, Any] = {"query": query, "corpCode": corp_code, "display": display, "sort": sort,
                                   "asOfDate": as_of.isoformat()}
        if company:
            payload["company"] = company
        body = self._post(LIVE_SEARCH_PATH, payload)
        items = body.get("items")
        if not isinstance(items, list):
            raise NewsLiveUnavailable("뉴스 실시간 검색 응답의 모양이 틀렸습니다.")
        return [i for i in items if isinstance(i, dict)]

    def lookup_pins(self, article_ids: list[str], as_of: date) -> tuple[list[dict[str, Any]], list[str]]:
        body = self._post(PINS_LOOKUP_PATH, {"articleIds": article_ids, "asOfDate": as_of.isoformat()})
        articles, missing = body.get("articles"), body.get("missing")
        if not isinstance(articles, list) or not isinstance(missing, list):
            raise NewsLiveUnavailable("고른 기사 읽기 응답의 모양이 틀렸습니다.")
        return [a for a in articles if isinstance(a, dict)], [m for m in missing if isinstance(m, str)]

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        if not self._base:
            raise NewsLiveUnavailable("뉴스 실시간 검색 서버(INGEST_SERVICE_BASE_URL)가 설정되지 않았습니다.")
        headers = {"Content-Type": "application/json", "X-Internal-Api-Key": self._key}
        inject(headers)
        req = urllib.request.Request(self._base + path, data=json.dumps(payload).encode(), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as res:
                body = json.loads(res.read())
        except urllib.error.HTTPError as e:
            if e.code == 422:
                raise InvalidQuery(_detail(e) or "뉴스 실시간 검색 인자가 맞지 않습니다.") from e
            raise NewsLiveUnavailable(_MESSAGES.get(e.code, _FAILED), status=e.code) from e
        except (OSError, http.client.HTTPException, ValueError) as e:
            raise NewsLiveUnavailable(_FAILED) from e
        if not isinstance(body, dict):
            raise NewsLiveUnavailable("뉴스 실시간 검색 응답의 모양이 틀렸습니다.")
        return body


def _detail(e: urllib.error.HTTPError) -> str | None:
    """FastAPI 오류 본문의 detail이 글자면 그대로 쓴다(예: '뉴스 수집 대상 회사가 아닙니다.'). 인자 검증 목록은 쓰지 않는다."""
    try:
        detail = json.loads(e.read()).get("detail")
    except (OSError, ValueError, AttributeError):
        return None
    return detail if isinstance(detail, str) else None
