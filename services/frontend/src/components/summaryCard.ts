// AI 요약 카드(#628, #658)의 순수 계산: 근거 스냅샷과 "근거 바뀜" 판정, 본문의 cite 나누기, 카드 놓을 자리.
// 애널리스트 의견 카드(#658)도 근거 선 · 근거 바뀜 · 본문 근거 구간을 같은 함수로 쓴다.
// 결과 계약은 #627 · #660(docs/ai/agent-summary.md), 저장 · 이벤트는 #630 · #657을 따른다.
import type { ChartSpec } from "../local/chartSpec";
import type { Card, Link } from "../stores/canvas";
import { parseInline, parseReportBlocks } from "./docReport";

/** 근거 ID 하나. cardId는 그 근거가 나온 캔버스 카드(근거 카드로 가는 링크의 대상). */
/** solo: 회사를 몰라 이름만으로는 다른 근거와 구별되지 않는 근거(#743). 출처 태그를 다른 근거와 합치지 않는다 */
export interface SummaryCite { cite: string; cardId?: string | null; label?: string | null; source?: string | null; publishedDate?: string | null; solo?: boolean }
/** 실행할 때의 근거 카드 스냅샷. 위치 · 화면 상태를 뺀 종류별 내용과 카드 메모만 담는다. */
export interface EvidenceCard { id: string; kind: string; [k: string]: unknown }
/** 요약 카드 안의 차트 하나. 본문 뒤에 순서대로 그린다(#660에서 주장 연결 claimIndexes가 없어짐) */
export interface SummaryChart { key: string; spec: ChartSpec }
/** AI 해석 한 항목(#713, 결과 v3 `summary.insights[]`). text에는 문장 끝 근거 ID가 그대로 있다 */
/** paragraph: 해석이 붙을 본문 문단 번호(0부터, #775). 없으면 근거 겹침으로 자리를 정한다 */
export interface SummaryInsight { key: string; text: string; cites: string[]; paragraph?: number }
export interface EvidenceLink { source: string; target: string; memo?: string | null }
/** 요약 실행 결과 하나(GET /api/v1/summaries/{id}를 화면 모양으로 맞춘 것). 고치지 않고 실행마다 쌓인다. */
export interface SummaryRun {
  id: string;
  asOfDate: string | null;
  selectedCardIds: string[];
  evidenceCards: EvidenceCard[];
  /** 실행할 때 근거 카드 사이의 연결과 선 메모(선 메모도 요약 입력이다). 없으면 견주지 않는다 */
  evidenceLinks?: EvidenceLink[];
  /** 에이전트가 쓴 짧은 제목(#627). 있으면 카드 머리 제목으로 쓴다 */
  title?: string;
  /** 주장이 있던 예전 형식(#660 이전 schemaVersion 1) 결과. 주장 구역은 그리지 않고 다시 생성을 권한다 */
  legacy?: boolean;
  /** 차트(0~2개, #627 계약 7.3). 값은 build_chart가 계산한 ChartSpec 그대로이고 화면은 고치지 않는다. 없으면 그리지 않는다 */
  charts?: SummaryChart[];
  body: string;
  /** AI 해석(0~3개). 칸이 없으면(v2 이전 결과) 구역을 그리지 않고, 빈 배열이면 "해석 없음"을 알린다 */
  insights?: SummaryInsight[];
  gaps: string[];
  cites: SummaryCite[];
  warnings: string[];
  /** 근거로 쓰지 못하고 건너뛴 카드. 근거 선을 긋지 않고 근거 바뀜 판정에서도 뺀다 */
  skippedCardIds: string[];
}

/** 한 번에 근거로 고를 수 있는 카드 수(#627 계약). */
export const SUMMARY_CARDS_MAX = 50;

/** AI가 쓴 카드 종류(요약 · 애널리스트 의견). 다른 AI 카드의 근거가 되지 않고, 근거 선은 메모 · 다시 잇기를 막는다. */
export const AI_CARD_KINDS: ReadonlySet<string> = new Set(["summary", "analyst_view"]);
export const isAiCardKind = (kind: string | undefined): boolean => !!kind && AI_CARD_KINDS.has(kind);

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
    case "analyst_view": return { ...base, analystViewRunId: String(c.analystViewRunId), ...memo };
  }
}

