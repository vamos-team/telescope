"""영업(잠정)실적 공정공시를 추정 수치로 DuckDB에 적재한다. 명세: docs/ai/document-loading.md"""
from __future__ import annotations

import hashlib
import html
import json
import re
import zipfile
from decimal import Decimal
from pathlib import Path

SCHEMA = """
CREATE OR REPLACE TABLE prelim_filing (
  rcept_no VARCHAR PRIMARY KEY, corp_code VARCHAR NOT NULL, report_nm VARCHAR NOT NULL, basis VARCHAR,
  period VARCHAR, period_end DATE, published_date DATE NOT NULL, unit VARCHAR,
  status VARCHAR NOT NULL, superseded_by VARCHAR, superseded_on DATE, source_zip VARCHAR NOT NULL,
  source_sha256 VARCHAR NOT NULL, parse_status VARCHAR NOT NULL, parse_note VARCHAR);
CREATE OR REPLACE TABLE prelim_value (
  rcept_no VARCHAR NOT NULL, metric VARCHAR NOT NULL, span VARCHAR NOT NULL, value DECIMAL(38, 2),
  prev_value DECIMAL(38, 2), yoy_base DECIMAL(38, 2), qoq_pct DOUBLE, yoy_pct DOUBLE, qoq_note VARCHAR,
  yoy_note VARCHAR, PRIMARY KEY (rcept_no, metric, span));
CREATE OR REPLACE MACRO prelim_as_of(d) AS TABLE
  SELECT f.*, v.* EXCLUDE (rcept_no) FROM prelim_filing f JOIN prelim_value v USING (rcept_no)
  WHERE f.status = 'estimate' AND f.published_date <= d AND (f.superseded_on IS NULL OR f.superseded_on > d);
"""
_SUPERSEDE = """
UPDATE prelim_filing p SET superseded_by = s.by, superseded_on = s.on FROM (
  SELECT rcept_no, coalesce(next_no, report_no) AS by, coalesce(next_on, report_on) AS on FROM (
    SELECT p.rcept_no,
           lead(p.rcept_no) OVER w AS next_no, lead(p.published_date) OVER w AS next_on,
           r.rcept_no AS report_no, r.filed_on AS report_on
    FROM prelim_filing p
    LEFT JOIN (SELECT corp_code, period_end, rcept_no, rcept_date AS filed_on FROM stmt.filing WHERE amends IS NULL) r
      ON r.corp_code = p.corp_code AND r.period_end = p.period_end
    WHERE p.status IN ('estimate', 'unresolved')
    WINDOW w AS (PARTITION BY p.corp_code, p.period, p.basis ORDER BY p.rcept_no))) s
WHERE p.rcept_no = s.rcept_no AND s.by IS NOT NULL AND p.status = 'estimate'
"""
METRICS = (("revenue", ("매출액", "영업수익")), ("op_income", ("영업이익",)),
           ("pretax_income", ("법인세비용차감전",)), ("net_income_controlling", ("지배기업", "지배주주")),
           ("net_income", ("당기순이익", "분기순이익", "반기순이익")))
UNITS = {"원": 1, "천원": 10 ** 3, "백만원": 10 ** 6, "억원": 10 ** 8, "십억원": 10 ** 9, "조원": 10 ** 12}
TURNS = ("흑자전환", "적자전환", "적자지속", "흑자지속", "적자확대", "적자축소")
_QUARTER_END = {1: "03-31", 2: "06-30", 3: "09-30", 4: "12-31"}


