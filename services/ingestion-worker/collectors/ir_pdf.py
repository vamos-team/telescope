"""통신 3사 분기 실적발표 IR 자료 PDF 수집 (각 회사 공식 IR 사이트).

받은 바이트를 그대로 저장한다. 파싱·적재는 하지 않는다.
DART 웹의 첨부 파일은 쓰지 않는다 (DART robots.txt가 내려받기 경로를 막는다).

저장 위치: data/raw/ir/<고유번호>/<연도>Q<분기>.pdf
           data/raw/ir/<고유번호>/<연도>Q<분기>.json
    .json 필드: corp_code, corp_name, fiscal_period, published_date, date_source, site_date, uploaded_date,
                reuploaded, url, file_name, collected_date, source
    published_date: IR 개최 공시(collectors/ir_notice.py로 먼저 받는다)의 개최일. 공시가 없으면 회사 목록 날짜와
                    올린 날 중 늦은 날. 그것도 없으면 같은 분기 잠정실적 공정공시의 첫 접수일.
                    date_source가 "dart_ir_notice" / "site" / "dart_prelim" / null(날짜 없음)로 출처를 밝힌다.
                    날짜가 없던 분기는 PDF를 다시 받지 않고 다음 실행에서 날짜만 다시 찾는다.
    uploaded_date: 회사가 파일을 올린 날(파일 주소에서 읽음). 모르면 null.
    reuploaded: 올린 날이 발표일보다 늦으면 true. 발표 뒤에 파일을 고쳐 다시 올렸을 수 있다는 표시다.

이미 받은 파일은 다시 받지 않는다. 사이트의 파일 주소가 받아 둔 것과 다르면 덮어쓰지 않고 알린다.

실행 (services/ingestion-worker 폴더에서): python -m collectors.ir_pdf [고유번호 ...] [--from 2021Q1] [--to 2026Q3]
"""

from __future__ import annotations

import argparse
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path
from typing import Callable

from lxml import html as lxml_html

from collectors.dart_prelim import first_dates
from collectors.ir_notice import RAW_DIR, load_dates, write_bytes, write_json

SOURCE = "ir"
SLEEP_SECONDS = 1.0         # 회사 사이트 요청 사이 간격
USER_AGENT = "Mozilla/5.0 (compatible; ir-pdf-collector)"
TIMEOUT = 60


def _request(url: str, data: dict | None = None) -> bytes:
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        raw = r.read()
    time.sleep(SLEEP_SECONDS)
    return raw


def _quote(url: str) -> str:
    """주소 안의 한글·공백을 퍼센트 인코딩한다. 이미 인코딩된 부분(%xx)은 그대로 둔다."""
    return urllib.parse.quote(url, safe=":/?=&%")


def _iso(y: str | int, m: str | int, d: str | int) -> str:
    return f"{int(y):04d}-{int(m):02d}-{int(d):02d}"


def _ymd(s: str | None) -> str | None:
    """'20260507...' → '2026-05-07'."""
    return _iso(s[:4], s[4:6], s[6:8]) if s and re.match(r"\d{8}", s) else None


# ---------------------------------------------------------------- SK텔레콤
SKT_BASE = "https://www.sktelecom.com"
SKT_LIST = SKT_BASE + "/investor/lib/announce.do"
_SKT_TITLE = re.compile(r"(20\d{2})년\s*(?:([1-4])Q|(연간))")
_SKT_DISP = re.compile(r"(20\d{2})년\s*(\d{1,2})월\s*(\d{1,2})일")
_SKT_UPLOAD = re.compile(r"/qua/(\d{8})/")


