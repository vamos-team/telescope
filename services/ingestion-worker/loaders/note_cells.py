"""retrieval 공시 주석 표(services/retrieval/stores/duckdb/tables.py `_note_table`)가 돌려주는 칸. 명세: docs/ai/document-loading.md 5.2"""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

SCOPE_AXIS = "ifrs-full_ConsolidatedAndSeparateFinancialStatementsAxis"
CONSOLIDATED = "ifrs-full_ConsolidatedMember"
SEPARATE = "ifrs-full_SeparateMember"
_STRUCTURAL = ("Table", "Axis", "Domain", "Member", "LineItems")


def served(con, rcept_no: str, roles: dict[str, str]) -> tuple[dict[str, set], dict[str, set]]:
    if not roles:
        return {}, {}
    q = lambda sql, args: con.execute(sql, args).fetchall()
    defaults = {src: dst for src, dst, arcrole in reversed(q(
        "SELECT src, dst, arcrole FROM main.definition WHERE rcept_no = ? ORDER BY role_uri, ord, dst", [rcept_no]))
        if arcrole.rsplit("/", 1)[-1] == "dimension-default"}
    facts: dict[str, dict] = defaultdict(lambda: defaultdict(lambda: defaultdict(dict)))
    for concept, context, ptype, start, end, value, dims in q("""
            SELECT n.concept, n.context_id, x.period_type, x.start_date, x.end_date, n.value,
                   (SELECT list(d.axis || '=' || d.member ORDER BY d.axis) FROM main.context_dim d
                    WHERE d.rcept_no = n.rcept_no AND d.context_id = n.context_id)
            FROM main.fact_numeric n JOIN main.context x USING (rcept_no, context_id)
            WHERE n.rcept_no = ? AND n.value IS NOT NULL ORDER BY n.seq""", [rcept_no]):
        scope, combo = CONSOLIDATED, []
        for d in dims or []:
            axis, member = d.split("=", 1)
            if axis == SCOPE_AXIS:
                scope = member
            elif defaults.get(axis) != member:
                combo.append((axis, member))
        key = (ptype, start if ptype == "duration" else None, end)
        facts[scope][concept][tuple(combo)].setdefault(key, (context, abs(float(value))))
    uris = list(roles.values())
    shown: dict[tuple, set] = defaultdict(set)
    for uri, ptype, start, end, scope in q(f"""
            SELECT DISTINCT a.role_uri, x.period_type, x.start_date, x.end_date, coalesce(s.member, ?)
            FROM main.fact_annotation a JOIN main.fact_numeric n USING (rcept_no, seq)
            JOIN main.context x USING (rcept_no, context_id)
            LEFT JOIN main.context_dim s ON s.rcept_no = n.rcept_no AND s.context_id = n.context_id AND s.axis = ?
            WHERE a.rcept_no = ? AND a.role_uri IN ({",".join("?" * len(uris))}) AND n.value IS NOT NULL""",
            [CONSOLIDATED, SCOPE_AXIS, rcept_no, *uris]):
        shown[(uri, scope)].add((ptype, start if ptype == "duration" else None, end))
    edges: dict[str, list] = defaultdict(list)
    for uri, p, c, o, pl in q(f"""SELECT role_uri, parent, child, ord, preferred_label FROM main.presentation
                                  WHERE rcept_no = ? AND role_uri IN ({",".join("?" * len(uris))})""", [rcept_no, *uris]):
        edges[uri].append((p, c, o, (pl or "").rsplit("/", 1)[-1]))
    out_facts: dict[str, set] = {}
    out_values: dict[str, set] = {}
    for code, uri in roles.items():
        scope = SEPARATE if code.endswith("5") else CONSOLIDATED
        hits = _cells(edges.get(uri, []), facts.get(scope, {}), shown.get((uri, scope), set()))
        if hits:
            out_facts[code] = {(c, ctx) for c, ctx, _ in hits}
            out_values[code] = {v for _, _, v in hits}
    return out_facts, out_values


def _cells(edges: list, facts: dict, shown: set) -> list[tuple[str, str, float]]:
    items, members = _items(edges)
    rows, seen = [], set()
    for c, name, axes in items:
        if _structural(c) or c not in facts:
            continue
        for combo in facts[c]:
            if all(a in axes and (not members.get(a) or m in members[a]) for a, m in combo) and (c, name, combo) not in seen:
                seen.add((c, name, combo))
                rows.append((c, name, combo))
    used = [facts[c][combo] for c, _, combo in rows]
    periods = shown or {k for v in used for k in v}
    periods = {k for k in periods if k[0] == "duration"} or set(periods)
    if any(k[0] == "duration" for k in periods):
        placed = {(c, combo, k if k[0] != "duration" else ("instant", None, k[1] - timedelta(days=1)
                                                           if name.startswith("periodStart") else k[2]))
                  for c, name, combo in rows for k in periods}
        periods |= {k for v, (c, _, combo) in zip(used, rows) for k in v
                    if k[0] == "instant" and (not shown or k in shown) and (c, combo, k) not in placed}
    out = []
    for v, (c, name, _) in zip(used, rows):
        for k in periods:
            hit = v.get(k)
            if hit is None and k[0] == "duration":
                hit = v.get(("instant", None, k[1] - timedelta(days=1) if name.startswith("periodStart") else k[2]))
            if hit:
                out.append((c, hit[0], hit[1]))
    return out


def _items(edges: list) -> tuple[list[tuple], dict[str, set]]:
    kids: dict[str, list] = defaultdict(list)
    children: set[str] = set()
    for p, c, o, name in dict.fromkeys(edges):
        kids[p].append((o or 0, c, name))
        children.add(c)
    for v in kids.values():
        v.sort(key=lambda t: (t[0], t[1]))
    members: dict[str, set] = defaultdict(set)

    def table_axes(table: str) -> tuple[str, ...]:
        axes = tuple(a for _, a, _ in kids.get(table, []) if a.endswith("Axis") and a != SCOPE_AXIS)
        for a in axes:
            stack = [a]
            while stack:
                for _, m, _ in kids.get(stack.pop(), []):
                    if m not in members[a]:
                        members[a].add(m)
                        stack.append(m)
        return axes

    out: list[tuple] = []

    def walk(node: str, name: str, ancestors: tuple[str, ...], axes: tuple[str, ...]) -> None:
        if node in ancestors:
            return
        out.append((node, name, axes))
        here = ancestors + (node,)
        sibling_axes = tuple(a for _, t, _ in kids.get(node, []) if t.endswith("Table") for a in table_axes(t))
        own_axes = table_axes(node) if node.endswith("Table") else ()
        for _, c, cname in kids.get(node, []):
            if c.endswith(("Axis", "Domain", "Member")) or (c.endswith("Table") and not kids.get(c)):
                continue
            walk(c, cname, here, sibling_axes or own_axes or axes)

    for root in [p for p in kids if p not in children]:
        walk(root, "", (), ())
    return out, members


def _structural(concept: str) -> bool:
    return concept.endswith(_STRUCTURAL) or concept.lower().endswith("lineitems")
