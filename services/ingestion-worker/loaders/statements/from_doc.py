"""원문 XML(또는 PDF를 인코딩한 XML)의 재무제표 표 → XBRL 모양의 사실. 명세: docs/ai/statement-loading.md 5.4"""
from __future__ import annotations

import hashlib
import re
import tempfile
import zipfile
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from . import taxonomy
from .from_xbrl import _add_months, period_label, strip
from .plan import MONTHS
from loaders.xbrl import keep_candidates

OWN_MIN = 0.75
STD_MIN = 0.85
DEDUCTION_KINDS = ("IS", "CF")
MEMBER_MIN = 0.6
REF_FILINGS = 3
CONTRAST = (("비유동", "유동"), ("종속기업", "관계기업"), ("지분상품", "채무상품"))
EQUITY_AX = "ifrs-full_ComponentsOfEquityAxis"
_KINDS = (("재무상태표", "BS"), ("포괄손익계산서", "CIS"), ("손익계산서", "IS"), ("자본변동표", "SCE"), ("현금흐름표", "CF"))
_TITLE = re.compile(r"^(?:\d+(?:-\d+)?\.)?(?:분기|반기)?(?:연결)?(재무상태표|포괄손익계산서|손익계산서|자본변동표|현금흐름표)$")
SECTION_SCOPE = {"D-0-3-2-0": "consolidated", "D-0-3-4-0": "separate"}
DEFINING = {"BS": [("ifrs-full_Assets",), ("ifrs-full_EquityAndLiabilities",)], "IS": [("ifrs-full_ProfitLoss",)],
            "CIS": [("ifrs-full_ComprehensiveIncome",)], "SCE": [("ifrs-full_Equity",)],
            "CF": [("dart_CashAndCashEquivalentsAtEndOfPeriodCf", "ifrs-full_CashFlowsFromUsedInOperatingActivities",
                    "ifrs-full_CashAndCashEquivalents")]}
_TERM = re.compile(r"제\s*(\d+)\s*(?:\(\s*(?:당|전|전전)\s*\))?\s*기")
_DATE = re.compile(r"^\s*(\d{4})\s*[.\-/]\s*(\d{1,2})\s*[.\-/]\s*(\d{1,2})\s*\.?")
_NOTE = re.compile(r"\(\s*주\s*[\d,\s~\-및]*\)|\(\s*주석\s*[\d,\s~\-및]*\)")
_NUMBERING = re.compile(r"^(?:[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩⅪⅫ]+|[IVX]+|\d+|\(\d+\)|[①-⑳])\s*[.)]?\s*(?=\D)")
_LETTER = re.compile(r"[가-힣A-Za-z]")
_TOTAL = re.compile(r"(합\s*계|총\s*계|소\s*계)$")
_DECIMALS = {"원": "0", "천원": "-3", "백만원": "-6", "억원": "-8", "십억원": "-9"}
_MULTIPLIER = {"원": 1, "천원": 1e3, "백만원": 1e6, "억원": 1e8, "십억원": 1e9}
_nospace = lambda t: re.sub(r"\s+", "", t or "")


def norm(label: str) -> str:
    t = _NOTE.sub("", strip((label or "").replace("&cr;", " ")))
    t = _NUMBERING.sub("", t.strip())
    t = re.sub(r"[\s:：]+", "", t).replace("ㆍ", "·").lower()
    return re.sub(r"(분기|반기)(?=(연결)?(순이익|순손익|순손실|총포괄|기타포괄))", "당기", t)


def _sides(label: str) -> tuple[str | None, ...]:
    t = norm(label)
    out = []
    for a, b in CONTRAST:
        has_a, has_b = a in t, b in t.replace(a, "")
        out.append(a if has_a and not has_b else b if has_b and not has_a else None)
    return tuple(out)


def _held_sides(labels: list[str]) -> tuple[set, ...]:
    held = tuple(set() for _ in CONTRAST)
    for t in labels:
        for p, side in enumerate(_sides(t)):
            if side:
                held[p].add(side)
    return held


def _opposite(row: tuple, held: tuple) -> bool:
    return any(side and held[p] and side not in held[p] for p, side in enumerate(row))


def clean(label: str) -> str:
    return _NUMBERING.sub("", _NOTE.sub("", (label or "").replace("&cr;", " ")).strip()).strip(" :：")


