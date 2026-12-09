"""ANALYSIS 그래프 시험. retrieval과 LLM은 가짜 함수로 넣는다(설계 문서 10장)."""

import copy
import json
from dataclasses import replace
from datetime import date

import pytest
from job_shell.jobs.models import JobType
from job_shell.jobs.pipeline import DataVersionScope, JobContext, PipelineError
from job_shell.jobs.results import check_result

from analysis import make_analysis_pipeline
from analysis.nodes.expand import NO_EMBED_WARNING, NO_PUBLIC_DOC_WARNING
from analysis.nodes.search import search as search_node
from analysis.sources import Chunk, DocFigure, DocInfo, SearchDeadlineExceeded, Sources, TableCell
from analysis.state import DEADLINE_WARNING

AS_OF = date(2026, 6, 30)
TAGS = ({"tag": "da", "name": "감가상각비"}, {"tag": "capex", "name": "설비투자"}, {"tag": "ai_dc", "name": "AI 데이터센터"})

ALLOWED = [
    {"document_id": "ir-1q26", "document_version_id": "41", "role": "EVIDENCE", "company": "SKT", "published_date": "2026-05-08"},
    {"document_id": "int-capex", "document_version_id": "52", "role": "EVIDENCE", "company": "SKT", "published_date": "2026-02-10"},
    {"document_id": "news-aidc", "document_version_id": "60", "role": "EVIDENCE", "company": "SKT", "published_date": "2026-05-02"},
]

PAYLOAD = {
    "analysis_run_id": "run-1",
    "user_input": "AI DC 투자 회수 기간을 중점으로 봐 주세요",
    "data_version": {"id": 3, "duckdb_path": "data/v3.duckdb"},
    "allowed_documents": ALLOWED,
    "canvas": {
        "canvas_id": 5, "last_seq": 120, "quarter": "2026년 2분기",
        "cards": [
            {"id": "t1", "kind": "table", "tableId": "SKT_2026Q1_is", "rows": [7], "cols": [0, 1], "vcol": 0, "edits": {}},
            {"id": "d7", "kind": "doc", "docId": "ir-1q26"},
            {"id": "d8", "kind": "doc", "docId": "int-capex"},
            {"id": "d9", "kind": "doc", "docId": "news-later"},
            {"id": "x1", "kind": "dash", "panel": "p1"},
            {"id": "a12", "kind": "memo", "text": "AI DC 감가상각 증가분은 하반기부터 반영될 것 같음. 회수 기간 근거 보강 필요", "createdBy": 7},
        ],
        "links": [{"id": "l1", "source": "a12", "target": "d8", "memo": None},
                  {"id": "l2", "source": "t1", "target": "d7", "memo": None}],
    },
}

CELLS = [
    TableCell(row=7, col=0, label="감가상각비", tag="da", company="SKT", period="2026Q1", value=905_200, unit="백만원",
              basis="연결", published_date=date(2026, 5, 15)),
    TableCell(row=7, col=1, label="감가상각비", tag="da", company="SKT", period="2025Q1", value=951_000, unit="백만원",
              basis="연결", published_date=date(2025, 5, 15)),
    # 기준 시점 이후 분기라 줄을 만들지 않는다
    TableCell(row=7, col=2, label="감가상각비", tag="da", company="SKT", period="2026Q3", value=1, unit="백만원",
              published_date=date(2026, 6, 1)),
]

DOCS = {
    "ir-1q26": DocInfo(title="1Q26 실적발표 — 설비투자와 가이던스", source="IR", company="SKT",
                       summary="감가상각비는 투자 사이클 종료로 감소 추세. 연간 CapEx 가이던스는 유지.", tags=["da", "capex"],
                       figures=[DocFigure(label="1Q26 CapEx", value=4_120, unit="억원", period="2026Q1")]),
    "int-capex": DocInfo(title="2026 망·AI DC 설비투자 예산안 요약", source="사내 자료", company="SKT",
                         summary="AI DC 투자로 연간 감가상각비가 약 450억 늘어날 것으로 추정.", tags=["da", "ai_dc"]),
}

RETRY_QUERY = "SKT AI 데이터센터 가동 개시 일정"


class FakeSources:
    def __init__(self):
        self.searches: list[tuple[str, str | None, list[str] | None]] = []

    def tables(self, ctx, data_version, card):
        return CELLS

    def doc_card(self, ctx, doc, card):
        return DOCS.get(doc["document_id"])

    def search(self, ctx, query, company, versions):
        self.searches.append((query, company, versions))
        chunks = [
            # 기준 시점 이후 발행 · 허용 문서 밖: 버린다
            Chunk(document_version_id="60", title="AI DC 가동", source="뉴스", company="SKT", text="미래 기사",
                  published_date=date(2026, 7, 1)),
            Chunk(document_version_id="99", title="허용 밖", source="뉴스", company="SKT", text="허용 밖 문서",
                  published_date=date(2026, 5, 1)),
            # 허용 문서지만 공용 문서(keys)가 아닌 올린 자료: 검색 근거로 쓰지 않는다
            Chunk(document_version_id="52", title="올린 자료", source="사내 자료", company="SKT", text="올린 자료 조각",
                  published_date=date(2026, 2, 10)),
        ]
        if query == RETRY_QUERY:
            chunks.append(Chunk(document_version_id="60", title="SKT, AI DC 하반기 가동", source="뉴스", company="SKT",
                                text="SKT는 AI 데이터센터를 하반기에 가동한다고 밝혔다.", published_date=date(2026, 5, 2),
                                tags=["ai_dc"]))
        return chunks

    def build(self):
        return Sources(tables=self.tables, doc_card=self.doc_card, search=self.search, tags=TAGS)


def step_of(messages) -> str:
    head = messages[0]["content"]
    for step, mark in (("extract", "# 단계: 메모 분류"), ("judge", "# 단계: 판정"), ("write", "# 단계: 총평"),
                       ("estimate", "# 단계: 분해추정")):
        if mark in head:
            return step
    raise AssertionError("알 수 없는 단계")


class FakeLLM:
    """단계별 응답 함수를 받는다. 받은 입력을 calls에 남긴다."""

    def __init__(self, extract=None, judge=None, write=None, estimate=None):
        self.handlers = {"extract": extract or default_extract, "judge": judge or default_judge,
                         "write": write or default_write, "estimate": estimate or default_estimate}
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, messages, schema):
        step = step_of(messages)
        data = json.loads(messages[1]["content"])
        self.calls.append((step, data))
        return self.handlers[step](data, messages)

    def count(self, step):
        return sum(1 for s, _ in self.calls if s == step)


def default_extract(data, _):
    memos = [{"key": m["key"], "kind": "지시" if "필요" in m["text"] else "의견"} for m in data["memoSentences"]]
    claims = [{"id": m["key"], "text": m["text"].replace("것 같음", "것으로 예상된다"), "tags": ["da", "ai_dc"], "company": "SKT"}
              for m in data["memoSentences"] if "필요" not in m["text"]]
    claims += [{"id": f"doc:{d['cardId']}", "text": d["sentence"], "tags": d["tags"], "company": d["company"]}
               for d in data["docCards"]]
    return {"memos": memos, "claims": claims}


def default_estimate(data, _):
    return {"possible": False, "why": "추정할 하위 요소가 없습니다."}


def default_judge(data, _):
    cands = data["candidates"]
    claim = data["claim"]
    if claim["id"] == "m1.0":
        news = [c for c in cands if c["source"] == "뉴스"]
        if news:
            return {"evidence": [{"cite": news[0]["cite"], "fit": "가동 시점을 보여 주는 정성 근거", "ok": True}],
                    "verdict": "보통", "need": "공시 숫자가 필요합니다.", "nextQuery": None}
        return {"evidence": [], "verdict": "부족", "need": "가동 시점 자료가 필요합니다.",
                "nextQuery": RETRY_QUERY if data["retriesLeft"] else None}
    ev = [{"cite": c["cite"], "fit": "같은 계정의 근거", "ok": True} for c in cands[:2]]
    return {"evidence": ev, "verdict": "충분" if ev else "부족", "need": None, "nextQuery": None}


def default_write(data, _):
    n = len(data["claims"])
    fact = data["insights"][0]["facts"][0] if data["insights"] else None
    return {
        "overall": {"verdict": "충분", "text": f"주장 {n}개를 검토했습니다."},
        "note": "## 검토 요약\n\n근거를 점검했습니다." + (f"\n\n## 수치 변화\n\n- {fact['text']} {fact['cite']}" if fact else ""),
        "insights": [{"id": i["id"], "ai": "감가상각비가 줄었다. 원인은 입력 자료로 확인되지 않는다."} for i in data["insights"]],
        "findings": [{"cardId": "a12", "level": "warn", "text": "반대 근거 카드와 연결되어 있지 않습니다", "ref": "m1.0"},
                     {"cardId": "없는카드", "level": "warn", "text": "없는 카드", "ref": None}],
    }


