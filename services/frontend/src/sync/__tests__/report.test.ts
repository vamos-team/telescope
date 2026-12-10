// #832 보고서 생성 요청과 결과 읽기(api-spec 7.12, ai-contract 2.21)
import { afterEach, expect, it, vi } from "vitest";
import { listReports, reportErrorMessage, startReport } from "../http";
import { SyncError } from "../outbox";
import { listReportSessions, requestReports, resumeReport, toReportSession } from "../report";
import type { ServerReportResponse } from "../http";
import type { BundlePreview } from "../../components/reportBundle";

vi.mock("../config", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../config")>()),
  SYNC_MODE: "server",
  REPORT_SYNC_MODE: "server",
  API_BASE: "",
  accessToken: () => "test-token",
  setAccessToken: vi.fn(),
}));

const ok = (value: unknown, status = 200) => Response.json({ data: value }, { status });
const fail = (status: number, code: string, message: string) => Response.json({ error: { code, message } }, { status });

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const bundle = (key: string, name: string, cardIds: string[]): BundlePreview =>
  ({ key, name, cardIds, memoIds: [cardIds[0]!], counts: { memo: 1, table: 1 }, hasEvidence: true });

const result = (title: string) => ({
  schemaVersion: 1,
  report: {
    title, lead: "요약 [[b2]]", bundle: { name: "SKT 영업이익", cardIds: ["m1", "t1"], memoCardIds: ["m1"] },
    quarter: "2026년 1분기", asOfDate: "2026-03-31",
    sections: [{ heading: "흐름", blocks: [{ id: "b1", type: "text", text: "글 [[b2]]" },
      { id: "b2", type: "table", evidenceNo: 1, cardId: "t1", rows: [5], cols: [0],
        filled: { tableId: "T", unit: "억원", header: ["2025Q4"], rows: [{ r: 5, label: "영업이익", values: [10000] }], rceptDate: "2026-03-18" } }] }],
    notes: ["확인하지 못한 것"],
    opinions: [{ company: "SKT", status: "OK", opinion: { label: "BUY", probs: { BUY: 0.8, HOLD: 0.15, SELL: 0.05 } },
      targetDirection: { label: "SIDEWAYS", probs: {} }, agenda: ["감가상각비"], model: { name: "m", revision: "r" }, message: null },
    { company: "KT", status: "FAILED", opinion: null, targetDirection: null, agenda: [], model: null, message: "참고 의견을 받지 못했습니다." }],
    opinionsSkippedReason: null,
    aiCards: [{ cardId: "s1", kind: "summary", runId: "30", text: "요약 카드 글" }],
    appendix: [{ cardId: "d1", kind: "doc", label: "IR", content: { title: "IR" } }],
    basis: [{ cardId: "m1", kind: "memo", label: "SKT 영업이익", usedInBody: false }],
  },
  meta: { warnings: ["경고"], resubmits: 0, toolCalls: 3, forced: false },
});

const response = (runs: Partial<ServerReportResponse["runs"][number]>[]): ServerReportResponse => ({
  reportId: 9, canvasId: 5, asOfDate: "2026-03-31", canvasLastSeq: 3, createdAt: "2026-12-10T10:00:00", requestedBy: 1, createdSource: "WEB",
  runs: runs.map((r, i) => ({ runId: 100 + i, jobId: 200 + i, status: "SUCCEEDED", errorMessage: null, bundleIndex: i,
    bundleName: `묶음 ${i}`, bundleCardIds: ["m1", "t1"], result: null, ...r })),
});

it("calls start and list with the 7.12 shapes", async () => {
  const fetch = vi.fn(async (url: string) =>
    url.endsWith("/reports") ? ok({ reportId: 9, runs: [{ runId: 100, jobId: 200, bundleIndex: 0 }] }, 202)
      : ok([{ reportId: 9, createdAt: "2026-12-10T10:00:00", requestedBy: 1, createdSource: "WEB", runs: [{ runId: 100, status: "RUNNING", bundleName: "a", title: null }] }]));
  vi.stubGlobal("fetch", fetch);

  await expect(startReport("5", [{ cardIds: ["m1", "t1"] }])).resolves.toEqual({ reportId: 9, runs: [{ runId: 100, jobId: 200, bundleIndex: 0 }] });
  await expect(listReports("5")).resolves.toHaveLength(1);
  expect(fetch.mock.calls.map(([url, init]) => [url, (init as RequestInit).method])).toEqual([
    ["/api/v1/reports", "POST"], ["/api/v1/reports?canvasId=5", "GET"]]);
  expect(JSON.parse(String((fetch.mock.calls[0]![1] as RequestInit).body))).toEqual({ canvasId: 5, bundles: [{ cardIds: ["m1", "t1"] }] });
});

