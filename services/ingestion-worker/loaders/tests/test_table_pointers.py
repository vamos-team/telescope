import importlib.util
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

import duckdb

from loaders import dart_documents as dd
from loaders import xbrl
from loaders.statements import schema

RCEPT = "20260318000001"
ROLE = "http://dart.fss.or.kr/role/ifrs/dart_2024-06-30_role-D210000"
SCOPE_AXIS = "ifrs-full_ConsolidatedAndSeparateFinancialStatementsAxis"
RETRIEVAL = Path(__file__).resolve().parents[3] / "retrieval"


def _db(extra_dim: bool) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute(xbrl.SCHEMA)
    schema.create(con)
    con.execute("INSERT INTO filing VALUES (?, '00159023', '11011', DATE '2026-03-18', DATE '2025-12-31', 'x.zip', 'h', now(), 't', [])", [RCEPT])
    con.execute("INSERT INTO role VALUES (?, ?, '[D210000] 재무상태표 - 연결')", [RCEPT, ROLE])
    con.execute("INSERT INTO unit VALUES (?, 'KRW', 'iso4217:KRW', NULL)", [RCEPT])
    con.executemany("INSERT INTO presentation VALUES (?, ?, ?, ?, ?, NULL)", [
        (RCEPT, ROLE, "ifrs-full_StatementOfFinancialPositionAbstract", "ifrs-full_Assets", 1),
        (RCEPT, ROLE, "ifrs-full_StatementOfFinancialPositionAbstract", "ifrs-full_Liabilities", 2)])
    con.executemany("INSERT INTO context VALUES (?, ?, 'instant', NULL, ?)", [
        (RCEPT, "CFY2025eFY", date(2025, 12, 31)), (RCEPT, "CFY2025eFY_seg", date(2025, 12, 31))])
    con.execute("INSERT INTO context_dim VALUES (?, 'CFY2025eFY_seg', 'ifrs-full_SegmentsAxis', 'entity_MobileMember')", [RCEPT])
    facts = [(1, "ifrs-full_Assets", "CFY2025eFY", 1000), (2, "ifrs-full_Liabilities", "CFY2025eFY", 400)]
    if extra_dim:
        facts.append((3, "ifrs-full_Assets", "CFY2025eFY_seg", 99))
    for seq, concept, context, value in facts:
        con.execute("INSERT INTO fact_numeric VALUES (?, ?, ?, ?, 'KRW', '-6', ?, ?)", [RCEPT, seq, concept, context, str(value), value])
        con.execute("INSERT INTO fact_annotation (rcept_no, seq, role_uri) VALUES (?, ?, ?)", [RCEPT, seq, ROLE])
    con.execute("INSERT INTO stmt.statement (rcept_no, role_code, kind, scope) VALUES (?, 'D210000', 'BS', 'consolidated')", [RCEPT])
    return con


def _doc(cells: list[tuple[str, str, float]]) -> dict:
    table = {"table_no": 0, "marks": {"group": "{XBRL}BS_C"},
             "cells": [{"code": code, "context": context, "value": value, "value_base": value, "text": f"{value:,.0f}"}
                       for code, context, value in cells]}
    block = {"id": "p0-1", "kind": "table", "table_no": 0}
    return {"source": {"rcept_no": RCEPT}, "blocks": [block], "tables": [table]}


