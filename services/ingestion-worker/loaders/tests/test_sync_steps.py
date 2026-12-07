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

    def full_run(self, repair_result):
        """문서 적재까지 도는 한 번의 적재. 단계 함수는 모두 가짜다."""
        with self.env(CHROMA_URL="http://chroma", **{sync.ir_documents.MODEL_ENV: "m"}), \
                mock.patch.object(sync, "_documents"), \
                mock.patch.object(sync.market, "load", return_value={"rows": 1}), \
                mock.patch.object(sync.news, "load", side_effect=RuntimeError), \
                mock.patch.object(sync.repair, "run", return_value=repair_result), \
                mock.patch.object(sync.ir_documents, "_vision", return_value=None), \
                mock.patch.object(sync.ir_documents, "revision_of", return_value="r"), \
                mock.patch.object(sync.doc_tables, "write", return_value={}), \
                mock.patch.object(sync, "_prelim_documents", return_value={"items": []}):
            return sync.load(self.dir / "f.duckdb", self.zips)

    def test_step_timings_are_recorded_in_order_without_changing_results(self):
        stats = self.full_run({})
        self.assertEqual([t["step"] for t in stats["timings"]],
                         ["fingerprint", "financials", "prelim", "market", "news", "disclosures", "documents", "repair",
                          "doc_tables", "prelim_documents", "links"])
        for t in stats["timings"]:
            self.assertEqual(set(t), {"step", "startedAt", "finishedAt", "seconds", "ok"})
            self.assertGreaterEqual(t["seconds"], 0)
        # 실패한 단계도 시간은 남고, 실패 처리(오류 기록)는 그대로다
        news = next(t for t in stats["timings"] if t["step"] == "news")
        self.assertFalse(news["ok"])
        self.assertEqual(stats["news"], {"error": "RuntimeError"})
        self.assertEqual(stats["market"], {"rows": 1})

    def test_second_pass_after_repair_is_timed_separately(self):
        stats = self.full_run({"llm_parsed": 1})
        steps = [t["step"] for t in stats["timings"]]
        self.assertEqual(steps[steps.index("repair") + 1:steps.index("repair") + 3], ["prelim_again", "documents_again"])

    def test_skipped_documents_still_report_timings(self):
        with self.env(CHROMA_URL="http://chroma"):
            stats = sync.load(self.dir / "f.duckdb", self.zips)
        self.assertEqual([t["step"] for t in stats["timings"]][:3], ["fingerprint", "financials", "prelim"])
        # 문서 적재를 건너뛰는 설정이어도 선(#512)은 맨 뒤에 돈다
        self.assertEqual([t["step"] for t in stats["timings"]][-2:], ["statements", "links"])


if __name__ == "__main__":
    unittest.main()
