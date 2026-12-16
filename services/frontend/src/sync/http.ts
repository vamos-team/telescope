// backend HTTP 호출. 응답은 ApiResponse({ data, error })로 온다(docs/backend/api-spec.md 1.2).
import { accessToken, API_BASE, dropRefreshToken, loginMark, refreshToken, replaceTokens } from "./config";
import { SyncError, type Batch } from "./outbox";
import { listenTabs, postToTabs, type TabMessage } from "./tabs";
import type { AnalystReport, Doc } from "../api";
import type { Company } from "../companies";
import type { Assumption, Question, Review } from "../local/ai";
import type { MetricValue } from "../local/dart";
import type { ChartSpec } from "../local/chartSpec";
import type { UploadCode } from "../local/validate";
import type { EventsResponse, TextVersions, UserRef } from "./protocol";

/** 캔버스 열기 응답의 카드 한 장(공통 필드 + 종류별 필드). */
export interface ServerCard {
  id: string; kind: string; x: number; y: number;
  text?: string | null; textVersion?: number; memo?: string | null; memoVersion?: number;
  createdBy?: UserRef; memoBy?: UserRef | null;
  /** 만든 곳 web · stela, AI 카드 구성 실행 번호(#571, 표시용). 예전 카드는 web · null */
  createdSource?: string; cardPlanRunId?: number | null; [k: string]: unknown;
}

export type ServerRole = "owner" | "edit" | "view";

/** 캔버스 목록 한 줄(목록·생성·이름 변경 응답, 열기 응답의 meta). backend api-spec 4장. */
export interface CanvasSummary {
  id: number; name: string; quarter: string; owner: UserRef; myRole: ServerRole;
  updatedAt: string; updatedBy: UserRef; cardCount: number;
  /** 캔버스를 만든 곳 web · stela(#570, 표시용). 예전 캔버스는 web */
  createdSource?: string;
}

/** GET /api/v1/canvases/{id} 응답의 data. */
export interface CanvasSnapshot {
  meta: CanvasSummary;
  cards: ServerCard[];
  links: { id: string; source: string; target: string; memo: string | null; memoVersion: number; memoBy?: UserRef | null }[];
  lastSeq: number;
  warnings: string[];
}

/**
 * backend를 호출하고 data를 돌려준다. 실패하면 상태 코드·에러 코드·data를 담은 SyncError를 던진다.
 * 네트워크 오류는 status 0이다.
 */
async function call<T>(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  return (await callWithStatus<T>(method, path, body, signal)).data;
}

/**
 * `call`과 같고 HTTP 상태도 돌려준다. 새로 만듦(202)과 이미 있음(200)을 상태로만 가르는 API에 쓴다.
 * 토큰이 만료(A003)됐으면 재발급받아 한 번만 다시 보낸다(`retried`, #858). 서버가 처리하기 전에 거절한 요청이라 다시 보내도 겹치지 않는다.
 */
async function callWithStatus<T>(method: string, path: string, body?: unknown, signal?: AbortSignal, retried = false): Promise<{ status: number; data: T }> {
  const token = accessToken();
  let res: Response;
  try {
    res = await fetch(`${API_BASE}/api/v1${path}`, {
      method, signal,
      // FormData(파일 업로드)는 브라우저가 multipart 경계를 붙이도록 Content-Type을 비움
      headers: { ...(body instanceof FormData ? {} : { "Content-Type": "application/json" }), ...(token ? { Authorization: `Bearer ${token}` } : {}) },
      body: body === undefined ? undefined : body instanceof FormData ? body : JSON.stringify(body),
    });
  } catch (err) {
    throw new SyncError(0, null, null, String(err));
  }
  const json = await res.json().catch(() => null);
  if (!res.ok) {
    let error = new SyncError(res.status, json?.error?.code ?? null, json?.data ?? null, json?.error?.message ?? res.statusText);
    if (error.code === "A003" && token && !retried) {
      const renewed = await renewToken(token).catch((err: SyncError) => { error = err; return false; });
      if (renewed) return callWithStatus(method, path, body, signal, true);
    }
    // 토큰을 붙여 보낸 요청이 강퇴(A009, #517)나 인증 실패(401: 재발급 못 한 만료 A003 · 무효 A002, #546)로 거절되면 로그아웃한다.
    // 로그인 응답은 토큰이 없어 해당 없다. 그 사이 새로 받은 토큰이면(응답이 늦게 옴) 지금 로그인과 상관없으므로 넘긴다
    const reason = authLostReason(error);
    if (reason) notifyAuthLost(token, reason);
    throw error;
  }
  return { status: res.status, data: json?.data as T };
}

/** 사용 중에 로그인이 끊긴 이유: 강퇴(`A009`, #517) · 토큰 만료 · 무효(`401`, #546) · 재발급 때 승인 대기(`A007`) · 거절(`A008`)(#858) · 복제한 다른 탭에서 로그아웃(#933) */
export type AuthLostReason = "removed" | "expired" | "pending" | "rejected" | "otherTab";
/** 오류가 로그인이 끊긴 것이면 그 이유. 로그인 실패(A001) · 네트워크 · 그 밖의 오류면 null */
export function authLostReason(err: unknown): AuthLostReason | null {
  if (!(err instanceof SyncError)) return null;
  if (err.code === "A009") return "removed";
  if (err.code === "A007") return "pending";
  if (err.code === "A008") return "rejected";
  return err.status === 401 && err.code !== "A001" ? "expired" : null;
}
let authLostHandler: ((reason: AuthLostReason) => void) | null = null;
/** 사용 중에 로그인이 끊기면 부를 함수를 건다(스토어가 로그아웃하고 로그인 화면에 안내를 띄움). 하나만 걸린다 */
export function onAuthLost(handler: ((reason: AuthLostReason) => void) | null) { authLostHandler = handler; }

/**
 * 보낸 토큰이 인증 오류로 거절됐다고 알린다(HTTP · 실시간 연결 공통, #546).
 * 그 사이 로그아웃했거나 새로 로그인해 토큰이 바뀌었으면(응답이 늦게 옴) 지금 로그인과 상관없으므로 넘긴다.
 * @returns 지금 토큰이 거절된 것이면 true(실시간 연결은 다시 붙지 않는다)
 */
export function notifyAuthLost(sentToken: string | null, reason: AuthLostReason): boolean {
  if (!sentToken || accessToken() !== sentToken) return false;
  authLostHandler?.(reason);
  return true;
}

// ---------- 토큰 재발급 (docs/backend/api-spec.md 3.7, #858) ----------
/** 재발급 응답을 기다리는 시간. 넘으면 네트워크 오류로 보고 다음 요청 때 다시 시도한다 */
const RENEW_TIMEOUT_MS = 15_000;
/** 진행 중인 재발급. 리프레시 토큰은 한 번만 쓸 수 있어 동시에 만료된 요청이 하나를 함께 기다린다 */
let renewal: { from: string; done: Promise<void> } | null = null;
/** 지금 로그인에서 재발급으로 바뀌기 전의 액세스 토큰들. 예전 토큰으로 보낸 요청이 늦게 거절돼도 같은 로그인임을 안다 */
const pastTokens = new Set<string>();
let pastLogin: string | null = null;

/** 보낸 토큰이 지금 로그인의 것인지(그대로이거나 재발급으로만 바뀌었는지). 로그아웃 · 새 로그인이면 false */
export function isCurrentSession(sentToken: string): boolean {
  const now = accessToken();
  return now !== null && (now === sentToken || (pastTokens.has(sentToken) && pastLogin === (loginMark()?.login ?? null)));
}

/** 같은 로그인의 새 토큰으로 바꾼다(직접 재발급 · 복제한 탭에서 받음) */
function applyTokens(access: string, refresh: string, at: number) {
  const login = loginMark()?.login ?? null, old = accessToken();
  if (login !== pastLogin) { pastTokens.clear(); pastLogin = login; }
  if (old) pastTokens.add(old);
  replaceTokens(access, refresh, at);
}

/** 재발급 전에 복제한 탭의 답을 기다리는 시간. 만료될 때(1시간에 한 번)만 기다린다 */
const ASK_TABS_MS = 200;
/** 응답을 못 받은 재발급을 다시 보내기까지의 간격. 두 번 모두 시간 초과여도 서버 유예(1분, #920) 안이다 */
const RENEW_RETRY_MS = 1_000;
/** 복제한 탭에서 새 토큰을 받으면 기다림을 끝낸다 */
let onTokensFromTab: (() => void) | null = null;

/** 복제한 탭과 토큰 · 로그아웃을 나누기 시작한다(#933). 여러 번 불러도 한 번만 연다 */
export function connectTabs() { listenTabs(onTabMessage); }

function onTabMessage(m: TabMessage) {
  const mine = loginMark();
  if (!mine || mine.login !== m.login) return;  // 따로 로그인한 탭
  if (m.type === "logout") { notifyAuthLost(accessToken(), "otherTab"); return; }
  if (m.type === "ask") { if (mine.at > m.at) shareTokens(); return; }
  if (m.at <= mine.at) return;
  applyTokens(m.access, m.refresh, m.at);
  onTokensFromTab?.();
}

