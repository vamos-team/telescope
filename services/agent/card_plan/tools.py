"""② 도구 호출 루프가 LLM에 주는 조회 도구와 그 실행(설계 6장 ②).

- retrieval 도구는 `RetrievalClient.call`로 부른다. 범위(기준 시점·판·허용 문서)는 ctx의 연결 헤더로만 간다(K4).
  LLM이 넣는 인자는 범위를 바꾸지 못한다.
- 허용 문서 목록(`list_documents`)과 대시보드 패널 목록(`list_dashboard_panels`)은 payload와 코드의 목록에서 답한다.
- 도구 오류는 작업을 실패시키지 않고 `{"error": ...}`로 LLM에 돌려준다. LLM이 다른 인자나 다른 도구로 이어 간다.
- 도구 결과에 나온 표 ID·문서 번호·패널 ID는 조회 기록(`Ledger`)에 남긴다. 배치안 확인(verify)이 이 기록과 대조한다.
- 결과가 길면 `MAX_RESULT_CHARS`에서 자른다. 숫자는 retrieval 값 그대로다(단위 변환은 하지 않는다).
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable
from datetime import date
from typing import Any

from job_shell.jobs.pipeline import JobContext

from analysis import companies as request_companies
from analysis.retrieval import RetrievalClient, RetrievalError
from analysis.sources import Chunk
from card_plan.models import RETRIEVAL_COMPANY, Interpretation, Ledger, SeenArticle, SeenLiveArticle, SeenTable

log = logging.getLogger(__name__)

MAX_RESULT_CHARS = 12000
DEFAULT_TABLE_ROWS = 120
SEARCH_TOP_K = 8
# 작업 하나에서 부를 수 있는 네이버 검색 수(#735 L3). retrieval은 여러 Pod로 돌아 작업별로 셀 수 없어 여기서 센다
MAX_LIVE_CALLS = 2
LIVE_LIMIT = 10
CORP_CODES = {"SKT": "00159023", "KT": "00190321", "LGU+": "00231363", "SKB": "00243988"}

# MVP 대시보드 패널(docs/frontend/canvas-cards.md D30, research CardPlanCheck.DASH_PANELS). 회사 패널은 SKT 연결 기준이다
PANEL_COMPANY = "SKT"
PANELS: dict[str, str] = {
    "plq_rev": "SKT 분기 매출", "plq_op": "SKT 분기 영업이익", "plq_opm": "SKT 분기 영업이익률",
    "pl_rev": "SKT 연간 매출", "pl_op": "SKT 연간 영업이익", "pl_opm": "SKT 연간 영업이익률",
    "kpis": "SKT 주요 지표", "bs_le": "SKT 부채·자본", "bs_dr": "SKT 부채비율", "bs_cur": "SKT 유동자산·유동부채",
    "cf_act": "SKT 활동별 현금흐름", "cf_fcf": "SKT 잉여현금흐름", "capex": "SKT CapEx·유형자산 감가상각비",
    "capex_ratio": "SKT CapEx/감가상각비 비율", "peer_opm": "영업이익률 3사 비교",
}
PEER_PANEL = "peer_opm"

_IR_KEY = re.compile(r"^ir:(\d{8}):(\d{4}Q[1-4])@")
_DART_KEY = re.compile(r"^dart:(\d{14})@")

# 문서 검색(임베딩) 자료 함수: (ctx, 질의, 회사, 문서 버전 목록) → 조각. analysis.retrieval.document_search와 같다
Search = Callable[[JobContext, str, str | None, list[str] | None], list[Chunk]]


def _fn(name: str, description: str, properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "properties": properties, "required": required, "additionalProperties": False}}}


_STR = {"type": "string"}
_INT = {"type": "integer"}
_COMPANY = {"type": "string", "enum": list(CORP_CODES), "description": "회사"}


def _corp(company: str) -> str:
    """회사 이름 → DART 고유번호. 지금 4곳과 요청의 새 회사(#917)."""
    return request_companies.codes_by_name(CORP_CODES)[company]


def _with_companies(spec: dict[str, Any]) -> dict[str, Any]:
    """도구 설명의 회사 선택지에 요청의 켜진 새 회사(#917)를 더한다. 새 회사가 없으면 설명을 그대로 돌려준다."""
    names = request_companies.names(tuple(CORP_CODES))
    if len(names) == len(CORP_CODES):
        return spec
    props = spec["function"]["parameters"]["properties"]
    if "company" not in props:
        return spec
    return {**spec, "function": {**spec["function"], "parameters": {
        **spec["function"]["parameters"], "properties": {**props, "company": {**_COMPANY, "enum": list(names)}}}}}
_DOC_ID = {"type": "string", "description": "문서 버전 번호(list_documents의 document_version_id)"}

SUBMIT = "submit_plan"
SUBMIT_SPEC = _fn(SUBMIT, (
    "캔버스에 올릴 배치안을 내고 작업을 마칩니다. 한 번만 부릅니다. 카드의 ID는 이번에 도구 결과에서 받은 값만 씁니다: "
    "표 카드는 get_filing_table로 읽은 표의 table_id와 그 표의 행 번호 r·열 번호 c, 문서 카드는 내용을 읽은 문서의 "
    "document_id, 시각화 카드는 list_dashboard_panels의 panel, 뉴스 카드는 search_news(있으면 search_news_live)의 article_id. 비교 카드(compare)는 "
    "같은 배치안의 표 카드 key 2개 이상을 sources에 넣습니다. 연결(links)은 근거 관계를 잇습니다: 문서 → 그 문서가 설명하는 표나 "
    "비교 카드, 원인 표 → 결과 표. 뉴스 카드에는 연결을 만들지 않습니다."),
    {"cards": {"type": "array", "items": {"type": "object", "properties": {
        "key": {"type": "string", "description": "배치안 안에서 유일한 임시 키. 예 p1"},
        "kind": {"type": "string", "enum": ["table", "doc", "dash", "compare", "news"]},
        "table_id": _STR, "rows": {"type": "array", "items": _INT}, "cols": {"type": "array", "items": _INT},
        "document_id": _STR, "panel": _STR, "article_id": _STR, "sources": {"type": "array", "items": _STR},
        "reason": {"type": "string", "description": "이 카드가 질문과 왜 관련 있는지 한두 문장, 200자 이하. 도구 결과에 없는 숫자는 쓰지 않는다"},
    }, "required": ["key", "kind", "reason"]}},
     "links": {"type": "array", "items": {"type": "object", "properties": {"source": _STR, "target": _STR},
                                          "required": ["source", "target"]}}},
    ["cards", "links"])

TABLE_SPECS = [
    _fn("search_filing_tables", "공시 재무제표와 주석 표에서 계정 이름이 낱말과 맞는 행을 찾습니다. 회사 이름을 함께 넣으면 그 회사로 좁힙니다. "
        "예: 'SKT 기타영업비용', 'SKT 과징금', 'SKT 충당부채'. 표 내용은 get_filing_table로 읽습니다.",
        {"q": _STR, "limit": _INT}, ["q"]),
    _fn("get_filing_table", "공시 표 하나를 읽습니다(재무제표·주석 표). 값은 원 단위 원본 그대로이고 단위는 unit에 있습니다. "
        "열(cols)마다 기간이 있고 행(rows)마다 행 번호 r, 계정 이름, 값이 있습니다. 표 카드는 이렇게 읽은 표만 올릴 수 있습니다.",
        {"table_id": {"type": "string", "description": "'{접수번호}:{표 코드}' 모양"}, "max_rows": _INT}, ["table_id"]),
    _fn("list_note_tables", "공시 하나에서 주석 번호로 주석 표를 찾습니다. 재무제표 행이나 본문에 나온 주석 번호를 따라가 근거 표를 열 때 씁니다. "
        "source가 xbrl이면 get_filing_table, doc이면 get_document_table로 읽습니다.",
        {"rcept_no": {"type": "string", "description": "접수번호 14자리(표 번호의 ':' 앞)"},
         "note_no": {"type": "string", "description": "예 '19', '15-1'"},
         "basis": {"type": "string", "enum": ["연결", "별도"]}}, ["rcept_no", "note_no", "basis"]),
    _fn("query_financials", "회사의 표준 계정 값을 분기별로 받습니다(원 단위). 계정 키: revenue, op_income, pretax_income, net_income, cogs, sga, "
        "depreciation, interest_expense, ppe_depreciation, ocf, investing_cf, financing_cf, capex, total_assets, total_liabilities, "
        "total_equity, current_assets, current_liabilities, cash, ppe, borrowings. 값마다 근거 표 cite '[표번호#r행c열]'이 붙습니다.",
        {"company": _COMPANY, "accounts": {"type": "array", "items": _STR},
         "basis": {"type": "string", "enum": ["consolidated", "separate"]}, "max_quarters": _INT,
         "cumulative": {"type": "boolean"}}, ["company", "accounts"]),
    _fn("list_dashboard_panels", "캔버스에 올릴 수 있는 시각화(대시보드) 패널 목록을 봅니다. 회사 패널은 SKT 연결 기준입니다.", {}, []),
]
DOC_SPECS = [
    _fn("list_documents", "이번 작업에서 쓸 수 있는 공용 문서(IR 자료, 공시 원문) 목록을 봅니다. 기준 시점 이전 문서만 있습니다.",
        {"company": _COMPANY, "kind": {"type": "string", "enum": ["IR", "DART"]}}, []),
    _fn("find_in_document", "문서 하나의 본문에서 낱말이 나오는 곳을 찾습니다. 뜻이 비슷한 말은 찾지 못하므로 같은 뜻의 낱말을 여러 개 넣습니다 "
        "(예: '해킹', '침해', '사이버', '유심', '보상', '과징금'). '자료에 없다'고 하기 전에 이 도구로 확인합니다.",
        {"document_version_id": _DOC_ID, "keywords": {"type": "array", "items": _STR}},
        ["document_version_id", "keywords"]),
    _fn("list_document_units", "문서의 본문 단위 목차를 봅니다. 공시는 절(s12), IR은 쪽(p3) 단위입니다.",
        {"document_version_id": _DOC_ID}, ["document_version_id"]),
    _fn("get_document_unit", "본문 단위 하나를 읽습니다. 본문의 표 자리에는 표 번호만 있어 table_ids의 '#'이 있는 번호는 get_document_table, "
        "없는 번호는 get_filing_table로 엽니다. 길면 next_start_char를 start_char에 넣어 이어 읽습니다.",
        {"document_version_id": _DOC_ID, "unit_id": _STR, "start_char": _INT}, ["document_version_id", "unit_id"]),
    _fn("get_document_table", "공시 원문이나 IR 자료 안의 표 하나를 글자 그대로 읽습니다. 계산에는 get_filing_table 값이 더 안전합니다. "
        "이 표는 표 카드로 올릴 수 없고, 그 문서를 문서 카드로 올립니다.",
        {"table_id": {"type": "string", "description": "'{문서 키}#t{번호}' 모양"}, "max_rows": _INT}, ["table_id"]),
    _fn("search_document_tables", "회사의 공용 문서 원문 표에서 낱말이 든 행을 찾습니다(글자 일치). 사건 낱말로 비용 내역 표 등을 찾을 때 씁니다.",
        {"company": _COMPANY, "keywords": {"type": "array", "items": _STR}, "limit": _INT}, ["company", "keywords"]),
    _fn("search_news", "회사 뉴스 제목·요약에서 낱말을 찾습니다. 사건 시기와 낱말을 알아내는 데 씁니다. 사건이나 배경을 직접 다룬 "
        "기사는 뉴스 카드(article_id)로 올릴 수 있습니다. 공시 표·문서가 같은 내용을 보여 주면 그것을 먼저 고릅니다.",
        {"company": _COMPANY, "keywords": {"type": "array", "items": _STR}, "date_from": _STR}, ["company", "keywords"]),
]
LIVE_SPEC = _fn("search_news_live", "네이버 뉴스에서 회사 기사를 찾습니다(판 밖). search_news에 사건을 직접 다룬 기사가 없거나 부족할 "
                "때만 씁니다. 작업당 2번까지입니다. 검색어는 회사명과 사건 낱말 1~2개로 짧게 씁니다(예: 'SKT 해킹'). 낱말을 많이 넣거나 "
                "기간·숫자를 넣으면 결과가 줄거나 엇나갑니다. 글자 검색이라 첫 결과가 부족하면 두 번째는 다른 낱말로 찾습니다"
                "(예: 'SK텔레콤 유심 유출'). 관련도순이라 사건과 무관한 옛 기사도 "
                "섞이므로 제목·요약에 회사와 사건이 함께 나오는 기사만 고릅니다. 사건을 직접 다룬 기사는 뉴스 카드(article_id)로 "
                "올릴 수 있습니다.",
                {"company": _COMPANY, "query": {"type": "string", "description": "검색어 1~100자"},
                 "sort": {"type": "string", "enum": ["sim", "date"], "description": "sim 관련도순(기본, 과거 사건), date 최신순"}},
                ["company", "query"])
SEARCH_SPEC = _fn("search_documents", "공용 문서에서 질의 문장과 뜻이 가까운 조각을 찾습니다. 어느 문서에 사건이 적혔는지 모를 때 먼저 씁니다.",
                  {"query": _STR, "company": _COMPANY}, ["query"])


def _doc_kind(doc_version: str) -> str:
    return "IR" if doc_version.startswith("ir:") else "DART"


def _doc_title(d: dict[str, Any]) -> str:
    v = d.get("doc_version") or ""
    company = d.get("company") or ""
    if m := _IR_KEY.match(v):
        return f"{company} IR 자료 {m[2]}".strip()
    if m := _DART_KEY.match(v):
        return f"{company} 공시 원문 (접수번호 {m[1]})".strip()
    return d.get("title") or f"{company} {'IR 자료' if _doc_kind(v) == 'IR' else '공시 원문'}".strip()


def _clip(body: Any) -> str:
    text = json.dumps(body, ensure_ascii=False, default=str)
    if len(text) <= MAX_RESULT_CHARS:
        return text
    return text[:MAX_RESULT_CHARS] + f' …(결과가 길어 {MAX_RESULT_CHARS}자에서 잘랐습니다. 범위를 좁혀 다시 부르세요)'


def _company(name: str | None) -> str | None:
    return RETRIEVAL_COMPANY.get(name or "", name) if name else None


class Toolbox:
    """도구 하나를 실행하고 결과 글을 돌려준다. 조회 기록을 함께 남긴다."""

    def __init__(self, ctx: JobContext, payload: dict[str, Any], client: RetrievalClient, interp: Interpretation,
                 search: Search | None = None, live_news: bool = False) -> None:
        self.ctx = ctx
        self.interp = interp
        self.client = client
        self.search = search
        self.ledger = Ledger()
        self.tool_counts: dict[str, int] = {}
        self.tool_seconds: dict[str, float] = {}
        docs = [d for d in payload.get("allowed_documents") or [] if d.get("document_version_id") is not None]
        self.docs = {str(d["document_version_id"]): d for d in docs}
        self.doc_of_version = {v: str(d["document_id"]) for v, d in self.docs.items() if d.get("document_id") is not None}
        self.has_version = ctx.data_version is not None
        self.can_search = search is not None and self.has_version and bool(ctx.data_version.embed) and bool(self.docs)
        # 네이버 검색(#765)은 설정으로 켠다. 뉴스 카드는 판이 있을 때만 남으므로(research도 같음) 판이 있을 때만 준다
        self.live_news = live_news and self.has_version

    def specs(self) -> list[dict[str, Any]]:
        specs = list(DOC_SPECS)
        if self.can_search:
            specs.insert(1, SEARCH_SPEC)
        if self.has_version:
            specs = TABLE_SPECS + specs
        else:
            # 판이 없으면 공시 표·시각화·원문 표·뉴스 도구를 주지 않는다(retrieval도 거절한다)
            specs = [s for s in specs if s["function"]["name"] not in {"get_document_table", "search_document_tables",
                                                                        "search_news"}]
        if self.live_news:
            specs.append(LIVE_SPEC)
        return [_with_companies(s) for s in specs] + [SUBMIT_SPEC]

    def run(self, name: str, raw_args: str) -> str:
        try:
            args = json.loads(raw_args or "{}")
            if not isinstance(args, dict):
                raise ValueError
        except ValueError:
            return _clip({"error": "BAD_ARGUMENTS", "message": "인자가 JSON 객체가 아닙니다."})
        handler = getattr(self, f"_t_{name}", None)
        allowed = {s["function"]["name"] for s in self.specs()}
        if handler is None or name not in allowed or name == SUBMIT:
            return _clip({"error": "UNKNOWN_TOOL", "message": f"쓸 수 없는 도구입니다: {name}"})
        self.ledger.calls += 1
        started = time.perf_counter()
        try:
            return _clip(handler(args))
        except RetrievalError as e:
            return _clip({"error": e.code, "message": e.body.get("message"), "detail": e.body.get("errors")})
        except (KeyError, TypeError, ValueError) as e:
            return _clip({"error": "BAD_ARGUMENTS", "message": f"인자가 맞지 않습니다: {e}"})
        except Exception as e:  # 시간 초과·연결 오류: 작업을 멈추지 않고 LLM에 알린다
            log.warning("카드 구성 도구 %s 실패(작업 %s): %s", name, self.ctx.job_id, type(e).__name__)
            return _clip({"error": "UNAVAILABLE", "message": "조회하지 못했습니다. 다른 도구나 인자로 이어 가세요."})
        finally:
            self.tool_counts[name] = self.tool_counts.get(name, 0) + 1
            self.tool_seconds[name] = self.tool_seconds.get(name, 0.0) + time.perf_counter() - started

    # ---- retrieval 도구 ----

    def _call(self, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        return self.client.call(self.ctx, tool, args)

    def _seen_doc_version(self, version_id: Any) -> None:
        doc_id = self.doc_of_version.get(str(version_id))
        if doc_id is not None:
            self.ledger.docs.add(doc_id)

    def _t_search_filing_tables(self, a: dict[str, Any]) -> Any:
        return self._call("search_filing_tables", {"q": str(a["q"]), "limit": int(a.get("limit") or 8)})

    def _t_get_filing_table(self, a: dict[str, Any]) -> Any:
        t = self._call("get_filing_table", {"table_id": str(a["table_id"]),
                                            "max_rows": int(a.get("max_rows") or DEFAULT_TABLE_ROWS)})
        self.ledger.tables[t["table_id"]] = SeenTable(
            table_id=t["table_id"], company=_company(t.get("company")), rcept_date=date.fromisoformat(t["rcept_date"]),
            n_rows=int(t["total_rows"]), n_cols=len(t.get("cols") or []))
        # 계산에 필요 없는 개념 ID·경로는 빼서 글을 줄인다
        return {"table_id": t["table_id"], "company": t.get("company"), "title": t.get("title"),
                "note_no": t.get("note_no"), "basis": t.get("basis"), "rcept_date": t.get("rcept_date"),
                "period": t.get("period"), "unit": t.get("unit"),
                "cols": [{"c": c["c"], "name": c["name"]} for c in t.get("cols") or []],
                "rows": [{"r": r["r"], "label": r["label"], "depth": r.get("depth"), "values": r.get("values")}
                         for r in t.get("rows") or []],
                "total_rows": t.get("total_rows"), "truncated": t.get("truncated")}

    def _t_list_note_tables(self, a: dict[str, Any]) -> Any:
        return self._call("list_note_tables", {"rcept_no": str(a["rcept_no"]), "note_no": str(a["note_no"]),
                                               "basis": str(a["basis"])})

    def _t_query_financials(self, a: dict[str, Any]) -> Any:
        args: dict[str, Any] = {"corp_code": _corp(a["company"]), "accounts": list(a["accounts"]),
                                "basis": a.get("basis") or "consolidated", "cumulative": bool(a.get("cumulative", False)),
                                "compact": True}
        if a.get("max_quarters"):
            args["max_quarters"] = int(a["max_quarters"])
        return self._call("query_financials", args)

    def _t_list_dashboard_panels(self, a: dict[str, Any]) -> Any:
        panels = [{"panel": p, "title": t} for p, t in PANELS.items()
                  if p == PEER_PANEL or PANEL_COMPANY in self.interp.companies]
        self.ledger.panels.update(p["panel"] for p in panels)
        return {"panels": panels,
                "note": "회사 패널은 SKT 연결 기준이라 질문에 SKT가 있을 때만 나옵니다. peer_opm은 3사 비교입니다."}

    def _t_list_documents(self, a: dict[str, Any]) -> Any:
        out = []
        for v, d in self.docs.items():
            kind = _doc_kind(d.get("doc_version") or "")
            if a.get("company") and d.get("company") != a["company"]:
                continue
            if a.get("kind") and kind != a["kind"]:
                continue
            out.append({"document_id": str(d.get("document_id")), "document_version_id": v, "kind": kind,
                        "company": d.get("company"), "title": _doc_title(d), "published_date": d.get("published_date")})
        out.sort(key=lambda x: str(x["published_date"] or ""), reverse=True)
        return {"documents": out}

    def _t_find_in_document(self, a: dict[str, Any]) -> Any:
        got = self._call("find_in_document", {"document_version_id": str(a["document_version_id"]),
                                              "keywords": [str(k) for k in a["keywords"]]})
        if got.get("units"):
            self._seen_doc_version(a["document_version_id"])
        return got

    def _t_list_document_units(self, a: dict[str, Any]) -> Any:
        return self._call("list_document_units", {"document_version_id": str(a["document_version_id"])})

    def _t_get_document_unit(self, a: dict[str, Any]) -> Any:
        args = {"document_version_id": str(a["document_version_id"]), "unit_id": str(a["unit_id"])}
        if a.get("start_char"):
            args["start_char"] = int(a["start_char"])
        got = self._call("get_document_unit", args)
        self._seen_doc_version(a["document_version_id"])
        return got

    def _t_get_document_table(self, a: dict[str, Any]) -> Any:
        args: dict[str, Any] = {"table_id": str(a["table_id"])}
        if a.get("max_rows"):
            args["max_rows"] = int(a["max_rows"])
        t = self._call("get_document_table", args)
        self._seen_doc_version(t.get("document_version_id"))
        return {k: t.get(k) for k in ("table_id", "document_version_id", "doc_type", "period", "published_date", "page",
                                      "section_path", "title", "unit", "origin", "rows", "total_rows", "truncated")}

    def _t_search_document_tables(self, a: dict[str, Any]) -> Any:
        got = self._call("search_document_tables", {"corp_code": _corp(a["company"]),
                                                    "keywords": [str(k) for k in a["keywords"]][:5],
                                                    "limit": int(a.get("limit") or 5)})
        for t in got.get("tables") or []:
            self._seen_doc_version(t.get("document_version_id"))
        return got

    def _t_search_news(self, a: dict[str, Any]) -> Any:
        args: dict[str, Any] = {"corp_code": _corp(a["company"]), "keywords": [str(k) for k in a["keywords"]],
                                "limit": 10}
        if a.get("date_from"):
            args["date_from"] = str(a["date_from"])
        got = self._call("search_news", args)
        for art in (got.get("articles") or []) if isinstance(got, dict) else []:
            try:
                published = date.fromisoformat(str(art["published_date"])[:10])
            except (KeyError, ValueError):
                continue
            self.ledger.news[str(art["article_id"])] = SeenArticle(str(art["article_id"]), a["company"], published)
        return got

    def _t_search_news_live(self, a: dict[str, Any]) -> Any:
        if self.ledger.live_calls >= MAX_LIVE_CALLS:
            return {"error": "LIVE_SEARCH_LIMIT",
                    "message": f"네이버 검색은 작업당 {MAX_LIVE_CALLS}번까지입니다. 받은 결과로 이어 가세요."}
        args = {"corp_code": _corp(a["company"]), "query": str(a["query"]), "sort": a.get("sort") or "sim",
                "limit": LIVE_LIMIT}
        # 인자가 맞는 호출만 센다. 네이버를 부르지 못해 실패한 호출(NEWS_LIVE_UNAVAILABLE 등)도 센다
        self.ledger.live_calls += 1
        got = self._call("search_news_live", args)
        shown = []
        for art in (got.get("articles") or []) if isinstance(got, dict) else []:
            item = art.get("item")
            try:
                published = date.fromisoformat(str(art["published_date"])[:10])
                article_id = str(art["article_id"])
            except (KeyError, ValueError):
                continue
            if not isinstance(item, dict) or not item:
                continue
            self.ledger.live[article_id] = SeenLiveArticle(article_id, a["company"], published, item)
            # item(네이버 원본)은 코드가 결과 카드에 싣는다. LLM에는 고르는 데 필요한 칸만 보여 글을 줄인다
            shown.append({k: art.get(k) for k in ("article_id", "title", "publisher", "published_date", "description")})
        return {"articles": shown, "live_calls_left": MAX_LIVE_CALLS - self.ledger.live_calls}

    def _t_search_documents(self, a: dict[str, Any]) -> Any:
        assert self.search is not None
        chunks = self.search(self.ctx, str(a["query"]), a.get("company"), None)
        hits = []
        for ch in chunks:
            hits.append({"document_version_id": ch.document_version_id,
                         "document_id": self.doc_of_version.get(ch.document_version_id), "title": ch.title,
                         "company": _company(ch.company), "published_date": ch.published_date.isoformat(),
                         "text": ch.text})
        # 조각 글은 문서 내용이라 조회 기록에 남긴다
        for h in hits:
            self._seen_doc_version(h["document_version_id"])
        return {"hits": hits}