def open_doc(path) -> dict:
    from parsers import parse
    path = Path(path)
    if path.suffix.lower() != ".zip":
        return parse(path)
    with zipfile.ZipFile(path) as z, tempfile.TemporaryDirectory() as tmp:
        names = [n for n in z.namelist() if n.lower().endswith(".xml")]
        main = min(names, key=lambda n: (len(Path(n).stem), n))
        out = Path(tmp) / Path(main).name
        out.write_bytes(z.read(main))
        return parse(out)


def find_statements(res: dict, picks: dict[str, int] | None = None) -> list[dict]:
    if picks:
        return [{"kind": key.split(":")[0], "scope": key.split(":")[1],
                 "title": res["tables"][no].get("caption") or key, "table": res["tables"][no]}
                for key, no in picks.items()]
    out, seen, pending = [], set(), None
    for b in res["blocks"]:
        scope = SECTION_SCOPE.get((b.get("marks") or {}).get("section_code"))
        if scope is None:
            pending = None
            continue
        if b["kind"] != "table":
            m = _TITLE.match(_nospace(b["text"]))
            if m:
                pending = (dict(_KINDS)[m.group(1)], b["text"].strip())
            continue
        t = res["tables"][b["table_no"]]
        if pending and (pending[0], scope) not in seen and sum(c["value"] is not None for c in t["cells"]) >= 4:
            seen.add((pending[0], scope))
            out.append({"kind": pending[0], "scope": scope, "title": pending[1], "table": t})
        pending = None
    return out


def _periods(kind: str, period_end: str, months: int, rank: int, sub: str) -> tuple[str, str | None, str]:
    p = date.fromisoformat(period_end)
    fy_start = _add_months(p + timedelta(days=1), -months)
    if kind == "BS":
        end = p if rank == 0 else _add_months(fy_start, -12 * (rank - 1)) - timedelta(days=1)
        return "instant", None, end.isoformat()
    after = _add_months(p + timedelta(days=1), -12 * rank)
    start = _add_months(after, -3) if sub == "3개월" else _add_months(fy_start, -12 * rank)
    return "duration", start.isoformat(), (after - timedelta(days=1)).isoformat()


def read_table(st: dict, report_code: str, period_end: str) -> tuple[list[dict], list[str]]:
    t, months, warnings = st["table"], MONTHS[report_code], []
    by_row: dict[int, list] = {}
    for c in t["cells"]:
        if c["value"] is not None and c["text"].strip() not in ("", "-", "－", "―"):
            by_row.setdefault(c["r"], []).append(c)
    labels = {r: next((x for x in t["rows"][r] if x.strip()), "") for r in range(len(t["rows"]))}
    rows: list[dict] = []
    if st["kind"] != "SCE":
        terms = sorted({int(m.group(1)) for c in t["cells"] for m in [_TERM.search(" ".join(c["col_path"]))] if m},
                       reverse=True)
        if not terms:
            return [], ["열 머리글에서 기수('제 N 기')를 찾지 못함"]
        for r in sorted(by_row):
            cells, seen = [], set()
            for c in by_row[r]:
                head = " ".join(c["col_path"])
                m = _TERM.search(head)
                if not m:
                    continue
                sub = "3개월" if "3개월" in _nospace(head) else "누적" if "누적" in head else ""
                ptype, start, end = _periods(st["kind"], period_end, months, terms.index(int(m.group(1))), sub)
                if (start, end) in seen:
                    continue
                seen.add((start, end))
                cells.append({"period_type": ptype, "start": start, "end": end, "column": "",
                              "text": c["text"], "value": c["value"]})
            label = by_row[r][0]["row_label"] or labels.get(r, "")
            if cells and _LETTER.search(label):
                rows.append({"r": r, "label": label, "cells": cells})
        return rows, warnings
    fy_md = _add_months(date.fromisoformat(period_end) + timedelta(days=1), -months).strftime("%m-%d")
    anchors = []
    for r in sorted(by_row):
        m = _DATE.match(by_row[r][0]["row_label"] or labels.get(r, ""))
        if m:
            d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            anchors.append((r, d, "begin" if d.strftime("%m-%d") == fy_md else "end"))
    blocks = [(a, b) for a, b in zip(anchors, anchors[1:]) if a[2] == "begin" and b[2] == "end"]
    if not blocks:
        return [], ["자본변동표에서 기초·기말 날짜 줄을 찾지 못함"]
    for (r0, d0, _), (r1, d1, _) in blocks:
        for r in sorted(by_row):
            if not r0 <= r <= r1:
                continue
            raw = by_row[r][0]["row_label"] or labels.get(r, "")
            role = "begin" if r == r0 else "end" if r == r1 else ""
            if not role and not _LETTER.search(raw):
                continue
            cells = [{"period_type": "instant" if role == "end" else "duration",
                      "start": None if role == "end" else d0.isoformat(), "end": d1.isoformat(),
                      "column": " > ".join(c["col_path"]), "text": c["text"], "value": c["value"]} for c in by_row[r]]
            rows.append({"r": r, "label": _DATE.sub("", raw).strip(" ()") if role else raw, "anchor": role, "cells": cells})
    return rows, warnings