function shareTokens() {
  const mine = loginMark(), access = accessToken(), refresh = refreshToken();
  if (mine && access && refresh) postToTabs({ type: "tokens", ...mine, access, refresh });
}

/** 로그아웃 버튼으로 나간다고 복제한 탭에 알린다. 서버가 이 로그인의 토큰을 모두 폐기하므로 그 탭들도 이어 갈 수 없다 */
export function announceLogout() {
  const mine = loginMark();
  if (mine) postToTabs({ type: "logout", login: mine.login });
}

/** 복제한 탭에 더 새 토큰이 있는지 묻고 잠깐 기다린다. 멈춰 있던 탭이 그 사이 나눈 토큰을 놓쳤을 수 있다 */
async function askTabs(): Promise<void> {
  connectTabs();
  const mine = loginMark();
  if (!mine) return;
  await new Promise<void>((resolve) => {
    const timer = setTimeout(resolve, ASK_TABS_MS);
    onTokensFromTab = () => { clearTimeout(timer); resolve(); };
    postToTabs({ type: "ask", ...mine });
  });
  onTokensFromTab = null;
}

/** 진행 중인 재발급이 있으면 끝날 때까지 기다린다(성공 · 실패 모두). 실시간 연결이 만료된 토큰으로 붙지 않게 한다 */
export async function renewalSettled(): Promise<void> {
  await renewal?.done.catch(() => {});
}

/**
 * 만료된 토큰을 리프레시 토큰으로 다시 받는다(HTTP · 실시간 연결 공통).
 * @returns 새 토큰으로 다시 보내면 되면 true. 리프레시 토큰이 없거나 그 사이 로그아웃 · 새로 로그인했으면 false
 * @throws SyncError 서버가 거절함(A007~A009 · A011, 로그인이 끊김) 또는 status 0(서버에 닿지 않음 · 5xx, 로그인은 유지)
 */
export async function renewToken(sentToken: string): Promise<boolean> {
  if (accessToken() === sentToken) {
    if (renewal?.from !== sentToken) {
      const refresh = refreshToken();
      if (!refresh) return false;
      const mine = { from: sentToken, done: renew(sentToken, refresh).finally(() => { if (renewal === mine) renewal = null; }) };
      renewal = mine;
    }
    await renewal.done;
  }
  return accessToken() !== sentToken && isCurrentSession(sentToken);
}

/** 복제한 탭에 새 토큰이 없으면 재발급받는다. 응답을 못 받으면 서버 유예 안에 같은 토큰으로 한 번 더 보낸다(#933) */
async function renew(from: string, refresh: string): Promise<void> {
  const changed = () => accessToken() !== from || refreshToken() !== refresh;
  await askTabs();
  if (changed()) return;
  try { await requestRenewal(from, refresh); } catch (err) {
    if (!(err instanceof SyncError) || err.status !== 0) throw err;
    await new Promise((r) => setTimeout(r, RENEW_RETRY_MS));
    if (!changed()) await requestRenewal(from, refresh);
  }
}

/** `call`을 쓰지 않는다: 액세스 토큰 없이 보내고, 실패가 다시 재발급 · 로그아웃 처리를 타지 않게 한다 */
async function requestRenewal(from: string, refresh: string): Promise<void> {
  const abort = new AbortController();
  const timer = setTimeout(() => abort.abort(), RENEW_TIMEOUT_MS);
  let res: Response;
  let json: { data?: AuthResult; error?: { code?: string; message?: string } } | null;
  try {
    res = await fetch(`${API_BASE}/api/v1/auth/refresh`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ refreshToken: refresh }), signal: abort.signal,
    });
    json = await res.json().catch(() => null);
  } catch (err) {
    throw new SyncError(0, null, null, String(err));
  } finally { clearTimeout(timer); }
  const current = accessToken() === from && refreshToken() === refresh;
  // 기다리는 사이 복제한 탭의 새 토큰으로 바뀌었으면 그것을 쓴다. 받은 토큰을 폐기하면 같은 로그인이 모두 끊기므로 그냥 버린다
  if (!current && isCurrentSession(from)) return;
  if (res.ok && json?.data?.accessToken) {
    // 기다리는 사이 로그아웃했거나 새로 로그인했으면 쓰지 않을 토큰이므로 서버에서도 폐기한다
    if (!current) { void revokeRefreshToken(json.data.refreshToken); return; }
    applyTokens(json.data.accessToken, json.data.refreshToken, Math.max(Date.now(), (loginMark()?.at ?? 0) + 1));
    shareTokens();
    return;
  }
  // 서버 장애 · 요청 제한은 잠시 뒤 다시 시도할 수 있으므로 로그인을 끊지 않는다(네트워크 오류와 같이 다룸)
  if (res.ok || res.status >= 500 || res.status === 408 || res.status === 429) throw new SyncError(0, null, null, res.statusText);
  if (current) dropRefreshToken();  // 거절된 리프레시 토큰을 버려, 로그아웃하며 보내는 요청이 또 재발급을 부르지 않게 한다
  const code = json?.error?.code ?? null;
  // 회원 상태(403 A007~A009)가 아니면 모두 다시 로그인해야 하는 만료로 본다
  throw new SyncError(res.status === 403 ? 403 : 401, code, null, json?.error?.message ?? res.statusText);
}

// ---------- 인증 (docs/backend/api-spec.md 3장) ----------
/** 로그인한 사용자. `id`는 서버 숫자 ID, 사번은 `employeeNo`. */
export interface AuthUser { id: number; employeeNo: string; name: string; dept: string | null; job: string | null; role: "ADMIN" | "USER";
  /** 회원 상태(#228, #515). 승인됨(APPROVED)만 로그인할 수 있다 */
  status?: MemberStatus }
/** 회원 상태: 승인 대기 · 승인됨 · 거절됨 · 강퇴됨(backend api-spec 3.6, #515) */
export type MemberStatus = "PENDING" | "APPROVED" | "REJECTED" | "REMOVED";
/** 로그인 · 재발급 응답의 data. */
export interface AuthResult { accessToken: string; tokenType: "Bearer"; expiresIn: number; refreshToken: string; refreshExpiresIn: number; user: AuthUser }
export interface SignupInput { employeeNo: string; password: string; name: string; dept?: string; job?: string }

/** 사번·비밀번호로 로그인한다. 틀리면 401 A001. */
export function login(employeeNo: string, password: string): Promise<AuthResult> {
  return call("POST", "/auth/login", { employeeNo, password });
}

/**
 * 회원가입한다(#228). 승인 대기(`PENDING`)로 저장되고 토큰은 받지 않는다. 관리자가 승인한 뒤 로그인할 수 있다.
 * 역할은 서버가 항상 USER로 정한다. 중복 사번은 409 A005.
 * 거절 · 강퇴된 사번이면 같은 계정을 새 정보로 덮어 다시 승인 대기로 신청한다(#515, 응답은 같음).
 */
export function signup(input: SignupInput): Promise<AuthUser> {
  return call("POST", "/auth/signup", input);
}

/** 저장된 토큰의 본인 정보. 토큰이 없거나, 만료됐는데 재발급도 안 되면 401. */
export function fetchMe(): Promise<AuthUser> {
  return call("GET", "/users/me");
}

/**
 * 리프레시 토큰을 서버에서 폐기한다(backend api-spec 3.7, #859). 사용자가 직접 로그아웃할 때만 부른다.
 * 액세스 토큰 없이 리프레시 토큰만 보낸다. 실패 · 시간 초과(5초)는 무시한다(화면 로그아웃을 막지 않음).
 * `call`을 쓰지 않는 것은 실패 응답이 사용 중 로그아웃 처리(notifyAuthLost)를 타지 않게 하려는 것이다.
 */
export async function revokeRefreshToken(refreshToken: string): Promise<void> {
  const abort = new AbortController();
  const timer = setTimeout(() => abort.abort(), 5000);
  try {
    await fetch(`${API_BASE}/api/v1/auth/logout`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refreshToken }), signal: abort.signal,
      keepalive: true,  // 로그아웃 직후 탭을 닫아도 요청이 끝까지 가게(본문이 작아 64KB 한도 안)
    });
  } catch { /* 무시: 토큰은 서버에서 만료(14일)되면 사라진다 */ } finally { clearTimeout(timer); }
}

