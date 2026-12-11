// 도장(#245) 조작이 서버에서 거절되면(남의 도장 K005, 도장을 모르는 예전 서버 400 등) 화면의 도장을 서버 상태로 다시 맞춘다.
// 도장은 되돌리기 기록 밖이라, 기록으로만 판단하면 거절된 도장이 화면에 남는다
import { expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { useCanvas } from "../canvas";

vi.mock("../../sync/config", () => ({ SYNC_MODE: "server", ANALYSIS_SYNC_MODE: "local", FILING_SYNC_MODE: "local", API_BASE: "", accessToken: () => "jwt", setAccessToken: () => {} }));
vi.mock("../../sync/realtime", () => ({ connectCanvas: () => ({ sendCursor: vi.fn(), sendViewport: vi.fn(), resendViewport: vi.fn(), close: vi.fn() }) }));

const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

it("거절된 묶음에 도장 조작이 있으면 안내하고 서버 상태로 다시 읽는다", async () => {
  setActivePinia(createPinia());
  vi.stubGlobal("window", { setTimeout: () => 0 });  // 자동 전송 타이머 대신 직접 flush
  const opens: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (url.endsWith("/events") && init?.method === "POST") return json(403, { success: false, error: { code: "K005", message: "x" } });
    if (/\/canvases\/42$/.test(url)) { opens.push(url); return json(200, { success: true, data: {
      meta: { id: 42, name: "c", quarter: "2026년 1분기", owner: { id: 9 }, myRole: "edit", updatedAt: "", updatedBy: { id: 9 }, cardCount: 0 },
      cards: [], links: [], lastSeq: 0, warnings: [] } }); }
    return json(200, { success: true, data: [] });
  }));
  const cv = useCanvas();
  cv.user = { id: 1, employeeNo: "1001", name: "이재무", dept: "" };
  cv.author = "이재무";
  await cv.openServer("42");
  await vi.waitFor(() => expect(opens.length).toBe(1));
  cv.serverRole = "edit";

  cv.addStamp("like", { x: 0, y: 0 });
  expect(cv.stamps).toHaveLength(1);
  await cv.flush();

  expect(cv.error).toBe("다른 사람이 찍은 도장은 옮기거나 크기를 바꾸거나 지울 수 없습니다.");
  await vi.waitFor(() => expect(opens.length).toBe(2));
  await vi.waitFor(() => expect(cv.stamps).toEqual([]));
});

it("도장을 함께 지운 전체 지우기가 거절되면 서버 상태로 다시 읽어 도장을 되살린다", async () => {
  setActivePinia(createPinia());
  vi.stubGlobal("window", { setTimeout: () => 0 });
  const opens: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (url.endsWith("/events") && init?.method === "POST") return json(403, { success: false, error: { code: "K002", message: "x" } });
    if (/\/canvases\/42$/.test(url)) { opens.push(url); return json(200, { success: true, data: {
      meta: { id: 42, name: "c", quarter: "2026년 1분기", owner: { id: 9 }, myRole: "edit", updatedAt: "", updatedBy: { id: 9 }, cardCount: 0 },
      cards: [{ id: "s1", kind: "stamp", stamp: "like", x: 5, y: 6, createdBy: { id: 2, name: "박망" } }], links: [], lastSeq: 0, warnings: [] } }); }
    return json(200, { success: true, data: [] });
  }));
  const cv = useCanvas();
  cv.user = { id: 1, employeeNo: "1001", name: "이재무", dept: "" };
  cv.author = "이재무";
  await cv.openServer("42");
  await vi.waitFor(() => expect(cv.stamps).toHaveLength(1));
  cv.serverRole = "edit";

  cv.clear();
  expect(cv.stamps).toEqual([]);
  await cv.flush();

  expect(cv.error).toBe("보기 권한만 있습니다.");
  await vi.waitFor(() => expect(opens.length).toBe(2));
  await vi.waitFor(() => expect(cv.stamps.map((s) => s.id)).toEqual(["s1"]));
});
