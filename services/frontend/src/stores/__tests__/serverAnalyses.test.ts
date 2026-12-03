import { beforeEach, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";

const http = vi.hoisted(() => ({
  listAnalyses: vi.fn(),
  getAnalysis: vi.fn(),
  getShares: vi.fn(),
  openCanvas: vi.fn(),
  getActivities: vi.fn(),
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

  expect(http.listAnalyses).toHaveBeenCalledWith("13", expect.any(AbortSignal));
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

it("캔버스를 닫거나 바꾸면 검토 중 수 · 오류 · 읽기 상태를 지워 다음 캔버스에 남지 않는다", () => {
  const cv = useCanvas();
  Object.assign(cv, { canvasId: "13", openedCanvasId: "13", analysesPending: 2, analysesError: "분석 목록을 불러오지 못했습니다.", analysesLoading: true, analyzing: true });

  cv.closeServer();

  expect([cv.analysesPending, cv.analysesError, cv.analysesLoading, cv.openedCanvasId, cv.analyzing]).toEqual([0, "", false, "", false]);
});

it("단건 조회에 실패한 분석은 보던 세션을 지우지 않고 일부 실패를 알린다", async () => {
  const cv = useCanvas();
  Object.assign(cv, { canvasId: "13", openedCanvasId: "13", user: { id: 7, employeeNo: "1001", name: "이재무", dept: "", job: "" } });
  const detail = (id: number) => ({ ...summary(id, "SUCCEEDED", 7), canvasId: 13, errorMessage: null, warnings: [], skippedCards: [],
    droppedCiteCount: 0, review, questions: null });
  http.listAnalyses.mockResolvedValue([summary(2, "SUCCEEDED", 7), summary(1, "SUCCEEDED", 7)]);
  http.getAnalysis.mockImplementation(async (id: number) => detail(id));
  await cv.loadServerAnalyses();
  expect(cv.analyses.map((s) => s.id)).toEqual(["a2", "a1"]);

  // 다시 읽을 때 1번 단건 조회만 실패 → 1번 세션은 그대로, 2번은 새로 읽은 값, 안내는 1건 실패
  http.getAnalysis.mockImplementation(async (id: number) => { if (id === 1) throw new Error("500"); return detail(id); });
  await cv.loadServerAnalyses();

  expect(cv.analyses.map((s) => s.id)).toEqual(["a2", "a1"]);
  expect(cv.analysesError).toBe("분석 1건을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.");
  expect(cv.analysesLoading).toBe(false);
});

it("캔버스를 다시 연 뒤 끝난 이전 목록 요청의 실패는 지금 화면에 적지 않는다", async () => {
  const cv = useCanvas();
  Object.assign(cv, { canvasId: "13", openedCanvasId: "13", user: { id: 7, employeeNo: "1001", name: "이재무", dept: "", job: "" } });
  let fail!: (e: unknown) => void;
  http.listAnalyses.mockReturnValue(new Promise((_, no) => { fail = no; }));

  const loading = cv.loadServerAnalyses();
  expect(cv.analysesLoading).toBe(true);
  cv.closeServer();                               // 같은 캔버스를 닫고
  Object.assign(cv, { openedCanvasId: "13" });    // 다시 엶(캔버스 번호는 같고 열기 회차만 다름)
  fail(new Error("down"));
  await loading;

  expect(cv.analysesError).toBe("");
  expect(cv.analysesLoading).toBe(false);
});

it("같은 캔버스를 다시 읽을 때(재접속) 보던 다른 사람 분석을 지우지 않아, 단건 조회가 실패해도 남는다", async () => {
  const cv = useCanvas();
  Object.assign(cv, { canvasId: "13", openedCanvasId: "13", user: { id: 7, employeeNo: "1001", name: "이재무", dept: "", job: "" } });
  const detail = { ...summary(5, "SUCCEEDED", 9), canvasId: 13, errorMessage: null, warnings: [], skippedCards: [], droppedCiteCount: 0, review, questions: null };
  http.listAnalyses.mockResolvedValue([summary(5, "SUCCEEDED", 9)]);
  http.getAnalysis.mockResolvedValue(detail);
  http.getShares.mockResolvedValue({ ownerId: 7, owner: { id: 7, name: "이재무", dept: "" }, members: [{ userId: 9, role: "edit", name: "박망" }] });
  await cv.loadServerAnalyses();
  expect(cv.analyses.map((s) => [s.id, s.by])).toEqual([["a5", "박망"]]);  // 다른 사람 분석: 브라우저 저장분에는 없다

  // 재접속으로 같은 캔버스를 다시 읽음. 이번에는 단건 조회가 실패
  http.openCanvas.mockResolvedValue({ meta: { id: 13, name: "페이지", myRole: "edit", quarter: "2026년 1분기", updatedAt: "2026-12-03T09:00:00",
    owner: { id: 7, name: "이재무", dept: "" }, updatedBy: { id: 7, name: "이재무", dept: "" }, cardCount: 0 },
    cards: [], links: [], lastSeq: 3, warnings: [] });
  http.getActivities.mockResolvedValue([]);
  http.getAnalysis.mockRejectedValue(new Error("500"));
  await cv.reloadFromServer();
  await vi.waitFor(() => expect(cv.analysesLoading).toBe(false));

  expect(cv.analyses.map((s) => s.id)).toEqual(["a5"]);
  expect(cv.analysesError).toBe("분석 1건을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.");
});

it("다시 읽으면 앞서 읽던 요청을 취소하고, 캔버스를 닫으면 진행 중인 요청도 취소한다", async () => {
  const cv = useCanvas();
  Object.assign(cv, { canvasId: "13", openedCanvasId: "13", user: { id: 7, employeeNo: "1001", name: "이재무", dept: "", job: "" } });
  const signals: AbortSignal[] = [];
  http.listAnalyses.mockImplementation((_id: string, signal: AbortSignal) => { signals.push(signal);
    return new Promise((_, no) => signal.addEventListener("abort", () => no(new DOMException("aborted", "AbortError")))); });

  const first = cv.loadServerAnalyses();
  const second = cv.loadServerAnalyses();
  expect(signals[0].aborted).toBe(true);   // 앞 요청은 취소
  expect(signals[1].aborted).toBe(false);
  expect(cv.analysesLoading).toBe(true);   // 취소된 요청이 읽는 중 표시를 끄지 않음
  await first;
  expect(cv.analysesLoading).toBe(true);

  cv.closeServer();
  expect(signals[1].aborted).toBe(true);   // 캔버스를 닫으면 진행 중인 요청도 취소
  await second;
  expect([cv.analysesLoading, cv.analysesError]).toEqual([false, ""]);
});