def parse_skt(page: bytes) -> list[dict]:
    """연도 목록 페이지 → 분기별 IR 자료(InvestorBriefing). '연간 실적발표'는 4분기다."""
    doc = lxml_html.fromstring(page.decode("utf-8", "replace"))    # 사이트는 UTF-8이다
    items = []
    for title in doc.xpath('//span[@class="title"][starts-with(@id, "tit_")]'):
        m = _SKT_TITLE.search(title.text_content())
        li = title.xpath("ancestor::li[1]")
        if not m or not li:
            continue
        href = li[0].xpath('.//a[contains(concat(" ", @class, " "), " pdf ")]/@href')
        if not href:
            continue
        n = title.get("id").split("_", 1)[1]
        disp = li[0].xpath(f'.//input[@id="disp_date_{n}"]/@value')
        d = _SKT_DISP.search(disp[0]) if disp else None
        up = _SKT_UPLOAD.search(href[0])
        items.append({"period": f"{m.group(1)}Q{m.group(2) or 4}",
                      "url": _quote(urllib.parse.urljoin(SKT_BASE, href[0])),
                      "file_name": href[0].rsplit("/", 1)[-1],
                      "site_date": _iso(*d.groups()) if d else None,
                      "uploaded_date": _ymd(up.group(1)) if up else None})
    return items


def list_skt(years: range) -> list[dict]:
    items = []
    for y in years:
        items += parse_skt(_request(SKT_LIST, {"currentPage": 1, "type": y}))
    return items


# ---------------------------------------------------------------- LG유플러스
LGU_BASE = "https://www.lguplus.com"
LGU_LIST = LGU_BASE + "/uhdc/fo/fcmm/cmpyitdu/atcl/v1/wopip"
LGU_FILE = LGU_BASE + "/uhdc/fo/fcmm/comm/file/v1"
LGU_KIND = "12"             # 실적자료 게시판 (국문)
_LGU_TITLE = re.compile(r"(20\d{2})\s*년\s*([1-4])\s*분기")


def parse_lgu(rows: list[dict]) -> list[dict]:
    """실적자료 API 응답 → 분기별 PDF(첨부 중 .pdf 첫 번째)."""
    items = []
    for row in rows:
        m = _LGU_TITLE.search(row.get("titNm", ""))
        pdf = [f for f in row.get("atclApndFiles") or [] if f.get("apndFileNm", "").lower().endswith(".pdf")]
        if not m or not pdf:
            continue
        f = pdf[0]
        query = {"_local": "false", "policy": f["apndFilePlcyNm"], "filePath": f["apndFilePathCntn"],
                 "fileName": f["apndFileNm"], "fileOrginName": f["apndFileOcpyNm"]}
        site = _ymd(row.get("cmpyRfqAtclBaseDt")) or _ymd((row.get("dataInptDttm") or "").replace("-", ""))
        items.append({"period": f"{m.group(1)}Q{m.group(2)}",
                      "url": LGU_FILE + "?" + urllib.parse.urlencode(query),
                      "file_name": f["apndFileOcpyNm"],
                      "site_date": site,
                      "uploaded_date": _ymd(f["apndFileNm"])})   # 파일 이름이 올린 시각으로 시작한다
    return items


def list_lgu(years: range) -> list[dict]:
    items = []
    for y in years:
        query = urllib.parse.urlencode({"urcCmpyItduAtclKdCd": LGU_KIND, "cmpyItduAtclBasYear": y})
        items += parse_lgu(json.loads(_request(f"{LGU_LIST}?{query}")))
    return items


# ---------------------------------------------------------------- 케이티
KT_BASE = "https://corp.kt.com"
KT_LIST = "https://rdi.kt.com/corp/announcements/v1.0/achievements?langDivType=KOR"
_KT_DATE = re.compile(r"(\d{1,2})월\s*(\d{1,2})일")
_KT_FULL_DATE = re.compile(r"(20\d{2})\.\s*(\d{1,2})\.\s*(\d{1,2})")


