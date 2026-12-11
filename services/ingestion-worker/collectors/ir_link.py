"""관리자가 넣은 IR 링크로 실적발표 PDF를 받는다(#915). 명세: docs/ai/document-loading.md"""
from __future__ import annotations

import json
import re
import urllib.parse
from datetime import date
from pathlib import Path

from collectors.ir_notice import RAW_DIR, write_bytes, write_json
from collectors.ir_pdf import SOURCE, _request

DATE_SOURCE = "admin_link"
_PERIOD = re.compile(r"20\d{2}Q[1-4]")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


RETRY = ("download:", "not_pdf")


def _invalid(link) -> str | None:
    if not isinstance(link, dict):
        return "bad_link"
    if not _PERIOD.fullmatch(str(link.get("fiscal_period") or "")):
        return "bad_period"
    if urllib.parse.urlsplit(str(link.get("url") or "")).scheme not in ("http", "https"):
        return "bad_url"
    day = str(link.get("published_date") or "")
    if not _DAY.fullmatch(day):
        return "bad_date"
    try:
        date.fromisoformat(day)
    except ValueError:
        return "bad_date"
    return None


def _file_name(url: str) -> str:
    return urllib.parse.unquote(Path(urllib.parse.urlsplit(url).path).name) or "ir.pdf"


def _read(meta: Path) -> dict:
    try:
        old = json.loads(meta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return old if isinstance(old, dict) else {}


def periods(company: dict | None) -> set[str]:
    return {str(link.get("fiscal_period")) for link in (company or {}).get("ir_links") or [] if not _invalid(link)}


def collect(corp_code: str, company: dict, raw_dir: Path = RAW_DIR, fetch=None) -> dict:
    """반환: {"saved", "exists", "redated", "failed": [{"fiscal_period", "url", "reason"}]}"""
    fetch = fetch or _request
    corp_name = company.get("name") or company.get("short_name") or corp_code
    short_name = company.get("short_name") or corp_name
    out_dir = raw_dir / SOURCE / corp_code
    stats: dict = {"saved": 0, "exists": 0, "redated": [], "failed": []}
    for link in company.get("ir_links") or []:
        reason = _invalid(link)
        if reason:
            stats["failed"].append({"fiscal_period": link.get("fiscal_period") if isinstance(link, dict) else None,
                                    "url": link.get("url") if isinstance(link, dict) else None, "reason": reason})
            continue
        period, url, published = link["fiscal_period"], link["url"], link["published_date"]
        dest = out_dir / f"{period}.pdf"
        old = _read(dest.with_suffix(".json")) if dest.exists() else {}
        if old.get("url") == url and old.get("date_source") == DATE_SOURCE:
            stats["exists"] += 1
            if old.get("published_date") != published:
                write_json(dest.with_suffix(".json"), {**old, "published_date": published})
                stats["redated"].append(period)
            continue
        try:
            raw = fetch(url)
        except Exception as e:
            stats["failed"].append({"fiscal_period": period, "url": url, "reason": f"download:{type(e).__name__}"})
            continue
        if not raw.startswith(b"%PDF-"):
            stats["failed"].append({"fiscal_period": period, "url": url, "reason": "not_pdf"})
            continue
        meta = {"corp_code": corp_code, "corp_name": corp_name, "short_name": short_name, "fiscal_period": period,
                "published_date": published, "date_source": DATE_SOURCE, "site_date": None,
                "uploaded_date": None, "reuploaded": False, "url": url, "file_name": _file_name(url),
                "collected_date": date.today().isoformat(), "source": SOURCE}
        write_bytes(dest, raw)
        write_json(dest.with_suffix(".json"), meta)
        stats["saved"] += 1
    return stats