/** 거절(A008) · 강퇴(A009) 계정 안내. 같은 사번으로 다시 가입 신청할 수 있다(#515) */
export const ACCOUNT_REJECTED_MESSAGE = "가입이 거절되었습니다. 아래 회원가입에서 같은 사번으로 다시 신청할 수 있습니다.";
export const ACCOUNT_REMOVED_MESSAGE = "이용이 중지된 계정입니다. 아래 회원가입에서 같은 사번으로 다시 신청할 수 있습니다.";
/** 사용 중 · 새로고침 때 토큰이 만료되거나 무효여서 로그아웃됐을 때의 안내(#546) */
export const SESSION_EXPIRED_MESSAGE = "로그인이 만료되었습니다. 다시 로그인해 주세요.";
export const ACCOUNT_PENDING_MESSAGE = "관리자 승인을 기다리고 있습니다. 승인 후 로그인할 수 있습니다.";
/** 로그인이 끊긴 이유를 로그인 화면 안내로 바꾼다 */
export const AUTH_LOST_MESSAGE: Record<AuthLostReason, string> = {
  expired: SESSION_EXPIRED_MESSAGE, removed: ACCOUNT_REMOVED_MESSAGE, pending: ACCOUNT_PENDING_MESSAGE, rejected: ACCOUNT_REJECTED_MESSAGE,
  otherTab: "복제한 다른 탭에서 로그아웃했습니다. 다시 로그인해 주세요.",
};

/** 인증 실패를 화면 문구로 바꾼다. 검증 실패(C001)는 서버 메시지를 그대로 쓴다. */
export function authErrorMessage(err: unknown): string {
  if (!(err instanceof SyncError)) return err instanceof Error && err.message ? err.message : "요청을 처리하지 못했습니다.";
  if (err.status === 0) return "서버에 연결할 수 없습니다. 잠시 후 다시 시도해 주세요.";
  if (err.code === "A001") return "사번 또는 비밀번호가 올바르지 않습니다.";
  if (err.code === "A005") return "이미 가입된 사번입니다.";
  if (err.code === "A007") return ACCOUNT_PENDING_MESSAGE;
  if (err.code === "A008") return ACCOUNT_REJECTED_MESSAGE;
  if (err.code === "A009") return ACCOUNT_REMOVED_MESSAGE;
  return err.message || "요청을 처리하지 못했습니다.";
}

// ---------- 캔버스 홈·공유·사람 찾기 (backend api-spec 3·4장, #150) ----------
/** 공유 명단의 한 사람. 요청은 userId·role만, 응답에는 이름·부서가 붙는다. */
export interface ShareMember { userId: number; role: "edit" | "view"; name?: string | null; dept?: string | null }
/** GET·PUT /canvases/{id}/shares 응답. 소유자는 members에 없다. */
export interface CanvasShares { ownerId: number; owner: UserRef; members: ShareMember[] }
/** 사람 찾기 결과 한 명(GET /users?q=). 역할은 담기지 않는다. */
export interface PersonResult { id: number; employeeNo: string; name: string; dept: string | null; job: string | null }

/** 내가 볼 수 있는 캔버스(소유 + 초대받은), 최근 수정 순. */
export function listCanvases(signal?: AbortSignal): Promise<CanvasSummary[]> {
  return call("GET", "/canvases?filter=all", undefined, signal);
}

/** 새 캔버스. 만든 사람이 소유자, editorIds는 편집 권한으로 바로 초대된다. 없는 사용자는 404 C002. */
export function createCanvas(input: { name: string; quarter: string; editorIds: number[] }): Promise<CanvasSummary> {
  return call("POST", "/canvases", input);
}

/** 이름 바꾸기(소유자·편집). 보기 권한이면 403 K002. 바뀌면 권한자 모두 set_name 이벤트를 받는다(#930). */
export function renameCanvas(canvasId: string, name: string): Promise<CanvasSummary> {
  return call("PATCH", `/canvases/${canvasId}`, { name });
}

/** 기준 시점(분기) 바꾸기(소유자만, 아니면 403 K002). 바뀌면 권한자 모두 set_quarter 이벤트를 받는다. */
export function changeCanvasQuarter(canvasId: string, quarter: string): Promise<CanvasSummary> {
  return call("PUT", `/canvases/${canvasId}/quarter`, { quarter });
}

/** 캔버스 삭제(소유자만). 다른 권한자는 실시간으로 deleted 알림을 받는다. */
export function deleteCanvas(canvasId: string): Promise<void> {
  return call("DELETE", `/canvases/${canvasId}`);
}

/** 공유 명단(권한자 모두 조회). */
export function getShares(canvasId: string, signal?: AbortSignal): Promise<CanvasShares> {
  return call("GET", `/canvases/${canvasId}/shares`, undefined, signal);
}

/** 공유 명단을 통째로 바꾼다(소유자만). 빠진 사람은 권한이 사라진다. */
export function putShares(canvasId: string, members: { userId: number; role: "edit" | "view" }[]): Promise<CanvasShares> {
  return call("PUT", `/canvases/${canvasId}/shares`, { members });
}

// ---------- 회원 관리 (관리자, backend api-spec 3.6, #228 · #230 · #515) ----------
/** 회원 관리 목록의 한 명. 관리자만 받는다. `createdAt`은 가입 시각 */
export interface Member { id: number; employeeNo: string; name: string; dept: string | null; job: string | null;
  role: "ADMIN" | "USER"; status: MemberStatus; createdAt: string;
  /** 거절 · 강퇴 뒤 마지막으로 다시 신청한 시각(#535). 처음 가입이면 null, 필드가 없는 예전 서버는 undefined */
  reappliedAt?: string | null;
  /** 마지막으로 강퇴된 시각(UTC, #535 · #516). 강퇴된 적이 없으면 null. 재신청한 회원이 예전 페이지를 이어받는지 가른다 */
  removedAt?: string | null }

/** 회원 목록(최근 가입순). 상태를 주면 그 상태만. 관리자가 아니면 403 A004. */
export function fetchMembers(status?: Member["status"]): Promise<Member[]> {
  return call("GET", `/users/members${status ? `?status=${status}` : ""}`);
}

/** 가입을 승인한다. 이미 승인됐으면 그대로 돌려준다. 없는 회원은 404 C002. */
export function approveMember(id: number): Promise<Member> {
  return call("POST", `/users/${id}/approve`);
}

/** 가입을 거절한다(승인 대기만). 이미 거절됐으면 그대로. 그 밖의 상태는 409 A010, 없는 회원은 404 C002. */
export function rejectMember(id: number): Promise<Member> {
  return call("POST", `/users/${id}/reject`);
}

/** 강퇴한다(승인된 일반 회원만, 관리자 · 본인 제외). 이미 강퇴됐으면 그대로. 그 밖은 409 A010, 없는 회원은 404 C002. */
export function removeMember(id: number): Promise<Member> {
  return call("POST", `/users/${id}/remove`);
}

// ---------- 재무 데이터 적재 (관리자, backend api-spec 7.4, #860) ----------
/** 판에 넣지 못한 공용 문서 하나. `reason`은 적재기의 사유 코드 */
export interface NotReadyDocument { documentKey: string | null; docVersion: string | null; docType: string | null; reason: string }
/** 적재 경고. 작업이 성공해도 일부 단계가 실패했거나 지금 데이터를 그대로 유지했을 수 있다 */
export interface DataSyncWarnings { failedSteps: string[]; rawOnly: number; parsePending: number; notReadyDocuments: NotReadyDocument[];
  versionKept: boolean; keptReason: "documents_failed" | "unchanged" | null }
/** 적재 실행 하나. 시각은 시간대 표기 없는 한국 시간. `requestedBy`가 null이면 예약 실행이다 */
export interface DataSyncRun { id: number; source: string; requestedBy: number | null; createdAt: string; jobId: number; status: Job["status"];
  startedAt: string | null; finishedAt: string | null; errorMessage: string | null; dataVersionId: number | null; active: boolean;
  /** 끝나기 전이거나 경고를 모으기 전의 예전 실행이면 null */
  warnings: DataSyncWarnings | null; forceRebuild: boolean }

/** 최근 적재 실행 20건(최근 순). 관리자가 아니면 403 A004. */
export function fetchDataSyncRuns(signal?: AbortSignal): Promise<DataSyncRun[]> {
  return call("GET", "/data-sync-runs", undefined, signal);
}

/**
 * 적재를 시작한다. `force`면 바뀌지 않은 단계도 건너뛰지 않고 전체를 다시 만든다.
 * 새로 시작하면 202(`started: true`), 이미 진행 중이면 200으로 그 실행을 돌려준다(`started: false`, 그 실행의 force는 바뀌지 않음).
 */
export async function startDataSync(force: boolean): Promise<{ started: boolean; run: DataSyncRun }> {
  const { status, data } = await callWithStatus<DataSyncRun>("POST", "/data-sync-runs", { force });
  return { started: status === 202, run: data };
}

// ---------- 대상 회사 (backend api-spec 6.0, #903) ----------
/** 켜진 대상 회사(회사 표 순서). 로그인한 사용자 모두 */
export function fetchCompanies(signal?: AbortSignal): Promise<Company[]> {
  return call("GET", "/companies", undefined, signal);
}
/** 고를 수 있는 업종(#932). 목록은 서버가 정한다 */
export interface Industry { code: string; name: string }
export function fetchIndustries(signal?: AbortSignal): Promise<Industry[]> {
  return call("GET", "/companies/industries", undefined, signal);
}
/** 관리자가 보는 회사 하나. `updatedAt`은 시간대 표기 없는 한국 시간 */
export interface AdminCompany extends Company { corpCode: string; aliases: string[]; newsQueries: string[]; enabled: boolean;
  industry: string; industryName: string; displayOrder: number; updatedAt: string; updatedBy: number | null }
