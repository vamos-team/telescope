// 회원 관리(관리자, #230 · #517): 목록 · 승인 · 거절 · 강퇴 API 호출, 관리자 역할을 화면 사용자에 담는지,
// 거절 · 강퇴 계정의 로그인 안내와 사용 중 강퇴(A009)되면 로그아웃하는지 본다.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { useCanvas } from "../../stores/canvas";
import { ACCOUNT_REMOVED_MESSAGE, approveMember, authErrorMessage, fetchMembers, rejectMember, removeMember } from "../http";

let token: string | null = null;
vi.mock("../config", () => ({
  SYNC_MODE: "server", FILING_SYNC_MODE: "local", API_BASE: "",
  accessToken: () => token,
  setAccessToken: (t: string | null) => { token = t; },
  refreshToken: () => null,
}));
vi.mock("../realtime", () => ({ connectCanvas: () => ({ close() {} }) }));

const member = { id: 9, employeeNo: "E3001", name: "대기", dept: null, job: null, role: "USER", status: "PENDING", createdAt: "2026-11-30T14:05:00" };
const ok = (value: unknown, status = 200) => Response.json({ data: value }, { status });
const fail = (status: number, code: string, message: string) => Response.json({ error: { code, message } }, { status });

beforeEach(() => { token = "jwt-admin"; sessionStorage.clear(); setActivePinia(createPinia()); });
afterEach(() => vi.unstubAllGlobals());

it("회원 목록은 토큰을 붙여 GET /users/members로, 상태를 주면 쿼리로 보낸다", async () => {
  const fetch = vi.fn(async (_url: string, _init: RequestInit) => ok([member]));
  vi.stubGlobal("fetch", fetch);

  expect(await fetchMembers()).toEqual([member]);
  await fetchMembers("PENDING");

  expect(fetch.mock.calls.map(([u]) => u)).toEqual(["/api/v1/users/members", "/api/v1/users/members?status=PENDING"]);
  expect(fetch.mock.calls[0][1].method).toBe("GET");
  expect((fetch.mock.calls[0][1].headers as Record<string, string>).Authorization).toBe("Bearer jwt-admin");
});

it("승인은 POST /users/{id}/approve이고 승인된 회원을 돌려준다", async () => {
  const fetch = vi.fn(async (_url: string, _init: RequestInit) => ok({ ...member, status: "APPROVED" }));
  vi.stubGlobal("fetch", fetch);

  const approved = await approveMember(9);

  expect(fetch.mock.calls[0][0]).toBe("/api/v1/users/9/approve");
  expect(fetch.mock.calls[0][1].method).toBe("POST");
  expect(approved.status).toBe("APPROVED");
});

it("관리자가 아니면 403 A004를 그대로 오류로 받는다", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => fail(403, "A004", "권한이 없습니다.")));

  const err = await fetchMembers().catch((e) => e);

  expect(err.code).toBe("A004");
  expect(authErrorMessage(err)).toBe("권한이 없습니다.");
});

it("서버 로그인 사용자의 역할을 담고, 관리자는 승인 대기 인원을 세며 로그아웃하면 비운다", async () => {
  vi.stubGlobal("fetch", vi.fn(async (url: string) => String(url).includes("/users/members?status=PENDING")
    ? ok([member, { ...member, id: 10 }])
    : ok({ accessToken: "jwt-admin", tokenType: "Bearer", expiresIn: 3600,
        user: { id: 1, employeeNo: "A1", name: "관리자", dept: null, job: null, role: "ADMIN", status: "APPROVED" } })));
  const cv = useCanvas();

  await cv.signIn("A1", "password-1");
  expect(cv.user?.role).toBe("ADMIN");
  await cv.loadPendingCount();
  expect(cv.pendingMembers).toBe(2);

  cv.homePage = "members";
  await cv.logout();
  expect(cv.homePage).toBe("pages");  // 다음 사람이 로그인하면 페이지 목록부터
  expect(cv.pendingMembers).toBeNull();
});

it("승인 대기 인원을 세지 못하면(관리자 아님 등) 숫자를 비운다", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => fail(403, "A004", "권한이 없습니다.")));
  const cv = useCanvas();
  cv.pendingMembers = 3;

  await cv.loadPendingCount();

  expect(cv.pendingMembers).toBeNull();
});

