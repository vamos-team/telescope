import { beforeEach, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";

const http = vi.hoisted(() => ({
  listAnalyses: vi.fn(),
  getAnalysis: vi.fn(),
  getShares: vi.fn(),
}));

vi.mock("../../sync/config", async (orig) => ({
  ...(await orig<typeof import("../../sync/config")>()),
  SYNC_MODE: "server",
  ANALYSIS_SYNC_MODE: "server",
}));
vi.mock("../../sync/http", async (orig) => ({ ...(await orig<typeof import("../../sync/http")>()), ...http }));

import { useCanvas } from "../canvas";

const review = { overall: { verdict: "충분", text: "" }, memos: [], claims: [], findings: [], insights: [], note: "" };
const summary = (id: number, status: string, requestedBy: number) =>
  ({ id, jobId: id + 100, status, asOfDate: "2026-03-31", userInput: null, requestedBy, canvasLastSeq: 3, createdAt: "2026-12-01T10:00:00" });

beforeEach(() => {
  // 숨긴 분석 목록은 localStorage에 적는다. 테스트 환경에는 없어 메모리로 대신한다
  const mem = new Map<string, string>();
  vi.stubGlobal("localStorage", { getItem: (k: string) => mem.get(k) ?? null, setItem: (k: string, v: string) => void mem.set(k, v),
    removeItem: (k: string) => void mem.delete(k), clear: () => mem.clear() });
  sessionStorage.clear();
  setActivePinia(createPinia());
  Object.values(http).forEach((f) => f.mockReset());
});

it("서버 분석 목록을 읽어 다른 사람이 만든 분석도 만든 사람과 함께 세션으로 보인다", async () => {
  const cv = useCanvas();
  Object.assign(cv, { canvasId: "13", openedCanvasId: "13", user: { id: 7, employeeNo: "1001", name: "이재무", dept: "", job: "" } });
  http.listAnalyses.mockResolvedValue([summary(2, "SUCCEEDED", 9), summary(1, "SUCCEEDED", 7), summary(3, "RUNNING", 7), summary(4, "FAILED", 9)]);
  http.getAnalysis.mockImplementation(async (id: number) => ({ ...summary(id, "SUCCEEDED", id === 2 ? 9 : 7), canvasId: 13,
    errorMessage: null, warnings: [], skippedCards: [], droppedCiteCount: 0, review, questions: id === 1 ? [] : null }));
  http.getShares.mockResolvedValue({ ownerId: 7, owner: { id: 7, name: "이재무", dept: "" }, members: [{ userId: 9, role: "view", name: "박망" }] });

  await cv.loadServerAnalyses();

  expect(http.listAnalyses).toHaveBeenCalledWith("13", undefined);
  expect(http.getAnalysis.mock.calls.map(([id]) => id)).toEqual([2, 1]);  // 검토가 끝난 분석만 단건 조회
  expect(cv.analyses.map((s) => [s.id, s.by, s.questions])).toEqual([["a2", "박망", null], ["a1", "이재무", []]]);
  expect(cv.analysesPending).toBe(1);
  expect(cv.analysesError).toBe("");
});

it("내 목록에서 숨긴 분석은 빼고, 목록을 읽지 못하면 안내를 남긴다", async () => {
  const cv = useCanvas();
  Object.assign(cv, { canvasId: "13", openedCanvasId: "13", user: { id: 7, employeeNo: "1001", name: "이재무", dept: "", job: "" } });
  http.listAnalyses.mockResolvedValue([summary(1, "SUCCEEDED", 7)]);
  http.getAnalysis.mockResolvedValue({ ...summary(1, "SUCCEEDED", 7), canvasId: 13, errorMessage: null, warnings: [],
    skippedCards: [], droppedCiteCount: 0, review, questions: null });
  cv.hideAnalysis("a1");

  await cv.loadServerAnalyses();
  expect(cv.analyses).toEqual([]);

  http.listAnalyses.mockRejectedValue(new Error("down"));
  await cv.loadServerAnalyses();
  expect(cv.analysesError).toContain("불러오지 못했습니다");
});

it("캔버스를 다 열기 전에는 목록을 읽지 않는다(브라우저 저장분으로 덮어쓰이거나 이전 캔버스로 잘못 보이지 않게)", async () => {
  const cv = useCanvas();
  Object.assign(cv, { canvasId: "13", openedCanvasId: "", user: { id: 7, employeeNo: "1001", name: "이재무", dept: "", job: "" } });

  await cv.loadServerAnalyses();

  expect(http.listAnalyses).not.toHaveBeenCalled();
});

it("목록을 읽는 동안 새로 만든 분석은 남긴다", async () => {
  const cv = useCanvas();
  Object.assign(cv, { canvasId: "13", openedCanvasId: "13", user: { id: 7, employeeNo: "1001", name: "이재무", dept: "", job: "" } });
  let release!: (v: unknown) => void;
  http.listAnalyses.mockReturnValue(new Promise((ok) => { release = ok; }));

  const loading = cv.loadServerAnalyses();
  cv.pushAnalysis({ id: "a9", serverId: "9", at: "", sig: "", cards: 0, quarter: "", review: review as never, questions: null, assume: [], eval: null });
  release([]);
  await loading;

  expect(cv.analyses.map((s) => s.id)).toEqual(["a9"]);
});
