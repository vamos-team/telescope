// 리프레시 토큰으로 로그인 유지(#858, backend api-spec 3.7): 만료(A003)되면 한 번만 재발급받아 원래 요청을 다시 보낸다.
// 응답을 못 받으면 한 번 더 보내고, 복제한 탭끼리는 새 토큰과 로그아웃을 나눈다(#933).
// 서버는 실제처럼 흉내 낸다: 액세스 토큰은 `valid`만 통과하고, 리프레시 토큰은 한 번 쓰면 폐기된다.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { useCanvas } from "../../stores/canvas";
import { accessToken, loginMark, refreshToken, setAccessToken } from "../config";
import { ACCOUNT_REMOVED_MESSAGE, AUTH_LOST_MESSAGE, SESSION_EXPIRED_MESSAGE, fetchMembers, onAuthLost } from "../http";
import { connectCanvas } from "../realtime";

vi.mock("../config", async (original) => ({ ...await original<typeof import("../config")>(), SYNC_MODE: "server", FILING_SYNC_MODE: "local", API_BASE: "", wsUrl: () => "ws://test/ws" }));
let stomp: { config: Record<string, any>; connectHeaders: Record<string, string>; deactivate: ReturnType<typeof vi.fn> };
vi.mock("@stomp/stompjs", () => ({
  Client: class {
    connectHeaders: Record<string, string> = {};
    deactivate = vi.fn(async () => {});
    constructor(public config: Record<string, any>) { stomp = this as never; }
    activate() {}
  },
}));

const ok = (value: unknown) => Response.json({ data: value });
const fail = (status: number, code: string) => Response.json({ error: { code, message: code } }, { status });
const user = { id: 5, employeeNo: "U1", name: "회원", dept: null, job: null, role: "ADMIN", status: "APPROVED" };

let valid = "";        // 지금 통과하는 액세스 토큰
let live = "";         // 아직 안 쓴 리프레시 토큰
let issued = 0;
let onRefresh: (() => Promise<Response> | Response) | null = null;  // 재발급 응답을 바꿔 끼움
const issue = () => { issued++; valid = `at-${issued}`; live = `rt-${issued}`; return { accessToken: valid, tokenType: "Bearer", expiresIn: 3600, refreshToken: live, refreshExpiresIn: 1209600, user }; };
const fetchMock = vi.fn(async (url: string, init?: RequestInit): Promise<Response> => {
  const body = init?.body ? JSON.parse(String(init.body)) : null;
  if (url.endsWith("/auth/login")) return ok(issue());
  if (url.endsWith("/auth/logout")) return ok(null);
  if (url.endsWith("/auth/refresh")) {
    if (onRefresh) return onRefresh();
    return body.refreshToken === live ? ok(issue()) : fail(401, "A011");
  }
  if (new Headers(init?.headers).get("Authorization") !== `Bearer ${valid}`) return fail(401, "A003");
  return ok(url.endsWith("/users/me") ? user : []);
});
const callsTo = (path: string) => fetchMock.mock.calls.filter(([u]) => u.endsWith(path));
const expire = () => { valid = "none"; };

beforeEach(() => {
  valid = live = ""; issued = 0; onRefresh = null;
  fetchMock.mockClear(); vi.stubGlobal("fetch", fetchMock);
  sessionStorage.clear(); onAuthLost(null); setActivePinia(createPinia());
});
const tabs: BroadcastChannel[] = [];
afterEach(() => { vi.unstubAllGlobals(); for (const ch of tabs.splice(0)) ch.close(); });

async function signedIn() {
  const cv = useCanvas();
  await cv.signIn("U1", "password-1");
  return cv;
}

it("로그인하면 두 토큰을 저장하고, 로그아웃하면 서버에서 폐기한 뒤 둘 다 지운다", async () => {
  const cv = await signedIn();
  expect([accessToken(), refreshToken()]).toEqual(["at-1", "rt-1"]);

  await cv.logout(true);

  expect(JSON.parse(String(callsTo("/auth/logout")[0][1]!.body))).toEqual({ refreshToken: "rt-1" });
  expect([accessToken(), refreshToken()]).toEqual([null, null]);
});

