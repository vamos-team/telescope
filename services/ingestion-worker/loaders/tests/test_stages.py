import tempfile
import unittest
from pathlib import Path
from unittest import mock

import duckdb

from loaders import disclosures, market, news, stages, sync

CORP = "00190321"


def make_raw(root: Path) -> list[Path]:
    files = {f"dart_xbrl/{CORP}/x.zip": b"xbrl", f"dart_document/{CORP}/1_11011.zip": b"doc",
             f"dart_prelim/{CORP}/p.zip": b"prelim", "stock_price/005930/a.meta.json": b"price",
             "naver_news/005930/n.meta.json": b"news", f"ir/{CORP}/2024Q1.pdf": b"pdf",
             f"dart_disclosure/{CORP}/d.json": b"disclosure"}
    for rel, body in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
    return [root / f"dart_xbrl/{CORP}/x.zip"]


def make_base(path: Path, market_rows: int = 1) -> None:
    con = duckdb.connect(str(path))
    con.execute("CREATE SCHEMA stmt; CREATE TABLE stmt.report (a INTEGER); CREATE TABLE main.filing (a INTEGER)")
    con.execute("INSERT INTO main.filing VALUES (1), (2), (3)")
    con.execute("CREATE TABLE main.prelim_filing (a INTEGER); CREATE SCHEMA doc; CREATE TABLE doc.doc_table (a INTEGER)")
    con.execute(market.SCHEMA)
    con.execute(news.SCHEMA)
    con.execute(disclosures.SCHEMA)
    con.execute("INSERT INTO disc.filing (rcept_no, corp_code, pblntf_ty, report_nm, published_date, n_fields, parse_status) "
                "VALUES ('d1', ?, 'B', '배당결정', DATE '2026-01-02', 0, 'parsed')", [CORP])
    for i in range(market_rows):
        con.execute("INSERT INTO market.company (corp_code, raw_json, source_file, collected_at) "
                    "VALUES (?, '{}', 'f', now())", [f"c{i}"])
    con.close()


class FingerprintTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        make_raw(self.dir / "raw")
        self.raw = self.dir / "raw"

    def fps(self):
        with mock.patch.object(stages.ir_documents, "revision_of", return_value="r"):
            return stages.fingerprints(self.raw, [CORP], "m")

    def changed(self, rel: str, body: bytes) -> set[str]:
        before = self.fps()
        (self.raw / rel).write_bytes(body)
        after = self.fps()
        return {s for s in stages.STAGES if before[s] != after[s]}

    def test_same_inputs_give_same_fingerprints(self):
        self.assertEqual(self.fps(), self.fps())

    def test_price_change_touches_only_market(self):
        self.assertEqual(self.changed("stock_price/005930/a.meta.json", b"new"), {"market"})

    def test_news_change_touches_only_news(self):
        self.assertEqual(self.changed("naver_news/005930/n.meta.json", b"new"), {"news"})

    def test_xbrl_change_touches_financials_and_dependents(self):
        self.assertEqual(self.changed(f"dart_xbrl/{CORP}/x.zip", b"new"), {"financials", "prelim", "documents"})

    def test_prelim_change_touches_prelim_documents_and_disclosures(self):
        # 수시공시는 잠정실적 원문 zip을 빌려 쓰므로 함께 바뀐다(#512)
        self.assertEqual(self.changed(f"dart_prelim/{CORP}/p.zip", b"new"), {"prelim", "documents", "disclosures"})

    def test_disclosure_change_touches_only_disclosures(self):
        self.assertEqual(self.changed(f"dart_disclosure/{CORP}/d.json", b"new"), {"disclosures"})

    def test_embed_revision_change_touches_everything_but_market_and_news(self):
        before = self.fps()
        with mock.patch.object(stages.ir_documents, "revision_of", return_value="r2"):
            after = stages.fingerprints(self.raw, [CORP], "m")
        self.assertEqual({s for s in stages.STAGES if before[s] != after[s]}, {"financials", "prelim", "documents"})

    def test_rule_version_bump_touches_only_that_stage(self):
        before = self.fps()
        with mock.patch.dict(stages.RULES, {"news": "news-2"}):
            after = self.fps()
        self.assertEqual({s for s in stages.STAGES if before[s] != after[s]}, {"news"})


