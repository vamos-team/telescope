// 실시간 연결(STOMP)이 인증 오류로 거절될 때(#546 리뷰): HTTP와 같이 로그아웃 안내로 이어지고 다시 붙지 않는지 본다.
import { beforeEach, expect, it, vi } from "vitest";
import { onAuthLost } from "../http";
import { connectCanvas, stompAuthLostReason } from "../realtime";

let token: string | null = null;
vi.mock("../config", () => ({
  SYNC_MODE: "server", FILING_SYNC_MODE: "local", API_BASE: "",
  accessToken: () => token,
  setAccessToken: (t: string | null) => { token = t; },
  refreshToken: () => null,
  wsUrl: () => "ws://test/ws",
}));

/** 마지막으로 만든 STOMP 클라이언트. 설정(콜백)을 직접 불러 서버 응답을 흉내 낸다 */
let stomp: { config: Record<string, any>; connectHeaders: Record<string, string>; deactivate: ReturnType<typeof vi.fn> };
vi.mock("@stomp/stompjs", () => ({
  Client: class {
    connectHeaders: Record<string, string> = {};
    deactivate = vi.fn(async () => {});
    constructor(public config: Record<string, any>) { stomp = this as never; }
    activate() {}
  },
}));

const handlers = { onEvents() {}, onCursor() {}, onViewport() {}, onPresence() {}, onPresenceSnapshot() {}, onNotice() {}, onConnected() {}, onDisconnected() {} };
const lost = vi.fn();

beforeEach(() => { token = "jwt-1"; lost.mockReset(); onAuthLost(lost); });

async function connectAndReject(message: string) {
  connectCanvas("c1", handlers);
  await stomp.config.beforeConnect();
  stomp.config.onStompError({ headers: { message }, body: "" });
}

it("ERROR 프레임 메시지 앞의 코드로 이유를 고른다", () => {
  expect(stompAuthLostReason("A003 로그인이 만료되었습니다.")).toBe("expired");
  expect(stompAuthLostReason("A002 인증이 필요합니다.")).toBe("expired");
  expect(stompAuthLostReason("A009 이용이 중지된 계정입니다.")).toBe("removed");
  expect(stompAuthLostReason("K001 캔버스 권한이 없습니다.")).toBeNull();
  expect(stompAuthLostReason(undefined)).toBeNull();
});

it.each([
  ["A003 로그인이 만료되었습니다.", "expired"],
  ["A002 인증이 필요합니다.", "expired"],
  ["A009 이용이 중지된 계정입니다.", "removed"],
])("연결이 %s로 거절되면 로그아웃 안내(%s)로 이어지고 다시 붙지 않는다", async (message, reason) => {
  await connectAndReject(message);

  expect(stomp.connectHeaders.Authorization).toBe("Bearer jwt-1");
  await vi.waitFor(() => expect(lost).toHaveBeenCalledWith(reason));  // 만료(A003)는 재발급할 수 있는지 먼저 본다(#858)
  expect(stomp.deactivate).toHaveBeenCalled();
});

it("인증 오류가 아니면 로그아웃하지 않고 다시 붙는다", async () => {
  await connectAndReject("K001 캔버스 권한이 없습니다.");

  expect(lost).not.toHaveBeenCalled();
  expect(stomp.deactivate).not.toHaveBeenCalled();
});

it("거절된 뒤 이미 새로 로그인해 토큰이 바뀌었으면 넘기고 새 토큰으로 다시 붙는다", async () => {
  connectCanvas("c1", handlers);
  await stomp.config.beforeConnect();
  token = "jwt-2";

  stomp.config.onStompError({ headers: { message: "A003 로그인이 만료되었습니다." }, body: "" });

  await stomp.config.beforeConnect();
  expect(lost).not.toHaveBeenCalled();
  expect(stomp.deactivate).not.toHaveBeenCalled();
  expect(stomp.connectHeaders.Authorization).toBe("Bearer jwt-2");
});