def _kt_site_date(year: int, quarter: int, info: str | None) -> str | None:
    """'2022. 11. 8(화)'은 연도를 그대로 쓴다. '11월 10일(화) 오후 3시'처럼 연도가 없으면 발표 달이 분기 끝 달보다
    이르면 다음 해다(4분기 → 이듬해 2월)."""
    full = _KT_FULL_DATE.search(info or "")
    if full:
        return _iso(*full.groups())
    m = _KT_DATE.search(info or "")
    if not m:
        return None
    month = int(m.group(1))
    return _iso(year + (1 if month < quarter * 3 else 0), month, m.group(2))


def parse_kt(data: dict) -> list[dict]:
    """실적발표 API 응답(achPreList, 전체 연도) → 분기별 PDF(saveFilePath01 + saveFileNm01)."""
    items = []
    for row in (data.get("data") or {}).get("achPreList") or []:
        name, path = row.get("saveFileNm01"), row.get("saveFilePath01") or ""
        if not name or not row.get("yyInfo") or not row.get("qtrType"):
            continue
        year, quarter = int(row["yyInfo"]), int(row["qtrType"])
        url = urllib.parse.urljoin(KT_BASE + "/", path.rstrip("/") + "/" + name)
        items.append({"period": f"{year}Q{quarter}",
                      "url": _quote(url),
                      "file_name": row.get("upldFileNm01") or name,
                      "site_date": _kt_site_date(year, quarter, row.get("ptDateInfo")),
                      "uploaded_date": None})
    return items


def list_kt(years: range) -> list[dict]:
    return [i for i in parse_kt(json.loads(_request(KT_LIST))) if int(i["period"][:4]) in years]


# ---------------------------------------------------------------- 수집
CORPS: dict[str, tuple[str, Callable[[range], list[dict]]]] = {
    "00159023": ("SK텔레콤", list_skt),
    "00231363": ("LG유플러스", list_lgu),
    "00190321": ("케이티", list_kt),
}


def periods(start: str, end: str) -> list[str]:
    """'2021Q1'~'2026Q3' → 분기 목록."""
    (y0, q0), (y1, q1) = (map(int, p.split("Q")) for p in (start, end))
    return [f"{y}Q{q}" for y in range(y0, y1 + 1) for q in range(1, 5) if (y0, q0) <= (y, q) <= (y1, q1)]


def last_quarter(today: date) -> str:
    """오늘이 속한 분기의 바로 앞 분기. 실적발표는 분기가 끝난 뒤에 나온다."""
    q = (today.month - 1) // 3
    return f"{today.year}Q{q}" if q else f"{today.year - 1}Q4"


def _quarter_end(period: str) -> str:
    year, quarter = map(int, period.split("Q"))
    return _iso(year, quarter * 3, 30 if quarter in (2, 3) else 31)


def publication(item: dict, notice_dates: dict[str, dict],
                prelim_dates: dict[str, str] | None = None) -> tuple[str | None, str | None]:
    """발표일과 출처. IR 개최 공시의 개최일을 먼저 쓴다.
    공시가 없으면 회사 목록 날짜와 올린 날 중 늦은 날을 쓴다. 회사 목록 날짜는 틀린 경우가 있다
    (SKT 3Q21: '10월 11일'). 늦은 날을 쓰면 자료를 늦게 허용할 뿐, 기준 시점 전에 미래 자료가 섞이지 않는다.
    분기 끝 이전 날짜는 있을 수 없으므로 버린다. 둘 다 없으면 같은 분기 잠정실적 공정공시의 첫 접수일을 쓴다."""
    if item["period"] in notice_dates:
        return notice_dates[item["period"]]["event_date"], "dart_ir_notice"
    end = _quarter_end(item["period"])
    dates = [d for d in (item.get("site_date"), item.get("uploaded_date")) if d and d > end]
    if dates:
        return max(dates), "site"
    prelim = (prelim_dates or {}).get(item["period"])
    return (prelim, "dart_prelim") if prelim and prelim > end else (None, None)


