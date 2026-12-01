"""기존 테이블(loaders/xbrl.py의 스키마)에 공시를 넣는다. 명세: docs/ai/statement-loading.md 4.1, 5.4"""
from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

from . import from_doc
from .from_xbrl import SCOPE_AX, SCOPE_OF

DOC_LABEL_ROLE = "documentLabel"
_SCOPE_MEMBER = {scope: member for member, scope in SCOPE_OF.items()}
_TOTAL_MEMBER = "ifrs-full_EquityMember"
_DIM_DEFAULT = "http://xbrl.org/int/dim/arcrole/dimension-default"
_ROOT = {"BS": "ifrs-full_StatementOfFinancialPositionAbstract", "IS": "ifrs-full_IncomeStatementAbstract",
         "CIS": "ifrs-full_StatementOfComprehensiveIncomeAbstract", "CF": "ifrs-full_StatementOfCashFlowsAbstract",
         "SCE": "ifrs-full_StatementOfChangesInEquityAbstract"}
_DEFAULT_CODE = {(kind, scope): f"D{digits}{'0' if scope == 'consolidated' else '5'}"
                 for kind, digits in (("BS", "21000"), ("IS", "31000"), ("CIS", "41000"), ("CF", "52000"), ("SCE", "61000"))
                 for scope in ("consolidated", "separate")}


def filed_on(rcept_no: str) -> date:
    return datetime.strptime(rcept_no[:8], "%Y%m%d").date()


def main_concept(concept: str) -> str:
    return re.sub(r"^doc(\d{8})_", r"entity\1_doc_", concept)


def put_filing(con, rcept_no: str, x: dict, report: dict, path, replaces: list[str], std_ko: dict,
               loader_version: str) -> tuple[int, int]:
    from loaders.xbrl import _annotations, _insert
    path = Path(path)
    used = ({f["concept"] for f in x["facts_numeric"] + x["facts_text"]}
            | {v for d in x["context_dims"] for v in (d["axis"], d["member"])}
            | {v for a in x["presentation"] for v in (a["src"], a["dst"])})
    x = {**x, "labels": [lb for lb in x["labels"] if lb.get("origin") != "base_taxonomy" or lb["concept"] in used]}
    end = report["period_end"]
    rows = {
        "filing": [(rcept_no, x["entity"], report["report_code"], filed_on(rcept_no), end, path.name,
                    hashlib.sha256(path.read_bytes()).hexdigest(), datetime.now(), loader_version, replaces)],
        "context": [(rcept_no, c["context_id"], c["period_type"], c["start_date"], c["end_date"]) for c in x["contexts"]],
        "context_dim": [(rcept_no, d["context_id"], d["axis"], d["member"]) for d in x["context_dims"]],
        "unit": [(rcept_no, u["unit_id"], u["numerator"], u["denominator"]) for u in x["units"]],
        "fact_numeric": [(rcept_no, f["seq"], f["concept"], f["context_id"], f["unit_id"], f["decimals"],
                          f["value_text"], f["value"]) for f in x["facts_numeric"]],
        "fact_text": [(rcept_no, f["seq"], f["concept"], f["context_id"], f["lang"], f["value_text"])
                      for f in x["facts_text"]],
        "label": [(rcept_no, lb["concept"], lb["lang"], lb["role"], lb["text"]) for lb in x["labels"]],
        "presentation": [(rcept_no, a["role_uri"], a["src"], a["dst"], a["ord"], a["preferred_label"])
                         for a in x["presentation"]],
        "calculation": [(rcept_no, a["role_uri"], a["src"], a["dst"], a["ord"], a["weight"]) for a in x["calculation"]],
        "definition": [(rcept_no, a["role_uri"], a["src"], a["dst"], a["arcrole"], a["ord"]) for a in x["definition"]],
        "role": list({r["role_uri"]: (rcept_no, r["role_uri"], r["definition"]) for r in x["roles"]}.values()),
        "fact_annotation": _annotations(rcept_no, x, end, std_ko),
    }
    for table, values in rows.items():
        _insert(con, f"main.{table}", values)
    return len(x["facts_numeric"]), len(x["facts_text"])


def role_info(loaded: list[dict], period_end: str) -> dict[str, tuple[str, str]]:
    days = lambda r: abs((date.fromisoformat(r["period_end"]) - date.fromisoformat(period_end)).days)
    out: dict[str, tuple[str, str]] = {}
    for r in sorted(loaded, key=lambda r: (days(r), -int(r["rcept_no"]))):
        for st in r["x"]["statement"]:
            if st["role_uri"]:
                out.setdefault(st["role_code"], (st["role_uri"], st["definition"]))
    return out


def doc_as_xbrl(d: dict, corp: str, roles: dict[str, tuple[str, str]], std_ko: dict) -> tuple[dict, dict]:
    uri_of, role_rows = _roles(d["statement"], roles)
    facts, contexts, dims, units, member_label, repeated = _facts(d)
    labels = _labels(d["label"], member_label, std_ko)
    arcs, defaults = _tree(d, uri_of, labels)
    x = {"entity": corp, "contexts": contexts, "context_dims": dims, "units": units, "facts_numeric": facts,
         "facts_text": [], "labels": list(labels.values()), "presentation": arcs, "calculation": [],
         "definition": defaults, "roles": role_rows, "skipped": 0, "base_taxonomy": ""}
    return x, repeated


