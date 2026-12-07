"""점과 점을 잇는 선을 배치의 DuckDB 판에 넣는다. 명세: docs/ai/disclosure-loading.md"""
from __future__ import annotations

import json
import logging
import zipfile
from datetime import date
from pathlib import Path

from collectors import dart_document
from parsers import report_links

log = logging.getLogger(__name__)

SCHEMA = """
CREATE SCHEMA IF NOT EXISTS rel;
CREATE TABLE IF NOT EXISTS rel.link (
    kind VARCHAR NOT NULL, src VARCHAR NOT NULL, seq INTEGER NOT NULL, dst VARCHAR NOT NULL, corp_code VARCHAR,
    src_part VARCHAR, src_label VARCHAR, basis VARCHAR NOT NULL, note VARCHAR, known_date DATE NOT NULL,
    PRIMARY KEY (kind, src, seq)
);
"""
REPORT_CITES_FILING = "report_cites_filing"
RESULT_OF_DECISION = "result_of_decision"
CORRECTS = "corrects"
RELEASE_OF_REPORT = "release_of_report"
FOLLOWS_REPORT = "follows_report"
NEWS_MENTIONS_FILING = "news_mentions_filing"
SAME_VALUE_AND_DATE = "same_value_and_date"
NEWS_DAYS_BEFORE, NEWS_DAYS_AFTER = 1, 7
NEWS_MIN_VALUE = 1_000_000
EOK, JO = 100_000_000, 1_000_000_000_000
COMPANY_LINK, STATED_DATE, SAME_NAME, SAME_QUARTER, SEQUENCE = "company_link", "stated_date", "same_name", "same_quarter", "sequence"
DECISION_FORMS = {"00681": ("11332",), "00683": ("11333",), "00691": ("11334",), "00693": ("11335", "11334")}
DECISION_DATE_PARAGRAPH = 2
LATE_RECEIPT_DAYS = 7


def filing_key(rcept_no: str) -> str:
    return f"dart:{rcept_no}"


def _later(day: str, rcept_no: str) -> str:
    try:
        return max(day, date.fromisoformat(dart_document.rcept_date(rcept_no)).isoformat())
    except ValueError:
        return day


def replace(con, kind: str, rows: list[list]) -> None:
    con.execute(SCHEMA)
    con.execute("DELETE FROM rel.link WHERE kind = ?", [kind])
    if rows:
        con.executemany(f"INSERT INTO rel.link VALUES ({', '.join('?' * 10)})", rows)


def report_citations(con, raw_dir: Path, corp_codes: list[str] | None = None) -> dict:
    raw_dir = Path(raw_dir)
    rows, stats = [], {"reports": 0, "links": 0, "unreadable": 0}
    for folder in sorted(p for p in (raw_dir / dart_document.SOURCE).glob("*") if p.is_dir()):
        if corp_codes and folder.name not in corp_codes:
            continue
        for meta_path in sorted(folder.glob("*.json")):
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            rcept_no = meta["rcept_no"]
            try:
                with zipfile.ZipFile(meta_path.with_suffix(".zip")) as z:
                    found = report_links.read(z.read(f"{rcept_no}.xml"))
            except Exception as e:
                log.warning("정기보고서 원문의 공시 링크를 읽지 못함: %s (%s)", rcept_no, type(e).__name__)
                stats["unreadable"] += 1
                continue
            stats["reports"] += 1
            stats["links"] += len(found)
            rows += [[REPORT_CITES_FILING, filing_key(rcept_no), seq, filing_key(f["rcept_no"]), folder.name,
                      f["section_code"], f["section_title"], COMPANY_LINK, f["text"] or None,
                      _later(dart_document.rcept_date(rcept_no), f["rcept_no"])]
                     for seq, f in enumerate(found)]
    replace(con, REPORT_CITES_FILING, rows)
    return stats


