// 캔버스 상태 + 이벤트 큐. 화면은 로컬 상태로 즉시 갱신하고, 이벤트는 묶어서 서버로 보낸다.
// 서버가 이벤트 로그의 원본(source of truth)이며, 컨텍스트 층 해시를 돌려준다.
import { acceptHMRUpdate, defineStore, getActivePinia } from "pinia";
import type { HomePage } from "../router";
import { clampStampSize, STAMP_SIZE, type StampKind } from "./stamps";
import type { DocView } from "../components/docReport";
import { api, docTitle, type CanvasEvent, type Doc, type SourceTable } from "../api";
import { matchDashEvidencePair, panelEvidenceSources, panelOf } from "../local/dashboard";
import { resetChartSpecs } from "../local/chartSpec";
import { resetCompanies, setCompanies } from "../companies";
import { load as loadDart } from "../local/dart";
import { quarterIndex } from "../local/period";
import { tableColumnWithinQuarter } from "../local/server";
import type { Question, Session } from "../local/ai";
import { accessToken, ANALYSIS_SYNC_MODE, FILING_SYNC_MODE, refreshToken, setAccessToken, SYNC_MODE } from "../sync/config";
import { Outbox, SyncError } from "../sync/outbox";
import { SeqTracker } from "../sync/seq";
import { applyRemote } from "../sync/apply";
import { clearFresh, markFresh, noteAiEvent } from "../components/freshAi";
import { ADD_TYPES, cardOrigin, fromServerEvent, textTarget, type CardOrigin, type CanvasNotice, type CursorMessage, type EventsMessage, type PresenceMessage, type SharedViewport, type UserRef, type ViewportMessage, type ViewportRect } from "../sync/protocol";
import { ACCOUNT_REMOVED_MESSAGE, AUTH_LOST_MESSAGE, announceLogout, type AuthLostReason, authLostReason, canvasErrorMessage, changeCanvasQuarter, createCanvas, deleteCanvas, fetchCompanies, fetchDashboard, fetchMe, getActivities, getAnalysis, getDocument, getShares, listAnalyses, listCanvases, connectTabs, isCurrentSession, login as serverLogin, onAuthLost, openCanvas,
  postEvents as postServerEvents, putShares, renameCanvas, searchUsers, signup as serverSignup, versionsOf,
  fetchMembers, revokeRefreshToken, type AuthResult, type AuthUser, type CanvasShares, type CanvasSummary, type SignupInput } from "../sync/http";
import { connectCanvas, type RealtimeConnection } from "../sync/realtime";
import { fromSnapshot, replayEvents } from "../sync/snapshot";
import { mergeSessions, serverSession } from "../sync/analysisSessions";
import { buildCanvasPreview, type CanvasPreview } from "../components/canvasThumbnail";
import { isAiCardKind, isSummaryEvidenceLink } from "../components/summaryCard";

// 서버 모드 연동 객체. 반응형 상태(Pinia)에 넣지 않는다(클래스 내부 상태를 프록시로 감싸지 않게).
let outbox: Outbox | null = null;
let tracker: SeqTracker | null = null;
let connection: RealtimeConnection | null = null;
const sharesAskedFor = new Set<number>();
/** 도장에 닿는 이벤트(#245). 생성 컨텍스트 번호(rev) · 활동 로그에서 뺀다. 되돌리기 기록에는 원래 들어가지 않는다(add_stamp는 ADD_TYPES 밖, 이동은 출발점 없음) */
const stampTouched = new WeakSet<CanvasEvent>();
const serverDocIds = new Set<string>();
let serverReload = 0;
// 진행 중인 서버 분석 목록 읽기. 새로 읽거나 캔버스를 닫으면 취소해 결과를 버릴 요청이 쌓이지 않게 한다(#220)
let analysesCtl: AbortController | null = null;
let authAttempt = 0;  // 로그인·회원가입 요청 번호. 응답이 늦게 와도 가장 최근 요청만 반영
let navAttempt = 0;  // 화면 이동(open · goHome · logout) 차례. 저장(flush)을 기다리는 동안 더 최근 이동이 있으면 앞 이동은 화면을 바꾸지 않는다(#360)
let companiesAttempt = 0;  // 대상 회사 목록 요청 번호. 늦게 온 앞 응답이 새 목록을 덮지 않게(#903)
let nameEvents = 0;  // 실시간으로 이름을 받은 횟수. 이름 저장 응답보다 먼저 온 더 새로운 이름을 응답이 덮지 않게(#931)
let renamePending: { id: string; name: string; done: Promise<string> } | null = null;  // 저장 중인 이름. 창을 닫았다 다시 열어 같은 이름을 저장해도 요청은 한 번(#931)
let dashboardAttempt = 0;  // 대시보드 조회 요청 번호. 늦게 도착한 이전 응답이 최신 데이터·인증 상태를 덮지 않게
// 되돌리기 기록(#614): 내 조작만 기록하고 새로고침하면 사라진다. 되돌리기는 반대 이벤트를 보낸다(서버 변경 없음).
// 같은 동기 실행 안에서 기록된 조작(여러 카드 끌기 · AI 카드 구성 · 메모 카드+선 등)은 한 항목으로 묶는다.
type Pos = { x: number; y: number };
type TextEvent = "edit_memo" | "set_card_memo" | "set_link_memo";
type UndoOp =
  | { t: "add"; id: string; snap?: Card }   // snap: 되돌릴 때 떠 둔 카드(다시 실행에서 같은 ID로 다시 만든다)
  | { t: "link"; id: string; snap?: Link }
  | { t: "move"; id: string; from: Pos; to: Pos }
  | { t: "text"; type: TextEvent; id: string; from: string; to: string };
type UndoEntry = UndoOp[];
let undoStack: UndoEntry[] = [], redoStack: UndoEntry[] = [];
let openEntry: UndoEntry | null = null;  // 지금 동기 실행에서 쌓는 항목
let autoFlushHold = 0;  // 0보다 크면 조작마다 잡는 자동 저장(150ms)을 미룬다. AI 카드 구성이 놓기부터 정렬까지를 한 번에 저장할 때 쓴다(#712)
let recordPaused = false;  // 되돌리기 · 다시 실행 · 선 다시 잇기 중에는 기록하지 않는다
let replayEntry: UndoEntry | null = null;
const undoSent = new Map<CanvasEvent, UndoEntry>();  // 되돌리기로 보낸 이벤트 → 항목(서버가 거절하면 기록에서 뺀다)
const dragFrom = new Map<string, Pos>();  // 끌기 전 좌표(nudge가 처음 움직일 때 기억)
// 원인은 다른 사람의 변경일 수도, 기록하지 않는 내 조작(카드 · 선 지우기, 선 다시 잇기)일 수도 있어 단정하지 않는다
const UNDO_FAILED = "캔버스가 그사이 바뀌어 되돌릴 수 없습니다. 이 항목은 되돌리기 기록에서 뺐습니다.";
export const SUMMARY_LINK_NO_MEMO = "AI 카드의 근거 선에는 메모를 달 수 없습니다.";
function recordUndo(e: CanvasEvent, from?: Pos | string) {
  const id = String(e.card_id ?? e.link_id ?? "");
  const to = { x: Number(e.x), y: Number(e.y) };
  const op: UndoOp | null = ADD_TYPES.has(e.type) ? { t: "add", id }
    : e.type === "add_link" ? { t: "link", id }
    : e.type === "move_card" && typeof from === "object" ? (from.x === to.x && from.y === to.y ? null : { t: "move", id, from, to })
    : textTarget(e) && typeof from === "string" ? { t: "text", type: e.type as TextEvent, id, from, to: String(e.text ?? "") }
    : null;
  if (!op) return;
  redoStack = [];
  if (!openEntry) {
    undoStack.push(openEntry = []);
    if (undoStack.length > 100) undoStack.shift();
    queueMicrotask(() => { openEntry = null; });
  }
  openEntry.push(op);
}
/** 서버가 거절한 이벤트가 되돌리기로 보낸 것이면 그 항목을 기록에서 뺀다. 뺐으면 true */
function dropUndo(events: CanvasEvent[]): boolean {
  const hit = new Set(events.flatMap((e) => { const en = undoSent.get(e); undoSent.delete(e); return en ? [en] : []; }));
  undoStack = undoStack.filter((x) => !hit.has(x)); redoStack = redoStack.filter((x) => !hit.has(x));
  return hit.size > 0;
}
/** 글 되돌리기 대상의 지금 글. 대상이 없으면 undefined */
function undoText(s: { cards: Card[]; links: Link[] }, op: Extract<UndoOp, { t: "text" }>): string | undefined {
  if (op.type === "set_link_memo") { const l = s.links.find((x) => x.id === op.id); return l && (l.memo ?? ""); }
  const c = s.cards.find((x) => x.id === op.id);
  return op.type === "edit_memo" ? (c?.kind === "memo" ? c.text : undefined) : c && (c.memo ?? "");
}
function clearUndo() { undoStack = []; redoStack = []; openEntry = null; undoSent.clear(); dragFrom.clear(); }
/** 캔버스 되돌리기 단축키: Ctrl/Cmd+Z = 되돌리기, Ctrl/Cmd+Shift+Z = 다시 실행. 입력 중이면 브라우저 기본 동작에 맡긴다 */
export function undoShortcut(e: Pick<KeyboardEvent, "key" | "code" | "ctrlKey" | "metaKey" | "shiftKey" | "altKey">, typing: boolean): "undo" | "redo" | null {
  if (typing || e.altKey || !(e.ctrlKey || e.metaKey) || (e.code !== "KeyZ" && e.key.toLowerCase() !== "z")) return null;
  return e.shiftKey ? "redo" : "undo";
}

/** 서버 응답·메시지의 사람을 화면 이름으로. backend가 이름을 채운다(#149). 사용자가 없으면(삭제 등) ID로 보인다. */
const nameOfUser = (u: UserRef | null | undefined) => (u == null ? "다른 사용자" : u.name ?? `사용자 ${u.id}`);
/**
 * 사람 색 = 도장 색 = 캐릭터(#737). 사람마다 stella 캐릭터 하나와 그 캐릭터의 고유 색이 정해지고,
 * 도장 10종을 모두 내 캐릭터 · 내 색으로 쓴다(#245, 내 도장만 고름). 캔버스에 남은 도장만 보고도 누가 남겼는지 알 수 있다.
 * - `character`: 도장 그림의 캐릭터. `STAMP_KINDS`: 도장 종류(원본 파일 이름의 종류). 도장 이미지는 캐릭터 색으로 칠해 둔다.
 * - `on`: 이 색 바탕에 얹는 글자색(커서 이름표 · 따라가기 칩 · 아바타). `text`: 흰 바탕에 이 색으로 쓰는 글자색(따라가기 중지 버튼).
 *   대비 4.5:1 이상이 기본이다. 주황은 밝은 원본 도장 색 + 흰 글자를 쓰기로 해 색 위 글자만 3.1:1(예외)이고, 흰 바탕 글자는 진한 주황을 쓴다.
 * 사용자 ID 순서대로 돌려 쓰므로 이웃한 ID가 다른 색이 되도록 파랑 · 하늘, 주황 · 분홍을 떼어 둔다.
 */
export const STAMP_COLORS = [
  { key: "blue", name: "파랑", color: "#1D5ED0", character: "penguin", characterName: "펭귄", on: "#FFFFFF", text: "#1D5ED0" },
  { key: "orange", name: "주황", color: "#F06818", character: "carrot", characterName: "당근", on: "#FFFFFF", text: "#C3500D" },
  { key: "purple", name: "보라", color: "#6A4ED2", character: "fox", characterName: "여우", on: "#FFFFFF", text: "#6A4ED2" },
  { key: "pink", name: "분홍", color: "#E01D63", character: "rabbit", characterName: "토끼", on: "#FFFFFF", text: "#E01D63" },
  { key: "sky", name: "하늘", color: "#0B7FA3", character: "elephant", characterName: "코끼리", on: "#FFFFFF", text: "#0B7FA3" },
  { key: "green", name: "초록", color: "#18854C", character: "tiger", characterName: "호랑이", on: "#FFFFFF", text: "#18854C" },
] as const;
export type StampColor = (typeof STAMP_COLORS)[number];
export { STAMP_KINDS, STAMP_NAMES, isStampKind, type StampKind } from "./stamps";
export const COLLABORATOR_COLORS = STAMP_COLORS.map((c) => c.color);
/** 사용자의 묶음(사람 색 = 도장 색 · 캐릭터). 도장은 `STAMP_KINDS` 10종을 모두 이 캐릭터 · 색으로 쓴다. 음수 · 소수 ID도 안전하게 돌린다 */
export const collaboratorTone = (id: number): StampColor =>
  STAMP_COLORS[((Math.trunc(id) % STAMP_COLORS.length) + STAMP_COLORS.length) % STAMP_COLORS.length]!;
export const collaboratorColor = (id: number) => collaboratorTone(id).color;
/**
 * 캔버스 안에서 겹치지 않는 사람 색(#737 리뷰). 캔버스 멤버 순서(소유자 → 초대한 순)대로 6색을 나눠 주므로
 * 멤버 6명까지는 두 사람이 같은 색 · 캐릭터가 되지 않는다. 7번째부터는 다시 처음 색부터 돈다.
 * 명단에 없는 사람(명단을 아직 못 읽음 등)은 사용자 ID로 정한다. 멤버가 빠지면 그 뒤 사람들의 색이 한 칸씩 당겨진다.
 */
export function toneIn(order: readonly number[], id: number): StampColor {
  const i = order.indexOf(id);
  return i < 0 ? collaboratorTone(id) : STAMP_COLORS[i % STAMP_COLORS.length]!;
}
/** 캔버스 멤버 순서: 소유자 → 초대한 순(서버 공유 명단은 초대 순으로 온다). 중복은 앞의 것만 둔다 */
export const memberOrderOf = (ownerId: number | undefined, invited: readonly number[]): number[] =>
  [...new Set([...(ownerId == null ? [] : [ownerId]), ...invited])];
/** 사람 색을 쓰는 화면의 CSS 변수: `--c` 사람 색, `--c-on` 그 위 글자색, `--c-text` 흰 바탕 위 글자색. 팔레트 밖 색이면 흰 글자로 둔다 */
export function toneStyle(color: string): Record<string, string> {
  const t = STAMP_COLORS.find((c) => c.color === color);
  return { "--c": color, "--c-on": t?.on ?? "#FFFFFF", "--c-text": t?.text ?? color };
}
/** 시각을 활동 로그 표시(시:분)로. */
const hhmm = (d: Date) => d.toLocaleTimeString("ko-KR", { hour: "2-digit", minute: "2-digit" });

// memo: 카드 메모 (카드에 직접 적은 메모). 메모는 한 종류이고, 지시 · 근거 · 의견은 분석(검토)에서 에이전트가 가린다
export interface TableCard { id: string; kind: "table"; tableId: string; rows: number[]; cols: number[];
  vcol: number; edits: Record<string, number | null>; sort: { key: string | number; desc: boolean } | null;
  checked: boolean; x: number; y: number; memo?: string; autoEvidence?: boolean }
export interface CompareCard { id: string; kind: "compare"; sources: string[]; x: number; y: number; version: number; memo?: string }
export interface DocCard { id: string; kind: "doc"; docId: string; x: number; y: number; memo?: string }
// 메모 카드 (F-07): 다른 카드에 선으로 이어 다는 메모. 카드 메모 칸은 없음
// authorId: 단 사람의 사용자 id(예전 local 저장본에는 없어 이름으로 비교)
export interface MemoCard { id: string; kind: "memo"; author: string; authorId?: number; text: string; x: number; y: number; memo?: string }
// 시각화 카드: 고른 표 카드(sources)의 계정 대응 결과를 막대그래프로. 서버에는 비교 카드와 같은 계산(create_compare, view chart)으로 등록
export interface ChartCard { id: string; kind: "chart"; sources: string[]; compareId?: string; version: number; x: number; y: number; memo?: string }
// 대시보드 카드: 자료 검색 대시보드 패널을 캔버스로 가져온 것 (panel = DASH_PANELS id)
export interface DashCard { id: string; kind: "dash"; panel: string; x: number; y: number; memo?: string }
// AI 요약 카드(#628): 요약 에이전트(#627)가 쓴 글. 카드에는 실행 번호와 제목(text)만 두고 본문 · 근거는 실행 결과에서 읽는다.
// 사용자가 고치지 않는다. 다시 생성하면 같은 카드가 새 실행을 가리킨다(update_summary). 서버 실행 번호는 숫자, 로컬 예시는 문자열
export interface SummaryCard { id: string; kind: "summary"; summaryRunId: number | string; text: string; x: number; y: number; memo?: string }
// 애널리스트 의견 카드(#658): 고른 카드로 예측모델이 추정한 투자의견 · 목표가 방향과 요약. 요약 카드와 같이 실행 번호와 제목만 두고 나머지는 실행 결과에서 읽는다
export interface AnalystViewCard { id: string; kind: "analyst_view"; analystViewRunId: number | string; text: string; x: number; y: number; memo?: string }
// 카드 메모를 단 사람(이름 · id). 서버는 카드 메모 작성자를 주지 않아 서버에서 연 카드에는 없다
// createdSource · cardPlanRunId: 카드를 만든 경로(#569). stella가 만든 카드는 카드 밖 오른쪽 위에 스텔라 그림으로 표시(AiMark). 실행 번호는 남기기만 함
/**
 * 도장(#245). 카드가 아니라 반응 표시라 카드 목록(`cards`)과 따로 둔다: 선 · 카드 메모 · 고르기 · 분석 입력에 들어가지 않는다.
 * 서버에는 카드 종류 `stamp`로 저장된다(#763). 색 · 캐릭터는 찍은 사람(`authorId`)의 사람 색으로 그린다(#737 `toneOf`).
 */
