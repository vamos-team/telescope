"""재무제표 표준계정과 DART 기본 택소노미(코드 옆 JSON). 명세: docs/ai/statement-loading.md 5.10

    python -m loaders.statements.taxonomy forms <xbrlTaxonomy JSON 폴더>
    python -m loaders.statements.taxonomy base <DART 택소노미 폴더>
    python -m loaders.statements.taxonomy concepts <DART 택소노미 폴더>
"""
from __future__ import annotations

import json
import re
import sys
from functools import lru_cache
from pathlib import Path

PATH = Path(__file__).with_name("taxonomy.json")
CONCEPTS_PATH = Path(__file__).with_name("taxonomy_concepts.json")
_VERSION_IN_URL = re.compile(rb"dart\.fss\.or\.kr/Resource/Taxonomy/ifrs/(\d{4}-\d{2}-\d{2})/")
BASE_VERSIONS = ("2019-10-01",)
ROLE_FORM = {"D210000": "BS1", "D210005": "BS2", "D220000": "BS3", "D220005": "BS4",
             "D310000": "IS1", "D310005": "IS2", "D320000": "IS3", "D320005": "IS4",
             "D410000": "CIS1", "D410005": "CIS2", "D420000": "CIS3", "D420005": "CIS4",
             "D431410": "DCIS1", "D431415": "DCIS2", "D431420": "DCIS3", "D431425": "DCIS4",
             "D432410": "DCIS5", "D432415": "DCIS6", "D432420": "DCIS7", "D432425": "DCIS8",
             "D510000": "CF1", "D510005": "CF2", "D520000": "CF3", "D520005": "CF4", "D610000": "SCE1", "D610005": "SCE2"}

SJ_DIV = {
    "BS1": ("재무상태표, 유동/비유동법", "consolidated"), "BS2": ("재무상태표, 유동/비유동법", "separate"),
    "BS3": ("재무상태표, 유동성배열법", "consolidated"), "BS4": ("재무상태표, 유동성배열법", "separate"),
    "IS1": ("별개의 손익계산서, 기능별 분류", "consolidated"), "IS2": ("별개의 손익계산서, 기능별 분류", "separate"),
    "IS3": ("별개의 손익계산서, 성격별 분류", "consolidated"), "IS4": ("별개의 손익계산서, 성격별 분류", "separate"),
    "CIS1": ("포괄손익계산서, 세후", "consolidated"), "CIS2": ("포괄손익계산서, 세후", "separate"),
    "CIS3": ("포괄손익계산서, 세전", "consolidated"), "CIS4": ("포괄손익계산서, 세전", "separate"),
    "DCIS1": ("단일 포괄손익계산서, 기능별 분류, 세후", "consolidated"), "DCIS2": ("단일 포괄손익계산서, 기능별 분류, 세후", "separate"),
    "DCIS3": ("단일 포괄손익계산서, 기능별 분류, 세전", "consolidated"), "DCIS4": ("단일 포괄손익계산서, 기능별 분류, 세전", "separate"),
    "DCIS5": ("단일 포괄손익계산서, 성격별 분류, 세후", "consolidated"), "DCIS6": ("단일 포괄손익계산서, 성격별 분류, 세후", "separate"),
    "DCIS7": ("단일 포괄손익계산서, 성격별 분류, 세전", "consolidated"), "DCIS8": ("단일 포괄손익계산서, 성격별 분류, 세전", "separate"),
    "CF1": ("현금흐름표, 직접법", "consolidated"), "CF2": ("현금흐름표, 직접법", "separate"),
    "CF3": ("현금흐름표, 간접법", "consolidated"), "CF4": ("현금흐름표, 간접법", "separate"),
    "SCE1": ("자본변동표", "consolidated"), "SCE2": ("자본변동표", "separate"),
}
KIND_KO = {"BS": "재무상태표", "IS": "손익계산서", "CIS": "포괄손익계산서", "CF": "현금흐름표", "SCE": "자본변동표"}
POOL = {"BS": ("BS",), "IS": ("IS", "DCIS", "CIS"), "CIS": ("CIS", "DCIS", "IS"), "CF": ("CF",), "SCE": ("SCE",)}
_FIELDS = ("account_id", "label_kor", "label_eng", "data_tp", "ifrs_ref")