it("maps server response to session in bundle order", () => {
  const s = toReportSession(response([{ bundleIndex: 1, bundleName: "둘", result: result("B") }, { bundleIndex: 0, bundleName: "하나", result: result("A") }]));

  expect(s.reportId).toBe("9");
  expect(s.runs.map((r) => r.bundleName)).toEqual(["하나", "둘"]);
  const doc = s.runs[0]!.doc!;
  expect(doc.title).toBe("A");
  expect(doc.sections[0]!.blocks[1]!.filled).toMatchObject({ unit: "억원" });
  expect(doc.aiCards).toEqual([{ cardId: "s1", kind: "summary", text: "요약 카드 글" }]);
  expect(doc.warnings).toEqual(["경고"]);
});

it("opinion labels outside BUY/HOLD/SELL become null", () => {
  const [ok1, failed] = toReportSession(response([{ result: result("A") }])).runs[0]!.doc!.opinions;
  expect(ok1).toMatchObject({ company: "SKT", status: "OK", opinion: { label: "BUY" }, targetDirection: null, agenda: ["감가상각비"] });
  expect(failed).toMatchObject({ company: "KT", status: "FAILED", opinion: null, message: "참고 의견을 받지 못했습니다." });
});

it("old_result_without_new_opinion_fields_gets_empty_values", () => {
  const [ok1, failed] = toReportSession(response([{ result: result("A") }])).runs[0]!.doc!.opinions;
  expect(ok1).toMatchObject({ currentPrice: null, evidenceTypes: [], missingInputs: [], model: "m" });
  expect(failed).toMatchObject({ currentPrice: null, evidenceTypes: [], missingInputs: [], model: null });
});

it("new_opinion_fields_are_read", () => {
  const r = result("A") as { report: { opinions: Record<string, unknown>[] } };
  Object.assign(r.report.opinions[0]!, { currentPrice: { value: 53500, unit: "원", date: "2025-12-30" },
    evidenceTypes: [{ type: "RETURN", name: "주주환원", prob: 0.4 }, { name: "" }, { type: "X" }], missingInputs: ["직전 리포트", ""] });
  const [ok1] = toReportSession(response([{ result: r }])).runs[0]!.doc!.opinions;
  expect(ok1).toMatchObject({ currentPrice: { value: 53500, unit: "원", date: "2025-12-30" }, evidenceTypes: ["주주환원"], missingInputs: ["직전 리포트"] });
});

it("one_failed_run_keeps_other_tabs", () => {
  const s = toReportSession(response([{ result: result("A") }, { status: "FAILED", errorMessage: "보고서를 만들지 못했습니다. 잠시 뒤 다시 시도하세요." }]));
  expect(s.runs[0]!.doc?.title).toBe("A");
  expect(s.runs[1]).toMatchObject({ status: "FAILED", doc: null, errorMessage: "보고서를 만들지 못했습니다. 잠시 뒤 다시 시도하세요." });
});

it("stale_bundle_error_is_shown_and_preview_recomputed", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => fail(400, "C001", "캔버스가 바뀌었습니다. 새로 고친 뒤 다시 골라 주세요.")));

  const err = await requestReports("5", [bundle("k", "a", ["m1", "t1"])]).catch((e: unknown) => e);
  expect(err).toBeInstanceOf(SyncError);
  expect(reportErrorMessage(err)).toBe("캔버스가 바뀌었습니다. 새로 고친 뒤 다시 골라 주세요.");
  expect(reportErrorMessage(new SyncError(403, "K002", null, "x"))).toBe("보고서는 편집 권한이 있어야 만들 수 있습니다.");
});

