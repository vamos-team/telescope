// AI 정리 카드(#628)의 순수 계산: 근거 스냅샷과 "근거 바뀜" 판정, 본문의 cite 나누기, 카드 놓을 자리.
// 결과 계약은 #627(docs/ai/agent-summary.md), 저장 · 이벤트는 #630을 따른다.
import type { ChartSpec } from "../local/chartSpec";
import type { Card, Link } from "../stores/canvas";
import { parseInline, parseReportBlocks } from "./docReport";

export interface SummaryClaim { text: string; cites: string[] }
/** 근거 ID 하나. cardId는 그 근거가 나온 캔버스 카드(근거 카드로 가는 링크의 대상). */
export interface SummaryCite { cite: string; cardId?: string | null; label?: string | null; source?: string | null; publishedDate?: string | null }
/** 실행할 때의 근거 카드 스냅샷. 위치 · 화면 상태를 뺀 종류별 내용과 카드 메모만 담는다. */
export interface EvidenceCard { id: string; kind: string; [k: string]: unknown }
/** 정리 카드 안의 차트 하나. claimIndexes는 이 차트가 뒷받침하는 주장의 순번(0부터) */
export interface SummaryChart { key: string; claimIndexes: number[]; spec: ChartSpec }
export interface EvidenceLink { source: string; target: string; memo?: string | null }
/** 정리 실행 결과 하나(GET /api/v1/summaries/{id}를 화면 모양으로 맞춘 것). 고치지 않고 실행마다 쌓인다. */
export interface SummaryRun {
  id: string;
  instruction: string;
  asOfDate: string | null;
  selectedCardIds: string[];
  evidenceCards: EvidenceCard[];
  /** 실행할 때 근거 카드 사이의 연결과 선 메모(선 메모도 정리 입력이다). 없으면 견주지 않는다 */
  evidenceLinks?: EvidenceLink[];
  /** 에이전트가 쓴 짧은 제목(#627). 있으면 카드 머리 제목으로 쓴다 */
  title?: string;
  claims: SummaryClaim[];
  /** 차트(0~2개, #627 계약 7.3). 값은 build_chart가 계산한 ChartSpec 그대로이고 화면은 고치지 않는다. 없으면 그리지 않는다 */
  charts?: SummaryChart[];
  body: string;
  gaps: string[];
  cites: SummaryCite[];
  warnings: string[];
  /** 근거로 쓰지 못하고 건너뛴 카드. 근거 선을 긋지 않고 근거 바뀜 판정에서도 뺀다 */
  skippedCardIds: string[];
}

/** 지시 글자 수 상한(#627 계약: 앞뒤 공백을 뺀 1~2,000자). */
export const SUMMARY_INSTRUCTION_MAX = 2000;
/** 한 번에 근거로 고를 수 있는 카드 수(#627 계약). */
export const SUMMARY_CARDS_MAX = 50;

/** 카드에서 근거 내용만 남긴다. 좌표 · 보는 기간 · 정렬 · 만든 경로 · 작성자처럼 내용이 아닌 값은 뺀다. */
export function evidenceOf(c: Card): EvidenceCard {
  const base = { id: c.id, kind: c.kind as string };
  const memo = c.kind !== "memo" && c.memo ? { memo: c.memo } : {};
  switch (c.kind) {
    case "table": return { ...base, tableId: c.tableId, rows: [...c.rows], cols: [...c.cols],
      edits: Object.fromEntries(Object.entries(c.edits).sort(([a], [b]) => a.localeCompare(b))), ...memo };
    case "doc": return { ...base, docId: c.docId, ...memo };
    case "dash": return { ...base, panel: c.panel, ...memo };
    case "compare": case "chart": return { ...base, sources: [...c.sources], ...memo };
    case "memo": return { ...base, text: c.text };
    case "summary": return { ...base, summaryRunId: String(c.summaryRunId), ...memo };
  }
}