it("동시에 만료된 요청 여러 개가 재발급 한 번으로 모두 성공하고 로그인이 유지된다", async () => {
  const cv = await signedIn();
  expire();

  const results = await Promise.all([fetchMembers(), fetchMembers(), fetchMembers()]);

  expect(results).toEqual([[], [], []]);
  const calls = callsTo("/auth/refresh");
  expect(calls).toHaveLength(1);
  expect(new Headers(calls[0][1]!.headers).has("Authorization")).toBe(false);
  expect([accessToken(), refreshToken()]).toEqual(["at-2", "rt-2"]);
  expect(cv.user).not.toBeNull();

  expire();  // 다음 만료 때는 새로 받은 리프레시 토큰을 쓴다
  await fetchMembers();
  expect([accessToken(), refreshToken()]).toEqual(["at-3", "rt-3"]);
});

it("재발급이 끝난 뒤 늦게 온 만료 응답은 또 재발급하지 않고 새 토큰으로 다시 보낸다", async () => {
  await signedIn();
  let late!: (r: Response) => void;
  fetchMock.mockImplementationOnce(() => new Promise<Response>((r) => { late = r; }));
  const slow = fetchMembers();
  expire();
  await fetchMembers();

  late(fail(401, "A003"));

  await expect(slow).resolves.toEqual([]);
  expect(callsTo("/auth/refresh")).toHaveLength(1);
});

it("새 토큰도 만료로 거절되면 더 되풀이하지 않고 로그아웃한다", async () => {
  const cv = await signedIn();
  expire();
  onRefresh = () => { const r = issue(); expire(); return ok(r); };

  await expect(fetchMembers()).rejects.toMatchObject({ status: 401 });
  await vi.waitFor(() => expect(cv.user).toBeNull());

  expect(callsTo("/auth/refresh")).toHaveLength(1);
  expect(cv.authNotice).toBe(SESSION_EXPIRED_MESSAGE);
});

it.each([
  [401, "A011", SESSION_EXPIRED_MESSAGE], [403, "A007", AUTH_LOST_MESSAGE.pending],
  [403, "A008", AUTH_LOST_MESSAGE.rejected], [403, "A009", ACCOUNT_REMOVED_MESSAGE],
])("재발급이 %s %s로 거절되면 로그아웃하고 사유를 알린다", async (status, code, notice) => {
  const cv = await signedIn();
  expire();
  onRefresh = () => fail(status, code);

  await Promise.all([fetchMembers().catch(() => null), fetchMembers().catch(() => null)]);
  await vi.waitFor(() => expect(cv.user).toBeNull());

  expect(callsTo("/auth/refresh")).toHaveLength(1);
  expect(callsTo("/auth/logout")).toHaveLength(0);
  expect([accessToken(), refreshToken()]).toEqual([null, null]);
  expect(cv.authNotice).toBe(notice);
});

it.each([
  ["네트워크 오류", () => Promise.reject(new TypeError("Failed to fetch"))],
  ["서버 장애", () => new Response("<html>", { status: 502 })],
])("재발급 중 %s면 로그인을 유지하고 다음 요청 때 다시 시도한다", async (_name, broken) => {
  const cv = await signedIn();
  expire();
  onRefresh = broken as () => Promise<Response>;

  await expect(fetchMembers()).rejects.toMatchObject({ status: 0 });  // 저장 대기열이 다시 보내는 오류
  expect(cv.user).not.toBeNull();
  expect(refreshToken()).toBe("rt-1");

  expect(callsTo("/auth/refresh")).toHaveLength(2);  // 바로 한 번 더 시도하고 멈춘다(#933)

  onRefresh = null;
  await expect(fetchMembers()).resolves.toEqual([]);
});

it("재발급 응답을 못 받으면 같은 토큰으로 스스로 한 번 더 보내 로그인을 이어 간다", async () => {
  const cv = await signedIn();
  expire();
  let lost = false;
  onRefresh = () => { if (lost) return ok(issue()); lost = true; return Promise.reject(new TypeError("Failed to fetch")); };

  await expect(fetchMembers()).resolves.toEqual([]);

  expect(callsTo("/auth/refresh").map(([, i]) => JSON.parse(String(i!.body)).refreshToken)).toEqual(["rt-1", "rt-1"]);
  expect(refreshToken()).toBe("rt-2");
  expect(cv.user).not.toBeNull();
});

it("다시 시도하기 전에 로그아웃하면 재발급을 또 부르지 않는다", async () => {
  const cv = await signedIn();
  expire();
  onRefresh = () => Promise.reject(new TypeError("Failed to fetch"));
  const pending = fetchMembers().catch(() => null);
  await vi.waitFor(() => expect(callsTo("/auth/refresh")).toHaveLength(1));

  await cv.logout(true);
  await pending;

  expect(callsTo("/auth/refresh")).toHaveLength(1);
});

