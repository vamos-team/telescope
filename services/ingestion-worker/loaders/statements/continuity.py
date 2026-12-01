"""개념 잇기 — 회사가 바꾼 태그를 따라가 지금 쓰는 개념과 줄 단위 주석을 붙인다. 명세: docs/ai/statement-loading.md 5.7"""
from __future__ import annotations

from collections import Counter, defaultdict

from .from_doc import _tolerance, clean, norm

LIVE_REPORTS = 4
MIN_VOTES = 2
MIN_SHARE = 0.6
_MAX_HOPS = 10


def link(rows: list[dict], live_reports: int = LIVE_REPORTS) -> dict[tuple, tuple[str | None, str]]:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        groups[(r["corp_code"], r["statement"], r["scope"])].append(r)
    return {(*key, concept): result for key, facts in groups.items()
            for concept, result in _link_group(_Group(facts, live_reports)).items()}


def _period_key(f: dict) -> tuple:
    return f["period_type"], f["start_date"], f["end_date"], f["members"]


class _Group:
    def __init__(self, facts: list[dict], live_reports: int):
        self.facts = facts
        self._order = {rc: i for i, rc in enumerate(sorted({(f["report_end"], f["rcept_no"]) for f in facts}))}
        ends = sorted({end for end, _ in self._order})[-live_reports:]
        recent = {i for (end, _), i in self._order.items() if end in ends}
        self.live = {f["concept"] for f in facts if self.index(f) in recent and not f["concept"].startswith("doc")}
        self.by_key: dict[tuple, list] = defaultdict(list)
        self.last_use: dict[str, int] = {}
        self.labels: dict[str, set] = defaultdict(set)
        self.label_use: dict[str, list] = defaultdict(list)
        self.used_in: dict[str, set] = defaultdict(set)
        for f in facts:
            i = self.index(f)
            self.by_key[_period_key(f)].append((i, f["concept"], f["value"], f["decimals"]))
            self.last_use[f["concept"]] = max(self.last_use.get(f["concept"], -1), i)
            self.used_in[f["concept"]].add(i)
            if norm(f["label"]):
                self.labels[f["concept"]].add(norm(f["label"]))
                self.label_use[norm(f["label"])].append((i, f["concept"]))

    def index(self, f: dict) -> int:
        return self._order[(f["report_end"], f["rcept_no"])]

    def together(self, a: str, b: str) -> bool:
        return bool(self.used_in[a] & self.used_in[b])

    def next_by_value(self, concept: str) -> tuple[str, str, int] | None:
        votes: Counter = Counter()
        for f in self.facts:
            if f["concept"] != concept or f["members"] or not f["value"]:
                continue
            later = [(i, k) for i, k, v, d in self.by_key[_period_key(f)]
                     if i > self.index(f) and v is not None and abs(v - f["value"]) <= _tolerance(f["decimals"], d)]
            if not later:
                continue
            newest = max(i for i, _ in later)
            used = {k for i, k in later if i == newest}
            k = next(iter(used))
            if len(used) == 1 and concept not in used and not k.startswith("doc") and not self.together(concept, k):
                votes[k] += 1
        top = next((k for k, _ in votes.most_common()), None)
        if top and votes[top] >= MIN_VOTES and votes[top] / sum(votes.values()) >= MIN_SHARE:
            return top, "same_value", votes[top]
        return None

    def next_by_label(self, concept: str) -> tuple[str, str, int] | None:
        after = {k for label in self.labels[concept] for i, k in self.label_use[label]
                 if i > self.last_use[concept] and k != concept and not k.startswith("doc") and not self.together(concept, k)}
        return (next(iter(after)), "same_label", 0) if len(after) == 1 else None


def _link_group(g: _Group) -> dict[str, tuple[str | None, str]]:
    nxt: dict[str, tuple[str, str, int]] = {}
    for c in g.last_use:
        found = None if c in g.live else g.next_by_value(c) or g.next_by_label(c)
        if found:
            nxt[c] = found
    final = _follow_to_live(g, nxt)
    _keep_stronger_of_rows_seen_together(g, final)
    return {c: (c, "same") if c in g.live else final[c][:2] if c in final else (None, "none") for c in g.last_use}


def _follow_to_live(g: _Group, nxt: dict[str, tuple[str, str, int]]) -> dict[str, tuple[str, str, int]]:
    final: dict[str, tuple[str, str, int]] = {}
    for c in g.last_use:
        cur, first, seen = c, None, {c}
        while cur not in g.live and cur in nxt and len(seen) <= _MAX_HOPS and nxt[cur][0] not in seen:
            first = first or nxt[cur]
            cur = nxt[cur][0]
            seen.add(cur)
        if c not in g.live and first and not g.together(c, cur):
            final[c] = (cur, first[1], first[2])
    return final