/** 정리 카드의 근거 카드: 메모 없는 선으로 정리 카드에 이어진 카드(다른 정리 카드는 근거가 아니다). 선 모양은 사용자 근거 선과 같은 실선이다. */
export function summarySources(cardId: string, cards: Card[], links: Link[]): string[] {
  const byId = new Map(cards.map((c) => [c.id, c]));
  const out: string[] = [];
  for (const l of links) {
    if (l.memo || (l.source !== cardId && l.target !== cardId)) continue;
    const other = byId.get(l.source === cardId ? l.target : l.source);
    if (other && other.kind !== "summary" && !out.includes(other.id)) out.push(other.id);
  }
  return out;
}

/**
 * AI 정리 카드의 근거 선인지: 정리 카드와 다른 종류 카드를 잇는 메모 없는 선.
 * 모양은 사용자 근거 선과 같은 실선이지만, 근거는 실행 결과가 정한 것이라 끝점을 끌어 다시 잇기와 메모 달기는 막는다(연결 해제는 된다).
 */
export function isSummaryEvidenceLink(l: { source: string; target: string; memo?: string }, kindOf: (id: string) => string | undefined): boolean {
  if (l.memo) return false;
  const a = kindOf(l.source), b = kindOf(l.target);
  return !!a && !!b && (a === "summary") !== (b === "summary");
}

/**
 * 다시 생성의 근거: 지금 근거 선으로 이어진 카드와, 지난 실행에서 쓰지 못해 선이 없는 카드 중 남아 있는 것.
 * 쓰지 못한 카드도 카드 메모는 정리 입력이고 다음 실행에서는 쓸 수 있을 수 있어 빼지 않는다(#627 계약 8.2).
 */
export function regenerateSources(cardId: string, cards: Card[], links: Link[], run?: Pick<SummaryRun, "skippedCardIds"> | null): string[] {
  const linked = summarySources(cardId, cards, links);
  const skipped = (run?.skippedCardIds ?? []).filter((id) => !linked.includes(id) && cards.some((c) => c.id === id && c.kind !== "summary"));
  return [...linked, ...skipped];
}

/** 근거 범위: 고른 카드와 그중 비교 · 시각화 카드의 원본 표 카드(스냅샷 evidenceCards와 같은 범위). */
export function evidenceScope(sourceIds: string[], cards: Card[]): string[] {
  const byId = new Map(cards.map((c) => [c.id, c]));
  const out = new Set(sourceIds);
  for (const id of sourceIds) { const c = byId.get(id); if (c?.kind === "compare" || c?.kind === "chart") for (const s of c.sources) if (byId.has(s)) out.add(s); }
  return [...out];
}

/**
 * 만든 뒤 근거가 바뀐 카드 수. 0이면 그대로다.
 * 내용이 달라진 카드, 지워진 카드, 근거 선이 끊긴 카드, 새로 근거로 이어진 카드를 센다.
 * 스냅샷에는 고른 카드와 그중 비교 · 시각화 카드의 원본 표 카드가 함께 온다(#627 계약 8.2).
 * 원본 표는 정리 카드에 직접 이어지지 않으므로, 이어진 비교 카드의 원본이면 근거로 본다.
 *
 * @param sourceIds 지금 근거로 이어진 카드(summarySources)
 */
export function evidenceChanges(run: Pick<SummaryRun, "evidenceCards"> & { skippedCardIds?: string[] }, cards: Card[], sourceIds: string[]): number {
  const byId = new Map(cards.map((c) => [c.id, c]));
  const skipped = new Set(run.skippedCardIds ?? []);
  const now = new Set(evidenceScope(sourceIds, cards));
  let n = 0;
  for (const e of run.evidenceCards) {
    const c = byId.get(e.id);
    // 쓰지 못한 카드는 근거 선이 없으므로 선 여부는 보지 않고 내용(카드 메모는 정리 입력이다)만 견준다
    if (!c || (!skipped.has(e.id) && !now.has(e.id)) || JSON.stringify(evidenceOf(c)) !== JSON.stringify(e)) n++;
    now.delete(e.id);
  }
  return n + now.size;
}

