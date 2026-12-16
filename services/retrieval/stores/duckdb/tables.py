"""공시 표 조회(api-spec 4.2). tableId = {접수번호}:{role 코드}, 예 20260515000123:D210000.

표는 그 role의 표시 구조(presentation) 순서대로 행을 만들고, 행마다 그 공시의 숫자 사실 중
표의 연결/별도와 같은 사실을 열(기간)별로 채운다.
  재무제표(D2~D5)  연결/별도 말고 다른 차원이 없는 사실만 쓴다.
  주석(D8 · U8)    하위 표(…Table)의 축으로 멤버를 행으로 펼친다. 행 = 계정 × 멤버, 열 = 기간.
                   행 식별자 rowKey = 'conceptId|축=멤버|…'(축 이름순, 합계(기본) 멤버는 뺀다).
행의 negated는 그 자리가 부호를 뒤집어 보여 주는 자리인지(표시용). values는 원본 값 그대로다.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from errors import TableGone, TableNotFound
from stores.companies import Companies, company_name
from stores.duckdb import xbrl
from stores.duckdb.doc_tables import find_note_doc_tables

_DURATION_NAMES = ("당기", "전기", "전전기")
_HANGUL = re.compile(r"[가-힣]")
_QUARTERLY = {"11012", "11014"}          # 반기·3분기: 3개월 값과 누적 값이 함께 있다


def get_table(cur, table_id: str, as_of: date | None = None, same: dict[str, str] | None = None) -> dict[str, Any]:
    """표 하나. 없으면 TableNotFound, 정정공시로 빠졌으면 TableGone(supersededBy 포함)."""
    parsed = xbrl.parse_table_id(table_id)
    if parsed is None or not (xbrl.is_statement(parsed[1]) or xbrl.is_note(parsed[1])):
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


def find_note_tables(cur, rcept_no: str, note_no: str, basis: str, as_of: date | None = None,
                     same: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """공시 하나에서 행이 가리키는 주석 번호(note_no)와 연결/별도(consolidated · separate)가 맞는 주석 표들.
    번호 하나가 여러 묶음으로 나뉘거나('9' → '9-1' · '9-2') 묶음 하나에 번호가 여럿이어도('18, 19') 찾는다(xbrl.note_matches).
    그래서 목록이다(번호순, 같으면 코드순). 값이 있는 행이 없는 주석(글 주석)과 기준 시점 뒤 공시는 빈 목록.
    XBRL 주석이 하나도 없는 공시(XBRL이 없거나 주석 없이 재무제표만 있는 공시)는 원문 주석 표를 같은 키로 찾는다
    (doc_tables.find_note_doc_tables). 항목의 source가 'xbrl'이면 XBRL 표, 'doc'이면 검산되지 않은 원문 표다.
    XBRL 주석이 있는 공시는 XBRL 표만 돌려주고 원문 표와 섞지 않는다."""
    filing = _filing(cur, rcept_no)
    if filing is not None and as_of is not None and filing["rcept_date"] > as_of:
        return []
    codes, has_notes = set(), False
    for uri, definition in cur.execute("SELECT role_uri, definition FROM role WHERE rcept_no = ?", [rcept_no]).fetchall():
        code = xbrl.role_code(uri)
        has_notes = has_notes or xbrl.is_note(code)
        if xbrl.is_note(code) and xbrl.basis_of(code) == basis and xbrl.note_matches(xbrl.note_title(definition)[0], note_no):
            codes.add(code)
    if not has_notes:
        return find_note_doc_tables(cur, rcept_no, note_no, basis, as_of=as_of)
    if not codes or filing is None:
        return []
    found = [{**{k: t[k] for k in ("tableId", "title", "noteNo", "basis")}, "source": "xbrl"}
             for t in build_tables(cur, filing, codes=codes, same=same)]
    return sorted(found, key=lambda t: ([int(x) for x in re.findall(r"\d+", t["noteNo"] or "")], t["tableId"]))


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


@dataclass(frozen=True)
class Statements:
    """모든 공시의 재무제표 값(_facts)과 열로 쓸 기간(_shown_periods). 접수번호로 나뉘어 있다."""
    facts: dict[str, Any]
    shown: dict[str, Any]


def load_statements(cur) -> Statements:
    """모든 공시의 재무제표 값을 한 번에 읽는다. 공시마다 따로 읽으면 검색 색인을 만드는 데 수십 초가 걸린다(#402).
    재무제표에 쓰는 role과 개념만 읽는다. 주석까지 읽으면 DuckDB 메모리 상한을 넘겨 느리거나 실패한다."""
    uris = [u for (u,) in cur.execute("SELECT DISTINCT role_uri FROM role").fetchall()
            if xbrl.is_statement(xbrl.role_code(u))]
    if not uris:
        return Statements({}, {})
    marks = ",".join("?" * len(uris))
    concepts = f"""n.concept IN (SELECT parent FROM presentation WHERE role_uri IN ({marks})
                                 UNION SELECT child FROM presentation WHERE role_uri IN ({marks}))"""
    return Statements(_facts(cur, concepts, [*uris, *uris]), _shown_periods(cur, f"a.role_uri IN ({marks})", uris))


def _korean_definition(cur, corp_code: str, code: str, definition: str) -> str:
    """영어로만 적힌 묶음 이름 → 같은 회사 다른 공시의 같은 묶음 코드 한국어 이름(#1004)."""
    if _HANGUL.search(definition or ""):
        return definition
    row = cur.execute("""SELECT r.definition FROM role r JOIN filing f USING (rcept_no)
        WHERE f.corp_code = ? AND r.role_uri LIKE ? AND regexp_matches(r.definition, '[가-힣]')
        ORDER BY r.rcept_no DESC LIMIT 1""", [corp_code, f"%role-{code}"]).fetchone()
    return row[0] if row else definition


def build_tables(cur, filing: dict[str, Any], codes: set[str] | None = None,
                 same: dict[str, str] | None = None, notes: bool = False,
                 loaded: Statements | None = None, companies: Companies | None = None) -> list[dict[str, Any]]:
    """공시 하나의 표들. codes가 있으면 그 role만(재무제표·주석). codes가 없으면 재무제표만, notes면 주석도.
    여러 공시의 재무제표를 만들 때는 load_statements로 한 번에 읽은 값을 loaded로 넘긴다.
    표의 회사 이름은 이 판의 대상 회사 표(#904)로 정한다. 여러 공시를 돌 때는 `companies`를 한 번 만들어 넘긴다."""
    rcept_no = filing["rcept_no"]
    roles = [(uri, xbrl.role_code(uri), d) for uri, d in cur.execute(
        "SELECT role_uri, definition FROM role WHERE rcept_no = ? ORDER BY role_uri", [rcept_no]).fetchall()]
    roles = [(uri, c, d) for uri, c, d in roles
             if (xbrl.is_statement(c) or (xbrl.is_note(c) and (notes or codes is not None)))
             and (codes is None or c in codes)]
    if not roles:
        return []
    roles = [(uri, c, _korean_definition(cur, filing["corp_code"], c, d) if xbrl.is_statement(c) else d)
             for uri, c, d in roles]
    filing = {**filing, "company_name": (companies or Companies.of(cur)).display_name(filing["corp_code"])}
    same = same if same is not None else xbrl.same_matches(cur)
    edges: dict[str, list[tuple[str, str, float, bool]]] = defaultdict(list)
    note_edges: dict[str, list[tuple[str, str, float, str]]] = defaultdict(list)
    preferred: dict[tuple[str, str, bool], str] = {}     # (role, 개념, 기초 여부) → 라벨 역할
    for uri, p, c, o, pl in cur.execute(f"""
            SELECT role_uri, parent, child, ord, preferred_label FROM presentation
            WHERE rcept_no = ? AND role_uri IN ({",".join("?" * len(roles))})""",
            [rcept_no, *[r[0] for r in roles]]).fetchall():
        name = (pl or "").rsplit("/", 1)[-1]
        start = name.startswith("periodStart")
        edges[uri].append((p, c, o, start))
        note_edges[uri].append((p, c, o, name))
        preferred.setdefault((uri, c, start), name)
    labels: dict[str, dict[str, str]] = defaultdict(dict)
    for concept, role, text in cur.execute(
            "SELECT concept, role, text FROM label WHERE rcept_no = ? AND lang = 'ko'", [rcept_no]).fetchall():
        labels[concept].setdefault(role, text)
    statements = [r for r in roles if xbrl.is_statement(r[1])]
    note_roles = [r for r in roles if xbrl.is_note(r[1])]

    out = []
    if statements:
        if loaded is None:
            facts = _facts(cur, "n.rcept_no = ?", [rcept_no], rcept_no).get(rcept_no, {})
            shown = _shown_periods(cur, "a.rcept_no = ?", [rcept_no], rcept_no).get(rcept_no, {})
        else:
            facts, shown = loaded.facts.get(rcept_no, {}), loaded.shown.get(rcept_no, {})
        for uri, code, definition in statements:
            scope = xbrl.SCOPE_MEMBER[xbrl.basis_of(code)]
            out.append(_table(filing, uri, code, definition, edges.get(uri, []), preferred, labels,
                              facts.get(scope, {}), shown.get((uri, scope), set()), same))
    if note_roles:
        defaults, ranks = _dimension_tree(cur, rcept_no)
        dim_facts = _dim_facts(cur, rcept_no, defaults)
        shown = _dim_shown_periods(cur, rcept_no, [r[0] for r in note_roles])
        for uri, code, definition in note_roles:
            scope = xbrl.SCOPE_MEMBER[xbrl.basis_of(code)]
            out.append(_note_table(filing, code, definition, note_edges.get(uri, []), labels, ranks,
                                   dim_facts.get(scope, {}), shown.get((uri, scope), set()), same))
    out = [t for t in out if t["rows"]]
    out.sort(key=lambda t: t["tableId"].split(":")[1])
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


def _only_dims(rcept_no: str | None) -> tuple[str, list[str]]:
    """공시 하나만 조회할 때(rcept_no) 차원도 그 공시 것만 읽게 하는 조건. 다른 공시의 차원까지 읽으면
    표 몇 개만 함께 조회해도 DuckDB 메모리 상한을 넘긴다(#426)."""
    return ("AND d.rcept_no = ?", [rcept_no]) if rcept_no else ("", [])


def _facts(cur, where: str, params: list[str], only_rcept_no: str | None = None) -> dict[str, dict[str, dict[str, dict[tuple, tuple]]]]:
    """조건(where)에 맞는 사실: 접수번호 → 연결/별도 구성요소 → 개념 → (기간 종류, 시작, 끝) → (값, 단위). 연결/별도 말고 다른 축이 붙은 사실은 뺀다.
    같은 개념·기간이 여러 번 나오면 앞(seq가 작은) 것."""
    out: dict[str, Any] = defaultdict(lambda: defaultdict(lambda: defaultdict(dict)))
    only, dims = _only_dims(only_rcept_no)
    for rcept_no, concept, ptype, start, end, value, num, den, scope in cur.execute(f"""
            SELECT n.rcept_no, n.concept, x.period_type, x.start_date, x.end_date, n.value, u.numerator, u.denominator,
                   coalesce(s.member, ?) AS scope
            FROM fact_numeric n
            JOIN context x USING (rcept_no, context_id)
            LEFT JOIN unit u USING (rcept_no, unit_id)
            LEFT JOIN context_dim s ON s.rcept_no = n.rcept_no AND s.context_id = n.context_id AND s.axis = ?
            WHERE {where} AND n.value IS NOT NULL
              AND NOT EXISTS (SELECT 1 FROM context_dim d WHERE d.rcept_no = n.rcept_no
                              AND d.context_id = n.context_id AND d.axis <> ? {only})
            ORDER BY n.rcept_no, n.seq""", [xbrl.CONSOLIDATED_MEMBER, xbrl.SCOPE_AXIS, *params, xbrl.SCOPE_AXIS, *dims]).fetchall():
        key = (ptype, start if ptype == "duration" else None, end)
        out[rcept_no][scope][concept].setdefault(key, (float(value), xbrl.unit_ko(num, den)))
    return out


def _shown_periods(cur, where: str, params: list[str], only_rcept_no: str | None = None) -> dict[str, dict[tuple[str, str], set[tuple]]]:
    """조건(where)에 맞는 것: 접수번호 → (role, 연결/별도) → 적재기가 그 role에 싣는다고 본 사실들의 기간(fact_annotation.role_uri).
    _facts와 같이 연결/별도 말고 다른 축이 붙은 사실은 뺀다(부문별 값의 기간이 열로 들어오지 않게).
    여러 표에 함께 나오는 개념(당기순이익 등)이 다른 표의 기간을 열로 끌고 오지 않게, 열은 이것으로 정한다."""
    out: dict[str, Any] = defaultdict(lambda: defaultdict(set))
    only, dims = _only_dims(only_rcept_no)
    for rcept_no, uri, ptype, start, end, scope in cur.execute(f"""
            SELECT DISTINCT a.rcept_no, a.role_uri, x.period_type, x.start_date, x.end_date, coalesce(s.member, ?)
            FROM fact_annotation a
            JOIN fact_numeric n USING (rcept_no, seq)
            JOIN context x USING (rcept_no, context_id)
            LEFT JOIN context_dim s ON s.rcept_no = n.rcept_no AND s.context_id = n.context_id AND s.axis = ?
            WHERE {where} AND a.role_uri IS NOT NULL
              AND NOT EXISTS (SELECT 1 FROM context_dim d WHERE d.rcept_no = n.rcept_no
                              AND d.context_id = n.context_id AND d.axis <> ? {only})""",
            [xbrl.CONSOLIDATED_MEMBER, xbrl.SCOPE_AXIS, *params, xbrl.SCOPE_AXIS, *dims]).fetchall():
        out[rcept_no][(uri, scope)].add((ptype, start if ptype == "duration" else None, end))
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
            "rowKey": c, "negated": xbrl.negated(preferred.get((uri, c, start))),
        })
    units = [u for c in concepts for v, u in facts[c].values() if u]
    return _table_dict(filing, code, xbrl.title_of(definition), None, periods, rows, units)


