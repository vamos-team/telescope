import { beforeEach, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { SyncError } from "../../sync/outbox";
import { SeqTracker } from "../../sync/seq";
import type { EventsMessage } from "../../sync/protocol";

const http = vi.hoisted(() => ({ changeCanvasQuarter: vi.fn() }));

vi.mock("../../sync/config", async (orig) => ({ ...(await orig<typeof import("../../sync/config")>()), SYNC_MODE: "server" }));
vi.mock("../../sync/http", async (orig) => ({ ...(await orig<typeof import("../../sync/http")>()), ...http }));

import { useCanvas } from "../canvas";

const summary = (quarter: string) => ({ id: 13, name: "검토", quarter, owner: { id: 7, name: "이재무", dept: "" }, myRole: "owner",
  updatedAt: "2026-12-08T10:00:00", updatedBy: { id: 7, name: "이재무", dept: "" }, cardCount: 0, createdSource: "web" });

function opened(role: "owner" | "edit" = "owner") {
  const cv = useCanvas();
  Object.assign(cv, { canvasId: "13", serverRole: role, serverQuarter: "2026년 1분기",
    serverCanvases: [{ id: "13", name: "검토", quarter: "2026년 1분기" }], user: { id: 7, employeeNo: "1001", name: "이재무", dept: "", job: "" } });
  return cv;
}

const message = (seq: number, events: EventsMessage["events"]): EventsMessage =>
  ({ firstSeq: seq, lastSeq: seq, requestId: `r${seq}`, author: { id: 9, name: "박망", dept: "" }, events, textVersions: {}, source: "web" } as EventsMessage);

beforeEach(() => {
  setActivePinia(createPinia());
  http.changeCanvasQuarter.mockReset();
});

it("소유자가 분기를 바꾸면 지금 분기와 홈 목록이 바뀌고, 활동 로그는 실시간 이벤트에 맡긴다", async () => {
  const cv = opened();
  http.changeCanvasQuarter.mockResolvedValue(summary("2026년 2분기"));
  await cv.changeQuarter("2026년 2분기");
  expect(http.changeCanvasQuarter).toHaveBeenCalledWith("13", "2026년 2분기");
  expect(cv.pageQuarter).toBe("2026년 2분기");
  expect(cv.serverCanvases.find((m) => m.id === "13")?.quarter).toBe("2026년 2분기");
  expect(cv.activity).toEqual([]);
});

it("같은 분기, 목록에 없는 분기, 소유자가 아니면 요청하지 않는다", async () => {
  await opened().changeQuarter("2026년 1분기");
  await useCanvas().changeQuarter("2027년 1분기");
  setActivePinia(createPinia());
  await opened("edit").changeQuarter("2026년 2분기");
  expect(http.changeCanvasQuarter).not.toHaveBeenCalled();
});

it("실패하면 코드별 문구를 남기고 분기는 그대로다", async () => {
  const cv = opened();
  http.changeCanvasQuarter.mockRejectedValueOnce(new SyncError(400, "C001", null, "형식"));
  await cv.changeQuarter("2026년 2분기");
  expect(cv.error).toBe("기준 시점을 바꾸지 못했습니다. 올바른 분기가 아닙니다.");
  http.changeCanvasQuarter.mockRejectedValueOnce(new SyncError(403, "K002", null, "권한"));
  await cv.changeQuarter("2026년 2분기");
  expect(cv.error).toBe("기준 시점을 바꾸지 못했습니다. 소유자만 바꿀 수 있습니다.");
  expect(cv.pageQuarter).toBe("2026년 1분기");
});

it("실시간 set_quarter를 받으면 분기·목록·활동 로그가 바뀌고 다음 번호가 빈 번호가 아니다", () => {
  const cv = opened("edit");
  const tracker = new SeqTracker();
  tracker.start(57);
  cv.handleSeq(tracker.receive(message(58, [{ type: "set_quarter", from: "2026년 1분기", to: "2026년 2분기" }])));
  expect(cv.pageQuarter).toBe("2026년 2분기");
  expect(cv.serverCanvases[0].quarter).toBe("2026년 2분기");
  expect(cv.activity[0]).toMatchObject({ author: "박망", text: "기준 시점을 바꿈" });
  expect(tracker.receive(message(59, [])).action).toBe("apply");
});

it("선택지 밖이어도 서버 형식이면 실시간 set_quarter를 반영한다(다른 클라이언트가 바꾼 경우)", () => {
  const cv = opened("edit");
  const tracker = new SeqTracker();
  tracker.start(57);
  cv.handleSeq(tracker.receive(message(58, [{ type: "set_quarter", from: "2026년 1분기", to: "2027년 1분기" }])));
  expect(cv.pageQuarter).toBe("2027년 1분기");
  expect(cv.serverCanvases[0].quarter).toBe("2027년 1분기");
});

it("서버 형식이 아닌 set_quarter는 무시한다", () => {
  const cv = opened("edit");
  const tracker = new SeqTracker();
  tracker.start(57);
  cv.handleSeq(tracker.receive(message(58, [{ type: "set_quarter", from: "2026년 1분기", to: "2030-Q1" }])));
  expect(cv.pageQuarter).toBe("2026년 1분기");
  expect(cv.activity).toEqual([]);
});
