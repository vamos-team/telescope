import copy
import tempfile
import unittest
from unittest import mock

import numpy as np

from loaders import ir_documents as I


def doc(text="영업수익은 늘었다", valid_to=None):
    d = {"document_key": "ir:00159023:2025Q1", "card": {"title": "SKT 2025년 1분기 실적발표", "date": "2025-05-08"},
         "source": {"corp_code": "00159023", "period": "2025Q1", "published_date": "2025-05-08", "valid_to": valid_to,
                    "file": "ir/00159023/2025Q1.pdf", "sha256": "abc", "encoder": "enc", "pages": [{"page": 1}]},
         "blocks": [{"id": "p1-1", "kind": "heading", "level": 1, "page": 1, "bbox": None, "section_path": [], "flags": [],
                     "origin": "code", "table_no": None, "text": "실적", "display_text": "실적", "marks": {}},
                    {"id": "p1-2", "kind": "paragraph", "level": None, "page": 1, "bbox": None, "section_path": ["실적"],
                     "flags": [], "origin": "code", "table_no": None, "text": text, "display_text": text, "marks": {}}],
         "tables": [], "vision": []}
    d["units"], d["chunks"], d["figures"] = I.chunks(d["document_key"], d)
    return d


class DocVersionTest(unittest.TestCase):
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
        self.patch = mock.patch.object(I, "_embed", lambda texts, model: np.ones((len(texts), 4)))
        self.patch.start()
        self.revision = mock.patch.object(I, "revision_of", lambda model: "rev1")
        self.revision.start()

    def tearDown(self):
        self.patch.stop()
        self.revision.stop()
        self.tmp.cleanup()

    def store(self, d):
        done = {"documents": 0, "chunks": 0, "reused": 0, "reloaded": 0}
        return I.store(self.col, copy.deepcopy(d), "m", done, self.tmp.name), done

    def test_same_content_reused_without_duplicates(self):
        first, _ = self.store(doc())
        again, done = self.store(doc())
        self.assertEqual(first["docVersion"], again["docVersion"])
        self.assertEqual(done["reused"], 1)
        self.assertTrue(again["ready"])
        self.assertEqual(self.col.count(), first["chunks"])

    def test_dates_do_not_change_version(self):
        a, _ = self.store(doc())
        b, _ = self.store(doc(valid_to="2025-08-10"))
        self.assertEqual(a["docVersion"], b["docVersion"])
        self.assertEqual(b["validTo"], "2025-08-10")
        for col in (self.col, I._units_collection(self.col)):
            self.assertEqual({m["valid_to"] for m in col.get(where={"doc_version": a["docVersion"]})["metadatas"]}, {20250810})

    def test_new_content_adds_version_and_keeps_old(self):
        a, _ = self.store(doc())
        b, _ = self.store(doc("영업수익은 줄었다"))
        self.assertNotEqual(a["docVersion"], b["docVersion"])
        for v in (a, b):
            self.assertEqual(len(self.col.get(where={"doc_version": v["docVersion"]})["ids"]), v["chunks"])

    def test_partial_version_is_refilled(self):
        a, _ = self.store(doc())
        ids = self.col.get(where={"doc_version": a["docVersion"]})["ids"]
        self.col.delete(ids=ids[:1])
        b, done = self.store(doc())
        self.assertEqual(done["reloaded"], 1)
        self.assertTrue(b["ready"])

    def test_model_change_makes_new_version(self):
        a, _ = self.store(doc())
        with mock.patch.object(I, "revision_of", lambda model: "rev2"):
            b, _ = self.store(doc())
        self.assertNotEqual(a["docVersion"], b["docVersion"])

    def test_text_hash_backfilled_without_new_version(self):
        a, _ = self.store(doc())
        got = self.col.get(where={"doc_version": a["docVersion"]}, include=["metadatas"])
        for k, m in zip(got["ids"], got["metadatas"]):
            self.col.update(ids=[k], metadatas=[{**{x: y for x, y in m.items() if x != "text_hash"}, "text_hash": ""}])
        b, done = self.store(doc())
        self.assertEqual(a["docVersion"], b["docVersion"])
        self.assertEqual(done["reused"], 1)
        hashes = {m["text_hash"] for m in self.col.get(where={"doc_version": a["docVersion"]})["metadatas"]}
        self.assertNotIn("", hashes)

    def test_same_text_same_hash_across_periods(self):
        self.assertEqual(I.text_hash("영업수익은  늘었다\n"), I.text_hash("영업수익은 늘었다"))
        self.assertNotEqual(I.text_hash("영업수익은 늘었다"), I.text_hash("영업수익은 줄었다"))


if __name__ == "__main__":
    unittest.main()