export interface Stamp { id: string; stamp: StampKind; x: number; y: number; /** 크기를 바꿨을 때만(#888). 없으면 STAMP_SIZE */ size?: number; author: string; authorId?: number }
export type Card = (TableCard | CompareCard | DocCard | MemoCard | ChartCard | DashCard | SummaryCard | AnalystViewCard) & { memoBy?: string; memoById?: number } & CardOrigin;
// 선: 관계 태그 없음(에이전트가 판단). memo = 선 메모. rel은 예전 저장본 호환용
export interface Link { id: string; source: string; target: string; rel?: string; memo?: string; memoBy?: string; memoById?: number }  // memoBy · memoById: 선 메모를 단 사람
// 메모 3종 (카드 메모 · 메모 카드 · 선 메모). 왼쪽 메모 목록과 분석 입력에 씀
export interface Note { key: string; kind: "card" | "memo" | "link"; cardId?: string; linkId?: string; where: string; text: string; author?: string; mine?: boolean }
// 데이터 성격(강조색): dart 공시 / ir / news / internal / viz(비교·시각화·대시보드) / memo
// 팀 공유 목업: 같은 캔버스를 보는 팀원. 실제 서비스에서는 로그인 사용자와 이벤트 로그의 작성자
// 로그인: 사번 + 비밀번호(목업이라 아무 값이나 통과). 들어가면 캔버스 홈에서 볼 수 있는 캔버스를 고른다 (실제 서비스는 사내 SSO)
// 부서는 기획서 1장의 사업 조직
export const DEPTS = ["네트워크센터", "AIDC사업본부", "세일즈마케팅본부", "프로덕트브랜드본부"];
// 직무: 회원가입에서 고르는 목록(목업 구성원의 직무와 같음)
export const JOBS = ["재무기획", "네트워크 기술", "AIDC 사업", "세일즈", "상품", "부서장"];
// 사람은 backend와 같은 모양: id는 숫자(users PK), 사번(employeeNo)은 로그인 · 표시에만 쓴다
export const ALL_MEMBERS = [
  { id: 1, employeeNo: "1001", name: "이재무", dept: "네트워크센터", job: "재무기획" }, { id: 2, employeeNo: "1002", name: "박망", dept: "네트워크센터", job: "네트워크 기술" },
  { id: 3, employeeNo: "1003", name: "김센터", dept: "네트워크센터", job: "부서장" },
  { id: 4, employeeNo: "2001", name: "최예산", dept: "AIDC사업본부", job: "재무기획" }, { id: 5, employeeNo: "2002", name: "정데이터", dept: "AIDC사업본부", job: "AIDC 사업" },
  { id: 6, employeeNo: "2003", name: "한본부", dept: "AIDC사업본부", job: "부서장" },
  { id: 7, employeeNo: "3001", name: "오마케", dept: "세일즈마케팅본부", job: "재무기획" }, { id: 8, employeeNo: "3002", name: "윤영업", dept: "세일즈마케팅본부", job: "세일즈" },
  { id: 9, employeeNo: "4001", name: "서기획", dept: "프로덕트브랜드본부", job: "재무기획" }, { id: 10, employeeNo: "4002", name: "강상품", dept: "프로덕트브랜드본부", job: "상품" }];
/** 로그인한 사용자. local 목업과 서버 로그인이 같은 모양이다. job은 홈·왼쪽 패널 표시용 */
export interface CanvasUser { id: number; employeeNo: string; name: string; dept: string; job?: string;
  /** 서비스 역할(server 모드만). `ADMIN`이면 홈 왼쪽 메뉴에 회원 관리가 보인다(#230) */
  role?: "ADMIN" | "USER" }
/** 사람 찾기 결과·편집할 사람. local은 목업 구성원, server는 GET /users?q= 결과 */
export interface Person { id: number; employeeNo: string; name: string; dept: string; job: string }
export const memberOf = (name: string) => ALL_MEMBERS.find((m) => m.name === name);
export const memberById = (id: number) => ALL_MEMBERS.find((m) => m.id === id);
export const memberByEmployeeNo = (no: string) => ALL_MEMBERS.find((m) => m.employeeNo === no.trim());
export const who = (name: string) => { const m = memberOf(name); return m ? `${m.name} · ${m.dept} · ${m.job}` : name; };

// 캔버스(세션) 저장: 카드·연결 스냅숏 + 서버로 보낸 이벤트 로그. 다시 열면 이벤트를 새 세션에 재생한다
// ponytail: localStorage(같은 브라우저 안에서만 공유). 실제 서비스는 서버 이벤트 저장소
// 공유(F-08 권한 목업): 소유자와 직접 초대한 사람별 권한(편집 가능 / 보기 가능)만 둔다.
// 일반 액세스(회사 전체 보기)는 두지 않는다. 공유 설정은 소유자만 바꾼다 (docs/backend/api-spec.md 4장)
export type Role = "owner" | "edit" | "view";
// ownerId · share 키는 사용자 숫자 ID(share 키는 JSON이라 문자열 "3"). 예전 저장분은 사번 문자열("1001")이었다
// myRole: 서버 모드에서 서버가 알려 준 내 권한(목록 · 열기 응답). 있으면 공유 정보로 계산하지 않고 이 값을 쓴다
export interface CanvasMeta { id: string; name: string; dept: string; owner: string; updated: string; updatedBy: string; count: number;
  ownerId?: number | string; share?: Record<string, "edit" | "view">; quarter?: string; myRole?: Role;
  /** stella(telescope-cli)가 만든 페이지면 true. 홈 타일에 스텔라 그림으로 표시(#569) */
  byStella?: boolean }
/** 서버 목록 한 줄 → 화면 메타. 공유 명단은 목록에 없어 공유 창을 열 때 따로 읽는다(loadShares) */
export const metaOfServer = (s: CanvasSummary): CanvasMeta => ({
  id: String(s.id), name: s.name, dept: s.owner.dept ?? "", owner: nameOfUser(s.owner), ownerId: s.owner.id,
  updated: s.updatedAt, updatedBy: nameOfUser(s.updatedBy), count: s.cardCount, quarter: s.quarter, share: {}, myRole: s.myRole,
  ...(s.createdSource === "stela" ? { byStella: true } : {}) });
/**
 * 캔버스의 공유 정보(소유자 ID, 초대한 사람별 권한)를 돌려준다.
 * 예전 저장분은 사번으로 저장돼 있어(ownerId가 문자열) 숫자 ID로 바꿔 읽고, 공유 필드가 없으면 소유자만 있는 것으로 읽는다.
 */
export const shareOf = (m: CanvasMeta): { ownerId: number; share: Record<string, "edit" | "view"> } => {
  if (typeof m.ownerId === "number") return { ownerId: m.ownerId, share: m.share ?? {} };
  const ownerId = (m.ownerId ? memberByEmployeeNo(m.ownerId)?.id : undefined) ?? memberOf(m.owner)?.id ?? 0;
  const share = Object.fromEntries(Object.entries(m.share ?? {}).flatMap(([no, r]) => {
    const id = memberByEmployeeNo(no)?.id; return id ? [[String(id), r]] : [];
  }));
  return { ownerId, share };
};
export const ROLE: Record<Role, string> = { owner: "소유자", edit: "편집 가능", view: "보기 가능" };
export const when = (iso: string) => {
  const d = new Date(iso), m = Math.round((Date.now() - d.getTime()) / 60000);
  return m < 1 ? "방금" : m < 60 ? `${m}분 전` : m < 1440 ? `${Math.round(m / 60)}시간 전` : d.toLocaleDateString("ko-KR");
};
/** 페이지 이름 최대 길이(서버 검사 · DB 열과 같음) */
export const NAME_MAX = 200;
export const RENAME_FAILED = "이름을 바꾸지 못했습니다.";
/** 이름을 고치는 중에 다른 사람이 먼저 바꿨을 때의 안내 */
export const NAME_CHANGED = "다른 사람이 방금 이름을 바꿨습니다.";
/** 이름을 비워 저장했을 때의 이름. 서버 모드는 서버가 정한다 */
export const untitled = () => (SYNC_MODE === "server" ? "제목 없는 캔버스" : "제목 없는 페이지");
// 캔버스 분기: 만들 때 고름. 예전 저장분은 기본 분기로 읽음
/** 서버가 받는 분기 형식(#616 QuarterFormat). 원격 set_quarter는 선택지(QUARTERS) 밖이어도 이 형식이면 반영한다 */
export const QUARTER_FORMAT = /^\d{4}년 [1-4]분기$/;
export const QUARTERS = ["2025년 1분기", "2025년 2분기", "2025년 3분기", "2025년 4분기", "2026년 1분기", "2026년 2분기", "2026년 3분기", "2026년 4분기"];
// 대시보드 값의 기간(2025 · 2025Q1 · 2025Q1-Q3)에 맞는 표 열. 날짜(col_periods)를 먼저 보고, 날짜가 없는 열만 라벨로 찾는다
const pad2 = (n: number) => String(n).padStart(2, "0");
export function matchPeriodCol(t: SourceTable, period: string): number {
  const cps = t.col_periods;
  const hasDate = (i: number) => !!(cps?.[i]?.start || cps?.[i]?.end);
  const range = /^(\d{4})Q([1-4])-Q([1-4])$/.exec(period);
  if (range) {
    const [, y, sq, eq] = range;
    const startYm = `${y}-${pad2((Number(sq) - 1) * 3 + 1)}`;
    const endYm = `${y}-${pad2(Number(eq) * 3)}`;
    if (cps?.length) {
      const hit = cps.findIndex((cp) => !!cp && cp.start?.startsWith(startYm) && cp.end?.startsWith(endYm));
      if (hit >= 0) return hit;
    }
    const targetQ = quarterIndex(`${y}Q${eq}`);
    const byAbs = t.cols.findIndex((col, i) => !hasDate(i) && col.includes("누적") && quarterIndex(col) === targetQ);
    if (byAbs >= 0) return byAbs;
    const byExact = t.cols.findIndex((col, i) => !hasDate(i) && col.includes(period));
    if (byExact >= 0) return byExact;
    const isRelative = (col: string) => quarterIndex(col) === undefined && !/\b\d{4}\b/.test(col);
    const curCum = t.cols.findIndex((col, i) => !hasDate(i) && isRelative(col) && col.includes("당기") && col.includes("누적"));
    if (curCum >= 0) return curCum;
    return t.cols.findIndex((col, i) => !hasDate(i) && isRelative(col) && col.includes("누적"));
  }
  const singleQ = /^(\d{4})Q([1-4])$/.exec(period);
  if (singleQ) {
    const [, y, q] = singleQ;
    const startYm = `${y}-${pad2((Number(q) - 1) * 3 + 1)}`;
    const endYm = `${y}-${pad2(Number(q) * 3)}`;
    if (cps?.length) {
      const hit = cps.findIndex((cp) => !!cp && (
        (cp.start?.startsWith(startYm) && cp.end?.startsWith(endYm))
        || (cp.type === "instant" && (cp.end ?? cp.start)?.startsWith(endYm))
      ));
      if (hit >= 0) return hit;
    }
  }
  const annual = /^(\d{4})$/.exec(period);
  if (annual && cps?.length) {
    const y = annual[1];
    const hit = cps.findIndex((cp) => !!cp && (
      (cp.start?.startsWith(`${y}-01`) && cp.end?.startsWith(`${y}-12`))
      || (cp.type === "instant" && (cp.end ?? cp.start)?.startsWith(`${y}-12`))
    ));
    if (hit >= 0) return hit;
  }
  const pq = quarterIndex(period);
  return t.cols.findIndex((col, i) => {
    if (hasDate(i)) return false;
    const q = quarterIndex(col);
    return (pq !== undefined && q !== undefined && q === pq) || col.includes(period);
  });
}

const tableConcepts = (t: SourceTable) => {
  const s = new Set<string>();
  for (const r of t.rows) {
    if (r.conceptId) s.add(r.conceptId);
    if (r.stdConceptId) s.add(r.stdConceptId);
  }
  return s;
};
// 특정 표에서 (기간, 개념) 교차 셀의 숫자 값 목록을 꺼낸다. 매칭 열 · 행이 없거나 빈 셀(null)이 있으면 검증 불가(null)
function cellValues(t: SourceTable, period: string, conceptId: string): number[] | null {
  if (!conceptId) return null;
  const col = matchPeriodCol(t, period);
  if (col < 0) return null;
  const rows = t.rows.filter((r) => r.conceptId === conceptId || r.stdConceptId === conceptId);
  if (!rows.length) return null;
  const vals: number[] = [];
  for (const r of rows) {
    const v = r.values[col] ?? null;
    if (v === null) return null;
    vals.push(v);
  }
  return vals;
}
type EvidenceSource = ReturnType<typeof panelEvidenceSources>["tables"][number];
/** 대시보드 근거 표 고르기(#379). 같은 표(회사 · 기준 · 제목)가 공시마다 따로 오면(서버: 연간 공시마다 3개년 표)
 *  실제 출처 셀의 기간 · 개념 · 단위 · 값이 일치하고, 기준 시점(cutoff) 안의 원본 공시는 대체 공시도 기준 시점 안에 있을 때만
 *  다른 공시로 대체해 최소 장수만 남긴다. 확인할 수 없으면 원래 tableId를 유지한다 */
export function pickEvidenceTables(loaded: { src: EvidenceSource; t: SourceTable | null }[], cutoff?: number) {
  const groups = new Map<string, { src: EvidenceSource; t: SourceTable | null }[]>();
  for (const x of loaded) {
    const k = x.t ? `${x.t.company}|${x.t.basis}|${x.t.title}` : `missing|${x.src.tableId}`;
    groups.set(k, [...(groups.get(k) ?? []), x]);
  }
  const out: { src: EvidenceSource; t: SourceTable | null }[] = [];
  for (const g of groups.values()) {
    if (g.length === 1 || !g[0].t) { out.push(...g); continue; }
    const recent = [...g].sort((a, b) => (b.t!.rcept_date ?? b.t!.period).localeCompare(a.t!.rcept_date ?? a.t!.period));
    const conceptsById = new Map(recent.map((x) => [x.src.tableId, tableConcepts(x.t!)]));
    type Need = { orig: { src: EvidenceSource; t: SourceTable }; p: string; c: string; vals: number[] | null; origEligible: boolean };
    const left = new Map<string, Need>();
    for (const x of g) {
      const cs = x.src.conceptIds.length ? x.src.conceptIds : [""];
      for (const p of x.src.periods) {
        const origCol = matchPeriodCol(x.t!, p);
        const origEligible = cutoff !== undefined && origCol >= 0 && tableColumnWithinQuarter(x.t!, origCol, cutoff);
        for (const c of cs) left.set(`${x.src.tableId}\0${p}\0${c}`, { orig: { src: x.src, t: x.t! }, p, c, vals: cellValues(x.t!, p, c), origEligible });
      }
    }
    // 다른 공시로 대체할 때는 기간 · 개념 · 단위 · 셀 값이 모두 일치해야 하며, 기준 시점 안의 원본은 기준 시점 이후 공시로 대체하지 않는다
    const covers = (x: { src: EvidenceSource; t: SourceTable | null }, need: Need) => {
      const t = x.t!;
      if (x.src.tableId === need.orig.src.tableId) {
        return matchPeriodCol(t, need.p) >= 0 && (!need.c || conceptsById.get(x.src.tableId)!.has(need.c));
      }
      if (!need.vals || !t.unit || t.unit !== need.orig.t.unit) return false;
      if (need.origEligible) {
        const candCol = matchPeriodCol(t, need.p);
        if (candCol < 0 || !tableColumnWithinQuarter(t, candCol, cutoff)) return false;
      }
      const candVals = cellValues(t, need.p, need.c);
      return !!candVals && candVals.length === need.vals.length && candVals.every((v, i) => v === need.vals![i]);
    };
    // 남은 (기간, 개념) 출처를 가장 많이 채우는 표부터(같으면 최근 공시). 연간 3개년 표 5개 → 2025 · 2023 두 장
    for (;;) {
      const best = recent.map((x) => ({ x, covered: [...left.entries()].filter(([, need]) => covers(x, need)) }))
        .reduce((a, b) => b.covered.length > a.covered.length ? b : a);
      if (!best.covered.length) break;
      best.covered.forEach(([k]) => left.delete(k));
      const periods = [...new Set(best.covered.map(([, need]) => need.p))];
      const conceptIds = [...new Set(best.covered.map(([, need]) => need.c).filter(Boolean))];
      out.push({ src: { ...best.x.src, conceptIds, periods }, t: best.x.t });
    }
    // 어느 표에도 열 · 행이 없는 (기간, 개념) 쌍은 원래 출처 표로 남긴다(근거를 잃지 않게)
    for (const x of g) {
      const rest = [...left.entries()].filter(([, need]) => need.orig.src.tableId === x.src.tableId);
      if (!rest.length) continue;
      rest.forEach(([k]) => left.delete(k));
      const periods = [...new Set(rest.map(([, need]) => need.p))];
      const conceptIds = [...new Set(rest.map(([, need]) => need.c).filter(Boolean))];
      const prev = out.find((o) => o.src.tableId === x.src.tableId);
      if (prev) {
        prev.src = { ...prev.src, periods: [...new Set([...prev.src.periods, ...periods])], conceptIds: [...new Set([...prev.src.conceptIds, ...conceptIds])] };
      } else {
        out.push({ src: { ...x.src, periods, conceptIds }, t: x.t });
      }
    }
  }
  return out;
}

