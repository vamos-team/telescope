// 캔버스 실시간 연결(WebSocket + STOMP). 규약: docs/backend/api-spec.md 5.5·5.6
// - CONNECT 헤더로 토큰을 보낸다(주소에 넣지 않음). 하트비트 10초.
// - 끊기면 라이브러리가 다시 연결하고, 연결될 때마다 다시 구독한 뒤 onConnected로 알린다(화면은 캔버스를 다시 조회).
// - 커서는 많아야 50ms에 한 번만 보낸다(서버도 그보다 잦으면 버림).
// - 보고 있는 영역(#636)은 바뀔 때만 많아야 100ms에 한 번 보내고, 사이에 바뀐 마지막 값은 간격이 지나면 보낸다(멈춘 위치가 늘 도착).
//   돋보기 상태(#965)를 함께 실어, 영역이 그대로여도 돋보기가 바뀌면 보낸다.
//   (다시) 연결되면 마지막 영역을 다시 보낸다. 다른 사람이 들어오면 화면이 resendViewport로 다시 보낸다.
//   영역 채널이 없는 서버(#636 전)는 그 주소를 C001로 거절하고 연결을 끊는다. 그러면 이 연결에서는 영역을 쓰지 않고
//   다시 붙는다(한 번만 끊기고, 따라가기는 커서 기준으로 동작).
// - 서버가 만료(ERROR 프레임 메시지 앞의 A003)로 거절하면 토큰을 재발급받아 다시 붙고(#858), 무효 · 강퇴(A002 · A009)나 재발급 실패면 HTTP와 같이 로그아웃하고 다시 붙지 않는다(#546).
import { Client, type IMessage } from "@stomp/stompjs";
import { accessToken, wsUrl } from "./config";
import { authLostReason, notifyAuthLost, renewalSettled, renewToken, type AuthLostReason } from "./http";
import type { CanvasNotice, CursorMessage, EventsMessage, PresenceMessage, SharedViewport, UserRef, ViewportMessage } from "./protocol";
import { sameShared } from "./viewportSync";

export interface RealtimeHandlers {
  onEvents(message: EventsMessage): void;
  onCursor(message: CursorMessage): void;
  onViewport(message: ViewportMessage): void;
  onPresence(message: PresenceMessage): void;
  onPresenceSnapshot(users: UserRef[]): void;
  onNotice(notice: CanvasNotice): void;
  /** (다시) 연결되고 구독을 마쳤을 때. 놓친 변경이 있을 수 있으므로 캔버스를 다시 조회한다. */
  onConnected(): void;
  /** 연결이 끊겼을 때(다시 연결을 시도한다). */
  onDisconnected(): void;
}

export interface RealtimeConnection {
  /** 내 커서 위치(캔버스 좌표)를 보낸다. 50ms보다 잦으면 버린다. */
  sendCursor(x: number, y: number): void;
  /** 내가 보고 있는 영역(캔버스 좌표)과 돋보기 상태(#965)를 보낸다. 마지막으로 보낸 값과 같으면(영역 · 돋보기 모두) 보내지 않는다. */
  sendViewport(rect: SharedViewport): void;
  /** 마지막 영역을 같은 값이어도 다시 보낸다(새로 들어온 사람이 내 화면을 알 수 있게). */
  resendViewport(): void;
  /** 연결을 닫는다(캔버스를 닫을 때). */
  close(): void;
}

const CURSOR_INTERVAL_MS = 50;
/** 영역 보내기 간격. 서버 제한(50ms)보다 넉넉히 두어 네트워크 흔들림에 마지막 값이 버려지지 않게 한다 */
export const VIEWPORT_INTERVAL_MS = 100;

/** 서버가 영역 채널 주소(구독 `/viewports` · 보내기 `/viewport`)를 모른다는 C001 거절인지. #636 전 서버와 섞여 있을 때 */
export function viewportUnsupported(message: string | undefined): boolean {
  return /^C001 .*\/viewports?$/.test(message?.trim() ?? "");
}

/** STOMP ERROR 프레임 메시지(`"A003 로그인이 만료되었습니다…"`)의 앞 코드로 로그인이 끊긴 이유를 고른다. 인증 오류가 아니면 null */
export function stompAuthLostReason(message: string | undefined): AuthLostReason | null {
  const code = /^(A\d{3})\b/.exec(message ?? "")?.[1];
  if (code === "A009") return "removed";
  return code === "A002" || code === "A003" ? "expired" : null;
}