def merge_reference(references: list[dict], key: tuple) -> dict:
    rows, members, code = {}, {}, ""
    for ref in references:
        r = ref.get(key)
        if not r:
            continue
        code = code or r["role_code"]
        for row in r["rows"]:
            e = rows.get(row["concept"])
            if e is None:
                e = rows[row["concept"]] = {**row, "labels": [], "sign": 0, "negated": False}
            e["labels"] = list(dict.fromkeys(e["labels"] + row["labels"]))
            e["sign"] += row.get("sign", 0)
            e["negated"] = e["negated"] or row["negated"]
        for m in r["members"]:
            e = members.setdefault(m["concept"], {**m, "labels": list(m["labels"])})
            e["labels"] = list(dict.fromkeys(e["labels"] + m["labels"]))
    return {"role_code": code, "rows": list(rows.values()), "members": list(members.values())}


def _sim(queries: list[str], targets: list[str]) -> np.ndarray:
    from parsers.align import similarity
    if not queries or not targets:
        return np.zeros((len(queries), len(targets)))
    return similarity([{"path": [q], "name": q} for q in queries], [{"path": [t], "name": t} for t in targets])


def match(labels: list[str], entries: list[dict], threshold: float, taken: set | None = None,
          embed: bool = True) -> list[dict]:
    taken = set() if taken is None else taken
    out = [{"concept": None, "entry": None, "method": "none", "score": None, "top": []} for _ in labels]
    by_label: dict[str, list[int]] = {}
    for j, e in enumerate(entries):
        for t in e["labels"]:
            if norm(t):
                by_label.setdefault(norm(t), []).append(j)
    for i, lab in enumerate(labels):
        j = next((j for j in by_label.get(norm(lab), ()) if entries[j]["concept"] not in taken), None)
        if j is not None:
            taken.add(entries[j]["concept"])
            out[i] = {"concept": entries[j]["concept"], "entry": entries[j], "method": "exact", "score": 1.0, "top": []}
    todo = [i for i, o in enumerate(out) if o["method"] == "none" and norm(labels[i])]
    if not (embed and todo and entries):
        return out
    slots = [(j, t) for j, e in enumerate(entries) for t in dict.fromkeys(clean(t) for t in e["labels"]) if t]
    sim = _sim([clean(labels[i]) for i in todo], [t for _, t in slots])
    held = [_held_sides(e["labels"]) for e in entries]
    for a, i in enumerate(todo):
        row = _sides(labels[i])
        if any(row):
            for k, (j, _) in enumerate(slots):
                if _opposite(row, held[j]):
                    sim[a, k] = -np.inf
    best = np.full((len(todo), len(entries)), -np.inf)
    arg = np.zeros((len(todo), len(entries)), dtype=int)
    for k, (j, _) in enumerate(slots):
        better = sim[:, k] > best[:, j]
        best[better, j], arg[better, j] = sim[better, k], k
    for a, i in enumerate(todo):
        out[i]["top"] = keep_candidates([(entries[j]["concept"], slots[arg[a, j]][1], round(float(best[a, j]), 4))
                                         for j in np.argsort(-best[a])[:5] if np.isfinite(best[a, j])])
    for flat in np.argsort(-best, axis=None):
        a, j = divmod(int(flat), len(entries))
        if best[a, j] < threshold:
            break
        i = todo[a]
        if out[i]["method"] == "none" and entries[j]["concept"] not in taken:
            taken.add(entries[j]["concept"])
            out[i].update(concept=entries[j]["concept"], entry=entries[j], method="embedding", score=float(best[a, j]))
    return out


