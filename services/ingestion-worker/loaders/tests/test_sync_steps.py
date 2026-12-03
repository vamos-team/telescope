import tempfile
import unittest
from pathlib import Path
from unittest import mock

from loaders import sync


class SyncStepsTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        zp = self.dir / "raw" / "dart_xbrl" / "00190321" / "x.zip"
        zp.parent.mkdir(parents=True)
        self.zips = [zp]
        for p in [mock.patch.object(sync, "load_zips", return_value={}),
                  mock.patch.object(sync, "_prelim", return_value={}),
                  mock.patch.object(sync.repair, "sync_statements", return_value={}),
                  mock.patch.object(sync, "_tally", side_effect=lambda stats, raw_dir: stats)]:
            p.start()
            self.addCleanup(p.stop)

    def env(self, **values):
        keys = {"CHROMA_URL": "", sync.ir_documents.MODEL_ENV: "", **values}
        return mock.patch.object(sync.ir_documents, "_env", side_effect=lambda k: keys.get(k, ""))

    def test_no_embed_model_skips_documents(self):
        with self.env(CHROMA_URL="http://chroma"), mock.patch.object(sync, "_documents") as docs:
            stats = sync.load(self.dir / "f.duckdb", self.zips)
        docs.assert_not_called()
        self.assertEqual((stats["failedSteps"], stats["embed"], stats["documentList"]),
                         (["documents", "dart_documents", "repair"], None, []))

    def test_doc_tables_failure_marks_each_step_with_documents(self):
        def documents(stats, *a, **k):
            stats["documents"] = {"items": [{"docType": "IR", "docJson": "versions/a.json", "ready": True}]}
            stats["dart_documents"] = {"items": [{"docType": "DART", "docJson": "versions/b.json", "ready": True}]}

        with self.env(CHROMA_URL="http://chroma", **{sync.ir_documents.MODEL_ENV: "m"}), \
                mock.patch.object(sync, "_documents", side_effect=documents), \
                mock.patch.object(sync.repair, "run", return_value={}), \
                mock.patch.object(sync.ir_documents, "_vision", return_value=None), \
                mock.patch.object(sync.ir_documents, "revision_of", return_value="r"), \
                mock.patch.object(sync.doc_tables, "write", side_effect=OSError), \
                mock.patch.object(sync, "_prelim_documents", return_value={"items": []}):
            stats = sync.load(self.dir / "f.duckdb", self.zips)
        self.assertEqual(stats["failedSteps"], ["documents", "dart_documents"])
        self.assertTrue(all(not i["ready"] for i in stats["documentList"]))
        self.assertEqual(stats["embed"], "m@r")


if __name__ == "__main__":
    unittest.main()
