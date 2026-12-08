// 분석 화면 로딩 중 진행 안내 문구 및 경과 시간 포맷(#495)
import { quarterIndex } from "../local/period";

export type AnalysisLoadingMode = "review" | "questions";
export type AnalysisJobState = "QUEUED" | "RUNNING" | null;

/**
 * 실제 서버 작업 상태(QUEUED/RUNNING)와 경과 시간(초)을 바탕으로 진행 안내 문구를 돌려준다.
 * 백엔드가 세부 파이프라인 단계를 내려주지 않으므로, 실제 완료된 것처럼 오해하지 않게 부드러운 안내 문구를 쓴다.
 */
export function analysisLoadingMessage(
  mode: AnalysisLoadingMode,
  jobStatus: AnalysisJobState,
  elapsedSec: number,
): string {
  if (jobStatus === "QUEUED") {
    return mode === "questions"
      ? "질문 생성 요청을 순서대로 준비하는 중…"
      : "분석 요청을 순서대로 준비하는 중…";
  }
  if (mode === "questions") {
    if (elapsedSec < 12) return "근거가 충분한 주장을 모으는 중…";
    if (elapsedSec < 35) return "애널리스트 관점의 핵심 쟁점을 정리하는 중…";
    return "예상 질문과 리포트를 마무리하는 중… (잠시만 기다려 주세요)";
  }
  if (elapsedSec < 12) return "캔버스의 카드 · 연결 · 메모를 정리하는 중…";
  if (elapsedSec < 35) return "공시 · 문서 근거를 대조하고 판정하는 중…";
  return "AI 인사이트와 보완 근거를 정리하는 중… (잠시만 기다려 주세요)";
}

/** 경과 시간(초)을 "12초" 또는 "1분 5초" 형식으로 바꾼다. */
export function formatElapsed(elapsedSec: number): string {
  const sec = Math.max(0, Math.floor(elapsedSec));
  if (sec < 60) return `${sec}초`;
  const min = Math.floor(sec / 60);
  const rem = sec % 60;
  return `${min}분 ${rem}초`;
}

export interface ReviewResume {
  jobId: number;
  analysisId: number;
  jobDone: boolean;
  /** 첫 POST /analyses 시점의 캔버스 스냅샷 메타데이터(재개 시 현재 캔버스 서명으로 덮어쓰지 않게) */
  sig: string;
  cards: number;
  quarter: string;
  base?: string;
}

export interface QuestionsResume {
  jobId: number;
  jobDone: boolean;
}

export type FailedAnalysisAction =
  | { kind: "review"; mode: "new" | "update"; userInput: string; sessionId: string | null; resume?: ReviewResume }
  | { kind: "questions"; sessionId: string; resume?: QuestionsResume };

/** 실패한 작업이 현재 보고 있는 세션에 해당하는지 확인한다(다른 세션으로 바꾼 뒤 오작동 방지). */
export function matchesFailedSession(failed: FailedAnalysisAction | null, currentSessionId: string | null): boolean {
  if (!failed) return false;
  if (failed.kind === "questions") return failed.sessionId === currentSessionId;
  if (failed.mode === "update") return failed.sessionId !== null && failed.sessionId === currentSessionId;
  return true;
}

/** 재시도 버튼이 실제로 실행 가능한지(클릭 시 무반응 방지)와 차단 안내 문구를 계산한다. */
export function retryAvailability(
  failed: FailedAnalysisAction | null,
  ctx: {
    currentSessionId: string | null;
    doing: boolean;
    hasCards: boolean;
    hasQuestions: boolean;
    stale: boolean;
    canAsk: boolean;
    canQuestion: boolean;
  },
): { enabled: boolean; reason: string } {
  if (!failed || ctx.doing || !matchesFailedSession(failed, ctx.currentSessionId)) {
    return { enabled: false, reason: "" };
  }
  if (failed.kind === "review") {
    return { enabled: !!failed.resume || ctx.hasCards, reason: "" };
  }
  if (ctx.hasQuestions || !ctx.canAsk || !ctx.canQuestion) {
    return { enabled: false, reason: "" };
  }
  if (!failed.resume && ctx.stale) {
    return {
      enabled: false,
      reason: "캔버스가 변경되어 바로 다시 질문할 수 없어요. 먼저 업데이트하거나 새로 분석한 뒤 질문해 주세요.",
    };
  }
  return { enabled: true, reason: "" };
}

/** AI 카드 배치 진행 문구. 입력창 위 스텔라 아래 질문 자리에 보인다(#553) */
export function promptProgressMessage(jobStatus: string | null, elapsedSec: number): string {
  if (jobStatus === "QUEUED") return "카드 구성 요청을 순서대로 준비하는 중…";
  if (elapsedSec < 10) return "문장에서 회사 · 기간 · 계정을 해석하고 관련 자료를 찾는 중…";
  if (elapsedSec < 28) return "재무표 · IR · 대시보드 후보를 고르고 연결 이유를 정리하는 중…";
  return "카드 배치안을 마무리하는 중… (잠시만 기다려 주세요)";
}

/**
 * 분석 화면 낡음 배너 문구. 캔버스가 바뀌었거나 결과의 기준 시점이 지금 페이지와 다르면(#617) 문구를 돌려주고,
 * 화면은 같은 배너 하나에 업데이트 · 새로 분석하기를 붙인다. 낡지 않았으면 null.
 */
export function staleNotice(s: { interrupted: boolean; stale: boolean; resultQuarter?: string | null; pageQuarter: string }): string | null {
  if (s.interrupted) return "분석 중 캔버스가 변경되었습니다. 다시 분석해 주세요.";
  const quarter = s.resultQuarter && s.resultQuarter !== s.pageQuarter
    ? `이 결과는 기준 시점 ${s.resultQuarter}로 만들었습니다. 지금 페이지 기준 시점은 ${s.pageQuarter}입니다. 새 기준으로 보려면 다시 분석하세요.` : "";
  if (s.stale) return quarter ? `캔버스가 변경되었습니다. ${quarter}` : "캔버스가 변경되었습니다.";
  return quarter || null;
}

// 주장 카드는 그 카드의 지적을 머리에 보여 준다('근거 부족'은 판정 배지가 대신한다).
// 거기 나오지 않는 지적(주장 없는 카드, 부족 판정 주장이 없는 카드의 '근거 부족')만 지적 표에 남긴다(#564)
export function tableFindings<G extends { id: string; items: { text: string }[] }>(
  groups: G[],
  claims: { cardId?: string; verdict: string }[],
): G[] {
  return groups.flatMap((g) => {
    const own = claims.filter((c) => c.cardId === g.id);
    if (!own.length) return [g];
    const shortShown = own.some((c) => c.verdict === "부족");
    const items = g.items.filter((f) => f.text === "근거 부족" && !shortShown);
    return items.length ? [{ ...g, items }] : [];
  });
}

/**
 * 평가 대상 분기 라벨. 평가 대기 화면과 결과가 같은 분기를 가리켜야 한다.
 * 결과가 있으면 그 라벨, 목업 평가면 기준 시점과 상관없이 데모 자료의 분기(mockLabel), 서버 평가면 기준 시점의 다음 분기.
 */
export function evalTargetLabel(resultLabel: string | undefined, mockLabel: string | undefined, quarter: string | undefined): string {
  if (resultLabel || mockLabel) return (resultLabel || mockLabel)!;
  const i = quarterIndex(quarter);
  return i === undefined ? "다음 분기" : `${(i % 4) + 1}Q${String(Math.floor(i / 4)).slice(-2)}`;
}