/**
 * 근거 카드 사이에서 달라진 연결 수: 생기거나 없어진 연결, 선 메모가 바뀐 연결(#627 계약 8.2).
 * 정리 카드로 가는 근거 선은 대상이 아니다. 방향은 가리지 않는다. 스냅샷에 연결이 없으면(예전 결과) 0.
 */
export function evidenceLinkChanges(run: Pick<SummaryRun, "evidenceCards" | "evidenceLinks"> & { skippedCardIds?: string[] }, cards: Card[], links: Link[], sourceIds: string[]): number {
  if (!run.evidenceLinks) return 0;
  // 정리 카드는 근거가 아니므로(고르면 건너뛴다) 그 카드로 가는 선은 범위에 넣지 않는다
  const skipped = (run.skippedCardIds ?? []).filter((id) => cards.some((c) => c.id === id && c.kind !== "summary"));
  const key = (l: EvidenceLink) => `${[l.source, l.target].sort().join("|")}|${l.memo ?? ""}`;
  const was = new Set(run.evidenceCards.map((e) => e.id));
  const scope = new Set(evidenceScope([...sourceIds, ...skipped], cards));
  const before = new Set(run.evidenceLinks.filter((l) => was.has(l.source) && was.has(l.target)).map(key));
  const after = new Set(links.filter((l) => scope.has(l.source) && scope.has(l.target)).map(key));
  return [...before].filter((k) => !after.has(k)).length + [...after].filter((k) => !before.has(k)).length;
}

/**
 * 지금 근거 상태의 지문(근거 범위 카드의 내용과 그 사이 연결). '근거 바뀜' 알림을 닫은 뒤 근거가 다시 바뀌었는지 가리는 데 쓴다.
 * 좌표 이동처럼 내용이 아닌 변화로는 달라지지 않는다.
 */
export function evidenceState(cards: Card[], links: Link[], sourceIds: string[]): string {
  const scope = evidenceScope(sourceIds, cards);
  const byId = new Map(cards.map((c) => [c.id, c]));
  return JSON.stringify([
    scope.flatMap((id) => { const c = byId.get(id); return c ? [evidenceOf(c)] : []; }),
    links.filter((l) => scope.includes(l.source) && scope.includes(l.target)).map((l) => [l.source, l.target, l.memo ?? ""]),
  ]);
}

/** 글 조각(굵게 · 기울임 · 코드 표시 포함). */
export interface SummaryPart { text: string; style?: "bold" | "italic" | "code" }
/**
 * 글의 한 구간. cites가 있으면 근거가 달린 구간이다: 화면은 칩을 줄줄이 달지 않고,
 * 그 구간에 마우스를 올리면 옅은 보라로 칠하고 누르면 근거 카드로 이동한다.
 */
export interface SummarySegment { parts: SummaryPart[]; cites: SummaryCite[] }

/** 마크다운 강조(**굵게**, *기울임*, `코드`)를 기호 없이 표시로 바꾼다(문서 보고서와 같은 parseInline). */
const styled = (text: string): SummaryPart[] => parseInline(text).filter((t) => t.text).map((t) => (t.type === "text" ? { text: t.text } : { text: t.text, style: t.type }));

/**
 * 글을 근거가 달린 구간과 아닌 구간으로 나눈다. 근거 ID(`[…]`)는 글에서 지우고, 바로 앞 문장을 그 근거의 구간으로 삼는다.
 * 연달아 붙은 근거는 한 구간의 근거 여러 개가 된다. 근거 목록에 없는 대괄호는 글로 둔다.
 */