export const DEFAULT_QUARTER = "2026년 1분기";
export const quarterOf = (m?: CanvasMeta) => m?.quarter ?? DEFAULT_QUARTER;
// 사람 찾기 (공유 창 · 새 캔버스 창): 입력이 비면 추천(같은 부서 먼저), 입력하면 사번 · 이름 · 부서로 찾음. 최대 6명
export function findPeople(q: string, exclude: Set<number>, dept: string) {
  const t = q.trim(), rest = ALL_MEMBERS.filter((m) => !exclude.has(m.id));
  if (!t) return [...rest.filter((m) => m.dept === dept), ...rest.filter((m) => m.dept !== dept)].slice(0, 6);
  return rest.filter((m) => m.employeeNo.includes(t) || m.name.includes(t) || m.dept.includes(t)).slice(0, 6);
}
/** 사용자 u가 캔버스 m에서 가진 권한을 돌려준다. 소유자 → 직접 초대 권한 순으로 보고, 둘 다 아니면 권한 없음(null). */
export function roleOf(m: CanvasMeta, u: { id: number } | null): Role | null {
  if (!u) return null;
  if (m.myRole) return m.myRole;  // 서버 모드: 서버가 정한 내 권한
  const s = shareOf(m);
  if (s.ownerId === u.id) return "owner";
  return s.share[String(u.id)] ?? null;
}
// uploads: 이 캔버스 카드가 쓰는 업로드 문서(파서 요약본). 새로고침 뒤 같은 ID로 다시 등록해 카드가 사라지지 않게 함
interface Saved { meta: CanvasMeta; cards: Card[]; links: Link[]; stamps?: Stamp[]; seq: number; activity: { author: string; text: string; time: string }[]; log: CanvasEvent[]; uploads?: Doc[] }
const KEY = "telescope-canvas:v1";
// 분석 세션: 페이지 · 사용자별로 따로 저장하고, 결과는 고치지 않고 새로 쌓는다. 공유 결과의 조회 범위는 캔버스 권한을 따른다(docs/backend/api-spec.md 4장)
const AKEY = "telescope-analyses:v1";
const readA = (): Record<string, Session[]> => { try { return JSON.parse(localStorage.getItem(AKEY) ?? "{}"); } catch { return {}; } };
const writeA = (all: Record<string, Session[]>) => { try { localStorage.setItem(AKEY, JSON.stringify(all)); } catch { /* 저장 불가: 화면에서만 유지 */ } };
// 지운 세션: 결과는 그대로 두고 내 목록에서 숨길 세션(처음 세션 ID)만 따로 적는다
const HKEY = "telescope-analyses-hidden:v1";
const readH = (): Record<string, string[]> => { try { return JSON.parse(localStorage.getItem(HKEY) ?? "{}"); } catch { return {}; } };
const writeH = (all: Record<string, string[]>) => { try { localStorage.setItem(HKEY, JSON.stringify(all)); } catch { /* 저장 불가 */ } };
// 서버 분석 목록에서 결과를 읽을 최근 분석 수(분석마다 단건 조회 한 번). 넘는 오래된 분석은 목록에 보이지 않는다
const SERVER_ANALYSES_MAX = 20;
const readAll = (): Record<string, Saved> => { try { return JSON.parse(localStorage.getItem(KEY) ?? "{}"); } catch { return {}; } };
const writeAll = (all: Record<string, Saved>) => { try { localStorage.setItem(KEY, JSON.stringify(all)); } catch { /* 저장 불가(사생활 보호 모드 등): 화면에서만 유지 */ } };
const readAutoEv = (canvasId: string): Set<string> => {
  if (!canvasId) return new Set();
  try { return new Set(JSON.parse(localStorage.getItem(`${KEY}:auto-ev:${canvasId}`) ?? "[]") as string[]); } catch { return new Set(); }
};
const writeAutoEv = (canvasId: string, ids: Iterable<string>) => {
  if (!canvasId) return;
  try { localStorage.setItem(`${KEY}:auto-ev:${canvasId}`, JSON.stringify([...new Set(ids)])); } catch { /* 저장 불가 */ }
};
const now = () => new Date().toISOString();
const ACT: Record<string, string> = { add_card: "공시 표를 올림", add_doc: "자료를 올림", add_memo: "메모를 남김", edit_memo: "메모를 고침", set_card_memo: "카드 메모를 고침", set_link_memo: "선 메모를 고침", add_dash: "대시보드를 올림", add_summary: "AI 요약을 만듦", update_summary: "AI 요약을 다시 만듦",
  add_analyst_view: "애널리스트 Agent 카드를 만듦", update_analyst_view: "애널리스트 Agent 카드를 다시 만듦",
  create_compare: "비교 카드를 만듦", add_link: "카드를 연결함", remove_link: "연결을 지움",
  remove_card: "카드를 지움", clear_cards: "카드를 모두 지움", edit_cell: "값을 수정함", confirm_mapping: "계정 대응을 확정함",
  set_quarter: "기준 시점을 바꿈", set_name: "이름을 바꿈" };

// 예전 저장본 읽기: 프롬프트 → 메모, 메모 종류 · 선 관계는 버림. 이벤트 로그도 같이 바꿔 재생
function migrate(x: Saved) {
  for (const c of x.cards as unknown as { kind: string; prompt?: string; type?: string; memo?: string }[]) {
    if (c.kind === "prompt") c.kind = "memo";
    if (c.prompt != null) { if (c.kind !== "memo") c.memo ??= c.prompt; delete c.prompt; }
    delete c.type;
  }
  for (const l of x.links as (Link & { prompt?: string })[]) if (l.prompt != null) { l.memo ??= l.prompt; delete l.prompt; }
  const T: Record<string, string> = { add_prompt: "add_memo", edit_prompt: "edit_memo", set_card_prompt: "set_card_memo", set_link_prompt: "set_link_memo" };
  x.log = x.log.filter((e) => e.type !== "set_memo_type" && e.type !== "set_link").map((e) => (T[e.type] ? { ...e, type: T[e.type] } : e));
  // 선 메모 작성자: 저장본에 없으면 이벤트 로그의 마지막 set_link_memo 작성자로
  for (const l of x.links) if (l.memo && !l.memoBy) l.memoBy = [...x.log].reverse().find((e) => e.type === "set_link_memo" && e.link_id === l.id)?.author as string | undefined;
}

