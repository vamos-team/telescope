"""② 애널리스트 리포트 읽기: 네이버 증권 종목 리서치 JSON → 평가 기간 안 리포트(요지 + PDF 본문).

리포트는 저장소에 적재하지 않고 이 작업 안에서만 읽는다(docs/ai/agent-evaluation.md 3장).
기간은 research가 보낸 값과 JobContext의 기준 시점만 쓰고, 발행일 필터는 이 모듈의 코드가 건다. 비어도 넓히지 않는다.
"""

import html
import json
import logging
import os
import re
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from urllib.parse import urlencode, urlparse

from job_shell.jobs.pipeline import PipelineError

log = logging.getLogger(__name__)

BASE_URL = "https://stock.naver.com"
LIST_API = BASE_URL + "/api/stockSecurity/researches/v2/company"
USER_AGENT = "Mozilla/5.0"
PDF_HOST = "stock.pstatic.net"
READ_FAILED = "애널리스트 리포트를 읽지 못했습니다."

REPORT_MAX = 30
PDF_MAX = 8
PDF_MAX_BYTES = 20 * 1024 * 1024
PDF_TEXT_CHARS = 4000
PAGE_SIZE = 50
MAX_PAGES = 10
TIMEOUT_SECONDS = 20.0

_DATE_RE = re.compile(r"(\d{4})\s*[.-]\s*(\d{1,2})\s*[.-]\s*(\d{1,2})")
_TAG_RE = re.compile(r"<[^>]+>")
_PRICE_RE = re.compile(r"\d[\d,]*")


@dataclass(frozen=True)
class Window:
    """리포트 발행일 범위(양 끝 포함)."""

    start: date
    end: date


@dataclass
class Report:
    nid: str
    url: str
    title: str
    published_date: date
    broker: str
    lead: str
    target_price: int | None = None
    opinion: str | None = None
    text: str = ""
    has_pdf: bool = False
    pdf_url: str | None = None


@dataclass
class ReportFetch:
    reports: list[Report]
    warnings: list[str] = field(default_factory=list)


# (종목코드, 기간) → 기간 안 리포트. 목록을 읽지 못하면 PipelineError
ReportSource = Callable[[str, Window], ReportFetch]
# 주소 → JSON. 테스트에서 바꿔 끼운다
FetchJson = Callable[[str], Any]


def parse_date(text: str | None) -> date | None:
    """`2026-11-12`·`2026. 11. 12.` 같은 표기 → date. 읽지 못하면 None."""
    m = _DATE_RE.search(text or "")
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def parse_price(text: Any) -> int | None:
    m = _PRICE_RE.search(str(text or ""))
    return int(m.group().replace(",", "")) if m else None


def plain(text: str | None) -> str:
    """목록 요지(HTML) → 한 줄 글."""
    return " ".join(html.unescape(_TAG_RE.sub(" ", text or "")).split())


def to_report(item: dict[str, Any], stock_code: str) -> Report | None:
    """목록 API 항목 하나 → Report. 번호·제목·발행일이 없거나 다른 종목이면 None."""
    nid = str(item.get("nid") or "").strip()
    published = parse_date(item.get("writeDate"))
    title = " ".join(str(item.get("title") or "").split())
    if not nid.isdigit() or not title or published is None or str(item.get("itemCode") or "") != stock_code:
        return None
    price = parse_price(item.get("goalPrice"))
    return Report(nid=nid, url=f"{BASE_URL}/domestic/stock/{stock_code}/research/{nid}", title=title,
                  published_date=published,
                  broker=" ".join(str(item.get("brokerName") or "").split()) or "증권사 미상",
                  lead=plain(item.get("content")), target_price=price or None,
                  opinion=str(item.get("opinionText") or "").strip() or None)


def in_window(items: list[dict[str, Any]], stock_code: str, window: Window,
              limit: int = REPORT_MAX) -> tuple[list[Report], int]:
    """기간 안 리포트를 최근 순으로 limit건. 같은 번호는 한 번만. (리포트, 읽지 못한 항목 수).

    API가 기간·종목으로 거르지만 기준 시점은 여기서 다시 건다.
    """
    seen: dict[str, Report] = {}
    unreadable = 0
    for item in items:
        try:
            code = str(item.get("itemCode") or "")
            if code and code != stock_code:
                continue
            r = to_report(item, stock_code)
        except (TypeError, ValueError, AttributeError):
            r = None
        if r is None:
            unreadable += 1
            continue
        if window.start <= r.published_date <= window.end:
            seen.setdefault(r.nid, r)
    ordered = sorted(seen.values(), key=lambda r: (r.published_date, int(r.nid)), reverse=True)
    return ordered[:limit], unreadable


def allowed_pdf(url: str | None) -> bool:
    if not url:
        return False
    u = urlparse(url)
    return u.scheme == "https" and u.hostname == PDF_HOST and u.path.lower().endswith(".pdf")


def llm_text(r: Report) -> str:
    """LLM에 넣는 글: 요지 + PDF 본문 앞부분."""
    body = r.text[:PDF_TEXT_CHARS] if r.text else ""
    return "\n".join(x for x in (r.lead, body) if x)


# ---------- 네이버 리서치 JSON