/** 수정할 칸만 담는다(빠진 칸은 서버가 바꾸지 않음). `stockCode: ""`는 비상장 */
export interface CompanyPatch { name?: string; stockCode?: string; aliases?: string[]; newsQueries?: string[]; enabled?: boolean; industry?: string }
/** `industry`를 빼면 서버가 기본 업종으로 저장한다 */
export interface NewCompany { corpCode: string; shortName: string; name: string; stockCode: string; aliases: string[]; newsQueries: string[]; industry?: string }

/** 꺼진 회사까지 전부. 관리자가 아니면 403 A004. */
export function fetchAllCompanies(signal?: AbortSignal): Promise<AdminCompany[]> {
  return call("GET", "/companies?all=true", undefined, signal);
}
/** 회사를 켠 상태로 목록 맨 뒤에 추가한다. 형식 오류 400 C001, 고유번호 · 이름 · 별칭이 겹치면 409 C004. */
export async function createCompany(company: NewCompany): Promise<AdminCompany> {
  return (await call<{ company: AdminCompany; notice: string }>("POST", "/companies", company)).company;
}
/** 회사를 고치거나 켜고 끈다. 없는 회사 404 C002, 별칭이 겹치면 409 C004. */
export function updateCompany(corpCode: string, patch: CompanyPatch): Promise<AdminCompany> {
  return call("PATCH", `/companies/${corpCode}`, patch);
}

/** 회사 · 분기마다 하나인 IR PDF 링크(#916, 관리자만). `fiscalPeriod`는 `2025Q3`, `publishedDate`는 `yyyy-MM-dd` */
export interface NewIrLink { fiscalPeriod: string; url: string; publishedDate: string }
/** 마지막 수집 결과(#945). `lastStatus`가 null이면 지금 주소로 아직 받아 보지 않음(주소를 고치면 null로 돌아감) */
export interface IrLink extends NewIrLink { updatedAt: string; updatedBy: number | null;
  lastStatus: "OK" | "FAILED" | null; lastReason: string | null; lastTriedAt: string | null }
/** 수정할 칸만 담는다. 분기는 바꿀 수 없다 */
export interface IrLinkPatch { url?: string; publishedDate?: string }
/** 회사의 IR 링크를 분기 순서대로. 없는 회사 404 C002. */
export function fetchIrLinks(corpCode: string, signal?: AbortSignal): Promise<IrLink[]> {
  return call("GET", `/companies/${corpCode}/ir-links`, undefined, signal);
}
/** 형식 오류 400 C001, 그 분기 링크가 이미 있으면 409 C004. */
export function createIrLink(corpCode: string, link: NewIrLink): Promise<IrLink> {
  return call("POST", `/companies/${corpCode}/ir-links`, link);
}
/** 없는 링크 404 C002. */
export function updateIrLink(corpCode: string, fiscalPeriod: string, patch: IrLinkPatch): Promise<IrLink> {
  return call("PATCH", `/companies/${corpCode}/ir-links/${fiscalPeriod}`, patch);
}
/** 링크만 지운다. 이미 받은 자료는 남는다. */
export function deleteIrLink(corpCode: string, fiscalPeriod: string): Promise<void> {
  return call("DELETE", `/companies/${corpCode}/ir-links/${fiscalPeriod}`);
}

/** 사번·이름·부서 일부로 사람을 찾는다(최대 6명). 빈 검색어면 서버가 빈 목록을 준다. */
export function searchUsers(q: string, signal?: AbortSignal): Promise<PersonResult[]> {
  return call("GET", `/users?q=${encodeURIComponent(q)}`, undefined, signal);
}

/** 활동 로그 한 줄(최근 순 200건). */
export interface ActivityEntry { author: UserRef; text: string; cardId: string | null; createdAt: string }
export function getActivities(canvasId: string, signal?: AbortSignal): Promise<ActivityEntry[]> {
  return call("GET", `/canvases/${canvasId}/activities`, undefined, signal);
}

/** 캔버스 화면 조작 실패를 안내 문구로 바꾼다. */
export function canvasErrorMessage(err: unknown): string {
  if (!(err instanceof SyncError)) return "요청을 처리하지 못했습니다.";
  if (err.status === 0) return "서버에 연결할 수 없습니다. 잠시 후 다시 시도해 주세요.";
  if (err.code === "K001") return "이 페이지를 볼 권한이 없습니다.";
  if (err.code === "K002") return "이 페이지를 바꿀 권한이 없습니다.";
  if (err.code === "C002") return "찾을 수 없는 사람이나 페이지입니다.";
  return err.message || "요청을 처리하지 못했습니다.";
}

/** 캔버스를 연다: 카드·연결·마지막 이벤트 번호. */
export function openCanvas(canvasId: string, signal?: AbortSignal): Promise<CanvasSnapshot> {
  return call("GET", `/canvases/${canvasId}`, undefined, signal);
}

/** 이벤트 묶음을 저장한다. 같은 묶음을 다시 보내면 서버가 처음 응답을 돌려준다. */
export function postEvents(canvasId: string, batch: Batch): Promise<EventsResponse> {
  return call("POST", `/canvases/${canvasId}/events`, { requestId: batch.requestId, events: batch.events });
}

/** 열기 응답에서 카드·연결의 글 버전을 꺼낸다(보낼 때 기준 버전으로 쓴다). */
export function versionsOf(snapshot: CanvasSnapshot): Record<string, TextVersions> {
  const versions: Record<string, TextVersions> = {};
  for (const c of snapshot.cards) versions[c.id] = { text: c.textVersion, memo: c.memoVersion };
  for (const l of snapshot.links) versions[l.id] = { memo: l.memoVersion };
  return versions;
}

// ---------- 사내 자료 업로드 (한 요청에 파일 하나) ----------
export interface Job { id: number; jobType: string; status: "QUEUED" | "RUNNING" | "SUCCEEDED" | "FAILED"; startedAt: string | null; finishedAt: string | null; errorMessage: string | null }

export function uploadRejectionReason(err: unknown): UploadCode {
  if (!(err instanceof SyncError) || err.code !== "D001") return null;
  const data = err.data;
  if (!data || typeof data !== "object" || !("reason" in data)) return null;
  return data.reason === "FORMAT_MISMATCH" || data.reason === "COMPANY_MISMATCH" ? data.reason : null;
}

/** POST /documents/uploads: 202 + { jobId, documentIds }. publishedDate(yyyy-MM-dd)가 없으면 서버가 올린 날로 저장. */
export function uploadDocument(canvasId: string, file: File, company: string, publishedDate?: string, signal?: AbortSignal): Promise<{ jobId: number; documentIds: number[] }> {
  if (!/^[1-9]\d*$/.test(canvasId)) return Promise.reject(new Error("서버에서 열린 캔버스를 확인해 주세요."));
  const form = new FormData();
  form.append("file", file); form.append("canvasId", canvasId); form.append("company", company);
  if (publishedDate) form.append("publishedDate", publishedDate);
  return call("POST", "/documents/uploads", form, signal);
}

/** GET /jobs/{id}를 SUCCEEDED · FAILED까지 폴링. 간격 2초, 1분 넘게 RUNNING이면 5초 (backend api-spec 7.2). */
export async function waitJob(jobId: number, signal?: AbortSignal, onStatus?: (job: Job) => void): Promise<Job> {
  let observedRunningAt: number | undefined;
  for (;;) {
    signal?.throwIfAborted();
    const job = await call<Job>("GET", `/jobs/${jobId}`, undefined, signal);
    onStatus?.(job);
    if (job.status === "SUCCEEDED" || job.status === "FAILED") return job;
    let delay = 2000;
    if (job.status === "RUNNING") {
      observedRunningAt ??= Date.now();
      // 시간대가 생략된 서버 시각은 브라우저의 시계와 직접 비교할 수 없다.
      const startedAt = /(?:Z|[+-]\d{2}:\d{2})$/.test(job.startedAt ?? "") ? Date.parse(job.startedAt!) : NaN;
      if (Date.now() - (Number.isFinite(startedAt) ? startedAt : observedRunningAt) > 60_000) delay = 5000;
    } else {
      observedRunningAt = undefined;
    }
    await new Promise((resolve) => setTimeout(resolve, delay));
  }
}

// 서버 문서는 id가 숫자이고, 준비 전·공용 문서는 summary가 null로 올 수 있다 → 화면 Doc 모양으로 맞춘다
// 뉴스 img는 썸네일이 없으면 null(#611): 화면은 언론사 첫 글자로 대신한다
type ServerDoc = Omit<Doc, "id" | "summary" | "figures" | "tags" | "img"> & { id: string | number; summary: string | null; figures?: Doc["figures"] | null; tags?: string[] | null; img?: string | null; documentKey?: string | null };
const toDoc = (d: ServerDoc): Doc => ({ ...d, id: String(d.id), summary: d.summary ?? "", figures: d.figures ?? [], tags: d.tags ?? [], img: d.img ?? undefined });

