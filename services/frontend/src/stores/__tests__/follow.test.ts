import { beforeEach, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { useCanvas } from "../canvas";

vi.mock("../../sync/config", () => ({
  SYNC_MODE: "server",
  FILING_SYNC_MODE: "local",
  API_BASE: "",
  accessToken: () => "jwt",
  setAccessToken: () => {},
}));

beforeEach(() => {
  setActivePinia(createPinia());
});

function setupLoggedInCanvas() {
  const cv = useCanvas();
  cv.user = { id: 1, employeeNo: "1001", name: "이재무", dept: "네트워크센터" };
  cv.author = "이재무";
  cv.canvasId = "42";
  cv.onPresenceSnapshot([
    { id: 1, name: "이재무" },
    { id: 2, name: "박망" },
    { id: 3, name: "최예산" },
    { id: 2, name: "박망" }, // 중복 스냅숏 방어 확인
  ]);
  return cv;
}

it("접속자 목록에서 중복을 제거하고 다른 협업자를 본인보다 앞에 정렬한다", () => {
  const cv = setupLoggedInCanvas();
  cv.onRemoteCursor({ user: { id: 2, name: "박망" }, x: 120, y: 240 });

  expect(cv.present).toEqual([1, 2, 3]);
  expect(cv.onlineCollaborators.map((c) => ({ id: c.id, isMe: c.isMe, hasCursor: c.hasCursor }))).toEqual([
    { id: 2, isMe: false, hasCursor: true },
    { id: 3, isMe: false, hasCursor: false },
    { id: 1, isMe: true, hasCursor: false },
  ]);
});

it("커서 정보가 있는 협업자를 선택하면 따라가기가 시작되고, 다른 협업자로 즉시 전환할 수 있다", () => {
  const cv = setupLoggedInCanvas();
  cv.onRemoteCursor({ user: { id: 2, name: "박망" }, x: 100, y: 200 });
  cv.onRemoteCursor({ user: { id: 3, name: "최예산" }, x: 450, y: 600 });

  expect(cv.startFollowing(1)).toBe(false); // 본인은 따라가지 않음
  expect(cv.followingUserId).toBeNull();

  expect(cv.startFollowing(2)).toBe(true);
  expect(cv.followingUser?.id).toBe(2);
  expect(cv.followingUser?.name).toBe("박망");
  expect(cv.followingUser?.cursor).toEqual({ x: 100, y: 200 });

  // 동시 접속 중 다른 협업자로 대상 전환
  expect(cv.startFollowing(3)).toBe(true);
  expect(cv.followingUser?.id).toBe(3);
  expect(cv.followingUser?.cursor).toEqual({ x: 450, y: 600 });
});

it("커서 정보가 없는 협업자를 선택하면 따라가기를 시작하지 않고 안내를 표시한다", () => {
  const cv = setupLoggedInCanvas();

  expect(cv.startFollowing(3)).toBe(false);
  expect(cv.followingUserId).toBeNull();
  expect(cv.followNotice).toContain("최예산");
  expect(cv.followNotice).toContain("커서 위치");
});

it("따라가는 협업자가 나가면(leave) 따라가기를 안전 종료하고 안내를 표시한다", () => {
  const cv = setupLoggedInCanvas();
  cv.onRemoteCursor({ user: { id: 2, name: "박망" }, x: 300, y: 400 });
  expect(cv.startFollowing(2)).toBe(true);

  cv.onPresence({ type: "leave", user: { id: 2, name: "박망" } });

  expect(cv.followingUserId).toBeNull();
  expect(cv.present).toEqual([1, 3]);
  expect(cv.cursors["2"]).toBeUndefined();
  expect(cv.followNotice).toContain("박망");
  expect(cv.followNotice).toContain("나가");
});

it("접속자 스냅숏 갱신에서 대상 협업자가 빠지거나 연결이 끊어지면 따라가기를 안전 종료하고 빠진 커서를 제거한다", () => {
  const cv = setupLoggedInCanvas();
  cv.onRemoteCursor({ user: { id: 2, name: "박망" }, x: 10, y: 20 });
  cv.onRemoteCursor({ user: { id: 3, name: "최예산" }, x: 50, y: 60 });
  expect(cv.startFollowing(2)).toBe(true);

  cv.onPresenceSnapshot([{ id: 1, name: "이재무" }, { id: 3, name: "최예산" }]);
  expect(cv.followingUserId).toBeNull();
  expect(cv.cursors["2"]).toBeUndefined();
  expect(cv.cursors["3"]).toEqual({ x: 50, y: 60 });
  expect(cv.followNotice).toContain("박망");

  // 빠졌던 사용자가 다시 join해도 이전 커서로 바로 따라가지 않는다
  cv.onPresence({ type: "join", user: { id: 2, name: "박망" } });
  expect(cv.startFollowing(2)).toBe(false);

  expect(cv.startFollowing(3)).toBe(true);

  cv.onRealtimeDisconnected();
  expect(cv.followingUserId).toBeNull();
  expect(cv.cursors).toEqual({});
  expect(cv.followNotice).toContain("연결이 끊어져");
});

it("closeServer와 reset 호출 시 따라가기 상태와 안내를 초기화한다", () => {
  const cv = setupLoggedInCanvas();
  cv.onRemoteCursor({ user: { id: 2, name: "박망" }, x: 10, y: 20 });
  cv.startFollowing(2);
  cv.stopFollowing("종료 안내");

  cv.closeServer();
  expect(cv.followingUserId).toBeNull();
  expect(cv.followNotice).toBe("");
});