class TablePointerTest(unittest.TestCase):
    def test_plain_table_is_replaced(self):
        con = _db(extra_dim=False)
        doc = _doc([("ifrs-full_Assets", "CFY2025eFY", 1000), ("ifrs-full_Liabilities", "CFY2025eFY", 400)])
        replaced, linked = dd.pointers(doc, dd.known(con, RCEPT))
        self.assertEqual(replaced["p0-1"]["table_id"], f"{RCEPT}:D210000")
        self.assertEqual(linked, {})

    def test_cell_with_other_dimension_keeps_table(self):
        con = _db(extra_dim=True)
        doc = _doc([("ifrs-full_Assets", "CFY2025eFY", 1000), ("ifrs-full_Assets", "CFY2025eFY_seg", 99)])
        replaced, linked = dd.pointers(doc, dd.known(con, RCEPT))
        self.assertEqual(replaced, {})
        self.assertEqual(linked["p0-1"], f"{RCEPT}:D210000")

    def test_unmarked_value_not_in_table_keeps_table(self):
        con = _db(extra_dim=True)
        doc = _doc([("", "", 1000), ("", "", 99)])
        replaced, linked = dd.pointers(doc, dd.known(con, RCEPT))
        self.assertEqual(replaced, {})
        self.assertIn("p0-1", linked)

    def test_rule_matches_retrieval_table(self):
        tables = _retrieval_tables(self)
        con = _db(extra_dim=True)
        con.execute("SET schema = 'main'")
        got = tables.get_table(con.cursor(), f"{RCEPT}:D210000", same={})
        _, values = dd.served(con, RCEPT)
        self.assertEqual(values["D210000"], _shown(got))

    def test_note_rule_matches_retrieval_fixture(self):
        tables = _retrieval_tables(self)
        spec = importlib.util.spec_from_file_location("retrieval_xbrl_fixture", RETRIEVAL / "tests" / "xbrl_fixture.py")
        xbrl_fixture = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(xbrl_fixture)
        with tempfile.TemporaryDirectory() as tmp:
            con = duckdb.connect(str(xbrl_fixture.build(Path(tmp) / "f.duckdb")))
            checked = 0
            for (rcept_no,) in con.execute("SELECT rcept_no FROM filing").fetchall():
                filing = tables._filing(con.cursor(), rcept_no)
                built = {t["tableId"].split(":")[1]: t for t in tables.build_tables(con.cursor(), filing, notes=True, same={})}
                _, values = dd.served(con, rcept_no)
                for code, t in built.items():
                    if dd._SERVED.fullmatch(code) or dd._SERVED_NOTE.fullmatch(code):
                        self.assertEqual(values.get(code, set()), _shown(t), f"{rcept_no}:{code}")
                        checked += code.startswith("D8")
            self.assertGreater(checked, 0)

    def test_note_table_is_replaced_with_note_title(self):
        con = _db(extra_dim=False)
        have = dd.known(con, RCEPT)
        have["roles"].add("D822100")
        have["titles"]["D822100"] = "[D822100] 12. 유형자산 | 12. Property, Plant and Equipment"
        have["facts"]["D822100"] = {("ifrs-full_PropertyPlantAndEquipment", "CFY2025eFY")}
        doc = {"source": {"rcept_no": RCEPT}, "blocks": [{"id": "p0-9", "kind": "table", "table_no": 9}],
               "tables": [{"table_no": 9, "marks": {"group": "{XBRL}NT_C_D822100"},
                           "cells": [{"code": "ifrs-full_PropertyPlantAndEquipment", "context": "CFY2025eFY",
                                      "value": 5.0, "value_base": 5.0, "text": "5"}]}]}
        replaced, linked = dd.pointers(doc, have)
        self.assertEqual(replaced["p0-9"], {"table_id": f"{RCEPT}:D822100", "title": "연결 주석 12. 유형자산"})
        self.assertEqual(linked, {})


def _shown(table: dict) -> set:
    return {abs(float(v)) for row in table["rows"] for v in row["values"] if isinstance(v, (int, float))}


def _retrieval_tables(case: unittest.TestCase):
    if not (RETRIEVAL / "stores" / "duckdb" / "tables.py").exists():
        case.skipTest("retrieval 코드가 없음")
    sys.path.insert(0, str(RETRIEVAL))
    try:
        from stores.duckdb import tables
    except ImportError as e:
        case.skipTest(f"retrieval을 불러오지 못함({e})")
    finally:
        sys.path.remove(str(RETRIEVAL))
    return tables

if __name__ == "__main__":
    unittest.main()