class DecideTest(unittest.TestCase):
    fps = {s: s + "-fp" for s in stages.STAGES}

    def test_no_previous_rebuilds_everything(self):
        self.assertTrue(all(stages.decide(self.fps, None).values()))

    def test_same_fingerprints_skip_everything(self):
        self.assertFalse(any(stages.decide(self.fps, {"stageFingerprints": dict(self.fps)}).values()))

    def test_financials_change_forces_prelim_and_documents(self):
        prev = {**self.fps, "financials": "old"}
        rebuild = stages.decide(self.fps, {"stageFingerprints": prev})
        self.assertEqual({s for s, r in rebuild.items() if r}, {"financials", "prelim", "documents"})

    def test_unclean_stored_fingerprint_never_matches(self):
        prev = {**self.fps, "documents": self.fps["documents"] + stages.UNCLEAN}
        rebuild = stages.decide(self.fps, {"stageFingerprints": prev})
        self.assertEqual({s for s, r in rebuild.items() if r}, {"documents"})

    def test_missing_stage_in_stored_map_rebuilds_it(self):
        prev = {k: v for k, v in self.fps.items() if k != "news"}
        self.assertEqual({s for s, r in stages.decide(self.fps, {"stageFingerprints": prev}).items() if r}, {"news"})

    def test_stored_keeps_previous_for_skipped_and_marks_unclean_rebuilds(self):
        prev = {"stageFingerprints": {**self.fps, "market": "old", "documents": "old"}}
        rebuild = stages.decide(self.fps, prev)
        stats = {"market": {"error": "X"}, "failedSteps": ["documents"]}
        got = stages.stored(self.fps, rebuild, stats, prev)
        self.assertEqual(got["financials"], self.fps["financials"])
        self.assertEqual(got["market"], self.fps["market"] + stages.UNCLEAN)
        self.assertEqual(got["documents"], self.fps["documents"] + stages.UNCLEAN)

    def test_documents_with_pending_work_is_not_clean(self):
        self.assertFalse(stages.clean("documents", {"failedSteps": [], "repair": {"pending": 2}}))
        self.assertFalse(stages.clean("documents", {"failedSteps": [], "documents": {"vision": {"pending": 1}}}))
        self.assertFalse(stages.clean("documents", {"failedSteps": [], "dart_documents": {"parse_pending": 1}}))
        self.assertTrue(stages.clean("documents", {"failedSteps": [], "documents": {"vision": {"failed": 3, "pending": 0}}}))


class TargetFingerprintTest(unittest.TestCase):
    def test_target_company_change_rebuilds_only_the_market_stage(self):
        """회사 이름·종목코드·검색어만 바뀌어도 시세 단계를 다시 만들어 판의 대상 회사 표가 갱신된다(#904)."""
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(stages.ir_documents, "revision_of", return_value="r"):
            base = [{"corp_code": "00159023", "short_name": "SKT", "name": "SK텔레콤", "stock_code": "017670",
                     "news_queries": ["SK텔레콤"]}]
            renamed = [{**base[0], "name": "SK텔레콤(주)"}]
            a = stages.fingerprints(Path(d), ["00159023"], "m", base)
            b = stages.fingerprints(Path(d), ["00159023"], "m", renamed)
            same = stages.fingerprints(Path(d), ["00159023"], "m", base)
        self.assertEqual(a, same)
        self.assertEqual([s for s in stages.STAGES if a[s] != b[s]], ["market"])


class SkipFlowTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.zips = make_raw(self.dir / "raw")
        self.out = self.dir / "out" / "f.duckdb"
        self.base = self.dir / "base.duckdb"
        make_base(self.base)
        self.calls = {}
        def build(out, *a, **k):
            Path(out).parent.mkdir(parents=True, exist_ok=True)
            make_base(Path(out), market_rows=0)
            return {"filings": 9}

        fake_zips = mock.Mock(side_effect=build)
        patches = {
            "load_zips": mock.patch.object(sync, "load_zips", fake_zips),
            "prelim": mock.patch.object(sync, "_prelim", return_value={}),
            "documents": mock.patch.object(sync, "_load_documents"),
            "market": mock.patch.object(sync.market, "load", return_value={}),
            "news": mock.patch.object(sync.news, "load", return_value={}),
            "disclosures": mock.patch.object(sync.disclosures, "load", return_value={}),
            "links": mock.patch.object(sync.links, "load", return_value={}),
            "tally": mock.patch.object(sync, "_tally", side_effect=lambda stats, raw_dir: stats),
            "env": mock.patch.object(sync.ir_documents, "_env", side_effect=lambda k: "m" if k.endswith("MODEL") or k == sync.ir_documents.MODEL_ENV else ""),
            "rev": mock.patch.object(stages.ir_documents, "revision_of", return_value="r"),
        }
        for name, p in patches.items():
            self.calls[name] = p.start()
            self.addCleanup(p.stop)
        self.fetches = 0

    def previous(self, **override):
        with mock.patch.object(stages.ir_documents, "revision_of", return_value="r"):
            # 적재기와 같은 대상 회사 목록(요청 목록 없음 → 수집 설정)으로 지문을 만든다(#904)
            fps = stages.fingerprints(self.dir / "raw", [CORP], "m", market.targets(None, [CORP]))

        def fetch():
            self.fetches += 1
            return self.base

        return {"dataVersionId": 7, "stageFingerprints": {**fps, **override}, "fetchDuckdb": fetch}

    def run_load(self, previous):
        return sync.load(self.out, self.zips, [CORP], previous=previous)

    def test_nothing_changed_is_unchanged_and_downloads_nothing(self):
        prev = self.previous()
        stats = self.run_load(prev)
        self.assertTrue(stats["unchanged"])
        self.assertEqual(self.fetches, 0)
        self.assertFalse(self.out.exists())
        for name in ("load_zips", "prelim", "documents", "market", "news", "disclosures", "links"):
            self.calls[name].assert_not_called()
        self.assertEqual(stats["stageFingerprints"], prev["stageFingerprints"])
        self.assertEqual(set(stats["stages"].values()), {"skipped"})

    def test_request_companies_reach_the_market_stage(self):
        """적재 요청의 회사 목록(#902)이 시세 단계의 대상 회사 표로 간다(#904)."""
        companies = [{"corp_code": CORP, "short_name": "KT", "name": "KT", "stock_code": "030200", "news_queries": ["KT"]}]
        sync.load(self.out, self.zips, [CORP], companies=companies)
        self.assertEqual(self.calls["market"].call_args.kwargs["target_companies"], companies)

    def test_no_previous_builds_everything_and_returns_fingerprints(self):
        stats = self.run_load(None)
        self.assertNotIn("unchanged", stats)
        self.assertEqual(set(stats["stages"].values()), {"rebuilt"})
        self.assertEqual(set(stats["stageFingerprints"]), set(stages.STAGES))
        self.calls["load_zips"].assert_called_once()
        self.calls["documents"].assert_called_once()

    def test_only_market_changed_copies_base_and_rebuilds_market(self):
        stats = self.run_load(self.previous(market="old"))
        self.assertEqual(self.fetches, 1)
        self.calls["load_zips"].assert_not_called()
        self.calls["prelim"].assert_not_called()
        self.calls["documents"].assert_not_called()
        self.calls["news"].assert_not_called()
        self.calls["market"].assert_called_once()
        self.calls["disclosures"].assert_not_called()
        self.calls["links"].assert_called_once()
        self.assertEqual(stats["stages"], {"financials": "skipped", "prelim": "skipped", "market": "rebuilt",
                                           "news": "skipped", "disclosures": "skipped", "documents": "skipped"})
        self.assertEqual((stats["filings"], stats["documentList"], stats["embed"]), (3, None, None))
        con = duckdb.connect(str(self.out), read_only=True)
        self.assertEqual(con.execute("SELECT count(*) FROM market.company").fetchone()[0], 1)
        con.close()

    def test_base_file_is_never_modified(self):
        before = self.base.read_bytes()
        self.run_load(self.previous(market="old"))
        self.assertEqual(self.base.read_bytes(), before)

    def test_financials_changed_carries_market_and_news_from_base(self):
        stats = self.run_load(self.previous(financials="old"))
        self.calls["load_zips"].assert_called_once()
        self.calls["prelim"].assert_called_once()
        self.calls["documents"].assert_called_once()
        self.calls["market"].assert_not_called()
        self.calls["news"].assert_not_called()
        self.calls["disclosures"].assert_not_called()
        self.assertEqual(stats["stages"]["market"], "skipped")
        self.assertEqual(stats["stages"]["disclosures"], "skipped")
        con = duckdb.connect(str(self.out), read_only=True)
        self.assertEqual(con.execute("SELECT count(*) FROM market.company").fetchone()[0], 1)
        self.assertEqual(con.execute("SELECT count(*) FROM disc.filing").fetchone()[0], 1)  # 지난 판에서 옮김(#512)
        con.close()

    def test_base_without_needed_tables_falls_back_to_rebuild(self):
        duckdb.connect(str(self.base)).close()
        self.base.unlink()
        con = duckdb.connect(str(self.base))
        con.execute("CREATE TABLE other (a INTEGER)")
        con.close()
        stats = self.run_load(self.previous(market="old"))
        self.assertEqual(set(stats["stages"].values()), {"rebuilt"})
        self.calls["load_zips"].assert_called_once()

    def test_unreadable_base_rebuilds_everything(self):
        prev = self.previous(market="old")
        prev["fetchDuckdb"] = mock.Mock(side_effect=OSError)
        stats = self.run_load(prev)
        self.assertEqual(set(stats["stages"].values()), {"rebuilt"})
        self.calls["load_zips"].assert_called_once()
        self.calls["documents"].assert_called_once()

    def test_skipped_stages_are_listed_in_timings(self):
        stats = self.run_load(self.previous(market="old"))
        skipped = {t["step"]: t for t in stats["timings"] if t.get("skipped")}
        self.assertEqual(set(skipped), {"financials", "prelim", "news", "disclosures", "documents"})
        self.assertTrue(all(t["ok"] and t["seconds"] == 0 for t in skipped.values()))
        self.assertFalse(any(t.get("skipped") for t in stats["timings"] if t["step"] == "market"))

    def test_unchanged_run_lists_every_stage_as_skipped(self):
        stats = self.run_load(self.previous())
        self.assertEqual({t["step"] for t in stats["timings"] if t.get("skipped")}, set(stages.STAGES))

    def test_failed_carry_rebuilds_that_stage(self):
        with mock.patch.object(stages, "carry", side_effect=RuntimeError):
            stats = self.run_load(self.previous(financials="old"))
        self.calls["market"].assert_called_once()
        self.calls["news"].assert_called_once()
        self.calls["disclosures"].assert_called_once()
        self.assertEqual(set(stats["stages"].values()), {"rebuilt"})

    def test_failed_stage_is_stored_unclean(self):
        self.calls["news"].side_effect = RuntimeError
        stats = self.run_load(self.previous(news="old"))
        self.assertTrue(stats["stageFingerprints"]["news"].endswith(stages.UNCLEAN))
        self.assertEqual(stats["news"], {"error": "RuntimeError"})


    # ---- 수시공시·선(#512) ----

    def test_only_disclosures_changed_rebuilds_disclosures_then_links(self):
        stats = self.run_load(self.previous(disclosures="old"))
        self.calls["load_zips"].assert_not_called()
        self.calls["market"].assert_not_called()
        self.calls["disclosures"].assert_called_once()
        self.calls["links"].assert_called_once()
        self.assertEqual(stats["stages"]["disclosures"], "rebuilt")
        steps = [t["step"] for t in stats["timings"] if not t.get("skipped")]
        self.assertEqual(steps[-1], "links")  # 선은 앞 단계 결과를 모두 읽으므로 맨 뒤
        self.assertLess(steps.index("disclosures"), steps.index("links"))

    def test_links_run_after_news_disclosures_and_documents_when_everything_rebuilds(self):
        order = []
        for name in ("news", "disclosures", "links"):
            self.calls[name].side_effect = lambda *a, n=name, **k: order.append(n) or {}
        self.calls["documents"].side_effect = lambda *a, **k: order.append("documents")
        self.run_load(None)
        self.assertEqual(order, ["news", "disclosures", "documents", "links"])

    def test_failed_disclosures_is_stored_unclean_and_keeps_the_run(self):
        self.calls["disclosures"].side_effect = RuntimeError
        stats = self.run_load(self.previous(disclosures="old"))
        self.assertEqual(stats["disclosures"], {"error": "RuntimeError"})
        self.assertTrue(stats["stageFingerprints"]["disclosures"].endswith(stages.UNCLEAN))
        self.calls["links"].assert_called_once()  # 수시공시가 없어도 다른 종류의 선은 만든다

    def test_failed_links_is_an_error_but_not_a_stage(self):
        self.calls["links"].side_effect = RuntimeError
        stats = self.run_load(self.previous(market="old"))
        self.assertEqual(stats["links"], {"error": "RuntimeError"})
        self.assertNotIn("links", stats["stages"])
        self.assertNotIn("links", stats["stageFingerprints"])
        self.assertFalse(next(t for t in stats["timings"] if t["step"] == "links")["ok"])

    def test_base_without_disclosure_tables_rebuilds_only_disclosures(self):
        con = duckdb.connect(str(self.base))
        con.execute("DROP TABLE disc.field; DROP TABLE disc.filing")
        con.close()
        stats = self.run_load(self.previous(market="old"))
        self.assertEqual(stats["stages"]["disclosures"], "rebuilt")
        self.assertEqual(stats["stages"]["financials"], "skipped")
        self.calls["disclosures"].assert_called_once()

if __name__ == "__main__":
    unittest.main()