# 허용 공용 문서(검색 대상)의 내용 버전. 41·52는 올린 자료라 없다
KEYS = {"60": "news:b@1"}


def ctx(allowed=("41", "52", "60"), keys=KEYS, embed="m@c") -> JobContext:
    return JobContext(job_id="j1", as_of_date=AS_OF, allowed_document_version_ids=frozenset(allowed),
                      data_version=DataVersionScope(3, "data/v3.duckdb", embed), allowed_document_keys=keys)


def run(llm=None, sources=None, payload=None, context=None, **kw):
    llm = llm or FakeLLM()
    sources = sources or FakeSources()
    fn = make_analysis_pipeline(llm, sources.build(), **kw)
    return fn(context or ctx(), copy.deepcopy(payload or PAYLOAD)), llm, sources


def claim(result, cid):
    return next(c for c in result["review"]["claims"] if c["id"] == cid)


# ---------- 전체 흐름 ----------

def test_full_run_matches_contract():
    result, llm, _ = run()
    assert check_result(JobType.ANALYSIS, result) is None
    review, meta = result["review"], result["meta"]
    assert set(review) == {"overall", "memos", "claims", "findings", "insights", "note"}
    assert [c["id"] for c in review["claims"]] == ["m1.0", "doc:d7", "doc:d8"]  # 메모 주장이 먼저
    assert {m["key"]: m["kind"] for m in review["memos"]} == {"m1.0": "의견", "m1.1": "지시"}
    assert review["memos"][0]["where"] == "메모 카드" and review["memos"][0]["author"] == 7
    assert meta["skippedCards"] == [{"cardId": "d9", "reason": "DOC_NOT_ALLOWED"}, {"cardId": "x1", "reason": "DASH_NOT_SUPPORTED"}]
    assert meta["dataVersionId"] == 3
    # 정리 글의 cite 안 숫자(2026, 7, 0)는 숫자 검사에 걸리지 않는다
    assert "[SKT_2026Q1_is#r7c0]" in review["note"]
    assert meta["blankedTexts"] == []
    for c in review["claims"]:
        assert len(c["evidence"]) <= 4
        for e in c["evidence"]:
            assert set(e) == {"cite", "label", "source", "publishedDate", "fit", "ok"}
            assert e["publishedDate"] <= AS_OF.isoformat()


def test_moves_fact_uses_code_numbers_and_latest_cite():
    result, *_ = run()
    [insight] = result["review"]["insights"]
    [fact] = insight["facts"]
    assert fact == {"text": "SKT 감가상각비: 1Q25 951.0 → 1Q26 905.2십억원 (-4.8%)",
                    "cite": "[SKT_2026Q1_is#r7c0]", "publishedDate": "2026-05-15"}
    assert insight["ai"]  # 숫자가 없는 해석은 남는다


def test_label_comes_from_lines_not_llm():
    result, *_ = run()
    labels = {e["cite"]: e["label"] for c in result["review"]["claims"] for e in c["evidence"]}
    assert labels["[SKT_2026Q1_is#r7c0]"] == "SKT 감가상각비 905.2십억원"


def test_doc_figure_is_converted_by_code():
    _, llm, _ = run()
    d = next(d for s, d in llm.calls if s == "judge" and d["claim"]["id"] == "m1.0")
    fig = next(c for c in d["candidates"] if c["cite"] == "[doc:41#f0]")
    assert (fig["value"], fig["unit"]) == (412.0, "십억원")  # 4,120억원 → 412.0십억원


def test_doc_claim_excludes_own_card():
    result, llm, _ = run()
    judged = [d for s, d in llm.calls if s == "judge" and d["claim"]["id"] == "doc:d7"]
    cites = {c["cite"] for d in judged for c in d["candidates"]}
    assert "[doc:41]" not in cites and "[doc:41#f0]" not in cites
    assert "[SKT_2026Q1_is#r7c0]" in cites


def test_flags_are_computed_by_code():
    _, llm, _ = run()
    d = next(d for s, d in llm.calls if s == "judge" and d["claim"]["id"] == "doc:d7")
    cell = next(c for c in d["candidates"] if c["cite"] == "[SKT_2026Q1_is#r7c0]")
    assert cell["sameTag"] and cell["linked"] and cell["sameCompany"]


# ---------- 다시 찾기 ----------

def test_retry_finds_new_evidence():
    result, llm, sources = run()
    c = claim(result, "m1.0")
    assert c["verdict"] == "보통"
    assert c["evidence"][0]["cite"] == "[doc:60]"
    queries = [q for q, *_ in sources.searches]
    assert queries.count(RETRY_QUERY) == 1


def test_retry_stops_at_three_per_claim():
    n = iter(range(100))

    def always_short(data, _):
        return {"evidence": [], "verdict": "부족", "need": "자료가 필요합니다.", "nextQuery": f"새 검색어 {next(n)}"}

    result, llm, sources = run(llm=FakeLLM(judge=always_short))
    claims = result["review"]["claims"]
    assert all(c["verdict"] == "부족" for c in claims)
    assert llm.count("judge") == len(claims) * 4  # 첫 판정 + 다시 찾기 3번
    assert len(sources.searches) == len(claims) * 4
    assert result["review"]["overall"]["verdict"] == "부족"


def test_retry_stops_on_empty_or_repeated_query():
    def stop(data, _):
        q = data["queries"][0] if data["claim"]["id"] == "m1.0" else None  # 같은 검색어 또는 빈 검색어
        return {"evidence": [], "verdict": "부족", "need": "자료가 필요합니다.", "nextQuery": q}

    _, llm, _ = run(llm=FakeLLM(judge=stop))
    assert llm.count("judge") == 3  # 주장마다 한 번


def test_deadline_stops_retries():
    def always_short(data, _):
        return {"evidence": [], "verdict": "부족", "need": "자료", "nextQuery": f"q{len(data['queries'])}"}

    result, llm, _ = run(llm=FakeLLM(judge=always_short), deadline_seconds=0)
    assert llm.count("judge") == 3
    assert "실행 시간 상한을 넘어 남은 다시 찾기를 멈췄습니다." in result["meta"]["warnings"]


def test_deadline_stops_judges_inside_a_retry_round(monkeypatch):
    """다시 찾기 회차가 여러 묶음으로 나뉘면, 상한이 지난 뒤 시작하는 판정은 LLM을 부르지 않는다(PR #428 리뷰)."""
    clock = {"now": 0.0}
    monkeypatch.setattr("analysis.graph.time.monotonic", lambda: clock["now"])
    monkeypatch.setattr("analysis.nodes.judge.time.monotonic", lambda: clock["now"])

    def slow_short(data, _):
        clock["now"] += 300  # 판정 한 번에 300초
        return {"evidence": [], "verdict": "부족", "need": "자료", "nextQuery": f"q{len(data['queries'])}"}

    # 첫 회차 3번 → 900초(상한 1000초 전이라 다시 찾기 시작). 다시 찾기 첫 판정이 1200초로 넘기면 나머지 둘은 건너뛴다
    result, llm, _ = run(llm=FakeLLM(judge=slow_short), deadline_seconds=1000, max_concurrency=1)
    assert llm.count("judge") == 4
    assert result["meta"]["warnings"].count("실행 시간 상한을 넘어 남은 다시 찾기를 멈췄습니다.") == 1
    assert all(c["verdict"] == "부족" for c in result["review"]["claims"])  # 건너뛴 주장도 이전 판정을 둔다


# ---------- 결과 확인(⑦) ----------

def test_invented_cite_is_dropped_and_counted():
    def invent(data, _):
        return {"evidence": [{"cite": "[doc:999]", "fit": "지어낸 근거", "ok": True}], "verdict": "충분", "need": None, "nextQuery": None}

    result, *_ = run(llm=FakeLLM(judge=invent))
    assert result["meta"]["droppedCites"] == 3
    assert all(c["evidence"] == [] and c["verdict"] == "부족" for c in result["review"]["claims"])


def test_sufficient_needs_disclosure_and_two_sources():
    def one_source(data, _):
        docs = [c for c in data["candidates"] if c["source"] != "공시"][:1]
        return {"evidence": [{"cite": c["cite"], "fit": "정성 근거", "ok": True} for c in docs],
                "verdict": "충분", "need": None, "nextQuery": None}

    result, *_ = run(llm=FakeLLM(judge=one_source))
    for c in result["review"]["claims"]:
        assert c["verdict"] in ("보통", "부족")