// ---------- 복제한 탭(#933): 같은 브라우저의 다른 탭을 BroadcastChannel 하나로 흉내 낸다 ----------
/** 다른 탭. `answer`가 있으면 묻는 말(ask)에 답한다 */
function otherTab(answer?: (m: any) => unknown) {
  const ch = new BroadcastChannel("telescope-auth"), heard: any[] = [];
  ch.onmessage = (e) => { heard.push(e.data); const reply = e.data.type === "ask" && answer?.(e.data); if (reply) ch.postMessage(reply); };
  tabs.push(ch);
  return { heard, post: (m: unknown) => ch.postMessage(m) };
}
const tokensFrom = (login: string, at: number) => { const r = issue(); return { type: "tokens", login, at, access: r.accessToken, refresh: r.refreshToken }; };

it("재발급받으면 같은 로그인의 다른 탭에 새 토큰을 나눈다", async () => {
  const tab = otherTab();
  await signedIn();
  const { login, at } = loginMark()!;
  expire();

  await fetchMembers();

  await vi.waitFor(() => expect(tab.heard.at(-1)).toMatchObject({ type: "tokens", login, access: "at-2", refresh: "rt-2" }));
  expect(tab.heard.at(-1).at).toBeGreaterThan(at);
  expect(loginMark()!.login).toBe(login);
});

it("다른 탭이 나눈 새 토큰을 쓰고, 예전 토큰으로 보낸 요청이 늦게 거절돼도 재발급하지 않는다", async () => {
  const tab = otherTab();
  const cv = await signedIn();
  let late!: (r: Response) => void;
  fetchMock.mockImplementationOnce(() => new Promise<Response>((r) => { late = r; }));
  const slow = fetchMembers();
  const { login, at } = loginMark()!;

  tab.post(tokensFrom(login, at + 1));
  await vi.waitFor(() => expect(refreshToken()).toBe("rt-2"));
  late(fail(401, "A003"));

  await expect(slow).resolves.toEqual([]);
  expect(callsTo("/auth/refresh")).toHaveLength(0);
  expect(cv.user).not.toBeNull();
});

it("나눈 토큰을 놓쳤으면 재발급 직전에 물어 받아 쓴다", async () => {
  await signedIn();
  const { login } = loginMark()!;
  expire();
  otherTab((m) => m.login === login && tokensFrom(login, m.at + 1));

  await expect(fetchMembers()).resolves.toEqual([]);

  expect(callsTo("/auth/refresh")).toHaveLength(0);
  expect([accessToken(), refreshToken()]).toEqual(["at-2", "rt-2"]);
});

it("따로 로그인한 탭이나 더 오래된 토큰은 받지 않는다", async () => {
  const tab = otherTab();
  await signedIn();
  const { login, at } = loginMark()!;

  tab.post({ type: "tokens", login: "other", at: at + 100, access: "x", refresh: "x" });
  tab.post({ type: "tokens", login, at: at - 1, access: "old", refresh: "old" });
  tab.post({ type: "logout", login: "other" });
  tab.post({ type: "ask", login, at: at - 1 });  // 앞의 것들이 처리된 뒤 답이 온다

  await vi.waitFor(() => expect(tab.heard.at(-1)).toMatchObject({ type: "tokens", refresh: "rt-1" }));
  expect([accessToken(), refreshToken()]).toEqual(["at-1", "rt-1"]);
});

it("재발급 응답을 기다리는 사이 다른 탭의 토큰을 받으면, 받은 응답을 서버에서 폐기하지 않고 버린다", async () => {
  const tab = otherTab();
  const cv = await signedIn();
  const { login, at } = loginMark()!;
  expire();
  let answer!: (r: Response) => void;
  onRefresh = () => new Promise<Response>((r) => { answer = r; });
  const pending = fetchMembers();
  await vi.waitFor(() => expect(callsTo("/auth/refresh")).toHaveLength(1));
  const mine = issue();
  tab.post(tokensFrom(login, at + 1));
  await vi.waitFor(() => expect(refreshToken()).toBe("rt-3"));

  answer(ok(mine));

  await expect(pending).resolves.toEqual([]);
  expect(refreshToken()).toBe("rt-3");
  expect(callsTo("/auth/logout")).toHaveLength(0);  // 폐기하면 같은 로그인의 토큰이 모두 끊긴다(#920)
  expect(cv.user).not.toBeNull();
});

