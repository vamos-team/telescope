// 로그아웃 때 리프레시 토큰 서버 폐기(#859, backend api-spec 3.7).
// 로그아웃 버튼만 POST /auth/logout을 부르고, 실패해도 화면 로그아웃은 진행한다. 강퇴 · 만료 · local 모드는 부르지 않는다.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { useCanvas } from "../../stores/canvas";

let token: string | null = null;
let refresh: string | null = null;
let mode: "server" | "local" = "server";
vi.mock("../config", () => ({
  get SYNC_MODE() { return mode; }, FILING_SYNC_MODE: "local", API_BASE: "",
  accessToken: () => token,
  setAccessToken: (t: string | null, r: string | null = null) => { token = t; refresh = r; },
  refreshToken: () => refresh,
  dropRefreshToken: () => { refresh = null; },
  loginMark: () => null,
}));
vi.mock("../realtime", () => ({ connectCanvas: () => ({ close() {} }) }));

const ok = (value: unknown, status = 200) => Response.json({ data: value }, { status });
const fail = (status: number, code: string) => Response.json({ error: { code, message: code } }, { status });
const loginData = { accessToken: "jwt-user", tokenType: "Bearer", expiresIn: 3600,
  user: { id: 5, employeeNo: "U1", name: "회원", dept: null, job: null, role: "ADMIN", status: "APPROVED" } };

/** 로그인은 성공시키고, 로그아웃 요청은 `onLogout()`, 그 밖은 `answer()`가 정한 응답을 준다 */
function serve(answer: () => Promise<Response> | Response = () => ok([]), onLogout: () => Promise<Response> | Response = () => ok(null)) {
  const fetch = vi.fn(async (url: string) => {
    const u = String(url);
    return u.endsWith("/auth/login") ? ok(loginData) : u.endsWith("/auth/logout") ? onLogout() : answer();
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}
const logoutCalls = (fetch: ReturnType<typeof serve>) => fetch.mock.calls.filter(([u]) => String(u).endsWith("/auth/logout"));

beforeEach(() => { token = null; refresh = null; mode = "server"; sessionStorage.clear(); setActivePinia(createPinia()); });
afterEach(() => vi.unstubAllGlobals());

it("로그아웃 버튼은 리프레시 토큰으로 POST /auth/logout을 부르고 토큰을 지운다", async () => {
  const fetch = serve();
  const cv = useCanvas();
  await cv.signIn("U1", "password-1");
  refresh = "rt-1";

  await cv.logout(true);

  const calls = logoutCalls(fetch);
  expect(calls).toHaveLength(1);
  const init = calls[0][1] as RequestInit;
  expect(init.method).toBe("POST");
  expect(JSON.parse(String(init.body))).toEqual({ refreshToken: "rt-1" });
  expect(new Headers(init.headers).has("Authorization")).toBe(false);
  expect(init.keepalive).toBe(true);
  expect(cv.user).toBeNull();
  expect(token).toBeNull();
});

it.each([
  ["네트워크 오류", () => Promise.reject(new TypeError("Failed to fetch"))],
  ["서버 오류", () => fail(500, "C000")],
])("폐기 요청이 %s여도 화면 로그아웃은 진행하고 만료 안내를 띄우지 않는다", async (_name, onLogout) => {
  const fetch = serve(undefined, onLogout as () => Promise<Response>);
  const cv = useCanvas();
  await cv.signIn("U1", "password-1");
  refresh = "rt-1";

  await cv.logout(true);

  expect(logoutCalls(fetch)).toHaveLength(1);
  expect(cv.user).toBeNull();
  expect(token).toBeNull();
  expect(cv.authNotice).toBe("");
});

it("리프레시 토큰이 없으면 서버를 부르지 않고 로그아웃한다", async () => {
  const fetch = serve();
  const cv = useCanvas();
  await cv.signIn("U1", "password-1");

  await cv.logout(true);

  expect(logoutCalls(fetch)).toHaveLength(0);
  expect(cv.user).toBeNull();
  expect(token).toBeNull();
});

it.each([["강퇴 A009", 403, "A009"], ["만료 A003", 401, "A003"]])(
  "%s로 끊긴 로그아웃은 서버를 부르지 않고 토큰만 지운다", async (_name, status, code) => {
    let lost = false;
    const fetch = serve(() => lost ? fail(status, code) : ok([]));
    const cv = useCanvas();
    await cv.signIn("U1", "password-1");
    refresh = "rt-1";

    lost = true;
    await cv.loadPendingCount();
    await vi.waitFor(() => expect(cv.user).toBeNull());

    expect(logoutCalls(fetch)).toHaveLength(0);
    expect(token).toBeNull();
  });

it("새로고침 때 저장된 토큰이 만료면 서버를 부르지 않고 토큰만 지운다", async () => {
  const fetch = serve(() => fail(401, "A003"));
  token = "jwt-old"; refresh = "rt-1";

  await useCanvas().restoreUser();

  expect(logoutCalls(fetch)).toHaveLength(0);
  expect(token).toBeNull();
});

it("local 모드 로그아웃은 네트워크를 부르지 않는다", async () => {
  mode = "local";
  const fetch = serve();
  const cv = useCanvas();
  cv.login("1001");
  expect(cv.user).not.toBeNull();
  refresh = "rt-1";

  await cv.logout(true);

  expect(fetch).not.toHaveBeenCalled();
  expect(cv.user).toBeNull();
});

it("서버가 응답하지 않으면 5초 뒤 폐기 요청을 끊고, 그동안 화면 로그아웃은 기다리지 않는다", async () => {
  let signal: AbortSignal | undefined;
  let aborted = false;
  const fetch = vi.fn((url: string, init?: RequestInit) => {
    if (String(url).endsWith("/auth/login")) return Promise.resolve(ok(loginData));
    if (!String(url).endsWith("/auth/logout")) return Promise.resolve(ok([]));
    signal = init?.signal ?? undefined;
    // 실제 fetch처럼 signal이 끊기면 거절한다
    return new Promise<Response>((_, reject) => signal?.addEventListener("abort", () => { aborted = true; reject(signal?.reason); }));
  });
  vi.stubGlobal("fetch", fetch);
  const cv = useCanvas();
  await cv.signIn("U1", "password-1");
  refresh = "rt-1";
  vi.useFakeTimers();
  try {
    await cv.logout(true);
    expect(cv.user).toBeNull();
    expect(token).toBeNull();
    expect(signal).toBeDefined();
    expect(aborted).toBe(false);

    await vi.advanceTimersByTimeAsync(4999);
    expect(aborted).toBe(false);
    await vi.advanceTimersByTimeAsync(1);
    expect(aborted).toBe(true);
    expect(cv.authNotice).toBe("");
  } finally { vi.useRealTimers(); }
});