/** GET /documents/{id}: 카드 데이터(Doc 모양). 업로드 문서는 그 캔버스 권한자만 조회. */
export async function getDocument(id: string | number, signal?: AbortSignal): Promise<Doc> {
  return toDoc(await call<ServerDoc>("GET", `/documents/${encodeURIComponent(String(id))}`, undefined, signal));
}

// 공용 문서 원문 단위(IR 페이지 · DART 섹션). backend가 파일 저장소의 문서 JSON(units)을 읽어 준다(백엔드 이슈 예정)
export interface DocUnit { unitId: string; page: number | null; title: string; preview: string }
export interface DocUnitText { unitId: string; page: number | null; title: string; text: string; tableIds: string[] }
/** GET /filings/document-tables/{tableId}: 공시 원문 · IR 자료 안의 원문 표(검산하지 않은 글자 그대로, #436). */
export interface ServerDocumentTable {
  tableId: string;
  title: string;
  unit: string | null;
  origin: string | null;
  rows: string[][];
}
/** GET /documents/{id}/units: 단위 목록(본문 없이 앞 120자 preview). */
export async function listDocUnits(id: string, signal?: AbortSignal): Promise<DocUnit[]> {
  return (await call<DocUnit[]>("GET", `/documents/${id}/units`, undefined, signal)) ?? [];
}
/** GET /documents/{id}/units/{unitId}: 단위 하나의 원문. */
export async function getDocUnit(id: string, unitId: string, signal?: AbortSignal): Promise<DocUnitText> {
  return call<DocUnitText>("GET", `/documents/${id}/units/${encodeURIComponent(unitId)}`, undefined, signal);
}
/** GET /filings/document-tables/{tableId}: 원문 표 본문(#436, #524). 번호의 '#'은 %23으로 인코딩한다. */
export async function fetchDocumentTable(tableId: string, signal?: AbortSignal): Promise<ServerDocumentTable> {
  return call<ServerDocumentTable>("GET", `/filings/document-tables/${encodeURIComponent(tableId)}`, undefined, signal);
}

/** GET /documents?kind=&company=&q=: 적재된 공용 문서(공시 원문·IR·잠정실적) 목록·검색. 제목·회사만 찾는다(api-spec 7.3). */
export async function listDocuments(query: { kind?: Doc["kind"][]; company?: string; q?: string }, signal?: AbortSignal): Promise<{ doc: Doc; why: string }[]> {
  const params = new URLSearchParams();
  if (query.kind?.length) params.set("kind", query.kind.join(","));
  if (query.company) params.set("company", query.company);
  if (query.q) params.set("q", query.q);
  const xs = await call<{ doc: ServerDoc; why: string | null }[]>("GET", `/documents?${params}`, undefined, signal);
  return (xs ?? []).map((x) => ({ doc: toDoc(x.doc), why: x.why ?? "" }));
}

/** 뉴스 실시간 검색 카드(#694, backend api-spec 7.3). 저장 안 됨. `item`은 네이버 원본 항목으로 고르기에 그대로 보낸다.
 *  썸네일은 검색 응답에 없다. 목록을 먼저 보인 뒤 썸네일 API(#821)로 따로 채운다(#822) */
export interface LiveNews { id: string; kind: "news"; company: string; title: string; publisher: string; date: string;
  publishedAt: string | null; summary: string; url: string; item: Record<string, unknown> }
export interface LiveNewsPin { articleId: string; note: string }
/** 뉴스 실시간 검색 정렬(#733·#734): date(최신순, 기본) · sim(관련도순, 과거 기사 찾기). */
export type LiveNewsSort = "date" | "sim";
/** 실시간 검색 응답: company는 서버가 정한 회사(보낸 회사, 없으면 검색어에서 찾은 회사). 못 찾으면 null이고 items는 빈 목록(#734 B안). */
export interface LiveNewsResult { company: string | null; items: LiveNews[] }
/** GET /news/live?q=&company=?&sort=?: 네이버 뉴스 실시간 검색(최대 30건, 같은 검색은 서버가 60초 캐시).
 *  company를 빼면 서버가 q에서 회사를 찾는다(화면은 회사를 파싱하지 않음). sort=sim은 관련도순으로 과거 기사까지 찾는다(#733). */
export async function searchLiveNews(q: string, sort: LiveNewsSort = "date", company?: string, signal?: AbortSignal): Promise<LiveNewsResult> {
  const params = new URLSearchParams({ q });
  if (company) params.set("company", company);
  if (sort !== "date") params.set("sort", sort);  // 기본값은 보내지 않는다(서버 기본과 같음)
  const r = await call<{ company?: string | null; items?: LiveNews[] }>("GET", `/news/live?${params}`, undefined, signal);
  return { company: r?.company ?? null, items: r?.items ?? [] };
}
/** 실시간 검색 썸네일 한 번에 받는 상한(#821: 1~50개) */
export const LIVE_THUMBS_MAX = 50;
/** POST /news/live/thumbnails: 실시간 검색 결과 기사 주소로 원문 썸네일 찾기(#821). 저장 안 됨.
 *  주소마다 `imageUrl`(못 찾으면 null)을 돌려준다. 서버는 실패 · 시간 초과도 null로 답한다(오류는 400 · 429만) */
export async function fetchLiveThumbnails(urls: string[], signal?: AbortSignal): Promise<Record<string, string | null>> {
  const r = await call<{ items?: { url: string; imageUrl: string | null }[] }>("POST", "/news/live/thumbnails", { urls: urls.slice(0, LIVE_THUMBS_MAX) }, signal);
  return Object.fromEntries((r?.items ?? []).map((x) => [x.url, x.imageUrl ?? null]));
}
/** POST /news/live/pins: 기사 고르기(202). 다음 데이터 적재 뒤 `articleId`(= 카드 id) 문서로 열린다. */
export function pinLiveNews(company: string, query: string, item: Record<string, unknown>): Promise<LiveNewsPin> {
  return call<LiveNewsPin>("POST", "/news/live/pins", { company, query, item });
}

// ---------- 분석 · 예상 질문 (PR #276 #218 구현 + #219 예정, docs/backend/analysis.md, docs/ai/api-spec.md 2.4·2.5) ----------
/** GET /analyses?canvasId={id} 목록의 한 줄(AnalysisSummaryResponse). 결과 본문(review)은 싣지 않는다. */
export interface ServerAnalysisSummary {
  id: number;
  jobId: number;
  status: Job["status"];
  asOfDate: string;
  userInput: string | null;
  requestedBy: number;
  canvasLastSeq: number;
  createdAt: string;
}

/** GET /analyses/{id} 단건 응답(AnalysisResponse). report·questions·assumptions·missingInputs는 #219 질문 생성 연동 필드. */
export interface ServerAnalysis extends ServerAnalysisSummary {
  canvasId: number;
  errorMessage: string | null;
  warnings: string[];
  skippedCards: { cardId: string; reason: string }[];
  droppedCiteCount: number | null;
  review: Review | null;
  report?: AnalystReport | null;
  questions?: Question[] | null;
  assumptions?: Assumption[] | null;
  /** 미반영 입력 목록. backend는 meta.signals를 내리지 않고 이 목록만 최상위로 내린다(#219). 질문 생성 전 null */
  missingInputs?: string[] | null;
  /** 가장 최근 성공한 평가 결과(docs/ai/agent-evaluation.md 5장, 7.1). 화면은 normalizeEvaluation으로 읽는다 */
  evaluation?: unknown;
}

/** POST /analyses: 검토 작업 시작(202 + { jobId, analysisId }). 기준 시점은 서버가 캔버스 분기로 계산한다(A12). */
export function startAnalysis(
  canvasId: string,
  opt: { userInput?: string | null } = {},
  signal?: AbortSignal,
): Promise<{ jobId: number; analysisId: number }> {
  if (!/^[1-9]\d*$/.test(canvasId)) return Promise.reject(new Error("서버에서 열린 캔버스를 확인해 주세요."));
  return call("POST", "/analyses", {
    canvasId: Number(canvasId),
    ...(opt.userInput?.trim() ? { userInput: opt.userInput.trim() } : {}),
  }, signal);
}

/** GET /analyses?canvasId={id}: 캔버스 분석 목록(캔버스 권한자 모두 조회, A6). */
export function listAnalyses(canvasId: string, signal?: AbortSignal): Promise<ServerAnalysisSummary[]> {
  if (!/^[1-9]\d*$/.test(canvasId)) return Promise.reject(new Error("서버에서 열린 캔버스를 확인해 주세요."));
  return call("GET", `/analyses?canvasId=${encodeURIComponent(canvasId)}`, undefined, signal);
}