def _keep_stronger_of_rows_seen_together(g: _Group, final: dict[str, tuple[str, str, int]]) -> None:
    by_target: dict[str, list] = defaultdict(list)
    for c, (cur, _, _) in final.items():
        by_target[cur].append(c)
    for cur, sources in by_target.items():
        strength = lambda c: (bool(g.labels[c] & g.labels[cur]), final[c][2], c)
        for c in sorted(sources, key=strength, reverse=True):
            if c in final and any(o in final and o != c and g.together(c, o) and strength(o) > strength(c) for o in sources):
                del final[c]


def lines(rows: list[dict], mapping: dict[tuple, tuple]) -> dict[tuple, tuple[list, list]]:
    tags: dict[tuple, dict] = defaultdict(dict)
    names: dict[tuple, dict] = defaultdict(dict)
    line_of = {}
    for r in rows:
        g = (r["corp_code"], r["statement"], r["scope"])
        line = (*g, mapping.get((*g, r["concept"]), (None, ""))[0] or r["concept"])
        line_of[(*g, r["concept"])] = line
        when = (r["report_end"], r["rcept_no"])
        tags[line][r["concept"]] = min(tags[line].get(r["concept"], when), when)
        if norm(r["label"]):
            old = names[line].get(norm(r["label"]))
            if old is None or when < old[0]:
                names[line][norm(r["label"])] = (when, clean(r["label"]))
    return {k: (sorted(tags[line], key=tags[line].get), [n for _, n in sorted(names[line].values())])
            for k, line in line_of.items()}


_ROWS = """
SELECT DISTINCT fl.corp_code, coalesce(fl.amends, f.rcept_no) AS rcept_no, CAST(fl.period_end AS VARCHAR) AS report_end,
       a.statement, f.scope, f.concept,
       a.label, f.period_type, CAST(f.start_date AS VARCHAR) AS start_date, CAST(f.end_date AS VARCHAR) AS end_date,
       array_to_string(f.members, ',') AS members, CAST(f.value AS DOUBLE) AS value, f.decimals
FROM fact f JOIN fact_annotation a USING (rcept_no, seq) JOIN filing fl USING (rcept_no)
"""


def annotate(con) -> dict:
    cur = con.execute(_ROWS)
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    mapping = link(rows)
    line = lines(rows, mapping)
    cands: dict[tuple, list] = defaultdict(list)
    for corp, statement, scope, concept, names in con.execute("""
            SELECT DISTINCT fl.corp_code, a.statement, f.scope, f.concept, a.candidate_names
            FROM fact_annotation a JOIN fact f USING (rcept_no, seq) JOIN filing fl USING (rcept_no)
            WHERE len(a.candidate_names) > 0 ORDER BY ALL""").fetchall():
        k = (corp, statement, scope, mapping.get((corp, statement, scope, concept), (None, ""))[0] or concept)
        cands[k] = list(dict.fromkeys(cands[k] + names))
    con.execute("CREATE TEMP TABLE concept_now (corp_code VARCHAR, statement VARCHAR, scope VARCHAR, concept VARCHAR, "
                "current_concept VARCHAR, current_basis VARCHAR, line_tags VARCHAR[], line_names VARCHAR[], "
                "candidate_names VARCHAR[])")
    if mapping:
        con.executemany("INSERT INTO concept_now VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        [[*k, *v, *line[k], cands.get((*k[:3], v[0] or k[3]), [])] for k, v in mapping.items()])
    con.execute("""
      UPDATE fact_annotation SET current_concept = m.current_concept, current_basis = m.current_basis,
                                 line_tags = m.line_tags, line_names = m.line_names, candidate_names = m.candidate_names FROM (
        SELECT a.rcept_no, a.seq, a.role_code, a.display_order, n.current_concept, n.current_basis, n.line_tags,
               n.line_names, n.candidate_names
        FROM fact_annotation a JOIN fact f USING (rcept_no, seq) JOIN filing fl USING (rcept_no)
        JOIN concept_now n ON n.corp_code = fl.corp_code AND n.statement = a.statement AND n.scope = f.scope
             AND n.concept = f.concept) m
      WHERE fact_annotation.rcept_no = m.rcept_no AND fact_annotation.seq = m.seq
        AND fact_annotation.role_code = m.role_code AND fact_annotation.display_order = m.display_order""")
    con.execute("DROP TABLE concept_now")
    return dict(Counter(basis for _, basis in mapping.values()))
