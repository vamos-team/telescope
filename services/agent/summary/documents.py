"""공용 문서(IR·잠정실적)와 뉴스 카드를 근거 줄로 펼친다(#660, docs/ai/agent-summary.md 6장 ①).

- 공용 문서: 쪽(IR)·절(잠정실적) 하나가 근거 줄 하나다. cite는 `[doc:{documentVersionId}#{unitId}]`(화면이 그 쪽을 강조한다).
  글은 그 쪽 표의 행(열 이름·단위를 붙인 글)을 먼저, 문장을 뒤에 둔다. IR 문장·IR 표 행 만들기는 질문 생성(prediction)의
  `split_sentences`·`table_rows`를 그대로 쓴다. 애널리스트 Agent(#659)도 이 모듈을 가져다 쓴다.
- 뉴스: 기사 하나가 근거 줄 하나다. cite는 카드 `docId`의 기사 ID로 만든 `[news:{articleId}]`. 헤드라인 + 요약의 완결된 문장만 쓰고
  본문은 쓰지 않는다.
- 의견 표현(`summary.opinion`)이 든 문장과 표 행은 본문용 근거 줄에서 뺀다. 확인(④)의 의견 검사도 그대로 한다.
  뺀 문장(원인 설명·전망)은 문서마다 몇 개만 `opinions`로 따로 모아 인사이트에만 넘긴다(표 행은 넘기지 않는다).
  공용 문서의 가이던스 수치("2026년 매출 전망 17조원")는 회사가 적은 사실이라 남긴다. 뉴스는 남기지 않는다.
- 길이 상한은 코드 상수다. 넘으면 잘라 경고하고, 고른 문서 전체가 너무 길면 실패한다(expand).

자료 함수(`PublicDocSource`, `NewsSource`)는 주입한다. 운영은 retrieval MCP(`public_doc_source`, `news_source`)를 쓰고,
시험은 가짜 함수를 넣는다.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from analysis import companies
from analysis.retrieval import DOC_SKIP_CODES, RetrievalClient, RetrievalError
from analysis.sources import CardSkipped
from job_shell.jobs.pipeline import JobContext
from prediction.sources import split_sentences, table_rows

from summary.opinion import opinion

log = logging.getLogger(__name__)

# 길이 상한(agent-summary.md 6장 ①)
UNIT_CHARS = 1200      # 근거 줄(쪽·절) 하나의 글자
DOC_UNITS = 40         # 문서 하나에서 읽는 쪽·절 수
DOC_CHARS = 12000      # 문서 하나의 글자
DOC_TABLES = 20        # 문서 하나에서 여는 표 수
TABLE_ROWS = 40        # 표마다 행 수
TOTAL_TEXT_CHARS = 40000  # 고른 문서·뉴스 전체 글자(넘으면 실패). 인사이트에 넘기는 의견 문장도 센다
OPINIONS_PER_DOC = 3   # 문서(기사) 하나에서 인사이트에 넘기는 의견 문장 수

READ_FAILED = "DOC_READ_FAILED"
READ_FAILED_WARNING = "원문을 읽지 못한 문서 카드는 요약에서 뺐습니다."
TOO_LONG_MESSAGE = "고른 문서가 너무 깁니다. 문서 카드를 줄여 주세요."
NEWS_NO_FACT_WARNING = "사실 문장이 없는 뉴스 카드는 요약에서 뺐습니다."
NEWS_READ_FAILED = "NEWS_READ_FAILED"
NEWS_SKIP_CODES = ("NEWS_NOT_FOUND", "NEWS_UNAVAILABLE")
NEWS_SKIPPED_WARNING = "기사를 열지 못한 뉴스 카드는 요약에서 뺐습니다."
DOC_EMPTY_WARNING = "읽을 글이 없는 문서 카드는 요약에서 뺐습니다."
DART_WARNING = "공시 원문 카드는 아직 요약 근거로 쓰지 못해 뺐습니다."

# 문서 키 접두어(ingestion-worker loaders) → 근거 줄 source
PUBLIC_KINDS = {"ir": "IR", "prelim": "잠정실적"}
# 근거 줄의 묶음 순서(지침 3번): 공시·대시보드(0) → 업로드 문서 → IR → 잠정실적 → 뉴스. write가 이 순서로 넘긴다
ORDER = {"사내 자료": 1, "IR": 2, "잠정실적": 3, "뉴스": 4}
COMPANY_OF_CORP = {"00159023": "SKT", "00190321": "KT", "00231363": "LGU+"}
_ENDS = re.compile(r"[.!?。다]$")
# 근거가 아닌 쪽: 면책 고지·목차·표지. 쪽 제목이나 본문의 면책 문구로 가른다
# 제목 전체가 그 낱말이거나 그 낱말 뒤에 구분 기호(-, :, |, ·)가 올 때만 본다. "5G Coverage"·"Media & Contents" 같은 실적 쪽은 남긴다
NON_EVIDENCE_TITLE_RE = re.compile(
    r"^\s*(?:disclaimer|forward[- ]looking(?:\s+statements?)?|(?:table\s+of\s+)?contents|cover(?:\s+page)?|목차|표지|면책(?:\s*조항)?|유의\s*사항)"
    r"\s*(?:[-:|·].*)?$", re.I)
NON_EVIDENCE_TEXT_RE = re.compile(r"forward[- ]looking|예측정보|미래에\s*대한\s*예측", re.I)
# 문서 키 `ir:{고유번호}:{YYYYQn}`(ingestion-worker loaders/ir_documents.py)
_IR_KEY_RE = re.compile(r"ir:(\d{8}):(\d{4})Q([1-4])")


def public_title(card: dict[str, Any], doc: dict[str, Any]) -> str:
    """공용 문서 이름: 카드 제목, 없으면 문서 키의 회사·분기로 만든 이름(적재가 붙이는 IR 카드 제목과 같음)."""
    if card.get("title"):
        return str(card["title"])
    kind = public_kind(doc) or ""
    m = _IR_KEY_RE.match(str(doc.get("doc_version") or ""))
    company = (companies.names_by_code(COMPANY_OF_CORP).get(m.group(1)) if m else None) or doc.get("company") or ""
    if m:
        return f"{company} {m.group(2)}년 {m.group(3)}분기 실적발표".strip()
    return f"{company} {PUBLIC_KINDS.get(kind, '공용')} 자료({doc.get('published_date')} 발행)".strip()


def _eun(word: str) -> str:
    """'은'·'는' 중 앞말에 맞는 것."""
    last = word[-1:] or "가"
    return "은" if "가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 else "는"


def _non_evidence(unit: "DocUnit") -> bool:
    return bool(NON_EVIDENCE_TITLE_RE.match(unit.title) or NON_EVIDENCE_TEXT_RE.search(unit.text))


@dataclass(frozen=True)
class DocUnit:
    """공용 문서의 본문 단위(IR 쪽, 공시·잠정실적 절) 하나와 그 안의 표(`get_document_table` 응답)."""

    unit_id: str
    title: str
    text: str
    tables: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class PublicDoc:
    units: list[DocUnit]
    total_units: int        # 문서 전체 단위 수(앞 DOC_UNITS개만 읽는다)
    skipped_tables: int = 0  # 상한·기준 시점으로 열지 않은 표 수


@dataclass(frozen=True)
class NewsArticle:
    article_id: str
    title: str
    publisher: str | None
    published_date: date
    description: str | None
    corp_codes: tuple[str, ...] = ()


# (ctx, 허용 문서 한 건) → 문서 원문. 열 수 없으면 CardSkipped
PublicDocSource = Callable[[JobContext, dict[str, Any]], PublicDoc]
# (ctx, 기사 ID) → 기사. 없거나 기준 시점 뒤면 CardSkipped
NewsSource = Callable[[JobContext, str], NewsArticle]


def public_kind(doc: dict[str, Any]) -> str | None:
    """허용 문서의 `doc_version`(`문서 키@지문`) 접두어. 업로드 문서는 None."""
    version = doc.get("doc_version")
    return str(version).split(":", 1)[0] if version else None


def _facts(sentences: list[str], *, guidance: bool = False) -> tuple[list[str], list[str]]:
    """의견 표현이 든 문장(표 행)을 뺀 것과 뺀 것. guidance면 수치가 있는 가이던스 문장은 남긴다(공용 문서)."""
    kept = [s for s in sentences if not opinion(s, guidance=guidance)]
    return kept, [s for s in sentences if s not in kept]


def _fill(parts: list[str], limit: int) -> str:
    """원래 순서로 넣다가 상한을 넘기 전에 멈춘다."""
    out: list[str] = []
    size = 0
    for p in parts:
        if size + len(p) + 1 > limit:
            break
        out.append(p)
        size += len(p) + 1
    return " ".join(out)


@dataclass
class Expanded:
    lines: dict[str, dict[str, Any]]
    warnings: list[str]
    filtered: int = 0
    truncated: dict[str, Any] | None = None
    # 펼칠 때 뺀 의견 문장(원인 설명·전망). 본문에는 넘기지 않고 인사이트에만 넘긴다(cite → 문장, 문서마다 OPINIONS_PER_DOC개)
    opinions: dict[str, list[str]] = field(default_factory=dict)


def public_doc_lines(card: dict[str, Any], doc: dict[str, Any], body: PublicDoc, *, title: str, as_of: date) -> Expanded:
    """공용 문서 → 쪽(절)마다 근거 줄. 쪽 글 = 표 행(숫자 근거)을 먼저, 의견 문장을 뺀 본문 문장을 뒤에."""
    vid = str(doc["document_version_id"])
    source = PUBLIC_KINDS[public_kind(doc) or ""]
    published = str(doc["published_date"])
    lines: dict[str, dict[str, Any]] = {}
    opinions: dict[str, list[str]] = {}
    filtered = 0
    size = 0
    kept_units = 0
    cut_units = cut_rows = 0
    for unit in body.units[:DOC_UNITS]:
        if _non_evidence(unit):
            kept_units += 1  # 면책 고지·목차·표지는 읽었지만 근거로 내지 않는다
            continue
        tables = [t for t in unit.tables
                  if t.get("published_date") and date.fromisoformat(str(t["published_date"])) <= as_of]
        # 행 상한으로 빠진 행: retrieval이 max_rows로 자른 행(total_rows)과 여기서 자른 행
        cut_rows += sum(max(int(t.get("total_rows") or 0), len(t.get("rows") or [])) - min(len(t.get("rows") or []), TABLE_ROWS)
                        for t in tables)
        rows = [r.cite_text for t in tables
                for r in table_rows({**t, "rows": (t.get("rows") or [])[:TABLE_ROWS]})
                if r.cite_text != r.label]  # 값 없는 머리 행은 뺀다
        rows, dropped_rows = _facts(rows, guidance=True)
        sentences, dropped = _facts(split_sentences(unit.text), guidance=True)
        filtered += len(dropped) + len(dropped_rows)
        text = _fill(rows + sentences, UNIT_CHARS)
        if len(text) < len(" ".join(rows + sentences)):
            cut_units += 1
        if not text:
            kept_units += 1  # 표지·빈 쪽은 줄이 없어도 읽은 쪽이다
            continue
        if size + len(text) > DOC_CHARS:
            break
        size += len(text)
        kept_units += 1
        cite = f"[doc:{vid}#{unit.unit_id}]"
        lines[cite] = {
            "cite": cite, "cardId": card["id"], "source": source, "company": doc.get("company"), "tags": [],
            "label": f"{title} {unit.title}".strip(), "period": None, "value": None, "unit": None, "edited": False,
            "text": text, "publishedDate": published, "order": ORDER[source],
        }
        room = OPINIONS_PER_DOC - sum(map(len, opinions.values()))
        if dropped and room > 0:
            opinions[cite] = dropped[:room]
    warnings: list[str] = []
    if kept_units < body.total_units:
        warnings.append(f"{title}{_eun(title)} 길어 앞 {kept_units}개 쪽·절만 요약에 넣었습니다.")
    if cut_units:
        warnings.append(f"{title}의 쪽·절 {cut_units}개는 길어 앞부분만 넣었습니다.")
    if body.skipped_tables or cut_rows:
        parts = [f"표 {body.skipped_tables}개"] if body.skipped_tables else []
        parts += [f"표 행 {cut_rows}개"] if cut_rows else []
        warnings.append(f"{title}의 {'·'.join(parts)}{_eun(parts[-1])} 상한을 넘어 요약에 넣지 않았습니다.")
    truncated = None
    if warnings:
        truncated = {"cardId": card["id"], "keptUnits": kept_units, "totalUnits": body.total_units,
                     "cutUnits": cut_units, "skippedTables": body.skipped_tables, "cutRows": cut_rows}
    return Expanded(lines, warnings, filtered, truncated, opinions)


def news_line(card: dict[str, Any], article: NewsArticle) -> Expanded:
    """기사 → 근거 줄 하나. 헤드라인 + 요약의 완결된 문장(잘린 끝 문장은 버림). cite는 카드의 기사 ID로 만든다."""
    article_id = str(card["docId"]).removeprefix("news:")
    summary = split_sentences(article.description or "")
    if summary and (summary[-1].endswith(("…", "...")) or not _ENDS.search(summary[-1])):
        summary = summary[:-1]  # 요약 끝의 잘린 문장
    sentences, dropped = _facts([" ".join(article.title.split()), *summary])
    if not sentences:
        return Expanded({}, [NEWS_NO_FACT_WARNING], len(dropped))
    by_code = companies.names_by_code(COMPANY_OF_CORP)
    names = [c for code in article.corp_codes if (c := by_code.get(code))]
    cite = f"[news:{article_id}]"
    line = {
        "cite": cite, "cardId": card["id"], "source": "뉴스", "company": names[0] if len(names) == 1 else None,
        "tags": [], "label": f"{article.publisher or '언론'} 기사", "period": None, "value": None, "unit": None,
        "edited": False, "text": " ".join(sentences), "publishedDate": article.published_date.isoformat(),
        "order": ORDER["뉴스"],
    }
    return Expanded({cite: line}, [], len(dropped), opinions={cite: dropped[:OPINIONS_PER_DOC]} if dropped else {})


def public_doc_source(client: RetrievalClient) -> PublicDocSource:
    """retrieval MCP `list_document_units`·`get_document_unit`·`get_document_table`로 문서 앞 DOC_UNITS개 단위를 읽는다.
    범위(허용 문서 키·기준 시점·판)는 연결 헤더(`ctx.retrieval_scope_headers()`)로 retrieval이 강제한다."""

    # ponytail: 도구마다 연결을 새로 연다(쪽 40개면 수십 번). 느리면 한 세션으로 묶는다(prediction.retrieval.run)
    def read(ctx: JobContext, doc: dict[str, Any]) -> PublicDoc:
        vid = doc["document_version_id"]
        try:
            refs = client.call(ctx, "list_document_units", {"document_version_id": vid}).get("units") or []
            units: list[DocUnit] = []
            opened = skipped = 0
            for ref in refs[:DOC_UNITS]:
                u = client.call(ctx, "get_document_unit", {"document_version_id": vid, "unit_id": ref["unit_id"]})
                tables = []
                for tid in [t for t in u.get("table_ids") or [] if "#" in t]:
                    if opened >= DOC_TABLES:
                        skipped += 1
                        continue
                    try:
                        tables.append(client.call(ctx, "get_document_table", {"table_id": tid, "max_rows": TABLE_ROWS}))
                        opened += 1
                    except RetrievalError as e:
                        if e.code not in ("TABLE_NOT_FOUND", "DOCUMENT_NOT_ALLOWED"):
                            raise
                        skipped += 1
                units.append(DocUnit(unit_id=u["unit_id"], title=u.get("title") or "", text=u.get("text") or "",
                                     tables=tables))
        except RetrievalError as e:
            if e.code in DOC_SKIP_CODES:
                raise CardSkipped(e.code) from None
            log.warning("공용 문서 %s를 읽지 못했습니다(작업 %s): %s", vid, ctx.job_id, e.code)
            raise CardSkipped(READ_FAILED) from None
        except Exception:  # 연결 실패, 시간 초과. 그 카드만 건너뛴다(요약 전체를 실패시키지 않음)
            log.warning("공용 문서 %s를 읽지 못했습니다(작업 %s)", vid, ctx.job_id, exc_info=True)
            raise CardSkipped(READ_FAILED) from None
        return PublicDoc(units=units, total_units=len(refs), skipped_tables=skipped)

    return read


def news_source(client: RetrievalClient) -> NewsSource:
    """retrieval MCP `get_news_articles`로 기사 하나를 연다. 별칭·기준 시점·판은 retrieval이 연결 헤더로 강제한다.
    없거나 기준 시점 뒤 기사(`missing`, NEWS_NOT_FOUND)·뉴스 없는 판(NEWS_UNAVAILABLE)·읽기 실패는 그 카드만 건너뛴다.
    본문(`body_text`)은 받아도 쓰지 않는다(외부 LLM에 보내지 않음)."""

    def read(ctx: JobContext, article_id: str) -> NewsArticle:
        try:
            got = client.call(ctx, "get_news_articles", {"article_ids": [article_id]})
        except RetrievalError as e:
            if e.code not in NEWS_SKIP_CODES:
                log.warning("기사 %s를 읽지 못했습니다(작업 %s): %s", article_id, ctx.job_id, e.code)
            raise CardSkipped(e.code if e.code in NEWS_SKIP_CODES else NEWS_READ_FAILED) from None
        except Exception:  # 연결 실패, 시간 초과. 그 카드만 건너뛴다
            log.warning("기사 %s를 읽지 못했습니다(작업 %s)", article_id, ctx.job_id, exc_info=True)
            raise CardSkipped(NEWS_READ_FAILED) from None
        if not got.get("articles"):  # missing에 요청 ID가 있다
            raise CardSkipped("NEWS_NOT_FOUND")
        a = got["articles"][0]
        return NewsArticle(article_id=a["article_id"], title=a["title"], publisher=a.get("publisher"),
                           published_date=date.fromisoformat(a["published_date"]), description=a.get("description"),
                           corp_codes=tuple(a.get("corp_codes") or ()))

    return read
