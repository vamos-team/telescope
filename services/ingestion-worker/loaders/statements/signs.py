"""부호 표시 — 부호 표기가 달라지는 줄과 합계가 맞는 부호를 붙인다. 명세: docs/ai/statement-loading.md 5.8"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from itertools import product

from .from_doc import _tolerance

MAX_UNKNOWN = 8
_BEGIN = "dart_EquityAtBeginningOfPeriod"
_ENDS = ("ifrs-full_Equity", "dart_EquityAtEndOfPeriod")
_TOTAL_CHANGE = "ifrs-full_ChangesInEquity"

_ROWS = """
SELECT a.rcept_no, a.seq, a.role_code, a.display_order, fl.corp_code, CAST(fl.period_end AS VARCHAR) AS report_end,
       f.source, a.statement, f.scope, f.concept, coalesce(a.current_concept, f.concept) AS line, f.period_type,
       CAST(f.start_date AS VARCHAR) AS start_date, CAST(f.end_date AS VARCHAR) AS end_date,
       array_to_string(f.members, ',') AS members, CAST(f.value AS DOUBLE) AS value, f.decimals, a.negated
FROM fact_annotation a JOIN fact f USING (rcept_no, seq) JOIN filing fl USING (rcept_no)
"""


def flag(rows: list[dict]) -> set[tuple]:
    shown: dict[tuple, set] = defaultdict(set)
    values: dict[tuple, list] = defaultdict(list)
    for r in rows:
        k = (r["corp_code"], r["statement"], r["scope"], r["line"])
        if r["source"] == "xbrl" and r["negated"] is not None and r["value"]:
            shown[k].add(bool(r["negated"]))
        if r["value"]:
            values[(*k, r["period_type"], r["start_date"], r["end_date"], r["members"])].append(
                (r["rcept_no"], r["value"], r["decimals"]))
    out = {k for k, v in shown.items() if len(v) == 2}
    for k, vals in values.items():
        if any(a[0] != b[0] and a[1] * b[1] < 0 and abs(a[1] + b[1]) <= _tolerance(a[2], b[2])
               for i, a in enumerate(vals) for b in vals[i + 1:]):
            out.add(k[:4])
    return out


def _solve(total, terms, unknown: list[int]):
    slots = (["total"] if total[1] else []) + unknown
    if not slots or len(slots) > MAX_UNKNOWN:
        return None
    found = []
    for signs in product((1, -1), repeat=len(slots)):
        s = dict(zip(slots, signs))
        lhs = abs(total[0]) * s["total"] if total[1] else total[0]
        rhs = sum(w * (abs(v) * s[i] if i in s else v) for i, (w, v) in enumerate(terms))
        if abs(lhs - rhs) <= total[2]:
            found.append(s)
            if len(found) > 1:
                return None
    return found[0] if found else None


def by_sum(rows: list[dict], arcs: list[dict], flagged: set[tuple]) -> dict[tuple, str]:
    line_of = {(r["corp_code"], r["statement"], r["scope"], r["concept"]): r["line"] for r in rows}
    filings: dict[str, dict] = {}
    for r in rows:
        f = filings.setdefault(r["rcept_no"], {"corp": r["corp_code"], "end": r["report_end"], "roles": {}, "facts": defaultdict(dict)})
        f["roles"][r["role_code"]] = (r["statement"], r["scope"])
        ctx = (r["period_type"], r["start_date"], r["end_date"], r["members"])
        f["facts"][(r["statement"], r["scope"])].setdefault(ctx, {}).setdefault(r["line"], []).append(r)
    own: dict[tuple, dict] = defaultdict(lambda: defaultdict(list))
    for a in arcs:
        f = filings.get(a["rcept_no"])
        if f is None or a["role_code"] not in f["roles"] or not a["weight"]:
            continue
        kind = f["roles"][a["role_code"]]
        line = lambda c: line_of.get((f["corp"], *kind, c), c)
        own[(a["rcept_no"], kind)][line(a["parent"])].append((line(a["child"]), a["weight"]))
    lenders: dict[tuple, list] = defaultdict(list)
    for (rcept, kind) in own:
        lenders[(filings[rcept]["corp"], kind)].append((filings[rcept]["end"], rcept))
    days = lambda a, b: abs((date.fromisoformat(a) - date.fromisoformat(b)).days)

    votes: dict[tuple, set] = defaultdict(set)
    for rcept, f in filings.items():
        for kind, by_ctx in f["facts"].items():
            rel = own.get((rcept, kind))
            if rel is None and lenders.get((f["corp"], kind)):
                rel = own[(min(lenders[(f["corp"], kind)], key=lambda t: (days(t[0], f["end"]), t[1]))[1], kind)]
            rel = rel or {}
            up = {c: (p, w) for p, kids in rel.items() for c, w in kids}
            is_flagged = lambda line: (f["corp"], *kind, line) in flagged

            def toward_top(line, up=up):
                sign, seen = 1, set()
                while line in up and line not in seen:
                    seen.add(line)
                    line, w = up[line]
                    sign = sign if w > 0 else -sign
                return sign

            def check(total_row, parts):
                one = [(w, r) for w, r in parts if r["value"]]
                unknown = [i for i, (_, r) in enumerate(one) if is_flagged(r["line"])]
                tol = sum(_tolerance(r["decimals"]) for r in [total_row] + [r for _, r in one])
                got = _solve((total_row["value"], is_flagged(total_row["line"]), tol), [(w, r["value"]) for w, r in one], unknown)
                if got is None:
                    return
                for i in unknown:
                    r = one[i][1]
                    votes[(r["rcept_no"], r["seq"], r["role_code"], r["display_order"])].add(
                        "+" if got[i] * toward_top(r["line"]) > 0 else "-")
                if "total" in got:
                    r = total_row
                    votes[(r["rcept_no"], r["seq"], r["role_code"], r["display_order"])].add(
                        "+" if got["total"] * toward_top(r["line"]) > 0 else "-")

            single = lambda ctx, line: by_ctx[ctx][line][0] if len(by_ctx[ctx].get(line, ())) == 1 else None
            for ctx, lines in by_ctx.items():
                for parent, kids in rel.items():
                    total = single(ctx, parent)
                    if total is None or not total["value"]:
                        continue
                    parts = [(w, single(ctx, c)) for c, w in kids]
                    if any(len(by_ctx[ctx].get(c, ())) > 1 for c, _ in kids):
                        continue
                    check(total, [(w, r) for w, r in parts if r is not None])
                if kind[0] != "SCE" or ctx[0] != "duration":
                    continue
                begin = next((rs[0] for rs in lines.values() if len(rs) == 1 and rs[0]["concept"] == _BEGIN), None)
                ends = [rs[0] for c in (("instant", None, ctx[2], ctx[3]), ctx) for rs in by_ctx.get(c, {}).values()
                        if len(rs) == 1 and rs[0]["concept"] in _ENDS and rs[0]["period_type"] == c[0]]
                if begin is None or not ends:
                    continue
                skip = set(rel) | {begin["line"], *(e["line"] for e in ends), line_of.get((f["corp"], *kind, _TOTAL_CHANGE), _TOTAL_CHANGE)}
                changes = [(float(toward_top(line)), rs[0]) for line, rs in lines.items() if line not in skip and len(rs) == 1]
                check(ends[0], [(1.0, begin)] + changes)
    return {k: next(iter(v)) for k, v in votes.items() if len(v) == 1}


def annotate(con) -> dict:
    cur = con.execute(_ROWS)
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    cur = con.execute("SELECT rcept_no, role_code, parent, child, weight FROM calculation")
    arcs = [dict(zip([d[0] for d in cur.description], r)) for r in cur.fetchall()]
    flagged = flag(rows)
    signs = by_sum(rows, arcs, flagged)
    con.execute("CREATE TEMP TABLE sign_now (rcept_no VARCHAR, seq INTEGER, role_code VARCHAR, display_order INTEGER, "
                "sign_varies BOOLEAN, sign_by_sum VARCHAR)")
    data = [[r["rcept_no"], r["seq"], r["role_code"], r["display_order"],
             (r["corp_code"], r["statement"], r["scope"], r["line"]) in flagged,
             signs.get((r["rcept_no"], r["seq"], r["role_code"], r["display_order"]))] for r in rows]
    if data:
        con.executemany("INSERT INTO sign_now VALUES (?, ?, ?, ?, ?, ?)", data)
    con.execute("""UPDATE fact_annotation SET sign_varies = s.sign_varies, sign_by_sum = s.sign_by_sum FROM sign_now s
                   WHERE fact_annotation.rcept_no = s.rcept_no AND fact_annotation.seq = s.seq
                     AND fact_annotation.role_code = s.role_code AND fact_annotation.display_order = s.display_order""")
    con.execute("DROP TABLE sign_now")
    marked = [d for d in data if d[4]]
    return {"lines": len(flagged), "facts": len(marked), "+": sum(d[5] == "+" for d in marked),
            "-": sum(d[5] == "-" for d in marked), "none": sum(d[5] is None for d in marked)}