def _table_dict(filing, code, title, note_no, periods, rows, units) -> dict[str, Any]:
    unit = "원" if "원" in units else (units[0] if units else "")
    basis = xbrl.basis_of(code)
    return {
        "tableId": xbrl.table_id(filing["rcept_no"], code),
        "rceptNo": filing["rcept_no"],
        "company": filing.get("company_name") or company_name(filing["corp_code"]),
        "corpCode": filing["corp_code"],
        "title": title,
        "noteNo": note_no,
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


# ---- 주석 표(차원 있는 표) ----

def _dimension_tree(cur, rcept_no: str) -> tuple[dict[str, str], dict[tuple[str, str], int]]:
    """정의 구조(공시 전체)에서 (축 → 합계(기본) 멤버, (축, 멤버) → 순서). 순서는 축의 도메인에서 깊이 우선으로
    내려가며 처음 나온 자리(도메인이 0). 정의 구조는 '…a'처럼 글자가 붙은 묶음에 있어 묶음을 가리지 않고 읽는다."""
    defaults: dict[str, str] = {}
    domains: dict[str, str] = {}
    kids: dict[str, dict[str, float]] = defaultdict(dict)
    for src, dst, arcrole, o in cur.execute("""
            SELECT src, dst, arcrole, ord FROM definition WHERE rcept_no = ?
            ORDER BY role_uri, ord, dst""", [rcept_no]).fetchall():
        kind = arcrole.rsplit("/", 1)[-1]
        if kind == "dimension-default":
            defaults.setdefault(src, dst)
        elif kind == "dimension-domain":
            domains.setdefault(src, dst)
        elif kind == "domain-member":
            kids[src].setdefault(dst, o or 0)
    ranks: dict[tuple[str, str], int] = {}
    for axis, domain in domains.items():
        stack, seen = [domain], set()
        while stack:
            m = stack.pop()
            if m in seen:
                continue
            seen.add(m)
            ranks[(axis, m)] = len(seen) - 1
            stack += [c for c, _ in sorted(kids.get(m, {}).items(), key=lambda t: (t[1], t[0]), reverse=True)]
    return defaults, ranks


def _dim_facts(cur, rcept_no: str, defaults: dict[str, str]) -> dict[str, dict[str, dict[tuple, dict[tuple, tuple]]]]:
    """연결/별도 구성요소 → 개념 → 멤버 조합 → (기간 종류, 시작, 끝) → (값, 단위).
    멤버 조합은 연결/별도 축과 합계(기본) 멤버를 뺀 ((축, 멤버), …)를 축 이름순으로. 같은 자리가 여러 번이면 앞(seq가 작은) 것."""
    out: dict[str, dict[str, dict[tuple, dict[tuple, tuple]]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(dict)))
    for concept, ptype, start, end, value, num, den, dims in cur.execute("""
            SELECT n.concept, x.period_type, x.start_date, x.end_date, n.value, u.numerator, u.denominator,
                   (SELECT list(d.axis || '=' || d.member ORDER BY d.axis) FROM context_dim d
                    WHERE d.rcept_no = ? AND d.context_id = n.context_id) AS dims
            FROM fact_numeric n
            JOIN context x USING (rcept_no, context_id)
            LEFT JOIN unit u USING (rcept_no, unit_id)
            WHERE n.rcept_no = ? AND n.value IS NOT NULL
            ORDER BY n.seq""", [rcept_no, rcept_no]).fetchall():
        scope, combo = xbrl.CONSOLIDATED_MEMBER, []
        for d in dims or []:
            axis, member = d.split("=", 1)
            if axis == xbrl.SCOPE_AXIS:
                scope = member
            elif defaults.get(axis) != member:
                combo.append((axis, member))
        key = (ptype, start if ptype == "duration" else None, end)
        out[scope][concept][tuple(combo)].setdefault(key, (float(value), xbrl.unit_ko(num, den)))
    return out


def _dim_shown_periods(cur, rcept_no: str, uris: list[str]) -> dict[tuple[str, str], set[tuple]]:
    """(role, 연결/별도) → 적재기가 그 role에 싣는다고 본 사실들의 기간. 재무제표와 달리 차원이 있는 사실도 센다."""
    out: dict[tuple[str, str], set[tuple]] = defaultdict(set)
    for uri, ptype, start, end, scope in cur.execute(f"""
            SELECT DISTINCT a.role_uri, x.period_type, x.start_date, x.end_date, coalesce(s.member, ?)
            FROM fact_annotation a
            JOIN fact_numeric n USING (rcept_no, seq)
            JOIN context x USING (rcept_no, context_id)
            LEFT JOIN context_dim s ON s.rcept_no = n.rcept_no AND s.context_id = n.context_id AND s.axis = ?
            WHERE a.rcept_no = ? AND a.role_uri IN ({",".join("?" * len(uris))}) AND n.value IS NOT NULL""",
            [xbrl.CONSOLIDATED_MEMBER, xbrl.SCOPE_AXIS, rcept_no, *uris]).fetchall():
        out[(uri, scope)].add((ptype, start if ptype == "duration" else None, end))
    return out


def _note_items(edges: list[tuple[str, str, float, str]]) -> tuple[list[tuple], dict[str, set[str]]]:
    """표시 구조를 위에서부터 깊이 우선으로 펼친 자리들: (개념, 라벨 역할, 조상들, 축들).
    같은 개념이 여러 하위 표에 나오면 자리마다 따로 둔다. 축들은 …Table 밑에 걸린 축(연결/별도 축 제외)으로,
    그 Table과 같은 부모 아래 자리(보통 LineItems, 회사에 따라 계정이 바로 오기도 한다)와 Table 밑 자리에 내려간다.
    함께 (축 → 표시 구조에서 그 축 밑에 걸린 멤버들)을 돌려준다."""
    kids: dict[str, list[tuple[float, str, str]]] = defaultdict(list)
    children: set[str] = set()
    for p, c, o, name in dict.fromkeys(edges):
        kids[p].append((o or 0, c, name))
        children.add(c)
    for v in kids.values():
        v.sort(key=lambda t: (t[0], t[1]))
    members: dict[str, set[str]] = defaultdict(set)

    def table_axes(table: str) -> tuple[str, ...]:
        axes = tuple(a for _, a, _ in kids.get(table, []) if a.endswith("Axis") and a != xbrl.SCOPE_AXIS)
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
        if node in ancestors:            # 순환 방지
            return
        out.append((node, name, ancestors, axes))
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
    """주석에는 'Lineitems'처럼 대소문자가 다른 이름도 있다."""
    return xbrl.is_structural(concept) or concept.lower().endswith("lineitems")


def _note_table(filing, code, definition, edges, labels, ranks, facts, shown, same) -> dict[str, Any]:
    items, members = _note_items(edges)

    def label(c: str, name: str = "") -> str:
        texts = labels.get(c, {})
        return xbrl.clean_label(texts.get(name or "label") or texts.get("label") or c)

    def combo_order(axes: tuple[str, ...], combo: tuple) -> tuple:
        got = dict(combo)
        return tuple((ranks.get((a, got[a]), 10**6), label(got[a])) if a in got else (-1, "") for a in axes)

    rows_src = []                        # (개념, 라벨 역할, 조상들, 축들, 멤버 조합)
    seen: set[tuple] = set()
    for c, name, ancestors, axes in items:
        if _structural(c) or c not in facts:
            continue
        combos = [k for k in facts[c]
                  if all(a in axes and (not members.get(a) or m in members[a]) for a, m in k)]
        for combo in sorted(combos, key=lambda k: combo_order(axes, k)):
            key = (c, name, combo)
            if key not in seen:          # 같은 하위 표 모양이 두 번 걸린 같은 자리는 한 번만
                seen.add(key)
                rows_src.append((c, name, ancestors, axes, combo))

    used = [facts[c][combo] for c, _, _, _, combo in rows_src]
    periods = _columns(shown, {i: v for i, v in enumerate(used)}, list(range(len(used))))
    # 주석은 당기 기간만 있고 전기말 잔액이 따로 실리는 표가 많다. 어느 행에서도 기간 열로 읽히지 않는 시점 값이 있으면
    # 그 시점을 열로 더한다(기초 행으로 읽히는 전전기말 잔액 같은 것은 더하지 않는다)
    if any(k[0] == "duration" for k in periods):
        placed: set[tuple] = set()       # (개념, 멤버 조합, 시점) 중 지금 열로 어느 행엔가 읽히는 것
        for c, name, _, _, combo in rows_src:
            start = name.startswith("periodStart")
            for k in periods:
                at = k if k[0] != "duration" else ("instant", None, k[1] - timedelta(days=1) if start else k[2])
                placed.add((c, combo, at))
        extra = {k for v, (c, _, _, _, combo) in zip(used, rows_src) for k in v
                 if k[0] == "instant" and (not shown or k in shown) and (c, combo, k) not in placed}
        periods = sorted(set(periods) | extra, key=lambda k: (k[2], -_days(k)), reverse=True)
    cells_of = [[_cell(v, k, name.startswith("periodStart")) for k in periods]
                for v, (_, name, _, _, _) in zip(used, rows_src)]
    keep_rows = [i for i, cells in enumerate(cells_of) if any(cells)]
    keep = [j for j in range(len(periods)) if any(cells_of[i][j] for i in keep_rows)]
    periods = [periods[j] for j in keep]

    rows = []
    for i in keep_rows:
        c, name, ancestors, axes, combo = rows_src[i]
        cells = [cells_of[i][j] for j in keep]
        groups = [a for a in ancestors if not _structural(a)][1:]     # 맨 위(주석 전체 제목)는 뺀다
        names = list(dict.fromkeys(label(a) for a in groups))
        got = dict(combo)
        member_names = [label(got[a]) for a in axes if a in got]      # 이름은 하위 표의 축 순서로 잇는다
        rows.append({
            "r": len(rows), "label": " > ".join(member_names + [label(c, name)]),
            "path": " > ".join(names), "grp": names[-1] if names else "", "depth": len(names), "notes": [],
            "values": [v[0] if v else None for v in cells],
            "acodes": [c if v else None for v in cells],
            "conceptId": c, "stdConceptId": xbrl.std_concept(c, same),
            "rowKey": "|".join([c, *(f"{a}={m}" for a, m in combo)]),
            "negated": xbrl.negated(name),
        })
    units = [u for v in used for _, u in v.values() if u]
    note_no, title = xbrl.note_title(definition)
    return _table_dict(filing, code, title, note_no, periods, rows, units)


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