def disclosure_only(data, _):
    """공시 셀 중 당기 값(r7c0)만 ok로 고르고 충분이라 답한다."""
    cells = [c for c in data["candidates"] if c["cite"] == "[SKT_2026Q1_is#r7c0]"]
    return {"evidence": [{"cite": c["cite"], "fit": "같은 계정의 공시 값, 직접 근거", "ok": True} for c in cells],
            "verdict": "충분" if cells else "부족", "need": None, "nextQuery": None}


def test_disclosure_with_change_alone_is_sufficient():
    """문서 근거 없이도, 코드가 1년 전 값과 견준 증감이 있는 ok 공시 근거면 충분이다(#434)."""
    result, llm, _ = run(llm=FakeLLM(judge=disclosure_only))
    judged = [c for c in result["review"]["claims"] if c["evidence"]]
    assert judged and all(c["verdict"] == "충분" for c in judged)
    cand = next(c for s, d in llm.calls if s == "judge" for c in d["candidates"] if c["cite"] == "[SKT_2026Q1_is#r7c0]")
    assert cand["change"] == {"vs": "2025Q1", "prev": 951.0, "diff": -45.8, "pct": -4.8, "direction": "감소"}
    assert "months" in cand  # 3개월 값과 누적 값을 LLM이 구분하게 넘긴다


def test_disclosure_without_year_ago_value_stays_moderate():
    """견줄 1년 전 값이 카드에 없으면 공시 근거 하나로는 보통이다."""
    payload = copy.deepcopy(PAYLOAD)
    payload["canvas"]["cards"][0]["cols"] = [0]
    result, llm, _ = run(llm=FakeLLM(judge=disclosure_only), payload=payload)
    judged = [c for c in result["review"]["claims"] if c["evidence"]]
    assert judged and all(c["verdict"] == "보통" for c in judged)
    cand = next(c for s, d in llm.calls if s == "judge" for c in d["candidates"] if c["cite"] == "[SKT_2026Q1_is#r7c0]")
    assert cand["change"] is None


def _line(row, col, period, value, months=None, edited=False, source="공시", table="T", raw=None, raw_unit="십억원"):
    return {"cite": f"[{table}#r{row}c{col}]", "source": source, "row": row, "period": period, "value": value,
            "unit": "십억원", "months": months, "edited": edited,
            "raw": None if edited else (value if raw is None else raw), "rawUnit": raw_unit}


def test_change_compares_same_length_year_ago_only():
    from analysis.nodes.expand import _add_changes

    lines = {l["cite"]: l for l in [
        _line(1, 0, "2026Q2", 120.0, months=3), _line(1, 1, "2025Q2", 100.0, months=3),
        _line(1, 2, "2026Q2", 200.0, months=6), _line(1, 3, "2025Q1", 90.0, months=3),  # 6개월 누적: 견줄 값 없음
        _line(2, 0, "2026Q2", 50.0, months=3), _line(2, 1, "2025Q2", 0.0, months=3),
        _line(3, 0, "2026Q2", 10.0, months=3), _line(3, 1, "2025Q2", 12.0, months=3, edited=True),
    ]}
    _add_changes(lines)
    assert lines["[T#r1c0]"]["change"] == {"vs": "2025Q2", "prev": 100.0, "diff": 20.0, "pct": 20.0, "direction": "증가"}
    assert lines["[T#r1c2]"]["change"] is None  # 길이가 다른 3개월 값과 견주지 않는다
    assert lines["[T#r1c1]"]["change"] is None  # 직전 분기(2025Q1)는 1년 전이 아니다
    assert lines["[T#r2c0]"]["change"]["pct"] is None  # 기준 값 0이면 증감률 없음
    assert lines["[T#r3c0]"]["change"] is None  # 담당자가 고친 값과는 견주지 않는다


def test_change_uses_unrounded_values():
    """100백만원 → 140백만원은 둘 다 0.1십억원으로 보이지만 40% 증가다(리뷰 지적)."""
    from analysis.nodes.expand import _add_changes

    lines = {l["cite"]: l for l in [_line(1, 0, "2026Q2", 0.1, raw=140.0, raw_unit="백만원"),
                                    _line(1, 1, "2025Q2", 0.1, raw=100.0, raw_unit="백만원")]}
    _add_changes(lines)
    assert lines["[T#r1c0]"]["change"] == {"vs": "2025Q2", "prev": 0.1, "diff": 0.0, "pct": 40.0, "direction": "증가"}


@pytest.mark.parametrize(("evidence", "expected"), [
    # ③ 표나 기간이 다른 ok 공시 근거 둘
    ([("[T#r1c0]", True), ("[T#r1c1]", True)], "충분"),
    ([("[T#r1c0]", True), ("[U#r5c0]", True)], "충분"),
    # 같은 표 · 같은 기간의 다른 행 둘은 하나로 센다
    ([("[T#r1c0]", True), ("[T#r2c0]", True)], "보통"),
    # ok 공시 근거 하나, 증감 없음
    ([("[T#r1c0]", True), ("[T#r1c1]", False)], "보통"),
    # ② 증감이 있는 ok 공시 근거 하나
    ([("[T#r9c0]", True)], "충분"),
    # ① 출처 두 종류(기존 기준)
    ([("[T#r1c0]", True), ("[doc:1]", False)], "충분"),
    # ok 공시 근거가 없으면 출처가 여럿이어도 보통
    ([("[T#r1c0]", False), ("[doc:1]", True)], "보통"),
    # 공시 표 셀 + IR 조각: 출처 두 종류라 충분
    ([("[T#r1c0]", True), ("[doc:1]", True)], "충분"),
    # 대시보드 공시 숫자 + IR 조각: 출처 두 종류라 충분(#454 + #450)
    ([("[dash:v2:perf_combo:SKT:y:consolidated:bil#%EB%A7%A4%EC%B6%9C@2025]", True), ("[doc:1]", True)], "충분"),
    # 공시 원문 조각은 공시 숫자가 아니다(#450 결정 C): 다른 문서 둘, IR과 함께, 증감 없는 공시 표와 함께 모두 보통
    ([("[doc:2]", True), ("[doc:3]", True)], "보통"),
    ([("[doc:2]", True), ("[doc:1]", True)], "보통"),
    ([("[T#r1c0]", True), ("[doc:2]", True)], "보통"),
])
def test_recheck_sufficient_rules(evidence, expected):
    from analysis.nodes.judge import recheck

    lines = {l["cite"]: l for l in [
        _line(1, 0, "2026Q2", 1.0), _line(1, 1, "2025Q4", 1.0), _line(2, 0, "2026Q2", 1.0),
        _line(5, 0, "2026Q2", 1.0, table="U"), {**_line(9, 0, "2026Q2", 1.0), "change": {"direction": "감소"}},
        _line(0, 0, None, None, source="IR") | {"cite": "[doc:1]"},
        _line(0, 0, None, None) | {"cite": "[doc:2]"}, _line(0, 0, "2025Q4", None) | {"cite": "[doc:3]"},
        {"cite": "[dash:v2:perf_combo:SKT:y:consolidated:bil#%EB%A7%A4%EC%B6%9C@2025]", "source": "공시",
         "period": "2025", "value": 100.0, "unit": "십억원", "edited": False, "change": None,
         "group": "chart:perf_combo:SKT:y:consolidated", "cells": ["[T#r1c0]"]},
    ]}
    ev = [{"cite": c, "ok": ok} for c, ok in evidence]
    assert recheck("충분", ev, lines) == expected
    assert recheck("보통", ev, lines) == "보통"  # LLM 판정보다 높이지 않는다


def test_no_direct_evidence_is_insufficient_and_retries():
    """ok: true 근거가 없으면 LLM이 보통이라 해도 부족이고, 검색어가 있으면 다시 찾는다."""
    def indirect_only(data, _):
        ev = [{"cite": c["cite"], "fit": "관련은 있지만 핵심을 보여 주지 않음", "ok": False} for c in data["candidates"][:2]]
        return {"evidence": ev, "verdict": "보통", "need": "자료", "nextQuery": f"검색어 {len(data['queries'])}"}

    result, llm, _ = run(llm=FakeLLM(judge=indirect_only))
    assert all(c["verdict"] == "부족" for c in result["review"]["claims"])
    assert llm.count("judge") == 3 * 4  # 부족이므로 주장마다 3번 다시 찾는다


