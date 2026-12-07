"""리서치 목록 API 항목 → Report 변환, 기간 필터, 목록·상세 읽기. 네트워크에 나가지 않는다."""

from datetime import date

import pytest

from evaluation import reports as R
from evaluation.reports import (Window, allowed_pdf, in_window, list_items, llm_text, make_naver_source, parse_date,
                                parse_price, plain, prose, to_report)
from job_shell.jobs.pipeline import PipelineError

CODE = "017670"
WIN = Window(date(2026, 7, 1), date(2026, 9, 30))
PDF = "https://stock.pstatic.net/stock-research/company/57/20260930_company_1.pdf"


def item(nid: str, d: str, title: str = "제목", broker: str = "삼성증권", code: str = CODE, **extra) -> dict:
    return {"nid": nid, "title": title, "writeDate": d, "brokerName": broker, "itemCode": code,
            "content": "<p><strong>매수 유지</strong></p><p>요지&nbsp;문장</p>", "goalPrice": "115000", "opinionText": "Buy",
            **extra}


def test_parse_helpers():
    assert parse_date("2026-09-30") == date(2026, 9, 30)
    assert parse_date("2026. 11. 12.") == date(2026, 11, 12)
    assert parse_date("어제") is None and parse_date("2026-13-40") is None
    assert parse_price("140,000원") == 140000 and parse_price("140000") == 140000 and parse_price("") is None
    assert plain("<p>a&amp;b</p>\n<p> c </p>") == "a&b c"


def test_to_report_reads_fields():
    r = to_report(item("98074", "2026-08-07"), CODE)
    assert (r.nid, r.broker, r.published_date, r.target_price, r.opinion, r.lead, r.url) == \
        ("98074", "삼성증권", date(2026, 8, 7), 115000, "Buy", "매수 유지 요지 문장",
         "https://stock.naver.com/domestic/stock/017670/research/98074")
    assert to_report(item("x", "2026-08-07"), CODE) is None
    assert to_report(item("1", "날짜 없음"), CODE) is None
    assert to_report(item("1", "2026-08-07", code="030200"), CODE) is None
    bare = to_report({**item("2", "2026-08-07"), "goalPrice": "0", "opinionText": "", "brokerName": ""}, CODE)
    assert bare.target_price is None and bare.opinion is None and bare.broker == "증권사 미상"


def test_in_window_filters_dedupes_and_orders():
    items = [item("10", "2026-10-01"), item("9", "2026-09-30"), item("8", "2026-08-07"),
             item("8", "2026-08-07"), item("7", "2026-07-01"), item("6", "2026-06-30"), {"nid": ""}]
    got, unreadable = in_window(items, CODE, WIN)
    assert [r.nid for r in got] == ["9", "8", "7"] and unreadable == 1
    capped, _ = in_window(items, CODE, WIN, limit=2)
    assert [r.nid for r in capped] == ["9", "8"]


class FakeApi:
    def __init__(self, pages: list[list[dict]], details: dict[str, dict] | None = None):
        self.pages, self.details, self.urls = pages, details or {}, []

    def __call__(self, url: str):
        self.urls.append(url)
        if "?" in url:
            index = int(url.split("index=")[1].split("&")[0])
            return {"items": self.pages[index], "hasNext": index + 1 < len(self.pages)}
        return self.details[url.rsplit("/", 1)[-1]]


def test_list_items_pages_with_window_and_code():
    api = FakeApi([[item("9", "2026-09-30")], [item("8", "2026-08-07")]])
    assert [x["nid"] for x in list_items(api, CODE, WIN)] == ["9", "8"]
    assert "itemCodes=017670" in api.urls[0] and "startDate=2026-07-01" in api.urls[0] and "endDate=2026-09-30" in api.urls[0]


def test_source_reads_pdf_from_detail(monkeypatch):
    monkeypatch.setattr(R, "_pdf_text", lambda url, timeout: "본문" if url == PDF else "")
    api = FakeApi([[item("9", "2026-09-30"), item("8", "2026-08-07")]],
                  {"9": {"attachUrl": PDF}, "8": {"attachUrl": "https://evil.example.com/a.pdf"}})
    got = make_naver_source(api)(CODE, WIN)
    assert [(r.nid, r.has_pdf, r.text) for r in got.reports] == [("9", True, "본문"), ("8", False, "")]
    assert got.warnings == ["리포트 1건은 PDF 본문을 읽지 못해 요지만 썼습니다"]


def test_source_fails_when_list_unreadable():
    def broken(url):
        raise OSError("down")
    with pytest.raises(PipelineError):
        make_naver_source(broken)(CODE, WIN)
    with pytest.raises(PipelineError):
        make_naver_source(FakeApi([[{"nid": "", "title": ""}]]))(CODE, WIN)
    with pytest.raises(PipelineError):
        make_naver_source(lambda url: {"error": "x"})(CODE, WIN)


def test_allowed_pdf_host_only():
    assert allowed_pdf("https://stock.pstatic.net/stock-research/company/57/20261202_company_539092000.pdf")
    assert not allowed_pdf("http://stock.pstatic.net/a.pdf")
    assert not allowed_pdf("https://evil.example.com/a.pdf")
    assert not allowed_pdf("https://stock.pstatic.net/a.html") and not allowed_pdf(None)


def test_prose_keeps_sentences_and_drops_tables_and_notices():
    pages = [
        [(300, 0, "2Q26 영업이익은 판매수수료 증가로 시장 기대치를 밑돌았다. 하반기 회복이 관건이다."),
         (100, 0, "SK텔레콤 (017670) 정상화, 그 이상의 성장을 기대한다"),
         (500, 0, "매출액 4,400 4,500 4,600 영업이익 500 520 540"),
         (600, 0, "자료: 회사")],
        [(100, 0, "Compliance Notice 본 조사분석자료는 당사의 리서치센터가 신뢰할 수 있는 자료 및 정보로부터 얻은 것이다.")],
    ]
    assert prose(pages) == ("SK텔레콤 (017670) 정상화, 그 이상의 성장을 기대한다\n"
                            "2Q26 영업이익은 판매수수료 증가로 시장 기대치를 밑돌았다. 하반기 회복이 관건이다.")


def test_llm_text_joins_lead_and_body():
    r = to_report(item("5", "2026-08-07"), CODE)
    assert llm_text(r) == "매수 유지 요지 문장"
    r.text = "본문" * 3000
    assert llm_text(r).startswith("매수 유지 요지 문장\n본문") and len(llm_text(r)) == len("매수 유지 요지 문장\n") + 4000


def test_other_stock_is_skipped_but_unparseable_counts():
    got, unreadable = in_window([item("1", "2026-08-07", code="030200"), item("2", "2026-08-07"),
                                 item("3", "날짜 없음")], CODE, WIN)
    assert [r.nid for r in got] == ["2"] and unreadable == 1


def test_list_items_rejects_batch_without_objects():
    with pytest.raises(ValueError):
        list_items(lambda url: {"items": ["a", 1], "hasNext": False}, CODE, WIN)
    assert list_items(lambda url: {"items": [], "hasNext": False}, CODE, WIN) == []


def test_wrong_typed_fields_count_as_unreadable():
    got, unreadable = in_window([{**item("1", "2026-08-07"), "writeDate": 20260807}, item("2", "2026-08-07")], CODE, WIN)
    assert [r.nid for r in got] == ["2"] and unreadable == 1
