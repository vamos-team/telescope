import json
import tempfile
import unittest
from pathlib import Path

import duckdb

from loaders import doc_tables


def _doc() -> dict:
    cells = [{"r": 1, "c": 1, "row_label": "서울", "row_path": ["서울"], "col_path": ["면적(㎡)"], "text": "4,415",
              "value": 4415.0, "value_base": 4.415e9, "unit": "백만원", "period": "", "src_ref": "R2C2",
              "note": "", "number_format": ""},
             {"r": 1, "c": 2, "row_label": "서울", "row_path": ["서울"], "col_path": ["장부금액"], "text": "1,200",
              "value": 1200.0, "value_base": 1.2e9, "unit": "백만원", "period": "", "src_ref": "R2C3",
              "note": "", "number_format": ""}]
    table = {"table_no": 0, "unit": "백만원", "context": ["(단위: 백만원)"], "header_paths": [["소재지"], ["면적(㎡)"], ["장부금액"]],
             "rows": [["소재지", "면적(㎡)", "장부금액"], ["서울", "4,415", "1,200"]], "cells": cells, "warnings": []}
    block = {"id": "p0-1", "kind": "table", "table_no": 0, "page": None, "section_path": [], "flags": []}
    return {"document_key": "dart:00231363:20260313000001", "blocks": [block], "tables": [table],
            "source": {"corp_code": "00231363", "doc_type": "DART", "period": "2025FY", "published_date": "2026-03-13"}}


class DocTableUnitTest(unittest.TestCase):
    def test_old_cells_are_recomputed_before_load(self):
        with tempfile.TemporaryDirectory() as d:
            docs = Path(d) / "documents"
            (docs / "versions").mkdir(parents=True)
            (docs / "versions" / "a.json").write_text(json.dumps(_doc(), ensure_ascii=False), encoding="utf-8")
            out = Path(d) / "finance.duckdb"
            item = {"docJson": "versions/a.json", "docVersion": "v1", "publishedDate": "2026-03-13", "validTo": None}
            doc_tables.write(out, docs, [item])
            con = duckdb.connect(str(out), read_only=True)
            rows = con.execute("SELECT col_path[1], unit, value_base FROM doc.doc_cell ORDER BY c").fetchall()
            con.close()
            stored = json.loads((docs / "versions" / "a.json").read_text(encoding="utf-8"))
        self.assertEqual(rows, [("면적(㎡)", "㎡", 4415.0), ("장부금액", "백만원", 1.2e9)])
        self.assertEqual(stored["tables"][0]["cells"][0]["unit"], "백만원")


if __name__ == "__main__":
    unittest.main()