def test_edited_cell_is_never_ok():
    payload = copy.deepcopy(PAYLOAD)
    payload["canvas"]["cards"][0]["edits"] = {"7,0": 900_000}

    def take_cell(data, _):
        cells = [c for c in data["candidates"] if c["source"] == "공시"]
        return {"evidence": [{"cite": c["cite"], "fit": "공시 값", "ok": True} for c in cells],
                "verdict": "보통" if cells else "부족", "need": None, "nextQuery": None}

    result, llm, _ = run(llm=FakeLLM(judge=take_cell), payload=payload)
    ev = [e for c in result["review"]["claims"] for e in c["evidence"] if e["cite"] == "[SKT_2026Q1_is#r7c0]"]
    assert ev and all(not e["ok"] for e in ev)
    assert ev[0]["label"] == "SKT 감가상각비 900.0십억원"
    assert {"cardId": "t1", "level": "warn", "text": "사용자 수정값 1개", "ref": "check"} in result["review"]["findings"]


def test_text_with_unknown_number_is_blanked():
    def bad_numbers(data, msgs):
        out = default_write(data, msgs)
        out["note"] = "감가상각비는 123.4십억원이다."
        out["overall"]["text"] = f"주장 {len(data['claims'])}개를 검토했습니다."
        return out

    result, *_ = run(llm=FakeLLM(write=bad_numbers))
    assert result["review"]["note"] == ""
    assert result["meta"]["blankedTexts"] == ["review.note"]
    assert result["review"]["overall"]["text"] == "주장 3개를 검토했습니다."  # 코드가 센 개수는 통과


def test_overall_counts_sentence_passes():
    """write.md가 시키는 총평 문장('…부족 0개입니다.')은 지워지지 않는다. 실제 LLM 실험에서 찾은 버그."""
    def counts(data, msgs):
        out = default_write(data, msgs)
        out["overall"]["text"] = "주장 3개 중 근거 충분 0개, 보통 3개, 부족 0개입니다."
        return out

    def middling(data, _):
        docs = [c for c in data["candidates"] if c["source"] != "공시"][:1]
        return {"evidence": [{"cite": c["cite"], "fit": "정성 근거", "ok": True} for c in docs],
                "verdict": "보통", "need": "자료", "nextQuery": None}

    result, *_ = run(llm=FakeLLM(judge=middling, write=counts))
    assert result["review"]["overall"]["text"] == "주장 3개 중 근거 충분 0개, 보통 3개, 부족 0개입니다."
    assert result["meta"]["blankedTexts"] == []


def test_findings_merge_and_filter():
    result, *_ = run()
    findings = result["review"]["findings"]
    assert all(f["cardId"] != "없는카드" for f in findings)
    assert {"cardId": "a12", "level": "warn", "text": "반대 근거 카드와 연결되어 있지 않습니다", "ref": "m1.0"} in findings


def test_skipped_cards_get_no_findings():
    """허용되지 않은 문서 카드(d9)와 대시보드 카드(x1)는 건너뛰었으므로 '연결 없음' 지적을 붙이지 않는다."""
    result, *_ = run()
    assert not [f for f in result["review"]["findings"] if f["cardId"] in ("d9", "x1")]


def test_bad_finding_for_insufficient_claim():
    def short(data, _):
        return {"evidence": [], "verdict": "부족", "need": "자료", "nextQuery": None}

    result, *_ = run(llm=FakeLLM(judge=short))
    assert {"cardId": "a12", "level": "bad", "text": "근거 부족", "ref": "m1.0"} in result["review"]["findings"]


# ---------- 범위 강제 ----------

def test_future_and_out_of_scope_material_is_excluded():
    _, llm, _ = run()
    for s, d in llm.calls:
        if s == "judge":
            cites = {c["cite"] for c in d["candidates"]}
            assert "[SKT_2026Q1_is#r7c2]" not in cites and "[doc:99]" not in cites
            assert all(c.get("text") != "미래 기사" and "올린 자료 조각" not in (c.get("text") or "")
                       for c in d["candidates"])


def test_no_allowed_documents_skips_search():
    payload = copy.deepcopy(PAYLOAD)
    payload["allowed_documents"] = []
    result, llm, sources = run(payload=payload, context=ctx(allowed=(), keys={}))
    assert sources.searches == []
    assert {"cardId": "d7", "reason": "DOC_NOT_ALLOWED"} in result["meta"]["skippedCards"]
    assert NO_PUBLIC_DOC_WARNING in result["meta"]["warnings"]


def test_no_public_docs_warns_and_skips_search():
    """올린 자료만 허용되고 공용 문서가 없으면 검색하지 않는다. 다른 범위로 되돌리지 않는다."""
    result, _, sources = run(context=ctx(keys={}))
    assert sources.searches == []
    assert result["meta"]["warnings"].count(NO_PUBLIC_DOC_WARNING) == 1
    assert NO_EMBED_WARNING not in result["meta"]["warnings"]


def test_no_embed_warns_and_skips_search():
    result, _, sources = run(context=ctx(embed=None))
    assert sources.searches == []
    assert result["meta"]["warnings"].count(NO_EMBED_WARNING) == 1
    assert NO_PUBLIC_DOC_WARNING not in result["meta"]["warnings"]


def test_search_on_has_no_search_warning_and_passes_company():
    result, _, sources = run()
    assert sources.searches
    assert all(company == "SKT" and versions is None for _, company, versions in sources.searches)
    assert not {NO_PUBLIC_DOC_WARNING, NO_EMBED_WARNING} & set(result["meta"]["warnings"])


# ---------- 공용 문서 카드 = 검색 범위 카드 ----------

PUBLIC_DOC = {"document_id": "dart-1q26", "document_version_id": "70", "role": "EVIDENCE", "company": "SKT",
              "published_date": "2026-05-15", "doc_version": "dart:20260515000123@ab12"}


def scope_payload(linked=True):
    """의견 메모 a12가 공용 문서 카드 p1과 이어진(또는 이어지지 않은) 캔버스."""
    payload = copy.deepcopy(PAYLOAD)
    payload["allowed_documents"].append(PUBLIC_DOC)
    payload["canvas"]["cards"].append({"id": "p1", "kind": "doc", "docId": "dart-1q26"})
    if linked:
        payload["canvas"]["links"].append({"id": "l3", "source": "a12", "target": "p1", "memo": None})
    return payload


class ScopeSources(FakeSources):
    """좁힌 검색(versions 있음)에서만 공용 문서 70의 조각을 돌려준다."""

    def __init__(self):
        super().__init__()
        self.doc_ids: list[str] = []

    def doc_card(self, ctx, doc, card):
        self.doc_ids.append(doc["document_id"])
        return super().doc_card(ctx, doc, card)

    def search(self, ctx, query, company, versions):
        chunks = super().search(ctx, query, company, versions)
        if versions:
            chunks.append(Chunk(document_version_id="70", title="SKT 공시 원문 2026Q1", source="공시", company="SKT",
                                text="AI 데이터센터 투자로 감가상각비가 늘어날 예정이다.", published_date=date(2026, 5, 15)))
        return chunks


def scope_ctx():
    return ctx(allowed=("41", "52", "60", "70"), keys={**KEYS, "70": PUBLIC_DOC["doc_version"]})


def test_public_doc_card_is_search_scope():
    sources = ScopeSources()
    result, llm, _ = run(sources=sources, payload=scope_payload(), context=scope_ctx())
    assert "dart-1q26" not in sources.doc_ids  # 올린 자료처럼 읽지 않는다
    assert all(s["cardId"] != "p1" for s in result["meta"]["skippedCards"])
    assert all(c["id"] != "doc:p1" for c in result["review"]["claims"])  # 공용 문서 카드에서 주장이 나오지 않는다
    extract = next(d for s, d in llm.calls if s == "extract")
    assert all(d["cardId"] != "p1" for d in extract["docCards"])


def test_linked_public_doc_narrows_search():
    sources = ScopeSources()
    _, llm, _ = run(sources=sources, payload=scope_payload(), context=scope_ctx())
    claim_text = next(d["claim"]["text"] for s, d in llm.calls if s == "judge" and d["claim"]["id"] == "m1.0")
    narrowed = [(q, c, v) for q, c, v in sources.searches if v is not None]
    assert narrowed and all(v == ["70"] and c is None for _, c, v in narrowed)
    assert narrowed[0][0] == claim_text
    # 이어지지 않은 주장(문서 카드 주장)은 한 번만 찾는다
    assert sum(1 for q, _, v in sources.searches if v is None) == len(sources.searches) - len(narrowed)
    assert len(narrowed) == sum(1 for s, d in llm.calls if s == "judge" and d["claim"]["id"] == "m1.0")
    cand = next(c for s, d in llm.calls if s == "judge" and d["claim"]["id"] == "m1.0"
                for c in d["candidates"] if c["cite"] == "[doc:70]")
    assert cand["linked"] and cand["source"] == "공시" and cand["value"] is None