/** AI 카드(요약 · 애널리스트 의견)의 근거 카드: 메모 없는 선으로 그 카드에 이어진 카드(다른 AI 카드는 근거가 아니다). 선 모양은 사용자 근거 선과 같은 실선이다. */
export function summarySources(cardId: string, cards: Card[], links: Link[]): string[] {
  const byId = new Map(cards.map((c) => [c.id, c]));
  const out: string[] = [];
  for (const l of links) {
    if (l.memo || (l.source !== cardId && l.target !== cardId)) continue;
    const other = byId.get(l.source === cardId ? l.target : l.source);
    if (other && !isAiCardKind(other.kind) && !out.includes(other.id)) out.push(other.id);
  }
  return out;
}

/**
 * AI 카드(요약 · 애널리스트 의견)의 근거 선인지: AI 카드와 AI 카드가 아닌 카드를 잇는 메모 없는 선.
 * 모양은 사용자 근거 선과 같은 실선이지만, 근거는 실행 결과가 정한 것이라 끝점을 끌어 다시 잇기와 메모 달기는 막는다(연결 해제는 된다).
 */
export function isSummaryEvidenceLink(l: { source: string; target: string; memo?: string }, kindOf: (id: string) => string | undefined): boolean {
  if (l.memo) return false;
  const a = kindOf(l.source), b = kindOf(l.target);
  return !!a && !!b && isAiCardKind(a) !== isAiCardKind(b);
}

/**
 * 다시 생성의 근거: 지금 근거 선으로 이어진 카드와, 지난 실행에서 쓰지 못해 선이 없는 카드 중 남아 있는 것.
 * 쓰지 못한 카드도 카드 메모는 요약 입력이고 다음 실행에서는 쓸 수 있을 수 있어 빼지 않는다(#627 계약 8.2).
 */
export function regenerateSources(cardId: string, cards: Card[], links: Link[], run?: Pick<SummaryRun, "skippedCardIds"> | null): string[] {
  const linked = summarySources(cardId, cards, links);
  const skipped = (run?.skippedCardIds ?? []).filter((id) => !linked.includes(id) && cards.some((c) => c.id === id && !isAiCardKind(c.kind)));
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
 * 원본 표는 AI 카드에 직접 이어지지 않으므로, 이어진 비교 카드의 원본이면 근거로 본다.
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
    // 쓰지 못한 카드는 근거 선이 없으므로 선 여부는 보지 않고 내용(카드 메모는 요약 입력이다)만 견준다
    if (!c || (!skipped.has(e.id) && !now.has(e.id)) || JSON.stringify(evidenceOf(c)) !== JSON.stringify(e)) n++;
    now.delete(e.id);
  }
  return n + now.size;
}

/**
 * 근거 카드 사이에서 달라진 연결 수: 생기거나 없어진 연결, 선 메모가 바뀐 연결(#627 계약 8.2).
 * AI 카드로 가는 근거 선은 대상이 아니다. 방향은 가리지 않는다. 스냅샷에 연결이 없으면(예전 결과) 0.
 */