/** 캔버스 하나의 실시간 연결을 연다. */
export function connectCanvas(canvasId: string, handlers: RealtimeHandlers): RealtimeConnection {
  const json = <T>(m: IMessage) => JSON.parse(m.body) as T;
  let lastCursor = 0;
  /** 화면의 지금 영역(아직 안 보냈을 수 있음) · 마지막으로 보낸 영역 · 보낸 시각 · 미뤄 둔 전송 · 같은 값이어도 다음에 보낼지 */
  let viewport: SharedViewport | null = null;
  let sentViewport: SharedViewport | null = null;
  let lastViewportAt = 0;
  let viewportTimer: ReturnType<typeof setTimeout> | null = null;
  let forceViewport = false;
  /** 서버가 영역 채널을 지원하는지. 거절당하면 끄고 다시 붙는다 */
  let viewportChannel = true;
  /** 지금 영역을 보낸다. 간격 안이면 남은 시간 뒤로 한 번만 미루고, 그때의 최신 값을 보낸다 */
  const flushViewport = () => {
    if (viewportTimer) { clearTimeout(viewportTimer); viewportTimer = null; }
    if (!viewportChannel || !viewport || !client.connected || (!forceViewport && sameShared(viewport, sentViewport))) return;
    const wait = lastViewportAt + VIEWPORT_INTERVAL_MS - Date.now();
    if (wait > 0) { viewportTimer = setTimeout(flushViewport, wait); return; }
    lastViewportAt = Date.now();
    sentViewport = viewport;
    forceViewport = false;
    client.publish({ destination: `/app/canvases/${canvasId}/viewport`, body: JSON.stringify(viewport) });
  };
  /** 마지막 CONNECT에 보낸 토큰. 거절됐을 때 지금 토큰과 같은지 본다 */
  let sentToken: string | null = null;
  const client = new Client({
    brokerURL: wsUrl(),
    reconnectDelay: 3000,
    heartbeatIncoming: 10_000,
    heartbeatOutgoing: 10_000,
    beforeConnect: async () => {
      await renewalSettled();
      sentToken = accessToken();
      client.connectHeaders = sentToken ? { Authorization: `Bearer ${sentToken}` } : {};
    },
    onConnect: () => {
      const topic = `/topic/canvases/${canvasId}`;
      client.subscribe(`${topic}/events`, (m) => handlers.onEvents(json(m)));
      client.subscribe(`${topic}/cursors`, (m) => handlers.onCursor(json(m)));
      if (viewportChannel) client.subscribe(`${topic}/viewports`, (m) => handlers.onViewport(json(m)));
      client.subscribe(`${topic}/presence`, (m) => handlers.onPresence(json(m)));
      client.subscribe(`/app/canvases/${canvasId}/presence`, (m) => handlers.onPresenceSnapshot(json<{ users: UserRef[] }>(m).users));
      client.subscribe("/user/queue/canvases", (m) => handlers.onNotice(json(m)));
      handlers.onConnected();
      forceViewport = true;
      flushViewport();  // 끊긴 동안 다른 사람이 들어왔을 수 있어 지금 영역을 다시 알린다
    },
    onWebSocketClose: () => handlers.onDisconnected(),
    // 만료(A003)면 토큰을 재발급받고, 라이브러리가 다시 붙을 때 새 토큰을 쓴다(#858). 서버에 닿지 않으면 다음 연결 때 다시 시도한다.
    // 재발급이 안 되거나 무효 · 강퇴면 다시 붙어도 계속 거절되므로(3초마다) 로그아웃하고 멈춘다. 그 사이 새로 로그인했으면 새 토큰으로 다시 붙는다
    onStompError: (frame) => {
      if (viewportUnsupported(frame.headers.message)) { viewportChannel = false; return; }  // 라이브러리가 다시 붙을 때 영역 없이 구독
      const reason = stompAuthLostReason(frame.headers.message);
      if (!reason) return;
      const sent = sentToken;
      const lost = (why: AuthLostReason) => { if (notifyAuthLost(sent, why)) void client.deactivate(); };
      if (!sent || !frame.headers.message?.startsWith("A003")) return lost(reason);
      renewToken(sent).then(
        (renewed) => { if (!renewed) lost(reason); },
        (err) => { const why = authLostReason(err); if (why) lost(why); },
      );
    },
  });
  client.activate();
  return {
    sendCursor(x, y) {
      const now = Date.now();
      if (!client.connected || now - lastCursor < CURSOR_INTERVAL_MS) return;
      lastCursor = now;
      client.publish({ destination: `/app/canvases/${canvasId}/cursor`, body: JSON.stringify({ x, y }) });
    },
    sendViewport(rect) {
      viewport = rect;
      // 간격 안이면 마지막 값만 남겨 두었다가 보낸다(이미 예약돼 있으면 그 예약이 최신 값을 보낸다)
      if (!viewportTimer) flushViewport();
    },
    resendViewport() {
      forceViewport = true;
      if (!viewportTimer) flushViewport();
    },
    close() {
      if (viewportTimer) clearTimeout(viewportTimer);
      void client.deactivate();
    },
  };
}