def test_unlinked_public_doc_does_not_narrow():
    sources = ScopeSources()
    run(sources=sources, payload=scope_payload(linked=False), context=scope_ctx())
    assert sources.searches and all(v is None for *_, v in sources.searches)


def test_no_data_version_skips_tables():
    payload = copy.deepcopy(PAYLOAD)
    payload["data_version"] = None
    result, *_ = run(payload=payload)
    assert {"cardId": "t1", "reason": "NO_DATA_VERSION"} in result["meta"]["skippedCards"]
    assert result["meta"]["dataVersionId"] is None
    assert result["review"]["insights"] == []


def test_empty_canvas_needs_no_llm():
    payload = copy.deepcopy(PAYLOAD)
    payload["canvas"]["cards"], payload["canvas"]["links"] = [], []
    result, llm, _ = run(payload=payload)
    assert llm.calls == []
    assert result["review"]["overall"] == {"verdict": "부족", "text": "검토할 주장이 없습니다. 의견 메모나 올린 자료 카드를 올리면 주장으로 검토합니다."}
    assert check_result(JobType.ANALYSIS, result) is None


# ---------- LLM 출력 확인 ----------

def test_extract_retries_once_when_keys_missing():
    calls = {"n": 0}

    def flaky(data, msgs):
        calls["n"] += 1
        out = default_extract(data, msgs)
        if calls["n"] == 1:
            out["memos"] = out["memos"][:1]
        return out

    result, llm, _ = run(llm=FakeLLM(extract=flaky))
    assert llm.count("extract") == 2
    assert len(result["review"]["memos"]) == 2


def test_extract_fails_after_two_bad_outputs():
    with pytest.raises(PipelineError, match="주장을 뽑지 못했습니다"):
        run(llm=FakeLLM(extract=lambda data, _: {"memos": [], "claims": "잘못된 모양"}))


def test_claims_from_wrong_place_are_dropped():
    def extra(data, msgs):
        out = default_extract(data, msgs)
        out["claims"].append({"id": "m1.1", "text": "지시 문장을 주장으로", "tags": ["없는태그"], "company": "삼성"})
        out["claims"].append({"id": "doc:없는카드", "text": "없는 카드", "tags": [], "company": None})
        return out

    result, *_ = run(llm=FakeLLM(extract=extra))
    assert [c["id"] for c in result["review"]["claims"]] == ["m1.0", "doc:d7", "doc:d8"]
    assert "뽑을 수 없는 곳에서 나온 주장 2개를 뺐습니다." in result["meta"]["warnings"]


def test_missing_as_of_date_is_rejected():
    with pytest.raises(PipelineError, match="기준 시점"):
        run(context=JobContext(job_id="j1", as_of_date=None, allowed_document_version_ids=frozenset()))


def test_duplicate_table_cards_preserve_ownership_regardless_of_order():
    # 같은 표를 카드 두 개(t1, t2)로 올려도 cite는 중복 생성하지 않고 두 카드의 태그 없는 주장이 모두 같은 근거를 찾는다(#459)
    t1 = {"id": "t1", "kind": "table", "tableId": "SKT_2026Q1_is", "rows": [7], "cols": [0, 1], "vcol": 0,
          "memo": "첫 번째 표 카드 메모 주장이다."}
    t2 = {"id": "t2", "kind": "table", "tableId": "SKT_2026Q1_is", "rows": [7], "cols": [0], "vcol": 0,
          "memo": "두 번째 표 카드 메모 주장이다."}

    def run_order(cards):
        payload = copy.deepcopy(PAYLOAD)
        payload["canvas"] = {"cards": cards, "links": []}
        payload["allowed_documents"] = []
        seen: dict[str, list[tuple[str, bool, bool]]] = {}

        def extract(data, _):
            return {
                "memos": [{"key": m["key"], "kind": "의견"} for m in data["memoSentences"]],
                "claims": [{"id": m["key"], "text": m["text"], "tags": [], "company": None}
                           for m in data["memoSentences"]],
            }

        def judge(data, _):
            seen[data["claim"]["text"]] = [(c["cite"], c["linked"], c["change"] is not None)
                                           for c in data["candidates"]]
            ev = [{"cite": c["cite"], "fit": "같은 카드 공시 셀", "ok": True} for c in data["candidates"]]
            return {"evidence": ev, "verdict": "충분", "need": None, "nextQuery": None}

        result, *_ = run(llm=FakeLLM(extract=extract, judge=judge), payload=payload, context=ctx(allowed=()))
        assert check_result(JobType.ANALYSIS, result) is None
        by_card = {c["cardId"]: (set(e["cite"] for e in c["evidence"]), c["verdict"]) for c in result["review"]["claims"]}
        return seen, by_card

    seen_12, res_12 = run_order([t1, t2])
    seen_21, res_21 = run_order([t2, t1])

    assert res_12 == res_21
    for text in ("첫 번째 표 카드 메모 주장이다.", "두 번째 표 카드 메모 주장이다."):
        assert dict((cite, (linked, has_change)) for cite, linked, has_change in seen_12[text]) == \
               dict((cite, (linked, has_change)) for cite, linked, has_change in seen_21[text])
        assert ("[SKT_2026Q1_is#r7c0]", True, True) in seen_12[text]
    for cid in ("t1", "t2"):
        cites, verdict = res_12[cid]
        assert "[SKT_2026Q1_is#r7c0]" in cites and verdict == "충분"


@pytest.mark.parametrize(
    ("edits_1", "edits_2", "expected"),
    [
        # 수정 없음: 두 카드 모두 원본 공시값 + ok: True + 충분(change 있음)
        ({}, {}, {"t1": ("SKT 감가상각비 905.2십억원", True, "충분"),
                  "t2": ("SKT 감가상각비 905.2십억원", True, "충분")}),
        # 한 카드만 수정: t1은 원본 ok: True, t2는 수정값 ok: False(부족)
        ({}, {"7,0": 900_000}, {"t1": ("SKT 감가상각비 905.2십억원", True, "충분"),
                                "t2": ("SKT 감가상각비 900.0십억원", False, "부족")}),
        # 두 카드가 서로 다른 값으로 수정: 각 카드 수정값을 보존하고 둘 다 ok: False(부족)
        ({"7,0": 800_000}, {"7,0": 900_000}, {"t1": ("SKT 감가상각비 800.0십억원", False, "부족"),
                                              "t2": ("SKT 감가상각비 900.0십억원", False, "부족")}),
    ],
)
def test_duplicate_table_cards_preserve_per_card_edits_regardless_of_order(edits_1, edits_2, expected):
    t1 = {"id": "t1", "kind": "table", "tableId": "SKT_2026Q1_is", "rows": [7], "cols": [0, 1], "vcol": 0,
          "edits": edits_1, "memo": "t1 카드 주장이다."}
    t2 = {"id": "t2", "kind": "table", "tableId": "SKT_2026Q1_is", "rows": [7], "cols": [0, 1], "vcol": 0,
          "edits": edits_2, "memo": "t2 카드 주장이다."}

    def run_order(cards):
        payload = copy.deepcopy(PAYLOAD)
        payload["canvas"] = {"cards": cards, "links": []}
        payload["allowed_documents"] = []

        def extract(data, _):
            return {
                "memos": [{"key": m["key"], "kind": "의견"} for m in data["memoSentences"]],
                "claims": [{"id": m["key"], "text": m["text"], "tags": [], "company": None}
                           for m in data["memoSentences"]],
            }

        def judge(data, _):
            target = [c for c in data["candidates"] if c["cite"] == "[SKT_2026Q1_is#r7c0]"]
            ev = [{"cite": c["cite"], "fit": "같은 카드 셀", "ok": True} for c in target]
            return {"evidence": ev, "verdict": "충분", "need": None, "nextQuery": None}

        result, *_ = run(llm=FakeLLM(extract=extract, judge=judge), payload=payload, context=ctx(allowed=()))
        assert check_result(JobType.ANALYSIS, result) is None
        out = {}
        for c in result["review"]["claims"]:
            [e] = [e for e in c["evidence"] if e["cite"] == "[SKT_2026Q1_is#r7c0]"]
            out[c["cardId"]] = (e["label"], e["ok"], c["verdict"])
        return out

    res_12 = run_order([t1, t2])
    res_21 = run_order([t2, t1])
    assert res_12 == res_21 == expected


