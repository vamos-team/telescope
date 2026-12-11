// 리프레시 토큰으로 로그인 유지(#858, backend api-spec 3.7): 만료(A003)되면 한 번만 재발급받아 원래 요청을 다시 보낸다.
// 서버는 실제처럼 흉내 낸다: 액세스 토큰은 `valid`만 통과하고, 리프레시 토큰은 한 번 쓰면 폐기된다.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { useCanvas } from "../../stores/canvas";
import { accessToken, refreshToken, setAccessToken } from "../config";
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
afterEach(() => vi.unstubAllGlobals());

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

  onRefresh = null;
  await expect(fetchMembers()).resolves.toEqual([]);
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
