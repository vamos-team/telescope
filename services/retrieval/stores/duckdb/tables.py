"""공시 표 조회(api-spec 4.2). tableId = {접수번호}:{role 코드}, 예 20260515000123:D210000.

표는 그 role의 표시 구조(presentation) 순서대로 행을 만들고, 행마다 그 공시의 숫자 사실 중
표의 연결/별도와 같은 사실(다른 차원이 없는 것)을 열(기간)별로 채운다.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from errors import TableGone, TableNotFound
from stores.duckdb import xbrl
from stores.duckdb.companies import company_name

_DURATION_NAMES = ("당기", "전기", "전전기")
_QUARTERLY = {"11012", "11014"}          # 반기·3분기: 3개월 값과 누적 값이 함께 있다


def get_table(cur, table_id: str, as_of: date | None = None, same: dict[str, str] | None = None) -> dict[str, Any]:
    """표 하나. 없으면 TableNotFound, 정정공시로 빠졌으면 TableGone(supersededBy 포함)."""
    parsed = xbrl.parse_table_id(table_id)
    if parsed is None or not xbrl.is_statement(parsed[1]):
        raise TableNotFound("표를 찾을 수 없습니다.", tableId=table_id)
    rcept_no, code = parsed
    filing = _filing(cur, rcept_no)
    if filing is None:
        superseded = superseded_by(cur, rcept_no, code, same=same)
        if superseded is not None and (as_of is None or superseded["rceptDate"] <= as_of):
            raise TableGone("정정공시로 바뀐 표입니다.", tableId=table_id, supersededBy=superseded["tableId"])
        raise TableNotFound("표를 찾을 수 없습니다.", tableId=table_id)
    if as_of is not None and filing["rcept_date"] > as_of:
        raise TableNotFound("기준 시점 이후에 공시된 표입니다.", tableId=table_id)
    tables = build_tables(cur, filing, codes={code}, same=same)
    if not tables:
        raise TableNotFound("표를 찾을 수 없습니다.", tableId=table_id)
    return tables[0]


def superseded_by(cur, old_rcept_no: str, code: str, same: dict[str, str] | None = None) -> dict[str, Any] | None:
    """정정 전 접수번호를 replaces에 담은 정정본을 찾는다(api-spec 4.2: 역방향으로 찾기).
    정정본이 있으면 {tableId, rceptDate}. 정정본에서 같은 표가 실제로 만들어질 때만 tableId를 주고,
    아니면(role이 없거나 값이 있는 행이 없으면) tableId는 None. 정정본이 없으면 None."""
    row = cur.execute("""
        SELECT rcept_no FROM filing WHERE list_contains(replaces, ?)
        ORDER BY rcept_no DESC LIMIT 1""", [old_rcept_no]).fetchone()
    if row is None:
        return None
    new = _filing(cur, row[0])
    built = build_tables(cur, new, codes={code}, same=same)
    return {"tableId": built[0]["tableId"] if built else None, "rceptDate": new["rcept_date"]}


def filings(cur, as_of: date | None = None) -> list[dict[str, Any]]:
    rows = cur.execute(f"""
        SELECT rcept_no, corp_code, report_code, rcept_date, period_end, loader_version, loaded_at
        FROM filing {"WHERE rcept_date <= ?" if as_of else ""} ORDER BY rcept_date DESC, rcept_no DESC""",
        [as_of] if as_of else []).fetchall()
    return [_filing_dict(r) for r in rows]


def build_tables(cur, filing: dict[str, Any], codes: set[str] | None = None,
                 same: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """공시 하나의 재무제표 표들(codes가 있으면 그 role만). 차원이 없는 사실만 쓴다."""
    rcept_no = filing["rcept_no"]
    roles = [(uri, xbrl.role_code(uri), d) for uri, d in cur.execute(
        "SELECT role_uri, definition FROM role WHERE rcept_no = ? ORDER BY role_uri", [rcept_no]).fetchall()]
    roles = [(uri, c, d) for uri, c, d in roles if xbrl.is_statement(c) and (codes is None or c in codes)]
    if not roles:
        return []
    same = same if same is not None else xbrl.same_matches(cur)
    edges: dict[str, list[tuple[str, str, float, bool]]] = defaultdict(list)
    preferred: dict[tuple[str, str, bool], str] = {}     # (role, 개념, 기초 여부) → 라벨 역할
    for uri, p, c, o, pl in cur.execute(f"""
            SELECT role_uri, parent, child, ord, preferred_label FROM presentation
            WHERE rcept_no = ? AND role_uri IN ({",".join("?" * len(roles))})""",
            [rcept_no, *[r[0] for r in roles]]).fetchall():
        name = (pl or "").rsplit("/", 1)[-1]
        start = name.startswith("periodStart")
        edges[uri].append((p, c, o, start))
        preferred.setdefault((uri, c, start), name)
    labels: dict[str, dict[str, str]] = defaultdict(dict)
    for concept, role, text in cur.execute(
            "SELECT concept, role, text FROM label WHERE rcept_no = ? AND lang = 'ko'", [rcept_no]).fetchall():
        labels[concept].setdefault(role, text)
    facts = _facts(cur, rcept_no)
    shown = _shown_periods(cur, rcept_no)

    out = []
    for uri, code, definition in sorted(roles, key=lambda r: r[1]):
        scope = xbrl.SCOPE_MEMBER[xbrl.basis_of(code)]
        table = _table(filing, uri, code, definition, edges.get(uri, []), preferred, labels,
                       facts.get(scope, {}), shown.get((uri, scope), set()), same)
        if table["rows"]:
            out.append(table)
    return out


# ---- 내부 ----

def _filing(cur, rcept_no: str) -> dict[str, Any] | None:
    row = cur.execute("""
        SELECT rcept_no, corp_code, report_code, rcept_date, period_end, loader_version, loaded_at
        FROM filing WHERE rcept_no = ?""", [rcept_no]).fetchone()
    return _filing_dict(row) if row else None


def _filing_dict(r) -> dict[str, Any]:
    keys = ("rcept_no", "corp_code", "report_code", "rcept_date", "period_end", "loader_version", "loaded_at")
    return dict(zip(keys, r))


def _facts(cur, rcept_no: str) -> dict[str, dict[str, dict[tuple, tuple]]]:
    """연결/별도 구성요소 → 개념 → (기간 종류, 시작, 끝) → (값, 단위). 연결/별도 말고 다른 축이 붙은 사실은 뺀다.
    같은 개념·기간이 여러 번 나오면 앞(seq가 작은) 것."""
    out: dict[str, dict[str, dict[tuple, tuple]]] = defaultdict(lambda: defaultdict(dict))
    for concept, ptype, start, end, value, num, den, scope in cur.execute("""
            SELECT n.concept, x.period_type, x.start_date, x.end_date, n.value, u.numerator, u.denominator,
                   coalesce(s.member, ?) AS scope
            FROM fact_numeric n
            JOIN context x USING (rcept_no, context_id)
            LEFT JOIN unit u USING (rcept_no, unit_id)
            LEFT JOIN context_dim s ON s.rcept_no = n.rcept_no AND s.context_id = n.context_id AND s.axis = ?
            WHERE n.rcept_no = ? AND n.value IS NOT NULL
              AND NOT EXISTS (SELECT 1 FROM context_dim d WHERE d.rcept_no = n.rcept_no
                              AND d.context_id = n.context_id AND d.axis <> ?)
            ORDER BY n.seq""", [xbrl.CONSOLIDATED_MEMBER, xbrl.SCOPE_AXIS, rcept_no, xbrl.SCOPE_AXIS]).fetchall():
        key = (ptype, start if ptype == "duration" else None, end)
        out[scope][concept].setdefault(key, (float(value), xbrl.unit_ko(num, den)))
    return out


def _shown_periods(cur, rcept_no: str) -> dict[tuple[str, str], set[tuple]]:
    """(role, 연결/별도) → 적재기가 그 role에 싣는다고 본 사실들의 기간(fact_annotation.role_uri).
    _facts와 같이 연결/별도 말고 다른 축이 붙은 사실은 뺀다(부문별 값의 기간이 열로 들어오지 않게).
    여러 표에 함께 나오는 개념(당기순이익 등)이 다른 표의 기간을 열로 끌고 오지 않게, 열은 이것으로 정한다."""
    out: dict[tuple[str, str], set[tuple]] = defaultdict(set)
    for uri, ptype, start, end, scope in cur.execute("""
            SELECT DISTINCT a.role_uri, x.period_type, x.start_date, x.end_date, coalesce(s.member, ?)
            FROM fact_annotation a
            JOIN fact_numeric n USING (rcept_no, seq)
            JOIN context x USING (rcept_no, context_id)
            LEFT JOIN context_dim s ON s.rcept_no = n.rcept_no AND s.context_id = n.context_id AND s.axis = ?
            WHERE a.rcept_no = ? AND a.role_uri IS NOT NULL
              AND NOT EXISTS (SELECT 1 FROM context_dim d WHERE d.rcept_no = n.rcept_no
                              AND d.context_id = n.context_id AND d.axis <> ?)""",
            [xbrl.CONSOLIDATED_MEMBER, xbrl.SCOPE_AXIS, rcept_no, xbrl.SCOPE_AXIS]).fetchall():
        out[(uri, scope)].add((ptype, start if ptype == "duration" else None, end))
    return out


def _columns(shown: set[tuple], facts: dict[str, dict[tuple, tuple]], concepts: list[str]) -> list[tuple]:
    """열(기간). 기간이 있는 값(손익·현금흐름)이 있으면 그 기간만 열로 쓰고, 잔액(시점) 값은 열의 끝(또는 시작)에서 읽는다."""
    periods = shown or {k for c in concepts for k in facts[c]}
    durations = {k for k in periods if k[0] == "duration"}
    return sorted(durations or periods, key=lambda k: (k[2], -_days(k)), reverse=True)


def _cell(values: dict[tuple, tuple], col: tuple, period_start: bool) -> tuple | None:
    hit = values.get(col)
    if hit is not None or col[0] != "duration":
        return hit
    at = col[1] - timedelta(days=1) if period_start else col[2]     # 기간 표의 잔액 행: 기초는 시작 전날, 기말은 끝 날
    return values.get(("instant", None, at))


def _table(filing, uri, code, definition, edges, preferred, labels, facts, shown, same) -> dict[str, Any]:
    order, parent = xbrl.display_order(edges)
    # 행 = (개념, 기초 여부). 기초·기말 현금처럼 같은 개념이 두 행일 수 있다
    items = [(c, start) for c, start in order if not xbrl.is_structural(c) and c in facts]
    concepts = list(dict.fromkeys(c for c, _ in items))

    def label(c: str, start: bool = False) -> str:
        texts = labels.get(c, {})
        want = preferred.get((uri, c, start)) or preferred.get((uri, c, False)) or "label"
        return xbrl.clean_label(texts.get(want) or texts.get("label") or c)

    periods = _columns(shown, facts, concepts)
    cells_of = {it: [_cell(facts[it[0]], k, it[1]) for k in periods] for it in items}
    items = [it for it in items if any(cells_of[it])]
    concepts = list(dict.fromkeys(c for c, _ in items))
    keep = [j for j in range(len(periods)) if any(cells_of[it][j] for it in items)]   # 값이 하나도 없는 열은 뺀다
    periods = [periods[j] for j in keep]
    cells_of = {it: [cells_of[it][j] for j in keep] for it in items}
    rows = []
    for r, (c, start) in enumerate(items):
        ancestors = []
        up = parent.get(c)
        while up is not None:
            if not xbrl.is_structural(up):
                ancestors.append(up)
            up = parent.get(up)
        ancestors.reverse()
        if ancestors and ancestors[0] not in parent:      # 맨 위 묶음 제목(예: 재무상태표 [개요])은 뺀다
            ancestors = ancestors[1:]
        names = [label(a) for a in ancestors]
        cells = cells_of[(c, start)]
        rows.append({
            "r": r, "label": label(c, start), "path": " > ".join(names), "grp": names[-1] if names else "",
            "depth": len(ancestors), "notes": [],
            "values": [v[0] if v else None for v in cells],
            "acodes": [c if v else None for v in cells],
            "conceptId": c, "stdConceptId": xbrl.std_concept(c, same),
        })
    units = [u for c in concepts for v, u in facts[c].values() if u]
    unit = "원" if "원" in units else (units[0] if units else "")
    basis = xbrl.basis_of(code)
    return {
        "tableId": xbrl.table_id(filing["rcept_no"], code),
        "rceptNo": filing["rcept_no"],
        "company": company_name(filing["corp_code"]),
        "corpCode": filing["corp_code"],
        "title": xbrl.title_of(definition),
        "noteNo": None,
        "rceptDate": filing["rcept_date"].isoformat(),
        "reportCode": filing["report_code"],
        "basis": xbrl.BASIS_KO[basis],
        "period": filing["period_end"].isoformat(),
        "unit": unit,
        "caption": [],
        "cols": [_col_name(k, filing) for k in periods],
        "colPeriods": [{"type": k[0], "start": k[1].isoformat() if k[1] else None, "end": k[2].isoformat()}
                       for k in periods],
        "rows": rows,
        "headerRows": 1,
        "labelCols": 1,
        "raw": [],
        "dataset": dataset(filing),
        "supersededBy": None,
    }


def dataset(filing: dict[str, Any]) -> dict[str, Any]:
    """행 순서가 같은 판(적재기 버전)과 적재 시각(api-spec 4.2)."""
    loaded = filing["loaded_at"]
    return {"version": filing["loader_version"], "loadedAt": loaded.isoformat(timespec="seconds") if loaded else None}


def _days(k: tuple) -> int:
    return (k[2] - k[1]).days if k[1] else 0


def _col_name(k: tuple, filing: dict[str, Any]) -> str:
    ptype, start, end = k
    off = xbrl.year_offset(end, filing["period_end"])
    base = _DURATION_NAMES[off] if 0 <= off < len(_DURATION_NAMES) else str(end.year)
    if ptype == "instant":
        if end == filing["period_end"]:
            return "당기말"
        if (end.month, end.day) == (12, 31) and 1 <= off < len(_DURATION_NAMES):   # 지난 회계연도 말
            return f"{base}말"
        return end.isoformat()
    if filing["report_code"] in _QUARTERLY:
        return f"{base} 3개월" if _days(k) < 100 else f"{base} 누적"
    return base