it("거절은 POST /users/{id}/reject, 강퇴는 POST /users/{id}/remove이고 바뀐 회원을 돌려준다", async () => {
  const fetch = vi.fn(async (url: string, _init: RequestInit) =>
    ok({ ...member, status: String(url).endsWith("/reject") ? "REJECTED" : "REMOVED" }));
  vi.stubGlobal("fetch", fetch);

  expect((await rejectMember(9)).status).toBe("REJECTED");
  expect((await removeMember(10)).status).toBe("REMOVED");

  expect(fetch.mock.calls.map(([u, init]) => `${init.method} ${u}`))
    .toEqual(["POST /api/v1/users/9/reject", "POST /api/v1/users/10/remove"]);
});

it("거절 · 강퇴 계정의 로그인 오류는 같은 사번으로 다시 신청할 수 있다고 안내한다", async () => {
  vi.stubGlobal("fetch", vi.fn(async (_url: string, init: RequestInit) => {
    const no = JSON.parse(String(init.body)).employeeNo;
    return no === "R1" ? fail(403, "A008", "가입이 거절되었습니다.") : fail(403, "A009", "이용이 중지된 계정입니다.");
  }));
  token = null;
  const cv = useCanvas();

  const rejected = await cv.signIn("R1", "pw").catch((e) => e);
  const removed = await cv.signIn("R2", "pw").catch((e) => e);

  expect(authErrorMessage(rejected)).toContain("가입이 거절되었습니다");
  expect(authErrorMessage(rejected)).toContain("다시 신청");
  expect(authErrorMessage(removed)).toBe(ACCOUNT_REMOVED_MESSAGE);
  // 로그인 응답의 A009는 토큰이 없으므로 로그아웃 처리(안내)를 하지 않는다
  expect(cv.authNotice).toBe("");
});

it("사용 중에 강퇴(A009) 응답을 받으면 로그아웃하고 로그인 화면 안내를 남긴다", async () => {
  let removed = false;
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    if (String(url).endsWith("/auth/login")) {
      return ok({ accessToken: "jwt-user", tokenType: "Bearer", expiresIn: 3600,
        user: { id: 5, employeeNo: "U1", name: "회원", dept: null, job: null, role: "USER", status: "APPROVED" } });
    }
    return removed ? fail(403, "A009", "이용이 중지된 계정입니다.") : ok([]);
  }));
  token = null;
  const cv = useCanvas();
  await cv.signIn("U1", "password-1");
  expect(token).toBe("jwt-user");

  removed = true;
  await cv.loadPendingCount();  // 어떤 API든 A009면 같다
  await vi.waitFor(() => expect(cv.user).toBeNull());

  expect(token).toBeNull();
  expect(cv.authNotice).toBe(ACCOUNT_REMOVED_MESSAGE);
});

it("새로고침 때 본인 조회가 강퇴(A009)면 토큰을 지우고 안내를 남긴다", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => fail(403, "A009", "이용이 중지된 계정입니다.")));
  token = "jwt-old";
  const cv = useCanvas();

  await cv.restoreUser();

  expect(cv.user).toBeNull();
  expect(token).toBeNull();
  expect(cv.authNotice).toBe(ACCOUNT_REMOVED_MESSAGE);
});

it("새로고침 때 본인 조회가 200이어도 상태가 강퇴(REMOVED)면 들어가지 않고 토큰을 지우고 안내를 남긴다", async () => {
  vi.stubGlobal("fetch", vi.fn(async () =>
    ok({ id: 6, employeeNo: "U2", name: "강퇴됨", dept: null, job: null, role: "USER", status: "REMOVED" })));
  token = "jwt-old";
  const cv = useCanvas();

  await cv.restoreUser();

  expect(cv.user).toBeNull();
  expect(token).toBeNull();
  expect(cv.authNotice).toBe(ACCOUNT_REMOVED_MESSAGE);
});

it("관리자 상태 충돌(409 A010) 등 다른 403은 로그아웃하지 않는다", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => fail(409, "A010", "지금 회원 상태에서는 할 수 없습니다.")));
  const cv = useCanvas();
  cv.user = { id: 1, employeeNo: "A1", name: "관리자", dept: "", role: "ADMIN" };

  const err = await removeMember(3).catch((e) => e);

  expect(err.code).toBe("A010");
  expect(cv.user).not.toBeNull();
  expect(token).toBe("jwt-admin");
});
