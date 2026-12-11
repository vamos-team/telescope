/**
 * 보고서 화면 논리(#832, docs/ai/agent-report.md 5장). `ReportView.vue` · `ReportBlocks.vue`는 이 함수를 그리기만 한다.
 * 숫자는 agent가 채운 값(`filled`) 그대로다. 화면은 자릿수 표기만 정한다.
 */
import { DIRECTION_LABEL, OPINION_LABEL, percent, type LabelProbs } from "./analystView";
import type { QuoteFilled, ReportBlock, ReportDoc, ReportOpinion, ReportRunView } from "./report";

export type Segment = { t: "text"; text: string } | { t: "ref"; blockId: string; label: string };

export const OPINION_FAILED = "참고 의견을 받지 못했습니다.";
export const OPINION_NO_DATA = "재무 데이터 판이 없어 참고 의견을 받지 못했습니다.";
const REF = /\[\[([^[\]]+)\]\]/g;

/** 근거 블록 ID → 근거 번호. 모든 장을 본다 */
export function evidenceMap(doc: ReportDoc): Map<string, number> {
  const out = new Map<string, number>();
  for (const s of doc.sections) for (const b of s.blocks) if (b.evidenceNo != null) out.set(b.id, b.evidenceNo);
  return out;
}

/** 글을 조각으로 나눈다. `[[id]]`가 근거 블록이면 "근거 n" 고리, 없는 블록이면 글자 그대로 둔다 */
export function segments(text: string, evidenceNo: Map<string, number>): Segment[] {
  const out: Segment[] = [];
  const push = (s: string) => {
    if (!s) return;
    const last = out[out.length - 1];
    if (last?.t === "text") last.text += s;
    else out.push({ t: "text", text: s });
  };
  let at = 0;
  for (const m of text.matchAll(REF)) {
    push(text.slice(at, m.index));
    const id = m[1]!.trim(), n = evidenceNo.get(id);
    if (n != null) out.push({ t: "ref", blockId: id, label: `근거 ${n}` });
    else push(m[0]);
    at = m.index! + m[0].length;
  }
  push(text.slice(at));
  return out;
}

/** 참고 의견 칸의 안내 문구. 받은 칸(OK)은 null */
export function opinionMessage(o: ReportOpinion): string | null {
  if (o.status === "FAILED") return OPINION_FAILED;
  if (o.status === "NO_DATA_VERSION") return OPINION_NO_DATA;
  return null;
}

/** 탭 · 목록 이름. 끝난 보고서는 결론을 요약한 제목, 만드는 중 · 실패 · 제목 없는 옛 결과는 묶음 이름(첫 메모 첫 줄) */
export const listLabel = (r: { status: string; bundleName: string; title: string | null | undefined }): string =>
  r.status === "SUCCEEDED" && r.title?.trim() ? r.title.trim() : r.bundleName;
export const tabLabel = (run: ReportRunView): string =>
  run.status === "FAILED" ? `${run.bundleName} · 실패` : listLabel({ ...run, title: run.doc?.title });

/** 설계 5.1 구역 차례. 제목 줄(1번)은 늘 그리므로 넣지 않고, 빈 구역은 뺀다 */
export function docOrder(doc: ReportDoc): { key: string; title: string }[] {
  const parts: [string, string, boolean][] = [
    ["lead", "결론 요약", doc.lead.trim().length > 0],
    ["sections", "본문", doc.sections.length > 0],
    ["opinions", "참고 의견", doc.opinions.length > 0 || !!doc.opinionsSkippedReason],
    ["aiCards", "AI 카드", doc.aiCards.length > 0],
    ["notes", "확인하지 못한 것", doc.notes.length > 0],
    ["refs", "참고한 카드", doc.basis.length > 0 || doc.appendix.length > 0],
    ["warnings", "처리 기록", doc.warnings.length > 0],
  ];
  return parts.filter(([, , show]) => show).map(([key, title]) => ({ key, title }));
}

/** 표 칸 값: 소수 첫째 자리까지, 천 단위 쉼표. 값이 없으면 – */
/** 표 칸. 억원은 정수(소수 아래는 읽는 데 뜻이 없다), 그 밖은 소수 한 자리까지 */
export function cellText(v: number | null | undefined, unit?: string): string {
  if (typeof v !== "number" || !Number.isFinite(v)) return "–";
  if (unit === "억원") return (Math.round(v) || 0).toLocaleString("ko-KR");
  return v.toLocaleString("ko-KR", { maximumFractionDigits: 1 });
}

