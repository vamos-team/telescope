"""공시 표 검색(api-spec 4.1). 화면 데모(services/frontend/src/local/server.ts searchQuestion)와 같은 방법:
질문을 회사명과 낱말로 나누고(조사·불용어 제외), 낱말마다 계정 이름 검색(문자 bigram BM25, 질의 bigram을 모두
가진 계정만)과 개념 사전 확장(지표 이름·별칭 → 표준 개념이 같은 행)을 RRF로 합쳐 표 단위로 묶는다.
두 방법으로 못 찾은 행은 적재기가 붙인 후보 계정명으로 찾아 뒤에 붙인다(후보 일치, #984).
그래도 못 찾은 행은 적재 때 만든 이름 벡터와 질문 벡터로 찾아 맨 뒤에 붙인다(뜻 일치, #1006).
회사가 나오면 그 회사 표만.
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from typing import Any

import duckdb
import numpy as np

from errors import EmbedUnavailable
from stores.companies import Companies
from stores.duckdb.metrics import METRICS, Metric
from stores.duckdb.tables import build_tables, filings, load_statements

_COMPANIES = ((re.compile(r"^(sk브로드밴드|skb(?![a-z]))", re.I), "SK브로드밴드"),
              (re.compile(r"^(skt|sk텔레콤)", re.I), "SKT"), (re.compile(r"^(kt(?![a-z])|케이티)", re.I), "KT"),
              (re.compile(r"^(lgu|lg유플러스|엘지)", re.I), "LGU+"))
_STOP = {"이유", "얼마", "어떻게", "무엇", "알려줘", "비교", "추이", "얼마나", "어때", "보여줘", "찾아줘", "줘",
         "알려주세요", "보여주세요", "찾아주세요", "기준"}
_MEANING_MIN = 0.5     # 뜻 일치 하한
_MEANING_GAP = 0.1     # 가장 가까운 이름보다 이만큼 넘게 먼 이름은 버린다
_JOSA = re.compile(r"(으로|에서|이유는|은|는|이|가|을|를|의|에|와|과|도|로)$")
_YEAR = re.compile(r"^(?:(\d{4})(?:년도?)?|'?(\d{2})년도?|fy(\d{2}|\d{4}))$")
_QUARTER = re.compile(r"^(?:([1-4])분기|([1-4])q|q([1-4]))$")
_YEAR_QUARTER = re.compile(r"^(?:(\d{2}|\d{4})(?:년도?)?([1-4])분기|([1-4])q'?(\d{2}|\d{4})|(\d{2}|\d{4})'?q([1-4]))$")
_TERM = {"상반기": (2,), "반기": (2,), "분기": (1, 3)}
_BASIS = {"연결": "연결", "별도": "별도", "연결기준": "연결", "별도기준": "별도"}
_WHOLE = "재무제표"


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "").lower()


def _bigrams(s: str) -> list[str]:
    s = _norm(s)
    return [s] if len(s) < 2 else [s[i:i + 2] for i in range(len(s) - 1)]


class _BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.2, b: float = 0.75) -> None:
        self.docs, self.k1, self.b = docs, k1, b
        n = len(docs) or 1
        self.avg = sum(len(d) for d in docs) / n or 1
        df = Counter(g for d in docs for g in set(d))
        self.idf = {g: math.log(1 + (n - f + 0.5) / (f + 0.5)) for g, f in df.items()}

    def scores(self, query: list[str]) -> list[float]:
        out = []
        for d in self.docs:
            tf = Counter(d)
            s = 0.0
            for g in query:
                f = tf.get(g, 0)
                if f:
                    s += self.idf[g] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * len(d) / self.avg))
            out.append(s)
        return out


def parse_question(q: str, extra: dict[str, str] | None = None) -> tuple[list[str], list[str]]:
    """질문을 회사 이름과 낱말로 나눈다. 지금 4곳은 고정 패턴으로, 판의 대상 회사 표에만 있는 회사(#904)는
    `extra`(소문자 짧은 이름·정식 이름 → 회사 이름)로 찾는다."""
    companies: list[str] = []
    words: list[str] = []
    q = re.sub(r"\bLG\s+U\+", "LGU+", q, flags=re.I)
    for w in re.sub(r"[?？!.,·]", " ", q).split():
        co = next((name for pat, name in _COMPANIES if pat.match(w)), None) or (extra or {}).get(w.lower())
        if co:
            if co not in companies:
                companies.append(co)
            continue
        if len(w) >= 3:                     # '감가'처럼 두 글자 낱말은 조사로 보지 않는다
            w = _JOSA.sub("", w)
        if len(w) >= 2 and w not in _STOP:
            words.append(w)
    return companies, words


@dataclass(frozen=True)
class Period:
    years: frozenset[int] = frozenset()
    quarters: frozenset[int] = frozenset()
    bases: frozenset[str] = frozenset()
    whole: bool = False
    pairs: frozenset[tuple[int, int]] = frozenset()

    def __bool__(self) -> bool:
        return bool(self.years or self.quarters or self.bases or self.whole or self.pairs)

    def fits(self, table: dict[str, Any]) -> bool:
        end = table.get("period") or ""
        year, month = (int(end[:4]), int(end[5:7])) if len(end) >= 7 else (None, None)
        loose = bool(self.years or self.quarters)
        when = ((self.pairs and (year, month // 3 if month and month % 3 == 0 else None) in self.pairs)
                or (loose and (not self.years or year in self.years)
                    and (not self.quarters or month in {q * 3 for q in self.quarters}))
                or not (self.pairs or loose))
        return bool(when) and (not self.bases or table.get("basis") in self.bases)


def _year(text: str | None) -> int | None:
    if not text:
        return None
    y = int(text)
    return y if y >= 1990 else 2000 + y if y < 100 else None


def parse_period(words: list[str], known: set[int] | None = None) -> tuple[Period, list[str]]:
    """낱말에서 기간·연결/별도·'재무제표'(표 전체)를 떼어 낸다(#1004)."""
    years, quarters, pairs, bases, whole, rest = set(), set(), set(), set(), False, []
    for w in words:
        n = _norm(w)
        if n.endswith(_WHOLE):
            whole = True
            if head := n[:-len(_WHOLE)]:
                p, left = parse_period([head], known)
                years |= p.years
                quarters |= p.quarters
                pairs |= p.pairs
                bases |= p.bases
                rest += left
            continue
        if n in _BASIS:
            bases.add(_BASIS[n])
            continue
        if n in _TERM:
            quarters.update(_TERM[n])
            continue
        if m := _YEAR_QUARTER.match(n):
            y = _year(m.group(1) or m.group(4) or m.group(5))
            if y and (known is None or y in known):
                pairs.add((y, int(m.group(2) or m.group(3) or m.group(6))))
                continue
        if m := _QUARTER.match(n):
            quarters.add(int(next(g for g in m.groups() if g)))
            continue
        if ((m := _YEAR.match(n)) and (y := _year(next(g for g in m.groups() if g)))
                and (known is None or y in known)):
            years.add(y)
            continue
        rest.append(w)
    return Period(frozenset(years), frozenset(quarters), frozenset(bases), whole, frozenset(pairs)), rest


@dataclass
class _Row:
    table: dict[str, Any]
    r: int
    label: str
    grp: str
    std: str | None
    grams: list[str]
    cands: tuple[tuple[str, frozenset[str]], ...] = ()


_CANDIDATES = """
SELECT corp_code, concept, name FROM (
  SELECT fl.corp_code, f.concept, unnest(a.candidate_names) AS name
  FROM fact_annotation a JOIN fact_numeric f USING (rcept_no, seq) JOIN filing fl USING (rcept_no)
  UNION
  SELECT NULL, concept, match_label FROM concept_match WHERE relation IN ('same', 'candidate'))
WHERE coalesce(name, '') <> '' ORDER BY ALL
"""


def _candidate_names(cur) -> dict[tuple[str | None, str], dict[str, tuple[str, frozenset[str]]]]:
    """(회사, 개념) → 후보 이름. 공시 이름표는 그 회사 것만, concept_match 후보는 회사 None(#1004)."""
    out: dict[tuple[str | None, str], dict[str, tuple[str, frozenset[str]]]] = defaultdict(dict)
    for corp, concept, name in cur.execute(_CANDIDATES).fetchall():
        out[(corp, concept)].setdefault(_norm(name), (name, frozenset(_bigrams(name))))
    return out


class TableIndex:
    """판 하나의 재무제표 표 행 색인. 판마다 한 번 만든다(OpenVersion.memo)."""

    def __init__(self, cur, same: dict[str, str]) -> None:
        self.rows: list[_Row] = []
        loaded = load_statements(cur)
        companies = Companies.of(cur)  # 이 판의 대상 회사 표(#904). 공시마다 다시 읽지 않게 한 번만
        # 질문에서 판에만 있는 회사를 찾는 낱말(지금 4곳은 고정 패턴)
        self.company_words = companies.extra_words()
        names = _candidate_names(cur)
        self.years: set[int] = set()
        for f in filings(cur):
            for t in build_tables(cur, f, same=same, loaded=loaded, companies=companies):
                meta = {k: t[k] for k in ("tableId", "company", "title", "basis", "period", "unit", "rceptDate")}
                if t["period"]:
                    self.years.add(int(t["period"][:4]))
                for row in t["rows"]:
                    own = {**names.get((None, row["conceptId"]), {}), **names.get((t["corpCode"], row["conceptId"]), {})}
                    cands = tuple(v for n, v in own.items() if n != _norm(row["label"]))
                    self.rows.append(_Row(meta, row["r"], row["label"], row["grp"], row["stdConceptId"],
                                          _bigrams(row["label"]), cands))
        self.bm25 = _BM25([x.grams for x in self.rows])
        self.embed, self.name_rows, self.vectors = _name_vectors(cur, self.rows)

    def meaning_hits(self, vector: list[float], skip, ok, k: int) -> list[tuple[int, str, float]]:
        """질문 벡터와 가까운 이름을 가진 행. 행 점수는 그 행 이름들 중 가장 가까운 이름의 점수다.
        1위와의 간격은 회사·기간·기준 시점 조건 안의 이름끼리 잰다."""
        q = np.asarray(vector, dtype=np.float32)
        if q.shape != (self.vectors.shape[1],) or not np.isfinite(q).all():
            return []
        sim = self.vectors @ q
        best: dict[int, tuple[float, str]] = {}
        floor = _MEANING_MIN
        for j in np.argsort(-sim):
            v = float(sim[j])
            if v < floor:
                break
            name, rows = self.name_rows[j]
            seen = [i for i in rows if ok(i)]
            if seen and floor == _MEANING_MIN:
                floor = max(_MEANING_MIN, v - _MEANING_GAP)
            for i in seen:
                if i not in skip and i not in best:
                    best[i] = (v, name)
            if len(best) >= k:
                break
        return [(i, n, v) for i, (v, n) in sorted(best.items(), key=lambda t: (-t[1][0], t[0]))[:k]]

    def search_word(self, word: str, k: int = 20, allowed: set[int] | None = None) -> dict[str, dict[str, Any]]:
        """낱말 하나로 찾은 행을 표별로 묶는다. allowed(행 번호)가 있으면 그 행만 순위를 매긴다.
        회사·기준 시점 거르기를 상위 k*3개를 자르기 전에 해야, 다른 회사 행에 밀려 결과가 비지 않는다."""
        ok = (lambda i: True) if allowed is None else allowed.__contains__
        qg = _bigrams(word)
        scores = self.bm25.scores(qg)
        direct = sorted(((i, s) for i, s in enumerate(scores)
                         if s > 0 and ok(i) and all(g in self.rows[i].grams for g in qg)), key=lambda t: -t[1])[:200]
        rankings = [[(i, "직접 일치") for i, _ in direct]]
        concept = []
        for m in _matching_metrics(word):
            stds = set(m.concepts) | {c for cs in m.company_concepts.values() for c in cs}
            concept += [(i, f"대응: {m.name}") for i, x in enumerate(self.rows) if x.std in stds and ok(i)]
        rankings.append(concept)

        fused: dict[int, float] = defaultdict(float)
        why: dict[int, str] = {}
        for ranking in rankings:
            for rank, (i, w) in enumerate(ranking):
                fused[i] += 1 / (60 + rank)
                why.setdefault(i, w)
        by_table: dict[str, dict[str, Any]] = {}
        top = sorted(fused, key=lambda i: -fused[i])[:k * 3]
        for i in top:
            x = self.rows[i]
            e = by_table.setdefault(x.table["tableId"], {**x.table, "score": 0.0, "cand": 0.0, "hits": []})
            e["score"] += fused[i]
            e["hits"].append({"r": x.r, "label": x.label, "grp": x.grp, "why": why[i]})
        for rank, (i, name) in enumerate(self._candidate_hits(qg, fused, ok)[:k * 3 - len(top)]):
            x = self.rows[i]
            e = by_table.setdefault(x.table["tableId"], {**x.table, "score": 0.0, "cand": 0.0, "hits": []})
            e["cand"] += 1 / (60 + rank)
            e["hits"].append({"r": x.r, "label": x.label, "grp": x.grp, "why": f"후보 일치: {name}"})
        return by_table

    def _candidate_hits(self, qg: list[str], skip, ok) -> list[tuple[int, str]]:
        found = []
        for i, x in enumerate(self.rows):
            if not x.cands or i in skip or not ok(i):
                continue
            hit = [name for name, grams in x.cands if all(g in grams for g in qg)]
            if hit:
                name = min(hit, key=lambda n: (len(_norm(n)), n))
                found.append((len(_norm(name)), i, name))
        return [(i, name) for _, i, name in sorted(found)[:200]]


def _name_vectors(cur, rows: list[_Row]) -> tuple[str | None, list[tuple[str, list[int]]], np.ndarray]:
    try:
        embed = cur.execute("SELECT embed FROM name_vector_model").fetchone()
        stored = cur.execute("SELECT name, vector FROM name_vector ORDER BY name").fetchall()
    except duckdb.CatalogException:
        return None, [], np.zeros((0, 0), dtype=np.float32)
    by_name: dict[str, list[int]] = defaultdict(list)
    for i, x in enumerate(rows):
        for name in {x.label, *(n for n, _ in x.cands)}:
            by_name[name].append(i)
    kept = [(n, v) for n, v in stored if n in by_name]
    if not embed or not kept:
        return None, [], np.zeros((0, 0), dtype=np.float32)
    return embed[0], [(n, by_name[n]) for n, _ in kept], np.asarray([v for _, v in kept], dtype=np.float32)


def _matching_metrics(word: str) -> list[Metric]:
    """낱말에 대응하는 지표. 넓게 걸리지 않게 단계별로 하나만 쓴다:
    1) 이름·별칭과 같음  2) 낱말을 품은 별칭('현금흐름' → 영업·투자·재무활동 현금흐름)
    3) 낱말 안에 든 별칭 중 가장 긴 것('영업이익률' → 영업이익). '유형자산감가상각비'가 '자산'·'감가상각비'에 걸리지 않는다."""
    nq = _norm(word)
    if len(nq) < 2:
        return []
    names = [(m, [a for a in (_norm(x) for x in (m.name, *m.aliases)) if len(a) >= 2]) for m in METRICS]
    exact = [m for m, ns in names if nq in ns]
    if exact:
        return exact
    wider = [m for m, ns in names if any(nq in a for a in ns)]
    if wider:
        return wider
    inside = [(max((len(a) for a in ns if a in nq), default=0), m) for m, ns in names]
    longest = max((n for n, _ in inside), default=0)
    return [m for n, m in inside if longest and n == longest]


def search_tables(index: TableIndex, q: str, as_of: date | None = None, limit: int = 20,
                  embedder=None) -> list[dict[str, Any]]:
    companies, words = parse_question(q, getattr(index, "company_words", None))
    period, words = parse_period(words, getattr(index, "years", None))
    allowed = None
    if companies or period or as_of is not None:
        allowed = {i for i, x in enumerate(index.rows)
                   if (not companies or x.table["company"] in companies) and period.fits(x.table)
                   and (as_of is None or date.fromisoformat(x.table["rceptDate"]) <= as_of)}
    by_table: dict[str, dict[str, Any]] = {}
    # 회사명·기간·'재무제표'만 있으면 계정 이름으로 찾을 낱말이 없다. 그 조건의 표를 모두 후보로 둔다(아래에서 최근 공시 순).
    # 집합을 그대로 돌면 공시일이 같은 표끼리 순서가 실행마다 달라져서 행 번호 순으로 돈다.
    if (companies or period) and not words:
        for i in sorted(allowed):
            t = index.rows[i].table
            by_table.setdefault(t["tableId"], {**t, "score": 0.0, "hits": []})
    # 낱말이 둘 이상이면 모든 낱말이 한 행에 같이 맞는 행을 먼저 둔다('배당금의 수취' → '배당금수취' 행)
    if len(words) > 1:
        grams = [set(_bigrams(w)) for w in words]
        for i, x in enumerate(index.rows):
            if (allowed is None or i in allowed) and all(g <= set(x.grams) for g in grams):
                e = by_table.setdefault(x.table["tableId"], {**x.table, "score": 0.0, "hits": []})
                if not any(h["r"] == x.r for h in e["hits"]):
                    e["score"] = max(e["score"], 2.0)
                    e["hits"].append({"r": x.r, "label": x.label, "grp": x.grp, "why": "모든 낱말 일치"})
    for w in words or ([] if companies or period else [q]):
        # 표 이름에 낱말이 있으면 그 표도 후보다('SKT 재무상태표'). 계정 이름이 맞은 표보다 앞에 오게 1.0을 준다
        nw = _norm(w)
        for i, x in enumerate(index.rows):
            if (allowed is None or i in allowed) and nw in _norm(x.table["title"]):
                by_table.setdefault(x.table["tableId"], {**x.table, "score": 1.0, "hits": []})
        for tid, r in index.search_word(w, allowed=allowed).items():
            e = by_table.get(tid)
            if e is None:
                by_table[tid] = {**r, "hits": list(r["hits"])}
                continue
            e["score"] += r["score"]
            e["cand"] = e.get("cand", 0.0) + r["cand"]
            e["hits"] += [h for h in r["hits"] if all(x["r"] != h["r"] for x in e["hits"])]
    if words and embedder is not None and getattr(index, "embed", None):
        _add_meaning(index, embedder, " ".join(words), by_table, allowed)
    out = list(by_table.values())
    for r in out:
        r["hits"].sort(key=lambda h: (h["why"] != "모든 낱말 일치", h["why"].startswith("뜻 일치"),
                                      h["why"].startswith("후보 일치"),
                                      len(_norm(h["label"])) if h["why"] == "모든 낱말 일치" else 0))
    out.sort(key=lambda r: r["rceptDate"], reverse=True)     # 점수가 같으면 최근 공시 먼저
    out.sort(key=lambda r: (-r["score"], -r.get("cand", 0.0) if r["score"] == 0 else 0.0,
                            -r.get("sem", 0.0) if r["score"] == 0 and not r.get("cand") else 0.0))
    return [{k: v for k, v in r.items() if k not in ("rceptDate", "cand", "sem")} | {"score": round(r["score"], 6)}
            for r in out[:limit]]


def _add_meaning(index: TableIndex, embedder, text: str, by_table: dict[str, dict[str, Any]],
                 allowed: set[int] | None) -> None:
    try:
        vector = embedder.encode(index.embed, text)
    except EmbedUnavailable:
        return
    hit = {(t["tableId"], h["r"]) for t in by_table.values() for h in t["hits"]}
    skip = {i for i, x in enumerate(index.rows) if (x.table["tableId"], x.r) in hit}
    ok = (lambda i: True) if allowed is None else allowed.__contains__
    for i, name, v in index.meaning_hits(vector, skip, ok, 60):
        x = index.rows[i]
        e = by_table.setdefault(x.table["tableId"], {**x.table, "score": 0.0, "hits": []})
        e["sem"] = max(e.get("sem", 0.0), v)
        e["hits"].append({"r": x.r, "label": x.label, "grp": x.grp, "why": f"뜻 일치: {name}"})
