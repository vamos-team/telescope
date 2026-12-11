"""네이버 뉴스 검색(NAVER API HUB) 원본 수집. 응답 JSON을 그대로 저장한다. 명세: docs/ai/news-market-loading.md"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from parsers import news as parse

log = logging.getLogger(__name__)

SOURCE = "naver_news"
LINK_SOURCE = "news_link"
API_URL = "https://naverapihub.apigw.ntruss.com/search/v1/news"
ROOT = Path(__file__).resolve().parents[3]
RAW_DIR = ROOT / "data" / "raw"
DISPLAY = 100
LAST_START = 1000
SLEEP_SECONDS = 0.15
TIMEOUT_SECONDS = 15
KEY_ID_NAMES = ("NAVER_API_KEY_ID", "X-NCP-APIGW-API-KEY-ID")
KEY_NAMES = ("NAVER_API_KEY", "X-NCP-APIGW-API-KEY")


class NaverNewsError(RuntimeError):
    pass


def _setting(names: tuple[str, ...]) -> str:
    for n in names:
        if os.environ.get(n):
            return os.environ[n].strip()
    env = ROOT / ".env"
    if env.is_file():
        for line in env.read_text(encoding="utf-8").splitlines():
            k, sep, v = line.partition("=")
            if sep and not k.lstrip().startswith("#") and k.strip() in names and v.strip():
                return v.strip().strip("\"'")
    return ""


def credentials() -> tuple[str, str] | None:
    kid, key = _setting(KEY_ID_NAMES), _setting(KEY_NAMES)
    return (kid, key) if kid and key else None


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def _fetch(url: str, creds: tuple[str, str]) -> bytes:
    req = urllib.request.Request(url, headers={"X-NCP-APIGW-API-KEY-ID": creds[0], "X-NCP-APIGW-API-KEY": creds[1],
                                               "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as r:
        return r.read()


def request(query: str, start: int = 1, display: int = DISPLAY, sort: str = "date",
            creds: tuple[str, str] | None = None, fetch=_fetch) -> tuple[str, bytes, dict]:
    creds = creds or credentials()
    if not creds:
        raise NaverNewsError("NAVER_API_KEY_ID / NAVER_API_KEY가 없습니다")
    url = f"{API_URL}?" + urllib.parse.urlencode({"query": query, "display": display, "start": start, "sort": sort})
    raw = fetch(url, creds)
    try:
        data = json.loads(raw)
    except ValueError as e:
        raise NaverNewsError("JSON이 아닌 응답") from e
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise NaverNewsError("items가 없는 응답")
    return url, raw, data


def _save(path: Path, raw: bytes, meta: dict) -> None:
    _write(path, raw)
    _write(path.with_suffix(".meta.json"), json.dumps(meta, ensure_ascii=False, indent=2).encode("utf-8"))


def _item_key(it: dict) -> str:
    return it.get("link") or it.get("originallink") or ""


def _history(raw_dir: Path, corp_code: str, query: str) -> tuple[set[str], bool]:
    keys: set[str] = set()
    saved = done = ""
    folder = raw_dir / SOURCE / corp_code
    for meta in folder.glob("*.meta.json"):
        try:
            m = json.loads(meta.read_text(encoding="utf-8"))
            if m.get("query") != query:
                continue
            saved = max(saved, m.get("collected_at") or "")
            keys |= {_item_key(it) for it in json.loads((raw_dir / m["file"]).read_bytes()).get("items") or []}
        except (OSError, ValueError, KeyError):
            continue
    for mark in folder.glob("*.done.json"):
        try:
            m = json.loads(mark.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if m.get("query") == query:
            done = max(done, m.get("collected_at") or "")
    return keys, saved <= done


def collect_corp(corp_code: str, raw_dir: Path = RAW_DIR, creds: tuple[str, str] | None = None, fetch=_fetch,
                 now: datetime | None = None, sleep: float = SLEEP_SECONDS, queries: list[str] | None = None) -> dict:
    """한 회사의 네이버 뉴스를 검색어마다 받는다. `queries`(#904, 적재 요청의 회사 검색어)가 없으면 수집 설정의 검색어."""
    creds = creds or credentials()
    if not creds:
        log.warning("네이버 키가 없어 네이버 뉴스 수집을 건너뜀: corp=%s", corp_code)
        return {"skipped": "no_credentials"}
    stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    stats = {"pages": 0, "items": 0}
    for qi, query in enumerate(parse.corp_queries(corp_code) if queries is None else queries):
        known, caught_up = _history(raw_dir, corp_code, query)
        for start in range(1, LAST_START + 1, DISPLAY):
            url, raw, data = request(query, start, creds=creds, fetch=fetch)
            items = data["items"]
            new = [it for it in items if _item_key(it) not in known]
            if new:
                rel = f"{SOURCE}/{corp_code}/{stamp:%Y%m%dT%H%M%SZ}_q{qi}_p{start // DISPLAY + 1:02d}.json"
                _save(raw_dir / rel, raw, {"source": SOURCE, "corp_code": corp_code, "query": query, "start": start,
                                           "display": DISPLAY, "sort": "date", "total": data.get("total"),
                                           "returned": len(items), "url": url.split("?")[0],
                                           "collected_at": stamp.isoformat(),
                                           "sha256": hashlib.sha256(raw).hexdigest(), "file": rel})
                stats["pages"] += 1
                stats["items"] += len(new)
            if ((caught_up and len(new) < len(items)) or len(items) < DISPLAY
                    or start + DISPLAY > min(LAST_START, int(data.get("total") or 0))):
                break
            if sleep:
                time.sleep(sleep)
        _write(raw_dir / SOURCE / corp_code / f"{stamp:%Y%m%dT%H%M%SZ}_q{qi}.done.json",
               json.dumps({"source": SOURCE, "corp_code": corp_code, "query": query,
                           "collected_at": stamp.isoformat()}, ensure_ascii=False, indent=2).encode("utf-8"))
    return stats


def lookup_title(item: dict, raw_dir: Path = RAW_DIR, creds: tuple[str, str] | None = None, fetch=_fetch,
                 now: datetime | None = None) -> str:
    key = parse.link_key(item)
    rel = f"{LINK_SOURCE}/{item['corp_code']}/{key}.json"
    path = raw_dir / rel
    if path.exists():
        return "exists"
    url, raw, data = request(item["title"], 1, display=10, sort="sim", creds=creds, fetch=fetch)
    _save(path, raw, {"source": LINK_SOURCE, "corp_code": item["corp_code"], "query": item["title"],
                      "google_link": item.get("google_link"), "item_raw_file": item.get("raw_file"),
                      "item_raw_index": item.get("raw_index"), "returned": len(data["items"]),
                      "collected_at": (now or datetime.now(timezone.utc)).isoformat(), "file": rel})
    return "saved"


def search(query: str, display: int = 30, sort: str = "date", creds: tuple[str, str] | None = None,
           fetch=_fetch) -> dict:
    return request(query, 1, display=display, sort=sort, creds=creds, fetch=fetch)[2]


def collect(corp_codes: list[str], raw_dir: Path = RAW_DIR) -> dict:
    out = {}
    for corp in corp_codes:
        try:
            out[corp] = collect_corp(corp, raw_dir)
        except (urllib.error.URLError, OSError, NaverNewsError) as e:
            log.warning("네이버 뉴스 수집 실패: corp=%s (%s)", corp, type(e).__name__)
            out[corp] = {"error": type(e).__name__}
    return out


if __name__ == "__main__":
    import sys
    print(json.dumps(collect(sys.argv[1:] or list(parse.sources()["corps"])), ensure_ascii=False))