it("로그아웃 버튼은 복제한 탭에 알리고, 알림을 받은 탭은 서버를 부르지 않고 로그아웃한다", async () => {
  const tab = otherTab();
  const cv = await signedIn();
  const { login } = loginMark()!;
  await cv.logout(true);
  await vi.waitFor(() => expect(tab.heard).toContainEqual({ type: "logout", login }));

  await cv.signIn("U1", "password-1");
  fetchMock.mockClear();
  tab.post({ type: "logout", login: loginMark()!.login });
  await vi.waitFor(() => expect(cv.user).toBeNull());

  expect(callsTo("/auth/logout")).toHaveLength(0);
  expect([accessToken(), refreshToken(), loginMark()]).toEqual([null, null, null]);
  expect(cv.authNotice).toBe(AUTH_LOST_MESSAGE.otherTab);
});

it("재발급을 기다리는 사이 로그아웃하면 새 토큰을 저장하지 않고 서버에서 폐기한다", async () => {
  const cv = await signedIn();
  expire();
  let answer!: (r: Response) => void;
  onRefresh = () => new Promise<Response>((r) => { answer = r; });
  const pending = fetchMembers().catch(() => null);
  await vi.waitFor(() => expect(callsTo("/auth/refresh")).toHaveLength(1));

  await cv.logout(true);
  answer(ok(issue()));
  await pending;

  expect([accessToken(), refreshToken()]).toEqual([null, null]);
  expect(callsTo("/auth/logout").map(([, i]) => JSON.parse(String(i!.body)).refreshToken)).toEqual(["rt-1", "rt-2"]);
  expect(cv.authNotice).toBe("");
});

it("로그아웃하며 저장하는 중에 재발급되면 새 리프레시 토큰을 폐기한다", async () => {
  const cv = await signedIn();
  expire();
  vi.spyOn(cv, "flush").mockImplementation(async () => { await fetchMembers(); });

  await cv.logout(true);

  expect(callsTo("/auth/logout").map(([, i]) => JSON.parse(String(i!.body)).refreshToken)).toEqual(["rt-2"]);
});

it("새로고침 때 만료됐으면 재발급받아 그대로 들어간다", async () => {
  issue(); setAccessToken(valid, live); expire();
  const cv = useCanvas();

  await cv.restoreUser();

  expect(cv.user?.id).toBe(5);
  expect(cv.restoring).toBe(false);
  expect([accessToken(), refreshToken()]).toEqual(["at-2", "rt-2"]);
});

it("새로고침 때 재발급도 거절되면 두 토큰을 지우고 사유를 알린다", async () => {
  issue(); setAccessToken(valid, "rt-used"); expire();
  const cv = useCanvas();

  await cv.restoreUser();

  expect(cv.user).toBeNull();
  expect([accessToken(), refreshToken()]).toEqual([null, null]);
  expect(cv.authNotice).toBe(SESSION_EXPIRED_MESSAGE);
});

const handlers = { onEvents() {}, onCursor() {}, onViewport() {}, onPresence() {}, onPresenceSnapshot() {}, onNotice() {}, onConnected() {}, onDisconnected() {} };
async function rejectedConnection() {
  connectCanvas("c1", handlers);
  await stomp.config.beforeConnect();
  expire();
  stomp.config.onStompError({ headers: { message: "A003 인증이 만료되었습니다." }, body: "" });
}

it("실시간 연결이 만료로 거절되면 재발급을 기다렸다가 새 토큰으로 다시 붙는다", async () => {
  const cv = await signedIn();
  await rejectedConnection();

  await stomp.config.beforeConnect();

  expect(stomp.connectHeaders.Authorization).toBe("Bearer at-2");
  expect(stomp.deactivate).not.toHaveBeenCalled();
  expect(cv.user).not.toBeNull();
});

it("실시간 연결의 재발급이 거절되면 멈추고 로그아웃하며, 서버에 닿지 않은 것이면 계속 다시 붙는다", async () => {
  const cv = await signedIn();
  onRefresh = () => fail(503, "C000");
  await rejectedConnection();
  await stomp.config.beforeConnect();
  expect(stomp.deactivate).not.toHaveBeenCalled();
  expect(cv.user).not.toBeNull();

  onRefresh = () => fail(401, "A011");
  stomp.config.onStompError({ headers: { message: "A003 인증이 만료되었습니다." }, body: "" });
  await vi.waitFor(() => expect(cv.user).toBeNull());
  expect(stomp.deactivate).toHaveBeenCalled();
  expect(cv.authNotice).toBe(SESSION_EXPIRED_MESSAGE);
});