export const useCanvas = defineStore("canvas", {
  state: () => ({
    sessionId: crypto.randomUUID(),
    cards: [] as Card[],
    queue: [] as CanvasEvent[],
    seq: 0,
    lastChangedLayer: null as string | null,
    timer: 0 as number,
    unit: "eok" as "raw" | "bil" | "eok",  // 표시 단위만 바꿈 (이벤트 아님)
    overlay: { tableId: null as string | null, match: [] as number[], cardId: null as string | null },
    docOverlay: null as { docId: string; unitId?: string; view?: DocView } | null,  // IR·공시 문서 보고서 원본 창(#494). view: 카드에서 보던 보기(#783)
    docHighlight: null as { cardId: string; figureIdx?: number; unitId?: string; ready?: boolean; token?: number } | null,  // 근거 클릭 시 문서 카드 내부 강조(#494, #524)
    links: [] as Link[],
    stamps: [] as Stamp[],  // 도장(#245). 카드와 따로 둔다
    tags: {} as Record<string, string[]>,  // 카드별 개념 태그 (자동 연결용, 서버 계산)
    author: ALL_MEMBERS[0].name,
    activity: [] as { author: string; text: string; time: string }[],
    focus: null as string | null,  // 근거 ID를 눌러 강조한 카드
    active: null as string | null,  // 누른 카드: 그 카드와 이어진 카드만 밝게, 카드 메모 칸이 펼쳐짐
    selected: [] as string[],  // Shift로 여러 장 고른 카드 (표 생성 · 시각화 생성)
    openCharts: new Set<string>(),  // 비교 카드 중 시각화가 펼쳐진 카드 ID (저장하지 않음)
    analyses: [] as Session[],  // 이 페이지의 분석 세션 (최신이 앞). 서버 분석 모드는 캔버스 권한자 모두의 분석(#220)
    analysesPending: 0,  // 서버 분석 모드: 아직 끝나지 않은(검토 중) 분석 수. 끝나면 목록에 나타난다
    analysesError: "",  // 서버 분석 목록을 읽지 못했을 때 안내
    openedCanvasId: "",  // 서버 모드: 스냅샷 · 편집 번호까지 다 읽은 캔버스. 그 전에는 분석 목록을 읽지 않는다(덮어쓰기 · 잘못된 "이전 캔버스" 방지)
    analysesLoading: false,  // 서버 분석 목록을 읽는 중(빈 상태 대신 불러오는 중을 보인다)
    analyzing: false,  // 분석 화면에서 검토 · 질문이 진행 중(헤더 분석하기를 막는다)
    user: null as CanvasUser | null,
    // 서버 모드 새로고침: 저장된 토큰으로 본인을 조회하는 동안 로그인 화면이 깜빡이지 않게 비워 둔다
    restoring: SYNC_MODE === "server" && !!accessToken(),
    canvasId: "", canvasName: "",
    creating: false,  // 새 캔버스 창
    homePage: "pages" as HomePage,  // 홈 오른쪽에 보일 것
    kickedOut: false,  // 삭제·권한 없음으로 홈에 밀려남: 주소 기록을 쌓지 않고 바꿔 뒤로가기가 그 캔버스로 되돌아가지 않게(#360)
    pendingMembers: null as number | null,  // 승인 대기 인원(관리자). 모르면 null
    authNotice: "",  // 로그인 화면에 띄울 안내(사용 중 강퇴 #517 · 로그인 만료 #546로 로그아웃됨). 다시 로그인을 시도하면 지움
    log: [] as CanvasEvent[],  // 이 캔버스에서 서버로 보낸 이벤트 전체 (저장·재생용)
    saved: 0,  // 저장할 때마다 올려 목록을 다시 읽게 함
    rev: 0,  // 근거에 영향을 주는 조작마다 오름 (결과 패널의 "다시 생성" 안내 기준)
    error: "",  // 이벤트 반영·캔버스 복원 실패 안내
    rejectedSeq: 0,  // 서버가 저장 묶음을 거절해(4xx) 버린 횟수. 다시 보내도 저장되지 않으므로 "다시 저장"과 구분하는 데 쓴다(#628)
    // ---- 서버 모드(SYNC_MODE=server)에서만 쓰는 상태 ----
    serverRole: null as Role | null,  // 캔버스 열기 응답·권한 변경 알림의 내 권한
    serverQuarter: null as string | null,
    myNewMemo: null as string | null,  // 이 화면에서 내가 마지막으로 만든 메모 카드. 그 메모만 쓰는 중 · 자동 포커스로 연다
    serverCanvases: [] as CanvasMeta[],  // 캔버스 홈 목록(GET /canvases)
    serverPreviews: {} as Record<string, CanvasPreview>,  // 서버 모드 홈 썸네일 캐시(키: canvasId)
    previewLoading: {} as Record<string, boolean>,  // 서버 모드 홈 썸네일 조회 중 표시
    serverShares: null as CanvasShares | null,  // 지금 캔버스의 공유 명단(GET·PUT /shares). 공유 창을 열 때 읽는다
    people: {} as Record<number, string>,  // 실시간 메시지로 알게 된 사람 이름(커서·접속자 표시), 키는 사용자 ID
    cursors: {} as Record<string, { x: number; y: number }>,  // 다른 사람 커서(캔버스 좌표), 키는 사용자 ID
    viewports: {} as Record<string, ViewportRect>,  // 다른 사람이 보고 있는 영역(캔버스 좌표), 키는 사용자 ID(#637)
    lenses: {} as Record<string, string>,  // 다른 사람이 돋보기로 비추는 카드 ID, 키는 사용자 ID. 돋보기가 없으면 키가 없다(#965)
    present: [] as number[],  // 지금 이 캔버스에 들어와 있는 사람(사용자 ID)
    followingUserId: null as number | null,  // 현재 화면을 따라가고 있는 협업자 ID(#244, #637)
    followNotice: "",  // 따라가기 자동 종료 안내 문구(#244)
  }),
  getters: {
    // 볼 수 있는 캔버스 전부 (소유 · 초대 · 부서 · 회사 접근)
    // 서버 모드는 서버 목록(최근 수정 순으로 옴), 로컬 모드는 브라우저에 저장된 캔버스 중 권한이 있는 것
    canvases: (s): CanvasMeta[] => { void s.saved; if (SYNC_MODE === "server") return s.serverCanvases;
      return Object.values(readAll()).map((x) => x.meta).filter((m) => roleOf(m, s.user))
      .sort((a, b) => b.updated.localeCompare(a.updated)); },
    /** 로컬 모드 홈 썸네일 캐시: 저장본(s.saved)이 바뀔 때만 한 번 파싱한다. */
    localPreviews: (s): Record<string, CanvasPreview> => {
      void s.saved;
      if (SYNC_MODE === "server") return {};
      const out: Record<string, CanvasPreview> = {};
      for (const [id, x] of Object.entries(readAll())) {
        const docOf = (docId: string) => x.uploads?.find((d) => d.id === docId) ?? api.docs.get(docId);
        out[id] = buildCanvasPreview(x.cards ?? [], x.links ?? [], docOf, x.meta?.updated);
      }
      return out;
    },
    /** 홈 화면 썸네일 미리보기 조회(로컬 · 서버 공통). */
    previewOf(): (id: string) => CanvasPreview | null {
      return (id: string) => (SYNC_MODE === "server" ? this.serverPreviews[id] ?? null : this.localPreviews[id] ?? null);
    },
    /** 사람 이름(커서 · 접속자). 실시간 메시지로 받은 이름이 없으면 ID로 보인다 */
    nameOf: (s) => (id: number) => s.people[id] ?? `사용자 ${id}`,
    /** 지금 캔버스에 접속한 협업자 목록(중복 제거, 다른 협업자 먼저 · 본인은 마지막). */
    onlineCollaborators(): { id: number; name: string; color: string; isMe: boolean; isFollowing: boolean }[] {
      const me = this.user?.id;
      const unique = [...new Set(this.present)];
      return unique.map((id) => ({
        id,
        name: this.people[id] ?? (id === me && this.user?.name ? this.user.name : `사용자 ${id}`),
        color: toneIn(this.memberOrder, id).color,
        isMe: id === me,
        isFollowing: this.followingUserId === id,
      })).sort((a, b) => Number(a.isMe) - Number(b.isMe));
    },
    /** 현재 따라가고 있는 협업자 정보와 그 사람이 보고 있는 영역 · 커서. 영역을 아직 못 받았으면 null(받는 대로 맞춤) */
    followingUser(): { id: number; name: string; color: string; viewport: ViewportRect | null; cursor: { x: number; y: number } | null;
      lens: string | null } | null {
      if (this.followingUserId == null) return null;
      const id = this.followingUserId;
      return {
        id,
        name: this.people[id] ?? `사용자 ${id}`,
        color: toneIn(this.memberOrder, id).color,
        viewport: this.viewports[String(id)] ?? null,
        cursor: this.cursors[String(id)] ?? null,
        lens: this.lenses[String(id)] ?? null,  // 그 사람이 돋보기로 비추는 카드(#965)
      };
    },
    /** 지금 캔버스의 멤버 순서(사람 색을 나눠 주는 순서). 서버 모드는 공유 명단, 로컬 모드는 저장된 공유 정보 */
    memberOrder(): number[] {
      if (SYNC_MODE === "server") {
        const sh = this.serverShares;
        return sh ? memberOrderOf(sh.ownerId, sh.members.map((m) => m.userId)) : [];
      }
      const m = this.meta; if (!m) return [];
      const { ownerId, share } = shareOf(m);
      return memberOrderOf(ownerId, Object.keys(share).map(Number));
    },
    /** 사람 색 · 캐릭터(커서 · 접속자 · 따라가기 · 도장). 이 캔버스 안에서 겹치지 않게 멤버 순서로 정한다 */
    toneOf(): (id: number) => StampColor { return (id) => toneIn(this.memberOrder, id); },
    meta(): CanvasMeta | undefined { return this.canvases.find((m) => m.id === this.canvasId); },
    pageQuarter(): string { return this.serverQuarter || quarterOf(this.meta); },
    // 서버 모드는 서버가 알려 준 권한, 로컬 모드는 저장된 공유 정보로 계산. 메타가 없으면(권한이 풀림 등) 권한 없음
    role(): Role | null { return SYNC_MODE === "server" ? this.serverRole : this.meta ? roleOf(this.meta, this.user) : null; },
    readOnly(): boolean { return this.role === "view"; },
    canEdit(): boolean { return this.role === "owner" || this.role === "edit"; },  // 소유자 · 편집 권한만 편집
    isOwner(): boolean { return this.role === "owner"; },  // 기준 시점(분기)은 소유자만 바꾼다
    /** 내가 단 메모인지: id가 있으면 id로, 없으면(예전 local 저장본) 이름으로. 작성자를 모르면 남의 것으로 본다. 소유자도 예외 없음 */
    ownsMemo(): (id?: number, name?: string) => boolean {
      return (id, name) => (id != null ? id === this.user?.id : !!name && name === this.author);
    },
    // 이 캔버스에 권한 있는 사람 (활동 로그 목록, 공유 창)
    members(): (typeof ALL_MEMBERS[number] & { role: Role })[] {
      const m = this.meta; if (!m) return [];
      return ALL_MEMBERS.flatMap((p) => { const role = roleOf(m, p); return role ? [{ ...p, role }] : []; })
        .sort((a, b) => (a.role === "owner" ? -1 : b.role === "owner" ? 1 : 0));
    },
    // 카드 이름 (왼쪽 프롬프트 목록, 선 표시, 결과물의 작성 지시)
    cardTitle: (s) => (id: string) => {
      const c = s.cards.find((x) => x.id === id); if (!c) return id;
      if (c.kind === "table") {
        try { const t = api.tableInfo(c.tableId); return `${t.company} ${t.title}`; }
        catch {
          const st = api.tableStatus(c.tableId);
          if (st === "loading" || st === "idle") return `표 불러오는 중… (${c.tableId})`;
          if (st === "error") return `조회 실패 (${c.tableId})`;
          return `원본 없음 ${c.tableId}`;
        }
      }
      if (c.kind === "doc") { const d = api.docs.get(c.docId); return d ? docTitle(d) : id; }
      if (c.kind === "dash") return panelOf(c.panel)?.title ?? `패널 없음 ${c.panel}`;  // 패널 ID가 없어짐
      if (c.kind === "memo") return `${c.author} 메모`;
      if (c.kind === "summary") return c.text || "AI 요약";
      if (c.kind === "analyst_view") return c.text || "애널리스트 Agent";
      return "계정 대응 비교";
    },
    // 메모 3종 전부: 카드 메모, 메모 카드(이어진 카드 이름), 선 메모
    notes(): Note[] {
      const linkedTo = (id: string) => this.links.filter((l) => l.source === id || l.target === id).map((l) => this.cardTitle(l.source === id ? l.target : l.source));
      const mine = this.ownsMemo;
      return [...this.cards.flatMap((c): Note[] => c.kind !== "memo" && c.memo ? [{ key: "cm" + c.id, kind: "card", cardId: c.id, where: this.cardTitle(c.id), text: c.memo, author: c.memoBy, mine: mine(c.memoById, c.memoBy) }] : []),
        ...this.cards.flatMap((c): Note[] => c.kind === "memo" && c.text.trim() ? [{ key: "mc" + c.id, kind: "memo", cardId: c.id, where: linkedTo(c.id).join(", ") || "연결 없음", text: c.text.trim(), author: c.author, mine: mine(c.authorId, c.author) }] : []),
        ...this.links.flatMap((l): Note[] => l.memo ? [{ key: "lm" + l.id, kind: "link", linkId: l.id, where: `${this.cardTitle(l.source)} → ${this.cardTitle(l.target)}`, text: l.memo, author: l.memoBy, mine: mine(l.memoById, l.memoBy) }] : [])];
    },
    memos: (s) => s.cards.filter((c): c is MemoCard => c.kind === "memo" && !!c.text.trim()),
    latest: (s): Session | null => s.analyses[0] ?? null,
    // 분석에 영향을 주는 캔버스 내용의 지문 (좌표 · 화면 상태 · 출처 표시 제외). 마지막 분석과 다르면 "캔버스가 변경되었습니다"
    // createdSource · cardPlanRunId(#569)는 표시용이라 빼야 그 전에 저장한 분석의 지문과 그대로 맞는다
    // AI 카드(요약 #628 · 애널리스트 의견 #658)와 그 카드에 닿는 선은 AI가 쓴 글이라 뺀다(서버도 분석 입력에서 애널리스트 의견을 뺀다, #657)
    sig: (s) => JSON.stringify([s.cards.filter((c) => !isAiCardKind(c.kind)).map((c) => { const { x: _x, y: _y, ...r } = c as Card & { version?: number; checked?: boolean };
      delete r.version; delete r.checked; delete r.createdSource; delete r.cardPlanRunId; return r; }),
      s.links.filter((l) => !s.cards.some((c) => isAiCardKind(c.kind) && (c.id === l.source || c.id === l.target))).map((l) => [l.source, l.target, l.memo ?? ""])]),
    // 최신 분석의 카드별 지적 (캔버스 박스)
    flags(): Record<string, { level: "bad" | "warn"; text: string; ref?: string }[]> {
      const out: Record<string, { level: "bad" | "warn"; text: string; ref?: string }[]> = {};
      for (const f of this.latest?.review.findings ?? []) if (this.cards.some((c) => c.id === f.cardId)) (out[f.cardId] ??= []).push(f);
      return out;
    },
    checked: (s) => s.cards.filter((c): c is TableCard => c.kind === "table" && c.checked),
  },
  actions: {
    /** @param from 바꾸기 전 값(이동은 좌표, 글 수정은 글). 되돌리기 기록에 쓴다 */
    emit(e: CanvasEvent, from?: Pos | string) {
      if (this.blocked()) return;  // 이벤트 단계에서도 한 번 더 막음
      if (replayEntry) undoSent.set(e, replayEntry);
      else if (!recordPaused) recordUndo(e, from);
      this.queue.push({ author: this.author, ...e });  // 예시 메모처럼 작성자를 지정한 이벤트는 그대로
      outbox?.push(e);  // 서버 모드: 서버로 보낼 대기열에도 쌓음(작성자는 서버가 토큰으로 정함)
      const stamp = stampTouched.has(e);  // 도장은 생성 컨텍스트 · 활동 로그와 무관하다(#245)
      if (e.type !== "move_card" && !stamp) this.rev++;  // 이동은 생성 컨텍스트에 영향 없음
      if (ACT[e.type] && !stamp) this.activity.unshift({ author: this.author, text: ACT[e.type] + (e.card_id ? ` (${e.card_id})` : ""),
        time: new Date().toLocaleTimeString("ko-KR", { hour: "2-digit", minute: "2-digit" }) });
      clearTimeout(this.timer);
      if (!autoFlushHold) this.timer = window.setTimeout(() => { this.flush().catch((err) => console.error(err)); }, 150); // 드래그 등 연속 조작은 묶어서 전송
    },
    /**
     * 자동 저장을 미룬다(#712). 미루는 동안 쌓인 조작은 부른 쪽이 flush로 보내고 결과를 처리한다.
     * 반드시 releaseAutoFlush와 짝으로 부른다
     */
    holdAutoFlush() {
      autoFlushHold++;
      clearTimeout(this.timer);
    },
    /** 미룬 자동 저장을 푼다. 아직 보내지 않은 조작이 있으면 평소처럼 150ms 뒤 보낸다 */
    releaseAutoFlush() {
      autoFlushHold = Math.max(0, autoFlushHold - 1);
      if (autoFlushHold || (!this.queue.length && !outbox?.pending)) return;
      clearTimeout(this.timer);
      this.timer = window.setTimeout(() => { this.flush().catch((err) => console.error(err)); }, 150);
    },
    /** 대기 중인 조작을 보낸다. 남김없이 반영했으면 true (분석은 false면 시작하지 않는다). */
    async flush(): Promise<boolean> {
      const serverOk = await this.flushServer();
      if (!this.queue.length) return serverOk;
      const batch = this.queue.splice(0);
      let res;
      try {
        res = await api.postEvents(this.sessionId, batch);
      } catch (err) {  // 반영 못 한 조작은 저장 로그에 넣지 않고 큐 앞에 되돌려 다음 전송 때 다시 보냄
        console.error("이벤트 반영 실패", err);
        this.queue.unshift(...batch);
        this.error = "조작을 반영하지 못했습니다. 새로고침 후 다시 시도하세요.";
        return false;
      }
      this.log.push(...batch.filter((e) => e.type !== "move_card"));  // 서버가 받은 조작만 저장·재생 로그로
      this.tags = await api.cardTags(this.sessionId).catch(() => this.tags);
      this.lastChangedLayer = res.first_changed_layer;
      // 비교 카드는 서버 계산 결과를 다시 받아야 하므로 버전을 올린다
      for (const c of this.cards) if (c.kind === "compare" || c.kind === "chart") c.version++;
      // 카드 구성이 바뀌었으면 다음 질문에 대비해 prefix를 미리 채운다
      if (res.first_changed_layer && res.first_changed_layer <= "L2_workspace") api.warmup(this.sessionId).catch(() => {});
      this.save();
      return serverOk && !this.queue.length;
    },
    /**
     * 서버 모드: 대기열의 이벤트를 서버에 저장한다. 실패하면 같은 묶음을 다음에 다시 보내고,
     * 글 충돌(409 K003)이면 서버의 최신 글로 바꾸고 안내한다. 로컬 모드에서는 아무것도 하지 않는다.
     * 남김없이 저장했으면 true, 충돌 · 거부 · 재시도 대기 · 남은 묶음이 있으면 false.
     */
    async flushServer(): Promise<boolean> {
      if (!outbox || !this.canvasId) return true;
      const canvasId = this.canvasId;
      const result = await outbox.flush((batch) => {
        tracker?.markMine(batch.requestId);  // 응답보다 메시지가 먼저 올 수 있어 보내기 전에 표시
        return postServerEvents(canvasId, batch);
      });
      if (result.status === "conflict") {
        const { targetId, field, text } = result.conflict;
        const card = this.cards.find((c) => c.id === targetId), link = this.links.find((l) => l.id === targetId);
        if (field === "text" && card?.kind === "memo") card.text = text ?? "";
        else if (card) card.memo = text ?? undefined;
        else if (link) link.memo = text ?? undefined;
        this.error = "다른 사람이 먼저 고쳤습니다. 최신 글로 바꿨으니 확인한 뒤 다시 고쳐 주세요.";
        for (const e of result.batch.merged) undoSent.delete(e);  // 합쳐져 보내지 않은 이벤트
        if (dropUndo([...undoSent.keys()].filter((e) => { const t = textTarget(e); return t?.id === targetId && t.field === field; }))) this.error = UNDO_FAILED;
      } else if (result.status === "rejected") {
        this.rejectedSeq++;
        this.error = result.error.code === "K002" ? "보기 권한만 있습니다."
          : result.error.code === "K004" ? "다른 사람이 단 메모는 고치거나 지울 수 없습니다. 새로고침하면 서버 상태로 돌아갑니다."
          : result.error.code === "K005" ? "다른 사람이 찍은 도장은 옮기거나 크기를 바꾸거나 지울 수 없습니다."
          : "조작을 반영하지 못했습니다. 새로고침 후 다시 시도하세요.";
        const sent = [...result.batch.local, ...result.batch.merged];
        if (dropUndo(sent)) { this.error = UNDO_FAILED; void this.reloadFromServer(); }  // 화면을 서버 상태로 되돌린다
        // 도장 · 전체 지우기는 되돌리기 기록 밖이라 따로 본다: 거절되면 화면을 서버 상태로 맞춘다(#245, 전체 지우기는 도장도 지운다)
        else if (sent.some((e) => stampTouched.has(e) || e.type === "clear_cards")) void this.reloadFromServer();
      } else if (result.status === "retry") {
        this.error = "서버에 연결하지 못했습니다. 연결되면 다시 보냅니다.";
      } else if (result.status === "ok") {
        for (const e of [...result.batch.local, ...result.batch.merged]) undoSent.delete(e);
        this.syncCurrentPreview();
      }
      return (result.status === "ok" || result.status === "idle") && !outbox?.pending;
    },
    /** 서버 모드: 캔버스를 서버에서 다시 읽어 화면을 맞춘다(처음 열 때, 재접속, 번호 누락). 보내지 못한 조작을 먼저 보낸다. */
    async reloadFromServer() {
      if (!this.canvasId) return;
      const canvasId = this.canvasId, reload = ++serverReload;
      await this.flushServer();
      if (reload !== serverReload) return;
      tracker?.reset();
      this.openedCanvasId = "";
      let snapshot;
      try {
        snapshot = await openCanvas(canvasId);
      } catch (err) {
        if (reload !== serverReload) return;
        for (const id of serverDocIds) api.docs.delete(id);
        serverDocIds.clear();
        this.analyses = [];
        this.serverRole = null;
        console.error("캔버스 열기 실패", err);
        // 없는 캔버스·권한 없음(주소로 직접 들어온 경우 포함)은 홈으로. 연결 오류는 화면을 두고 재접속을 기다린다
        if (err instanceof SyncError && (err.status === 403 || err.status === 404)) { await this.goHome(true); this.error = "캔버스가 없거나 볼 권한이 없습니다."; return; }
        this.error = "캔버스를 열지 못했습니다. 권한이 없거나 연결이 끊겼을 수 있습니다.";
        return;
      }
      if (reload !== serverReload) return;
      const { cards, links, stamps } = fromSnapshot(snapshot, nameOfUser);
      const autoEv = readAutoEv(canvasId);
      for (const c of cards) if (c.kind === "table" && autoEv.has(c.id)) c.autoEvidence = true;
      const docIds = cards.flatMap((c) => c.kind === "doc" ? [c.docId] : []);
      await this.loadServerDocs(docIds);
      if (reload !== serverReload) return;
      // 처음 열 때(reset으로 비어 있음)는 브라우저 저장분으로 채우고, 같은 캔버스를 다시 읽을 때(재접속 · 번호 누락)는 보던 세션을 둔다.
      // 서버 분석 모드는 다른 사람 분석이 브라우저 저장분에 없어, 덮어쓰면 다시 읽기 전에 사라지고 단건 조회가 실패하면 되살릴 수 없다(#220)
      const analyses = ANALYSIS_SYNC_MODE === "server" && this.analyses.length ? this.analyses : this.readAnalyses();
      Object.assign(this, { cards, links, stamps, canvasName: snapshot.meta.name, serverRole: snapshot.meta.myRole, serverQuarter: snapshot.meta.quarter, analyses });
      this.upsertServerCanvas(snapshot.meta);  // 페이지 정보(cv.meta)가 홈을 거치지 않고 열어도 보이게
      this.syncCurrentPreview(snapshot.meta.updatedAt);
      this.loadActivities(canvasId, reload);
      outbox?.updateVersions(versionsOf(snapshot));
      if (snapshot.warnings.length) this.error = `'${snapshot.meta.name}' 캔버스 일부를 복원하지 못했습니다. 자료가 바뀌었을 수 있습니다.`;
      // 비교·태그는 아직 목업이 계산하므로 새 목업 세션에 지금 상태를 넣는다
      const sessionId = this.sessionId = crypto.randomUUID();
      await api.postEvents(sessionId, replayEvents(cards, links)).catch((err) => console.error(err));
      const tags = await api.cardTags(sessionId).catch(() => this.tags);
      if (reload !== serverReload) return;
      this.tags = tags;
      for (const c of this.cards) if (c.kind === "compare" || c.kind === "chart") c.version++;
      for (const d of tracker?.start(snapshot.lastSeq) ?? []) this.handleSeq(d);
      this.openedCanvasId = canvasId;
      // 캔버스 상태 · 편집 번호를 다 읽은 뒤 서버 분석 목록을 읽는다(#220). 위에서 analyses를 브라우저 저장분으로 채운 뒤라 순서가 중요하다
      void this.loadServerAnalyses();
    },
    cacheServerDoc(doc: Doc) {
      serverDocIds.add(doc.id);
      return api.registerDoc(doc);
    },
    async loadServerDocs(ids: string[], refresh = true) {
      const reload = serverReload;
      await Promise.all([...new Set(ids)].filter((id) => /^([1-9]\d*|news:.+)$/.test(id) && (refresh || !api.docs.has(id))).map(async (id) => {
        const doc = await getDocument(id).catch(() => null);
        if (reload !== serverReload) return;
        if (doc) {
          this.cacheServerDoc(doc);
          // 옛 기사 ID(별칭)로 부르면 서버는 새 ID의 Doc을 준다(#611). 카드는 옛 ID를 들고 있으므로 그 ID로도 등록한다
          if (doc.id !== id) this.cacheServerDoc({ ...doc, id });
        } else if (serverDocIds.delete(id)) api.docs.delete(id);
      }));
    },
    /** 서버 모드: 받은 이벤트 메시지를 번호 확인 후 반영한다. */
    onRemoteEvents(message: EventsMessage) {
      if (tracker) this.handleSeq(tracker.receive(message));
    },
    handleSeq(d: ReturnType<SeqTracker["receive"]>) {
      if (d.action === "gap") { this.reloadFromServer(); return; }
      if (d.action !== "apply" && d.action !== "own") return;
      outbox?.updateVersions(d.message.textVersions ?? {});
      if (d.action === "own") return;  // 내 조작은 이미 화면에 있다
      const author = nameOfUser(d.message.author), authorId = d.message.author?.id;
      const local = d.message.events.map(fromServerEvent);
      let changed = false;
      for (const e of local) {
        if (e.type === "set_quarter") {  // 카드·연결 상태가 아니라 apply.ts 대신 여기서. 서버 형식이 아니면 무시
          if (!QUARTER_FORMAT.test(String(e.to))) continue;
          this.setServerQuarter(this.canvasId, String(e.to));
        }
        if (e.type === "set_name") {  // 분기처럼 스토어에서 반영한다(#931). 빈 이름은 서버가 보내지 않으므로 무시
          if (typeof e.to !== "string" || !e.to.trim()) continue;
          nameEvents++;
          this.setServerName(this.canvasId, e.to, author);
        }
        const wasStamp = e.type === "add_stamp" || this.stamps.some((s) => s.id === e.card_id);
        if (applyRemote(this, e, author, authorId, d.message.source)) { changed = true; noteAiEvent(e); }
        if (wasStamp) { stampTouched.add(e); continue; }  // 도장은 활동 로그에 남기지 않는다(서버 활동 로그와 같음)
        if (ACT[e.type]) this.activity.unshift({ author, text: ACT[e.type], time: hhmm(new Date()) });
      }
      if (!changed) return;
      if (local.some((e) => e.type !== "move_card" && !stampTouched.has(e))) this.rev++;  // 이동 · 도장은 생성 컨텍스트에 영향 없음
      this.syncCurrentPreview();
      // 비교·태그 계산용 목업에도 같은 변경을 넣는다
      const sessionId = this.sessionId;
      const docs = this.loadServerDocs(local.flatMap((e) => e.type === "add_doc" ? [String(e.doc_id)] : []), false);
      Promise.all([api.postEvents(sessionId, local), docs]).then(async () => {
        const tags = await api.cardTags(sessionId).catch(() => this.tags);
        if (sessionId !== this.sessionId) return;
        this.tags = tags;
        for (const c of this.cards) if (c.kind === "compare" || c.kind === "chart") c.version++;
      }).catch((err) => console.error(err));
    },
    onRemoteCursor(m: CursorMessage) {
      if (m.user.id === this.user?.id) return;  // 보낸 사람도 받으므로 내 커서는 무시
      this.rememberPerson(m.user);
      this.cursors = { ...this.cursors, [m.user.id]: { x: m.x, y: m.y } };
    },
    onRemoteViewport(m: ViewportMessage) {
      if (m.user.id === this.user?.id) return;  // 보낸 사람도 받으므로 내 영역은 무시
      this.rememberPerson(m.user);
      this.viewports = { ...this.viewports, [m.user.id]: { x: m.x, y: m.y, width: m.width, height: m.height } };
      // 돋보기 상태(#965). 칸이 없으면(예전 서버 · 예전 파드) 돋보기 없음으로 본다. 같은 값이면 바꾸지 않아 다시 그리지 않는다
      const lens = typeof m.lens?.cardId === "string" ? m.lens.cardId : null;
      if ((this.lenses[m.user.id] ?? null) !== lens) {
        const { [m.user.id]: _, ...rest } = this.lenses;
        this.lenses = lens ? { ...rest, [m.user.id]: lens } : rest;
      }
    },
    onPresence(m: PresenceMessage) {
      this.rememberPerson(m.user);
      if (m.type === "join") {
        if (!this.present.includes(m.user.id)) this.present = [...this.present, m.user.id];
        this.ensureMemberOf([m.user.id]);
        // 새로 들어온 사람은 가만히 있는 사람의 화면을 모르므로 내 영역을 한 번 더 알린다(따라가기를 바로 시작할 수 있게)
        if (m.user.id !== this.user?.id) connection?.resendViewport();
        return;
      }
      this.present = this.present.filter((id) => id !== m.user.id);
      this.keepRemoteOf(new Set(this.present));
    },
    /** 접속자에 없는 사람의 커서 · 영역을 지우고, 따라가던 사람이 없으면 따라가기를 끝낸다 */
    keepRemoteOf(ids: Set<number>) {
      const keep = <T>(m: Record<string, T>) => Object.fromEntries(Object.entries(m).filter(([id]) => ids.has(Number(id))));
      this.cursors = keep(this.cursors);
      this.viewports = keep(this.viewports);
      this.lenses = keep(this.lenses);
      if (this.followingUserId != null && !ids.has(this.followingUserId)) {
        this.stopFollowing(`${this.nameOf(this.followingUserId)}님이 캔버스에서 나가 따라가기를 종료했습니다.`);
      }
    },
    /** 실시간 메시지의 사람 이름을 기억한다(커서 · 접속자 표시). 이름이 없으면(사용자 없음) 기억하지 않는다 */
    rememberPerson(u: UserRef) { if (u.name && this.people[u.id] !== u.name) this.people = { ...this.people, [u.id]: u.name }; },
    /**
     * 선택한 협업자의 화면을 따라가기 시작한다(#637). 본인이거나 접속해 있지 않으면 시작하지 않는다.
     * 그 사람의 영역을 아직 못 받았어도 시작하고, 화면은 영역이 오는 대로 맞춘다(들어온 사람에게는 모두가 영역을 다시 보낸다).
     */
    startFollowing(userId: number): boolean {
      if (userId === this.user?.id) return false;
      if (!this.present.includes(userId)) {
        this.stopFollowing("선택한 협업자가 현재 캔버스에 접속해 있지 않습니다.");
        return false;
      }
      this.followingUserId = userId;
      this.followNotice = "";
      return true;
    },
    /** 따라가기를 종료한다. 종료 사유가 있으면 화면 안내 문구로 남긴다. */
    stopFollowing(notice = "") {
      this.followingUserId = null;
      if (notice) this.followNotice = notice;
    },
    clearFollowNotice() {
      this.followNotice = "";
    },
    /** 실시간 접속자 스냅숏 반영. 스냅숏에 없는 사용자의 커서 · 영역을 정리하고, 대상이 사라졌으면 따라가기를 안전 종료한다. */
    onPresenceSnapshot(users: UserRef[]) {
      users.forEach((u) => this.rememberPerson(u));
      const ids = [...new Set(users.map((u) => u.id))];
      this.present = ids;
      this.keepRemoteOf(new Set(ids));
      this.ensureMemberOf(ids);
    },
    /** 실시간 연결이 끊겼을 때 커서 · 영역을 비우고, 따라가기 중이었다면 안전 종료한다. */
    onRealtimeDisconnected() {
      this.cursors = {};
      this.viewports = {};
      this.lenses = {};
      if (this.followingUserId != null) {
        this.stopFollowing("실시간 연결이 끊어져 따라가기를 종료했습니다.");
      }
    },
    /** 권한이 사라지거나 캔버스가 삭제되면 홈으로, 권한이 바뀌면 편집 도구를 맞춘다. */
    async onNotice(n: CanvasNotice) {
      if (String(n.canvasId) !== this.canvasId) return;
      if (n.type === "role_changed") { this.serverRole = n.role ?? null; this.serverShares = null; void this.loadSharesQuietly(); return; }
      await this.goHome(true);
      this.error = n.type === "deleted" ? "캔버스가 삭제되었습니다." : "이 캔버스를 볼 권한이 없습니다.";
    },
    /** 서버 모드: 캔버스의 실시간 연결을 열고 서버에서 읽는다. */
    async openServer(id: string) {
      this.closeServer();
      clearFresh();
      this.canvasId = id;
      outbox = new Outbox(undefined, (cardId) => { const c = this.cards.find((x) => x.id === cardId); return c && { x: c.x, y: c.y }; });
      tracker = new SeqTracker();
      connection = connectCanvas(id, {
        onEvents: (m) => this.onRemoteEvents(m),
        onCursor: (m) => this.onRemoteCursor(m),
        onViewport: (m) => this.onRemoteViewport(m),
        onPresence: (m) => this.onPresence(m),
        onPresenceSnapshot: (users) => { this.onPresenceSnapshot(users); },
        onNotice: (n) => { this.onNotice(n); },
        onConnected: () => { this.reloadFromServer(); },  // 재접속하면 놓친 변경이 있을 수 있어 다시 읽음
        onDisconnected: () => { this.onRealtimeDisconnected(); },
      });
      void this.loadSharesQuietly();
      await this.reloadFromServer();
    },
    /** 서버 모드: 공유 명단을 조용히 읽는다(사람 색 순서용). 실패하면 사용자 ID로 정한 색을 그대로 쓴다 */
    async loadSharesQuietly() {
      if (SYNC_MODE !== "server" || !this.canvasId) return;
      const id = this.canvasId;
      try { const s = await getShares(id); if (id === this.canvasId) this.serverShares = s; }
      catch { /* 색만 사용자 ID 기준으로 둔다 */ }
    },
    /** 명단에 없는 사람이 들어오면(그 사이 새로 초대됨) 명단을 다시 읽는다. 같은 사람은 캔버스마다 한 번만 */
    ensureMemberOf(ids: number[]) {
      if (SYNC_MODE !== "server" || !this.serverShares) return;
      const order = this.memberOrder;
      const fresh = ids.filter((id) => !order.includes(id) && !sharesAskedFor.has(id));
      if (!fresh.length) return;
      fresh.forEach((id) => sharesAskedFor.add(id));
      void this.loadSharesQuietly();
    },
    /** 서버 모드: 실시간 연결과 대기열을 닫는다(캔버스를 닫거나 바꿀 때). */
    closeServer() {
      serverReload++;
      clearUndo();
      analysesCtl?.abort(); analysesCtl = null;
      for (const id of serverDocIds) api.docs.delete(id);
      serverDocIds.clear();
      connection?.close();
      connection = null; outbox = null; tracker = null;
      sharesAskedFor.clear();
      Object.assign(this, { serverRole: null, serverQuarter: null, serverShares: null, cursors: {}, viewports: {}, lenses: {}, present: [], followingUserId: null, followNotice: "" });
      // 분석 목록 상태도 캔버스마다 새로(앞 캔버스의 검토 중 수 · 오류가 남지 않게, #220)
      Object.assign(this, { analysesPending: 0, analysesError: "", analysesLoading: false, openedCanvasId: "", analyzing: false });
    },
    /** 서버 모드: 내 커서 위치(캔버스 좌표)를 다른 사람에게 보낸다. */
    sendCursor(x: number, y: number) { connection?.sendCursor(x, y); },
    /** 서버 모드: 내가 보고 있는 영역(캔버스 좌표)을 다른 사람에게 알린다. 같은 값이면 보내지 않는다(#637). */
    sendViewport(rect: SharedViewport) { connection?.sendViewport(rect); },
    /**
     * 로그인 화면에서 들어감. server 모드는 backend 로그인(비밀번호 검사), local 모드는 목업 구성원(비밀번호 검사 없음).
     * 실패하면 오류를 던짐(문구는 authErrorMessage)
     */
    async signIn(employeeNo: string, password: string) {
      if (SYNC_MODE !== "server") { if (this.login(employeeNo) === false) throw new Error("사번을 확인하세요"); return; }
      return this.latestAuth(() => serverLogin(employeeNo.trim(), password));
    },
    /**
     * 회원가입 신청(#228). 승인 대기로 저장될 뿐 로그인하지 않으며 토큰도 받지 않는다(관리자 승인 후 로그인).
     * 가입한 사용자를 돌려준다. 그 사이 진행 중이던 로그인 응답은 버린다(화면이 가입 완료 안내로 바뀌었으므로).
     * backend가 필요해 server 모드에서만 됨
     */
    async signUp(input: SignupInput): Promise<AuthUser> {
      if (SYNC_MODE !== "server") throw new Error("회원가입은 서버 연결 모드(VITE_CANVAS_SYNC=server)에서만 할 수 있습니다.");
      ++authAttempt;
      return serverSignup(input);
    },
    /**
     * 로그인 요청이 끝나기 전에 다시 로그인하거나 회원가입 · 로그아웃하는 식으로 요청이 겹칠 수 있다.
     * 그 사이 더 새 요청이 있었으면 늦게 온 응답은 성공이든 실패든 버린다
     */
    async latestAuth(request: () => Promise<AuthResult>) {
      const n = ++authAttempt;
      let result: AuthResult;
      try { result = await request(); } catch (err) { if (n === authAttempt) throw err; return; }
      if (n !== authAttempt) return;
      return this.enter(result);
    },
    /** 서버 로그인 응답으로 들어감. 액세스 · 리프레시 토큰(#858)은 탭을 닫으면 사라지는 sessionStorage에 둠 */
    enter(result: AuthResult) {
      setAccessToken(result.accessToken, result.refreshToken);
      this.setServerUser(result.user);
    },
    setServerUser(u: AuthUser) {
      // 사용 중 강퇴(A009, #517)나 로그인 만료 · 무효(401, #546) 응답을 받으면 로그아웃하고 로그인 화면에 알린다
      onAuthLost((reason) => void this.authLost(reason));
      connectTabs();  // 복제한 탭과 새 토큰 · 로그아웃을 나눈다(#933)
      this.authNotice = "";
      this.user = { id: u.id, employeeNo: u.employeeNo, name: u.name, dept: u.dept ?? "", job: u.job ?? undefined, role: u.role };
      this.author = u.name;
      void this.loadDashboard();
      void this.loadCompanies();
    },
    /** 화면의 대상 회사 목록을 받는다(#903). 실패하면 지금 목록(처음 4곳 또는 앞서 받은 목록)을 그대로 쓴다 */
    async loadCompanies() {
      if (SYNC_MODE !== "server") return;
      const n = ++companiesAttempt;
      try {
        const list = await fetchCompanies();
        if (n === companiesAttempt) setCompanies(list);
      } catch { /* 회사 이름은 처음 목록으로도 보인다. 다음 로그인 · 새로고침 때 다시 받는다 */ }
    },
    /** 서버 공시 모드(FILING_SYNC_MODE=server)에서 대시보드 지표 값을 한 번 받는다. 실패하면 빈 값으로 두고 목업으로 되돌아가지 않는다. */
    async loadDashboard() {
      if (FILING_SYNC_MODE !== "server") return;
      const n = ++dashboardAttempt;
      const authN = authAttempt;
      const uid = this.user?.id ?? null;
      const isCurrent = () => n === dashboardAttempt && authN === authAttempt && (this.user?.id ?? null) === uid;
      resetChartSpecs();  // 둘러보기 ChartSpec도 새 사용자·데이터 판으로 다시 받는다
      try {
        const data = await fetchDashboard("2021", "2026");
        if (!isCurrent()) return;
        loadDart(data);
      } catch {
        if (!isCurrent()) return;
        loadDart({ values: [], missing: [] });
        this.error = "대시보드 데이터를 불러오지 못했습니다.";
      }
    },
    login(employeeNo: string) {  // local 모드: 목업 구성원 사번으로 들어감. 없는 사번이면 false
      const m = memberByEmployeeNo(employeeNo); if (!m) return false;
      this.user = { id: m.id, employeeNo: m.employeeNo, name: m.name, dept: m.dept, job: m.job }; this.author = m.name;
      try { sessionStorage.setItem(KEY + ":user", JSON.stringify(this.user)); } catch { /* 무시 */ }
      // 들어간 뒤 열 화면(주소 hash)은 App이 고른다(#360)
    },
    /** 주소로 들어온 캔버스 ID가 열 수 있는 모양인지(서버: 양의 정수, local: 저장된 캔버스) */
    canOpen(id: string) {
      // 서버 ID는 Java Long(양수, 최대 9223372036854775807). 범위를 넘으면 서버가 400을 주므로 홈으로 보낸다
      if (SYNC_MODE === "server") return /^[1-9]\d{0,18}$/.test(id) && (id.length < 19 || id <= "9223372036854775807");
      return this.canvases.some((m) => m.id === id);
    },
    /** 관리자: 승인 대기 인원을 다시 센다(홈 왼쪽 메뉴 `회원 관리` 옆 숫자). 실패하면 숫자를 비운다 */
    async loadPendingCount() {
      try { this.pendingMembers = (await fetchMembers("PENDING")).length; } catch { this.pendingMembers = null; }
    },
    async goHome(kicked = false) {
      const n = ++navAttempt;
      await this.flush(); if (n !== navAttempt) return;  // 저장은 끝까지 하되, 그 사이 다른 이동이 있었으면 화면을 닫지 않는다
      this.syncCurrentPreview(); this.save(); this.reset(); this.kickedOut = kicked && !!this.canvasId; this.canvasId = ""; this.canvasName = "";
    },
    /**
     * 사용 중에 로그인이 끊김: 강퇴(#517) · 토큰 만료 · 무효(#546). 여러 요청이 한꺼번에 실패해도 한 번만 처리하도록
     * 먼저 떼고, 로그아웃한 뒤 로그인 화면 안내를 남긴다
     */
    async authLost(reason: AuthLostReason) {
      if (!this.user) return;
      onAuthLost(null);
      await this.logout();
      this.authNotice = AUTH_LOST_MESSAGE[reason];
    },
    /**
     * 대기 중인 조작을 지금 사용자 이름으로 저장한 뒤 캔버스 상태를 비움 (다음 사용자가 이전 캔버스를 덮어쓰지 않게).
     * `revoke`: 로그아웃 버튼으로 나갈 때만 true. 리프레시 토큰이 있으면 서버에서 폐기한다(3.7, #859).
     * 응답을 기다리지 않으므로 실패 · 지연돼도 화면 로그아웃은 그대로 진행한다. 강퇴 · 만료로 끊길 때(authLost)는 부르지 않는다
     */
    async logout(revoke = false) {
      authAttempt++;  // 아직 진행 중인 로그인·회원가입 응답이 로그아웃 뒤에 들어오지 않게
      dashboardAttempt++;  // 진행 중인 대시보드 응답이 로그아웃 뒤에 반영되지 않게
      companiesAttempt++;  // 진행 중인 회사 목록 응답도 같다
      navAttempt++;  // 저장 중인 open · goHome이 로그아웃 뒤에 화면을 바꾸지 않게
      await this.flush(); this.save();
      this.reset(); this.canvasId = ""; this.canvasName = ""; this.user = null; this.homePage = "pages"; this.pendingMembers = null;
      this.serverCanvases = []; this.serverPreviews = {}; this.previewLoading = {};
      resetCompanies();
      if (SYNC_MODE === "server") {
        const refresh = revoke ? refreshToken() : null;  // 위 flush 중에 재발급되면 토큰이 바뀌므로 지우기 직전에 읽는다(#858)
        if (refresh) { void revokeRefreshToken(refresh); announceLogout(); }  // 복제한 탭도 함께 로그아웃한다(#933)
        setAccessToken(null); onAuthLost(null);
      }
      try { sessionStorage.removeItem(KEY + ":user"); } catch { /* 무시 */ }
    },
    async restoreUser() {  // 새로고침: server 모드는 저장된 토큰으로 본인 조회, local 모드는 저장된 사번
      if (SYNC_MODE === "server") {
        const token = accessToken();
        if (!token) { this.restoring = false; return; }
        this.restoring = true;
        // 응답을 기다리는 동안 로그인 화면에서 새로 로그인할 수 있다. 그때는 늦게 온 응답을 버린다(재발급으로 바뀐 토큰은 같은 로그인, #858)
        let me: AuthUser;
        try {
          me = await fetchMe();
        } catch (err) {
          // 만료(재발급도 안 됨) · 위조(#546) · 강퇴(A009, #517) 등: 토큰을 지우고 로그인 화면에 알린다. 네트워크 오류면 토큰을 남김. 그 사이 새로 로그인한 토큰은 지우지 않는다
          const reason = authLostReason(err);
          if (reason && isCurrentSession(token)) { setAccessToken(null); this.authNotice = AUTH_LOST_MESSAGE[reason]; }
          this.restoring = false;
          return;
        }
        this.restoring = false;
        if (!isCurrentSession(token)) return;
        // 본인 조회는 상태를 보지 않고 200을 준다(#515). 승인됨이 아니면(강퇴) A009와 같이 토큰을 지우고 알린다(#517 리뷰)
        if (me.status && me.status !== "APPROVED") { setAccessToken(null); this.authNotice = ACCOUNT_REMOVED_MESSAGE; return; }
        this.setServerUser(me);
      }
      // 예전 저장분은 { id: 사번 } 모양
      try { const u = JSON.parse(sessionStorage.getItem(KEY + ":user") ?? "null"); const no = u?.employeeNo ?? u?.id; if (typeof no === "string") return this.login(no); } catch { /* 무시 */ }
    },
    save() {
      // 서버 모드는 카드·목록·공유가 모두 서버에 있어 브라우저에 따로 저장하지 않는다(분석 세션은 pushAnalysis가 따로 저장)
      if (SYNC_MODE === "server" || !this.canvasId || !this.user) return;
      const all = readAll(), prev = all[this.canvasId]?.meta;
      if (prev && !["owner", "edit"].includes(roleOf(prev, this.user) ?? "")) return;  // 저장된 캔버스는 편집 권한이 있을 때만. 처음 저장(새 캔버스)은 통과
      all[this.canvasId] = { meta: { id: this.canvasId, name: this.canvasName, dept: prev?.dept ?? this.user.dept, owner: prev?.owner ?? this.author,
        updated: now(), updatedBy: this.author, count: this.cards.length, quarter: prev?.quarter, ...(prev ? shareOf(prev) : { ownerId: this.user.id, share: {} }) },
        cards: JSON.parse(JSON.stringify(this.cards)), links: this.links, stamps: this.stamps, seq: this.seq, activity: this.activity.slice(0, 200), log: this.log,
        uploads: SYNC_MODE === "local" ? this.cards.flatMap((c) => { const d = c.kind === "doc" ? api.docs.get(c.docId) : undefined; return d?.uploaded ? [d] : []; }) : undefined };
      writeAll(all); this.saved++;
    },
    reset() {
      clearTimeout(this.timer); this.queue = []; this.error = "";
      this.closeServer();
      Object.assign(this, { sessionId: crypto.randomUUID(), cards: [], links: [], stamps: [], tags: {}, activity: [], log: [], seq: 0, lastChangedLayer: null, focus: null, active: null, selected: [], analyses: [], myNewMemo: null, followingUserId: null, followNotice: "" });
      this.overlay = { tableId: null, match: [], cardId: null };
      this.docOverlay = null;
      this.docHighlight = null;
    },
    defaultName() { return `${this.user?.dept ?? ""} 페이지 ${this.canvases.filter((m) => roleOf(m, this.user) === "owner").length + 1}`; },
    // 새 캔버스: 이름, 분기, 초대할 사람과 권한(편집 · 보기)을 받아 만들고 엶
    async newCanvas(opt: { name?: string; quarter?: string; members?: { id: number; role: "edit" | "view" }[] } = {}) {
      const members = opt.members ?? [];
      if (SYNC_MODE === "server") {
        let made: CanvasSummary;
        try {
          made = await createCanvas({ name: opt.name?.trim() || this.defaultName(), quarter: opt.quarter ?? DEFAULT_QUARTER,
            editorIds: members.filter((m) => m.role === "edit").map((m) => m.id) });
        } catch (err) { this.error = `페이지를 만들지 못했습니다. ${canvasErrorMessage(err)}`; return; }
        this.upsertServerCanvas(made);
        // 만들기 요청은 편집할 사람만 받으므로, 보기 권한이 있으면 공유 명단을 한 번 더 저장한다
        let shareError = "";
        if (members.some((m) => m.role === "view")) {
          try { await putShares(String(made.id), members.map((m) => ({ userId: m.id, role: m.role }))); }
          catch (err) { shareError = `공유 설정을 바꾸지 못했습니다. 페이지 정보에서 다시 설정해 주세요. ${canvasErrorMessage(err)}`; }
        }
        await this.open(String(made.id));
        if (shareError) this.error = shareError;  // open()이 오류를 비우므로 연 뒤에 알린다
        return;
      }
      await this.flush(); this.save(); this.reset();
      this.canvasId = "cv" + Date.now().toString(36); this.canvasName = opt.name?.trim() || this.defaultName();
      this.save();
      const all = readAll(), x = all[this.canvasId];
      if (x) { x.meta = { ...x.meta, quarter: opt.quarter ?? DEFAULT_QUARTER, share: Object.fromEntries(members.map((m) => [String(m.id), m.role])) }; writeAll(all); this.saved++; }
    },
    async open(id: string) {
      const n = ++navAttempt;  // 같은 캔버스로 돌아와도 차례를 올려 저장 중인 앞선 goHome을 무효로 한다
      if (id === this.canvasId) return;
      await this.flush(); if (n !== navAttempt) return;
      this.syncCurrentPreview(); this.save();
      if (SYNC_MODE === "server") { this.reset(); await this.openServer(id); return; }
      const x = readAll()[id]; if (!x) return;
      this.reset();
      this.canvasId = id; this.canvasName = x.meta.name;
      for (const d of x.uploads ?? []) if (!api.docs.has(d.id)) api.registerDoc(d);  // 업로드 문서를 같은 ID로 다시 등록 (카드보다 먼저)
      migrate(x);
      Object.assign(this, { cards: x.cards, links: x.links, stamps: x.stamps ?? [], seq: x.seq, activity: x.activity, log: x.log, analyses: this.readAnalyses() });
      try {
        if (x.log.length) await api.postEvents(this.sessionId, x.log);  // 새 세션에 이벤트 재생 → 서버 상태 복원
        // 예전 시각화 카드(화면 전용, 서버 이벤트 없음)는 원본 비교 카드의 표로 서버에 등록
        const late: CanvasEvent[] = [];
        for (const c of this.cards) if (c.kind === "chart" && !x.log.some((e) => e.type === "create_compare" && e.card_id === c.id)) {
          const src = (this.cards.find((k) => k.id === c.compareId) as CompareCard | undefined)?.sources ?? c.sources ?? [];
          c.sources = src; c.version ??= 0;
          late.push({ type: "create_compare", card_id: c.id, sources: src, view: "chart", author: this.author });
        }
        if (late.length) { await api.postEvents(this.sessionId, late); this.log.push(...late); }
        this.tags = await api.cardTags(this.sessionId);
      } catch (err) {
        console.error("캔버스 복원 실패", err);
        this.error = `'${x.meta.name}' 페이지 일부를 복원하지 못했습니다. 자료가 바뀌었을 수 있습니다.`;
      }
      for (const c of this.cards) if (c.kind === "compare" || c.kind === "chart") c.version++;
    },
    /** 헤더에서 이름을 바꾼다. 실패하면 화면 위 안내로 알리고 false. */
    async rename(name: string): Promise<boolean> {
      const err = await this.saveName(name);
      if (err) this.error = `${RENAME_FAILED} ${err}`;
      return !err;
    },
    /**
     * 지금 페이지의 이름을 바꾼다(소유자 · 편집). 성공하면 빈 글, 실패하면 이유만 짧게 돌려준다. 이름이 그대로면 요청하지 않는다.
     * 서버 모드는 활동 로그를 여기서 넣지 않는다: changeQuarter처럼 본인에게도 set_name이 와서 handleSeq가 넣는다.
     */
    async saveName(name: string): Promise<string> {
      if (!this.canEdit) return "보기 권한만 있습니다.";
      const next = name.trim();
      if (next === this.canvasName) return "";
      if (next.length > NAME_MAX) return `이름은 ${NAME_MAX}자까지 쓸 수 있습니다.`;
      if (SYNC_MODE === "server") {
        const id = this.canvasId;
        if (renamePending?.id === id && renamePending.name === next) return renamePending.done;
        const mine = renamePending = { id, name: next, done: this.sendName(id, next) };
        try { return await mine.done; } finally { if (renamePending === mine) renamePending = null; }
      }
      const to = next || untitled();
      if (to === this.canvasName) return "";
      this.canvasName = to;
      this.activity.unshift({ author: this.author, text: ACT.set_name, time: hhmm(new Date()) });
      this.save();
      return "";
    },
    /** 서버 모드: 이름 저장 요청 하나. 성공하면 빈 글, 실패하면 이유. */
    async sendName(id: string, next: string): Promise<string> {
      const seen = nameEvents;
      try {
        const s = await renameCanvas(id, next);
        // 기다리는 동안 실시간으로 이름을 받았으면 그쪽이 서버 저장 순서를 따른 값이라 이름 · 수정자를 그대로 둔다(내 변경도 같은 길로 온다)
        if (id !== this.canvasId || seen === nameEvents) {
          this.upsertServerCanvas(s);
          if (id === this.canvasId) this.canvasName = s.name;  // 비면 서버가 "제목 없는 캔버스"로 정한다
        }
        if (this.error.startsWith(RENAME_FAILED)) this.error = "";  // 다시 저장해 성공했으면 앞선 실패 안내를 지운다
        return "";
      } catch (err) { return canvasErrorMessage(err); }
    },
    /** 서버 모드: 실시간으로 받은 이름을 지금 화면과 홈 목록에 반영한다. */
    setServerName(id: string, name: string, author: string) {
      if (id === this.canvasId) this.canvasName = name;
      this.serverCanvases = this.serverCanvases.map((m) => (m.id === id ? { ...m, name, updated: now(), updatedBy: author } : m));
    },
    /**
     * 기준 시점(분기)을 바꾼다(소유자만). 서버 모드는 활동 로그를 여기서 넣지 않는다:
     * 서버가 requestId를 새로 만들어 바꾼 본인에게도 set_quarter가 남의 이벤트처럼 와서 handleSeq가 넣는다.
     */
    async changeQuarter(quarter: string) {
      if (!this.isOwner || quarter === this.pageQuarter || !QUARTERS.includes(quarter)) return;
      if (SYNC_MODE === "server") {
        const id = this.canvasId;
        try {
          const s = await changeCanvasQuarter(id, quarter);
          this.upsertServerCanvas(s);
          if (id === this.canvasId) this.serverQuarter = s.quarter;
        } catch (err) {
          const why = err instanceof SyncError && err.code === "C001" ? "올바른 분기가 아닙니다."
            : err instanceof SyncError && err.code === "K002" ? "소유자만 바꿀 수 있습니다." : canvasErrorMessage(err);
          this.error = `기준 시점을 바꾸지 못했습니다. ${why}`;
        }
        return;
      }
      // save()는 저장된 meta.quarter를 그대로 다시 쓰므로 저장본의 meta를 직접 바꾼다
      const all = readAll(), x = all[this.canvasId]; if (!x) return;
      x.meta = { ...x.meta, quarter, updated: now(), updatedBy: this.author }; writeAll(all); this.saved++;
      this.activity.unshift({ author: this.author, text: ACT.set_quarter, time: hhmm(new Date()) });
    },
    /** 서버 모드: 실시간으로 받은 분기를 지금 화면과 홈 목록에 반영한다. */
    setServerQuarter(id: string, quarter: string) {
      if (id === this.canvasId) this.serverQuarter = quarter;
      this.serverCanvases = this.serverCanvases.map((m) => (m.id === id ? { ...m, quarter } : m));
    },
    async removeCanvas(id: string) {  // 소유자만
      if (SYNC_MODE === "server") {
        try { await deleteCanvas(id); } catch (err) { this.error = `페이지를 지우지 못했습니다. ${canvasErrorMessage(err)}`; return; }
        this.serverCanvases = this.serverCanvases.filter((m) => m.id !== id);
        const { [id]: _removedPreview, ...restPreviews } = this.serverPreviews;
        this.serverPreviews = restPreviews;
        const { [id]: _removedLoading, ...restLoading } = this.previewLoading;
        this.previewLoading = restLoading;
        if (id === this.canvasId) await this.goHome(true);
        return;
      }
      const all = readAll(); if (!all[id] || roleOf(all[id].meta, this.user) !== "owner") return;
      delete all[id]; writeAll(all); this.saved++;
      if (id === this.canvasId) { this.reset(); this.canvasId = ""; this.canvasName = ""; }
    },
    /** 서버 모드: 현재 열린 캔버스의 카드·연결을 홈 미리보기 캐시에 즉시 반영한다. */
    syncCurrentPreview(updatedAt?: string) {
      if (SYNC_MODE !== "server" || !this.canvasId) return;
      const preview = buildCanvasPreview(this.cards, this.links, (docId) => api.docs.get(docId), updatedAt ?? this.meta?.updated);
      this.serverPreviews = { ...this.serverPreviews, [this.canvasId]: preview };
    },
    /**
     * 서버 모드: 홈 목록의 캔버스 축소 미리보기를 백그라운드로 채운다.
     * - 빈 캔버스(count === 0)는 요청하지 않고 빈 미리보기를 기록한다.
     * - 캐시의 updatedAt이 목록과 같으면 건너뛴다.
     * - 동시 요청은 최대 3건으로 제한하며, signal 취소나 개별 실패는 에러를 띄우지 않고 무시한다.
     */
    async loadHomePreviews(metas: CanvasMeta[], signal?: AbortSignal) {
      if (SYNC_MODE !== "server" || !this.user) return;
      const nextPreviews = { ...this.serverPreviews };
      const targets: CanvasMeta[] = [];
      let emptyChanged = false;
      for (const m of metas) {
        if (m.count === 0) {
          const prev = nextPreviews[m.id];
          if (!prev || prev.cards.length > 0 || prev.updatedAt !== m.updated) {
            nextPreviews[m.id] = { updatedAt: m.updated, cards: [], links: [] };
            emptyChanged = true;
          }
          continue;
        }
        const prev = nextPreviews[m.id];
        if (!prev || prev.updatedAt !== m.updated) targets.push(m);
      }
      if (emptyChanged) this.serverPreviews = nextPreviews;
      if (!targets.length || signal?.aborted) return;

      let idx = 0;
      const worker = async () => {
        while (idx < targets.length && !signal?.aborted) {
          const m = targets[idx++];
          this.previewLoading = { ...this.previewLoading, [m.id]: true };
          try {
            const snap = await openCanvas(m.id, signal);
            if (signal?.aborted) return;
            const { cards, links } = fromSnapshot(snap, nameOfUser);
            const preview = buildCanvasPreview(cards, links, (docId) => api.docs.get(docId), snap.meta.updatedAt || m.updated);
            this.serverPreviews = { ...this.serverPreviews, [m.id]: preview };
          } catch {
            // 개별 미리보기 조회 실패는 홈 화면을 방해하지 않고 기존 폴백(카드 수)으로 둔다
          } finally {
            const { [m.id]: _done, ...rest } = this.previewLoading;
            this.previewLoading = rest;
          }
        }
      };
      const concurrency = Math.min(3, targets.length);
      await Promise.all(Array.from({ length: concurrency }, () => worker()));
    },
    thumb(id: string) { return (this.previewOf(id)?.cards ?? []).map((c) => ({ kind: c.kind, x: c.x, y: c.y })); },  // 홈 미리보기(하위 호환)
    /** 지금 캔버스의 초대 명단(사람별 권한)을 바꾸고 바로 저장한다. 소유자만 바꿀 수 있고, 다른 권한이면 아무것도 하지 않는다. */
    async setShare(patch: { share?: Record<string, "edit" | "view"> }) {
      if (this.role !== "owner") return;
      if (SYNC_MODE === "server") {
        const members = Object.entries(patch.share ?? {}).map(([id, role]) => ({ userId: Number(id), role }));
        try { this.serverShares = await putShares(this.canvasId, members); }
        catch (err) { this.error = `공유 설정을 바꾸지 못했습니다. ${canvasErrorMessage(err)}`; return; }
        this.activity.unshift({ author: this.author, text: "공유 권한을 바꿈", time: hhmm(new Date()) });
        return;
      }
      const all = readAll(), x = all[this.canvasId]; if (!x) return;
      x.meta = { ...x.meta, ...shareOf(x.meta), ...patch }; writeAll(all); this.saved++;
      this.activity.unshift({ author: this.author, text: "공유 권한을 바꿈", time: new Date().toLocaleTimeString("ko-KR", { hour: "2-digit", minute: "2-digit" }) });
    },
    /** 서버 모드: 캔버스 홈 목록을 서버에서 읽는다(홈에 들어올 때). */
    async loadCanvases() {
      if (SYNC_MODE !== "server" || !this.user) return;
      try { this.serverCanvases = (await listCanvases()).map(metaOfServer); }
      catch (err) { this.error = `페이지 목록을 읽지 못했습니다. ${canvasErrorMessage(err)}`; }
    },
    /** 서버 응답의 캔버스 한 줄을 목록에 넣거나 바꾼다(만들기 · 이름 바꾸기 · 열기). 맨 앞으로 옮긴다(최근 수정). */
    upsertServerCanvas(s: CanvasSummary) {
      const m = metaOfServer(s);
      this.serverCanvases = [m, ...this.serverCanvases.filter((x) => x.id !== m.id)];
    },
    /** 서버 모드: 지금 캔버스의 공유 명단을 읽는다(공유 창을 열 때). 권한자 모두 볼 수 있다. */
    async loadShares() {
      if (SYNC_MODE !== "server" || !this.canvasId) return;
      const id = this.canvasId;
      try { const s = await getShares(id); if (id === this.canvasId) this.serverShares = s; }
      catch (err) { this.error = `공유 명단을 읽지 못했습니다. ${canvasErrorMessage(err)}`; }
    },
    /** 서버 모드: 활동 로그를 서버에서 읽는다(열 때 · 다시 읽을 때). 그 사이 다른 캔버스로 바뀌었으면 버린다. */
    async loadActivities(canvasId: string, reload: number) {
      const list = await getActivities(canvasId).catch((err) => { console.error("활동 로그 읽기 실패", err); return null; });
      if (!Array.isArray(list) || reload !== serverReload || canvasId !== this.canvasId) return;
      this.activity = list.map((a) => ({ author: nameOfUser(a.author), text: a.text, time: hhmm(new Date(a.createdAt)) }));
    },
    /**
     * 사람 찾기(공유 창 · 새 캔버스 창). local은 목업 구성원(빈 검색어면 같은 부서 추천), server는 GET /users?q=(빈 검색어면 빈 목록).
     * exclude: 이미 권한이 있거나 고른 사람
     */
    async searchPeople(q: string, exclude: Set<number>, signal?: AbortSignal): Promise<Person[]> {
      if (SYNC_MODE !== "server") return findPeople(q, exclude, this.user?.dept ?? "");
      if (!q.trim()) return [];
      const found = await searchUsers(q.trim(), signal);
      return found.filter((p) => !exclude.has(p.id)).map((p) => ({ id: p.id, employeeNo: p.employeeNo, name: p.name, dept: p.dept ?? "", job: p.job ?? "" }));
    },
    // 화면 상태를 바꾸기 전에 권한 확인. 편집 권한이 없으면 안내만 하고 막음 (키보드로 버튼을 눌러도 상태가 바뀌지 않게)
    blocked() { if (this.canEdit) return false; this.error = "보기 권한만 있습니다."; return true; },
    /** 남이 단 메모면 안내하고 true. 메모는 단 사람만 고치고 지운다 */
    notMyMemo(id?: number, name?: string) { if (this.ownsMemo(id, name)) return false; this.error = "다른 사람이 단 메모는 고치거나 지울 수 없습니다."; return true; },
    /** 카드·연결 ID. 여러 사람이 동시에 만들어도 겹치지 않게 UUID로 만든다(docs/backend/canvas.md D1). */
    newId() { this.seq++; return crypto.randomUUID(); },
    /**
     * planRunId: AI 카드 구성 실행 번호(배치안으로 놓을 때). 카드에 남기고 서버 이벤트에 cardPlanRunId로 싣는다(#569)
     * presetId: 서버에 먼저 알린 카드 ID(연간 결과 캔버스 옮기기 #679는 화면이 만든 UUID를 요청에 싣고 같은 ID로 add_card를 보낸다)
     */
    addTableCard(tableId: string, rows: number[], cols: number[], vcol = cols[0], pos = { x: 0, y: 0 }, planRunId?: number, presetId?: string) {
      if (this.blocked()) return "";
      const id = presetId ?? this.newId(), o = cardOrigin(undefined, planRunId);
      this.cards.push({ ...o, id, kind: "table", tableId, rows, cols, vcol, edits: {}, sort: null, checked: false, ...pos });
      this.emit({ type: "add_card", card_id: id, table_id: tableId, rows, cols, ...o });
      if (vcol !== cols[0]) this.emit({ type: "select_period", card_id: id, c: vcol });
      return id;
    },
    addRows(id: string, rows: number[]) {
      if (this.blocked()) return;
      const c = this.cards.find((x) => x.id === id) as TableCard;
      c.rows = [...new Set([...c.rows, ...rows])].sort((a, b) => a - b);
      this.emit({ type: "add_rows", card_id: id, rows });
    },
    openSource(tableId: string | null, match: number[] = [], cardId: string | null = null) {
      this.overlay = { tableId, match, cardId };
    },
    openDocReport(docId: string | null, unitId?: string, view?: DocView) {
      this.docOverlay = docId ? { docId, unitId, view } : null;
    },
    setDocHighlight(h: { cardId: string; figureIdx?: number; unitId?: string; ready?: boolean; token?: number } | null) {
      this.docHighlight = h;
    },
    markDocHighlightReady(cardId: string, unitId: string, token?: number) {
      const h = this.docHighlight;
      if (!h || h.cardId !== cardId || h.unitId !== unitId || h.ready) return;
      if (token !== undefined && h.token !== token) return;
      this.docHighlight = { ...h, ready: true };
    },
    setRows(id: string, rows: number[]) {  // 원본 오버레이에서 기존 카드의 행 구성을 바꿀 때
      const c = this.cards.find((x) => x.id === id) as TableCard;
      const add = rows.filter((r) => !c.rows.includes(r)), del = c.rows.filter((r) => !rows.includes(r));
      if (add.length) this.addRows(id, add);
      del.forEach((r) => this.removeRow(id, r));
    },
    // 전체 지우기: 카드와 연결을 모두 지운다. 남의 메모도 지우는 유일한 길이라 서버에도 한 이벤트(clear_cards)로 보낸다
    clear() {
      if (this.blocked() || (!this.cards.length && !this.stamps.length)) return;
      this.cards = []; this.links = []; this.stamps = []; this.selected = [];
      writeAutoEv(this.canvasId, []);
      this.emit({ type: "clear_cards" });
    },
    removeRow(id: string, r: number) {
      if (this.blocked()) return;
      const c = this.cards.find((x) => x.id === id) as TableCard;
      c.rows = c.rows.filter((x) => x !== r);
      this.emit({ type: "remove_row", card_id: id, r });
    },
    setPeriod(id: string, c: number) {
      if (this.blocked()) return;
      (this.cards.find((x) => x.id === id) as TableCard).vcol = c;
      this.emit({ type: "select_period", card_id: id, c });
    },
    sortCard(id: string, key: string | number | null, desc = false) {
      if (this.blocked()) return;
      (this.cards.find((x) => x.id === id) as TableCard).sort = key === null ? null : { key, desc };
      this.emit({ type: "sort_card", card_id: id, key, desc });
    },
    move(id: string, x: number, y: number) {
      if (this.blocked()) return;
      const c = this.cards.find((k) => k.id === id); if (!c) return;
      const from = dragFrom.get(id) ?? { x: c.x, y: c.y }; dragFrom.delete(id);
      c.x = x; c.y = y;
      this.emit({ type: "move_card", card_id: id, x, y }, from); // 컨텍스트에는 영향 없음 (서버에서 무시)
    },
    /**
     * 자리 맞추기: 옮기되 되돌리기 기록에 넣지 않는다. AI 카드 구성으로 방금 놓은 묶음을 그려진 크기로 다시 정렬할 때 쓴다(#677).
     * 그 카드들은 놓기 기록 하나로 되돌아가고, 다시 실행하면 되돌릴 때의 자리(정렬한 자리)로 돌아온다
     */
    settle(id: string, x: number, y: number) {
      recordPaused = true;
      try { this.move(id, x, y); } finally { recordPaused = false; }
    },
    /** 드래그 중 위치만 따라감(전송 없음). 선이 붙는 쪽(App sides)이 놓기 전에도 바뀌게. 놓을 때 move로 한 번 보냄 */
    /** @param track 끌기 전 좌표를 되돌리기용으로 기억할지. 크기 조절로 화면에서만 옮긴 위치를 합칠 때는 false */
    nudge(id: string, x: number, y: number, track = true) {
      if (!this.canEdit) return;
      const c = this.cards.find((k) => k.id === id); if (!c) return;
      if (track && !dragFrom.has(id)) dragFrom.set(id, { x: c.x, y: c.y });
      c.x = x; c.y = y;
    },
    addDocCard(docId: string, pos = { x: 0, y: 0 }, planRunId?: number) {
      if (this.blocked()) return "";
      const id = this.newId(), o = cardOrigin(undefined, planRunId);
      this.cards.push({ ...o, id, kind: "doc", docId, ...pos });
      this.emit({ type: "add_doc", card_id: id, doc_id: docId, ...o });
      return id;
    },
    /** @param focus 쓰는 중으로 열고 입력 포커스를 줄지. 내용이 정해진 메모(AI 배치의 프롬프트 메모, #677)는 false */
    addMemo(text: string, pos = { x: 0, y: 0 }, author?: string, focus = true) {
      if (this.blocked()) return "";
      author ??= this.author;
      const id = this.newId();
      this.cards.push({ id, kind: "memo", author, authorId: author === this.author ? this.user?.id : undefined, text, ...pos });
      if (focus) this.myNewMemo = id;
      this.emit({ type: "add_memo", card_id: id, text, author });
      return id;
    },
    /**
     * AI 요약 카드를 놓고 근거 카드와 선으로 잇는다(#628). 같은 동기 실행이라 되돌리기 한 번에 함께 되돌아간다.
     *
     * @param sources 근거 카드 ID. 근거 → 요약 카드 방향으로 잇는다
     */
    addSummary(summaryRunId: number | string, text: string, sources: string[], pos = { x: 0, y: 0 }) {
      if (this.blocked()) return "";
      const id = this.newId();
      this.cards.push({ id, kind: "summary", summaryRunId, text, ...pos });
      this.emit({ type: "add_summary", card_id: id, summaryRunId, text });
      markFresh(id);
      for (const s of sources) if (this.cards.some((c) => c.id === s)) this.addLink(s, id);
      return id;
    },
    /** 다시 생성: 같은 카드가 새 실행 결과를 가리키게 한다. 예전 실행은 지우지 않고 남는다 */
    updateSummary(id: string, summaryRunId: number | string, text: string) {
      const c = this.cards.find((x) => x.id === id);
      if (c?.kind !== "summary" || this.blocked()) return;
      c.summaryRunId = summaryRunId; c.text = text;
      this.emit({ type: "update_summary", card_id: id, summaryRunId, text });
      markFresh(id);
    },
    /**
     * 애널리스트 의견 카드를 놓고 근거 카드와 선으로 잇는다(#658). add_analyst_view와 add_link가 같은 묶음으로 간다(되돌리기도 한 번).
     *
     * @param sources 근거 카드 ID(결과의 evidenceCardIds 중 쓰지 못한 카드를 뺀 것). 근거 → 의견 카드 방향으로 잇는다
     */
    addAnalystView(analystViewRunId: number | string, text: string, sources: string[], pos = { x: 0, y: 0 }) {
      if (this.blocked()) return "";
      const id = this.newId();
      this.cards.push({ id, kind: "analyst_view", analystViewRunId, text, ...pos });
      this.emit({ type: "add_analyst_view", card_id: id, analystViewRunId, text });
      markFresh(id);
      for (const s of sources) if (this.cards.some((c) => c.id === s)) this.addLink(s, id);
      return id;
    },
    /** 애널리스트 의견 다시 생성: 같은 카드가 새 실행 결과를 가리키게 한다. 위치 · 연결선은 그대로 */
    updateAnalystView(id: string, analystViewRunId: number | string, text: string) {
      const c = this.cards.find((x) => x.id === id);
      if (c?.kind !== "analyst_view" || this.blocked()) return;
      c.analystViewRunId = analystViewRunId; c.text = text;
      this.emit({ type: "update_analyst_view", card_id: id, analystViewRunId, text });
      markFresh(id);
    },
    // 카드 오른쪽 위 + : 그 카드 오른쪽에 빈 메모 카드를 만들고 선으로 잇는다
    addMemoFor(cardId: string, width = 420) {
      const c = this.cards.find((x) => x.id === cardId); if (!c || this.blocked()) return "";
      const n = this.links.filter((l) => l.target === cardId && this.cards.find((k) => k.id === l.source)?.kind === "memo").length;
      const id = this.addMemo("", { x: c.x + width + 60, y: c.y + n * 170 });
      this.addLink(id, cardId);
      return id;
    },
    editMemo(id: string, text: string) {
      const c = this.cards.find((x) => x.id === id) as MemoCard | undefined;
      if (!c || this.blocked() || this.notMyMemo(c.authorId, c.author)) return;
      const from = c.text;
      c.text = text;
      this.emit({ type: "edit_memo", card_id: id, text }, from);
    },
    // 카드 메모: 카드에 직접 적는 메모 (표·문서·비교·시각화·대시보드 카드)
    setCardMemo(id: string, text: string) {
      if (this.blocked()) return;
      const c = this.cards.find((x) => x.id === id); if (!c || (c.memo ?? "") === text) return;
      if (c.memo && this.notMyMemo(c.memoById, c.memoBy)) return;
      const from = c.memo ?? "";
      c.memo = text; c.memoBy = text ? this.author : undefined; c.memoById = text ? this.user?.id : undefined;
      this.emit({ type: "set_card_memo", card_id: id, text }, from);
    },
    setLinkMemo(id: string, text: string) {
      if (this.blocked()) return;
      const l = this.links.find((x) => x.id === id); if (!l || (l.memo ?? "") === text) return;
      // AI 카드(요약 · 애널리스트 의견)의 근거 선에는 메모를 달지 않는다(#628, #658): 근거는 실행 결과가 정한 것이고, 메모가 달리면 근거에서 빠져 버린다
      if (text && isSummaryEvidenceLink(l, (cid) => this.cards.find((c) => c.id === cid)?.kind)) { this.error = SUMMARY_LINK_NO_MEMO; return; }
      if (l.memo && this.notMyMemo(l.memoById, l.memoBy)) return;
      const from = l.memo ?? "";
      l.memo = text; l.memoBy = text ? this.author : undefined; l.memoById = text ? this.user?.id : undefined;
      this.emit({ type: "set_link_memo", link_id: id, text }, from);
    },
    addDash(panel: string, pos = { x: 0, y: 0 }, planRunId?: number) {
      if (this.blocked()) return "";
      const id = this.newId(), o = cardOrigin(undefined, planRunId);
      this.cards.push({ ...o, id, kind: "dash", panel, ...pos });
      this.emit({ type: "add_dash", card_id: id, panel, ...o });
      return id;
    },
    addLink(source: string, target: string): string | undefined {
      if (this.blocked()) return;
      if (source === target || this.links.some((l) => (l.source === source && l.target === target) || (l.source === target && l.target === source))) return;
      const id = this.newId();
      this.links.push({ id, source, target });
      this.emit({ type: "add_link", link_id: id, source, target });
      return id;
    },
    /** 선 끝점을 끌어 다른 카드로 다시 잇기. 이동 이벤트가 따로 없어 끊고 새로 잇되 내 선 메모는 옮긴다 */
    relink(id: string, source: string, target: string): string | undefined {
      if (this.blocked()) return;
      const l = this.links.find((x) => x.id === id);
      if (!l || (l.source === source && l.target === target)) return;
      if (l.memo && this.notMyMemo(l.memoById, l.memoBy)) return;
      if (source === target || this.links.some((x) => x.id !== id && ((x.source === source && x.target === target) || (x.source === target && x.target === source)))) return;
      const memo = l.memo;
      // 메모가 달린 선을 AI 카드로 옮기면 근거 선이 되어 메모를 달 수 없다: 끊기 전에 거절해 메모를 잃지 않게 한다(#628)
      if (memo && isSummaryEvidenceLink({ source, target }, (cid) => this.cards.find((c) => c.id === cid)?.kind)) { this.error = SUMMARY_LINK_NO_MEMO; return; }
      recordPaused = true;  // 다시 잇기는 되돌리기 기록에 넣지 않는다(끊은 선을 되살리는 것은 범위 밖, #614)
      try {
        this.removeLink(id);
        const nid = this.addLink(source, target);
        if (nid && memo) this.setLinkMemo(nid, memo);
        return nid;
      } finally { recordPaused = false; }
    },
    /** 내가 찍은 도장인지(옮기기 · 크기 · 지우기는 찍은 사람만, 소유자도 예외 없음 — 서버 K005). 작성자를 모르면 남의 것으로 본다 */
    ownsStamp(s: Stamp): boolean { return s.authorId != null ? s.authorId === this.user?.id : s.author === this.author; },
    /** 도장을 찍는다(#245). 되돌리기 기록에는 넣지 않는다. 찍은 도장 id, 못 찍으면 "" */
    addStamp(stamp: StampKind, pos: { x: number; y: number }): string {
      if (this.blocked()) return "";
      const id = this.newId();
      this.stamps.push({ id, stamp, x: pos.x, y: pos.y, author: this.author, authorId: this.user?.id });
      this.emitStamp({ type: "add_stamp", card_id: id, stamp, x: pos.x, y: pos.y });
      return id;
    },
    /** 내 도장을 옮긴다. 남의 도장이면 아무것도 하지 않는다 */
    moveStamp(id: string, x: number, y: number) {
      const s = this.stamps.find((v) => v.id === id);
      if (this.blocked() || !s || !this.ownsStamp(s) || (s.x === x && s.y === y)) return;
      s.x = x; s.y = y;
      this.emitStamp({ type: "move_card", card_id: id, x, y });
    },
    /** 내 도장의 크기를 바꾼다(#888). 왼쪽 위 자리는 그대로 두고 범위 안의 정수로 맞춘다. 남의 도장이면 아무것도 하지 않는다 */
    resizeStamp(id: string, size: number) {
      const s = this.stamps.find((v) => v.id === id), next = clampStampSize(size);
      if (this.blocked() || !s || !this.ownsStamp(s) || (s.size ?? STAMP_SIZE) === next) return;
      s.size = next;
      this.emitStamp({ type: "resize_stamp", card_id: id, size: next });
    },
    /** 내 도장을 지운다. 남의 도장이면 아무것도 하지 않는다 */
    removeStamp(id: string) {
      const s = this.stamps.find((v) => v.id === id);
      if (this.blocked() || !s || !this.ownsStamp(s)) return;
      this.stamps = this.stamps.filter((v) => v.id !== id);
      this.emitStamp({ type: "remove_card", card_id: id });
    },
    emitStamp(e: CanvasEvent) { stampTouched.add(e); this.emit(e); },
    removeLink(id: string) {
      if (this.blocked()) return;
      const l = this.links.find((x) => x.id === id);
      if (l?.memo && this.notMyMemo(l.memoById, l.memoBy)) return;  // 연결을 끊으면 남의 선 메모도 사라지므로
      this.links = this.links.filter((l) => l.id !== id);
      this.emit({ type: "remove_link", link_id: id });
    },
    remove(id: string) {
      if (this.blocked()) return;
      const c = this.cards.find((x) => x.id === id);
      if (c?.kind === "memo" && this.notMyMemo(c.authorId, c.author)) return;
      // 카드를 지우면 그 카드의 카드 메모와 닿는 선 메모도 사라지므로, 남의 메모가 있으면 지우지 않는다
      if (c?.memo && this.notMyMemo(c.memoById, c.memoBy)) return;
      const other = this.links.find((l) => (l.source === id || l.target === id) && l.memo && !this.ownsMemo(l.memoById, l.memoBy));
      if (other && this.notMyMemo(other.memoById, other.memoBy)) return;
      this.links = this.links.filter((l) => l.source !== id && l.target !== id);
      this.cards = this.cards.filter((c) => c.id !== id);
      this.selected = this.selected.filter((s) => s !== id);
      this.openCharts.delete(id);
      if (c?.kind === "table" && c.autoEvidence) {
        writeAutoEv(this.canvasId, this.cards.filter((x): x is TableCard => x.kind === "table" && !!x.autoEvidence).map((x) => x.id));
      }
      for (const c of this.cards) if (c.kind === "compare" || c.kind === "chart") c.sources = c.sources.filter((s) => s !== id);
      this.emit({ type: "remove_card", card_id: id });
    },
    /** 비교 카드에서 원본 표를 뺀다: 지우고 남은 원본으로 다시 만든다. 다시 잇기처럼 되돌리기 기록에 넣지 않는다(#614) */
    replaceCompareSources(id: string, sources: string[], pos: { x: number; y: number }) {
      recordPaused = true;
      try {
        this.remove(id);
        if (!this.cards.some((x) => x.id === id)) this.createCompare(sources, false, pos);  // 남의 메모가 있으면 지워지지 않는다
      } finally { recordPaused = false; }
    },
    undo() { this.replayUndo(true); },
    redo() { this.replayUndo(false); },
    /** 되돌리기(back) · 다시 실행. 그사이 캔버스가 바뀌어 맞지 않으면 안내하고 그 항목을 기록에서 뺀다 */
    replayUndo(back: boolean) {
      const stack = back ? undoStack : redoStack;
      if (!stack.length || !this.canEdit) return;
      const entry = stack.pop()!;
      openEntry = null;
      // 묶음의 모든 조작을 먼저 확인하고, 하나라도 맞지 않으면 아무것도 바꾸지 않는다(AI 카드 구성 일부만 지워지지 않게)
      const ids = new Set(entry.flatMap((op) => op.t === "add" || op.t === "link" ? [op.id] : []));
      let ok = entry.every((op) => this.undoReady(op, back, ids));
      recordPaused = true; replayEntry = entry;
      try {
        if (ok) for (const op of back ? [...entry].reverse() : entry) if (!this.replayOp(op, back)) { ok = false; break; }
      } finally { recordPaused = false; replayEntry = null; }
      if (ok) (back ? redoStack : undoStack).push(entry);
      else this.error = UNDO_FAILED;
    },
    /** 되돌리기 · 다시 실행 전 확인: 지금 상태가 내가 바꾼 그대로인지. ids는 같은 묶음에서 함께 지우거나 만드는 카드 · 선 */
    undoReady(op: UndoOp, back: boolean, ids: Set<string>): boolean {
      const card = (id: string) => this.cards.find((c) => c.id === id), link = (id: string) => this.links.find((l) => l.id === id);
      const othersMemo = (x?: { memo?: string; memoById?: number; memoBy?: string }) => !!x?.memo && !this.ownsMemo(x.memoById, x.memoBy);
      if (op.t === "move") {
        const c = card(op.id), now = back ? op.to : op.from;
        return !!c && c.x === now.x && c.y === now.y;
      }
      if (op.t === "text") return undoText(this, op) === (back ? op.to : op.from);
      if (op.t === "add") {
        if (!back) return !!op.snap && !card(op.id);
        const c = card(op.id);
        // 기록에 없는 선이 닿았거나 다른 비교 카드가 원본으로 쓰면 지우지 않는다(다른 사람의 작업까지 사라지므로)
        return !!c && !othersMemo(c) && this.links.every((l) => (l.source !== op.id && l.target !== op.id) || ids.has(l.id))
          && this.cards.every((x) => (x.kind !== "compare" && x.kind !== "chart") || !x.sources.includes(op.id) || ids.has(x.id));
      }
      if (back) { const l = link(op.id); return !!l && !othersMemo(l); }
      const l = op.snap, has = (id: string) => !!card(id) || ids.has(id);
      return !!l && !link(op.id) && has(l.source) && has(l.target);
    },
    replayOp(op: UndoOp, back: boolean): boolean {
      const card = (id: string) => this.cards.find((c) => c.id === id), link = (id: string) => this.links.find((l) => l.id === id);
      const clone = <T>(v: T): T => JSON.parse(JSON.stringify(v));
      if (op.t === "move") {
        const c = card(op.id), [now, go] = back ? [op.to, op.from] : [op.from, op.to];
        if (!c || c.x !== now.x || c.y !== now.y) return false;
        this.move(op.id, go.x, go.y);
        return true;
      }
      if (op.t === "text") {
        const text = () => undoText(this, op);
        const [now, go] = back ? [op.to, op.from] : [op.from, op.to];
        if (text() !== now) return false;
        if (op.type === "edit_memo") this.editMemo(op.id, go);
        else if (op.type === "set_card_memo") this.setCardMemo(op.id, go);
        else this.setLinkMemo(op.id, go);
        return text() === go;
      }
      if (op.t === "add") {
        if (back) {
          const c = card(op.id); if (!c) return false;
          op.snap = clone(c);
          this.remove(op.id);  // 남의 메모가 달렸으면 remove가 막는다
          return !card(op.id);
        }
        if (!op.snap || card(op.id)) return false;
        const c = clone(op.snap);
        if (c.kind === "compare" || c.kind === "chart") c.sources = c.sources.filter((s) => card(s));
        outbox?.versions.delete(op.id);  // 새로 만든 카드의 글 버전은 처음부터
        this.cards.push(c);
        const o = cardOrigin(undefined, (c as CardOrigin).cardPlanRunId);  // 카드 구성 배치안 번호도 다시 싣는다
        for (const e of replayEvents([c], [])) this.emit(ADD_TYPES.has(e.type) ? { ...e, ...o } : e);
        return true;
      }
      if (back) {
        const l = link(op.id); if (!l) return false;
        op.snap = clone(l);
        this.removeLink(op.id);  // 남의 선 메모가 달렸으면 removeLink가 막는다
        return !link(op.id);
      }
      const l = op.snap;
      if (!l || link(op.id) || !card(l.source) || !card(l.target)) return false;
      outbox?.versions.delete(op.id);
      this.links.push({ id: l.id, source: l.source, target: l.target });
      this.emit({ type: "add_link", link_id: l.id, source: l.source, target: l.target });
      return true;
    },
    // 비교표: 고른 표 카드(ids, Shift 다중 선택) 또는 체크한 표 카드(예시 불러오기)
    createCompare(ids?: string[], openChart = false, pos?: { x: number; y: number }, planRunId?: number) {
      if (this.blocked()) return null;
      const src = ids ? this.cards.filter((c): c is TableCard => c.kind === "table" && ids.includes(c.id)) : this.checked; if (src.length < 2) return null;
      const id = this.newId(), o = cardOrigin(undefined, planRunId);
      const x = pos?.x ?? (Math.max(...src.map((c) => c.x)) + 620);
      const y = pos?.y ?? Math.min(...src.map((c) => c.y));
      if (openChart) this.openCharts.add(id);
      this.cards.push({ ...o, id, kind: "compare", sources: src.map((c) => c.id), x, y, version: 0 });
      src.forEach((c) => (c.checked = false));
      this.emit({ type: "create_compare", card_id: id, sources: src.map((c) => c.id), ...o });
      return id;
    },
    // 대응 확인 표시. accepted: true = 확인, null = 취소 (계산 결과는 바꾸지 않고 확인 표시만 기록)
    confirmMapping(conceptId: string, company: string, cells: string[], accepted: true | null) {
      if (this.blocked()) return;
      this.emit({ type: "confirm_mapping", concept_id: conceptId, company, cells, accepted });
    },
    /** 대시보드 카드의 값 출처(tableId·conceptId·period·derived.inputs)로 원본 공시 표 카드를 만들고 연결한다(D31). */
    async expandDashEvidence(dashCardId: string): Promise<{ created: number; linked: number; failed: number; cardIds: string[] }> {
      if (this.blocked()) return { created: 0, linked: 0, failed: 0, cardIds: [] };
      const dash = this.cards.find((c): c is DashCard => c.id === dashCardId && c.kind === "dash");
      if (!dash) return { created: 0, linked: 0, failed: 0, cardIds: [] };
      const sid = this.sessionId;
      const { tables } = panelEvidenceSources(dash.panel);
      let created = 0, linked = 0, failed = 0;
      const cardIds: string[] = [];
      const hasLink = (a: string, b: string) => this.links.some((l) => (l.source === a && l.target === b) || (l.source === b && l.target === a));
      const dashAlive = () => this.cards.some((c) => c.id === dashCardId && c.kind === "dash");
      // 원본 표를 먼저 다 받아 같은 표의 여러 공시 중 필요한 것만 남긴다(#379)
      const loaded = await Promise.all(tables.map((src) => api.table(src.tableId).then((t) => ({ src, t }), () => ({ src, t: null }))));
      for (const { src, t: got } of pickEvidenceTables(loaded, quarterIndex(this.pageQuarter))) {
        if (this.sessionId !== sid || !dashAlive()) break;
        const idx = created + failed;
        // 대시보드 카드 왼쪽에 세로로 나열(근거는 항상 왼쪽에 달림)
        const pos = { x: dash.x - 520, y: dash.y + idx * 240 };
        try {
          if (!got) throw new Error("원본 표를 받지 못함");
          const tbl = got;
          const concepts = new Set(src.conceptIds);
          const matchedRows = tbl.rows
            .filter((r) => (r.conceptId && concepts.has(r.conceptId)) || (r.stdConceptId && concepts.has(r.stdConceptId)))
            .map((r) => r.r);
          const rows = matchedRows.length ? matchedRows : tbl.rows.map((r) => r.r);
          const cols = tbl.cols.map((_, i) => i);
          const neededCols = [...new Set(src.periods.map((p) => matchPeriodCol(tbl, p)).filter((i) => i >= 0))];
          const vcol = neededCols[0] ?? (cols[0] ?? 0);
          // 기존 독립 사용자 표는 재사용하지 않고 보존한다(저장·재열기 뒤에도 근거 접기가 사용자 표를 지우지 않고 자동 근거 표만 정리하도록).
          // 이미 이 대시보드에 연결된 동일 근거 표(필요 행·열·vcol 일치)만 중복 생성을 피한다.
          const existing = this.cards.find((c): c is TableCard =>
            c.kind === "table" && c.tableId === src.tableId && hasLink(c.id, dash.id)
            && rows.every((r) => c.rows.includes(r))
            && (neededCols.length ? neededCols.every((col) => c.cols.includes(col)) && c.vcol === vcol : (!cols.length || c.cols.includes(vcol))));
          if (existing) {
            cardIds.push(existing.id);
            continue;
          }
          const newId = this.addTableCard(src.tableId, rows, cols, vcol, pos);
          if (newId) {
            const added = this.cards.find((c): c is TableCard => c.id === newId && c.kind === "table");
            if (added) added.autoEvidence = true;
            writeAutoEv(this.canvasId, this.cards.filter((x): x is TableCard => x.kind === "table" && !!x.autoEvidence).map((x) => x.id));
            cardIds.push(newId);
            this.addLink(newId, dash.id);
            created++;
          }
        } catch {
          if (this.sessionId !== sid || !dashAlive()) break;
          const existing = this.cards.find((c): c is TableCard => c.kind === "table" && c.tableId === src.tableId && hasLink(c.id, dash.id));
          if (existing) {
            cardIds.push(existing.id);
            continue;
          }
          // 원본 표를 불러오지 못해도 빈 표 카드를 만들어 연결한다(TableNode가 "원본을 찾을 수 없습니다" 안내 표시).
          const newId = this.addTableCard(src.tableId, [], [], 0, pos);
          if (newId) {
            const added = this.cards.find((c): c is TableCard => c.id === newId && c.kind === "table");
            if (added) added.autoEvidence = true;
            writeAutoEv(this.canvasId, this.cards.filter((x): x is TableCard => x.kind === "table" && !!x.autoEvidence).map((x) => x.id));
            cardIds.push(newId);
            this.addLink(newId, dash.id);
          }
          failed++;
        }
      }
      if (failed > 0 && this.sessionId === sid && dashAlive()) {
        this.error = `원본 공시 표 ${failed}건을 불러오지 못해 빈 카드로 표시했습니다.`;
      }
      return { created, linked, failed, cardIds };
    },
    /** 대시보드 '근거 펼치기'로 자동 생성되어 산출 근거 점선으로만 연결된 순수 근거 표인지 여부(사용자가 직접 올린 표는 제외) */
    isPureDashEvidenceTable(tableCardId: string): boolean {
      const tableCard = this.cards.find((c): c is TableCard => c.id === tableCardId && c.kind === "table");
      if (!tableCard || !tableCard.autoEvidence) return false;
      if (tableCard.memo || Object.keys(tableCard.edits ?? {}).length > 0) return false;
      if (this.cards.some((c) => (c.kind === "compare" || c.kind === "chart") && c.sources.includes(tableCard.id))) return false;
      const touched = this.links.filter((l) => l.source === tableCard.id || l.target === tableCard.id);
      if (!touched.length) return false;
      const cardById = new Map(this.cards.map((c) => [c.id, c]));
      return touched.every((l) => !l.memo && !!matchDashEvidencePair(cardById.get(l.source), cardById.get(l.target)));
    },
    /** 대시보드 카드에 펼쳐 둔 근거 표 카드를 접는다(연결을 끊고, 자동 생성된 순수 근거 표만 제거 — 사용자가 직접 추가·연결한 표는 보존). */
    collapseDashEvidence(dashCardId: string): number {
      if (this.blocked()) return 0;
      const dash = this.cards.find((c): c is DashCard => c.id === dashCardId && c.kind === "dash");
      if (!dash) return 0;
      const evTableIds = new Set(panelEvidenceSources(dash.panel).tables.map((t) => t.tableId));
      const linkedLinks = this.links.filter((l) => l.target === dash.id || l.source === dash.id);
      const targets: { linkId: string; tableCard: TableCard }[] = [];
      for (const l of linkedLinks) {
        if (l.memo) continue;
        const otherId = l.source === dash.id ? l.target : l.source;
        const c = this.cards.find((x): x is TableCard => x.id === otherId && x.kind === "table" && evTableIds.has(x.tableId));
        if (c) targets.push({ linkId: l.id, tableCard: c });
      }
      let collapsed = 0;
      for (const { linkId, tableCard } of targets) {
        this.removeLink(linkId);
        const usedElsewhere = this.links.some((l) => l.source === tableCard.id || l.target === tableCard.id)
          || this.cards.some((c) => (c.kind === "compare" || c.kind === "chart") && c.sources.includes(tableCard.id));
        const hasUserWork = !!tableCard.memo || Object.keys(tableCard.edits ?? {}).length > 0;
        if (tableCard.autoEvidence && !usedElsewhere && !hasUserWork) this.remove(tableCard.id);
        collapsed++;
      }
      if (collapsed > 0 && this.error.includes("원본 공시 표")) this.error = "";
      return collapsed;
    },
    // ---------- 분석 세션 (본인만) ----------
    akey() { return `${this.canvasId}|${this.user?.employeeNo ?? ""}`; },  // 예전 저장분과 같은 키(사번)를 쓴다
    readAnalyses() { const hid = new Set(readH()[this.akey()] ?? []); return (readA()[this.akey()] ?? []).filter((s) => !hid.has(s.base ?? s.id)); },
    /**
     * 서버 분석 모드(#220): 이 캔버스의 분석을 서버에서 읽어 세션 목록으로 바꾼다. 캔버스 권한자 모두의 분석이 보이고 만든 사람을 붙인다.
     * 검토가 끝난 분석만 세션이 된다(진행 중 · 실패는 수만 센다). 질문은 서버가 가장 최근에 성공한 결과만 싣고, 없으면 질문 대기.
     * 내 목록에서 숨긴 분석은 빼고, 이 브라우저에서 만든 분석은 저장해 둔 캔버스 서명 · 업데이트 묶음을 이어 쓴다.
     */
    async loadServerAnalyses(signal?: AbortSignal) {
      if (ANALYSIS_SYNC_MODE !== "server" || !/^[1-9]\d*$/.test(this.canvasId) || this.openedCanvasId !== this.canvasId) return;
      // 요청을 시작한 캔버스 · 열기 회차를 기억해, 기다리는 동안 다른 캔버스로 옮기거나 같은 캔버스를 다시 열면 성공 · 실패 모두 버린다
      // 앞서 읽던 요청은 취소한다(재접속 · 번호 누락으로 다시 읽으면 겹치지 않게). 취소된 요청은 결과를 쓰지 않는다
      analysesCtl?.abort();
      const ctl = analysesCtl = new AbortController();
      signal = signal ?? ctl.signal;
      const canvasId = this.canvasId, reload = serverReload;
      const stale = () => ctl.signal.aborted || reload !== serverReload || canvasId !== this.canvasId || this.openedCanvasId !== canvasId;
      const idsAtStart = new Set(this.analyses.map((s) => s.id));
      this.analysesLoading = true;
      try {
        const list = await listAnalyses(canvasId, signal);
        const done = list.filter((a) => a.status === "SUCCEEDED").slice(0, SERVER_ANALYSES_MAX);
        // 단건 조회 실패는 "없는 분석"이 아니다. 실패한 분석은 화면에 있던 세션을 그대로 두고 일부 실패를 알린다
        const details = await Promise.all(done.map((a) => getAnalysis(a.id, signal).then((d) => ({ id: a.id, d }), (err: unknown) => {
          if (err instanceof DOMException && err.name === "AbortError") throw err;
          return { id: a.id, d: null };
        })));
        if (stale()) return;
        await this.rememberAnalysisAuthors(done.map((a) => a.requestedBy), signal);
        if (stale()) return;
        const local = new Map((readA()[this.akey()] ?? []).filter((x) => x.serverId).map((x) => [x.serverId!, x]));
        const hid = new Set(readH()[this.akey()] ?? []);
        const shown = new Map(this.analyses.map((x) => [x.id, x]));
        let failed = 0;
        // 아직 서버에 보내지 않은 편집이 있으면 지금 서명(this.sig)은 서버 상태보다 앞서 있다. 편집 번호를 모른다고 넘겨
        // 다른 사람 · 다른 브라우저의 분석에 지금 서명을 붙이지 않는다(낡은 분석이 최신으로 보이고 질문하기가 열리지 않게)
        const currentSeq = outbox?.pending ? null : tracker?.lastSeq ?? null;
        const sessions = details.flatMap(({ id, d }) => {
          if (!d) { failed++; const kept = shown.get("a" + String(id)); return kept ? [kept] : []; }
          const s = serverSession(d, { local: local.get(String(d.id)), sig: this.sig, currentSeq,
            creator: d.requestedBy === this.user?.id ? (this.user?.name ?? "나") : this.nameOf(d.requestedBy) });
          return s && !hid.has(s.base ?? s.id) ? [s] : [];
        });
        this.analyses = mergeSessions(sessions, this.analyses, idsAtStart);
        this.analysesPending = list.filter((a) => a.status === "QUEUED" || a.status === "RUNNING").length;
        this.analysesError = failed ? `분석 ${failed}건을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.` : "";
      } catch (e) {
        if ((e instanceof DOMException && e.name === "AbortError") || stale()) return;
        this.analysesError = "분석 목록을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.";
      } finally {
        // 더 새 요청이 시작됐으면 읽는 중 표시는 그 요청이 끈다
        if (analysesCtl === ctl) { analysesCtl = null; if (!stale()) this.analysesLoading = false; }
      }
    },
    // 이름을 모르는 만든 사람이 있으면 공유 명단(보기 권한도 읽을 수 있음)으로 이름을 채운다. 실패하면 "사용자 {id}"로 둔다
    async rememberAnalysisAuthors(ids: number[], signal?: AbortSignal) {
      if (!ids.some((id) => id !== this.user?.id && this.people[id] == null)) return;
      try {
        const shares = await getShares(this.canvasId, signal);
        this.rememberPerson(shares.owner);
        for (const m of shares.members) this.rememberPerson({ id: m.userId, name: m.name, dept: m.dept });
      } catch { /* 이름 없이 표시 */ }
    },
    // 새로 분석하기 · 업데이트 모두 새 결과를 앞에 쌓는다 (업데이트는 base로 같은 세션의 새 버전).
    // 재접속으로 같은 서버 분석이 이미 들어왔다면 중복 추가하지 않고 기존 항목을 갱신하며 버전 묶음(base)을 보존한다.
    pushAnalysis(s: Session) {
      const same = (x: Session) => x.id === s.id || (!!s.serverId && x.serverId === s.serverId);
      const merge = (prev: Session): Session => ({
        ...prev,
        ...s,
        base: s.base ?? prev.base,
        questions: s.questions ?? prev.questions,
        report: s.report ?? prev.report,
        eval: s.eval ?? prev.eval,
      });
      const idx = this.analyses.findIndex(same);
      this.analyses = idx >= 0
        ? this.analyses.map((x, i) => (i === idx ? merge(x) : x))
        : [s, ...this.analyses];
      const all = readA();
      const saved = all[this.akey()] ?? [];
      const sidx = saved.findIndex(same);
      all[this.akey()] = sidx >= 0
        ? saved.map((x, i) => (i === sidx ? merge(x) : x))
        : [s, ...saved];
      writeA(all);
    },
    // 세션 지우기 = 내 목록에서 숨김. 결과(모든 버전)는 저장소에 그대로 둔다
    hideAnalysis(base: string) {
      this.analyses = this.analyses.filter((x) => (x.base ?? x.id) !== base);
      const h = readH(); h[this.akey()] = [...new Set([...(h[this.akey()] ?? []), base])]; writeH(h);
    },
    // 질문은 검토 화면에서 질문하기를 눌렀을 때 그 세션에 붙인다 (세션의 검토는 그대로)
    attachQuestions(id: string, qs: Question[], extra: Pick<Partial<Session>, "report" | "assume" | "missingInputs"> = {}) {
      const s = this.analyses.find((x) => x.id === id); if (!s) return;
      Object.assign(s, extra, { questions: qs });
      const all = readA(); all[this.akey()] = (all[this.akey()] ?? []).map((x) => x.id === id ? { ...x, ...extra, questions: qs } : x); writeA(all);
    },
    // 평가는 다음 분기 자료가 들어온 뒤 그 세션에 붙인다 (세션의 검토 · 질문은 그대로)
    attachEval(id: string, ev: Session["eval"]) {
      const s = this.analyses.find((x) => x.id === id); if (!s) return;
      s.eval = ev;
      const all = readA(); all[this.akey()] = (all[this.akey()] ?? []).map((x) => x.id === id ? { ...x, eval: ev } : x); writeA(all);
    },
  },
});

if (import.meta.hot) {
  // 브랜치 전환처럼 App.vue와 이 파일이 함께 바뀌면 vite가 App.vue 업데이트에서 새 모듈을 먼저 읽고 옛 모듈의 콜백을 지운다.
  // 새 모듈의 useCanvas는 Pinia를 모르므로 acceptHMRUpdate가 그냥 끝나고 열린 탭의 스토어에 새 함수가 붙지 않는다(#712).
  // hot.data는 모듈 판이 바뀌어도 남으므로 여기 Pinia를 미리 넣어 둔다
  import.meta.hot.data.pinia ??= getActivePinia();
  import.meta.hot.accept(acceptHMRUpdate(useCanvas, import.meta.hot));
}