def test_prev_year_edit_clears_change_only_for_edited_card_regardless_of_order():
    # A(t1)만 전년 셀(7,1)을 수정하고 B(t2)는 수정하지 않으면, t1(및 t1에 연결된 메모)의 당기 셀은 B의 원본 증감을 물려받지 않는다(#459)
    t1 = {"id": "t1", "kind": "table", "tableId": "SKT_2026Q1_is", "rows": [7], "cols": [0, 1], "vcol": 0,
          "edits": {"7,1": 850_000}, "memo": "t1 전년 수정 주장이다."}
    t2 = {"id": "t2", "kind": "table", "tableId": "SKT_2026Q1_is", "rows": [7], "cols": [0, 1], "vcol": 0,
          "edits": {}, "memo": "t2 무수정 주장이다."}
    m1 = {"id": "m1", "kind": "memo", "text": "t1 연결 메모 주장이다."}
    links = [{"id": "l1", "source": "m1", "target": "t1", "memo": None}]

    def run_order(cards):
        payload = copy.deepcopy(PAYLOAD)
        payload["canvas"] = {"cards": cards, "links": links}
        payload["allowed_documents"] = []
        seen_change: dict[str, bool] = {}

        def extract(data, _):
            return {
                "memos": [{"key": m["key"], "kind": "의견"} for m in data["memoSentences"]],
                "claims": [{"id": m["key"], "text": m["text"], "tags": [], "company": None}
                           for m in data["memoSentences"]],
            }

        def judge(data, _):
            [target] = [c for c in data["candidates"] if c["cite"] == "[SKT_2026Q1_is#r7c0]"]
            seen_change[data["claim"]["text"]] = target["change"] is not None
            return {"evidence": [{"cite": target["cite"], "fit": "당기 셀", "ok": True}],
                    "verdict": "충분", "need": None, "nextQuery": None}

        result, *_ = run(llm=FakeLLM(extract=extract, judge=judge), payload=payload, context=ctx(allowed=()))
        assert check_result(JobType.ANALYSIS, result) is None
        verdicts = {c["cardId"]: c["verdict"] for c in result["review"]["claims"]}
        return seen_change, verdicts

    ch_12, v_12 = run_order([t1, t2, m1])
    ch_21, v_21 = run_order([t2, t1, m1])

    assert ch_12 == ch_21 == {"t1 전년 수정 주장이다.": False, "t2 무수정 주장이다.": True, "t1 연결 메모 주장이다.": False}
    assert v_12 == v_21 == {"t1": "보통", "t2": "충분", "m1": "보통"}


def test_candidate_cap_is_independent_of_card_order_with_over_40_tied_cells():
    # 동일 우선순위 셀이 40개를 넘어도 카드 순서에 따라 후보 40개와 판정이 달라지지 않는다(#459)
    big_cells = [
        TableCell(row=r, col=0, label=f"계정{r}", tag="", company="SKT", period="2026Q1", value=100_000 + r * 1_000,
                  unit="백만원", basis="연결", published_date=date(2026, 5, 15))
        for r in range(41)
    ]

    class BigSources(FakeSources):
        def tables(self, ctx_, data_version, card):
            return big_cells

    t1 = {"id": "t1", "kind": "table", "tableId": "SKT_BIG", "rows": [40], "cols": [0], "vcol": 0}
    t2 = {"id": "t2", "kind": "table", "tableId": "SKT_BIG", "rows": list(range(41)), "cols": [0], "vcol": 0,
          "memo": "40번 행 계정을 확인한다."}

    def run_order(cards):
        payload = copy.deepcopy(PAYLOAD)
        payload["canvas"] = {"cards": cards, "links": []}
        payload["allowed_documents"] = []
        seen_cites: list[str] = []

        def extract(data, _):
            return {
                "memos": [{"key": m["key"], "kind": "의견"} for m in data["memoSentences"]],
                "claims": [{"id": m["key"], "text": m["text"], "tags": [], "company": None}
                           for m in data["memoSentences"]],
            }

        def judge(data, _):
            seen_cites[:] = [c["cite"] for c in data["candidates"]]
            hit = [c for c in data["candidates"] if c["cite"] == "[SKT_BIG#r40c0]"]
            if hit:
                return {"evidence": [{"cite": hit[0]["cite"], "fit": "40번 행", "ok": True}],
                        "verdict": "보통", "need": None, "nextQuery": None}
            return {"evidence": [], "verdict": "부족", "need": "40번 행 없음", "nextQuery": None}

        result, *_ = run(llm=FakeLLM(extract=extract, judge=judge), sources=BigSources(),
                         payload=payload, context=ctx(allowed=()))
        assert check_result(JobType.ANALYSIS, result) is None
        return seen_cites, result["review"]["claims"][0]["verdict"]

    cites_12, verdict_12 = run_order([t1, t2])
    cites_21, verdict_21 = run_order([t2, t1])

    assert cites_12 == cites_21 == [f"[SKT_BIG#r{r}c0]" for r in range(40)]
    assert verdict_12 == verdict_21 == "부족"


def test_write_receives_per_card_resolved_evidence_labels():
    # 총평 단계도 공통 원본이 아닌 주장 카드별 수정값 라벨을 전달받는다(#459)
    t1 = {"id": "t1", "kind": "table", "tableId": "SKT_2026Q1_is", "rows": [7], "cols": [0, 1], "vcol": 0,
          "edits": {}, "memo": "t1 주장이다."}
    t2 = {"id": "t2", "kind": "table", "tableId": "SKT_2026Q1_is", "rows": [7], "cols": [0, 1], "vcol": 0,
          "edits": {"7,0": 900_000}, "memo": "t2 주장이다."}

    def run_order(cards):
        payload = copy.deepcopy(PAYLOAD)
        payload["canvas"] = {"cards": cards, "links": []}
        payload["allowed_documents"] = []

        def extract(data, _):
            return {
                "memos": [{"key": m["key"], "kind": "의견"} for m in data["memoSentences"]],
                "claims": [{"id": m["key"], "text": m["text"], "tags": [], "company": None}
                           for m in data["memoSentences"]],
            }

        def judge(data, _):
            [target] = [c for c in data["candidates"] if c["cite"] == "[SKT_2026Q1_is#r7c0]"]
            return {"evidence": [{"cite": target["cite"], "fit": "같은 카드 셀", "ok": True}],
                    "verdict": "충분", "need": None, "nextQuery": None}

        llm = FakeLLM(extract=extract, judge=judge)
        result, *_ = run(llm=llm, payload=payload, context=ctx(allowed=()))
        assert check_result(JobType.ANALYSIS, result) is None
        [write_data] = [data for step, data in llm.calls if step == "write"]
        write_labels = {
            c["cardId"]: [e["label"] for e in c["evidence"] if e["cite"] == "[SKT_2026Q1_is#r7c0]"][0]
            for c in write_data["claims"]
        }
        final_labels = {
            c["cardId"]: [e["label"] for e in c["evidence"] if e["cite"] == "[SKT_2026Q1_is#r7c0]"][0]
            for c in result["review"]["claims"]
        }
        return write_labels, final_labels

    w12, f12 = run_order([t1, t2])
    w21, f21 = run_order([t2, t1])
    expected = {"t1": "SKT 감가상각비 905.2십억원", "t2": "SKT 감가상각비 900.0십억원"}
    assert w12 == w21 == f12 == f21 == expected


def test_duplicate_public_doc_scope_cards_keep_all_card_ids():
    # 같은 공용 문서를 가리키는 검색 범위 카드가 둘 이상이어도 어느 카드와 이어진 주장이든 linked가 참이다(#450 + #459)
    payload = copy.deepcopy(PAYLOAD)
    payload["canvas"]["cards"] = [
        {"id": "p1", "kind": "doc", "docId": "pub-70"},
        {"id": "p2", "kind": "doc", "docId": "pub-70"},
        {"id": "m1", "kind": "memo", "text": "첫 번째 카드와 이어진 주장이다."},
        {"id": "m2", "kind": "memo", "text": "두 번째 카드와 이어진 주장이다."},
    ]
    payload["canvas"]["links"] = [
        {"id": "l1", "source": "m1", "target": "p1", "memo": None},
        {"id": "l2", "source": "m2", "target": "p2", "memo": None},
    ]
    payload["allowed_documents"] = [
        {"document_id": "pub-70", "document_version_id": "70", "doc_version": "dart:skt-2026q1@1",
         "company": "SKT", "published_date": "2026-05-15"},
    ]
    linked_by_claim: dict[str, bool] = {}

    def extract(data, _):
        return {
            "memos": [{"key": m["key"], "kind": "의견"} for m in data["memoSentences"]],
            "claims": [{"id": m["key"], "text": m["text"], "tags": [], "company": "SKT"}
                       for m in data["memoSentences"]],
        }

    def judge(data, _):
        cand = next(c for c in data["candidates"] if c["cite"] == "[doc:70]")
        linked_by_claim[data["claim"]["text"]] = cand["linked"]
        return {"evidence": [{"cite": "[doc:70]", "fit": "공시 원문 조각", "ok": True}],
                "verdict": "보통", "need": None, "nextQuery": None}

    result, *_ = run(llm=FakeLLM(extract=extract, judge=judge), sources=ScopeSources(),
                     payload=payload, context=scope_ctx())
    assert check_result(JobType.ANALYSIS, result) is None
    assert linked_by_claim == {
        "첫 번째 카드와 이어진 주장이다.": True,
        "두 번째 카드와 이어진 주장이다.": True,
    }


