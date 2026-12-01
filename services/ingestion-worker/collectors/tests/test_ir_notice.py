"""IR 개최 공시 수집기: 개최일·분기 읽기, 저장, 정정공시 (가짜 API, 네트워크 없음)."""
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from collectors import ir_notice


def notice_zip(body: str, encoding: str = "utf-8") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("20261028800443.xml", f"<HTML><BODY>{body}</BODY></HTML>".encode(encoding))
    return buf.getvalue()


EARNINGS = ("<TABLE><TR><TD>1. 일시 및 장소</TD><TD>일시</TD><TD>2026-11-04</TD><TD>16:00</TD></TR>"
            "<TR><TD>3. 개최목적</TD><TD>2026년 3분기 경영실적 발표</TD></TR></TABLE>")


class ReadFieldsTest(unittest.TestCase):
    def fields(self, body, encoding="utf-8"):
        return ir_notice.read_fields(ir_notice.notice_text(notice_zip(body, encoding)))

    def test_quarter(self):
        self.assertEqual(self.fields(EARNINGS), {"event_date": "2026-11-04", "purpose": "2026년 3분기 경영실적 발표",
                                                 "fiscal_period": "2026Q3"})

    def test_annual_is_q4(self):
        body = EARNINGS.replace("2026년 3분기 경영실적", "2025년 연간 및 4분기 경영실적")
        self.assertEqual(self.fields(body)["fiscal_period"], "2025Q4")

    def test_old_notice_in_euc_kr(self):
        body = EARNINGS.replace("2026년 3분기 경영실적 발표", "2021년 2분기 추정 결산실적 발표")
        self.assertEqual(self.fields(body, "cp949")["fiscal_period"], "2021Q2")

    def test_not_earnings(self):
        body = EARNINGS.replace("2026년 3분기 경영실적 발표", "2022년 비전 및 경영전략 공유")
        self.assertIsNone(self.fields(body)["fiscal_period"])


class CollectTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        rows = [{"rcept_no": "20261028800443", "rcept_dt": "20261028", "report_nm": "기업설명회(IR)개최(안내공시)   "},
                {"rcept_no": "20261028800999", "rcept_dt": "20261028", "report_nm": "임원ㆍ주요주주특정증권등소유상황보고서"}]
        self.listing = json.dumps({"status": "000", "total_page": 1, "list": rows}).encode()
        self.calls = []
        for p in [mock.patch.object(ir_notice, "_api_key", return_value="test-key"),
                  mock.patch.object(ir_notice, "_get", side_effect=self.fake_get)]:
            p.start()
            self.addCleanup(p.stop)

    def fake_get(self, endpoint, params, key):
        self.calls.append(endpoint)
        return self.listing if endpoint == "list.json" else notice_zip(EARNINGS)

    def test_saves_only_ir_notices(self):
        stats = ir_notice.collect("00231363", "20261001", "20261130", self.dir)
        self.assertEqual(stats, {"saved": 1, "exists": 0})
        out = self.dir / "dart_ir_notice" / "00231363"
        meta = json.loads((out / "20261028800443.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["report_nm"], "기업설명회(IR)개최(안내공시)")
        self.assertEqual((meta["rcept_date"], meta["event_date"], meta["fiscal_period"]),
                         ("2026-10-28", "2026-11-04", "2026Q3"))
        self.assertTrue((out / "20261028800443.zip").exists())

    def test_skips_existing(self):
        ir_notice.collect("00231363", "20261001", "20261130", self.dir)
        self.calls.clear()
        self.assertEqual(ir_notice.collect("00231363", "20261001", "20261130", self.dir), {"saved": 0, "exists": 1})
        self.assertEqual(self.calls, ["list.json"])

    def test_load_dates_uses_latest_correction(self):
        out = self.dir / "dart_ir_notice" / "00190321"
        out.mkdir(parents=True)
        for rcept_no, day in [("20220504800543", "2022-05-11"), ("20220509800236", "2022-05-12")]:
            meta = {"rcept_no": rcept_no, "event_date": day, "fiscal_period": "2022Q1"}
            (out / f"{rcept_no}.json").write_text(json.dumps(meta), encoding="utf-8")
        self.assertEqual(ir_notice.load_dates("00190321", self.dir),
                         {"2022Q1": {"event_date": "2022-05-12", "rcept_no": "20220509800236"}})


if __name__ == "__main__":
    unittest.main()
