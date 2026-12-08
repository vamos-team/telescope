// AI 정리 로컬(데모) 고정 예시(#628). 결과 계약(#627)과 같은 모양으로 돌려준다.
// 고른 카드의 내용을 읽지 않는다. 문장은 고정이고 근거 링크만 고른 카드로 채운다.
import { evidenceOf, evidenceScope, type SummaryChart, type SummaryCite, type SummaryRun } from "../components/summaryCard";
import { isSpecKind, type ChartSpec, type ChartSpecSeries } from "./chartSpec";
import { panelOf, parseV2PanelId, type Series } from "./dashboard";
import type { Card, Link } from "../stores/canvas";

const KEY = "telescope-summaries";
/** 예시 문장: 숫자를 지어내지 않도록 고른 카드 이름만 넣는다. */
const CLAIMS = [
  (t: string) => `${t}에서 이번 기준 시점의 핵심 수치를 확인했다`,
  (t: string) => `${t}의 내용은 앞 주장과 같은 방향을 가리킨다`,
  (t: string) => `${t}은(는) 변동의 배경을 설명하는 자료다`,
];

const SOURCE: Record<string, string> = { table: "공시", doc: "문서", dash: "대시보드", compare: "비교", chart: "비교", memo: "메모" };

const PERCENT_KINDS = new Set(["margin_lines", "growth_rev_op", "stab_ratios"]);

/**
 * 로컬 예시의 차트: 고른 대시보드 카드의 패널을 억원 단위 ChartSpec으로 옮긴다(값은 로컬 재무 데이터로 코드가 계산한 것).
 * 서버 규칙(#627 ⑤)처럼 고른 카드 범위 안의 차트만 넣는다. 대시보드 카드를 고르지 않았거나 막대 · 선 차트가 아니면 넣지 않는다.
 */
export function localChartSpec(panelId: string, asOfDate: string | null): ChartSpec | null {
  const parsed = parseV2PanelId(panelId);
  if (!parsed || !isSpecKind(parsed.kind) || parsed.kind === "kpis") return null;
  const { company, period, basis } = parsed.params;
  const panel = panelOf(`v2:${parsed.kind}:${company}:${period}:${basis}:eok`);
  const chart = panel?.chart();
  if (!panel || !chart || (chart.type !== "bars" && chart.type !== "lines" && chart.type !== "combo")) return null;
  const pct = PERCENT_KINDS.has(parsed.kind);
  const series = (s: Series, mark: "bar" | "line", percent: boolean, axis: "left" | "right"): ChartSpecSeries => ({
    name: s.name, company, format: percent ? "percent" : "amount", mark, axis, highlight: !!s.bold,
    points: s.v.map((v) => ({ value: Number.isFinite(v) ? v : null, cites: [], publishedDate: null, citesComplete: false })),
  });
  const all = chart.type === "combo"
    ? [...chart.bars.map((s) => series(s, "bar", false, "left")), ...chart.lines.map((s) => series(s, "line", !s.left, s.left ? "left" : "right"))]
    : chart.series.map((s) => series(s, chart.type === "bars" ? "bar" : "line", pct, "left"));
  if (!all.some((s) => s.points.some((x) => x.value !== null))) return null;
  return {
    specVersion: 1, kind: parsed.kind, chartType: chart.type, title: panel.title.replace(/\s*\([^()]*\)$/, ""), subtitle: panel.sub, companies: [company], basis, period,
    unit: "eok", unitLabel: "억원", asOfDate: /^\d{4}-\d{2}-\d{2}$/.test(asOfDate ?? "") ? asOfDate : null, labels: chart.labels, series: all,
    referenceLines: [], missingCount: all.reduce((n, s) => n + s.points.filter((x) => x.value === null).length, 0),
  };
}

function readAll(): Record<string, SummaryRun> {
  try { return JSON.parse(localStorage.getItem(KEY) ?? "{}") as Record<string, SummaryRun>; } catch { return {}; }
}
function writeAll(all: Record<string, SummaryRun>) {
  try { localStorage.setItem(KEY, JSON.stringify(all)); } catch { /* 저장 못 해도 이번 화면에서는 보인다 */ }
}

