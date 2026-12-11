"""뉴스 기사 낱말 조회. 적재(ingestion-worker loaders/news.py)가 판 DuckDB의 news 스키마에 넣는다.

뉴스는 임베딩하지 않는다. 낱말은 글자 그대로 찾는다(LIKE가 아니라 instr이라 %·_가 와일드카드가 아니다).
- agent용 search_news: 회사와 기준 시점으로 거르고, 제목·요약에 낱말이 하나라도 있는 기사. 본문은 찾지 않는다.
- 화면용 screen_search·screen_article(#611): 낱말이 모두 제목·요약·본문 중 한 곳에 있는 기사, 기사 하나 열기.
명세: docs/ai/api-spec.md 3.9, docs/ai/news-market-loading.md 6장, docs/ai/agent-card-plan.md 8장.
"""
from __future__ import annotations

import json
from datetime import date
from typing import Any

from errors import InvalidQuery, NewsNotFound, NewsUnavailable
from stores.companies import SCREEN_COMPANIES, Companies

MAX_KEYWORDS = 10
MAX_LIMIT = 30
MAX_ARTICLES = 50
DESCRIPTION_CHARS = 300


def search_news(cur, corp_code: str, keywords: list[str], as_of: date,
                date_from: date | None = None, limit: int = 10) -> list[dict[str, Any]]:
    """낱말이 비면 낱말 조건 없이 그 회사의 최근 기사를 발행 최신순으로 준다(matched는 0)."""
    words = list(dict.fromkeys(w.strip() for w in keywords if w and w.strip()))
    if len(words) > MAX_KEYWORDS:
        raise InvalidQuery(f"낱말은 {MAX_KEYWORDS}개까지입니다.")
    limit = max(1, min(int(limit), MAX_LIMIT))
    hits = " + ".join(
        "CAST(instr(lower(a.title || ' ' || coalesce(a.description, '')), lower(?)) > 0 AS INTEGER)" for _ in words) or "0"
    only_matched = "WHERE matched > 0" if words else ""
    sql = f"""
        SELECT * FROM (
            SELECT a.article_id, a.title, a.publisher, a.published_date, a.published_at, a.url, a.description,
                   a.image_url, ({hits}) AS matched
            FROM news.article a JOIN news.article_corp c ON c.article_id = a.article_id
            WHERE c.corp_code = ? AND a.published_date <= ? AND (? IS NULL OR a.published_date >= ?)
        ) {only_matched}
        ORDER BY matched DESC, published_at DESC, article_id
        LIMIT ?
    """
    rows = cur.execute(sql, [*words, corp_code, as_of, date_from, date_from, limit]).fetchall()
    return [{
        "article_id": aid, "title": title, "publisher": publisher, "published_date": day.isoformat(),
        "url": url, "description": desc[:DESCRIPTION_CHARS] if desc else None, "image_url": image,
        "matched": matched, "cite": f"[news:{aid}]",
    } for aid, title, publisher, day, _at, url, desc, image, matched in rows]


# ---- 화면용 조회(#611, docs/ai/api-spec.md 3.9) ----------------------------------------------------------------

# 화면 회사 이름(frontend api-spec 5.1 company)은 stores.companies.SCREEN_COMPANIES(재무 응답과 달리 SKB).
# 판의 대상 회사 표(#904)에만 있는 회사는 Companies.screen_name으로 정한다
SCREEN_CORP_CODES: dict[str, str] = {name: code for code, name in SCREEN_COMPANIES.items()}
# 검색어 속 회사 이름(소문자) → 화면 회사 이름. backend PublicDocumentListService의 회사 낱말과 같다.
QUERY_COMPANIES: dict[str, str] = {
    "skt": "SKT", "sk텔레콤": "SKT", "skb": "SKB", "sk브로드밴드": "SKB", "kt": "KT", "케이티": "KT",
    "lgu+": "LGU+", "lgu": "LGU+", "lg유플러스": "LGU+", "유플러스": "LGU+",
}
PUBLISHER_GROUPS = ("daily", "broadcast", "cable", "wire", "economy", "it")
SCREEN_MAX_WORDS = 10
# 낱말을 찾는 곳. why에는 먼저 걸린 곳 하나만 적는다.
_FIELDS = (("제목", "a.title"), ("요약", "a.description"), ("본문", "a.body_text"))


