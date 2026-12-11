"""문서 조각의 회사 이름: 통신 4곳은 고정 값, 새 회사는 적재 요청의 짧은 이름(#946)."""
import copy
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from loaders import ir_documents as I
from loaders import sync

NEW = "00126380"


def dart_doc(corp=NEW):
    d = {"document_key": "dart:20251114000123", "card": None,
         "source": {"doc_type": "DART", "corp_code": corp, "period": "2025Q3", "rcept_no": "20251114000123",
                    "report_code": "11014", "published_date": "2025-11-14", "valid_to": None,
                    "file": f"dart_document/{corp}/20251114000123_11014.zip", "sha256": "abc", "encoder": "enc", "pages": []},
         "blocks": [{"id": "b1", "kind": "heading", "level": 1, "page": None, "bbox": None, "section_path": [], "flags": [],
                     "origin": "code", "table_no": None, "text": "사업의 내용", "display_text": "사업의 내용", "marks": {}},
                    {"id": "b2", "kind": "paragraph", "level": None, "page": None, "bbox": None, "section_path": ["사업의 내용"],
                     "flags": [], "origin": "code", "table_no": None, "text": "메모리 반도체를 만든다",
                     "display_text": "메모리 반도체를 만든다", "marks": {}}],
         "tables": [], "vision": []}
    d["units"], d["chunks"], d["figures"] = I.chunks(d["document_key"], d)
    return d


class CompanyNameTest(unittest.TestCase):
    def test_four_fixed_names_win_over_the_request(self):
        self.assertEqual(I.company_name("00159023", {"00159023": "SK텔레콤"}), "SKT")

    def test_new_company_uses_the_request_short_name_then_the_fallback(self):
        self.assertEqual(I.company_name(NEW, {NEW: "삼성전자"}, "다른 이름"), "삼성전자")
        self.assertEqual(I.company_name(NEW, None, "삼성전자"), "삼성전자")
        with self.assertRaises(ValueError):
            I.company_name(NEW)

    def test_dart_chunk_of_a_new_company_gets_the_request_name(self):
        d = {**dart_doc(), "doc_version": "v1"}
        self.assertEqual(I._metadata(d, d["chunks"][0], {NEW: "삼성전자"})["company"], "삼성전자")
        self.assertEqual(I._unit_metadata(d, d["units"][0], {NEW: "삼성전자"})["company"], "삼성전자")


class StoreTest(unittest.TestCase):
    def setUp(self):
        import chromadb
        self.client = chromadb.EphemeralClient()
        for name in (I.COLLECTION, I.UNITS):
            try:
                self.client.delete_collection(name)
            except Exception:
                pass
        self.col = self.client.get_or_create_collection(I.COLLECTION, embedding_function=None)
        I._CLIENTS[id(self.col)] = self.client
        self.tmp = tempfile.TemporaryDirectory()
        for p in (mock.patch.object(I, "_embed", lambda texts, model: np.ones((len(texts), 4))),
                  mock.patch.object(I, "revision_of", lambda model: "rev1")):
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def test_new_company_dart_document_is_stored_with_its_name(self):
        done = {"documents": 0, "chunks": 0, "reused": 0, "reloaded": 0}
        item = I.store(self.col, copy.deepcopy(dart_doc()), "m", done, self.tmp.name, {NEW: "삼성전자"})
        self.assertTrue(item["ready"])
        got = self.col.get(where={"corp_code": NEW}, include=["metadatas"])["metadatas"]
        self.assertTrue(got)
        self.assertEqual({m["company"] for m in got}, {"삼성전자"})

    def test_four_companies_keep_the_same_doc_version_with_or_without_names(self):
        done = {"documents": 0, "chunks": 0, "reused": 0, "reloaded": 0}
        a = I.store(self.col, copy.deepcopy(dart_doc("00190321")), "m", done, self.tmp.name)
        b = I.store(self.col, copy.deepcopy(dart_doc("00190321")), "m", done, self.tmp.name, {"00190321": "케이티"})
        self.assertEqual(a["docVersion"], b["docVersion"])
        self.assertEqual(done["reused"], 1)
        got = self.col.get(where={"corp_code": "00190321"}, include=["metadatas"])["metadatas"]
        self.assertEqual({m["company"] for m in got}, {"KT"})


class SyncNamesTest(unittest.TestCase):
    def test_document_steps_get_the_short_names_of_the_request(self):
        seen = {}

        def step(name):
            def run(*args, **kw):
                seen[name] = kw.get("names")
                return {"items": []}
            return run
        with mock.patch.object(sync.ir_documents, "load", step("ir")), \
                mock.patch.object(sync.dart_documents, "load", step("dart")), \
                mock.patch.object(sync, "_summarizer", return_value=None):
            sync._documents({}, "out.duckdb", Path("raw"), Path("data"), "chroma", [NEW], names={NEW: "삼성전자"})
        self.assertEqual(seen, {"ir": {NEW: "삼성전자"}, "dart": {NEW: "삼성전자"}})

    def test_unread_prelim_documents_get_the_short_names_too(self):
        d = dart_doc()
        d["document_key"] = "prelim:1"
        with mock.patch.object(sync.repair, "prelim_documents", return_value=[d]), \
                mock.patch.object(sync.ir_documents, "_collection"), \
                mock.patch.object(sync.ir_documents, "_env", return_value="m"), \
                mock.patch.object(sync.ir_documents, "store") as store:
            sync._prelim_documents(Path("raw"), Path("docs"), "chroma", [NEW], {NEW: "삼성전자"})
        self.assertEqual(store.call_args.args[-1], {NEW: "삼성전자"})


class ReviewTest(unittest.TestCase):
    def test_request_entry_without_names_is_not_a_company_name(self):
        targets = [{"corp_code": NEW, "short_name": NEW}, {"corp_code": "00164779", "short_name": "SK하이닉스"},
                   {"corp_code": "00190321", "short_name": "KT"}]
        self.assertEqual(sync._names(targets), {"00164779": "SK하이닉스", "00190321": "KT"})

    def test_card_company_change_alone_rewrites_the_canvas_json(self):
        saved = {**dart_doc(), "card": {"company": "삼성전자 주식회사"}}
        self.assertTrue(I.changed(saved, {**dart_doc(), "card": {"company": "삼성전자"}}))
        self.assertFalse(I.changed(saved, {**dart_doc(), "card": {"company": "삼성전자 주식회사"}}))
        self.assertFalse(I.changed(dart_doc(), dart_doc()))


if __name__ == "__main__":
    unittest.main()