/** GET /analyses/{id}: 분석·질문 결과 단건 조회. */
export function getAnalysis(analysisId: string | number, signal?: AbortSignal): Promise<ServerAnalysis> {
  return call("GET", `/analyses/${encodeURIComponent(String(analysisId))}`, undefined, signal);
}

/** POST /analyses/{id}/questions: 질문 생성 작업 시작(202 + { jobId }). 근거 충분 주장이 없으면 409(A10). */
export function startPrediction(analysisId: string | number, signal?: AbortSignal): Promise<{ jobId: number }> {
  return call("POST", `/analyses/${encodeURIComponent(String(analysisId))}/questions`, undefined, signal);
}

/** POST /analyses/{id}/evaluations: 예측 평가 작업 시작(202 + { jobId, evaluationId }). 평가 기간 전이거나 질문이 없으면 409. */
export function startEvaluation(analysisId: string | number, signal?: AbortSignal): Promise<{ jobId: number; evaluationId: number }> {
  return call("POST", `/analyses/${encodeURIComponent(String(analysisId))}/evaluations`, undefined, signal);
}

/** 평가 요청 실패를 화면 안내 문구로 바꾼다. */
export function evaluationErrorMessage(err: unknown): string {
  if (err instanceof SyncError && err.code === "K002") return "편집 권한이 있어야 평가할 수 있습니다.";
  if (err instanceof SyncError && err.status === 409) return err.message || "다음 분기 자료가 아직 없습니다.";
  return predictionErrorMessage(err);
}

/** 분석·질문 요청 실패를 화면 안내 문구로 바꾼다. */
export function predictionErrorMessage(err: unknown): string {
  if (err instanceof DOMException && err.name === "AbortError") {
    return "요청 시간이 초과되었거나 취소되었습니다. 잠시 후 다시 시도해 주세요.";
  }
  if (err instanceof SyncError) {
    if (err.status === 0) return "서버에 연결할 수 없습니다. 잠시 후 다시 시도해 주세요.";
    if (err.code === "K002") return "편집 권한이 있어야 분석·질문을 생성할 수 있습니다.";
    if (err.code === "K001") return "이 캔버스를 볼 권한이 없습니다.";
    if (err.status === 403) return "작업 상태를 확인할 권한이 없습니다.";  // A004 등: 작업 폴링(#279)
    if (err.status === 409) return err.message || "근거가 충분한 주장이 없어 질문을 만들 수 없습니다.";
    return err.message || "요청을 처리하지 못했습니다.";
  }
  return err instanceof Error && err.message ? err.message : "질문을 만들지 못했습니다.";
}

// ---------- 공시 검색·표·대시보드 (research API, docs/frontend/api-spec.md 4.1·4.2·4.4) ----------
export interface ServerFilingSearchItem {
  tableId: string; company: string; title: string; basis: string; period: string; unit: string; score: number;
  hits: { r: number; label: string; grp: string; why: string }[];
}

export interface ServerFilingTableRow {
  r: number; label: string; path: string; grp: string; depth: number; notes: string[];
  values: (number | null)[]; acodes: (string | null)[]; conceptId?: string | null; stdConceptId?: string | null;
  rowKey?: string | null; negated?: boolean | null; units?: (string | null)[] | null;
}

export interface ServerColPeriod {
  type?: string | null;
  start?: string | null;
  end?: string | null;
}

export interface ServerFilingTable {
  tableId: string; rceptNo: string; company: string; title: string; noteNo: string | null;
  rceptDate?: string | null; basis: string; period: string; unit: string;
  caption?: string[]; cols: string[]; colPeriods?: (ServerColPeriod | null)[]; rows: ServerFilingTableRow[];
  headerRows?: number; labelCols?: number; raw?: [string, string, number, number, number][][];
}

export interface ServerDashboardResponse {
  values: MetricValue[];
  missing: { metric: string; company: string; basis: string; period: string; reason: string }[];
  dataset?: { version?: string; built_at?: string; builtAt?: string; source?: string; unit?: string };
}

/** GET /filings/search?q=: 공시 표 검색(research → retrieval /internal/v1/filings/search). */
export function searchFilings(q: string, signal?: AbortSignal): Promise<ServerFilingSearchItem[]> {
  return call("GET", `/filings/search?q=${encodeURIComponent(q)}`, undefined, signal);
}

/** GET /filings/tables/{id}: 공시 표 본문(research → retrieval /internal/v1/filings/tables/{id}). */
export function fetchFilingTable(tableId: string, signal?: AbortSignal): Promise<ServerFilingTable> {
  return call("GET", `/filings/tables/${encodeURIComponent(tableId)}`, undefined, signal);
}

/** POST /dashboard/charts 요청 본문(#452, #482). analysisId가 있으면 서버가 해당 분석의 데이터 판·기준 시점을 적용한다. */
export interface ChartSpecRequest {
  kind: string;
  company?: string;
  period?: "y" | "q";
  basis?: "consolidated" | "separate";
  unit?: "eok" | "bil" | "tril";
  analysisId?: number;
}
/** POST /dashboard/charts: 공통 시각화 스펙 ChartSpec v1(research → retrieval /internal/v1/viz/chart, docs/ai/visualization.md 3장). */
export function fetchChartSpec(req: ChartSpecRequest, signal?: AbortSignal): Promise<ChartSpec> {
  return call("POST", "/dashboard/charts", req, signal);
}

/** GET /dashboard?from=&to=: 대시보드 지표 값(research → retrieval /internal/v1/financials/metrics). */
export function fetchDashboard(from: string, to: string, signal?: AbortSignal): Promise<ServerDashboardResponse> {
  return call("GET", `/dashboard?from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}`, undefined, signal);
}

// ---------- 캔버스 AI 프롬프트 카드 배치 (#526 · #527 · #528, PR #532 계약) ----------
export type ServerCardPlanCard =
  | { key: string; kind: "table"; tableId: string; rows?: number[] | null; cols?: number[] | null; vcol?: number | null; reason?: string | null }
  | { key: string; kind: "compare"; sources: string[]; openChart?: boolean; reason?: string | null }
  | { key: string; kind: "dash"; panel: string; reason?: string | null }
  | { key: string; kind: "doc"; documentId: string | number; reason?: string | null }
  | { key: string; kind: "news"; articleId: string; reason?: string | null };

export interface ServerCardPlanLink {
  source: string;
  target: string;
  memo?: string | null;
}

export interface ServerCardPlanResponse {
  id: number;
  canvasId: number;
  jobId: number;
  status: Job["status"];
  errorMessage: string | null;
  asOfDate: string | null;
  prompt: string;
  requestedBy: number;
  canvasLastSeq: number;
  createdAt: string;
  droppedCount?: number;
  warnings: string[];
  plan: { cards: ServerCardPlanCard[]; links: ServerCardPlanLink[] } | null;
}

/** POST /card-plans: 프롬프트 카드 배치안 작업 시작(202 + { jobId, planId }). 기준 시점은 서버가 캔버스 분기에서 계산한다. 편집 권한이 없으면 403 K002. */
export function startCardPlan(
  canvasId: string,
  prompt: string,
  signal?: AbortSignal,
): Promise<{ jobId: number; planId: number }> {
  if (!/^[1-9]\d*$/.test(canvasId)) return Promise.reject(new Error("서버에서 열린 캔버스를 확인해 주세요."));
  return call("POST", "/card-plans", {
    canvasId: Number(canvasId),
    prompt: prompt.trim(),
  }, signal);
}

/** GET /card-plans/{planId}: 프롬프트 카드 배치안 결과 조회(캔버스 권한자만 조회). */
export function getCardPlan(planId: string | number, signal?: AbortSignal): Promise<ServerCardPlanResponse> {
  return call("GET", `/card-plans/${encodeURIComponent(String(planId))}`, undefined, signal);
}

/** 프롬프트 카드 배치 요청 실패를 화면 안내 문구로 바꾼다. */
export function promptLayoutErrorMessage(err: unknown): string {
  if (err instanceof DOMException && err.name === "AbortError") {
    return "요청이 취소되었거나 시간이 초과되었습니다.";
  }
  if (err instanceof SyncError) {
    if (err.status === 0) return "서버에 연결할 수 없습니다. 잠시 후 다시 시도해 주세요.";
    if (err.code === "K002") return "편집 권한이 있어야 AI 카드 배치를 실행할 수 있습니다.";
    if (err.code === "K001") return "이 캔버스를 볼 권한이 없습니다.";
    if (err.status === 403) return "작업 상태를 확인할 권한이 없습니다.";
    if (err.code === "C001") return err.message || "문장은 공백 제외 1~500자로 입력해 주세요.";
    return err.message || "카드를 구성하지 못했습니다. 잠시 후 다시 시도해 주세요.";
  }
  return err instanceof Error && err.message ? err.message : "카드를 구성하지 못했습니다.";
}