it("request waits each job and re-reads the report when one ends", async () => {
  const jobs: Record<string, string[]> = { "201": ["RUNNING", "SUCCEEDED"] };
  let reads = 0;
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    if (url.endsWith("/reports")) return ok({ reportId: 9, runs: [{ runId: 100, jobId: 200, bundleIndex: 0 }, { runId: 101, jobId: 201, bundleIndex: 1 }] }, 202);
    const job = url.match(/\/jobs\/(\d+)$/)?.[1];
    if (job) return ok({ id: Number(job), jobType: "REPORT", status: jobs[job]!.shift(), startedAt: null, finishedAt: null, errorMessage: null });
    reads += 1;
    return ok(response([{ result: result("A") }, reads < 2 ? { status: "RUNNING" } : { result: result("B") }]));
  }));
  vi.useFakeTimers();
  const updates: string[][] = [];

  const done = requestReports("5", [bundle("k1", "하나", ["m1", "t1"]), bundle("k2", "둘", ["m2", "d1"])],
    { onUpdate: (s) => updates.push(s.runs.map((r) => r.status)) });
  await vi.runAllTimersAsync();
  const s = await done;

  expect(updates[0]).toEqual(["QUEUED", "QUEUED"]);
  expect(s.runs.map((r) => r.doc?.title)).toEqual(["A", "B"]);
  expect(reads).toBe(2);  // 처음 읽기 + 끝나지 않은 실행(작업 201)이 끝난 뒤 한 번
});

it("resumes_polling_for_unfinished_report", async () => {
  const seen: string[] = [];
  let finished = false;
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    seen.push(url);
    if (url.endsWith("/jobs/201")) { finished = true; return ok({ id: 201, jobType: "REPORT", status: "SUCCEEDED", startedAt: null, finishedAt: null, errorMessage: null }); }
    return ok(response([{ result: result("A") }, finished ? { result: result("B") } : { status: "RUNNING" }]));
  }));

  const s = await resumeReport("9");
  expect(seen).toContain("/api/v1/jobs/201");
  expect(seen).not.toContain("/api/v1/jobs/200");
  expect(s.runs[1]!.doc?.title).toBe("B");
});

it("late_older_read_does_not_hide_a_finished_tab", async () => {
  // 두 작업이 거의 함께 끝난다. 먼저 보낸 다시 읽기(아직 둘째가 RUNNING인 상태)가 나중에 도착해도 마지막 화면은 둘 다 끝난 상태다
  let reads = 0;
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    const job = url.match(/\/jobs\/(\d+)$/)?.[1];
    if (job) return ok({ id: Number(job), jobType: "REPORT", status: "SUCCEEDED", startedAt: null, finishedAt: null, errorMessage: null });
    reads += 1;
    if (reads === 1) return ok(response([{ status: "RUNNING" }, { status: "RUNNING" }]));
    if (reads === 2) {  // 작업 200이 끝난 뒤 읽기: 늦게 도착한다
      await new Promise((r) => setTimeout(r, 50));
      return ok(response([{ result: result("A") }, { status: "RUNNING" }]));
    }
    return ok(response([{ result: result("A") }, { result: result("B") }]));
  }));
  const seen: string[][] = [];

  const s = await resumeReport("9", { onUpdate: (x) => seen.push(x.runs.map((r) => r.status)) });

  expect(s.runs.map((r) => r.status)).toEqual(["SUCCEEDED", "SUCCEEDED"]);
  expect(seen[seen.length - 1]).toEqual(["SUCCEEDED", "SUCCEEDED"]);
});

it("list maps summaries", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => ok([{ reportId: 9, createdAt: "t", requestedBy: 1, createdSource: "WEB",
    runs: [{ runId: 100, status: "RUNNING", bundleName: "a", title: null }] }])));
  await expect(listReportSessions("5")).resolves.toEqual([{ reportId: "9", createdAt: "t",
    runs: [{ runId: "100", status: "RUNNING", bundleName: "a", title: null }] }]);
});

it("local mode returns a fixed example per bundle", async () => {
  const s = await requestReports("local-1", [bundle("k1", "하나", ["m1", "t1"]), bundle("k2", "둘", ["m2", "d1"])], { mode: "local", delayMs: 0 });

  expect(s.runs.map((r) => [r.bundleName, r.status])).toEqual([["하나", "SUCCEEDED"], ["둘", "SUCCEEDED"]]);
  const types = s.runs[0]!.doc!.sections.flatMap((sec) => sec.blocks.map((b) => b.type));
  expect(types).toEqual(expect.arrayContaining(["text", "table", "quote", "calc"]));
  expect(s.runs[0]!.doc!.opinions[0]).toMatchObject({ status: "OK" });
  await expect(listReportSessions("local-1", "local")).resolves.toHaveLength(1);
});
