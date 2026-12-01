"""XBRL zip 읽기(예전 형식 보완)와 재무제표 본문 추출. 명세: docs/ai/statement-loading.md 5.2, 5.3"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, timedelta

import zipfile

from parsers.facts import _precision
from parsers.xbrl_reader import read_xbrl

from . import taxonomy
from .plan import MONTHS

SCOPE_AX = "ifrs-full_ConsolidatedAndSeparateFinancialStatementsAxis"
SCOPE_OF = {"ifrs-full_ConsolidatedMember": "consolidated", "ifrs-full_SeparateMember": "separate"}
KIND_OF = {"2": "BS", "3": "IS", "4": "CIS", "5": "CF", "6": "SCE"}
_ROLE = re.compile(r"role-(D([2-6])\d{5}[a-z]?)$")
_OLD_LINKS = (("presentation", r"(^|[\\/])pre_[^\\/]*\.xml$", "presentationLink", "presentationArc"),
              ("calculation", r"(^|[\\/])cal_[^\\/]*\.xml$", "calculationLink", "calculationArc"))
_BASE_VERSION = re.compile(rb"dart\.fss\.or\.kr/taxonomy/(\d{4}-\d{2}-\d{2})/ifrs/dart\"")
_UNIT_KO = {"iso4217:KRW": "원", "xbrli:shares": "주", "shares": "주", "xbrli:pure": "", "pure": ""}
_BRACKET = re.compile(r"\s*\[\s*(구성요소|member|개요|abstract|항목|line items|표|table|축|axis|문장영역)\s*\]\s*$", re.I)
strip = lambda t: _BRACKET.sub("", t or "").strip()


def read(path) -> dict:
    x = read_xbrl(path)
    x["base_taxonomy"] = ""
    if x["presentation"]:
        return x
    from parsers.xbrl_reader import _LB, _XL, _xml
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        found = [_BASE_VERSION.search(z.read(n)) for n in names if n.endswith(".xsd")]
        version = next((m.group(1).decode() for m in found if m), "")
        base = taxonomy.base(version)
        uri = lambda code: f"http://dart.fss.or.kr/role/ifrs/dart_{version}_role-{code}"
        used: set = set()
        for key, pattern, link, arc in _OLD_LINKS:
            name = next((n for n in names if re.search(pattern, n)), None)
            added, prohibited, roles = [], set(), set()
            for lk in (_xml(z.read(name)).iter(_LB + link) if name else ()):
                roles.add(lk.get(_XL + "role") or "")
                loc = {e.get(_XL + "label"): e.get(_XL + "href").split("#")[-1] for e in lk.iter(_LB + "loc")}
                for a in lk.iter(_LB + arc):
                    src, dst, role = loc.get(a.get(_XL + "from")), loc.get(a.get(_XL + "to")), lk.get(_XL + "role") or ""
                    if a.get("use") == "prohibited":
                        prohibited.add((role, src, dst))
                    else:
                        added.append({"role_uri": role, "src": src, "dst": dst, "arcrole": a.get(_XL + "arcrole") or "",
                                      "ord": float(a.get("order")) if a.get("order") else None,
                                      "preferred_label": a.get("preferredLabel") or "",
                                      "weight": float(a.get("weight")) if a.get("weight") else None, "origin": "filing"})
            if key == "presentation":
                used = roles
            kept = [{"role_uri": uri(code), "src": s, "dst": d, "arcrole": "", "ord": o,
                     "preferred_label": v if key == "presentation" else "", "weight": v if key == "calculation" else None,
                     "origin": "base_taxonomy"}
                    for code, arcs in base[key].items() if uri(code) in used
                    for s, d, o, v in arcs if (uri(code), s, d) not in prohibited]
            x[key] = kept + added
    have = {(lb["concept"], lb["role"]) for lb in x["labels"] if lb["lang"] == "ko"}
    x["labels"] += [{"concept": c, "lang": "ko", "role": r, "text": t, "origin": "base_taxonomy"}
                    for c, by_role in base["labels"].items() for r, t in by_role.items() if (c, r) not in have]
    x["roles"] += [{"role_uri": uri(code), "definition": d} for code, d in base["roles"].items() if uri(code) in used]
    x["base_taxonomy"] = version
    return x


def statements(x: dict) -> list[dict]:
    defs = {r["role_uri"]: r["definition"] for r in x["roles"]}
    arcs: dict[str, list] = defaultdict(list)
    for a in x["presentation"]:
        if _ROLE.search(a["role_uri"]):
            arcs[a["role_uri"]].append(a)
    out = []
    for uri, role_arcs in arcs.items():
        code, digit = _ROLE.search(uri).groups()
        definition = defs.get(uri, "")
        head = definition.split("|")[0]
        scope = ("consolidated" if "연결" in head or "Consolidated" in head
                 else "separate" if "별도" in head or "개별" in head or "Separate" in head
                 else "separate" if code.rstrip("abcdefghijklmnopqrstuvwxyz").endswith("5") else "consolidated")
        nodes = _nodes(role_arcs)
        out.append({"role_uri": uri, "code": code, "kind": KIND_OF[digit], "scope": scope, "definition": definition,
                    "nodes": nodes, "concepts": {n["concept"] for n in nodes}})
    return out


def _nodes(arcs: list[dict]) -> list[dict]:
    kids: dict[str, list] = defaultdict(list)
    children = set()
    for a in arcs:
        kids[a["src"]].append((a["ord"] or 0, a["dst"], (a["preferred_label"] or "").split("/")[-1]))
        children.add(a["dst"])
    nodes: list[dict] = []
    stack = [(r, 0, None, "", ()) for r in reversed([s for s in kids if s not in children])]
    while stack:
        concept, depth, parent, pref, path = stack.pop()
        if concept in path:
            continue
        idx = len(nodes)
        nodes.append({"concept": concept, "depth": depth, "parent": parent, "pref": pref})
        stack += [(c, depth + 1, idx, p, path + (concept,))
                  for _, c, p in reversed(sorted(kids.get(concept, ()), key=lambda t: t[0]))]
    return nodes


def period_label(period_type: str, start: str | None, end: str, period_end: str, months: int) -> str:
    e, p = date.fromisoformat(end), date.fromisoformat(period_end)
    fy_start = _add_months(p + timedelta(days=1), -months)
    if period_type == "instant":
        if e == p:
            return "당기말"
        for n, name in ((0, "전기말"), (12, "전전기말"), (24, "전전전기말")):
            if e == _add_months(fy_start, -n) - timedelta(days=1):
                return name
        if e == _add_months(p + timedelta(days=1), -12) - timedelta(days=1):
            return "전년동기말"
        return end
    s = date.fromisoformat(start)
    for n, name in ((0, "당기"), (12, "전기"), (24, "전전기")):
        e_n = _add_months(p + timedelta(days=1), -n) - timedelta(days=1)
        if e == e_n and s == _add_months(fy_start, -n):
            return name
        if e == e_n and months > 3 and s == _add_months(e_n + timedelta(days=1), -3):
            return f"{name} 3개월"
    return f"{start}~{end}"


def _add_months(d: date, n: int) -> date:
    m = d.year * 12 + d.month - 1 + n
    return date(m // 12, m % 12 + 1, 1)


class _Instance:
    def __init__(self, x: dict):
        self.ko: dict[str, dict[str, str]] = defaultdict(dict)
        for lb in x["labels"]:
            if lb["lang"] == "ko":
                self.ko[lb["concept"]][lb["role"]] = lb["text"]
        self.contexts = {c["context_id"]: c for c in x["contexts"]}
        self.dims: dict[str, dict[str, str]] = defaultdict(dict)
        for d in x["context_dims"]:
            self.dims[d["context_id"]][d["axis"]] = d["member"]
        self.units = {u["unit_id"]: u for u in x["units"]}
        spans = [(date.fromisoformat(c["end_date"]) - date.fromisoformat(c["start_date"]), c["start_date"][5:])
                 for c in x["contexts"] if c["period_type"] == "duration" and c["start_date"] and c["end_date"]]
        self.fy_start_md = max(spans)[1] if spans else "01-01"
        self.period_starts = {(date.fromisoformat(c["start_date"]) - timedelta(days=1)).isoformat()
                              for c in x["contexts"] if c["period_type"] == "duration" and c["start_date"]}
        self.period_ends = {c["end_date"] for c in x["contexts"] if c["period_type"] == "duration" and c["end_date"]}

    def label(self, concept: str, pref: str, kind: str) -> str:
        lab = self.ko.get(concept, {})
        return strip(lab.get(pref) or lab.get("label") or taxonomy.standard(kind).get(concept, {}).get("ko") or "")

    def all_labels(self, concept: str) -> set[str]:
        return {strip(t) for t in self.ko.get(concept, {}).values()}

    def scope_and_members(self, fact: dict) -> tuple[str, dict[str, str]]:
        dm = self.dims.get(fact["context_id"], {})
        return SCOPE_OF.get(dm.get(SCOPE_AX, ""), ""), {a: m for a, m in dm.items() if a != SCOPE_AX}

    def unit(self, fact: dict) -> tuple[str, str]:
        u = self.units.get(fact["unit_id"], {})
        parts = [v for v in (u.get("numerator", ""), u.get("denominator", "")) if v]
        return "/".join(parts), "/".join(_UNIT_KO.get(v, v) for v in parts)


def extract(path, rcept_no: str, report_code: str, period_end: str, x: dict | None = None) -> dict:
    x = x if x is not None else read(path)
    sts, inst, months = statements(x), _Instance(x), MONTHS[report_code]
    facts, annos, used = [], [], set()
    for f in x["facts_numeric"]:
        c = inst.contexts.get(f["context_id"])
        if c is None or not c.get("end_date") or f["value"] is None:
            continue
        scope, members = inst.scope_and_members(f)
        placed = _placements(inst, sts, f, c, scope, members)
        if not placed:
            continue
        unit, unit_ko = inst.unit(f)
        facts.append(_fact_row(rcept_no, f, c, scope, members, unit))
        used |= {f["concept"], *members, *members.values()}
        plabel = period_label(c["period_type"], c["start_date"], c["end_date"], period_end, months)
        annos += [_annotation_row(inst, rcept_no, f, members, unit_ko, plabel, c["end_date"] == period_end, st, i, n, parent)
                  for st, i, n, parent in placed]
    st_rows, pre_rows, cal_rows = _structure_rows(x, sts, rcept_no)
    used |= {concept for st in sts for concept in st["concepts"]}
    lab_rows = [{"rcept_no": rcept_no, "concept": lb["concept"], "lang": lb["lang"], "role": lb["role"], "text": lb["text"]}
                for lb in x["labels"] if lb["concept"] in used]
    return {"statement": st_rows, "fact": facts, "fact_annotation": annos, "label": lab_rows,
            "presentation": pre_rows, "calculation": cal_rows, "reference": _reference(inst, sts, facts, annos),
            "stats": {"entity": x["entity"], "base_taxonomy": x["base_taxonomy"], "facts_all": len(x["facts_numeric"]),
                      "facts_body": len(facts), "placements": len(annos)}}


def _placements(inst: _Instance, sts: list[dict], f: dict, c: dict, scope: str, members: dict[str, str]) -> list[tuple]:
    placed = []
    for st in sts:
        if not _in_statement(inst, st, f, c, scope, members):
            continue
        std = taxonomy.standard(st["kind"])
        for i, n in enumerate(st["nodes"]):
            if n["concept"] == f["concept"] and _fits_position(inst, n["pref"], c):
                placed.append((st, i, n, _standard_ancestor(st["nodes"], n, std)))
    return placed


def _in_statement(inst: _Instance, st: dict, f: dict, c: dict, scope: str, members: dict[str, str]) -> bool:
    if st["scope"] != scope or f["concept"] not in st["concepts"]:
        return False
    if any(axis not in st["concepts"] or member not in st["concepts"] for axis, member in members.items()):
        return False
    cumulative_only = st["kind"] in ("CF", "SCE") and c["period_type"] == "duration"
    return not (cumulative_only and c["start_date"][5:] != inst.fy_start_md)


def _fits_position(inst: _Instance, pref: str, c: dict) -> bool:
    if "periodStart" in pref or "PeriodStart" in pref:
        return c["period_type"] == "instant" and c["end_date"] in inst.period_starts
    if "periodEnd" in pref or "PeriodEnd" in pref:
        return c["period_type"] == "instant" and c["end_date"] in inst.period_ends
    return True


def _standard_ancestor(nodes: list[dict], node: dict, std: dict) -> str | None:
    up = node["parent"]
    while up is not None:
        if nodes[up]["concept"] in std:
            return nodes[up]["concept"]
        up = nodes[up]["parent"]
    return None


def _fact_row(rcept_no: str, f: dict, c: dict, scope: str, members: dict[str, str], unit: str) -> dict:
    return {"rcept_no": rcept_no, "seq": f["seq"], "concept": f["concept"], "context_id": f["context_id"], "scope": scope,
            "period_type": c["period_type"], "start_date": c["start_date"], "end_date": c["end_date"],
            "members": [f"{axis}={member}" for axis, member in sorted(members.items())], "unit_id": f["unit_id"],
            "unit": unit, "decimals": f["decimals"], "value_text": f["value_text"], "value": f["value"], "source": "xbrl"}


def _annotation_row(inst: _Instance, rcept_no: str, f: dict, members: dict[str, str], unit_ko: str, plabel: str,
                    is_primary: bool, st: dict, order: int, node: dict, std_parent: str | None) -> dict:
    std = taxonomy.standard(st["kind"])
    status = "standard" if f["concept"] in std else "company" if f["concept"].startswith("entity") else "taxonomy_only"
    return {"rcept_no": rcept_no, "seq": f["seq"], "statement": st["kind"], "role_code": st["code"],
            "display_order": order, "depth": node["depth"], "label": inst.label(f["concept"], node["pref"], st["kind"]),
            "negated": node["pref"].startswith("negated"), "period_label": plabel, "is_primary": is_primary,
            "unit_ko": unit_ko, "precision": _precision(f["decimals"], unit_ko),
            "member_labels": [inst.label(m, "", st["kind"]) or m for _, m in sorted(members.items())],
            "std_status": status, "std_label": strip(std.get(f["concept"], {}).get("ko", "")),
            "std_parent": std_parent, "candidate_names": [], "source_label": None,
            "map_method": "xbrl", "map_score": None, "validated": None, "sign_fixed": None, "sign_basis": None}


def _reference(inst: _Instance, sts: list[dict], facts: list[dict], annos: list[dict]) -> dict:
    fact = {f["seq"]: f for f in facts}
    reference = {}
    for st in sts:
        placed = sorted((a for a in annos if a["role_code"] == st["code"]), key=lambda a: a["display_order"])
        rows, seen = [], set()
        for a in placed:
            if a["display_order"] in seen:
                continue
            seen.add(a["display_order"])
            node, f = st["nodes"][a["display_order"]], fact[a["seq"]]
            values = [float(fact[b["seq"]]["value"]) for b in annos
                      if b["role_code"] == st["code"] and b["display_order"] == a["display_order"]
                      and not fact[b["seq"]]["members"]]
            rows.append({"concept": node["concept"], "label": a["label"], "negated": a["negated"], "depth": node["depth"],
                         "sign": sum((v > 0) - (v < 0) for v in values), "order": a["display_order"], "unit": f["unit"],
                         "period_type": f["period_type"], "std_status": a["std_status"], "std_parent": a["std_parent"],
                         "labels": sorted(inst.all_labels(node["concept"]) | {a["label"]})})
        members = [{"concept": n["concept"], "label": inst.label(n["concept"], n["pref"], st["kind"]),
                    "labels": sorted(inst.all_labels(n["concept"]))}
                   for n in st["nodes"] if n["concept"].endswith("Member") and n["concept"] not in SCOPE_OF]
        reference[(st["kind"], st["scope"])] = {"role_code": st["code"], "rows": rows, "members": members}
    return reference


def _structure_rows(x: dict, sts: list[dict], rcept_no: str) -> tuple[list[dict], list[dict], list[dict]]:
    st_rows = []
    for st in sts:
        form, n_form = taxonomy.best_form(st["kind"], st["scope"], st["concepts"])
        st_rows.append({"rcept_no": rcept_no, "role_code": st["code"], "role_uri": st["role_uri"], "kind": st["kind"],
                        "scope": st["scope"], "definition": st["definition"], "sj_div": taxonomy.ROLE_FORM.get(st["code"], form),
                        "n_concepts": len(st["concepts"]), "n_in_form": n_form})
    uris = {st["role_uri"] for st in sts}
    arc = lambda a, **extra: {"rcept_no": rcept_no, "role_code": _ROLE.search(a["role_uri"]).group(1), "parent": a["src"],
                              "child": a["dst"], "ord": a["ord"], **extra, "origin": a.get("origin", "filing")}
    pre_rows = [arc(a, preferred_label=a["preferred_label"]) for a in x["presentation"] if a["role_uri"] in uris]
    cal_rows = [arc(a, weight=a["weight"]) for a in x["calculation"] if a["role_uri"] in uris]
    return st_rows, pre_rows, cal_rows
