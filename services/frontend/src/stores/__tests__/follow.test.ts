// 협업자 화면 따라가기(#244, #637): 접속자 목록, 따라가기 시작 · 전환 · 안전 종료, 다른 사람 영역 기억, 들어온 사람에게 내 영역 다시 알리기
import { beforeEach, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { COLLABORATOR_COLORS, STAMP_COLORS, STAMP_KINDS, collaboratorColor, collaboratorTone, memberOrderOf, toneIn, toneStyle, useCanvas } from "../canvas";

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

it("사람 색 위 글자(주황만 3:1) · 흰 바탕 위 사람 색 글자가 대비 4.5:1 이상이고, 이웃한 사용자 ID는 다른 색이다", () => {
  const luminance = (hex: string) => {
    const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
      .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!;
  };
  const contrast = (a: string, b: string) => {
    const [x, y] = [luminance(a), luminance(b)];
    return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
  };
  // 밝은 원본 주황(#737)은 흰 글자를 그대로 얹기로 해 3:1만 지키고, 흰 바탕 글자는 진한 주황을 쓴다
  for (const t of STAMP_COLORS) {
    expect(contrast(t.on, t.color)).toBeGreaterThanOrEqual(t.key === "orange" ? 3 : 4.5);
    expect(contrast(t.text, "#FFFFFF")).toBeGreaterThanOrEqual(4.5);
    expect(toneStyle(t.color)).toEqual({ "--c": t.color, "--c-on": t.on, "--c-text": t.text });
  }
  expect(new Set(COLLABORATOR_COLORS).size).toBe(COLLABORATOR_COLORS.length);
  for (let id = 0; id < 20; id++) expect(collaboratorColor(id)).not.toBe(collaboratorColor(id + 1));
  expect(collaboratorColor(-3)).toMatch(/^#[0-9A-F]{6}$/);
});

it("사람마다 캐릭터 하나 · 고유 색이고, 도장 10종을 모두 그 캐릭터로 쓴다(#737)", () => {
  expect(STAMP_COLORS).toHaveLength(6);
  for (let id = 0; id < 12; id++) {
    expect(collaboratorColor(id)).toBe(collaboratorTone(id).color);
    expect(collaboratorTone(id)).toBe(STAMP_COLORS[id % 6]);
  }
  expect(new Set(STAMP_COLORS.map((c) => c.character)).size).toBe(6);
  expect([...STAMP_KINDS].sort()).toEqual(
    ["attention", "best", "checked", "fix", "idea", "important", "like", "meh", "review", "thanks"]);
});

it("한 캔버스 안에서는 멤버 순서(소유자 → 초대 순)로 색을 나눠 6명까지 겹치지 않는다(#737 리뷰)", () => {
  // ID 3과 9는 ID로만 정하면 같은 색이지만, 같은 캔버스 멤버면 다른 색이다
  expect(collaboratorTone(3)).toBe(collaboratorTone(9));
  const order = memberOrderOf(9, [3, 14, 20, 26, 32]);
  expect(order).toEqual([9, 3, 14, 20, 26, 32]);
  expect(new Set(order.map((id) => toneIn(order, id).key)).size).toBe(6);
  expect(toneIn(order, 9)).toBe(STAMP_COLORS[0]);  // 소유자가 첫 색
  expect(toneIn(order, 3)).toBe(STAMP_COLORS[1]);
  // 7번째 멤버부터 처음 색부터 다시 돈다
  expect(toneIn([...order, 40], 40)).toBe(STAMP_COLORS[0]);
  // 명단에 없는 사람(명단을 못 읽음 등)은 사용자 ID로 정한다. 소유자가 초대 명단에 또 있어도 한 번만 센다
  expect(toneIn(order, 7)).toBe(collaboratorTone(7));
  expect(memberOrderOf(9, [9, 3])).toEqual([9, 3]);
});

it("공유 명단을 읽으면 접속자 · 따라가기 색이 멤버 순서를 따르고, 명단에 없는 사람이 들어오면 명단을 다시 읽는다", async () => {
  const cv = await setupLoggedInCanvas();
  cv.serverShares = { ownerId: 9, owner: { id: 9, name: "소유자" }, members: [{ userId: 1, role: "edit" }, { userId: 3, role: "view" }] };
  cv.onPresenceSnapshot([{ id: 9, name: "소유자" }, { id: 3, name: "보기" }, { id: 1, name: "이재무" }]);
  const color = (id: number) => cv.onlineCollaborators.find((c) => c.id === id)!.color;
  expect([color(9), color(1), color(3)]).toEqual(STAMP_COLORS.slice(0, 3).map((c) => c.color));
  cv.startFollowing(3);
  expect(cv.followingUser?.color).toBe(STAMP_COLORS[2].color);

  const fetchMock = vi.mocked(fetch);
  fetchMock.mockClear();
  cv.onPresence({ type: "join", user: { id: 15, name: "새 멤버" } } as never);
  cv.onPresence({ type: "leave", user: { id: 15, name: "새 멤버" } } as never);
  cv.onPresence({ type: "join", user: { id: 15, name: "새 멤버" } } as never);
  expect(fetchMock.mock.calls.filter(([u]) => String(u).includes("/shares"))).toHaveLength(1);
});

it("다른 사람의 돋보기 상태(#965)를 기억하고, 따라가는 대상 정보에 싣고, 끄거나 칸이 없으면 지운다", async () => {
  const cv = await setupLoggedInCanvas();
  cv.onRemoteViewport({ user: { id: 2, name: "박망" }, ...RECT, lens: { cardId: "6f1d2c3b-4a5e-4f60-8b7c-9d0e1f2a3b4c" } });
  cv.onRemoteViewport({ user: { id: 1, name: "이재무" }, ...RECT, lens: { cardId: "mine" } });   // 내 것은 무시
  expect(cv.lenses).toEqual({ 2: "6f1d2c3b-4a5e-4f60-8b7c-9d0e1f2a3b4c" });
  cv.startFollowing(2);
  expect(cv.followingUser?.lens).toBe("6f1d2c3b-4a5e-4f60-8b7c-9d0e1f2a3b4c");

  cv.onRemoteViewport({ user: { id: 2, name: "박망" }, ...RECT, lens: null });           // 돋보기를 끔
  expect(cv.followingUser?.lens).toBeNull();
  cv.onRemoteViewport({ user: { id: 2, name: "박망" }, ...RECT, lens: { cardId: "6f1d2c3b-4a5e-4f60-8b7c-9d0e1f2a3b4c" } });
  cv.onRemoteViewport({ user: { id: 2, name: "박망" }, ...RECT });                       // 예전 서버: 칸 없음 = 돋보기 없음
  expect(cv.lenses).toEqual({});

  cv.onRemoteViewport({ user: { id: 3, name: "최예산" }, ...RECT, lens: { cardId: "6f1d2c3b-4a5e-4f60-8b7c-9d0e1f2a3b4c" } });
  cv.onPresence({ type: "leave", user: { id: 3, name: "최예산" } });                      // 나가면 지움
  expect(cv.lenses).toEqual({});
});