def dated(pdf: Path) -> bool:
    meta = pdf.with_suffix(".json")
    return pdf.exists() and meta.exists() and bool(json.loads(meta.read_text(encoding="utf-8")).get("published_date"))


def collect(corp_code: str, start: str, end: str, raw_dir: Path = RAW_DIR, skip: set[str] | frozenset = frozenset()) -> dict:
    """회사 하나의 기간 안 실적발표 PDF를 받는다.
    반환: {"saved", "exists", "changed", "missing"} — changed/missing은 분기 목록."""
    corp_name, lister = CORPS[corp_code]
    wanted = [p for p in periods(start, end) if p not in skip]
    years = range(int(start[:4]), int(end[:4]) + 1)
    found: dict[str, dict] = {}
    for item in lister(years):
        if item["period"] in wanted:
            found.setdefault(item["period"], item)      # 같은 분기가 둘이면 목록의 첫 항목(최신 게시)
    notice_dates, prelim_dates = load_dates(corp_code, raw_dir), first_dates(corp_code, raw_dir)
    out_dir = raw_dir / SOURCE / corp_code
    stats: dict = {"saved": 0, "exists": 0, "changed": [], "redated": [], "missing": [p for p in wanted if p not in found]}
    for period in wanted:
        item = found.get(period)
        if not item:
            continue
        dest = out_dir / f"{period}.pdf"
        if dest.exists():
            old = json.loads(dest.with_suffix(".json").read_text(encoding="utf-8"))
            if old.get("date_source") == "admin_link":
                stats["exists"] += 1
                continue
            if old.get("url") != item["url"]:
                stats["changed"].append(period)
            stats["exists"] += 1
            if not old.get("published_date"):
                published, date_source = publication(item, notice_dates, prelim_dates)
                if published:
                    uploaded = old.get("uploaded_date")
                    write_json(dest.with_suffix(".json"), {**old, "published_date": published, "date_source": date_source,
                                                           "site_date": item.get("site_date"),
                                                           "reuploaded": bool(uploaded and uploaded > published)})
                    stats["redated"].append(period)
            continue
        raw = _request(item["url"])
        if not raw.startswith(b"%PDF"):
            raise ValueError(f"{corp_name} {period}: PDF가 아닌 응답 ({item['url']})")
        published, date_source = publication(item, notice_dates, prelim_dates)
        uploaded = item.get("uploaded_date")
        meta = {"corp_code": corp_code, "corp_name": corp_name, "fiscal_period": period,
                "published_date": published, "date_source": date_source, "site_date": item.get("site_date"),
                "uploaded_date": uploaded, "reuploaded": bool(published and uploaded and uploaded > published),
                "url": item["url"], "file_name": item["file_name"],
                "collected_date": date.today().isoformat(), "source": SOURCE}
        write_json(dest.with_suffix(".json"), meta)
        write_bytes(dest, raw)                          # PDF를 마지막에 쓴다: PDF가 있으면 .json도 있다
        stats["saved"] += 1
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("corp_codes", nargs="*", default=list(CORPS), help="OpenDART 고유번호 (기본: 3사)")
    parser.add_argument("--from", dest="start", default="2021Q1", help="시작 분기 (YYYYQn)")
    parser.add_argument("--to", dest="end", default=last_quarter(date.today()), help="끝 분기 (YYYYQn, 기본: 지난 분기)")
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR, help=f"저장 루트 (기본: {RAW_DIR})")
    args = parser.parse_args()
    for corp_code in args.corp_codes:
        if corp_code not in CORPS:
            print(corp_code, "실패: 지원하지 않는 회사")
            continue
        try:
            print(corp_code, CORPS[corp_code][0], collect(corp_code, args.start, args.end, args.raw_dir))
        except (OSError, ValueError) as e:              # 한 회사가 실패해도 다음 회사는 받는다
            print(corp_code, "실패:", e)


if __name__ == "__main__":
    main()