function sleep(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) { reject(new DOMException("Aborted", "AbortError")); return; }
    const id = setTimeout(() => { signal?.removeEventListener("abort", onAbort); resolve(); }, ms);
    const onAbort = () => { clearTimeout(id); reject(new DOMException("Aborted", "AbortError")); };
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

/**
 * 고정 예시 결과를 만든다(기다림 없음). 근거 ID는 고른 카드마다 하나씩 붙인다.
 *
 * @param allCards 캔버스의 모든 카드(비교 카드의 원본 표를 스냅샷에 싣는 데 쓴다)
 * @param links 캔버스의 모든 연결(근거 카드 사이의 연결을 스냅샷에 싣는 데 쓴다)
 */
export function buildLocalSummary(cards: Card[], instruction: string, asOfDate: string | null, titleOf: (id: string) => string, id: string, allCards: Card[] = cards, links: Link[] = []): SummaryRun {
  const evidence = cards.filter((c) => c.kind !== "summary");
  const cites: SummaryCite[] = evidence.map((c, i) => ({ cite: `[local:${i + 1}]`, cardId: c.id, label: titleOf(c.id), source: SOURCE[c.kind] ?? "근거", publishedDate: asOfDate }));
  const scope = evidenceScope(evidence.map((c) => c.id), allCards);
  // 차트는 고른 대시보드 카드에서만 하나 만들고, 그 카드를 인용한 주장 아래에 둔다
  const charts: SummaryChart[] = [];
  for (const [i, c] of evidence.entries()) {
    const spec = c.kind === "dash" ? localChartSpec(c.panel, asOfDate) : null;
    if (spec) { charts.push({ key: "ch1", claimIndexes: i < CLAIMS.length ? [i] : [], spec }); break; }
  }
  const claims = cites.slice(0, CLAIMS.length).map((c, i) => ({ text: CLAIMS[i](c.label ?? "고른 카드"), cites: [c.cite] }));
  return {
    id, instruction: instruction.trim(), asOfDate, selectedCardIds: evidence.map((c) => c.id), 
    // 서버와 같은 범위: 고른 카드와 그중 비교 · 시각화 카드의 원본 표
    evidenceCards: scope.flatMap((id) => { const c = allCards.find((k) => k.id === id); return c ? [evidenceOf(c)] : []; }),
    // 서버와 같은 범위: 양 끝이 모두 근거 카드인 연결과 선 메모
    evidenceLinks: links.filter((l) => scope.includes(l.source) && scope.includes(l.target)).map((l) => ({ source: l.source, target: l.target, memo: l.memo })),
    title: `근거 카드 ${evidence.length}장 정리 예시`,
    claims,
    charts,
    body: [
      `고른 근거 카드 **${evidence.length}장**을 지시("${instruction.trim()}")에 맞춰 정리한 예시다.`,
      "### 근거별 내용",
      ...cites.map((c) => `- ${c.label ?? "고른 카드"}의 내용을 옮기는 자리다 ${c.cite}.`),
    ].join("\n\n").replace(/\n\n- /g, "\n- ").replace("\n- ", "\n\n- "),
    gaps: ["로컬 데모의 고정 예시 결과다. 고른 카드의 실제 내용을 읽어 쓴 글이 아니다."],
    cites, warnings: [], skippedCardIds: cards.filter((c) => c.kind === "summary").map((c) => c.id),
  };
}

/** 잠깐 기다린 뒤 고정 예시 결과를 돌려주고, 다시 열어도 보이게 브라우저에 남긴다. */
export async function runLocalSummary(cards: Card[], instruction: string, asOfDate: string | null, titleOf: (id: string) => string, signal?: AbortSignal, allCards: Card[] = cards, links: Link[] = []): Promise<SummaryRun> {
  await sleep(1200, signal);
  const run = buildLocalSummary(cards, instruction, asOfDate, titleOf, `local-${crypto.randomUUID()}`, allCards, links);
  writeAll({ ...readAll(), [run.id]: run });
  return run;
}

export const loadLocalSummary = (id: string): SummaryRun | null => readAll()[id] ?? null;
