// 하단 stella(AI) 입력창의 대화 문구(#528, #628): 추천과, 말풍선에 띄울 말.
// 입력창 안에는 빈 칸일 때 흐린 예시 힌트만 두고(Tab으로 채움, #739), 질문 · 진행 · 결과 · 오류는 stella가 말풍선으로 말한다.
// stella는 카드 배치(구성) Agent만 실행한다. 요약 Agent · 애널리스트 Agent는 하단 중앙바 버튼과 그 위 말풍선이 맡는다(#658, App.vue agentSay).
import { promptProgressMessage, formatElapsed } from "./analysisLoading";

/** 추천: 빈 입력창에 흐리게 보일 예시(Tab으로 채움), stella가 할 말, 어떻게 실행하는지 */
export interface StellaRecommend { hint: string; say: string; runAs: string }

export const PLAN_EXAMPLE = "SKT 해킹 사태로 영업이익이 감소한 원인과 관련 재무표를 찾아줘";
export const STELLA_GREETING = "무엇을 도와드릴까요?";

/**
 * stella 말 걸기(#740): 하단 바의 stella 별 위 말풍선이 차례로 말하는 문구. stella가 실제로 하는 일(카드 구성)만 알린다:
 * 문장 · 사건으로 관련 공시 표 · 공시 원문 · IR · 뉴스를 찾아 카드로 놓고 연결한다. 요약 · 애널리스트는 하단 바 버튼이 맡으므로 말하지 않는다.
 */
export const STELLA_CHATTER = [
  "궁금한 것이 있으면 물어보세요!",
  "말씀만 하시면 제가 대신 카드를 만들어 드릴게요!",
  "사건을 알려 주시면 관련 재무표를 찾아 드려요.",
  "공시 · IR · 뉴스에서 근거를 찾아 캔버스에 놓아 드려요.",
  "찾은 카드는 선으로 이어서 흐름이 보이게 해 드려요.",
  "/ 키를 누르면 언제든 저를 부를 수 있어요.",
] as const;

/** 입력창이 닫힌 동안 카드 구성이 끝났을 때(#808) 별 위 말풍선이 열어 볼 때까지 띄우는 알림 */
export const STELLA_DONE_CHAT = "카드 배치를 마쳤어요. 눌러서 확인해 보세요.";

/** 말 걸기 박자(ms): 조용해진 뒤 첫 말까지 · 한 문구를 보이는 시간 · 다음 문구까지 쉬는 시간. 한 바퀴 9초(5~10초 간격) */
export const CHAT_FIRST_MS = 6000;
export const CHAT_SHOW_MS = 6000;
export const CHAT_REST_MS = 3000;

/** 카드 구성 추천: 예시 문장을 힌트로 보이고 인사한다. 입력창 값은 채우지 않는다(#739). */
export function recommendPrompt(): StellaRecommend {
  return { hint: PLAN_EXAMPLE, say: STELLA_GREETING, runAs: "Enter를 누르면 카드 구성으로 실행해요" };
}

/** 결과의 연결 한 줄. from · to가 있으면 말풍선이 "출발 → 도착"으로 나눠 그리고, 없으면 label 그대로 */
export interface StellaLine { label: string; reason: string; from?: string; to?: string }
/** 카드 구성 결과: 제목(summary) · 보조 줄(meta, 기준일 등) · 연결 목록 */
export interface StellaResult { summary: string; meta?: string; reasons: StellaLine[] }
export interface StellaSay { tone: "ask" | "busy" | "info" | "warn" | "error"; text: string; sub?: string; meta?: string; note?: string; lines?: StellaLine[]; retry?: string }

/**
 * 말풍선에 띄울 말. 진행 중 → 실패 · 빈 결과 → 결과 안내 → 평소(추천) 순으로 고른다.
 */
export function stellaSay(s: {
  busy: boolean; jobStatus: string | null; elapsedSec: number; quarter: string;
  feedback: { kind: "error" | "empty"; text: string } | null; retryLabel?: string;
  result: StellaResult | null;
  recommend: StellaRecommend; notice?: string;
  /** 외부 AI 전송 안내: 이 브라우저에서 아직 알리지 않았을 때만 넘긴다. 실행 전(추천을 말할 때)에 함께 말한다 */
  aiNote?: string;
}): StellaSay {
  if (s.busy) {
    return { tone: "busy", text: promptProgressMessage(s.jobStatus, s.elapsedSec),
      sub: `기준: ${s.quarter} · ${formatElapsed(s.elapsedSec)}` };
  }
  if (s.feedback) return { tone: s.feedback.kind === "error" ? "error" : "warn", text: s.feedback.text, retry: s.feedback.kind === "error" ? (s.retryLabel || "다시 시도") : undefined };
  if (s.result) return { tone: "info", text: s.result.summary, ...(s.result.meta ? { meta: s.result.meta } : {}), lines: s.result.reasons.length ? s.result.reasons : undefined };
  return { tone: "ask", text: s.recommend.say, sub: s.notice || s.recommend.runAs, ...(s.aiNote ? { note: s.aiNote } : {}) };
}

// 외부 AI 전송 안내를 이 브라우저에서 이미 알렸는지. 저장소를 못 쓰면(시크릿 모드 등) 알리지 않은 것으로 보고, 그 탭에서는 열 때마다 한 번씩 알린다
// 요약 Agent · 애널리스트 Agent(#658)는 하단 중앙바 버튼을 처음 누를 때 따로 알리고 기록한다
export const AI_NOTE_KEY = "telescope-stella-ai-note";
export const SUMMARY_NOTE_KEY = "telescope-agent-note-summary";
export const ANALYST_NOTE_KEY = "telescope-stella-ai-note-analyst";
export function aiNoteSeen(key = AI_NOTE_KEY): boolean {
  try { return localStorage.getItem(key) === "1"; } catch { return false; }
}
export function markAiNoteSeen(key = AI_NOTE_KEY): void {
  try { localStorage.setItem(key, "1"); } catch { /* 저장 못 해도 동작은 그대로 */ }
}

/** 입력칸의 커서를 글 끝에 둔다(선택 없음). */
export function caretToEnd(el: { value: string; setSelectionRange: (start: number, end: number) => void }): void {
  const end = el.value.length;
  el.setSelectionRange(end, end);
}