def _roles(statements: list[dict], roles: dict[str, tuple[str, str]]) -> tuple[dict[str, str], list[dict]]:
    uri_of, rows = {}, []
    for s in statements:
        code = _DEFAULT_CODE[(s["kind"], s["scope"])] if s["role_code"].startswith("DOC-") else s["role_code"]
        uri, definition = roles.get(code) or (f"document:role-{code}", f"[{code}] {s['definition']}")
        uri_of[s["role_code"]] = uri
        rows.append({"role_uri": uri, "definition": definition})
    return uri_of, rows


def _facts(d: dict) -> tuple[list, list, list, list, dict, dict]:
    member_labels = {}
    for a in d["fact_annotation"]:
        member_labels.setdefault(a["seq"], a["member_labels"])
    facts, first_value, repeated = [], {}, {"same": 0, "different": 0}
    contexts, dims, units, member_label = {}, {}, {}, {}
    for f in d["fact"]:
        ctx = f["context_id"]
        for m, lab in zip(f["members"], member_labels[f["seq"]]):
            member_label.setdefault(m.split("=", 1)[1], lab)
        key = (f["concept"], ctx, f["unit_id"])
        if key in first_value:
            repeated["same" if first_value[key] == f["value"] else "different"] += 1
            continue
        first_value[key] = f["value"]
        facts.append({"seq": f["seq"], "concept": main_concept(f["concept"]), "context_id": ctx, "unit_id": f["unit_id"],
                      "decimals": f["decimals"], "value_text": str(f["value"]), "value": f["value"]})
        contexts[ctx] = {"context_id": ctx, "period_type": f["period_type"], "start_date": f["start_date"],
                         "end_date": f["end_date"]}
        dims[(ctx, SCOPE_AX)] = {"context_id": ctx, "axis": SCOPE_AX, "member": _SCOPE_MEMBER[f["scope"]]}
        for m in f["members"]:
            axis, member = m.split("=", 1)
            dims[(ctx, axis)] = {"context_id": ctx, "axis": axis, "member": main_concept(member)}
        numerator, _, denominator = (f["unit"] or "").partition("/")
        units[f["unit_id"]] = {"unit_id": f["unit_id"], "numerator": numerator, "denominator": denominator}
    return facts, list(contexts.values()), list(dims.values()), list(units.values()), member_label, repeated


def _labels(doc_labels: list[dict], member_label: dict[str, str], std_ko: dict) -> dict[tuple, dict]:
    labels: dict[tuple, dict] = {}

    def add(concept: str, role: str, text: str) -> None:
        if text:
            labels.setdefault((concept, role), {"concept": concept, "lang": "ko", "role": role, "text": text})

    for lb in doc_labels:
        concept, std = main_concept(lb["concept"]), std_ko.get(lb["concept"])
        add(concept, "label", std or lb["text"])
        if std and from_doc.norm(std) != from_doc.norm(lb["text"]):
            add(concept, DOC_LABEL_ROLE, lb["text"])
    for member, lab in member_label.items():
        add(main_concept(member), "label", std_ko.get(member) or lab)
    return labels


def _tree(d: dict, uri_of: dict[str, str], labels: dict[tuple, dict]) -> tuple[list[dict], list[dict]]:
    statement = {s["role_code"]: s for s in d["statement"]}
    fact = {f["seq"]: f for f in d["fact"]}
    rows_of: dict[str, dict] = defaultdict(dict)
    members_of: dict[str, list] = defaultdict(list)
    for a in d["fact_annotation"]:
        f = fact[a["seq"]]
        rows_of[a["role_code"]].setdefault(a["display_order"], (main_concept(f["concept"]), a["depth"]))
        members_of[a["role_code"]] += [m.split("=", 1)[1] for m in f["members"] if m.startswith(from_doc.EQUITY_AX + "=")]
    arcs, defaults = [], []
    for code, rows in rows_of.items():
        uri, scope, root = uri_of[code], statement[code]["scope"], _ROOT[statement[code]["kind"]]
        arc = lambda src, dst, order, pref="", uri=uri: arcs.append(
            {"role_uri": uri, "src": src, "dst": dst, "ord": float(order), "preferred_label": pref})
        arc(root, SCOPE_AX, -2)
        arc(SCOPE_AX, _SCOPE_MEMBER[scope], 0)
        members = list(dict.fromkeys(members_of[code]))
        if members:
            arc(root, from_doc.EQUITY_AX, -1)
            arc(from_doc.EQUITY_AX, _TOTAL_MEMBER, 0)
            for i, member in enumerate(members):
                arc(_TOTAL_MEMBER, main_concept(member), i)
            defaults.append({"role_uri": uri, "src": from_doc.EQUITY_AX, "dst": _TOTAL_MEMBER, "arcrole": _DIM_DEFAULT,
                             "ord": 0.0})
        stack, placed, last_depth = [(root, -1)], set(), 0
        for order in sorted(rows):
            concept, depth = rows[order]
            if concept in placed:
                continue
            placed.add(concept)
            depth = last_depth if depth is None else depth
            while len(stack) > 1 and stack[-1][1] >= depth:
                stack.pop()
            arc(stack[-1][0], concept, order, DOC_LABEL_ROLE if (concept, DOC_LABEL_ROLE) in labels else "")
            stack.append((concept, depth))
            last_depth = depth
    return arcs, defaults