def test_narrowed_search_and_claim_order_do_not_starve_chunk_text():
    # 일반 검색의 긴 조각이 많아도 이어진 공용 문서의 좁힌 검색 조각이 800자 한도 앞에 남고,
    # 주장 순서를 뒤집어도 각 주장은 자기 검색 결과 문장을 독립적으로 받는다(#450)
    filler = [f"일반조각{i}-" + ("가" * 240) for i in range(4)]

    class PrioritySources(FakeSources):
        def search(self, ctx_, query, company, versions):
            if versions == ["70"]:
                return [Chunk(document_version_id="70", title="SKT 공시 원문 2026Q1", source="공시",
                              company="SKT", text="좁힌핵심근거", published_date=date(2026, 5, 15))]
            if "두 번째" in query:
                return [Chunk(document_version_id="70", title="SKT 공시 원문 2026Q1", source="공시",
                              company="SKT", text="두번째주장전용근거", published_date=date(2026, 5, 15))]
            return [Chunk(document_version_id="70", title="SKT 공시 원문 2026Q1", source="공시",
                          company="SKT", text=t, published_date=date(2026, 5, 15)) for t in filler]

    def run_order(cards):
        payload = copy.deepcopy(PAYLOAD)
        payload["canvas"]["cards"] = [{"id": "p1", "kind": "doc", "docId": "pub-70"}, *cards]
        payload["canvas"]["links"] = [{"id": "l1", "source": "m1", "target": "p1", "memo": None}]
        payload["allowed_documents"] = [
            {"document_id": "pub-70", "document_version_id": "70", "doc_version": "dart:skt-2026q1@1",
             "company": "SKT", "published_date": "2026-05-15"},
        ]
        seen_text: dict[str, str] = {}

        def extract(data, _):
            return {
                "memos": [{"key": m["key"], "kind": "의견"} for m in data["memoSentences"]],
                "claims": [{"id": m["key"], "text": m["text"], "tags": [], "company": "SKT"}
                           for m in data["memoSentences"]],
            }

        def judge(data, _):
            cand = next(c for c in data["candidates"] if c["cite"] == "[doc:70]")
            seen_text[data["claim"]["text"]] = cand["text"]
            return {"evidence": [{"cite": "[doc:70]", "fit": "공시 원문", "ok": True}],
                    "verdict": "보통", "need": None, "nextQuery": None}

        run(llm=FakeLLM(extract=extract, judge=judge), sources=PrioritySources(),
            payload=payload, context=scope_ctx())
        return seen_text

    m1 = {"id": "m1", "kind": "memo", "text": "첫 번째 주장이다."}
    m2 = {"id": "m2", "kind": "memo", "text": "두 번째 주장이다."}
    t12 = run_order([m1, m2])
    t21 = run_order([m2, m1])
    assert t12 == t21
    assert t12["첫 번째 주장이다."].startswith("좁힌핵심근거")
    assert t12["두 번째 주장이다."] == "두번째주장전용근거"


def test_research_on_same_cite_keeps_all_new_round_hits():
    # 같은 cite에 대한 재검색에서 한 회차에 여러 조각이 와도 앞선 조각을 덮어쓰지 않고 800자 안에 새 조각을 남긴다
    class RetrySources(FakeSources):
        def search(self, ctx_, query, company, versions):
            if "재검색" in query:
                return [
                    Chunk(document_version_id="70", title="SKT 공시 원문 2026Q1", source="공시",
                          company="SKT", text="재검색첫번째조각", published_date=date(2026, 5, 15)),
                    Chunk(document_version_id="70", title="SKT 공시 원문 2026Q1", source="공시",
                          company="SKT", text="재검색두번째조각", published_date=date(2026, 5, 15)),
                ]
            return [Chunk(document_version_id="70", title="SKT 공시 원문 2026Q1", source="공시",
                          company="SKT", text="초기조각-" + ("나" * 780), published_date=date(2026, 5, 15))]

    payload = copy.deepcopy(PAYLOAD)
    payload["canvas"]["cards"] = [{"id": "m1", "kind": "memo", "text": "재검색 확인 주장이다."}]
    payload["canvas"]["links"] = []
    payload["allowed_documents"] = [
        {"document_id": "pub-70", "document_version_id": "70", "doc_version": "dart:skt-2026q1@1",
         "company": "SKT", "published_date": "2026-05-15"},
    ]
    round_texts: list[str] = []

    def extract(data, _):
        return {
            "memos": [{"key": m["key"], "kind": "의견"} for m in data["memoSentences"]],
            "claims": [{"id": m["key"], "text": m["text"], "tags": [], "company": "SKT"}
                       for m in data["memoSentences"]],
        }

    def judge(data, _):
        cand = next(c for c in data["candidates"] if c["cite"] == "[doc:70]")
        round_texts.append(cand["text"])
        if len(round_texts) == 1:
            return {"evidence": [], "verdict": "부족", "need": "추가 근거", "nextQuery": "재검색 질의"}
        return {"evidence": [{"cite": "[doc:70]", "fit": "재검색 조각", "ok": True}],
                "verdict": "보통", "need": None, "nextQuery": None}

    run(llm=FakeLLM(extract=extract, judge=judge), sources=RetrySources(),
        payload=payload, context=scope_ctx())
    assert len(round_texts) == 2
    assert "재검색첫번째조각" in round_texts[1] and "재검색두번째조각" in round_texts[1]


def test_analysis_job_request_reaches_both_search_disabled_warnings():
    # AnalysisJobRequest 계약을 거친 요청에서 임베딩 없음 경고와 공용 문서 없음 경고가 각각 도달한다
    from job_shell.jobs.router import AnalysisJobRequest, _scope
    from analysis.nodes.expand import NO_EMBED_WARNING, NO_PUBLIC_DOC_WARNING, expand

    base = {"analysisRunId": "run-1", "asOfDate": "2026-06-30",
            "canvas": {"canvasId": 1, "lastSeq": 0, "quarter": "2026Q1", "cards": [], "links": []},
            "allowedDocuments": []}
    req_no_embed = AnalysisJobRequest.model_validate({
        **base, "dataVersion": {"id": 1, "duckdbPath": "d.duckdb", "embed": None},
    })
    ctx_no_embed = JobContext(job_id="j1", as_of_date=req_no_embed.as_of_date,
                              allowed_document_version_ids=frozenset(),
                              **_scope(req_no_embed.data_version, req_no_embed.allowed_documents))
    empty_sources = Sources(tables=lambda *a: [], doc_card=lambda *a: None, search=lambda *a: [], tags=())
    out1 = expand({"ctx": ctx_no_embed, "payload": req_no_embed.model_dump(mode="json")}, empty_sources)
    assert out1["warnings"] == [NO_EMBED_WARNING]

    req_no_pub = AnalysisJobRequest.model_validate({
        **base, "dataVersion": {"id": 1, "duckdbPath": "d.duckdb", "embed": "m@c"},
    })
    ctx_no_pub = JobContext(job_id="j2", as_of_date=req_no_pub.as_of_date,
                            allowed_document_version_ids=frozenset(),
                            **_scope(req_no_pub.data_version, req_no_pub.allowed_documents))
    out2 = expand({"ctx": ctx_no_pub, "payload": req_no_pub.model_dump(mode="json")}, empty_sources)
    assert out2["warnings"] == [NO_PUBLIC_DOC_WARNING]