export function evidenceLinkChanges(run: Pick<SummaryRun, "evidenceCards" | "evidenceLinks"> & { skippedCardIds?: string[] }, cards: Card[], links: Link[], sourceIds: string[]): number {
  if (!run.evidenceLinks) return 0;
  // AI 카드는 근거가 아니므로(고르면 건너뛴다) 그 카드로 가는 선은 범위에 넣지 않는다
  const skipped = (run.skippedCardIds ?? []).filter((id) => cards.some((c) => c.id === id && !isAiCardKind(c.kind)));
  // 연결은 양 끝 카드로 식별하고, 생김 · 없어짐 · 메모 바뀜을 연결마다 한 번씩 센다
  const byEnds = (ls: EvidenceLink[]) => new Map(ls.map((l) => [[l.source, l.target].sort().join("|"), l.memo ?? ""]));
  const was = new Set(run.evidenceCards.map((e) => e.id));
  const scope = new Set(evidenceScope([...sourceIds, ...skipped], cards));
  const before = byEnds(run.evidenceLinks.filter((l) => was.has(l.source) && was.has(l.target)));
  const after = byEnds(links.filter((l) => scope.has(l.source) && scope.has(l.target)));
  return [...new Set([...before.keys(), ...after.keys()])].filter((k) => before.get(k) !== after.get(k)).length;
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

export type SummaryBlock =
  | { type: "heading"; segs: SummarySegment[] }
  | { type: "paragraph"; segs: SummarySegment[] }
  | { type: "list"; ordered: boolean; items: { marker: string; segs: SummarySegment[] }[] };

/**
 * 요약 본문(Markdown)을 구조로 나눈다. IR · 공시 문서 보고서와 같은 파서(docReport.parseReportBlocks)를 써서
 * 머리(#) · 목록(-, 1.) · 문단을 가르고, 기호는 화면에 내지 않는다. 표 · 그림 설명 같은 다른 블록은 글이 있으면 문단으로 둔다.
 */
export function bodyBlocks(body: string, cites: SummaryCite[]): SummaryBlock[] {
  return parseReportBlocks(body).flatMap((b): SummaryBlock[] => {
    if (b.type === "heading") return [{ type: "heading", segs: citedSegments(b.text, cites) }];
    if (b.type === "list") return [{ type: "list", ordered: b.ordered, items: b.items.map((it) => ({ marker: it.marker, segs: citedSegments(it.text, cites) })) }];
    if (b.type === "paragraph" || b.type === "callout" || b.type === "footnote") return [{ type: "paragraph", segs: citedSegments(b.text, cites) }];
    if (b.type === "vision") return [b.title, b.subtitle, b.lead, ...b.chips, ...b.lines].filter(Boolean).map((t) => ({ type: "paragraph" as const, segs: citedSegments(t, cites) }));
    if (b.type === "mdtable") return [b.headers, ...b.rows].map((r) => ({ type: "paragraph" as const, segs: citedSegments(r.join(" · "), cites) }));
    return [];
  });
}

/**
 * 근거를 출처 태그 하나씩으로 묶는다: 짧은 이름(shortCiteName, "KT 공시")이 같으면 다른 카드의 근거여도 한 출처 태그다.
 * 같은 근거 ID는 한 번만 센다. 누를 때마다 다음 근거로 가므로, 카드를 번갈아 놓아 두 번째 누름에 바로 다른 카드로 간다.
 */
export function citeGroups(cites: SummaryCite[]): SummaryCite[][] {
  const groups = new Map<string, SummaryCite[]>();
  for (const c of new Map(cites.map((c) => [c.cite, c])).values()) {
    const key = c.solo ? `\0${c.cite}` : shortCiteName(c);  // 회사를 모르는 근거는 따로 둔다
    groups.set(key, [...(groups.get(key) ?? []), c]);
  }
  return [...groups.values()].map((g) => {
    const seen = new Map<string, number>();  // 카드마다 몇 번째 근거인지
    return g.map((c) => { const n = seen.get(c.cardId || c.cite) ?? 0; seen.set(c.cardId || c.cite, n + 1); return { c, n }; })
      .sort((a, b) => a.n - b.n).map((x) => x.c);
  });
}

/** 본문 글머리표 끝의 짧은 출처 태그 이름: "SKT 공시", "KT IR". 전체 근거 이름은 툴팁에 있다. */
export function shortCiteName(c: SummaryCite): string {
  return [COMPANY_RE.exec(c.label ?? "")?.[1], c.source].filter(Boolean).join(" ") || c.label || "근거";
}

/** 출처 태그 툴팁 · 접근 이름에 쓰는 전체 근거 이름: "공시 · KT 감가상각비 590.7십억원". */
export const citeFullName = (c: SummaryCite): string => [c.source, c.label].filter(Boolean).join(" · ") || "근거 카드";

/**
 * Markdown 내보내기의 출처 태그(#743): 화면과 같은 묶음(citeGroups) · 이름(shortCiteName)의 참조식 링크 `[KT 공시][근거3]`.
 * 정의는 refs에 쌓고 파일 끝에 붙인다. 렌더링하면 정의는 보이지 않고, 툴팁(제목)에 전체 근거 이름과 근거 ID(추적용)를 남긴다.
 *
 * @param href 링크 대상(캔버스 주소). 파일 밖에서 카드 하나를 가리키는 주소는 아직 없다
 */
export function citeMdLinks(cites: SummaryCite[], refs: string[], href: string): string {
  return citeGroups(cites).map((g) => {
    const title = g.map((c) => `${citeFullName(c)} ${c.cite.startsWith("[") ? c.cite : `[${c.cite}]`}`).join("; ").replace(/"/g, "'");
    refs.push(`[근거${refs.length + 1}]: <${href}> "${title}"`);
    return `[${shortCiteName(g[0])}][근거${refs.length}]`;
  }).join(" ");
}

/**
 * AI 해석 한 항목을 글과 근거 칩으로 나눈다. 글에서는 근거 ID를 지우고, 칩은 근거가 나온 카드마다 하나다
 * (짧은 이름이 같은 근거는 칩 하나에 모아, 누를 때마다 다음 근거로 간다, citeGroups). 근거 목록에 없는 ID는 칩을 만들지 않는다.
 */
export function insightView(insight: SummaryInsight, cites: SummaryCite[]): { parts: SummaryPart[]; chips: SummaryCite[][] } {
  const known = new Map(cites.map((c) => [c.cite, c]));
  const chips = citeGroups(insight.cites.flatMap((id) => known.get(id) ?? []));
  const text = insight.text.replace(/\s*\[[^[\]]+\]/g, (m) => (known.has(m.trim()) || insight.cites.includes(m.trim()) ? "" : m));
  return { parts: styled(text.trim()), chips };
}

/** 요약 카드 본문의 문단 하나: 작은 머리(회사 이름 · 회사 간 비교 · 문서)와 사실 한 줄씩의 글머리표 */
export interface SummaryParagraph { heading: string | null; lines: SummarySegment[][] }

/**
 * 한 줄에 문장이 여럿인 예전 본문을 문장마다 나눈다. 근거 ID 바로 뒤의 문장 부호("… [a].")나 문장 부호 뒤에 이어진
 * 근거들("…다. [a] [b]") 다음에서만 끊어, 근거 없는 마침표("1. ", "Corp. ")에서는 나누지 않는다.
 */
export const splitFacts = (line: string): string[] => line.split(/(?<=\][.!?。]|[.!?。](?:\s*\[[^[\]]+\])+)\s+(?!\[)/).map((s) => s.trim()).filter(Boolean);

const COMPANY_RE = /^(SKT|SKB|KT|LGU\+|LG U\+|LG유플러스)(?![A-Za-z])/;

/**
 * 문단 머리를 그 문단의 근거로 정한다. 근거가 모두 문서 · 뉴스면 "문서", 아니면 근거 이름 앞의 회사가
 * 두 곳 이상이면 "회사 간 비교", 한 곳이면 그 회사. 알 수 없으면 머리 없음.
 */
export function paragraphHeading(cites: SummaryCite[]): string | null {
  if (!cites.length) return null;
  const isDoc = (c: SummaryCite) => /^\[(doc|news):/.test(c.cite);
  if (cites.every(isDoc)) return "문서";
  const names = new Set(cites.filter((c) => !isDoc(c)).flatMap((c) => {
    const name = COMPANY_RE.exec(c.label ?? "")?.[1];
    return name ? [name === "LG U+" || name === "LG유플러스" ? "LGU+" : name] : [];
  }));
  return names.size > 1 ? "회사 간 비교" : [...names][0] ?? null;
}

// 단위가 붙은 숫자(연도 · 날짜는 단위가 없어 빠진다)와 그 앞의 부호 · 세모
const AMOUNT_RE = /(?<![\d.,])([+\-−]|[▲▼]\s?)?((?:\d[\d,]*(?:\.\d+)?조\s?)?\d[\d,]*(?:\.\d+)?(?:십억원|억원|만원|조원|원|%p|%|배)|\d[\d,]*(?:\.\d+)?조)/g;

/**
 * 글머리표 한 줄의 모양(#713): 숫자와 증감을 굵게 하고, 증감 부호는 ▲(늘었음) · ▼(줄었음)로 바꾼다(색은 쓰지 않는다).
 * "-"는 같은 구절(마지막 쉼표 뒤)에 "대비" · "증감"이 있을 때나, 증감 숫자에 쉼표로 바로 이어질 때만 ▼다.
 * 그 밖의 음수는 손실 같은 값 자체라 그대로 둔다.
 * 회사 머리 아래 줄이 그 회사 이름으로 시작하면 이름은 뺀다(예전 본문).
 */
export function factParts(parts: SummaryPart[], heading: string | null): SummaryPart[] {
  const company = heading && COMPANY_RE.exec(heading)?.[0] === heading ? heading : null;
  let seen = "", wasChange = false;  // 바로 앞 숫자가 증감이었는지
  return parts.flatMap((p, i): SummaryPart[] => {
    let text = p.text;
    if (!i && company && text.startsWith(company)) text = text.slice(company.length).match(/^(?:의|은|는)?\s+([\s\S]*)$/)?.[1] ?? text;
    const before = seen;
    seen += text;
    if (p.style) return [{ ...p, text }];
    const out: SummaryPart[] = [];
    let last = 0;
    for (const m of text.matchAll(AMOUNT_RE)) {
      const [all, sign = "", amount] = m;
      const clause = (before + text.slice(0, m.index)).split(/[,;]\s|\.\s/).pop()!;
      const change = /대비|증감/.test(clause) || (!clause.trim() && wasChange);  // "대비 -8억원, -4.7%"의 뒤 숫자
      wasChange = change || sign === "+";
      // 세모와 숫자가 줄바꿈으로 떨어지지 않게 안 끊기는 공백(\u00a0)으로 잇는다
      const mark = sign === "+" ? "▲\u00a0" : /^[-−]$/.test(sign) && change ? "▼\u00a0" : sign.replace(" ", "\u00a0");
      if (m.index > last) out.push({ text: text.slice(last, m.index) });
      out.push({ text: mark + amount, style: "bold" });
      last = m.index + all.length;
    }
    if (last < text.length) out.push({ text: text.slice(last) });
    return out;
  });
}

/**
 * 요약 본문을 문단(빈 줄)과 사실 줄(줄바꿈, #775)로 나눈다. 예전 본문의 긴 줄은 문장마다 나눈다.
 * 예전 결과에 있는 글머리표는 지우고, `#` 줄은 그 문단의 머리로 쓴다.
 */
export function summaryParagraphs(body: string, cites: SummaryCite[]): SummaryParagraph[] {
  return body.replace(/\r\n?/g, "\n").split(/\n\s*\n/).flatMap((chunk): SummaryParagraph[] => {
    let title: string | null = null;
    const lines = chunk.split("\n").map((l) => l.trim()).filter(Boolean).flatMap((l) => {
      const h = /^#+\s+(.*)$/.exec(l);
      if (h) { title = plain(h[1]); return []; }
      return splitFacts(l.replace(/^([-*•]|\d+\.)\s+/, "")).map((s) => citedSegments(s, cites));
    });
    if (!lines.length && !title) return [];
    return [{ heading: title ?? paragraphHeading(lines.flat().flatMap((s) => s.cites)), lines }];
  });
}

/**
 * AI 해석을 본문 문단 아래에 나눠 놓는다(#713). 해석에 범위 안의 `paragraph`가 있으면 그 문단이다.
 * 없으면 해석의 근거 ID가 가장 많이 겹치는 문단에 붙이고, 겹친 수가 같으면 뒤 문단(회사별 문단 뒤에 오는
 * 비교 · 문서 문단)에 붙인다. 겹치는 문단이 없으면 rest. 한 문단에 여럿이면 결과 순서대로 쌓는다.
 */
export function placeInsights(paragraphs: SummaryParagraph[], insights: SummaryInsight[]): { under: SummaryInsight[][]; rest: SummaryInsight[] } {
  const citesOf = paragraphs.map((p) => new Set(p.lines.flat().flatMap((s) => s.cites.map((c) => c.cite))));
  const under: SummaryInsight[][] = paragraphs.map(() => []);
  const rest: SummaryInsight[] = [];
  for (const x of insights) {
    if (x.paragraph != null && under[x.paragraph]) { under[x.paragraph].push(x); continue; }
    const ids = [...new Set(x.cites)];
    let best = -1, most = 0;
    citesOf.forEach((set, i) => { const n = ids.filter((id) => set.has(id)).length; if (n && n >= most) { best = i; most = n; } });
    (best < 0 ? rest : under[best]).push(x);
  }
  return { under, rest };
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

/** AI 카드 text 상한(코드 포인트 수, backend canvas.md D32 · D33). */
export const SUMMARY_TEXT_MAX = 500;
/**
 * 에이전트가 쓰는 제목의 길이 상한(코드 포인트, #627과 맞춘 값). 에이전트는 늘 이 안으로 채워 보낸다.
 * 가짜 모드처럼 제목이 없어 본문 첫 문장을 쓰는 경우에만 넘을 수 있고, 그때는 머리 글자를 줄여 다 보인다.
 */
export const SUMMARY_TITLE_MAX = 24;

/** 마크다운 강조 · 머리 기호를 지운 한 줄 글. */
const plain = (s: string) => parseInline(s.replace(/^\s*(#+|[-*]|\d+\.)\s+/, "")).map((t) => t.text).join("").replace(/\s+/g, " ").trim();

/**
 * 카드에 남기는 제목(#627 계약 8.1, stella와 같은 규칙): 에이전트가 쓴 제목. 없으면 본문에서
 * 근거 ID와 마크다운 기호를 지운 첫 문장. canvas가 500자(코드 포인트)를 넘으면 자르므로(canvas.md D32) 화면도 같은 길이로 자른다.
 */
export function summaryText(run: Pick<SummaryRun, "body"> & { title?: string }): string {
  return Array.from(firstLine(run)).slice(0, SUMMARY_TEXT_MAX).join("");
}

function firstLine(run: Pick<SummaryRun, "body"> & { title?: string }): string {
  const head = plain(run.title ?? "");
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

/** AI 카드를 놓을 자리: 근거 카드 묶음의 오른쪽. 다른 카드와 겹치면 그 아래로 내린다. */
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
