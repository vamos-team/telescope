// AI 정리 카드(#628)의 순수 계산: 근거 스냅샷과 "근거 바뀜" 판정, 본문의 cite 나누기, 카드 놓을 자리.
// 결과 계약은 #627(docs/ai/agent-summary.md), 저장 · 이벤트는 #630을 따른다.
import type { Card, Link } from "../stores/canvas";

export interface SummaryClaim { text: string; cites: string[] }
/** 근거 ID 하나. cardId는 그 근거가 나온 캔버스 카드(근거 카드로 가는 링크의 대상). */
export interface SummaryCite { cite: string; cardId?: string | null; label?: string | null; source?: string | null; publishedDate?: string | null }
/** 실행할 때의 근거 카드 스냅샷. 위치 · 화면 상태를 뺀 종류별 내용과 카드 메모만 담는다. */
export interface EvidenceCard { id: string; kind: string; [k: string]: unknown }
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
  claims: SummaryClaim[];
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

/** 정리 카드의 근거 카드: 메모 없는 선으로 정리 카드에 이어진 카드(다른 정리 카드는 근거가 아니다). */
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
 * 다시 생성의 근거: 지금 근거 선으로 이어진 카드와, 지난 실행에서 쓰지 못해 선이 없는 카드 중 남아 있는 것.
 * 쓰지 못한 카드도 카드 메모는 정리 입력이고 다음 실행에서는 쓸 수 있을 수 있어 빼지 않는다(#627 계약 8.2).
 */
export function regenerateSources(cardId: string, cards: Card[], links: Link[], run?: Pick<SummaryRun, "skippedCardIds"> | null): string[] {
  const linked = summarySources(cardId, cards, links);
  const skipped = (run?.skippedCardIds ?? []).filter((id) => !linked.includes(id) && cards.some((c) => c.id === id && c.kind !== "summary"));
  return [...linked, ...skipped];
}

/** 근거로 이어진 선인지: 정리 카드와 다른 종류 카드를 잇는 메모 없는 선. 캔버스에서 산출 근거 선(점선)으로 그린다. */
export function isSummaryEvidenceLink(l: { source: string; target: string; memo?: string }, kindOf: (id: string) => string | undefined): boolean {
  if (l.memo) return false;
  const a = kindOf(l.source), b = kindOf(l.target);
  return !!a && !!b && (a === "summary") !== (b === "summary");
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

export type SummaryPart = { text: string } | { cite: SummaryCite };

/** 문장 속 `[근거 ID]`를 칩 자리로 나눈다. 근거 목록에 없는 대괄호는 글로 둔다. */
export function splitCites(text: string, cites: SummaryCite[]): SummaryPart[] {
  const known = new Map(cites.map((c) => [c.cite, c]));
  const out: SummaryPart[] = [];
  let last = 0;
  for (const m of text.matchAll(/\[[^[\]]+\]/g)) {
    const cite = known.get(m[0]);
    if (!cite) continue;
    const before = text.slice(last, m.index).replace(/\s+$/, "");
    if (before) out.push({ text: before });
    out.push({ cite });
    last = m.index + m[0].length;
  }
  const rest = text.slice(last);
  if (rest.trim() || !out.length) out.push({ text: rest });
  return out;
}

/** 주장 하나를 글 + 근거 칩으로. 주장의 cites는 문장 밖에 따로 온다(#627 계약). */
export function claimParts(claim: SummaryClaim, cites: SummaryCite[]): SummaryPart[] {
  const known = new Map(cites.map((c) => [c.cite, c]));
  return [{ text: claim.text }, ...claim.cites.flatMap((k) => { const c = known.get(k); return c ? [{ cite: c }] : []; })];
}

/** 본문을 문단으로 나눈다(빈 줄 기준). Markdown은 풀지 않고 글로 보인다. */
export const paragraphs = (body: string): string[] => body.split(/\n\s*\n/).map((p) => p.trim()).filter(Boolean);

/**
 * 카드에 남기는 한 줄(#627 계약 8.1, stella와 같은 규칙): 첫 주장. 주장이 없으면 본문에서 근거 ID와
 * 마크다운 머리 기호(#, -, 1.)를 지운 첫 문장. canvas가 500자(코드 포인트)를 넘으면 자르므로(canvas.md D32)
 * 화면도 같은 길이로 잘라 내 화면과 저장된 카드의 글이 어긋나지 않게 한다.
 */
export function summaryText(run: Pick<SummaryRun, "claims" | "body">): string {
  return Array.from(firstLine(run)).slice(0, SUMMARY_TEXT_MAX).join("");
}

/** 정리 카드 text 상한(코드 포인트 수, backend canvas.md D32). */
export const SUMMARY_TEXT_MAX = 500;

function firstLine(run: Pick<SummaryRun, "claims" | "body">): string {
  const claim = run.claims[0]?.text.trim();
  if (claim) return claim;
  const line = run.body.replace(/[ \t]*\[[^[\]]+\]/g, "").split("\n").map((l) => l.replace(/^\s*(#+|[-*]|\d+\.)\s+/, "").replace(/\s+/g, " ").trim()).find(Boolean) ?? "";
  return /^.*?[.!?。](?=\s|$)/.exec(line)?.[0] ?? line;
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
