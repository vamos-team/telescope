// 서버 분석(#218 · #219)을 분석 화면의 세션 모양으로 바꾼다(#220). 목록 · 단건 응답만으로 만들 수 없는 값(캔버스 서명, 업데이트 묶음)은
// 이 브라우저에서 만든 세션이 있으면 그 값을 쓴다
import { normalizeEvaluation, normalizePredictionResult, type Review, type Session } from "../local/ai";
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

const VERDICTS = ["충분", "보통", "부족"] as const;
type Verdict = (typeof VERDICTS)[number];
const obj = (v: unknown): Record<string, unknown> => (v && typeof v === "object" && !Array.isArray(v) ? v as Record<string, unknown> : {});
const list = (v: unknown): Record<string, unknown>[] => (Array.isArray(v) ? v.filter((x) => x && typeof x === "object").map(obj) : []);
const str = (v: unknown, d = ""): string => (typeof v === "string" ? v : d);
const strs = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : []);
const verdict = (v: unknown, d: Verdict): Verdict => (VERDICTS as readonly unknown[]).includes(v) ? v as Verdict : d;

/**
 * 서버 검토 결과(ai-contract 2.14 review)를 화면의 검토 모양으로 맞춘다. 계약에 없거나 빠진 필드(인사이트의 news 등)는
 * 기본값으로 채워, 화면이 목록 길이를 읽다 멈추지 않게 한다(#220 화면 확인에서 발견).
 */
export function normalizeReview(raw: unknown): Review {
  const r = obj(raw);
  const o = obj(r.overall);
  return {
    overall: { verdict: verdict(o.verdict, "보통"), text: str(o.text) },
    memos: list(r.memos) as unknown as Review["memos"],
    claims: list(r.claims).map((c, i) => ({
      ...c,
      id: str(c.id, `c${i + 1}`),
      text: str(c.text),
      from: str(c.from, str(c.source, "주장")),
      source: str(c.source, "주장"),
      tags: strs(c.tags),
      verdict: verdict(c.verdict, "부족"),
      evidence: list(c.evidence).map((e) => ({ ...e, cite: str(e.cite), label: str(e.label, str(e.cite)), source: str(e.source) })),
    })) as Review["claims"],
    findings: list(r.findings).map((f) => ({ ...f, cardId: str(f.cardId), level: f.level === "bad" ? "bad" : "warn", text: str(f.text), ref: str(f.ref) })) as Review["findings"],
    insights: list(r.insights).map((x, i) => ({
      ...x,
      id: str(x.id, `i${i + 1}`),
      title: str(x.title),
      facts: list(x.facts).map((f) => ({ ...f, text: str(f.text) })),
      ai: str(x.ai),
      news: strs(x.news),
    })) as Review["insights"],
    note: str(r.note),
  };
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
    asOfDate: d.asOfDate,
    base: local?.base,
    at: d.createdAt,
    sig: local?.sig ?? (sameCanvas ? ctx.sig : `server:${d.canvasLastSeq}`),
    cards: local?.cards ?? 0,
    quarter: local?.quarter ?? quarterOfAsOf(d.asOfDate),
    review: normalizeReview(d.review),
    report: parsed?.report,
    questions: parsed ? parsed.questions : null,
    assume: parsed?.assumptions ?? local?.assume ?? [],
    eval: normalizeEvaluation(d.evaluation) ?? local?.eval ?? null,
    missingInputs: d.missingInputs ?? undefined,
    by: ctx.creator,
    userInput: d.userInput?.trim() || undefined,
  };
}

/**
 * 서버에서 읽은 세션과 지금 화면의 세션을 합친다. 목록을 읽는 동안 화면에서 일어난 일을 잃지 않으려는 것이다.
 * - 읽는 동안 새로 만든 세션(읽기 시작할 때 없던 것)이 서버 목록에 없으면 앞에 남긴다
 * - 같은 세션인데 화면에는 질문이 붙어 있고 서버 결과에는 없으면(읽는 동안 질문하기를 마침) 화면의 질문을 쓴다
 * - 화면의 평가가 서버 결과의 평가보다 새로우면(읽는 동안 평가하기를 마침) 화면의 평가를 쓴다
 */
export function mergeSessions(loaded: Session[], current: Session[], idsAtStart: ReadonlySet<string>): Session[] {
  const byId = new Map(current.map((s) => [s.id, s]));
  const merged = loaded.map((s) => {
    const now = byId.get(s.id);
    const withQuestions = now?.questions && !s.questions
      ? { ...s, questions: now.questions, report: now.report, assume: now.assume, missingInputs: now.missingInputs }
      : s;
    // 읽는 동안 평가를 마쳤으면(서버 결과가 평가 전이거나 더 오래됨) 화면의 평가를 쓴다
    return now?.eval?.evaluatedAt && (!s.eval?.evaluatedAt || Date.parse(s.eval.evaluatedAt) < Date.parse(now.eval.evaluatedAt))
      ? { ...withQuestions, eval: now.eval }
      : withQuestions;
  });
  const loadedIds = new Set(loaded.map((s) => s.id));
  const added = current.filter((s) => !idsAtStart.has(s.id) && !loadedIds.has(s.id));
  return [...added, ...merged];
}
