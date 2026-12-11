// 페이지 이름 저장과 실시간 반영(#931)
import { beforeEach, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { SyncError } from "../../sync/outbox";
import { SeqTracker } from "../../sync/seq";
import type { EventsMessage } from "../../sync/protocol";

const http = vi.hoisted(() => ({ renameCanvas: vi.fn() }));

vi.mock("../../sync/config", async (orig) => ({ ...(await orig<typeof import("../../sync/config")>()), SYNC_MODE: "server" }));
vi.mock("../../sync/http", async (orig) => ({ ...(await orig<typeof import("../../sync/http")>()), ...http }));

import { NAME_MAX, useCanvas } from "../canvas";

const summary = (name: string, id = 13) => ({ id, name, quarter: "2026년 1분기", owner: { id: 7, name: "이재무", dept: "" }, myRole: "owner",
  updatedAt: "2026-12-11T10:00:00", updatedBy: { id: 7, name: "이재무", dept: "" }, cardCount: 0, createdSource: "web" });

function opened(role: "owner" | "edit" | "view" = "owner") {
  const cv = useCanvas();
  Object.assign(cv, { canvasId: "13", canvasName: "검토", serverRole: role,
    serverCanvases: [{ id: "13", name: "검토" }, { id: "14", name: "다른 페이지" }], user: { id: 7, employeeNo: "1001", name: "이재무", dept: "", job: "" } });
  return cv;
}
const renamed = (seq: number, to: unknown): EventsMessage =>
  ({ firstSeq: seq, lastSeq: seq, requestId: `r${seq}`, author: { id: 9, name: "박망", dept: "" }, events: [{ type: "set_name", from: "검토", to }], textVersions: {}, source: "web" } as EventsMessage);

beforeEach(() => { setActivePinia(createPinia()); http.renameCanvas.mockReset(); });

it("실시간 set_name을 받으면 이름 · 홈 목록 · 활동 로그가 바뀌고 다음 번호가 빈 번호가 아니다", () => {
  const cv = opened("view");
  const tracker = new SeqTracker(); tracker.start(57);
  cv.handleSeq(tracker.receive(renamed(58, "새 이름")));
  expect(cv.canvasName).toBe("새 이름");
  expect(cv.canvases.map((m) => m.name)).toEqual(["새 이름", "다른 페이지"]);
  expect(cv.canvases[0].updatedBy).toBe("박망");
  expect(cv.activity[0]).toMatchObject({ author: "박망", text: "이름을 바꿈" });
  expect(tracker.receive(renamed(59, "또 바꿈")).action).toBe("apply");
});

it("이름이 없거나 글자가 아닌 set_name은 무시한다", () => {
  const cv = opened();
  const tracker = new SeqTracker(); tracker.start(57);
  [undefined, 3, "  "].forEach((to, i) => cv.handleSeq(tracker.receive(renamed(58 + i, to))));
  expect(cv.canvasName).toBe("검토");
  expect(cv.activity).toEqual([]);
});

it("이름이 그대로거나 너무 길거나 보기 권한이면 요청하지 않는다", async () => {
  const cv = opened();
  expect(await cv.saveName(" 검토 ")).toBe("");
  expect(await cv.saveName("가".repeat(NAME_MAX + 1))).toContain("200자");
  cv.serverRole = "view";
  expect(await cv.saveName("새 이름")).toContain("보기 권한만");
  expect(http.renameCanvas).not.toHaveBeenCalled();
  expect(cv.canvasName).toBe("검토");
});

it("저장 응답보다 먼저 온 더 새로운 이름을 응답이 덮지 않는다", async () => {
  const cv = opened();
  const tracker = new SeqTracker(); tracker.start(57);
  let answer!: (v: unknown) => void;
  http.renameCanvas.mockReturnValue(new Promise((r) => { answer = r; }));
  const done = cv.saveName("내 이름");
  cv.handleSeq(tracker.receive(renamed(58, "내 이름")));
  cv.handleSeq(tracker.receive(renamed(59, "남이 나중에 바꾼 이름")));
  answer(summary("내 이름"));
  expect(await done).toBe("");
  expect(cv.canvasName).toBe("남이 나중에 바꾼 이름");
  expect(cv.canvases.find((m) => m.id === "13")).toMatchObject({ name: "남이 나중에 바꾼 이름", updatedBy: "박망" });
});

it("저장 중에 다른 페이지로 가면 그 페이지 이름은 그대로고 목록만 바뀐다", async () => {
  const cv = opened();
  let answer!: (v: unknown) => void;
  http.renameCanvas.mockReturnValue(new Promise((r) => { answer = r; }));
  const done = cv.saveName("새 이름");
  Object.assign(cv, { canvasId: "14", canvasName: "다른 페이지" });
  answer(summary("새 이름"));
  await done;
  expect(cv.canvasName).toBe("다른 페이지");
  expect(cv.canvases.find((m) => m.id === "13")!.name).toBe("새 이름");
});

it("실패하면 이름을 두고 이유를 돌려주며, 헤더에서 바꿀 때만 화면 위 안내에 남긴다", async () => {
  const cv = opened("edit");
  http.renameCanvas.mockRejectedValue(new SyncError(403, "K002", "권한 없음"));
  expect(await cv.saveName("새 이름")).toBe("이 페이지를 바꿀 권한이 없습니다.");
  expect(cv.error).toBe("");
  expect(await cv.rename("새 이름")).toBe(false);
  expect(cv.error).toContain("이름을 바꾸지 못했습니다.");
  expect(cv.canvasName).toBe("검토");
  http.renameCanvas.mockResolvedValue(summary("새 이름"));  // 다시 해서 성공하면 앞선 실패 안내를 지운다
  expect(await cv.rename("새 이름")).toBe(true);
  expect(cv.error).toBe("");
});

it("저장 중인 이름을 다시 저장하면 요청을 나눠 쓰고, 끝난 뒤에는 다시 시도할 수 있다", async () => {
  const cv = opened();
  let fail!: (e: unknown) => void;
  http.renameCanvas.mockReturnValueOnce(new Promise((_, r) => { fail = r; }));
  const both = [cv.saveName("새 이름"), cv.saveName(" 새 이름 ")];
  expect(http.renameCanvas).toHaveBeenCalledTimes(1);
  fail(new SyncError(0, "", ""));
  expect(await Promise.all(both)).toEqual(Array(2).fill("서버에 연결할 수 없습니다. 잠시 후 다시 시도해 주세요."));
  http.renameCanvas.mockResolvedValueOnce(summary("새 이름"));
  expect(await cv.saveName("새 이름")).toBe("");
  expect(cv.canvasName).toBe("새 이름");
});