export function citedSegments(text: string, cites: SummaryCite[]): SummarySegment[] {
  const known = new Map(cites.map((c) => [c.cite, c]));
  const out: SummarySegment[] = [];
  const plain = (t: string) => { if (t) out.push({ parts: styled(t), cites: [] }); };
  let last = 0, group: SummaryCite[] = [], start = 0, end = 0;
  const flush = () => {
    if (!group.length) return;
    const before = text.slice(last, start);
    // 앞 문장들은 근거 없는 글로 두고, 근거 바로 앞 문장만 근거 구간으로 삼는다
    const m = /^([\s\S]*[.!?。]\s+)(\S[\s\S]*)$/.exec(before);
    const [head, tail] = m ? [m[1], m[2]] : [/^[\s.!?。]*/.exec(before)![0], before.replace(/^[\s.!?。]*/, "")];
    if (tail.trim()) { plain(head); out.push({ parts: styled(tail.replace(/\s+$/, "")), cites: group }); }
    else if (out.length && !before.trim()) out[out.length - 1].cites.push(...group);  // 글 없이 이어진 근거는 앞 구간에 붙인다
    else out.push({ parts: styled(before.trim() || "근거"), cites: group });
    last = end; group = [];
  };
  for (const m of text.matchAll(/\[[^[\]]+\]/g)) {
    const cite = known.get(m[0]);
    if (!cite) continue;
    if (group.length && text.slice(end, m.index).trim()) flush();  // 사이에 글이 있으면 다른 구간
    if (!group.length) start = m.index;
    group.push(cite); end = m.index + m[0].length;
  }
  flush();
  plain(text.slice(last));
  return out.length ? out : [{ parts: [], cites: [] }];
}

/** 주장 하나: 문장 전체가 근거 구간이다. 주장의 cites는 문장 밖에 따로 온다(#627 계약). */
export function claimSegment(claim: SummaryClaim, cites: SummaryCite[]): SummarySegment {
  const known = new Map(cites.map((c) => [c.cite, c]));
  return { parts: styled(claim.text), cites: claim.cites.flatMap((k) => { const c = known.get(k); return c ? [c] : []; }) };
}

export type SummaryBlock =
  | { type: "heading"; segs: SummarySegment[] }
  | { type: "paragraph"; segs: SummarySegment[] }
  | { type: "list"; ordered: boolean; items: { marker: string; segs: SummarySegment[] }[] };

/**
 * 정리 본문(Markdown)을 구조로 나눈다. IR · 공시 문서 보고서와 같은 파서(docReport.parseReportBlocks)를 써서
 * 머리(#) · 목록(-, 1.) · 문단을 가르고, 기호는 화면에 내지 않는다. 표 · 그림 설명 같은 다른 블록은 글이 있으면 문단으로 둔다.
 */
export function bodyBlocks(body: string, cites: SummaryCite[]): SummaryBlock[] {
  return parseReportBlocks(body).flatMap((b): SummaryBlock[] => {
    if (b.type === "heading") return [{ type: "heading", segs: citedSegments(b.text, cites) }];
    if (b.type === "list") return [{ type: "list", ordered: b.ordered, items: b.items.map((it) => ({ marker: it.marker, segs: citedSegments(it.text, cites) })) }];
    if (b.type === "paragraph" || b.type === "callout" || b.type === "footnote") return [{ type: "paragraph", segs: citedSegments(b.text, cites) }];
    if (b.type === "mdtable") return [b.headers, ...b.rows].map((r) => ({ type: "paragraph" as const, segs: citedSegments(r.join(" · "), cites) }));
    return [];
  });
}

/**
 * 근거 구간을 누를 때 갈 근거의 순번. 처음에는 첫 근거, 다시 누르면 다음 근거로 돌아가며 간다.
 * 캔버스에 카드가 없는 근거(지워진 카드, 카드 밖 근거)는 건너뛴다. 갈 근거가 없으면 -1.
 *
 * @param last 바로 전에 간 순번(없으면 -1)
 */
export function nextCite(cites: SummaryCite[], alive: (c: SummaryCite) => boolean, last = -1): number {
  for (let k = 1; k <= cites.length; k++) { const i = (last + k) % cites.length; if (alive(cites[i])) return i; }
  return -1;
}

