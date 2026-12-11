// 복제한 탭끼리 토큰 나누기(#933). 탭을 복제하면 sessionStorage가 함께 복사돼 두 탭이 같은 리프레시 토큰을 갖는다.
// 따로 재발급하면 서버가 1분 뒤 재사용(탈취)으로 보고 두 탭을 모두 끊으므로, 한 탭이 받은 새 토큰을 나머지도 쓴다.
// 같은 출처의 탭끼리만 통하는 BroadcastChannel을 쓰고, 로그인마다 다른 ID로 다른 계정의 탭과 섞이지 않게 한다.

/** `login`은 로그인 ID, `at`은 토큰을 받은 시각(같은 브라우저의 시계, 클수록 새것) */
export type TabMessage =
  | { type: "ask"; login: string; at: number }                                          // 더 새 토큰이 있으면 알려 달라(재발급 직전)
  | { type: "tokens"; login: string; at: number; access: string; refresh: string }      // 새 토큰
  | { type: "logout"; login: string };                                                  // 로그아웃 버튼으로 나감(서버가 이 로그인의 토큰을 모두 폐기)

let channel: BroadcastChannel | null = null;

/** 다른 탭의 메시지를 듣는다. 처음 한 번만 연다. 지원하지 않는 브라우저면 나누지 않고 탭마다 따로 재발급한다 */
export function listenTabs(handler: (message: TabMessage) => void) {
  if (channel || typeof BroadcastChannel === "undefined") return;
  channel = new BroadcastChannel("telescope-auth");
  channel.onmessage = (e: MessageEvent<TabMessage>) => handler(e.data);
}

/** 다른 탭에 보낸다(보낸 탭은 받지 않는다) */
export function postToTabs(message: TabMessage) {
  channel?.postMessage(message);
}