// ---------- AI 요약 (#627 · #660 계약 · #628 · #658 화면 · #630 · #657 backend) ----------
/** GET /summaries/{id} 응답. result는 요약 에이전트 결과(#627)이고 작업이 끝나기 전에는 null이다. */
export interface ServerSummaryResponse {
  id: number;
  canvasId: number;
  jobId: number;
  status: Job["status"];
  errorMessage: string | null;
  asOfDate: string | null;
  /** 예전(#660 이전) 실행의 지시. 새 실행은 null */
  instruction?: string | null;
  selectedCardIds: string[];
  /** 실행할 때의 근거 카드 스냅샷. 화면이 지금 카드와 견주어 "근거 바뀜"을 표시한다 */
  evidenceCards?: ServerCard[] | null;
  /** 실행할 때 근거 카드 사이의 연결과 선 메모 */
  evidenceLinks?: { source: string; target: string; memo?: string | null }[] | null;
  result: {
    /** 3: AI 해석(insights) 추가(#713). 2: 주장 없는 결과(#660). 1 또는 없음: 주장(claims)이 있던 예전 결과 */
    schemaVersion?: number | null;
    summary?: {
      title?: string | null;
      /** 차트 0~2개. spec은 ChartSpec v1(camelCase). 예전 실행 · 가짜 모드에는 없을 수 있다 */
      charts?: { key?: string | null; spec?: unknown }[] | null;
      /** 예전 결과(schemaVersion 1)에만 있다 */
      claims?: { text: string; cites?: string[] | null }[] | null;
      body?: string | null;
      /** AI 해석 0~3개(schemaVersion 3). 예전 결과에는 칸이 없다 */
      insights?: { key?: string | null; text?: string | null; cites?: string[] | null; paragraph?: number | null }[] | null;
      gaps?: string[] | null;
      cites?: { cite: string; cardId?: string | null; label?: string | null; source?: string | null; publishedDate?: string | null }[] | null;
    } | null;
    meta?: { skippedCards?: { cardId?: string | null; reason?: string | null }[] | null; warnings?: string[] | null } | null;
  } | null;
}

/** POST /summaries: 요약 작업 시작(202 + { jobId, summaryId }). 지시 입력은 없다(#660). 기준 시점 · 허용 문서는 서버가 정한다. 편집 권한이 없으면 403 K002. */
export function startSummary(canvasId: string, selectedCardIds: string[], signal?: AbortSignal): Promise<{ jobId: number; summaryId: number }> {
  if (!/^[1-9]\d*$/.test(canvasId)) return Promise.reject(new Error("서버에서 열린 캔버스를 확인해 주세요."));
  return call("POST", "/summaries", { canvasId: Number(canvasId), selectedCardIds }, signal);
}

/** GET /summaries/{id}: 요약 결과 하나(그 캔버스 보기 권한 이상). */
export function getSummary(id: string | number, signal?: AbortSignal): Promise<ServerSummaryResponse> {
  return call("GET", `/summaries/${encodeURIComponent(String(id))}`, undefined, signal);
}

/**
 * AI 카드(요약 · 애널리스트 의견) 요청 실패를 화면 안내 문구로 바꾼다. 서버 문구(400 C001 · 409 P005 등)는 그대로 보인다.
 *
 * @param name 기능 이름("AI 요약", "애널리스트 Agent")
 */
function aiCardErrorMessage(err: unknown, name: string, fallback: string): string {
  if (err instanceof DOMException && err.name === "AbortError") return "요청이 취소되었거나 시간이 초과되었습니다.";
  if (err instanceof SyncError) {
    if (err.status === 0) return "서버에 연결할 수 없습니다. 잠시 후 다시 시도해 주세요.";
    if (err.code === "K002") return `${name} 실행은 편집 권한이 있어야 할 수 있습니다.`;
    if (err.code === "K001") return "이 캔버스를 볼 권한이 없습니다.";
    if (err.status === 403) return "작업 상태를 확인할 권한이 없습니다.";
    return err.message || `${fallback} 잠시 후 다시 시도해 주세요.`;
  }
  return err instanceof Error && err.message ? err.message : fallback;
}
export const summaryErrorMessage = (err: unknown) => aiCardErrorMessage(err, "AI 요약", "요약을 만들지 못했습니다.");
export const analystViewErrorMessage = (err: unknown) => aiCardErrorMessage(err, "애널리스트 Agent", "애널리스트 Agent 결과를 만들지 못했습니다.");

// ---------- 애널리스트 의견 (#656 · #658 화면 · #657 backend api-spec 7.10) ----------
/** 투자의견 · 목표가 방향 하나: 라벨과 3분류 확률(0~1). */
export interface ServerLabelProbs<L extends string> { label: L; probs: Partial<Record<L, number>> }
/** GET /analyst-views/{id} 응답. result는 끝나기 전에는 null이다. */
export interface ServerAnalystViewResponse {
  id: number;
  canvasId: number;
  jobId: number;
  status: Job["status"];
  errorMessage: string | null;
  asOfDate: string | null;
  company: string;
  selectedCardIds: string[];
  evidenceCards?: ServerCard[] | null;
  evidenceLinks?: { source: string; target: string; memo?: string | null }[] | null;
  result: {
    schemaVersion?: number;
    company?: string;
    opinion?: ServerLabelProbs<"BUY" | "HOLD" | "SELL"> | null;
    targetDirection?: ServerLabelProbs<"UP" | "KEEP" | "DOWN"> | null;
    currentPrice?: { value: number; unit?: string | null; date?: string | null } | null;
    /** 기준 시점까지의 최근 종가(제안, 계약에 아직 없음 #657): 목표주가 방향 차트의 선 */
    priceHistory?: { date: string; close: number }[] | null;
    agenda?: { keyword: string; weight?: number | null }[] | null;
    summary?: {
      title?: string | null;
      body?: string | null;
      cites?: { cite: string; cardId?: string | null; label?: string | null; source?: string | null; publishedDate?: string | null }[] | null;
    } | null;
    evidenceCardIds?: string[] | null;
    meta?: { missingInputs?: string[] | null; warnings?: string[] | null; skippedCards?: { cardId?: string | null; reason?: string | null }[] | null } | null;
  } | null;
}

/** POST /analyst-views: 애널리스트 의견 작업 시작(202 + { jobId, analystViewId }). 같은 카드 묶음 · 회사로 끝나지 않은 실행이 있으면 그 실행을 돌려준다. */
export function startAnalystView(canvasId: string, selectedCardIds: string[], company: string, signal?: AbortSignal): Promise<{ jobId: number; analystViewId: number }> {
  if (!/^[1-9]\d*$/.test(canvasId)) return Promise.reject(new Error("서버에서 열린 캔버스를 확인해 주세요."));
  return call("POST", "/analyst-views", { canvasId: Number(canvasId), selectedCardIds, company }, signal);
}

/** 둘러보기 연간 애널리스트 Agent 상태(backend 7.11). READY일 때만 result가 있다 */
export type AnalystInsightStatus = "READY" | "PENDING" | "FAILED" | "NONE";
/** GET /analyst-insights?company=&year= 응답(backend 7.11, #669). result는 7.10 결과 모양 + year + evidenceTables(표 셀) */
export interface ServerAnalystInsightResponse {
  company: string;
  year: number;
  status: AnalystInsightStatus;
  analystInsightId: number | null;
  jobId: number | null;
  asOfDate: string | null;
  dataVersionId?: number | null;
  errorMessage: string | null;
  createdAt?: string | null;
  droppedCiteCount?: number | null;
  result: (ServerAnalystViewResponse["result"] & { year?: number; evidenceTables?: { tableId: string; rows?: number[] | null; cols?: number[] | null }[] | null }) | null;
}

/** GET /analyst-insights: 회사 · 연도의 연간 애널리스트 Agent 결과와 상태(로그인한 사용자 모두). 조회는 새로 만들지 않는다. */
export function getAnalystInsight(company: string, year: number, signal?: AbortSignal): Promise<ServerAnalystInsightResponse> {
  return call("GET", `/analyst-insights?company=${encodeURIComponent(company)}&year=${year}`, undefined, signal);
}

/** 관리자 실행으로 새로 시작한 연간 애널리스트 Agent 하나(backend 7.11) */
export interface AnalystInsightStarted { analystInsightId: number; jobId: number; company: string; year: number }

/**
 * POST /analyst-insights/runs(관리자, backend 7.11, #860): 비운 회사 · 연도는 전체를 뜻한다.
 * 이미 결과가 있거나 만드는 중인 것은 서버가 건너뛰고 응답에 싣지 않는다. 쓸 데이터가 없으면 409 P005.
 */
export function startAnalystInsights(target: { company?: string; year?: number }): Promise<AnalystInsightStarted[]> {
  return call("POST", "/analyst-insights/runs", target);
}

