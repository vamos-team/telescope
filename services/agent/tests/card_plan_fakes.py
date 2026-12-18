"""카드 구성 시험의 가짜 retrieval·LLM(#615)."""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from job_shell.jobs.pipeline import DataVersionScope, JobContext

from analysis.retrieval import RetrievalError
from card_plan.llm import Reply, ToolCall

AS_OF = date(2025, 12, 31)
ARTICLE, LATE_ARTICLE = "0123456789abcdef", "fedcba9876543210"
LIVE_ARTICLE = "aaaaaaaaaaaaaaaa"   # 판에 없는 네이버 기사(#765)
LIVE_ITEM = {"title": "SKT 해킹 사고", "originallink": "https://www.yna.co.kr/view/1", "link": "https://n.news.naver.com/1",
             "pubDate": "Tue, 22 Apr 2025 09:00:00 +0900", "description": "유심 정보 유출"}
CTX = JobContext(job_id="j", as_of_date=AS_OF, allowed_document_version_ids=frozenset({"88", "89"}),
                 data_version=DataVersionScope(id=1, duckdb_path="x", embed="m@c"),
                 allowed_document_keys={"88": "ir:00159023:2025Q3@a", "89": "ir:00190321:2025Q3@b"})
ALLOWED = [
    {"document_id": "30", "document_version_id": "88", "doc_version": "ir:00159023:2025Q3@a", "company": "SKT",
     "published_date": "2025-11-06"},
    {"document_id": "31", "document_version_id": "89", "doc_version": "ir:00190321:2025Q3@b", "company": "KT",
     "published_date": "2025-11-07"},
]
IS_TABLE = "20251114000100:D310000"     # SKT 3분기 손익계산서
NOTE_TABLE = "20251114000100:D831150"   # SKT 3분기 기타영업비용 주석
LATE_TABLE = "20260310000100:D310000"   # 기준 시점 뒤 공시
KT_TABLE = "20251114000200:D310000"


def _table(table_id: str, company: str, rcept_date: str, rows: int = 6, cols: int = 2) -> dict[str, Any]:
    return {"table_id": table_id, "company": company, "title": "손익계산서", "note_no": None, "basis": "consolidated",
            "rcept_date": rcept_date, "period": "2025-09-30", "unit": "원",
            "cols": [{"c": i, "name": f"열{i}"} for i in range(cols)],
            "rows": [{"r": i, "label": f"행{i}", "concept": "c", "std_concept": None, "depth": 0, "path": "",
                      "values": [1.0] * cols} for i in range(rows)],
            "total_rows": rows, "truncated": False}


class FakeRetrieval:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def call(self, ctx: JobContext, tool: str, args: dict[str, Any], **_: Any) -> dict[str, Any]:
        self.calls.append((tool, args))
        if tool == "get_filing_table":
            tables = {IS_TABLE: _table(IS_TABLE, "SKT", "2025-11-14"), NOTE_TABLE: _table(NOTE_TABLE, "SKT", "2025-11-14"),
                      LATE_TABLE: _table(LATE_TABLE, "SKT", "2026-03-10"), KT_TABLE: _table(KT_TABLE, "KT", "2025-11-14")}
            if args["table_id"] not in tables:
                raise RetrievalError("TABLE_NOT_FOUND", {"code": "TABLE_NOT_FOUND", "message": "표를 찾을 수 없습니다."})
            return tables[args["table_id"]]
        if tool == "find_in_document":
            units = [{"unit_id": "p4", "title": "4쪽", "page": 4, "lines": ["사이버 침해사고 대응 비용"], "table_ids": []}]
            return {"document_version_id": args["document_version_id"], "keywords": args["keywords"],
                    "units": units if args["document_version_id"] == "88" else [], "truncated": False, "cite": ""}
        if tool == "search_filing_tables":
            return {"data_version_id": 1, "tables": [{"table_id": NOTE_TABLE, "company": "SKT", "title": "기타영업비용",
                                                      "rows": [{"r": 3, "label": "침해사고 대응 비용", "why": "직접 일치"}]}]}
        if tool == "search_news":
            arts = [{"article_id": ARTICLE, "title": "SKT 유심 해킹", "publisher": "신문", "published_date": "2025-05-02",
                     "url": None, "description": "요약", "image_url": None, "matched": 1, "cite": ""},
                    {"article_id": LATE_ARTICLE, "title": "과징금", "publisher": "신문", "published_date": "2026-01-05",
                     "url": None, "description": None, "image_url": None, "matched": 1, "cite": ""}]
            return {"data_version_id": 1, "articles": arts}
        if tool == "search_news_live":
            def live(article_id, day, item=LIVE_ITEM):
                return {"article_id": article_id, "title": f"기사 {article_id[:4]}", "publisher": "연합뉴스",
                        "published_date": day, "url": "https://www.yna.co.kr/view/1", "description": "유심 유출",
                        "cite": f"[news:{article_id}]", "item": item}
            # 판에도 있는 기사(ARTICLE), 원본이 빈 기사는 장부에 남지 않거나 판 기사로 처리된다
            return {"articles": [live(LIVE_ARTICLE, "2025-04-22"), live(ARTICLE, "2025-05-02"),
                                 live("bbbbbbbbbbbbbbbb", "2025-04-23", item={})]}
        return {}


def call(name: str, args: dict[str, Any], i: int = 0) -> ToolCall:
    return ToolCall(id=f"{name}-{i}", name=name, arguments=json.dumps(args, ensure_ascii=False))


class ScriptedLLM:
    """차례대로 답을 낸다. 받은 메시지·도구·tool_choice를 남긴다."""

    def __init__(self, replies: list[Reply]) -> None:
        self.replies = list(replies)
        self.seen: list[tuple[list[dict[str, Any]], list[str], str]] = []

    def __call__(self, messages, tools, tool_choice) -> Reply:
        self.seen.append(([dict(m) for m in messages], [t["function"]["name"] for t in tools], tool_choice))
        if not self.replies:
            return Reply(content="끝", tool_calls=[])
        return self.replies.pop(0)


class FakeInterpretLLM:
    def __init__(self, companies=("SKT",), about="none") -> None:
        self.companies = list(companies)
        self.about = about
        self.calls = 0

    def __call__(self, messages, schema):
        self.calls += 1
        return {"companies": self.companies, "periods": ["2025Q3"], "accounts": ["op_income"],
                "keywords": ["해킹"], "query": "SKT 해킹 영향", "about": self.about}
