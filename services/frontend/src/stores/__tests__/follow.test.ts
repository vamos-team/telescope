// 협업자 화면 따라가기(#244, #637): 접속자 목록, 따라가기 시작 · 전환 · 안전 종료, 다른 사람 영역 기억, 들어온 사람에게 내 영역 다시 알리기
import { beforeEach, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { COLLABORATOR_COLORS, STAMP_COLORS, collaboratorColor, collaboratorTone, useCanvas } from "../canvas";

vi.mock("../../sync/config", () => ({
  SYNC_MODE: "server",
  FILING_SYNC_MODE: "local",
  API_BASE: "",
  accessToken: () => "jwt",
  setAccessToken: () => {},
}));

/** 실시간 연결 대역: 내 영역을 다시 알렸는지 본다 */
const conn = { sendCursor: vi.fn(), sendViewport: vi.fn(), resendViewport: vi.fn(), close: vi.fn() };
vi.mock("../../sync/realtime", () => ({ connectCanvas: () => conn }));

beforeEach(() => {
  setActivePinia(createPinia());
  Object.values(conn).forEach((f) => f.mockReset());
  // 캔버스 조회는 이 테스트의 관심이 아니므로 실패시킨다(화면에 오류 문구만 남음)
  vi.stubGlobal("fetch", vi.fn(async () => { throw new Error("offline"); }));
});

const RECT = { x: -100, y: 40, width: 1600, height: 900 };

async function setupLoggedInCanvas() {
  const cv = useCanvas();
  cv.user = { id: 1, employeeNo: "1001", name: "이재무", dept: "네트워크센터" };
  cv.author = "이재무";
  await cv.openServer("42");
  cv.onPresenceSnapshot([
    { id: 1, name: "이재무" },
    { id: 2, name: "박망" },
    { id: 3, name: "최예산" },
    { id: 2, name: "박망" }, // 중복 스냅숏 방어 확인
  ]);
  return cv;
}

it("접속자 목록에서 중복을 제거하고 다른 협업자를 본인보다 앞에 정렬한다", async () => {
  const cv = await setupLoggedInCanvas();
  expect(cv.present).toEqual([1, 2, 3]);
  expect(cv.onlineCollaborators.map((c) => ({ id: c.id, isMe: c.isMe }))).toEqual([
    { id: 2, isMe: false },
    { id: 3, isMe: false },
    { id: 1, isMe: true },
  ]);
});

it("다른 사람의 영역은 기억하고 내가 보낸 영역(보낸 사람도 받음)은 무시한다", async () => {
  const cv = await setupLoggedInCanvas();
  cv.onRemoteViewport({ user: { id: 1, name: "이재무" }, ...RECT });
  cv.onRemoteViewport({ user: { id: 3, name: "최예산" }, x: 5, y: 6, width: 700, height: 500 });

  expect(cv.viewports).toEqual({ 3: { x: 5, y: 6, width: 700, height: 500 } });
});

it("접속 중인 협업자를 고르면 영역을 아직 못 받았어도 따라가기를 시작하고, 받은 영역이 대상 정보에 실린다", async () => {
  const cv = await setupLoggedInCanvas();

  expect(cv.startFollowing(1)).toBe(false); // 본인은 따라가지 않음
  expect(cv.startFollowing(9)).toBe(false); // 접속해 있지 않음
  expect(cv.followingUserId).toBeNull();

  expect(cv.startFollowing(2)).toBe(true);
  expect(cv.followingUser).toMatchObject({ id: 2, name: "박망", viewport: null, cursor: null });

  cv.onRemoteViewport({ user: { id: 2, name: "박망" }, ...RECT });
  cv.onRemoteCursor({ user: { id: 2, name: "박망" }, x: 100, y: 200 });
  expect(cv.followingUser?.viewport).toEqual(RECT);
  expect(cv.followingUser?.cursor).toEqual({ x: 100, y: 200 });

  // 다른 협업자로 바로 바꿀 수 있다
  expect(cv.startFollowing(3)).toBe(true);
  expect(cv.followingUser?.id).toBe(3);
  expect(cv.onlineCollaborators.find((c) => c.id === 3)?.isFollowing).toBe(true);
});

it("다른 사람이 들어오면 내 영역을 다시 알리고, 내가 들어온 알림에는 다시 알리지 않는다", async () => {
  const cv = await setupLoggedInCanvas();

  cv.onPresence({ type: "join", user: { id: 1, name: "이재무" } });
  expect(conn.resendViewport).not.toHaveBeenCalled();

  cv.onPresence({ type: "join", user: { id: 4, name: "김신규" } });
  expect(conn.resendViewport).toHaveBeenCalledTimes(1);
  expect(cv.present).toEqual([1, 2, 3, 4]);

  cv.sendViewport(RECT);
  expect(conn.sendViewport).toHaveBeenCalledWith(RECT);
});

it("따라가는 협업자가 나가면(leave) 따라가기를 안전 종료하고 그 사람의 커서 · 영역을 지운다", async () => {
  const cv = await setupLoggedInCanvas();
  cv.onRemoteViewport({ user: { id: 2, name: "박망" }, ...RECT });
  cv.onRemoteCursor({ user: { id: 2, name: "박망" }, x: 300, y: 400 });
  expect(cv.startFollowing(2)).toBe(true);

  cv.onPresence({ type: "leave", user: { id: 2, name: "박망" } });

  expect(cv.followingUserId).toBeNull();
  expect(cv.present).toEqual([1, 3]);
  expect(cv.cursors["2"]).toBeUndefined();
  expect(cv.viewports["2"]).toBeUndefined();
  expect(cv.followNotice).toContain("박망");
  expect(cv.followNotice).toContain("나가");
});

it("접속자 스냅숏에서 대상이 빠지거나 연결이 끊기면 따라가기를 안전 종료하고 빠진 사람의 커서 · 영역을 지운다", async () => {
  const cv = await setupLoggedInCanvas();
  cv.onRemoteViewport({ user: { id: 2, name: "박망" }, ...RECT });
  cv.onRemoteViewport({ user: { id: 3, name: "최예산" }, x: 5, y: 6, width: 700, height: 500 });
  cv.onRemoteCursor({ user: { id: 3, name: "최예산" }, x: 50, y: 60 });
  expect(cv.startFollowing(2)).toBe(true);

  cv.onPresenceSnapshot([{ id: 1, name: "이재무" }, { id: 3, name: "최예산" }]);
  expect(cv.followingUserId).toBeNull();
  expect(cv.viewports["2"]).toBeUndefined();
  expect(cv.viewports["3"]).toEqual({ x: 5, y: 6, width: 700, height: 500 });
  expect(cv.cursors["3"]).toEqual({ x: 50, y: 60 });
  expect(cv.followNotice).toContain("박망");

  expect(cv.startFollowing(3)).toBe(true);
  cv.onRealtimeDisconnected();
  expect(cv.followingUserId).toBeNull();
  expect(cv.cursors).toEqual({});
  expect(cv.viewports).toEqual({});
  expect(cv.followNotice).toContain("연결이 끊어져");
});

it("캔버스를 닫으면 따라가기 상태 · 영역 · 안내를 초기화한다", async () => {
  const cv = await setupLoggedInCanvas();
  cv.onRemoteViewport({ user: { id: 2, name: "박망" }, ...RECT });
  cv.startFollowing(2);
  cv.stopFollowing("종료 안내");

  cv.closeServer();
  expect(cv.followingUserId).toBeNull();
  expect(cv.viewports).toEqual({});
  expect(cv.followNotice).toBe("");
});

it("협업자 색은 흰 글자 대비 4.5:1 이상(밝은 원본 주황만 3:1 이상)이고, 이웃한 사용자 ID는 다른 색이다", () => {
  const luminance = (hex: string) => {
    const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
      .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!;
  };
  // 주황은 원본 도장의 밝은 색을 그대로 쓰기로 해(#737) 큰 글자 기준 3:1만 지킨다
  for (const c of COLLABORATOR_COLORS) expect(1.05 / (luminance(c) + 0.05)).toBeGreaterThanOrEqual(c === "#F06818" ? 3 : 4.5);
  expect(new Set(COLLABORATOR_COLORS).size).toBe(COLLABORATOR_COLORS.length);
  for (let id = 0; id < 20; id++) expect(collaboratorColor(id)).not.toBe(collaboratorColor(id + 1));
  expect(collaboratorColor(-3)).toMatch(/^#[0-9A-F]{6}$/);
});

it("사람 색은 캐릭터 하나와 그 도장 5종 묶음이고, 6묶음이 원본 도장 30장(캐릭터 6 × 종류 5)과 겹치지 않게 맞는다(#737)", () => {
  expect(STAMP_COLORS).toHaveLength(6);
  for (let id = 0; id < 12; id++) {
    expect(collaboratorColor(id)).toBe(collaboratorTone(id).color);
    expect(collaboratorTone(id)).toBe(STAMP_COLORS[id % 6]);
  }
  expect(new Set(STAMP_COLORS.map((c) => c.character)).size).toBe(6);
  const pairs = STAMP_COLORS.flatMap((c) => c.stamps.map((k) => `${c.character}:${k}`));
  expect(new Set(pairs).size).toBe(30);
  for (const c of STAMP_COLORS) expect(c.stamps).toHaveLength(5);
  expect([...new Set(STAMP_COLORS.flatMap((c) => c.stamps))].sort()).toEqual(
    ["attention", "best", "checked", "fix", "idea", "important", "like", "meh", "review", "thanks"]);
});