def decision_results(con) -> dict:
    rows, stats = [], {"results": 0, "links": 0, "no_date": 0, "no_decision": 0}
    for result_form, decision_forms in DECISION_FORMS.items():
        found = con.execute("""
            SELECT r.rcept_no, r.corp_code, r.published_date, d.labels[1], d.text, d.date,
                   (SELECT x.rcept_no FROM disc.filing x
                    WHERE x.corp_code = r.corp_code AND list_contains(?, x.form_code)
                      AND x.published_date BETWEEN d.date AND d.date + ? AND x.published_date <= r.published_date
                    ORDER BY x.published_date, x.rcept_no LIMIT 1)
            FROM disc.filing r
            LEFT JOIN disc.field d ON d.rcept_no = r.rcept_no AND d.table_no IS NULL AND d.r = ?
            WHERE r.form_code = ? ORDER BY r.rcept_no""",
            [list(decision_forms), LATE_RECEIPT_DAYS, DECISION_DATE_PARAGRAPH, result_form]).fetchall()
        for rcept_no, corp, published, label, text, stated, decision in found:
            stats["results"] += 1
            if stated is None:
                stats["no_date"] += 1
            elif decision is None:
                stats["no_decision"] += 1
            else:
                stats["links"] += 1
                rows.append([RESULT_OF_DECISION, filing_key(rcept_no), 0, filing_key(decision), corp, None, label, STATED_DATE, text,
                             published])
    replace(con, RESULT_OF_DECISION, rows)
    return stats


def corrections(con) -> dict:
    found = con.execute("""
        WITH f AS (SELECT *, regexp_replace(report_nm, '^(\\[[^\\]]*\\])+', '') AS base FROM disc.filing)
        SELECT a.rcept_no, a.corp_code, a.published_date, a.corrects_date,
               (SELECT min(b.rcept_no) FROM f b
                WHERE b.corp_code = a.corp_code AND b.base = a.base AND b.flr_nm IS NOT DISTINCT FROM a.flr_nm
                  AND b.rcept_no < a.rcept_no AND b.published_date BETWEEN a.corrects_date AND a.corrects_date + ?),
               (SELECT max(b.rcept_no) FROM f b
                WHERE b.corp_code = a.corp_code AND b.base = a.base AND b.flr_nm IS NOT DISTINCT FROM a.flr_nm
                  AND b.rcept_no < a.rcept_no AND b.report_nm = b.base)
        FROM f a WHERE a.report_nm <> a.base ORDER BY a.rcept_no""", [LATE_RECEIPT_DAYS]).fetchall()
    rows, stats = [], {"corrections": len(found), STATED_DATE: 0, SAME_NAME: 0, "no_original": 0}
    for rcept_no, corp, published, stated, dated, named in found:
        original, basis = (dated, STATED_DATE) if dated else (named, SAME_NAME)
        if original is None:
            stats["no_original"] += 1
            continue
        stats[basis] += 1
        rows.append([CORRECTS, filing_key(rcept_no), 0, filing_key(original), corp, None, None, basis,
                     stated.isoformat() if stated else None, published])
    replace(con, CORRECTS, rows)
    return stats


def _has(con, schema: str, table: str) -> bool:
    return bool(con.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema = ? AND table_name = ?",
                            [schema, table]).fetchone()[0])


def earnings_releases(con) -> dict:
    rows = [[RELEASE_OF_REPORT, filing_key(src), 0, filing_key(dst), corp, basis, None, SAME_QUARTER, period, known]
            for src, dst, corp, basis, period, known in con.execute("""
                SELECT p.rcept_no, r.rcept_no, p.corp_code, p.basis, p.period, greatest(p.published_date, r.rcept_date)
                FROM prelim_filing p JOIN stmt.filing r
                  ON r.corp_code = p.corp_code AND r.period_end = p.period_end AND r.amends IS NULL
                ORDER BY p.rcept_no""").fetchall()]
    stats = {"prelim": len(rows), "ir": 0}
    if _has(con, "doc", "doc_table"):
        found = con.execute("""
            SELECT i.document_key, r.rcept_no, i.corp_code, i.period, greatest(i.published_date, r.rcept_date)
            FROM (SELECT DISTINCT document_key, corp_code, period, published_date FROM doc.doc_table WHERE doc_type = 'IR') i
            JOIN (SELECT DISTINCT corp_code, period, period_end FROM prelim_filing) p
              ON p.corp_code = i.corp_code AND p.period = i.period
            JOIN stmt.filing r ON r.corp_code = i.corp_code AND r.period_end = p.period_end AND r.amends IS NULL
            ORDER BY i.document_key""").fetchall()
        rows += [[RELEASE_OF_REPORT, src, 0, filing_key(dst), corp, None, None, SAME_QUARTER, period, known]
                 for src, dst, corp, period, known in found]
        stats["ir"] = len(found)
    replace(con, RELEASE_OF_REPORT, rows)
    return stats