def kind_of(sj_div: str) -> str:
    return re.sub(r"\d+$", "", sj_div)


def concept(account_id: str) -> str:
    return "ifrs-full_" + account_id[5:] if account_id.startswith("ifrs_") else account_id


def build(src_dir: str | Path) -> dict:
    src, out, dates = Path(src_dir), {}, set()
    for sj, (desc, scope) in SJ_DIV.items():
        path = next((p for p in (src / f"{sj}.json", src / f"xbrlTaxonomy_{sj}.json") if p.exists()), None)
        if path is None:
            raise FileNotFoundError(f"{sj} 양식 파일이 없습니다: {src}")
        j = json.loads(path.read_text(encoding="utf-8"))
        if j.get("status") != "000" or not j.get("list"):
            raise ValueError(f"{path.name}: OpenDART 응답이 정상이 아닙니다 (status={j.get('status')})")
        dates |= {r.get("bsns_de") for r in j["list"]}
        out[sj] = {"desc": desc, "kind": kind_of(sj), "scope": scope,
                   "rows": [[r.get(k) for k in _FIELDS] for r in j["list"]]}
    return {"source": "OpenDART xbrlTaxonomy.json (금감원 재무제표 표준계정과목체계)",
            "bsns_de": sorted(d for d in dates if d), "fields": list(_FIELDS), "statements": out}


def build_base(src_dir: str | Path) -> dict:
    from parsers.xbrl_reader import _LB, _XbrlDoc, _arcs, _xml
    src = Path(src_dir)
    version = next(re.search(r"dart_(\d{4}-\d{2}-\d{2})\.xsd$", p.name).group(1) for p in src.glob("dart_????-??-??.xsd"))
    code = lambda name: re.search(r"role-(D[2-6]\d{5}[a-z]?)", name).group(1)
    pre, cal, used = {}, {}, set()
    for p in sorted(src.rglob(f"pre_dart_{version}_role-D[2-6]*.xml")):
        pre[code(p.name)] = [[a["src"], a["dst"], a["ord"], a["preferred_label"].split("/")[-1]]
                             for a in _arcs(p.read_bytes(), "presentationLink", "presentationArc")]
        used |= {c for a in pre[code(p.name)] for c in a[:2]}
    for p in sorted(src.rglob(f"cal_dart_{version}_role-D[2-6]*.xml")):
        cal[code(p.name)] = [[a["src"], a["dst"], a["ord"], a["weight"]]
                             for a in _arcs(p.read_bytes(), "calculationLink", "calculationArc")]
    roles = {}
    for p in src.rglob(f"rol_dart_{version}.xsd"):
        for r in _xml(p.read_bytes()).iter(_LB + "roleType"):
            m = re.search(r"role-(D[2-6]\d{5}[a-z]?)$", r.get("roleURI") or "")
            if m:
                roles[m.group(1)] = (r.findtext(_LB + "definition") or "").strip()
    labels: dict[str, dict] = {}
    for p in sorted(src.rglob("lab_*-ko_*.xml")):
        for c, by_role in _XbrlDoc._labels(p.read_bytes()).items():
            if c in used:
                labels.setdefault(c, {}).update(by_role)
    if not pre:
        raise FileNotFoundError(f"재무제표 묶음의 표시 구조 파일이 없습니다: {src}")
    return {"version": version, "source": f"금감원 DART 택소노미 {version} (dart.fss.or.kr/Resource/Taxonomy)",
            "roles": roles, "presentation": pre, "calculation": cal, "labels": labels}