def _env_int(name: str, default: int) -> int:
    raw = (os.environ.get(name) or "").strip()
    try:
        value = int(raw) if raw else default
    except ValueError:
        value = 0
    if value < 1:
        raise ValueError(f"{name}는 1 이상 정수여야 합니다.")
    return value


def _http_json(timeout: float) -> FetchJson:
    def get(url: str) -> Any:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read())
    return get


def list_items(get: FetchJson, stock_code: str, window: Window) -> list[dict[str, Any]]:
    """기간·종목으로 거른 목록을 쪽마다 끝까지(최대 MAX_PAGES쪽) 받는다."""
    items: list[dict[str, Any]] = []
    for index in range(MAX_PAGES):
        query = urlencode({"itemCodes": stock_code, "startDate": window.start.isoformat(),
                           "endDate": window.end.isoformat(), "index": index, "size": PAGE_SIZE})
        data = get(f"{LIST_API}?{query}")
        batch = data.get("items") if isinstance(data, dict) else None
        if not isinstance(batch, list):
            raise ValueError("리서치 목록 응답 모양이 다릅니다")
        dicts = [x for x in batch if isinstance(x, dict)]
        if batch and not dicts:
            raise ValueError("리서치 목록 항목 모양이 다릅니다")
        items += dicts
        if not batch or not data.get("hasNext"):
            break
    return items


def _pdf_text(url: str, timeout: float) -> str:
    import fitz

    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read(PDF_MAX_BYTES + 1)
    if len(data) > PDF_MAX_BYTES:
        raise ValueError("PDF가 너무 큽니다")
    with fitz.open(stream=data, filetype="pdf") as doc:
        pages = [[(b[1], b[0], b[4]) for b in page.get_text("blocks") if b[6] == 0] for page in doc]
    return prose(pages)[:PDF_TEXT_CHARS]


_BOILERPLATE = ("compliance notice", "본 조사분석자료는", "본 자료는 투자자의 증권투자", "당사는 동 자료를",
                "투자의견 및 목표주가 변경내역", "투자등급 안내", "종목별 투자의견", "기업 투자의견은 향후",
                "analyst certification", "disclosures")
_HANGUL_RE = re.compile(r"[가-힣]")


def _is_prose(text: str) -> bool:
    """문장 덩어리만 남긴다. 차트 축·숫자 표·짧은 칸은 버린다."""
    if len(text) < 15:
        return False
    hangul = len(_HANGUL_RE.findall(text))
    if hangul < 8:
        return False
    non_space = len(re.sub(r"\s+", "", text))
    return not (non_space and hangul / non_space < 0.25 and len(text) < 120)


def prose(pages: list[list[tuple[float, float, str]]]) -> str:
    """PDF 쪽마다 (y, x, 글) 블록 → 본문 문장. 위에서 아래, 왼쪽에서 오른쪽 순으로 읽고 고지문을 뺀다."""
    out = []
    last = len(pages)
    for i, blocks in enumerate(pages):
        for _, _, raw in sorted(blocks, key=lambda b: (round(b[0] / 20), b[1])):
            text = re.sub(r"\s+", " ", raw).strip()
            boiler = any(m in text.lower() for m in _BOILERPLATE)
            if boiler and (i >= max(1, last - 2) or len(text) > 150):
                continue
            if _is_prose(text):
                out.append(text)
    return "\n".join(out)


def make_naver_source(get: FetchJson | None = None) -> ReportSource:
    """EVALUATION_REPORT_MAX·EVALUATION_REPORT_PDF_MAX·EVALUATION_REPORT_TIMEOUT_SECONDS로 상한을 바꾼다."""
    report_max = _env_int("EVALUATION_REPORT_MAX", REPORT_MAX)
    pdf_max = _env_int("EVALUATION_REPORT_PDF_MAX", PDF_MAX)
    timeout = float(os.environ.get("EVALUATION_REPORT_TIMEOUT_SECONDS") or TIMEOUT_SECONDS)
    fetch = get or _http_json(timeout)

    def source(stock_code: str, window: Window) -> ReportFetch:
        try:
            items = list_items(fetch, stock_code, window)
        except Exception:
            log.exception("리서치 목록을 읽지 못했습니다(종목 %s)", stock_code)
            raise PipelineError(READ_FAILED) from None
        reports, unreadable = in_window(items, stock_code, window, report_max)
        if items and unreadable == len(items):
            log.warning("리서치 목록 항목 %d개를 하나도 읽지 못했습니다(응답 모양 변경 의심)", len(items))
            raise PipelineError(READ_FAILED)
        for r in reports[:pdf_max]:
            try:
                detail = fetch(f"{LIST_API}/{r.nid}")
                url = detail.get("attachUrl") if isinstance(detail, dict) else None
                r.pdf_url = url if allowed_pdf(url) else None
                if r.pdf_url:
                    r.text = _pdf_text(r.pdf_url, timeout)
                    r.has_pdf = bool(r.text)
            except Exception as e:
                log.warning("리포트 %s 본문을 읽지 못했습니다: %s", r.nid, type(e).__name__)
        no_pdf = sum(1 for r in reports[:pdf_max] if not r.has_pdf)
        warnings = [f"리포트 {no_pdf}건은 PDF 본문을 읽지 못해 요지만 썼습니다"] if no_pdf else []
        return ReportFetch(reports, warnings)

    return source