def has_news(cur) -> bool:
    """판에 news 스키마(#322 적재)가 있는지. 없으면 화면 조회가 NEWS_UNAVAILABLE이다."""
    row = cur.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema = 'news' "
                      "AND table_name IN ('article', 'article_corp', 'article_alias', 'article_source')").fetchone()
    return bool(row and row[0] == 4)


def _require_news(cur) -> None:
    if not has_news(cur):
        raise NewsUnavailable("이 데이터 판에는 뉴스가 없습니다.")


def parse_query(q: str | None, extra: dict[str, str] | None = None) -> tuple[list[str], list[str]]:
    """검색어를 회사(화면 이름)와 낱말(소문자)로 나눈다. 회사 이름은 낱말에서 뺀다.
    `extra`(소문자 낱말 → 화면 이름)는 판의 대상 회사 표에만 있는 회사(#904)를 찾을 때 고정 낱말에 더한다."""
    companies: list[str] = []
    words: list[str] = []
    table = {**(extra or {}), **QUERY_COMPANIES}
    for w in (q or "").strip().lower().replace("lg u+", "lgu+").split():
        if w in table:
            companies.append(table[w])
        else:
            words.append(w)
    return list(dict.fromkeys(companies)), list(dict.fromkeys(words))


def _utc(value) -> str | None:
    """적재는 시간대 없는 UTC로 저장한다. 화면 계약은 UTC ISO-8601(Z)이다."""
    return value.strftime("%Y-%m-%dT%H:%M:%SZ") if value is not None else None


def _company_label(corp_codes: list[str], matched: list[str], companies: Companies | None = None) -> str:
    """걸린 회사가 하나면 그 회사, 여럿이면 검색에 쓴 회사 중 첫 회사, 검색 회사가 없으면 '3사'."""
    names = [(companies or Companies()).screen_name(c) for c in corp_codes]
    if len(names) == 1:
        return names[0]
    hit = next((m for m in matched if m in names), None)
    return hit or "3사"


def screen_doc(article_id: str, corp_codes: list[str], publisher: str, published_date: date, title: str,
               description: str | None, url: str | None, google_link: str | None, image_url: str | None,
               matched: list[str] | None = None, companies: Companies | None = None) -> dict[str, Any]:
    """화면 Doc 모양(frontend api-spec 5.1). id는 news:{articleId}. `companies`는 이 판의 회사 목록(#904)."""
    return {
        "id": f"news:{article_id}", "kind": "news", "company": _company_label(corp_codes, matched or [], companies),
        "title": title, "publisher": publisher, "date": published_date.isoformat(), "summary": description,
        "figures": [], "url": url or google_link or "", "tags": [], "uploaded": False, "img": image_url,
    }


