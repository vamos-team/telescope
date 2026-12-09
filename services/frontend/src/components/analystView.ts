// 애널리스트 의견 카드(#658)의 순수 계산: 버튼 조건, 대상 회사 후보, 라벨 · 확률 표기, 근거 선 대상.
// 결과 계약은 backend #657(api-spec 7.10)과 ai #659(ai-contract 2.19)를 따른다. 근거 바뀜 · 본문 근거 구간은 summaryCard.ts를 같이 쓴다.
import type { Doc } from "../api";
import type { Card } from "../stores/canvas";
import { isAiCardKind, summaryText, type EvidenceCard, type EvidenceLink, type SummaryCite } from "./summaryCard";

export type Opinion = "BUY" | "HOLD" | "SELL";
export type Direction = "UP" | "KEEP" | "DOWN";
/** 예측모델이 받는 회사(한 번에 한 곳). */
export const ANALYST_COMPANIES = ["SKT", "KT", "LGU+"] as const;
export const OPINION_LABEL: Record<Opinion, string> = { BUY: "매수", HOLD: "중립", SELL: "매도" };
export const DIRECTION_LABEL: Record<Direction, string> = { UP: "상향", KEEP: "유지", DOWN: "하향" };
/** 카드에 늘 보이는 표기(#656에서 문구 확정). */
/** 연간 결과를 캔버스로 옮길 때(to-canvas, #679) 한 번에 보내는 근거 표 카드 상한 */
export const TO_CANVAS_TABLES_MAX = 50;
/** 근거 표를 결과 순서대로 앞에서부터 상한까지 자르고, 잘렸으면 안내 문구를 돌려준다 */
export function capEvidenceTables<T>(tables: T[]): { tables: T[]; notice: string } {
  const kept = tables.slice(0, TO_CANVAS_TABLES_MAX);
  return { tables: kept, notice: kept.length < tables.length ? `근거 표 ${tables.length}개 중 ${kept.length}개만 옮겼어요.` : "" };
}
export const ANALYST_VIEW_DISCLAIMER = "고른 자료 기준 모델 추정이며 투자 권유가 아닙니다.";
/** 둘러보기 연간 인사이트(카드를 고르지 않은 결과)의 표기 */
export const ANALYST_VIEW_DISCLAIMER_ANNUAL = "모델 추정이며 투자 권유가 아닙니다.";

export interface LabelProbs<L extends string> { label: L; probs: Partial<Record<L, number>> }
/** 애널리스트 의견 실행 결과 하나(GET /api/v1/analyst-views/{id}를 화면 모양으로 맞춘 것). 고치지 않고 실행마다 쌓인다. */
export interface AnalystViewRun {
  id: string;
  asOfDate: string | null;
  company: string;
  selectedCardIds: string[];
  evidenceCards: EvidenceCard[];
  evidenceLinks?: EvidenceLink[];
  title?: string;
  opinion: LabelProbs<Opinion> | null;
  targetDirection: LabelProbs<Direction> | null;
  /** 기준 시점 이전 마지막 종가. 없으면 null("현재 주가 없음") */
  currentPrice: { value: number; unit: string; date: string | null } | null;
  /** 기준 시점까지의 최근 주가(목표주가 방향 차트의 선). 서버 계약에 아직 없음(#657 제안) → 없으면 선 없이 방향만 그린다 */
  priceHistory?: { date: string; close: number }[];
  /** 아젠다 키워드(가중치는 표시하지 않는다) */
  agenda: string[];
  body: string;
  cites: SummaryCite[];
  /** 요약 근거로 쓴 카드: 이 카드들에서 의견 카드로 근거 선을 긋는다 */
  evidenceCardIds: string[];
  missingInputs: string[];
  warnings: string[];
  skippedCardIds: string[];
  /** 둘러보기 연간 인사이트(#658) 결과: 캔버스 실행이 아니라서 근거 바뀜 · 다시 생성을 쓰지 않는다 */
  annual?: boolean;
  /** 연간 결과의 근거 표 셀(backend 7.11 `evidenceTables[] { tableId, rows, cols }`). 캔버스로 옮기면 이 표 카드를 함께 놓는다 */
  evidenceTables?: { tableId: string; rows: number[]; cols: number[] }[];
}

/**
 * 문서 카드가 IR(세부 종류 `ir`) 또는 뉴스(`docId`가 `news:`로 시작, 로컬 데모는 세부 종류 `news`)인지. 서버도 같은 조건을 다시 확인한다(#657).
 * 서버 기준 IR은 "기준 시점 이전에 발행된 IR"이라 화면이 버튼을 열어도 서버가 400으로 거절할 수 있고, 그 문구를 그대로 보인다.
 */
export function isIrOrNewsCard(c: Card | undefined, docOf: (id: string) => Doc | undefined): boolean {
  if (c?.kind !== "doc") return false;
  const kind = docOf(c.docId)?.kind;
  return c.docId.startsWith("news:") || kind === "ir" || kind === "news";
}