def test_retry_does_not_leak_other_claim_public_doc_chunk_via_canvas_hits():
    # A의 검색으로 전역 lines에 저장된 공용 문서 조각(cardIds 포함)이 다음 회차 canvas_hits를 통해
    # 같은 공용 문서 카드에 연결된 무태그 주장 B의 후보로 유입되지 않는다(#450 Codex 리뷰 Major 1)
    class ClaimOnlySources(FakeSources):
        def search(self, ctx_, query, company, versions):
            if "주장A" in query:
                return [Chunk(document_version_id="70", title="SKT 공시 원문 2026Q1", source="공시",
                              company="SKT", text="A전용조각", published_date=date(2026, 5, 15))]
            return []

    payload = copy.deepcopy(PAYLOAD)
    payload["canvas"]["cards"] = [
        {"id": "p1", "kind": "doc", "docId": "pub-70"},
        {"id": "m1", "kind": "memo", "text": "주장A에 대한 근거를 찾는다."},
        {"id": "m2", "kind": "memo", "text": "주장B에 대한 근거를 찾는다."},
    ]
    payload["canvas"]["links"] = [
        {"id": "l1", "source": "m1", "target": "p1", "memo": None},
        {"id": "l2", "source": "m2", "target": "p1", "memo": None},
    ]
    payload["allowed_documents"] = [
        {"document_id": "pub-70", "document_version_id": "70", "doc_version": "dart:skt-2026q1@1",
         "company": "SKT", "published_date": "2026-05-15"},
    ]
    seen_cands: dict[str, list[list[dict]]] = {}

    def extract(data, _):
        return {
            "memos": [{"key": m["key"], "kind": "의견"} for m in data["memoSentences"]],
            "claims": [{"id": m["key"], "text": m["text"], "tags": [], "company": "SKT"}
                       for m in data["memoSentences"]],
        }

    def judge(data, _):
        text = data["claim"]["text"]
        seen_cands.setdefault(text, []).append(data["candidates"])
        doc = next((c for c in data["candidates"] if c["cite"] == "[doc:70]"), None)
        if doc:
            return {"evidence": [{"cite": "[doc:70]", "fit": "공시 원문 조각", "ok": True}],
                    "verdict": "보통", "need": None, "nextQuery": None}
        return {"evidence": [], "verdict": "부족", "need": "추가 근거 필요",
                "nextQuery": "주장B 재검색" if data["retriesLeft"] and not data["queries"][1:] else None}

    result, *_ = run(llm=FakeLLM(extract=extract, judge=judge), sources=ClaimOnlySources(),
                     payload=payload, context=scope_ctx())
    assert check_result(JobType.ANALYSIS, result) is None
    by_text = {c["text"]: c for c in result["review"]["claims"]}
    assert by_text["주장A에 대한 근거를 찾는다."]["verdict"] == "보통"
    assert seen_cands["주장A에 대한 근거를 찾는다."][0][0]["linked"] is True
    assert by_text["주장B에 대한 근거를 찾는다."]["verdict"] == "부족"
    assert len(seen_cands["주장B에 대한 근거를 찾는다."]) == 2
    assert all(cands == [] for cands in seen_cands["주장B에 대한 근거를 찾는다."])


def test_deadline_stops_retry_searches_and_keeps_prior_verdicts(monkeypatch):
    # 재검색 도중 실행 시간 상한을 넘기면 남은 외부 검색을 시작하지 않고, 호출 제한 시간에도 남은 예산을 반영한 뒤
    # 기존 판정으로 마무리한다(#450 Codex 리뷰 Major 2)
    clock = {"now": 0.0}
    monkeypatch.setattr("analysis.graph.time.monotonic", lambda: clock["now"])
    retry_calls: list[tuple[float, float | None]] = []

    class SlowRetrySources(FakeSources):
        def search(self, ctx_, query, company, versions, *, timeout=None):
            if query.startswith("재검색"):
                retry_calls.append((clock["now"], timeout))
                clock["now"] += 50.0
            return []

    payload = copy.deepcopy(PAYLOAD)
    payload["canvas"]["cards"] = [
        {"id": f"m{i}", "kind": "memo", "text": f"주장 {i}을 검토한다."} for i in range(10)
    ]
    payload["canvas"]["links"] = []
    payload["allowed_documents"] = [
        {"document_id": "pub-70", "document_version_id": "70", "doc_version": "dart:skt-2026q1@1",
         "company": "SKT", "published_date": "2026-05-15"},
    ]

    def extract(data, _):
        return {
            "memos": [{"key": m["key"], "kind": "의견"} for m in data["memoSentences"]],
            "claims": [{"id": m["key"], "text": m["text"], "tags": [], "company": "SKT"}
                       for m in data["memoSentences"]],
        }

    def always_short(data, _):
        return {"evidence": [], "verdict": "부족", "need": "추가 근거",
                "nextQuery": f"재검색-{data['claim']['id']}-{len(data['queries'])}"}

    result, llm, _ = run(llm=FakeLLM(extract=extract, judge=always_short), sources=SlowRetrySources(),
                         payload=payload, context=scope_ctx(), deadline_seconds=180.0)
    assert check_result(JobType.ANALYSIS, result) is None
    assert retry_calls == [(0.0, 180.0), (50.0, 130.0), (100.0, 80.0), (150.0, 30.0)]
    assert llm.count("judge") == 10  # 첫 판정 10건만 실행되고, 상한 이후 재판정은 실행되지 않는다
    assert all(c["verdict"] == "부족" for c in result["review"]["claims"])
    assert result["meta"]["warnings"].count("실행 시간 상한을 넘어 남은 다시 찾기를 멈췄습니다.") == 1


def test_deadline_stops_between_narrow_and_general_retry_search(monkeypatch):
    # 같은 주장의 좁힌 재검색이 상한을 넘기면 이어지는 일반 재검색을 시작하지 않고 기존 판정으로 마무리한다
    clock = {"now": 0.0}
    monkeypatch.setattr("analysis.graph.time.monotonic", lambda: clock["now"])
    retry_versions: list[list[str] | None] = []

    class SlowNarrowSources(FakeSources):
        def search(self, ctx_, query, company, versions, *, timeout=None):
            if query == "재검색":
                retry_versions.append(versions)
                clock["now"] += 100.0
            return []

    payload = copy.deepcopy(PAYLOAD)
    payload["canvas"]["cards"] = [
        {"id": "p1", "kind": "doc", "docId": "pub-70"},
        {"id": "m1", "kind": "memo", "text": "공용 문서 연결 주장이다."},
    ]
    payload["canvas"]["links"] = [{"id": "l1", "source": "m1", "target": "p1", "memo": None}]
    payload["allowed_documents"] = [
        {"document_id": "pub-70", "document_version_id": "70", "doc_version": "dart:skt-2026q1@1",
         "company": "SKT", "published_date": "2026-05-15"},
    ]

    def extract(data, _):
        return {
            "memos": [{"key": m["key"], "kind": "의견"} for m in data["memoSentences"]],
            "claims": [{"id": m["key"], "text": m["text"], "tags": [], "company": "SKT"}
                       for m in data["memoSentences"]],
        }

    def short(data, _):
        return {"evidence": [], "verdict": "부족", "need": "추가 근거", "nextQuery": "재검색"}

    result, llm, _ = run(llm=FakeLLM(extract=extract, judge=short), sources=SlowNarrowSources(),
                         payload=payload, context=scope_ctx(), deadline_seconds=80.0)
    assert check_result(JobType.ANALYSIS, result) is None
    assert retry_versions == [["70"]]  # 좁힌 검색만 실행되고 일반 검색(None)은 시작하지 않는다
    assert llm.count("judge") == 1
    assert result["review"]["claims"][0]["verdict"] == "부족"
    assert "실행 시간 상한을 넘어 남은 다시 찾기를 멈췄습니다." in result["meta"]["warnings"]


class BatchedSources(FakeSources):
    def __init__(self):
        super().__init__()
        self.rounds: list[int] = []

    def search_many(self, ctx, requests):
        self.rounds.append(len(requests))
        return [self.search(ctx, *r) for r in requests]

    def build(self):
        return replace(super().build(), search_many=self.search_many)


def test_batched_search_gives_the_same_result_as_one_by_one():
    single, batched = FakeSources(), BatchedSources()
    expected = run(sources=single)[0]
    got = run(sources=batched)[0]
    rounds = batched.rounds
    assert got == expected
    assert batched.searches == single.searches
    assert sum(rounds) == len(single.searches) and len(rounds) < len(single.searches)


def test_batched_search_keeps_claims_finished_before_the_deadline():
    class Partial(BatchedSources):
        def search_many(self, ctx, requests, **kw):
            done = [self.search(ctx, *r) for r in requests]
            raise SearchDeadlineExceeded([done[0], *[None] * (len(done) - 1)])

    claims = {cid: {"text": cid, "queries": [], "company": "SKT", "tags": [], "candidates": [], "retries": 0,
                    "cardId": None} for cid in ("c1", "c2")}
    state = {"ctx": ctx(), "payload": PAYLOAD, "claims": claims, "pending": ["c1", "c2"]}
    out = search_node(state, Partial().build())
    assert out["claims"]["c1"]["queries"] == ["c1"] and out["claims"]["c2"] == {"nextQuery": None}
    assert out["pending"] == [] and out["warnings"] == [DEADLINE_WARNING]