def _standard_entries(kind: str) -> list[dict]:
    return [{"concept": c, "labels": [strip(e["ko"])], "negated": False, "unit": "iso4217:KRW", "depth": None,
             "std_status": "standard", "std_parent": None}
            for c, e in taxonomy.standard(kind).items() if e["data_tp"] in ("X", "(X)")]


@dataclass(frozen=True)
class _Sheet:
    rcept_no: str
    corp: str
    source: str
    kind: str
    scope: str
    unit: str
    role_code: str
    period_end: str
    months: int


def convert(res: dict, meta: dict, references: list[dict], embed: bool = True, source: str = "xml",
            picks: dict[str, int] | None = None) -> dict:
    out = {"statement": [], "fact": [], "fact_annotation": [], "label": [], "presentation": [], "calculation": [],
           "warnings": [], "stats": {"rows": 0, "exact": 0, "embedding": 0, "taxonomy": 0, "none": 0}}
    for st in find_statements(res, picks):
        _convert_statement(out, st, meta, references, embed, source)
    out["label"] = list({(lb["concept"], lb["text"]): lb for lb in out["label"]}.values())
    out["label"] = list({lb["concept"]: lb for lb in out["label"]}.values())
    out["stats"]["facts"] = len(out["fact"])
    out["stats"]["statements"] = len(out["statement"])
    return out


def picked_problems(out: dict) -> list[str]:
    concept = {f["seq"]: f["concept"] for f in out["fact"]}
    by_role: dict[str, set] = {}
    for a in out["fact_annotation"]:
        by_role.setdefault(a["role_code"], set()).add(concept[a["seq"]])
    problems = []
    for st in out["statement"]:
        have = by_role.get(st["role_code"], set())
        lacking = [" 또는 ".join(names) for names in DEFINING[st["kind"]] if not have & set(names)]
        if lacking:
            problems.append(f"{st['scope']} {st['kind']}에 있어야 할 줄이 없음({', '.join(lacking)})")
    return problems


def _convert_statement(out: dict, st: dict, meta: dict, references: list[dict], embed: bool, source: str) -> None:
    kind, scope, unit = st["kind"], st["scope"], st["table"]["unit"]
    rows, warnings = read_table(st, meta["report_code"], meta["period_end"])
    out["warnings"] += [f"{scope} {kind}: {w}" for w in warnings]
    if unit not in _DECIMALS:
        out["warnings"].append(f"{scope} {kind}: 단위를 읽지 못함({unit!r}) — 건너뜀")
        return
    ref = merge_reference(references, (kind, scope)) if references else {"role_code": "", "rows": [], "members": []}
    anchors = _anchor_entries(ref["rows"])
    mapped = _map_rows(rows, ref["rows"], anchors, kind, embed)
    columns = list(dict.fromkeys(c["column"] for r in rows for c in r["cells"])) if kind == "SCE" else []
    col_member = _members(columns, ref["members"], embed, meta["corp_code"]) if kind == "SCE" else {}
    sheet = _Sheet(meta["rcept_no"], meta["corp_code"], source, kind, scope, unit, ref["role_code"] or f"DOC-{kind}-{scope}",
                   meta["period_end"], MONTHS[meta["report_code"]])
    out["statement"].append({"rcept_no": sheet.rcept_no, "role_code": sheet.role_code, "role_uri": None, "kind": kind,
                             "scope": scope, "definition": st["title"], "sj_div": taxonomy.ROLE_FORM.get(ref["role_code"]),
                             "n_concepts": len(mapped), "n_in_form": None, "doc_table_no": st["table"]["table_no"]})
    for row in rows:
        m = _mapping_of(row, mapped, anchors)
        concept = m["concept"] or f"doc{sheet.corp}_{kind}_{hashlib.sha1(norm(row['label']).encode()).hexdigest()[:10]}"
        if not row.get("anchor"):
            out["stats"]["rows"] += 1
            out["stats"][m["method"]] += 1
        for cell in row["cells"]:
            fact, annotation = _cell_rows(sheet, len(out["fact"]), row, cell, m, concept, col_member)
            out["fact"].append(fact)
            out["fact_annotation"].append(annotation)
        out["label"].append({"rcept_no": sheet.rcept_no, "concept": concept, "lang": "ko", "role": "label",
                             "text": clean(row["label"])})
    lost = [c for c, m in col_member.items() if m["concept"].startswith("doc")]
    if lost:
        out["warnings"].append(f"{scope} SCE: 기준에 없는 자본 구성요소 열 {lost} — 문서 이름으로 넣음")
    out["label"] += [{"rcept_no": sheet.rcept_no, "concept": m["concept"], "lang": "ko", "role": "label", "text": m["label"]}
                     for m in col_member.values() if m["concept"].startswith("doc")]


