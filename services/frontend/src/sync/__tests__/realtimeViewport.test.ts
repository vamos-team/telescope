// 보고 있는 영역 보내기(#637): 바뀔 때만, 100ms 간격으로 보내고 사이에 바뀐 마지막 값은 늦게라도 보낸다.
// 다시 연결되거나 다른 사람이 들어오면(resendViewport) 같은 값이어도 다시 보낸다.
// 영역 채널이 없는 서버(#636 전)가 거절하면 그 연결에서는 영역을 쓰지 않는다(재연결 반복 방지).
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { connectCanvas, viewportUnsupported, VIEWPORT_INTERVAL_MS } from "../realtime";

vi.mock("../config", () => ({
  SYNC_MODE: "server", FILING_SYNC_MODE: "local", API_BASE: "",
  accessToken: () => "jwt", setAccessToken: () => {}, wsUrl: () => "ws://test/ws",
}));

/** 마지막으로 만든 STOMP 클라이언트. 보낸 프레임과 구독 주소를 모은다 */
let stomp: { config: Record<string, any>; connected: boolean; published: { destination: string; body: string }[]; subscribed: Record<string, (m: { body: string }) => void> };
vi.mock("@stomp/stompjs", () => ({
  Client: class {
    connected = false;
    published: { destination: string; body: string }[] = [];
    subscribed: Record<string, (m: { body: string }) => void> = {};
    constructor(public config: Record<string, any>) { stomp = this as never; }
    activate() {}
    async deactivate() {}
    publish(frame: { destination: string; body: string }) { this.published.push(frame); }
    subscribe(destination: string, cb: (m: { body: string }) => void) { this.subscribed[destination] = cb; }
    resetSubscriptions() { this.subscribed = {}; }
  },
}));

const handlers = { onEvents() {}, onCursor() {}, onViewport: vi.fn(), onPresence() {}, onPresenceSnapshot() {}, onNotice() {}, onConnected() {}, onDisconnected() {} };
const rect = (x: number, cardId: string | null = null) => ({ x, y: 0, width: 800, height: 600, lens: cardId ? { cardId } : null });
const sentViewports = () => stomp.published.filter((f) => f.destination === "/app/canvases/c1/viewport").map((f) => JSON.parse(f.body).x);

function connect() {
  const conn = connectCanvas("c1", handlers);
  stomp.connected = true;
  stomp.config.onConnect();
  return conn;
}

beforeEach(() => { vi.useFakeTimers(); handlers.onViewport.mockReset(); });
afterEach(() => { vi.useRealTimers(); });

it("영역 구독으로 받은 메시지를 화면에 넘긴다", () => {
  connect();
  stomp.subscribed["/topic/canvases/c1/viewports"]({ body: JSON.stringify({ user: { id: 2 }, ...rect(5) }) });
  expect(handlers.onViewport).toHaveBeenCalledWith({ user: { id: 2 }, ...rect(5) });
});

it("간격 안에 여러 번 바뀌면 첫 값을 바로, 마지막 값을 간격이 지난 뒤 한 번 보낸다", () => {
  const conn = connect();
  conn.sendViewport(rect(1));
  conn.sendViewport(rect(2));
  conn.sendViewport(rect(3));
  expect(sentViewports()).toEqual([1]);

  vi.advanceTimersByTime(VIEWPORT_INTERVAL_MS);
  expect(sentViewports()).toEqual([1, 3]);
});

it("같은 영역은 다시 보내지 않지만 resendViewport와 다시 연결은 같은 값도 보낸다", () => {
  const conn = connect();
  conn.sendViewport(rect(1));
  vi.advanceTimersByTime(VIEWPORT_INTERVAL_MS);
  conn.sendViewport(rect(1));
  expect(sentViewports()).toEqual([1]);

  conn.resendViewport();
  expect(sentViewports()).toEqual([1, 1]);

  vi.advanceTimersByTime(VIEWPORT_INTERVAL_MS);
  stomp.config.onConnect();  // 다시 연결
  expect(sentViewports()).toEqual([1, 1, 1]);
});

it("연결 전에 정한 영역은 연결되면 보낸다", () => {
  const conn = connectCanvas("c1", handlers);
  conn.sendViewport(rect(7));
  expect(sentViewports()).toEqual([]);

  stomp.connected = true;
  stomp.config.onConnect();
  expect(sentViewports()).toEqual([7]);
});

it("영역 채널 거절은 C001과 영역 주소일 때만 알아본다", () => {
  expect(viewportUnsupported("C001 구독할 수 없는 주소입니다: /topic/canvases/4/viewports")).toBe(true);
  expect(viewportUnsupported("C001 보낼 수 없는 주소입니다: /app/canvases/4/viewport")).toBe(true);
  expect(viewportUnsupported("C001 구독할 수 없는 주소입니다: /topic/canvases/4/cursors")).toBe(false);
  expect(viewportUnsupported("K001 이 캔버스를 볼 권한이 없습니다.")).toBe(false);
  expect(viewportUnsupported(undefined)).toBe(false);
});

it("서버가 영역 채널을 거절하면 다시 붙을 때 영역을 구독 · 전송하지 않고 나머지는 그대로 구독한다", () => {
  const conn = connect();
  conn.sendViewport(rect(1));
  expect(Object.keys(stomp.subscribed)).toContain("/topic/canvases/c1/viewports");
  expect(sentViewports()).toEqual([1]);

  stomp.config.onStompError({ headers: { message: "C001 구독할 수 없는 주소입니다: /topic/canvases/c1/viewports" } });
  (stomp as unknown as { resetSubscriptions(): void }).resetSubscriptions();
  stomp.config.onConnect();  // 라이브러리가 다시 붙음
  expect(Object.keys(stomp.subscribed)).not.toContain("/topic/canvases/c1/viewports");
  expect(Object.keys(stomp.subscribed)).toEqual(expect.arrayContaining(["/topic/canvases/c1/events", "/topic/canvases/c1/cursors", "/topic/canvases/c1/presence"]));

  vi.advanceTimersByTime(VIEWPORT_INTERVAL_MS);
  conn.sendViewport(rect(2));
  conn.resendViewport();
  vi.advanceTimersByTime(VIEWPORT_INTERVAL_MS);
  expect(sentViewports()).toEqual([1]);
});

it("돋보기만 바뀌어도(#965) 같은 영역을 다시 보내고, 영역 · 돋보기가 모두 같으면 보내지 않는다", () => {
  const conn = connect();
  const bodies = () => stomp.published.filter((f) => f.destination === "/app/canvases/c1/viewport").map((f) => JSON.parse(f.body));
  conn.sendViewport(rect(10));
  vi.advanceTimersByTime(VIEWPORT_INTERVAL_MS);
  conn.sendViewport(rect(10, "card-1"));          // 돋보기를 켜고 카드를 비춤
  vi.advanceTimersByTime(VIEWPORT_INTERVAL_MS);
  conn.sendViewport(rect(10, "card-1"));          // 같은 값: 보내지 않음
  vi.advanceTimersByTime(VIEWPORT_INTERVAL_MS);
  conn.sendViewport(rect(10));                    // 끔
  vi.advanceTimersByTime(VIEWPORT_INTERVAL_MS);
  expect(bodies().map((b) => b.lens)).toEqual([null, { cardId: "card-1" }, null]);
  expect(bodies()[1]).toEqual({ x: 10, y: 0, width: 800, height: 600, lens: { cardId: "card-1" } });
});

