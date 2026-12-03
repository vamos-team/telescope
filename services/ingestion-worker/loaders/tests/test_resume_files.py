import json
import tempfile
import unittest
from pathlib import Path

from loaders import repair


class ResumeFilesTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def test_write_json_leaves_no_part_file(self):
        path = self.dir / "ir" / "c" / "2022Q4.json"
        repair.write_json(path, {"a": 1})
        self.assertEqual(repair.read_json(path), {"a": 1})
        self.assertEqual([p.name for p in path.parent.iterdir()], ["2022Q4.json"])

    def test_truncated_or_missing_json_reads_as_none(self):
        path = self.dir / "dart" / "c" / "x.json"
        path.parent.mkdir(parents=True)
        path.write_text('{"source": {"parse_status": "raw_', encoding="utf-8")
        self.assertIsNone(repair.read_json(path))
        self.assertIsNone(repair.read_json(self.dir / "none.json"))
        path.write_bytes(json.dumps({"t": "한글본문"}, ensure_ascii=False).encode()[:9])   # 한글 글자 중간에서 잘림
        self.assertIsNone(repair.read_json(path))

    def test_repair_loops_skip_truncated_doc(self):
        bad = self.dir / "dart" / "c" / "bad.json"
        bad.parent.mkdir(parents=True)
        bad.write_text('{"source": {', encoding="utf-8")
        good = self.dir / "dart" / "c" / "good.json"
        repair.write_json(good, {"document_key": "dart:1", "source": {"parse_status": "raw_only", "parse_note": "x"},
                                 "blocks": [{"text": "본문"}]})

        class Llm:
            def ask(self, *a, **k):
                return {"note": "주석"}

        self.assertEqual(repair._note_documents(self.dir, Llm(), lambda *_: None), 1)
        self.assertIn("[LLM 주석] 주석", json.loads(good.read_text(encoding="utf-8"))["source"]["parse_note"])
        self.assertEqual(repair._decide_documents(self.dir, self.dir, Llm(), lambda *_: None), 0)


if __name__ == "__main__":
    unittest.main()