/**
 * POST /analyst-insights/{id}/to-canvas(backend 7.11, #679): 연간 결과를 그 캔버스의 애널리스트 Agent 실행(7.10)으로 복사한다(AI를 다시 부르지 않음).
 * cards는 함께 놓을 근거 표 카드(화면이 만든 UUID와 결과 evidenceTables 안의 셀). 화면은 같은 ID로 add_card, 돌려받은 analystViewId로 add_analyst_view를 한 묶음으로 보낸다.
 * 오류: 409 P006(결과 없음) · P007(캔버스 기준 시점보다 뒤), 400 C001, 403 K002 등은 서버 문구 그대로 보인다.
 */
export function insightToCanvas(insightId: number, canvasId: string, cards: { id: string; tableId: string; rows: number[]; cols: number[] }[], signal?: AbortSignal): Promise<{ jobId: number; analystViewId: number }> {
  if (!/^[1-9]\d*$/.test(canvasId)) return Promise.reject(new Error("서버에서 열린 캔버스를 확인해 주세요."));
  return call("POST", `/analyst-insights/${insightId}/to-canvas`, { canvasId: Number(canvasId), cards }, signal);
}

/** GET /analyst-views/{id}: 애널리스트 의견 결과 하나(그 캔버스 보기 권한 이상). */
export function getAnalystView(id: string | number, signal?: AbortSignal): Promise<ServerAnalystViewResponse> {
  return call("GET", `/analyst-views/${encodeURIComponent(String(id))}`, undefined, signal);
}

// ---------- 보고서 생성 (#832 화면 · #830 backend api-spec 7.12 · 결과 계약 ai-contract 2.21) ----------
/** 계약 2.21 결과의 `report`. 저장 때 research가 범위를 다시 확인한 값이다. 칸이 빠질 수 있어 모두 선택으로 둔다 */
export interface ServerReportBody {
  title?: string | null;
  lead?: string | null;
  bundle?: { name?: string | null; cardIds?: string[] | null; memoCardIds?: string[] | null } | null;
  quarter?: string | null;
  asOfDate?: string | null;
  sections?: { heading?: string | null; blocks?: Record<string, unknown>[] | null }[] | null;
  notes?: string[] | null;
  opinions?: {
    company?: string | null; status?: string | null;
    opinion?: { label: string; probs?: Partial<Record<string, number>> | null } | null;
    targetDirection?: { label: string; probs?: Partial<Record<string, number>> | null } | null;
    agenda?: string[] | null; message?: string | null;
    model?: { name?: string | null; revision?: string | null } | null;
    currentPrice?: { value?: number | null; unit?: string | null; date?: string | null } | null;
    evidenceTypes?: { type?: string | null; name?: string | null; prob?: number | null }[] | null;
    missingInputs?: string[] | null;
  }[] | null;
  opinionsSkippedReason?: string | null;
  aiCards?: { cardId?: string | null; kind?: string | null; runId?: string | null; text?: string | null }[] | null;
  appendix?: { cardId?: string | null; kind?: string | null; label?: string | null; content?: Record<string, unknown> | null }[] | null;
  basis?: { cardId?: string | null; kind?: string | null; label?: string | null; usedInBody?: boolean | null }[] | null;
}
export interface ServerReportResult { schemaVersion?: number; report?: ServerReportBody | null; meta?: { warnings?: string[] | null } | null }

/** GET /reports/{id} 응답. runs는 bundleIndex 차례이고 result는 끝나기 전에는 null이다. */
export interface ServerReportResponse {
  reportId: number;
  canvasId: number;
  asOfDate: string | null;
  canvasLastSeq: number | null;
  createdAt: string;
  requestedBy: number | null;
  createdSource: string | null;
  runs: { runId: number; jobId: number; status: Job["status"]; errorMessage: string | null; bundleIndex: number;
    bundleName: string; bundleCardIds: string[]; result: ServerReportResult | null }[];
}

/** GET /reports?canvasId= 목록 한 줄(최근 순). 결과 본문은 없다. */
export interface ServerReportListItem {
  reportId: number;
  createdAt: string;
  requestedBy: number | null;
  createdSource: string | null;
  runs: { runId: number; status: Job["status"]; bundleName: string; title: string | null }[];
}

/** POST /reports: 묶음 1~5개로 보고서 생성 시작(202). 같은 묶음 집합으로 끝나지 않은 보고서가 있으면 그 보고서를 돌려준다. */
export function startReport(canvasId: string, bundles: { cardIds: string[] }[], signal?: AbortSignal): Promise<{ reportId: number; runs: { runId: number; jobId: number; bundleIndex: number }[] }> {
  if (!/^[1-9]\d*$/.test(canvasId)) return Promise.reject(new Error("서버에서 열린 캔버스를 확인해 주세요."));
  return call("POST", "/reports", { canvasId: Number(canvasId), bundles }, signal);
}

/** GET /reports/{id}: 보고서 하나와 묶음마다의 실행(그 캔버스 보기 권한 이상). */
export function getReport(reportId: string | number, signal?: AbortSignal): Promise<ServerReportResponse> {
  return call("GET", `/reports/${encodeURIComponent(String(reportId))}`, undefined, signal);
}

/** GET /reports?canvasId=: 캔버스의 보고서 목록(최근 순). */
export function listReports(canvasId: string, signal?: AbortSignal): Promise<ServerReportListItem[]> {
  return call("GET", `/reports?canvasId=${encodeURIComponent(canvasId)}`, undefined, signal);
}

/** 보고서 요청 실패를 화면 문구로 바꾼다. 서버 문구(400 C001 "캔버스가 바뀌었습니다…" 등)는 그대로 보인다. */
export const reportErrorMessage = (err: unknown) =>
  err instanceof SyncError && err.code === "K002" ? "보고서는 편집 권한이 있어야 만들 수 있습니다." : aiCardErrorMessage(err, "보고서", "보고서를 만들지 못했습니다.");

// ---------- 관리자 AI 설정 (관리자, backend api-spec 6.2, #986 · #987) ----------
// API 키는 쓰기 전용이라 어떤 응답에도 원문이 없다. 키 · 비밀번호는 요청 본문으로만 보내고 어디에도 두지 않는다
export type AiProvider = "openai" | "anthropic";
/** 기능별 모델의 키. 빈 칸 · 없는 기능은 기본 모델을 따른다 */
export type AiFeature = "prediction" | "analysis" | "summary" | "card_plan" | "report" | "analyst" | "ingest";
/**
 * 지금 설정. `source`가 `env`면 관리자 설정이 꺼져 각 서버 env로 돌고 나머지 칸은 null이다.
 * `keyRegistrationAvailable`이 false면 서버에 KMS 설정이 없어 키를 등록할 수 없다. 시각은 시간대 표기 없는 한국 시간
 */
export interface AiSettings {
  source: "admin" | "env"; version: number | null; provider: AiProvider | null; defaultModel: string | null;
  models: Partial<Record<AiFeature, string>> | null;
  apiKey: { last4: string; registeredBy: number | null; registeredAt: string } | null;
  updatedBy: number | null; updatedAt: string | null; keyRegistrationAvailable: boolean;
}
/** 저장 본문. 모델만 바꿀 때는 apiKey · password를 빼고, 키를 넣거나 제공자를 바꾸면 password가 필요하다 */
export interface AiSettingsUpdate { provider: AiProvider; defaultModel: string; models: Partial<Record<AiFeature, string>>; apiKey?: string; password?: string }
/** 설정 버전 하나(이력). `enabled`가 false면 관리자 설정을 끈 버전 */
export interface AiSettingsVersion { version: number; enabled: boolean; provider: AiProvider | null; defaultModel: string | null;
  models: Partial<Record<AiFeature, string>> | null; keyLast4: string | null; createdBy: number | null; createdAt: string }

/** 지금 설정. 관리자가 아니면 403 A004 */
export function fetchAiSettings(signal?: AbortSignal): Promise<AiSettings> {
  return call("GET", "/admin/ai-settings", undefined, signal);
}
/** 새 설정 버전을 저장한다. 비밀번호 틀림 403 S001(여러 번이면 429 A006), 키 필요 400 S003, 모델 이름 400 C001, KMS 없음 503 S002, auth에 닿지 못함 503 S004 */
export function saveAiSettings(body: AiSettingsUpdate): Promise<AiSettings> {
  return call("PUT", "/admin/ai-settings", body);
}
/** 관리자 설정을 끈다(키 폐기, env로 돈다). 응답은 `source: env` */
export function disableAiSettings(password: string): Promise<AiSettings> {
  return call("POST", "/admin/ai-settings/disable", { password });
}
/** 저장 전 연결 확인. apiKey를 빼면 저장된 키(같은 제공자)로 시험한다. 실패면 ok: false와 사유 */
export function testAiSettings(body: { provider: AiProvider; model: string; apiKey?: string }): Promise<{ ok: boolean; message: string | null }> {
  return call("POST", "/admin/ai-settings/test", body);
}
/** 설정 버전 이력(최근 100개, 최신순) */
export function fetchAiSettingsHistory(signal?: AbortSignal): Promise<AiSettingsVersion[]> {
  return call("GET", "/admin/ai-settings/history", undefined, signal);
}