def _anchor_entries(own: list[dict]) -> dict[str, dict]:
    begin = next((r for r in own if "기초" in r["label"] or r["concept"] == "dart_EquityAtBeginningOfPeriod"), None)
    end = next((r for r in own if r["concept"] == "ifrs-full_Equity"), None)
    blank = lambda concept: {"concept": concept, "labels": [], "negated": False, "unit": "iso4217:KRW", "depth": None,
                             "std_status": "standard", "std_parent": None}
    return {"begin": begin or blank("dart_EquityAtBeginningOfPeriod"), "end": end or blank("ifrs-full_Equity")}


def _map_rows(rows: list[dict], own: list[dict], anchors: dict[str, dict], kind: str, embed: bool) -> dict[tuple, dict]:
    nth: Counter = Counter()
    for r in rows:
        if r.get("anchor") == "begin":
            nth = Counter()
        nth[r["label"]] += 1
        r["key"] = (r["label"], nth[r["label"]]) if kind == "SCE" else (r["label"], r["r"])
    keys = list(dict.fromkeys(r["key"] for r in rows if not r.get("anchor")))
    labels = [k[0] for k in keys]
    taken = {anchors[a]["concept"] for a in ("begin", "end")} if kind == "SCE" else set()
    by_reference = match(labels, [r for r in own if r["concept"] not in taken], OWN_MIN, taken, embed)
    left = [i for i, m in enumerate(by_reference) if m["method"] == "none"]
    by_standard = match([labels[i] for i in left], [e for e in _standard_entries(kind) if e["concept"] not in taken],
                        STD_MIN, taken, embed)
    mapped = {}
    for i, key in enumerate(keys):
        m = by_reference[i]
        if m["method"] == "none":
            s = by_standard[left.index(i)]
            m = {**s, "method": "taxonomy" if s["method"] != "none" else "none", "top": m["top"] + s["top"]}
        mapped[key] = m
    return mapped


def _mapping_of(row: dict, mapped: dict[tuple, dict], anchors: dict[str, dict]) -> dict:
    anchor = row.get("anchor", "")
    if anchor:
        return {"entry": anchors[anchor], "concept": anchors[anchor]["concept"], "method": "exact", "score": 1.0, "top": []}
    return mapped[row["key"]]


def _status(m: dict, concept: str, kind: str) -> str:
    if not m["concept"]:
        return "unmapped"
    return m["entry"].get("std_status") or ("standard" if concept in taxonomy.standard(kind)
                                            else "company" if concept.startswith("entity") else "taxonomy_only")


def _cell_rows(sheet: _Sheet, seq: int, row: dict, cell: dict, m: dict, concept: str,
               col_member: dict[str, dict]) -> tuple[dict, dict]:
    entry = m["entry"]
    std = taxonomy.standard(sheet.kind).get(concept, {})
    per_share = bool(entry and "/" in (entry.get("unit") or "")) or "주당" in row["label"]
    members, member_labels = [], []
    if sheet.kind == "SCE":
        member = col_member[cell["column"]]
        if member["concept"] != "ifrs-full_EquityMember":
            members, member_labels = [f"{EQUITY_AX}={member['concept']}"], [member["label"]]
    value = cell["value"] * (1 if per_share else _MULTIPLIER[sheet.unit])
    deducted = value < 0 and sheet.kind in DEDUCTION_KINDS and not per_share and std.get("data_tp") == "(X)"
    if deducted:
        value = -value
    ptype, start = cell["period_type"], cell["start"]
    if entry and entry.get("period_type") == "instant" and ptype == "duration":
        ptype, start = "instant", None
    fact = {"rcept_no": sheet.rcept_no, "seq": seq, "concept": concept,
            "context_id": "doc_" + "_".join(v for v in (sheet.scope, start, cell["end"], *members) if v),
            "scope": sheet.scope, "period_type": ptype, "start_date": start, "end_date": cell["end"], "members": members,
            "unit_id": "KRWEPS" if per_share else "KRW", "unit": "iso4217:KRW/xbrli:shares" if per_share else "iso4217:KRW",
            "decimals": "0" if per_share else _DECIMALS[sheet.unit], "value_text": cell["text"], "value": _num(value),
            "source": sheet.source}
    annotation = {"rcept_no": sheet.rcept_no, "seq": seq, "statement": sheet.kind, "role_code": sheet.role_code,
                  "display_order": row["r"], "depth": entry.get("depth") if entry else None, "label": clean(row["label"]),
                  "negated": bool(entry and entry.get("negated")),
                  "period_label": period_label(ptype, start, cell["end"], sheet.period_end, sheet.months),
                  "is_primary": cell["end"] == sheet.period_end, "unit_ko": "원/주" if per_share else "원",
                  "precision": "원" if per_share else sheet.unit, "member_labels": member_labels,
                  "std_status": _status(m, concept, sheet.kind), "std_label": strip(std.get("ko", "")),
                  "std_parent": entry.get("std_parent") if entry else None,
                  "candidate_names": [lab for _, lab, _ in m["top"]] if not m["concept"] else [],
                  "source_label": row["label"], "map_method": m["method"], "map_score": m["score"], "validated": None,
                  "sign_fixed": deducted, "sign_basis": "deduction_account" if deducted else None}
    return fact, annotation