def report_sequence(con) -> dict:
    found = con.execute("""
        SELECT rcept_no, lag(rcept_no) OVER w, corp_code, lag(period) OVER w, rcept_date
        FROM stmt.filing WHERE amends IS NULL
        WINDOW w AS (PARTITION BY corp_code ORDER BY period_end, rcept_no) ORDER BY rcept_no""").fetchall()
    rows = [[FOLLOWS_REPORT, filing_key(src), 0, filing_key(dst), corp, None, None, SEQUENCE, period, known]
            for src, dst, corp, period, known in found if dst]
    replace(con, FOLLOWS_REPORT, rows)
    return {"links": len(rows)}


def article_key(article_id: str) -> str:
    return f"news:{article_id}"


def number_texts(value: float) -> list[str]:
    if value != int(value) or value <= 0:
        return []
    n, out = int(value), []
    if n >= NEWS_MIN_VALUE:
        out.append(f"{n:,}")
    for unit, name in ((JO, "조"), (EOK, "억")):
        if n % unit == 0:
            out += list(dict.fromkeys((f"{n // unit:,}{name}", f"{n // unit}{name}")))
    return out


def date_texts(day) -> list[str]:
    return [f"{day.month}월 {day.day}일", f"{day.month}월{day.day}일", day.isoformat(),
            f"{day.year}.{day.month:02d}.{day.day:02d}", f"{day.year}.{day.month}.{day.day}"]


def _standalone(text: str, piece: str) -> bool:
    start = text.find(piece)
    while start >= 0:
        before, after = text[start - 1:start], text[start + len(piece):start + len(piece) + 1]
        if not (before.isdigit() or before in (",", ".")) and not (after.isdigit() or (after == "," and piece[-1].isdigit())):
            return True
        start = text.find(piece, start + 1)
    return False


def news_mentions(con) -> dict:
    filings: dict[str, list] = {}
    for rcept_no, corp, published, values, dates in con.execute("""
            SELECT f.rcept_no, f.corp_code, f.published_date,
                   list(DISTINCT d.value) FILTER (WHERE d.value IS NOT NULL), list(DISTINCT d.date) FILTER (WHERE d.date IS NOT NULL)
            FROM disc.filing f JOIN disc.field d USING (rcept_no) GROUP BY ALL""").fetchall():
        numbers = [t for v in values or [] for t in number_texts(v)]
        if numbers and dates:
            filings.setdefault(corp, []).append((published, rcept_no, numbers, [t for d in dates for t in date_texts(d)]))
    rows, stats = [], {"articles": 0, "links": 0}
    for article_id, corp, published, text in con.execute("""
            SELECT a.article_id, c.corp_code, a.published_date,
                   concat_ws(' ', a.title, a.description, a.body_text)
            FROM news.article a JOIN news.article_corp c USING (article_id) ORDER BY a.article_id, c.corp_code""").fetchall():
        stats["articles"] += 1
        seq = sum(1 for r in rows if r[1] == article_key(article_id))
        for filed, rcept_no, numbers, dates in sorted(filings.get(corp, [])):
            if not -NEWS_DAYS_BEFORE <= (published - filed).days <= NEWS_DAYS_AFTER:
                continue
            number = next((n for n in numbers if _standalone(text, n)), None)
            day = next((d for d in dates if _standalone(text, d)), None)
            if number and day:
                rows.append([NEWS_MENTIONS_FILING, article_key(article_id), seq, filing_key(rcept_no), corp, None, None,
                             SAME_VALUE_AND_DATE, f"{number} / {day}", max(published, filed)])
                seq += 1
    stats["links"] = len(rows)
    replace(con, NEWS_MENTIONS_FILING, rows)
    return stats


def load(db_path: str | Path, raw_dir: Path, corp_codes: list[str] | None = None) -> dict:
    import duckdb
    con = duckdb.connect(str(db_path))
    try:
        con.execute("BEGIN")
        stats = {REPORT_CITES_FILING: report_citations(con, raw_dir, corp_codes)}
        if _has(con, "disc", "field"):
            stats[RESULT_OF_DECISION] = decision_results(con)
            stats[CORRECTS] = corrections(con)
            if _has(con, "news", "article"):
                stats[NEWS_MENTIONS_FILING] = news_mentions(con)
        if _has(con, "stmt", "filing"):
            stats[FOLLOWS_REPORT] = report_sequence(con)
            if _has(con, "main", "prelim_filing"):
                stats[RELEASE_OF_REPORT] = earnings_releases(con)
        con.execute("COMMIT")
        return stats
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()
