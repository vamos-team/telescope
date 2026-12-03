// 회원 관리(관리자, #230): 목록 · 승인 API 호출과, 관리자 역할을 화면 사용자에 담는지 본다.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { useCanvas } from "../../stores/canvas";
import { approveMember, authErrorMessage, fetchMembers } from "../http";

let token: string | null = null;
vi.mock("../config", () => ({
  SYNC_MODE: "server", FILING_SYNC_MODE: "local", API_BASE: "",
  accessToken: () => token,
  setAccessToken: (t: string | null) => { token = t; },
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