/**
 * 차트를 놓을 자리: 이어진 주장 가운데 가장 앞선 주장 아래. 이어진 주장이 지금 목록에 없으면 주장 목록 뒤('주장'과 '정리' 사이)에 둔다.
 *
 * @return under: 주장 순번 → 그 아래 차트, rest: 주장 목록 뒤에 둘 차트
 */
export function chartsByClaim(charts: SummaryChart[] | undefined, claimCount: number): { under: Map<number, SummaryChart[]>; rest: SummaryChart[] } {
  const under = new Map<number, SummaryChart[]>(), rest: SummaryChart[] = [];
  for (const c of charts ?? []) {
    const at = c.claimIndexes.filter((i) => Number.isInteger(i) && i >= 0 && i < claimCount).sort((a, b) => a - b)[0];
    if (at === undefined) rest.push(c);
    else under.set(at, [...(under.get(at) ?? []), c]);
  }
  return { under, rest };
}

/** 정리 카드 text 상한(코드 포인트 수, backend canvas.md D32). */
export const SUMMARY_TEXT_MAX = 500;
/**
 * 에이전트가 쓰는 제목의 길이 상한(코드 포인트, #627과 맞춘 값). 에이전트는 늘 이 안으로 채워 보낸다.
 * 가짜 모드 · 예전 실행처럼 제목이 없어 첫 주장을 쓰는 경우에만 넘을 수 있고, 그때는 머리 글자를 줄여 다 보인다.
 */
export const SUMMARY_TITLE_MAX = 24;

/** 마크다운 강조 · 머리 기호를 지운 한 줄 글. */
const plain = (s: string) => parseInline(s.replace(/^\s*(#+|[-*]|\d+\.)\s+/, "")).map((t) => t.text).join("").replace(/\s+/g, " ").trim();

/**
 * 카드에 남기는 제목(#627 계약 8.1, stella와 같은 규칙): 에이전트가 쓴 제목. 없으면 첫 주장, 그것도 없으면 본문에서
 * 근거 ID와 마크다운 기호를 지운 첫 문장. canvas가 500자(코드 포인트)를 넘으면 자르므로(canvas.md D32) 화면도 같은 길이로 자른다.
 */
export function summaryText(run: Pick<SummaryRun, "claims" | "body"> & { title?: string }): string {
  return Array.from(firstLine(run)).slice(0, SUMMARY_TEXT_MAX).join("");
}

function firstLine(run: Pick<SummaryRun, "claims" | "body"> & { title?: string }): string {
  const head = plain(run.title ?? "") || plain(run.claims[0]?.text ?? "");
  if (head) return head;
  const line = run.body.replace(/[ \t]*\[[^[\]]+\]/g, "").split("\n").map(plain).find(Boolean) ?? "";
  return /^.*?[.!?。](?=\s|$)/.exec(line)?.[0] ?? line;
}

/** 머리 제목 글자 크기 단계: 상한 안이면 기본, 넘으면 줄이고, 아주 길면 한 번 더 줄인다(말줄임 없이 다 보이게). */
export function titleSize(text: string): "" | "long" | "xlong" {
  const n = Array.from(text).length;
  return n <= SUMMARY_TITLE_MAX ? "" : n <= SUMMARY_TITLE_MAX * 3 ? "long" : "xlong";
}

export interface Rect { x: number; y: number; width: number; height: number }

/** 정리 카드를 놓을 자리: 근거 카드 묶음의 오른쪽. 다른 카드와 겹치면 그 아래로 내린다. */
export function placeBeside(sources: Rect[], others: Rect[], size: { width: number; height: number }, gap = 80): { x: number; y: number } {
  if (!sources.length) return { x: 40, y: 40 };
  const x = Math.max(...sources.map((r) => r.x + r.width)) + gap;
  let y = Math.min(...sources.map((r) => r.y));
  const hits = (r: Rect) => x < r.x + r.width && r.x < x + size.width && y < r.y + r.height && r.y < y + size.height;
  for (let i = 0; i <= others.length; i++) {
    const hit = others.find(hits);
    if (!hit) break;
    y = hit.y + hit.height + 40;
  }
  return { x, y };
}