/**
 * 대상 회사 후보: 고른 IR · 뉴스 카드의 회사 중 3사에 드는 것(`3사` 같은 묶음 회사는 뺀다). 3사 순서로 돌려준다.
 * 한 곳이면 그 회사로 바로 실행하고, 없거나 여러 곳이면 사용자가 고른다.
 */
export function companyChoices(cards: Card[], docOf: (id: string) => Doc | undefined): string[] {
  const found = new Set(cards.filter((c) => isIrOrNewsCard(c, docOf)).map((c) => (c.kind === "doc" ? docOf(c.docId)?.company : undefined)));
  return ANALYST_COMPANIES.filter((k) => found.has(k));
}

/** 확률(0~1)을 정수 %로. 범위 밖 · 숫자 아님은 0. */
export function percent(p: number | undefined): number {
  return typeof p === "number" && Number.isFinite(p) ? Math.round(Math.min(1, Math.max(0, p)) * 100) : 0;
}

export interface ProbRow { key: string; label: string; pct: number; picked: boolean }
/** 3분류 확률 막대의 줄들(정해진 순서). 결과의 라벨이 고른 줄이다. */
export function probRows<L extends string>(v: LabelProbs<L> | null, order: readonly L[], labels: Record<L, string>): ProbRow[] {
  return order.map((k) => ({ key: k, label: labels[k], pct: percent(v?.probs[k]), picked: v?.label === k }));
}

/** 현재 주가 한 줄. 목표가 금액 · 예상 상승률은 계산해서 보이지 않는다(#656). */
export function priceText(p: AnalystViewRun["currentPrice"]): string {
  if (!p || !Number.isFinite(p.value)) return "현재 주가 없음";
  return `${p.value.toLocaleString("ko-KR")}${p.unit || "원"}${p.date ? ` (${p.date} 기준)` : ""}`;
}

/** 받침이 있으면 '은', 없으면 '는'(한글이 아니면 '은(는)'). */
const topic = (word: string) => {
  const code = word.charCodeAt(word.length - 1) - 0xac00;
  return code < 0 || code > 11171 ? "은(는)" : code % 28 ? "은" : "는";
};
/** 받침이 있으면 '이에요', 없으면 '예요'. */
const copula = (word: string) => { const code = word.charCodeAt(word.length - 1) - 0xac00; return code >= 0 && code <= 11171 && code % 28 ? "이에요" : "예요"; };
/** 빠진 입력 안내 한 줄. 빠진 것이 없으면 빈 문자열. */
export function missingText(items: string[]): string {
  const xs = items.map((s) => s.trim()).filter(Boolean);
  return xs.length ? `※ ${xs.join(" · ")}${topic(xs[xs.length - 1])} 반영되지 않았습니다.` : "";
}

/** 카드에 남기는 제목: 에이전트가 쓴 제목(없으면 본문 첫 문장, 그것도 없으면 기본 이름). 500자(코드 포인트)에서 자른다. */
export function analystViewText(run: Pick<AnalystViewRun, "title" | "body">): string {
  return summaryText(run) || "애널리스트 Agent";
}

/**
 * 근거 구간의 이동 대상: cite의 카드가 캔버스에 없고 표 셀 cite(`[tableId#r…c…]`)면, 캔버스의 같은 표 카드로 바꾼다.
 * 연간 인사이트(#669)는 카드 없이 표 셀 cite만 오므로, 캔버스로 옮긴 근거 표 카드로 이동하게 한다.
 */
