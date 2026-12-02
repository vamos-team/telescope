// 서버 분석(#218 · #219)을 분석 화면의 세션 모양으로 바꾼다(#220). 목록 · 단건 응답만으로 만들 수 없는 값(캔버스 서명, 업데이트 묶음)은
// 이 브라우저에서 만든 세션이 있으면 그 값을 쓴다
import { normalizePredictionResult, type Session } from "../local/ai";
import type { ServerAnalysis } from "./http";

export interface ServerSessionContext {
  /** 이 브라우저에서 같은 분석을 만들었을 때 저장해 둔 세션(캔버스 서명 · 업데이트 묶음 · 카드 수) */
  local?: Session;
  /** 지금 캔버스의 서명. 분석한 상태와 지금 캔버스가 같으면 이 값을 써 "이전 캔버스"로 보이지 않게 한다 */
  sig: string;
  /** 지금 캔버스의 마지막 편집 번호. 모르면 null(분석 상태와 같은지 판단하지 않고 이전 캔버스로 본다) */
  currentSeq: number | null;
  /** 분석을 만든 사람 이름 */
  creator: string;
}

/** 기준 시점(분기 말일 yyyy-MM-dd)을 캔버스 분기 표기("2026년 1분기")로. 형식이 다르면 그대로 */
export function quarterOfAsOf(asOfDate: string): string {
  const m = /^(\d{4})-(\d{2})-\d{2}$/.exec(asOfDate);
  return m ? `${m[1]}년 ${Math.ceil(Number(m[2]) / 3)}분기` : asOfDate;
}

/**
 * 서버 분석 하나를 세션으로. 검토 결과가 없으면(진행 중 · 실패) null.
 * 질문은 서버가 가장 최근에 성공한 질문 생성 결과만 싣는다(#219). 없으면 null = 질문 대기.
 */
export function serverSession(d: ServerAnalysis, ctx: ServerSessionContext): Session | null {
  if (!d.review) return null;
  const local = ctx.local;
  const parsed = Array.isArray(d.questions)
    ? normalizePredictionResult({ questions: d.questions, report: d.report ?? undefined, assumptions: d.assumptions ?? undefined })
    : null;
  const sameCanvas = ctx.currentSeq !== null && d.canvasLastSeq === ctx.currentSeq;
  return {
    id: "a" + String(d.id),
    serverId: String(d.id),
    base: local?.base,
    at: d.createdAt,
    sig: local?.sig ?? (sameCanvas ? ctx.sig : `server:${d.canvasLastSeq}`),
    cards: local?.cards ?? 0,
    quarter: local?.quarter ?? quarterOfAsOf(d.asOfDate),
    review: d.review,
    report: parsed?.report,
    questions: parsed ? parsed.questions : null,
    assume: parsed?.assumptions ?? local?.assume ?? [],
    eval: d.evaluation ?? local?.eval ?? null,
    missingInputs: d.missingInputs ?? undefined,
    by: ctx.creator,
  };
}

/**
 * 서버에서 읽은 세션과 지금 화면의 세션을 합친다. 목록을 읽는 동안 화면에서 일어난 일을 잃지 않으려는 것이다.
 * - 읽는 동안 새로 만든 세션(읽기 시작할 때 없던 것)이 서버 목록에 없으면 앞에 남긴다
 * - 같은 세션인데 화면에는 질문이 붙어 있고 서버 결과에는 없으면(읽는 동안 질문하기를 마침) 화면의 질문을 쓴다
 */
export function mergeSessions(loaded: Session[], current: Session[], idsAtStart: ReadonlySet<string>): Session[] {
  const byId = new Map(current.map((s) => [s.id, s]));
  const merged = loaded.map((s) => {
    const now = byId.get(s.id);
    return now?.questions && !s.questions
      ? { ...s, questions: now.questions, report: now.report, assume: now.assume, missingInputs: now.missingInputs }
      : s;
  });
  const loadedIds = new Set(loaded.map((s) => s.id));
  const added = current.filter((s) => !idsAtStart.has(s.id) && !loadedIds.has(s.id));
  return [...added, ...merged];
}