def screen_search(cur, *, q: str | None, companies: list[str] | None, date_from: date | None, date_to: date | None,
                  publisher_groups: list[str] | None, as_of: date | None, limit: int, offset: int
                  ) -> tuple[list[dict[str, Any]], int]:
    """화면 뉴스 검색. 낱말은 모두 제목·요약·본문 중 한 곳에 있어야 한다(글자 그대로). 발행 최신순.

    회사는 company 목록과 검색어 속 회사를 모두 만족해야 한다(둘 다 있으면 겹치는 회사만).
    """
    _require_news(cur)
    co = Companies.of(cur)  # 이 판의 대상 회사 표(#904). 없으면 고정 목록
    q_companies, words = parse_query(q, co.extra_words(screen=True))
    if len(words) > SCREEN_MAX_WORDS:
        raise InvalidQuery(f"낱말은 {SCREEN_MAX_WORDS}개까지입니다.")
    where = ["(? IS NULL OR a.published_date <= ?)", "(? IS NULL OR a.published_date >= ?)",
             "(? IS NULL OR a.published_date <= ?)"]
    params: list[Any] = [as_of, as_of, date_from, date_from, date_to, date_to]
    for names in (companies or [], q_companies):
        if names:
            codes = []
            for n in names:
                code = co.screen_code_of(n)
                if code is None:
                    raise InvalidQuery(f"알 수 없는 회사입니다: {n}")
                codes.append(code)
            where.append("EXISTS (SELECT 1 FROM news.article_corp c WHERE c.article_id = a.article_id "
                         f"AND c.corp_code IN ({', '.join('?' * len(codes))}))")
            params += codes
    if publisher_groups:
        where.append(f"a.publisher_group IN ({', '.join('?' * len(publisher_groups))})")
        params += publisher_groups
    for word in words:   # 낱말은 이미 소문자다. 칸마다 같은 낱말을 넣는다
        where.append("(" + " OR ".join(f"instr(lower(coalesce({col}, '')), ?) > 0" for _, col in _FIELDS) + ")")
        params += [word] * len(_FIELDS)
    cond = " AND ".join(where)
    total = cur.execute(f"SELECT count(*) FROM news.article a WHERE {cond}", params).fetchone()[0]
    rows = cur.execute(f"""
        SELECT a.article_id, a.publisher, a.published_at, a.published_date, a.title, a.description, a.body_text,
               a.url, a.google_link, a.image_url,
               (SELECT list(c.corp_code ORDER BY c.corp_code) FROM news.article_corp c WHERE c.article_id = a.article_id)
        FROM news.article a WHERE {cond}
        ORDER BY a.published_at DESC, a.article_id
        LIMIT ? OFFSET ?
    """, [*params, limit, offset]).fetchall()
    filtered = companies or []
    out = []
    for aid, publisher, at, day, title, desc, body, url, google, image, corps in rows:
        corps = list(corps or [])
        why = [f"회사 {name}" for name in q_companies]
        for w in words:
            # DB와 Python의 소문자 규칙이 다를 때만 기본값(본문)
            where_hit = next((label for label, text in (("제목", title), ("요약", desc), ("본문", body))
                              if text and w in text.lower()), "본문")
            why.append(f"{where_hit}: {w}")
        out.append({
            "doc": screen_doc(aid, corps, publisher, day, title, desc, url, google, image, [*q_companies, *filtered],
                              co),
            "why": " · ".join(why), "publishedAt": _utc(at), "hasBody": bool(body),
        })
    return out, int(total)


def screen_article(cur, article_id: str, as_of: date | None) -> dict[str, Any]:
    """기사 하나의 원문 필드 전체. 없으면 별칭(news.article_alias)으로 한 번 더 찾는다. 응답 ID는 새 ID다."""
    _require_news(cur)
    row = _resolve_article(cur, article_id, as_of)
    if row is None:
        raise NewsNotFound("기사를 찾을 수 없습니다.", articleId=article_id)
    aid = row["article_id"]
    corps = cur.execute("SELECT corp_code, queries FROM news.article_corp WHERE article_id = ? ORDER BY corp_code",
                        [aid]).fetchall()
    sources = cur.execute("""
        SELECT source, query, raw_file, raw_index, title_raw, pub_raw, collected_at FROM news.article_source
        WHERE article_id = ? ORDER BY collected_at NULLS LAST, raw_file, raw_index
    """, [aid]).fetchall()
    return {
        "doc": screen_doc(aid, [c for c, _ in corps], row["publisher"], row["published_date"], row["title"],
                          row["description"], row["url"], row["google_link"], row["image_url"],
                          companies=Companies.of(cur)),
        "bodyText": row["body_text"], "author": row["author"], "publishedAt": _utc(row["published_at"]),
        "modifiedAt": _utc(row["modified_at"]), "naverLink": row["naver_link"], "googleLink": row["google_link"],
        "pageStatus": row["page_status"], "pageTitle": row["page_title"], "pageDescription": row["page_description"],
        "siteName": row["site_name"], "canonicalUrl": row["canonical_url"], "finalUrl": row["final_url"],
        "corps": [{"corpCode": c, "queries": _queries(qs)} for c, qs in corps],
        "sources": [{"source": s, "query": qy, "rawFile": f, "rawIndex": i, "titleRaw": t, "pubRaw": p,
                     "collectedAt": _utc(at)} for s, qy, f, i, t, p, at in sources],
    }


