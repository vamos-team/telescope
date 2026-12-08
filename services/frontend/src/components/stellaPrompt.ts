// 하단 stella(AI) 입력창의 대화 문구(#628): 고른 카드에 맞는 추천과, 말풍선에 띄울 말.
// 입력창에는 안내 문구(placeholder)를 두지 않고 stella가 말풍선으로 말한다. 진행 · 결과 · 오류도 말풍선으로 알린다.
import { promptProgressMessage, summaryProgressMessage, formatElapsed } from "./analysisLoading";

export type StellaMode = "plan" | "summary";
/** 추천: 입력창에 채울 문장, stella가 할 말, 어떤 기능으로 실행되는지 */
export interface StellaRecommend { mode: StellaMode; text: string; say: string; runAs: string }

export const PLAN_EXAMPLE = "SKT 해킹 사태로 영업이익이 감소한 원인과 관련 재무표를 찾아줘";
export const STELLA_GREETING = "무엇을 도와드릴까요?";
const RUN_AS: Record<StellaMode, string> = { plan: "Enter를 누르면 카드 구성으로 실행해요", summary: "Enter를 누르면 AI 정리로 실행해요" };

/**
 * 고른 카드에 맞는 추천. 근거로 쓸 카드를 골랐으면 AI 정리, 아니면 카드 구성이다.
 * 추천 문장을 그대로 보내면 그 기능이 실행되고, 사용자가 문장을 고치면 그 지시로 같은 기능을 실행한다.
 *
 * @param evidenceCount 고른 카드 중 근거로 쓸 수 있는 카드 수(AI 정리 카드 제외)
 * @param regenerate 다시 생성으로 연 것이면 지난 지시(없으면 빈 문자열)
 */
export function recommendPrompt(evidenceCount: number, regenerate?: string | null): StellaRecommend {
  if (regenerate != null) {
    return { mode: "summary", text: regenerate || `근거 카드 ${evidenceCount}장의 주장과 내용을 다시 정리해 줘`,
      say: `근거가 바뀌었어요. 근거 카드 ${evidenceCount}장으로 다시 정리할까요?`, runAs: RUN_AS.summary };
  }
  if (evidenceCount > 0) {
    return { mode: "summary", text: `고른 카드 ${evidenceCount}장의 주장과 내용을 정리해 줘`,
      say: `고른 카드 ${evidenceCount}장을 정리해 드릴까요?`, runAs: RUN_AS.summary };
  }
  return { mode: "plan", text: PLAN_EXAMPLE, say: STELLA_GREETING, runAs: RUN_AS.plan };
}

export interface StellaSay { tone: "ask" | "busy" | "info" | "warn" | "error"; text: string; sub?: string; note?: string; lines?: { label: string; reason: string }[]; retry?: string }

/**
 * 말풍선에 띄울 말. 진행 중 → 실패 · 빈 결과 → 결과 안내 → 평소(추천) 순으로 고른다.
 */
export function stellaSay(s: {
  busy: boolean; mode: StellaMode; jobStatus: string | null; elapsedSec: number; quarter: string;
  feedback: { kind: "error" | "empty"; text: string } | null; retryLabel?: string;
  result: { summary: string; reasons: { label: string; reason: string }[] } | null;
  recommend: StellaRecommend; notice?: string;
  /** 외부 AI 전송 안내: 이 브라우저에서 아직 알리지 않았을 때만 넘긴다. 실행 전(추천을 말할 때)에 함께 말한다 */
  aiNote?: string;
}): StellaSay {
  if (s.busy) {
    return { tone: "busy", text: (s.mode === "summary" ? summaryProgressMessage : promptProgressMessage)(s.jobStatus, s.elapsedSec),
      sub: `기준: ${s.quarter} · ${formatElapsed(s.elapsedSec)}` };
  }
  if (s.feedback) return { tone: s.feedback.kind === "error" ? "error" : "warn", text: s.feedback.text, retry: s.feedback.kind === "error" ? (s.retryLabel || "다시 시도") : undefined };
  if (s.result) return { tone: "info", text: s.result.summary, lines: s.result.reasons.length ? s.result.reasons : undefined };
  return { tone: "ask", text: s.recommend.say, sub: s.notice || s.recommend.runAs, ...(s.aiNote ? { note: s.aiNote } : {}) };
}

// 외부 AI 전송 안내를 이 브라우저에서 이미 알렸는지. 저장소를 못 쓰면(시크릿 모드 등) 알리지 않은 것으로 보고, 그 탭에서는 열 때마다 한 번씩 알린다
const AI_NOTE_KEY = "telescope-stella-ai-note";
export function aiNoteSeen(): boolean {
  try { return localStorage.getItem(AI_NOTE_KEY) === "1"; } catch { return false; }
}
export function markAiNoteSeen(): void {
  try { localStorage.setItem(AI_NOTE_KEY, "1"); } catch { /* 저장 못 해도 동작은 그대로 */ }
}

/** 입력칸의 커서를 글 끝에 둔다(선택 없음). */
export function caretToEnd(el: { value: string; setSelectionRange: (start: number, end: number) => void }): void {
  const end = el.value.length;
  el.setSelectionRange(end, end);
}
