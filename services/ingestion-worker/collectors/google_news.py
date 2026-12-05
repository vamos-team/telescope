"""구글 뉴스 RSS 기간 검색으로 과거 뉴스 원본을 받는다. 회사 검색어 × 언론사 묶음(site:) × 기간 창. 명세: docs/ai/news-market-loading.md"""
from __future__ import annotations

import hashlib
import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from xml.etree.ElementTree import ParseError

from parsers import news as parse

log = logging.getLogger(__name__)

SOURCE = "google_news"
RSS_URL = "https://news.google.com/rss/search"
ROOT = Path(__file__).resolve().parents[3]
RAW_DIR = ROOT / "data" / "raw"
FULL = 100
WINDOW_DAYS = 31
RECENT_DAYS = 7
MAX_REQUESTS = 300
SLEEP_SECONDS = 1.0
TIMEOUT_SECONDS = 20
USER_AGENT = "Mozilla/5.0 (compatible; TelescopeNewsCollector/1.0)"


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def _fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as r:
        return r.read()


def query_for(term: str, group: str, start: date, end: date) -> str:
    sites = " OR ".join(f"site:{d}" for d in parse.group_domains(group))
    return f"{term} ({sites}) after:{start.isoformat()} before:{(end + timedelta(days=1)).isoformat()}"


def _windows(first: date, last: date) -> list[tuple[date, date]]:
    out, s = [], first
    while s <= last:
        e = s + timedelta(days=WINDOW_DAYS - 1)
        out.append((s, e))
        s = e + timedelta(days=1)
    return out


def _done(folder: Path, start: date, end: date) -> dict | None:
    metas = sorted(folder.glob(f"{start:%Y%m%d}_{end:%Y%m%d}_*.meta.json"))
    return json.loads(metas[-1].read_text(encoding="utf-8")) if metas else None


def collect_corp(corp_code: str, raw_dir: Path = RAW_DIR, today: date | None = None, max_requests: int = MAX_REQUESTS,
                 fetch=_fetch, sleep: float = SLEEP_SECONDS, now: datetime | None = None) -> dict:
    today = today or date.today()
    first = date.fromisoformat(parse.sources()["backfill_start"])
    stats = {"requests": 0, "saved": 0, "split": 0, "invalid": 0, "left": 0}
    todo = [(term, g, s, e) for term in parse.corp_queries(corp_code) for g in parse.sources()["groups"]
            for s, e in _windows(first, today)]
    while todo:
        term, group, s, e = todo.pop(0)
        if s > today:
            continue
        folder = raw_dir / SOURCE / corp_code / group / hashlib.sha256(term.encode()).hexdigest()[:8]
        recent = e >= today - timedelta(days=RECENT_DAYS)
        old = _done(folder, s, e)
        if old and not recent:
            if old["returned"] >= FULL and e > s:
                todo[:0] = _halves(term, group, s, e)
            continue
        if stats["requests"] >= max_requests:
            stats["left"] += 1 + len(todo)
            break
        q = query_for(term, group, s, min(e, today))
        url = f"{RSS_URL}?" + urllib.parse.urlencode({"q": q, "hl": "ko", "gl": "KR", "ceid": "KR:ko"})
        raw = fetch(url)
        stats["requests"] += 1
        if sleep:
            time.sleep(sleep)
        try:
            returned = len(parse.google_items(raw, {}))
        except ParseError:
            stats["invalid"] += 1
            continue
        stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        name = f"{s:%Y%m%d}_{e:%Y%m%d}_{stamp:%Y%m%dT%H%M%SZ}"
        rel = f"{SOURCE}/{corp_code}/{group}/{folder.name}/{name}.xml"
        _write(raw_dir / rel, raw)
        _write(raw_dir / rel.replace(".xml", ".meta.json"), json.dumps({
            "source": SOURCE, "corp_code": corp_code, "group": group, "query": term, "q": q, "from": s.isoformat(),
            "to": e.isoformat(), "returned": returned, "collected_at": stamp.isoformat(),
            "sha256": hashlib.sha256(raw).hexdigest(), "file": rel}, ensure_ascii=False, indent=2).encode("utf-8"))
        stats["saved"] += 1
        if returned >= FULL and e > s:
            stats["split"] += 1
            todo[:0] = _halves(term, group, s, e)
    return stats


def _halves(term: str, group: str, s: date, e: date) -> list[tuple[str, str, date, date]]:
    mid = s + (e - s) // 2
    return [(term, group, s, mid), (term, group, mid + timedelta(days=1), e)]


def collect(corp_codes: list[str], raw_dir: Path = RAW_DIR, max_requests: int = MAX_REQUESTS) -> dict:
    out = {}
    for corp in corp_codes:
        try:
            out[corp] = collect_corp(corp, raw_dir, max_requests=max_requests)
        except (urllib.error.URLError, OSError) as e:
            log.warning("구글 뉴스 수집 실패: corp=%s (%s)", corp, type(e).__name__)
            out[corp] = {"error": type(e).__name__}
    return out


if __name__ == "__main__":
    import sys
    print(json.dumps(collect(sys.argv[1:] or list(parse.sources()["corps"])), ensure_ascii=False))