def _resolve_article(cur, article_id: str, as_of: date | None) -> dict[str, Any] | None:
    """ID로 기사 행을 찾는다. 없으면 별칭으로 한 번 더 찾고, 기준 시점 뒤 기사는 없는 것으로 친다."""
    row = _article_row(cur, article_id)
    if row is None:
        alias = cur.execute("SELECT article_id FROM news.article_alias WHERE alias_id = ?", [article_id]).fetchone()
        row = _article_row(cur, alias[0]) if alias else None
    if row is None or (as_of is not None and row["published_date"] > as_of):
        return None
    return row


def articles_by_ids(cur, article_ids: list[str], as_of: date | None) -> tuple[list[dict[str, Any]], list[str]]:
    """에이전트용 기사 여러 개 읽기. (기사들, 못 찾은 ID들). 못 찾은 것은 없는 기사·기준 시점 뒤 기사다.
    같은 기사로 풀리는 ID(별칭 포함)는 한 번만 주고, 그 기사를 가리킨 요청 ID는 `requested_ids`에 요청 순서대로 모두 담는다.
    기사 ID와 cite는 새 ID다(옛 ID로 만든 카드와 이어 붙일 때는 `requested_ids`를 쓴다)."""
    _require_news(cur)
    ids = list(dict.fromkeys(i.strip() for i in article_ids if i and i.strip()))
    if not ids:
        raise InvalidQuery("기사 ID가 1개 이상 필요합니다.")
    if len(ids) > MAX_ARTICLES:
        raise InvalidQuery(f"기사 ID는 {MAX_ARTICLES}개까지입니다.")
    found: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    for asked in ids:
        row = _resolve_article(cur, asked, as_of)
        if row is None:
            missing.append(asked)
            continue
        aid = row["article_id"]
        if aid in found:
            found[aid]["requested_ids"].append(asked)
            continue
        corps = cur.execute("SELECT corp_code FROM news.article_corp WHERE article_id = ? ORDER BY corp_code",
                            [aid]).fetchall()
        found[aid] = {
            "article_id": aid, "title": row["title"], "publisher": row["publisher"],
            "published_date": row["published_date"].isoformat(), "url": row["url"],
            "description": row["description"], "body_text": row["body_text"],
            "corp_codes": [c for (c,) in corps], "cite": f"[news:{aid}]", "requested_ids": [asked],
        }
    return list(found.values()), missing


_ARTICLE_COLS = ("article_id", "url", "publisher", "published_at", "published_date", "modified_at", "title",
                 "description", "body_text", "image_url", "author", "naver_link", "google_link", "page_status",
                 "page_title", "page_description", "site_name", "canonical_url", "final_url")


def _article_row(cur, article_id: str) -> dict[str, Any] | None:
    row = cur.execute(f"SELECT {', '.join(_ARTICLE_COLS)} FROM news.article WHERE article_id = ?",
                      [article_id]).fetchone()
    return dict(zip(_ARTICLE_COLS, row)) if row else None


def _queries(raw: str | None) -> list[str]:
    """article_corp.queries는 적재가 JSON 배열 문자열로 넣는다. 읽지 못하면 빈 목록."""
    try:
        value = json.loads(raw or "[]")
    except ValueError:
        return []
    return [q for q in value if isinstance(q, str)] if isinstance(value, list) else []