export function resolveCite(c: SummaryCite, cards: Card[]): SummaryCite {
  if (c.cardId && cards.some((k) => k.id === c.cardId)) return c;
  const m = /^\[([^#\]]+)#r\d+c\d+\]$/.exec(c.cite);
  const table = m ? cards.find((k) => k.kind === "table" && k.tableId === m[1]) : undefined;
  return table ? { ...c, cardId: table.id } : c;
}

/** 근거 선을 그을 카드: 결과의 evidenceCardIds 중 지금 캔버스에 있고, 쓰지 못한 카드와 AI 카드가 아닌 것. */
export function linkTargets(run: Pick<AnalystViewRun, "evidenceCardIds" | "skippedCardIds">, cards: Card[]): string[] {
  const skipped = new Set(run.skippedCardIds);
  return [...new Set(run.evidenceCardIds)].filter((id) => !skipped.has(id) && cards.some((c) => c.id === id && !isAiCardKind(c.kind)));
}

type InputRun = Pick<AnalystViewRun, "selectedCardIds" | "evidenceCardIds" | "skippedCardIds">;

/**
 * 애널리스트 Agent 카드의 지금 입력 카드: 근거 선으로 이어진 카드와, 지난 실행에 넣었지만 인용되지 않아 선이 없는 카드.
 * 근거 선은 인용한 카드(evidenceCardIds)에만 긋지만(ai-contract 2.19), 실행 입력과 스냅샷(evidenceCards)은 고른 카드 전체다.
 * 그래서 근거 바뀜 판정과 다시 생성은 인용되지 않은 고른 카드도 입력으로 본다. 인용되지 않은 카드 중 지금 캔버스에 남은 것만 넣고,
 * 쓰지 못한 카드(skippedCardIds)는 요약 카드처럼 따로 다룬다. 인용된 카드의 선을 끊으면 여기서 빠져 근거 바뀜으로 보인다.
 *
 * @param linked 지금 근거 선으로 이어진 카드(summarySources)
 * @param run 지난 실행. 없으면(불러오기 전) 이어진 카드만 돌려준다
 */
export function analystInputs(linked: string[], cards: Card[], run: InputRun | null | undefined): string[] {
  if (!run) return linked;
  const cited = new Set(run.evidenceCardIds);
  const skipped = new Set(run.skippedCardIds);
  const uncited = run.selectedCardIds.filter((id) => !cited.has(id) && !skipped.has(id) && !linked.includes(id)
    && cards.some((c) => c.id === id && !isAiCardKind(c.kind)));
  return [...linked, ...new Set(uncited)];
}

/**
 * 애널리스트 Agent 다시 생성의 입력 카드: 요약과 같은 규칙(이어진 카드 + 쓰지 못한 카드)에 인용되지 않은 고른 카드를 더한다.
 *
 * @param base 요약과 같은 규칙의 다시 생성 입력(regenerateSources)
 */
export function analystRegenerateSources(base: string[], cards: Card[], run: InputRun | null | undefined): string[] {
  return [...base, ...analystInputs(base, cards, run).filter((id) => !base.includes(id))];
}

// ---------- 차트(#658 디자인 기준 이미지): 투자의견 막대 · 목표주가 방향 부채꼴 ----------

/** 투자의견 막대 순서(왼쪽 매도 → 오른쪽 매수, 기준 이미지와 같은 방향). */
export const OPINION_BAR_ORDER: readonly Opinion[] = ["SELL", "HOLD", "BUY"];
/** 목표주가 방향 부채꼴 순서(위 상향 → 아래 하향). */
export const DIRECTION_FAN_ORDER: readonly Direction[] = ["UP", "KEEP", "DOWN"];

/** 머리 문장: 앞말 · 색으로 칠할 핵심 말 · 뒷말. tone은 핵심 말의 색(매수 · 상향 빨강, 매도 · 하향 파랑, 나머지는 진한 글자, 한국 시장 관례). */
export interface Headline { pre: string; key: string; post: string; tone: "up" | "down" | "flat" }

/** @param annual 둘러보기 연간 결과(고른 카드가 없음)면 "고른 자료로"를 빼고 말한다 */
export function opinionHeadline(v: LabelProbs<Opinion> | null, annual = false): Headline {
  if (!v) return { pre: "모델이 추정한 투자의견이 없어요", key: "", post: ".", tone: "flat" };
  return { pre: annual ? "모델이 추정한 투자의견은 " : "고른 자료로 모델이 추정한 투자의견은 ", key: OPINION_LABEL[v.label], post: `${copula(OPINION_LABEL[v.label])}(확률 ${percent(v.probs[v.label])}%).`,
    tone: v.label === "BUY" ? "up" : v.label === "SELL" ? "down" : "flat" };
}

export function directionHeadline(v: LabelProbs<Direction> | null): Headline {
  if (!v) return { pre: "모델이 추정한 목표주가 방향이 없어요", key: "", post: ".", tone: "flat" };
  return { pre: "모델은 목표주가가 지금보다 ", key: DIRECTION_LABEL[v.label], post: `될 것으로 봤어요(확률 ${percent(v.probs[v.label])}%).`,
    tone: v.label === "UP" ? "up" : v.label === "DOWN" ? "down" : "flat" };
}

/** 부채꼴 끝 이름표: 방향과 확률만(#656 · 2026-12-09 결정. 목표가 금액 · 예상 상승률은 보이지 않는다, 모델 오차 MAE 18~21.5%p). */
export function fanLabel(dir: Direction, pct: number): string {
  return `${DIRECTION_LABEL[dir]} ${pct}%`;
}

/**
 * 주가 선의 점(SVG 좌표). 값이 하나뿐이면 가운데 높이에 둔다.
 *
 * @param box 그릴 영역 { x, y, w, h }
 */
export function pricePoints(series: { close: number }[], box: { x: number; y: number; w: number; h: number }): [number, number][] {
  const vs = series.map((s) => s.close).filter(Number.isFinite);
  if (!vs.length) return [];
  const lo = Math.min(...vs), hi = Math.max(...vs), span = hi - lo || 1, n = vs.length;
  return vs.map((v, i) => [box.x + (n === 1 ? box.w : (box.w * i) / (n - 1)), hi === lo ? box.y + box.h / 2 : box.y + box.h - ((v - lo) / span) * box.h]);
}