def build_concepts(src_dir: str | Path) -> dict:
    from parsers.xbrl_reader import read_taxonomy
    src = Path(src_dir)
    versions = sorted({m.group(1) for p in src.rglob("*.xsd")
                       for m in [re.search(r"/ifrs/(\d{4}-\d{2}-\d{2})/", p.as_posix())] if m})
    concepts = read_taxonomy(src)
    if not concepts or not versions:
        raise FileNotFoundError(f"택소노미 스키마가 없습니다: {src}")
    return {"versions": versions, "source": "금감원 DART 택소노미 (dart.fss.or.kr/Resource/Taxonomy)",
            "fields": ["period", "vtype", "labels"],
            "concepts": {k: [v["period"], v["vtype"], v["labels"]] for k, v in sorted(concepts.items())}}


@lru_cache(maxsize=None)
def concepts_file(path: str | Path = CONCEPTS_PATH) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def concepts() -> dict[str, dict]:
    return {k: {"period": p, "vtype": t, "labels": dict(labels)}
            for k, (p, t, labels) in concepts_file()["concepts"].items()}


def versions_in(zips) -> set[str]:
    import zipfile
    out: set[str] = set()
    for z in zips:
        with zipfile.ZipFile(z) as f:
            for n in f.namelist():
                if n.endswith(".xsd"):
                    out |= {m.decode() for m in _VERSION_IN_URL.findall(f.read(n))}
    return out


@lru_cache(maxsize=None)
def base(version: str) -> dict:
    path = Path(__file__).with_name(f"taxonomy_dart_{version}.json")
    if version not in BASE_VERSIONS or not path.exists():
        raise KeyError(f"기본 택소노미 {version}판이 없습니다 — python -m loaders.statements.taxonomy base <폴더>로 올리세요")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


@lru_cache(maxsize=None)
def load(path: str | Path = PATH) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


@lru_cache(maxsize=None)
def standard(kind: str, scope: str = "") -> dict[str, dict]:
    out: dict[str, dict] = {}
    for sj, st in load()["statements"].items():
        if st["kind"] not in POOL[kind] or (scope and st["scope"] != scope):
            continue
        for account_id, ko, en, data_tp, _ in st["rows"]:
            e = out.setdefault(concept(account_id), {"ko": ko, "en": en, "data_tp": data_tp, "sj_div": []})
            e["sj_div"].append(sj)
    return out


def best_form(kind: str, scope: str, concepts: set[str]) -> tuple[str, int]:
    kinds = (kind, "DCIS") if kind in ("IS", "CIS") else (kind,)
    scored = [(len(concepts & {concept(r[0]) for r in st["rows"]}), sj) for sj, st in load()["statements"].items()
              if st["kind"] in kinds and st["scope"] == scope]
    n, sj = max(scored, key=lambda t: (t[0], -list(SJ_DIV).index(t[1])))
    return sj, n


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ("forms", "base", "concepts"):
        sys.exit(__doc__)
    if sys.argv[1] == "forms":
        tx, dest = build(sys.argv[2]), PATH
        note = f"양식 {len(tx['statements'])}개, 줄 {sum(len(s['rows']) for s in tx['statements'].values())}개, 기준일 {tx['bsns_de']}"
    elif sys.argv[1] == "concepts":
        tx, dest = build_concepts(sys.argv[2]), CONCEPTS_PATH
        note = f"판 {tx['versions']}, 개념 {len(tx['concepts'])}개"
    else:
        tx = build_base(sys.argv[2])
        dest = Path(__file__).with_name(f"taxonomy_dart_{tx['version']}.json")
        note = (f"{tx['version']}판 묶음 {len(tx['presentation'])}개, 표시 연결선 {sum(map(len, tx['presentation'].values()))}개, "
                f"계산 연결선 {sum(map(len, tx['calculation'].values()))}개, 이름표 개념 {len(tx['labels'])}개")
    dest.write_text(json.dumps(tx, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{note} → {dest} ({dest.stat().st_size / 1e6:.1f}MB)")
