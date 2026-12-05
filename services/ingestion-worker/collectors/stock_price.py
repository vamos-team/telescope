"""일별 시세 원본 수집(네이버 금융 siseJson). 받을 때마다 응답 그대로 남긴다. 명세: docs/ai/news-market-loading.md"""
from __future__ import annotations

import hashlib
import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

from parsers import market as market_parse
from parsers import news as sources

log = logging.getLogger(__name__)

SOURCE = "stock_price"
API_URL = "https://api.finance.naver.com/siseJson.naver"
ROOT = Path(__file__).resolve().parents[3]
RAW_DIR = ROOT / "data" / "raw"
INDICES: tuple[str, ...] = ("KOSPI",)
START = "20190101"
SLEEP_SECONDS = 0.25
TIMEOUT_SECONDS = 20
USER_AGENT = "Mozilla/5.0 (compatible; TelescopePriceCollector/1.0)"


class PriceCollectError(RuntimeError):
    pass


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def _fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as r:
        return r.read()


def symbols_for(corp_codes: list[str]) -> list[str]:
    corps = sources.sources()["corps"]
    return [c["stock_code"] for k, c in corps.items() if k in corp_codes and c.get("stock_code")]


def fetch_symbol(symbol: str, start: str = START, end: str | None = None, raw_dir: Path = RAW_DIR, fetch=_fetch,
                 now: datetime | None = None) -> str:
    end = (end or date.today().strftime("%Y%m%d")).replace("-", "")
    url = f"{API_URL}?" + urllib.parse.urlencode({"symbol": symbol, "requestType": "1", "startTime": start,
                                                  "endTime": end, "timeframe": "day"})
    raw = fetch(url)
    try:
        _, rows = market_parse.sise_rows(raw)
    except (ValueError, SyntaxError, IndexError, TypeError) as e:
        raise PriceCollectError(f"시세 형식이 아닌 응답: {symbol}") from e
    if not rows:
        raise PriceCollectError(f"시세 행이 없는 응답: {symbol}")
    digest = hashlib.sha256(raw).hexdigest()
    folder = raw_dir / SOURCE / symbol
    latest = max(folder.glob("*.meta.json"), default=None)
    if latest and json.loads(latest.read_text(encoding="utf-8")).get("sha256") == digest:
        return "unchanged"
    stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    rel = f"{SOURCE}/{symbol}/{stamp:%Y%m%dT%H%M%SZ}.txt"
    _write(raw_dir / rel, raw)
    _write(raw_dir / rel.replace(".txt", ".meta.json"), json.dumps({
        "source": SOURCE, "symbol": symbol, "start": start, "end": end, "url": url,
        "collected_at": stamp.isoformat(), "sha256": digest, "file": rel}, ensure_ascii=False, indent=2).encode("utf-8"))
    return "saved"


def collect(symbols: list[str], end: str | None = None, raw_dir: Path = RAW_DIR, fetch=_fetch,
            sleep: float = SLEEP_SECONDS) -> dict:
    out: dict = {}
    for i, symbol in enumerate(symbols):
        try:
            out[symbol] = fetch_symbol(symbol, end=end, raw_dir=raw_dir, fetch=fetch)
        except (urllib.error.URLError, OSError, PriceCollectError) as e:
            log.warning("시세 수집 실패: symbol=%s (%s)", symbol, type(e).__name__)
            out[symbol] = {"error": type(e).__name__}
        if sleep and i + 1 < len(symbols):
            time.sleep(sleep)
    return out


if __name__ == "__main__":
    import sys
    print(json.dumps(collect(sys.argv[1:] or [*symbols_for(list(sources.sources()["corps"])), *INDICES]),
                     ensure_ascii=False))