def load_into(con, raw_dir: Path, corp_codes=None) -> dict:
    from loaders import repair
    con.execute(SCHEMA)
    filings = values = 0
    unresolved = []
    for meta_path in sorted((Path(raw_dir) / "dart_prelim").glob("*/*.json")):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if corp_codes and meta["corp_code"] not in corp_codes:
            continue
        zp = meta_path.with_suffix(".zip")
        if not zp.exists():
            continue
        record = repair.record(raw_dir, "prelim", meta["rcept_no"])
        rec, parse_status, note, error = None, "parsed", None, None
        try:
            rec = read(zp, meta)
            if record and record["status"] != "parsed":
                repair.close_item(raw_dir, record)
        except Exception as e:
            error = type(e).__name__
            if record and record["status"] == "llm_parsed":
                try:
                    rec, parse_status = read(zp, meta, record["params"]), "llm_parsed"
                    note = f"prelim_form {json.dumps(record['params'], ensure_ascii=False)}" + (
                        f" [LLM 주석] {record['note']}" if record.get("note") else "")
                except Exception as e2:
                    record = repair.reopen_item(raw_dir, record, type(e2).__name__)
        if rec is None:
            if record is None or record["status"] == "parsed":
                record = repair.open_item(raw_dir, "prelim", meta["rcept_no"], meta["corp_code"],
                                          f"dart_prelim/{meta['corp_code']}/{zp.name}", error,
                                          tried=(record or {}).get("tried") or [])
            unresolved.append(meta["rcept_no"])
            basis, period = _guess(zp, meta)
            con.execute("INSERT INTO prelim_filing VALUES (?, ?, ?, ?, ?, ?, ?, NULL, 'unresolved', NULL, NULL, ?, ?, ?, ?)",
                        [meta["rcept_no"], meta["corp_code"], meta["report_nm"].strip(), basis, period,
                         f"{period[:4]}-{_QUARTER_END[int(period[-1])]}" if period else None, _day(meta["rcept_dt"]),
                         f"dart_prelim/{meta['corp_code']}/{zp.name}", hashlib.sha256(zp.read_bytes()).hexdigest(),
                         record["status"], repair.note_text(record)])
            continue
        con.execute("INSERT INTO prelim_filing VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'estimate', NULL, NULL, ?, ?, ?, ?)",
                    [rec["rcept_no"], rec["corp_code"], rec["report_nm"], rec["basis"], rec["period"], rec["period_end"],
                     rec["published_date"], rec["unit"], f"dart_prelim/{meta['corp_code']}/{zp.name}",
                     hashlib.sha256(zp.read_bytes()).hexdigest(), parse_status, note])
        for v in rec["values"]:
            con.execute("INSERT INTO prelim_value VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [rec["rcept_no"], *v])
        filings += 1
        values += len(rec["values"])
    con.execute(_SUPERSEDE)
    superseded = con.execute("SELECT count(*) FROM prelim_filing WHERE status = 'estimate' AND superseded_on IS NOT NULL").fetchone()[0]
    return {"filings": filings, "values": values, "superseded": superseded, "estimate_now": filings - superseded,
            "unresolved": unresolved}


def _guess(zip_path: Path, meta: dict) -> tuple[str, str | None]:
    basis = "consolidated" if "연결" in meta["report_nm"] else "separate"
    try:
        return basis, _period(_rows(zip_path), meta["rcept_no"])
    except Exception:
        return basis, None


def _day(yyyymmdd: str) -> str:
    return f"{yyyymmdd[:4]}-{yyyymmdd[4:6]}-{yyyymmdd[6:8]}"


def read(zip_path: Path, meta: dict, fix: dict | None = None) -> dict:
    rows = _rows(zip_path)
    flat = " ".join(" ".join(r) for r in rows)
    fix = fix or {}
    printed = re.search(r"단위\s*[:：]\s*([가-힣]*원)", flat)
    unit = printed.group(1) if printed else fix.get("unit")
    if fix.get("unit") and fix["unit"] != unit:
        raise ValueError(f"고른 단위({fix['unit']})가 표의 단위({unit})와 다름")
    if unit is None or (not printed and unit not in flat):
        raise ValueError("표에서 단위를 확인할 수 없음")
    period = _period(rows, meta["rcept_no"])
    layout = fix.get("layout") or ("turn" if "흑자적자전환" in flat.replace(" ", "")
                                   else "amount" if "증감액" in flat.replace(" ", "") else "plain")
    labels = {re.sub(r"\s", "", v): k for k, v in (fix.get("labels") or {}).items() if v}
    if fix.get("labels"):
        named = [v for v in fix["labels"].values() if v]
        row_names = {re.sub(r"\s", "", r[0]) for r in rows if r}
        if len(set(named)) != len(named) or any(l not in row_names for l in labels):
            raise ValueError("고른 행 이름이 겹치거나 표에 없음")
        if any(_metric(l) not in (None, m) for l, m in labels.items()):
            raise ValueError("고른 행 이름이 다른 지표 이름과 맞음")
        if not re.search(r"매출|영업수익", next((l for l, m in labels.items() if m == "revenue"), "")):
            raise ValueError("매출 행이 매출·영업수익이 아님")
    find = (lambda lab: labels.get(re.sub(r"\s", "", lab))) if labels else _metric
    values, metric = [], None
    for r in rows:
        if re.match(r"^2\.\s*정보제공", r[0]):
            break
        if len(r) >= 3 and r[1] in ("당해실적", "누계실적"):
            metric, span, cells = find(r[0]), r[1], r[2:]
        elif r[0] in ("당해실적", "누계실적") and metric:
            span, cells = r[0], r[1:]
        else:
            continue
        if metric:
            values.append((metric, "quarter" if span == "당해실적" else "cumulative", *_split(cells, layout, UNITS[unit])))
    if not any(m == "revenue" for m, *_ in values):
        raise ValueError(f"{meta['rcept_no']}: 매출액을 읽지 못함")
    name = meta["report_nm"].strip()
    return {"rcept_no": meta["rcept_no"], "corp_code": meta["corp_code"], "report_nm": name,
            "basis": "consolidated" if "연결" in name else "separate", "period": period,
            "period_end": f"{period[:4]}-{_QUARTER_END[int(period[-1])]}",
            "published_date": f"{meta['rcept_dt'][:4]}-{meta['rcept_dt'][4:6]}-{meta['rcept_dt'][6:]}",
            "unit": unit, "values": values}


def plain_lines(zip_path: Path) -> list[str]:
    rows = [" | ".join(r) for r in _rows(zip_path)]
    if rows:
        return rows
    text = _decoded(zip_path)
    text = html.unescape(re.sub(r"<[^>]+>", "\n", text))
    return [l for l in (re.sub(r"\s+", " ", x).strip() for x in text.splitlines()) if l]


def _decoded(zip_path: Path) -> str:
    z = zipfile.ZipFile(zip_path)
    raw = z.read(z.namelist()[0])
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("euc-kr")


def _rows(zip_path: Path) -> list[list[str]]:
    z = zipfile.ZipFile(zip_path)
    raw = z.read(z.namelist()[0])
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("euc-kr")
    clean = lambda x: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x))).strip()
    rows = [[clean(c) for c in re.findall(r"<t[dhe][^>]*>(.*?)</t[dhe]>", tr, re.S | re.I)]
            for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", text, re.S | re.I)]
    return [r for r in rows if any(r)]


def _period(rows: list[list[str]], rcept_no: str) -> str:
    for r in rows:
        if r[0] == "당기실적":
            ends = re.findall(r"(\d{4})-(\d{2})-\d{2}", " ".join(r))
            if len(ends) == 2:
                return f"{ends[1][0]}Q{(int(ends[1][1]) + 2) // 3}"
    for r in rows:
        m = re.search(r"'?(\d{2,4})[년.]?\s*([1-4])\s*분기", r[0])
        if m and r[0] not in ("구분",):
            y = int(m.group(1))
            return f"{y + 2000 if y < 100 else y}Q{m.group(2)}"
    y, mth = int(rcept_no[:4]), int(rcept_no[4:6])
    return f"{y - 1}Q4" if mth <= 3 else f"{y}Q{(mth - 1) // 3}"


def _metric(label: str) -> str | None:
    lab = label.replace(" ", "")
    return next((k for k, names in METRICS if any(n in lab for n in names)), None)


def _num(s: str) -> Decimal | None:
    s = s.replace(",", "").replace(" ", "").rstrip("%")
    if not re.fullmatch(r"\(?[-+△]?\d+(\.\d+)?\)?", s):
        return None
    v = Decimal(s.strip("()").replace("△", "-"))
    return -abs(v) if s.startswith("(") else v


def _split(cells: list[str], layout: str, scale: int) -> tuple:
    v = cells + [""] * 8
    if layout == "turn":
        cur, prev, qoq, qturn, base, yoy, yturn = v[:7]
    else:
        cur, prev, qoq, base, yoy = v[:5]
        qturn, yturn = qoq, yoy
        if layout == "amount":
            qoq, yoy = (re.search(r"\(([^)]*)\)", x).group(1) if re.search(r"\(([^)]*)\)", x) else x for x in (qoq, yoy))
    money = lambda s: None if _num(s) is None else _num(s) * scale
    pct = lambda s: None if _num(s) is None else float(_num(s))
    note = lambda s: next((t for t in TURNS if t in s.replace(" ", "")), None)
    return money(cur), money(prev), money(base), pct(qoq), pct(yoy), note(qturn), note(yturn)