/** 금액 한 덩이. 억원이면 정수로 반올림해 1만 억원부터 "1조 732억원"처럼 쓴다. 그 밖의 단위는 cellText 뒤에 단위를 붙인다 */
export function moneyText(v: number, unit: string): string {
  if (unit !== "억원") return `${cellText(v)}${unit}`;
  const n = Math.round(v) || 0, sign = n < 0 ? "-" : "", abs = Math.abs(n);
  const jo = Math.floor(abs / 10000), eok = abs % 10000;
  if (!jo) return `${sign}${abs.toLocaleString("ko-KR")}억원`;
  return eok ? `${sign}${jo.toLocaleString("ko-KR")}조 ${eok.toLocaleString("ko-KR")}억원` : `${sign}${jo.toLocaleString("ko-KR")}조원`;
}

/** 내부 문서 id 모양(`dart:접수번호@해시`, 공백 없는 `…@…`)이면 사람이 읽을 이름이 아니다 */
const looksLikeId = (t: string): boolean => !/\s/.test(t) && (/@/.test(t) || /^[a-z]+:\S+$/.test(t));

/** 인용 출처 줄. 문서 제목이 내부 id면 카드 이름(name)을 쓴다 */
export function quoteSource(f: QuoteFilled, name: string): string {
  const title = f.title?.trim() && !looksLikeId(f.title.trim()) ? f.title.trim() : name;
  return f.publishedDate ? `${title} · 발행 ${f.publishedDate}` : title;
}

