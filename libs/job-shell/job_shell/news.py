"""네이버 뉴스 실시간 검색과 기사 고르기 내부 경로(#686·#687). 계약은 docs/backend/ai-contract.md 2.21.

작업 큐를 거치지 않는 동기 호출이다. 네이버 키와 원본 폴더가 있는 ingestion-worker에서만 동작한다. 수집기 코드
(`collectors.news_live`)는 ai 담당이고, 이 모듈은 데이터 적재(`jobs/datasync.py`)와 같이 그 함수를 실행할 때 불러 부르는
연결만 한다. 수집기가 없는 서버(agent)는 `501`로 답한다.
"""

import logging
import urllib.error
from datetime import date
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from pydantic.alias_generators import to_camel

from job_shell.auth import verify_internal_api_key
from job_shell.jobs.datasync import _accepts_keyword

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/internal/v1/news", dependencies=[Depends(verify_internal_api_key)])

NOT_SUPPORTED_MESSAGE = "이 서버는 뉴스 실시간 검색을 맡지 않습니다."
NO_CREDENTIALS_MESSAGE = "네이버 뉴스 키가 없어 실시간 검색을 할 수 없습니다."
SEARCH_FAILED_MESSAGE = "네이버 뉴스 검색에 실패했습니다. 잠시 후 다시 시도해 주세요."
PIN_FAILED_MESSAGE = "고른 기사를 저장하지 못했습니다. 잠시 후 다시 시도해 주세요."

CorpCode = Annotated[str, StringConstraints(pattern=r"^\d{8}$")]

# 고른 기사 원본에서 파서(`parsers.news.selected_item`)가 글자로 읽는 칸. 값이 있으면 글자여야 한다
ITEM_TEXT_FIELDS = ("title", "description", "summary", "pubDate", "publishedAt", "originallink", "url", "link")


class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class LiveCompany(CamelModel):
    """research가 회사 표에서 보낸 회사 정보(#913). 있으면 수집 설정(`news_sources.json`)에 없는 회사도 받는다."""

    short_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class LiveSearchRequest(CamelModel):
    """실시간 검색 요청. 결과는 저장하지 않는다.

    `sort`는 네이버 정렬이다(`date` 최신순, `sim` 관련도순, #733). 네이버는 기간 인자가 없어 과거 기사는 관련도순으로 찾는다.
    `as_of_date`를 주면 발행일(KST 날짜)이 그 이하인 기사만 돌려준다(서버 강제, #733·#735). 발행일을 알 수 없는 기사는 뺀다.
    """

    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    corp_code: CorpCode
    display: int = Field(default=30, ge=1, le=50)
    sort: Literal["date", "sim"] = "date"
    as_of_date: date | None = None
    company: LiveCompany | None = None


class ThumbnailsRequest(CamelModel):
    """실시간 검색 결과 썸네일 조회 요청(#820·#821). 검색이 돌려준 기사 주소만 넘긴다. 저장하지 않는다."""

    urls: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2048)]] = Field(
        min_length=1, max_length=50)


class LookupRequest(CamelModel):
    """고른 기사 읽기 요청(#758). `as_of_date`를 주면 발행일이 그보다 뒤인 기사는 `missing`이다(서버 강제)."""

    article_ids: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]] = Field(
        min_length=1, max_length=50)
    as_of_date: date | None = None


class PinRequest(CamelModel):
    """기사 고르기 요청. `item`은 실시간 검색이 돌려준 네이버 원본 항목 그대로다."""

    corp_code: CorpCode
    query: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] = ""
    item: dict[str, Any]
    company: LiveCompany | None = None

    @field_validator("item")
    @classmethod
    def _item_fields_are_text(cls, item: dict[str, Any]) -> dict[str, Any]:
        """원본을 저장하기 전에 파서가 읽는 칸이 글자인지 본다. 아니면 422로 거절해 잘못된 원본이 남아 다음 뉴스 재생성을 깨지
        않게 한다. 수집기가 받는 `raw` 감싸기도 그 안쪽 항목을 같은 기준으로 본다."""
        inner = item.get("raw")
        if inner is not None and not isinstance(inner, dict):
            raise ValueError("item.raw는 네이버 원본 항목(객체)이어야 합니다")
        target = inner or item
        bad = [k for k in ITEM_TEXT_FIELDS if target.get(k) is not None and not isinstance(target[k], str)]
        if bad:
            raise ValueError(f"item의 {', '.join(bad)} 값은 글자여야 합니다")
        return item


def _collectors():
    """수집기 모듈을 불러온다. 없으면(agent 서버) 501."""
    try:
        from collectors import naver_news, news_live
    except ImportError as e:
        raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail=NOT_SUPPORTED_MESSAGE) from e
    return naver_news, news_live


def _news_loader():
    """적재 모듈의 뉴스 쪽을 불러온다(고른 기사 읽기, #758). 없으면(agent 서버) 501."""
    try:
        from loaders import news as news_loader
    except ImportError as e:
        raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail=NOT_SUPPORTED_MESSAGE) from e
    return news_loader


def _company_arg(fn, company: LiveCompany | None) -> dict[str, Any]:
    """수집기 함수가 `company` 인자를 받을 때만 회사 정보를 넘긴다(#913). 받지 않는 예전 수집기면 지금처럼 수집 설정으로
    회사를 확인한다(적재 요청의 `company=`와 같은 방식)."""
    if company is None or not _accepts_keyword(fn, "company"):
        return {}
    return {"company": {"short_name": company.short_name, "name": company.name}}


def _raw_dir(request: Request) -> Path:
    """적재 원본 폴더(`DATASYNC_DATA_DIR/raw`). 원본 폴더가 없는 서버는 501."""
    data_dir = request.app.state.settings.datasync_data_dir
    if not data_dir:
        raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail=NOT_SUPPORTED_MESSAGE)
    return Path(data_dir) / "raw"


