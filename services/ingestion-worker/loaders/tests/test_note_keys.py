import json
import tempfile
import unittest
from pathlib import Path

import duckdb

from loaders import doc_tables
from loaders.dart_documents import note_keys

NOTES = "D-0-3-3-0"


def _blocks(items: list[tuple[str, str]], code: str = NOTES) -> list[dict]:
    out = [{"id": "h", "kind": "heading", "text": "3. 연결재무제표 주석", "marks": {"section_code": code}}]
    for i, (kind, text) in enumerate(items):
        out.append({"id": f"b{i}", "kind": kind, "text": text, "marks": {"section_code": code}})
    return out


class NoteKeyTest(unittest.TestCase):
    def test_heading_and_paragraph_starts(self):
        doc = {"blocks": _blocks([("heading", "1. 회사의 개요"), ("table", ""),
                                  ("paragraph", "2. 재무제표 작성기준 연결실체는 …"), ("table", ""),
                                  ("paragraph", "내역은 다음과 같습니다. 3. 회계정책의 변경"), ("table", "")])}
        keys = note_keys(doc)
        self.assertEqual(keys["b1"], ("1", "consolidated"))
        self.assertEqual(keys["b3"], ("2", "consolidated"))
        self.assertEqual(keys["b5"], ("3", "consolidated"))

    def test_backward_number_is_not_a_note(self):
        doc = {"blocks": _blocks([("heading", "1. 회사의 개요"), ("heading", "2. 영업비용"), ("table", ""),
                                  ("heading", "1. 기타수익 및 기타비용"), ("table", ""),
                                  ("paragraph", "내역은 다음과 같습니다. 3. 금융수익"), ("table", "")])}
        keys = note_keys(doc)
        self.assertEqual(keys["b2"], ("2", "consolidated"))
        self.assertNotIn("b4", keys)
        self.assertEqual(keys["b6"], ("3", "consolidated"))

    def test_repeated_notes_after_last_note_stay_without_key(self):
        doc = {"blocks": _blocks([("heading", "1. 회사의 개요"), ("table", ""), ("heading", "2. 보고기간 후 사건"),
                                  ("table", ""), ("paragraph", "1. 일반사항"), ("table", ""),
                                  ("heading", "2. 중요한 회계정책"), ("table", "")])}
        keys = note_keys(doc)
        self.assertEqual(keys["b1"], ("1", "consolidated"))
        self.assertEqual(keys["b3"], ("2", "consolidated"))
        self.assertNotIn("b5", keys)
        self.assertNotIn("b7", keys)

    def test_missing_heading_drops_the_note_before_it(self):
        doc = {"blocks": _blocks([("heading", "1. 회사의 개요"), ("heading", "2. 영업비용"), ("table", ""),
                                  ("heading", "1. 기타수익 및 기타비용"), ("table", ""), ("heading", "4. 법인세"), ("table", "")])}
        keys = note_keys(doc)
        self.assertNotIn("b2", keys)
        self.assertNotIn("b4", keys)
        self.assertEqual(keys["b6"], ("4", "consolidated"))

    def test_gap_leaves_table_without_key(self):
        doc = {"blocks": _blocks([("heading", "1. 범주별 금융상품"), ("table", ""), ("heading", "2. 매출채권"), ("table", ""),
                                  ("heading", "5. 재고자산"), ("table", "")])}
        keys = note_keys(doc)
        self.assertEqual(keys["b1"], ("1", "consolidated"))
        self.assertNotIn("b3", keys)
        self.assertEqual(keys["b5"], ("5", "consolidated"))

    def test_sub_numbers_and_shared_heading(self):
        doc = {"blocks": _blocks([("heading", "1. 리스"), ("table", ""), ("heading", "2. 순확정급여부채 / 3. 확정기여제도"),
                                  ("table", ""), ("heading", "4-1. 우발부채"), ("table", ""), ("heading", "4-2 약정사항"),
                                  ("table", "")], "D-0-3-5-0")}
        keys = note_keys(doc)
        self.assertEqual(keys["b3"], ("2, 3", "separate"))
        self.assertEqual(keys["b5"], ("4-1", "separate"))
        self.assertEqual(keys["b7"], ("4-2", "separate"))

    def test_outside_note_sections(self):
        doc = {"blocks": _blocks([("heading", "1. 회사의 개요"), ("table", "")], "D-0-3-2-0")}
        self.assertEqual(note_keys(doc), {})

    def test_doc_table_columns(self):
        doc = {"document_key": "dart:20210331000001", "blocks": [
                   {"id": "h", "kind": "heading", "text": "3. 연결재무제표 주석", "marks": {"section_code": NOTES},
                    "page": None, "section_path": [], "flags": []},
                   {"id": "p1", "kind": "heading", "text": "1. 유형자산", "marks": {"section_code": NOTES},
                    "page": None, "section_path": [], "flags": []},
                   {"id": "t1", "kind": "table", "table_no": 0, "text": "", "marks": {"section_code": NOTES},
                    "page": None, "section_path": [], "flags": []}],
               "tables": [{"table_no": 0, "rows": [["구분", "토지"], ["취득원가", "100"]], "cells": [], "context": [],
                           "header_paths": [["구분"], ["토지"]], "warnings": []}],
               "source": {"corp_code": "00243988", "doc_type": "DART", "rcept_no": "20210331000001", "period": "2020Q4",
                          "published_date": "2021-03-31"}}
        with tempfile.TemporaryDirectory() as d:
            docs = Path(d)
            (docs / "a.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
            out = docs / "finance.duckdb"
            doc_tables.write(out, docs, [{"docJson": "a.json", "docVersion": "v1", "publishedDate": "2021-03-31",
                                          "validTo": None}])
            con = duckdb.connect(str(out), read_only=True)
            got = con.execute("SELECT note_no, note_basis FROM doc.doc_table").fetchall()
            con.close()
        self.assertEqual(got, [("1", "consolidated")])


if __name__ == "__main__":
    unittest.main()