def _members(columns: list[str], members: list[dict], embed: bool, corp: str) -> dict[str, dict]:
    total = {"concept": "ifrs-full_EquityMember", "label": "자본", "labels": ["자본", "자본총계", "총계", "합계", "자본합계"]}
    entries = [m for m in members if m["concept"] != "ifrs-full_EquityMember"] + [total]
    names = []
    for col in columns:
        path = [p.strip() for p in col.split(" > ") if p.strip()]
        leaf = clean(path[-1]) if path else ""
        if _TOTAL.fullmatch(_nospace(leaf)) and len(path) > 1:
            leaf = clean(path[-2])
        names.append(_TOTAL.sub("", leaf).strip() or leaf)
    found = match(names, entries, MEMBER_MIN, set(), embed)
    return {col: f["entry"] if f["concept"] else
            {"concept": f"doc{corp}_member_{hashlib.sha1(norm(name).encode()).hexdigest()[:10]}", "label": name, "labels": [name]}
            for col, name, f in zip(columns, names, found)}


def fact_key(f: dict) -> tuple:
    return (f["concept"], f["scope"], f["period_type"], f["start_date"], f["end_date"], tuple(f["members"]))


def _tolerance(*decimals) -> float:
    ds = [int(d) for d in decimals if d not in (None, "", "INF") and str(d).lstrip("-").isdigit()]
    return 0.5 * 10 ** -min([0, *ds])


def reconcile(out: dict, known: dict[tuple, tuple[float, str]]) -> dict:
    annos: dict[int, list] = {}
    for a in out["fact_annotation"]:
        annos.setdefault(a["seq"], []).append(a)
    stats = {"checked": 0, "same": 0, "sign_differs": 0, "different": 0}
    for f in out["fact"]:
        hit = known.get(fact_key(f))
        if hit is None or any(a["map_method"] == "none" for a in annos[f["seq"]]):
            continue
        v, tol = float(f["value"]), _tolerance(f["decimals"], hit[1])
        same = abs(abs(v) - abs(hit[0])) <= tol
        stats["checked"] += 1
        stats["same" if same else "different"] += 1
        stats["sign_differs"] += same and abs(v - hit[0]) > tol
        for a in annos[f["seq"]]:
            a["validated"] = same
    return stats


def _num(v: float) -> str:
    return repr(round(v)) if float(v).is_integer() else repr(v)


def references(reports: list[dict], period_end: str, exclude: str = "", later_only: bool = False,
               n: int = REF_FILINGS) -> list[dict]:
    days = lambda r: abs((date.fromisoformat(r["period_end"]) - date.fromisoformat(period_end)).days)
    pool = [r for r in reports if r["rcept_no"] != exclude and (not later_only or r["period_end"] > period_end)]
    return [r["x"]["reference"] for r in sorted(pool, key=lambda r: (days(r), -int(r["rcept_no"])))[:n]]


def known_values(reports: list[dict], exclude: str = "") -> dict[tuple, tuple[float, str]]:
    out: dict[tuple, tuple[float, str]] = {}
    for r in sorted(reports, key=lambda r: r["rcept_no"]):
        if r["rcept_no"] != exclude:
            for f in r["x"]["fact"]:
                out[fact_key(f)] = (float(f["value"]), f["decimals"])
    return out