// 문서 적재기 표식(docs/ai/document-loading.md, docReport.ts의 문서 보기 정리와 같은 종류).
// 표 ID는 원문 표(ir:…#t2 · ir:…#vp4-5-1 · dart:…#t3)와 공시 표(20260318000532:D210000)다
const MARKER_RE = /\[(?:(?:원문|공시)\s*)?표\s+[^\]\n]+\]|\[VLM\s*판독,\s*확인\s*필요\]|\[그림\s*설명\]|\[차트\s*안\s*글자\]|\[LLM\s*주석\]/g;
// 인용 앞뒤 글은 원문을 글자 수로 자른 것이라 표식이 반만 남을 수 있다.
// 앞쪽 조각: 닫는 괄호로 끝나는 표식 꼬리. 뒤쪽 조각: 닫히지 않은 표식 머리
const MARKER_TAIL_RE = /^[^[\]\n]*(?:#[a-z]*\d[\d-]*|:D\d{6}|확인\s*필요|설명|글자|주석)\]/;
const MARKER_HEADS = ["원문 표", "공시 표", "표 ", "VLM 판독, 확인 필요", "그림 설명", "차트 안 글자", "LLM 주석"];
const OPEN_TAIL_RE = /\[([^[\]\n]*)$/;

/** 닫히지 않은 `[…`가 표식의 머리(또는 그 앞부분)인지. 일반 글의 대괄호는 남긴다 */
function isMarkerHead(inner: string): boolean {
  const t = inner.replace(/\s+/g, " ");
  return MARKER_HEADS.some((h) => t.startsWith(h) || h.startsWith(t));
}

/** 인용 근거 앞뒤 글에서 문서 적재기 표식을 지운다 */
export function quoteContext(text: string): string {
  let t = (text ?? "").replace(MARKER_RE, " ").replace(MARKER_TAIL_RE, " ");
  const open = OPEN_TAIL_RE.exec(t);
  if (open && isMarkerHead(open[1])) t = t.slice(0, open.index);
  // 표식을 지운 자리에 공백이 겹치지 않게 한다. 앞뒤 끝의 공백 한 칸은 인용 구절과의 띄어쓰기라 남긴다
  return t.replace(/[ \t]{2,}/g, " ");
}

/**
 * 인용 근거를 화면에 그릴 세 조각(앞 글 · 강조 구절 · 뒤 글). 셋 다 표식을 지운다.
 * LLM이 표식 자체를 인용 구절로 고른 보고서가 있어(#893), 구절도 지운다. 지우고 남는 글이 없으면 강조 없이 앞뒤 글만 잇는다
 */
export function quoteParts(f: Pick<QuoteFilled, "before" | "match" | "after">): { before: string; match: string; after: string } {
  const match = quoteContext(f.match).trim();
  const before = quoteContext(f.before);
  const after = quoteContext(f.after);
  if (match) return { before, match, after };
  return { before: `${before.replace(/\s+$/, "")} ${after.replace(/^\s+/, "")}`.replace(/^ /, ""), match: "", after: "" };
}

const KIND_LABEL: Record<string, string> = { card: "카드", memo: "메모", table: "표", compare: "비교", chart: "시각화", doc: "문서", news: "뉴스",
  dash: "대시보드", summary: "AI 요약", analyst_view: "애널리스트" };
export const kindLabel = (kind: string): string => KIND_LABEL[kind] ?? kind;

export const OP_LABEL: Record<string, string> = { ratio: "비율", diff: "차이", growth: "증가율", sum: "합계" };

type Cell = { label?: unknown; period?: unknown; value?: unknown; unit?: unknown };
const cellLine = (c: Cell) =>
  [c.period, c.label].filter((x) => typeof x === "string" && x).join(" ") + ` ${cellText(typeof c.value === "number" ? c.value : null, typeof c.unit === "string" ? c.unit : undefined)}${typeof c.unit === "string" ? c.unit : ""}`;

/** 부록 카드 내용 줄(에이전트 글 없이 카드 내용만). 표 · 비교 · 대시보드는 셀 값, 문서는 발행일 · 카드 요약, 뉴스는 제목 */
export function appendixLines(item: ReportDoc["appendix"][number]): string[] {
  const c = item.content;
  const cells = Array.isArray(c.cells) ? (c.cells as Cell[]).map(cellLine) : [];
  if (cells.length) return cells;
  const out: string[] = [];
  if (typeof c.publishedDate === "string" && c.publishedDate) out.push(`발행 ${c.publishedDate}`);
  if (typeof c.summary === "string" && c.summary.trim()) out.push(c.summary.trim());
  if (!out.length && typeof c.title === "string" && c.title !== item.label) out.push(c.title);
  return out;
}

/**
 * 부록 · 바탕 묶음의 카드 이름. 서버 이름표가 비었거나 종류 이름 그대로면(`doc` 등, 캔버스 카드에 제목 칸이 없을 때)
 * 캔버스의 카드 이름(`title`, 스토어 `cardTitle`)을 쓰고, 카드가 캔버스에 없으면 `문서 카드`처럼 종류 이름을 쓴다.
 */
export function cardName(c: { cardId: string; kind: string; label: string }, title?: (cardId: string) => string): string {
  const label = c.label.trim();
  if (label && label !== c.kind && label !== c.cardId) return label;
  const fromCanvas = title?.(c.cardId);
  if (fromCanvas && fromCanvas !== c.cardId) return fromCanvas;
  return `${kindLabel(c.kind)} 카드`;
}

export type BlockGroup = { kind: "one"; block: ReportBlock } | { kind: "calc"; blocks: ReportBlock[] };

/** 이웃한 calc 블록을 한 표로 묶는다(stella처럼 계산 하나가 표 한 장). 사이에 다른 블록이 끼면 나눈다 */
export function groupBlocks(blocks: ReportBlock[]): BlockGroup[] {
  const out: BlockGroup[] = [];
  for (const b of blocks) {
    const last = out[out.length - 1];
    if (b.type === "calc" && last?.kind === "calc") last.blocks.push(b);
    else out.push(b.type === "calc" ? { kind: "calc", blocks: [b] } : { kind: "one", block: b });
  }
  return out;
}

/** 계산 값 표기. 서버 표기가 억원이면 정수 억원(조 단위 포함)으로 다시 쓰고, 그 밖(%, 배 등)은 그대로 둔다 */
export const calcText = (value: number, display: string): string =>
  /억원$/.test(display.trim()) && Number.isFinite(value) ? moneyText(value, "억원") : display;

/** 참고 의견 막대 한 묶음. order 차례로 선택지마다 한 줄, 없는 라벨은 0%, 폭은 0~100%로 자른다 */
export function opinionBars<T extends string>(lp: LabelProbs<T>, order: readonly T[]): { key: T; label: string; pct: number; picked: boolean }[] {
  const names: Record<string, string> = { ...OPINION_LABEL, ...DIRECTION_LABEL };
  return order.map((k) => ({ key: k, label: names[k] ?? k, pct: percent(lp.probs[k]), picked: k === lp.label }));
}

export const OPINION_ORDER = ["BUY", "HOLD", "SELL"] as const;
export const DIRECTION_ORDER = ["UP", "KEEP", "DOWN"] as const;

export interface ReferenceRow { cardId: string; kind: string; label: string; inReport: boolean; lines: string[] }

/** "참고한 카드" 한 목록(stella 참고한 페이지처럼). 바탕 묶음 차례로, 본문에 쓴 카드는 inReport, 부록 카드는 카드 내용 줄을 붙인다.
 *  바탕 묶음에 없는 부록 카드도 뒤에 싣는다(서버가 둘을 따로 만들므로 빠뜨리지 않는다) */
export function referenceList(doc: ReportDoc): ReferenceRow[] {
  const appx = new Map(doc.appendix.map((a) => [a.cardId, a]));
  const rows: ReferenceRow[] = doc.basis.map((b) => {
    const a = appx.get(b.cardId);
    return { cardId: b.cardId, kind: b.kind, label: b.label, inReport: b.usedInBody, lines: a ? appendixLines(a) : [] };
  });
  const seen = new Set(rows.map((r) => r.cardId));
  for (const a of doc.appendix) if (!seen.has(a.cardId)) rows.push({ cardId: a.cardId, kind: a.kind, label: a.label, inReport: false, lines: appendixLines(a) });
  return rows;
}
