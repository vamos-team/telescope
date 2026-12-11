// 사용 중 로그인 만료(#546): 토큰을 붙인 요청이 401(만료 A003 · 무효 A002)을 받으면 한 번만 로그아웃하고 로그인 화면에 안내한다.
// 강퇴(A009) · 로그인 실패(A001) · 그 사이 바뀐 토큰은 이 처리를 타지 않는다.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { useCanvas } from "../../stores/canvas";
import { ACCOUNT_REMOVED_MESSAGE, SESSION_EXPIRED_MESSAGE, fetchMembers } from "../http";

let token: string | null = null;
vi.mock("../config", () => ({
  SYNC_MODE: "server", FILING_SYNC_MODE: "local", API_BASE: "",
  accessToken: () => token,
  setAccessToken: (t: string | null) => { token = t; },
  refreshToken: () => null,
}));
vi.mock("../realtime", () => ({ connectCanvas: () => ({ close() {} }) }));

const ok = (value: unknown, status = 200) => Response.json({ data: value }, { status });
const fail = (status: number, code: string, message: string) => Response.json({ error: { code, message } }, { status });
const loginData = { accessToken: "jwt-user", tokenType: "Bearer", expiresIn: 3600,
  user: { id: 5, employeeNo: "U1", name: "회원", dept: null, job: null, role: "ADMIN", status: "APPROVED" } };

/** 로그인은 성공시키고, 그 밖의 요청은 `answer()`가 정한 응답을 준다 */
function serve(answer: () => Response) {
  const fetch = vi.fn(async (url: string) => String(url).endsWith("/auth/login") ? ok(loginData) : answer());
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

beforeEach(() => { token = null; sessionStorage.clear(); setActivePinia(createPinia()); });
afterEach(() => vi.unstubAllGlobals());

it.each([["A003", "인증이 만료되었습니다."], ["A002", "인증이 필요합니다."]])(
  "사용 중에 401 %s를 받으면 로그아웃하고 로그인 만료 안내를 남긴다", async (code, message) => {
    let expired = false;
    serve(() => expired ? fail(401, code, message) : ok([]));
    const cv = useCanvas();
    await cv.signIn("U1", "password-1");
    expect(cv.user).not.toBeNull();

    expired = true;
    await cv.loadPendingCount();  // 어떤 API든 401이면 같다
    await vi.waitFor(() => expect(cv.user).toBeNull());

    expect(token).toBeNull();
    expect(cv.authNotice).toBe(SESSION_EXPIRED_MESSAGE);
  });

it("여러 요청이 한꺼번에 401이어도 로그아웃은 한 번만 하고, 다시 로그인하면 안내를 지운다", async () => {
  let expired = false;
  serve(() => expired ? fail(401, "A003", "인증이 만료되었습니다.") : ok([]));
  const cv = useCanvas();
  await cv.signIn("U1", "password-1");
  const logout = vi.spyOn(cv, "logout");

  expired = true;
  await Promise.all([fetchMembers().catch(() => null), fetchMembers().catch(() => null), cv.loadPendingCount()]);
  await vi.waitFor(() => expect(cv.user).toBeNull());

  expect(logout).toHaveBeenCalledTimes(1);
  expired = false;
  await cv.signIn("U1", "password-1");
  expect(cv.authNotice).toBe("");
  expect(cv.user).not.toBeNull();
});

it("강퇴(A009)는 강퇴 안내를, 401이 아닌 오류(403 A004 등)는 로그아웃하지 않는다", async () => {
  let answer = () => fail(403, "A004", "권한이 없습니다.");
  serve(() => answer());
  const cv = useCanvas();
  await cv.signIn("U1", "password-1");

  await cv.loadPendingCount();
  expect(cv.user).not.toBeNull();
  expect(token).toBe("jwt-user");

  answer = () => fail(403, "A009", "이용이 중지된 계정입니다.");
  await cv.loadPendingCount();
  await vi.waitFor(() => expect(cv.user).toBeNull());
  expect(cv.authNotice).toBe(ACCOUNT_REMOVED_MESSAGE);
});

it("토큰 없이 보낸 로그인 실패(401 A001)는 로그아웃 처리를 타지 않는다", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => fail(401, "A001", "사번 또는 비밀번호가 올바르지 않습니다.")));
  const cv = useCanvas();

  await expect(cv.signIn("U1", "wrong-pw")).rejects.toBeTruthy();

  expect(cv.authNotice).toBe("");
});

it("응답을 기다리는 사이 토큰이 바뀌면(다시 로그인) 늦게 온 401로 새 로그인을 끊지 않는다", async () => {
  let answerLate!: (r: Response) => void;
  serve(() => ok([]));
  const cv = useCanvas();
  await cv.signIn("U1", "password-1");
  vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((r) => { answerLate = r; })));

  const pending = fetchMembers().catch(() => null);
  token = "jwt-new";  // 그 사이 새 토큰을 받음
  answerLate(fail(401, "A003", "인증이 만료되었습니다."));
  await pending;

  expect(cv.user).not.toBeNull();
  expect(token).toBe("jwt-new");
  expect(cv.authNotice).toBe("");
});

it("새로고침 때 저장된 토큰이 만료면 토큰을 지우고 로그인 만료 안내를 남긴다", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => fail(401, "A003", "인증이 만료되었습니다.")));
  token = "jwt-old";
  const cv = useCanvas();

  await cv.restoreUser();

  expect(cv.user).toBeNull();
  expect(token).toBeNull();
  expect(cv.authNotice).toBe(SESSION_EXPIRED_MESSAGE);
});