def _known_corp(corp_code: str, company: LiveCompany | None = None) -> None:
    """뉴스 수집 대상 회사인지. 아니면 422. research가 회사 정보(#913)를 보냈으면 회사 표로 확인한 회사라 받는다."""
    if company is not None:
        return
    try:
        from parsers import news as parse
    except ImportError as e:
        raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail=NOT_SUPPORTED_MESSAGE) from e
    if corp_code not in parse.sources()["corps"]:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="뉴스 수집 대상 회사가 아닙니다.")


@router.post("/live-search")
def live_search(body: LiveSearchRequest) -> dict[str, Any]:
    """네이버 뉴스를 그 자리에서 찾아 목록 언론사 기사만 문서 카드 모양으로 돌려준다(저장 안 함).
    카드마다 고르기에 넘길 네이버 원본 항목을 `item`에 싣는다. 키가 없으면 503, 네이버 호출이 실패하면 502."""
    naver_news, news_live = _collectors()
    company = _company_arg(news_live.search, body.company)
    _known_corp(body.corp_code, body.company if company else None)
    if naver_news.credentials() is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=NO_CREDENTIALS_MESSAGE)
    try:
        cards = news_live.search(body.query, body.corp_code, display=body.display, sort=body.sort, **company)
    except (naver_news.NaverNewsError, urllib.error.URLError, OSError, ValueError) as e:
        logger.warning("네이버 실시간 검색 실패: corp=%s (%s)", body.corp_code, type(e).__name__)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=SEARCH_FAILED_MESSAGE) from e
    if body.as_of_date is not None:
        cards = [c for c in cards if _published_on_or_before(c.get("date"), body.as_of_date)]
    items = []
    for c in cards:
        card = {k: v for k, v in c.items() if k != "raw"}
        card["item"] = c.get("raw") or {}
        items.append(card)
    return {"items": items}


def _published_on_or_before(day: Any, as_of: date) -> bool:
    """카드 발행일(`YYYY-MM-DD`, KST)이 기준 시점 이하인지. 비었거나 읽을 수 없으면 거짓(기준 시점을 확인할 수 없는 기사는 뺀다)."""
    try:
        return date.fromisoformat(str(day)) <= as_of
    except ValueError:
        return False


@router.post("/live-thumbnails")
def live_thumbnails(body: ThumbnailsRequest, request: Request) -> dict[str, Any]:
    """실시간 검색 결과 기사 주소에서 썸네일을 찾아 `{url, imageUrl|null}`로 돌려준다(#820·#821). 저장하지 않는다.
    검색이 돌려준 뒤 화면이 따로 부른다(검색 응답을 늦추지 않으려고 분리). 수집기는 목록 언론사 기사 주소만 받아 오고
    (SSRF 방어) 아무 주소나 대신 받아 오지 않는다. 목록 밖·못 받은 주소는 `imageUrl`이 `null`이다. 원본 폴더가 없는
    서버는 501. 요청 주소 순서를 지키고 같은 주소는 한 번만 답한다."""
    _, news_live = _collectors()
    raw_dir = _raw_dir(request)
    urls = list(dict.fromkeys(body.urls))  # 중복 제거, 순서 유지
    found = news_live.thumbnails(urls, raw_dir)
    return {"items": [{"url": u, "imageUrl": found.get(u)} for u in urls]}


@router.post("/pins")
def pin(body: PinRequest, request: Request) -> dict[str, Any]:
    """고른 기사의 네이버 원본을 적재 원본 폴더(`DATASYNC_DATA_DIR/raw`)에 저장하고 원문 페이지를 받는다. 판에는 다음 적재
    배치에서 들어간다. 원본 폴더가 없는 서버는 501, 회사·주소·언론사가 맞지 않으면 422, 저장 실패는 502.

    응답의 `publishedDate`는 수집기가 고를 때 원본에 고정한 발행일(KST 날짜)이다(#758, #761: 처음 고를 때의 원문 페이지 시각,
    없으면 네이버 `pubDate`. 다시 골라도 처음 값 유지). 적재·고른 기사 읽기도 같은 값을 쓴다. 알 수 없으면 `null`이다.
    부르는 쪽은 이 값으로 기준 시점을 확인한다."""
    _, news_live = _collectors()
    company = _company_arg(news_live.pin, body.company)
    _known_corp(body.corp_code, body.company if company else None)
    raw_dir = _raw_dir(request)
    try:
        result = news_live.pin(body.item, body.corp_code, body.query, raw_dir=raw_dir, **company)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(e)) from e
    except (urllib.error.URLError, OSError) as e:
        logger.warning("고른 기사 저장 실패: corp=%s (%s)", body.corp_code, type(e).__name__)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=PIN_FAILED_MESSAGE) from e
    return {"articleId": result["articleId"], "selectedFile": result["selectedFile"], "page": result.get("page"),
            "publishedDate": result.get("publishedDate")}


@router.post("/pins/lookup")
def lookup_pins(body: LookupRequest, request: Request) -> dict[str, Any]:
    """고른 기사 읽기(#758). 판에 들어가기 전의 고른 기사를 판과 같은 칸(snake_case, retrieval `get_news_articles`와 같음)으로
    돌려준다. 고른 적 없는 ID·발행일을 알 수 없는 기사·`asOfDate`보다 뒤인 기사는 `missing`이다. 원본 폴더·적재 모듈이 없는
    서버는 501."""
    raw_dir = _raw_dir(request)
    news_loader = _news_loader()
    articles, missing = news_loader.selected_articles(raw_dir, body.article_ids, body.as_of_date)
    return {"articles": articles, "missing": missing}
