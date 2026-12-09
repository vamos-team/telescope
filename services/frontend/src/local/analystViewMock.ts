// 애널리스트 의견 로컬(데모) 고정 예시(#658). 결과 계약(#657 api-spec 7.10)과 같은 모양으로 돌려준다.
// 디자인 기준 이미지의 차트를 보이도록 예시 확률 · 예시 주가 흐름을 넣는다. 모두 예시이고 제목 · 경고에 밝힌다(서버 가짜 모드는 중립 · 유지 균등, 주가 없음).
// 근거 링크만 고른 IR · 뉴스 카드로 채운다.
import { isIrOrNewsCard, type AnalystViewRun } from "../components/analystView";
import { evidenceOf, evidenceScope, isAiCardKind } from "../components/summaryCard";
import { api } from "../api";
import type { Card, Link } from "../stores/canvas";
import { readRuns, sleep, writeRuns } from "./summaryMock";

const KEY = "telescope-analyst-views";
// 예시 확률(매수 · 유지 쪽). 실제 모델 결과가 아니다
const OPINION = { label: "BUY" as const, probs: { BUY: 0.62, HOLD: 0.31, SELL: 0.07 } };
const DIRECTION = { label: "KEEP" as const, probs: { UP: 0.3, KEEP: 0.58, DOWN: 0.12 } };
const BASE: Record<string, number> = { SKT: 52000, KT: 41000, "LGU+": 10500 };

/** 기준 시점("YYYY-MM-DD" 또는 "YYYY년 N분기")의 날짜. 못 읽으면 null */
function asOfDay(asOf: string | null): string | null {
  if (!asOf) return null;
  if (/^\d{4}-\d{2}-\d{2}$/.test(asOf)) return asOf;
  const m = /(\d{4})년\s*(\d)분기/.exec(asOf);
  if (!m) return null;
  const end = new Date(Date.UTC(Number(m[1]), Number(m[2]) * 3, 0));
  return end.toISOString().slice(0, 10);
}

/** 예시 주가 흐름: 기준 시점까지 13개월 월말 종가(회사별 고정 모양). 실제 주가가 아니다 */
export function examplePriceHistory(company: string, asOf: string | null): { date: string; close: number }[] {
  const day = asOfDay(asOf);
  if (!day) return [];
  const [y, m] = day.split("-").map(Number), base = BASE[company] ?? 30000;
  return Array.from({ length: 13 }, (_, i) => {
    const d = new Date(Date.UTC(y, m - 12 + i, 0));
    const wave = Math.sin(i / 2) * 0.05 + (i > 9 ? -0.04 : 0.02);
    return { date: d.toISOString().slice(0, 10), close: Math.round((base * (1 + wave)) / 50) * 50 };
  });
}
const lastPrice = (h: { date: string; close: number }[]) => (h.length ? { value: h[h.length - 1].close, unit: "원", date: h[h.length - 1].date } : null);

/**
 * 고정 예시 결과를 만든다(기다림 없음). 메모 카드와 AI 카드는 쓰지 못한 카드로 둔다.
 *
 * @param allCards 캔버스의 모든 카드(비교 카드의 원본 표를 스냅샷에 싣는 데 쓴다)
 * @param links 캔버스의 모든 연결(근거 카드 사이의 연결을 스냅샷에 싣는 데 쓴다)
 */
export function buildLocalAnalystView(cards: Card[], company: string, asOfDate: string | null, titleOf: (id: string) => string, id: string, allCards: Card[] = cards, links: Link[] = []): AnalystViewRun {
  const skipped = cards.filter((c) => c.kind === "memo" || isAiCardKind(c.kind));
  const used = cards.filter((c) => !skipped.includes(c));
  const evidence = used.filter((c) => isIrOrNewsCard(c, (d) => api.docs.get(d)));
  const cites = evidence.map((c, i) => ({ cite: `[local:${i + 1}]`, cardId: c.id, label: titleOf(c.id), source: "문서", publishedDate: asOfDate }));
  const scope = evidenceScope(used.map((c) => c.id), allCards);
  const history = examplePriceHistory(company, asOfDate);
  return {
    id, asOfDate, company, selectedCardIds: cards.map((c) => c.id),
    evidenceCards: scope.flatMap((k) => { const c = allCards.find((x) => x.id === k); return c ? [evidenceOf(c)] : []; }),
    evidenceLinks: links.filter((l) => scope.includes(l.source) && scope.includes(l.target)).map((l) => ({ source: l.source, target: l.target, memo: l.memo })),
    title: `${company} 애널리스트 Agent 예시`,
    opinion: OPINION, targetDirection: DIRECTION,
    priceHistory: history, currentPrice: lastPrice(history),
    agenda: ["감가상각비", "B2B"],
    body: [
      ...cites.map((c) => `${c.label}의 내용을 옮기는 자리입니다 ${c.cite}.`),
      "로컬 데모의 고정 예시 결과입니다. 고른 카드의 실제 내용을 읽어 쓴 글이 아닙니다.",
    ].join(" "),
    cites,
    evidenceCardIds: evidence.map((c) => c.id),
    missingInputs: ["직전 리포트", "잠정실적"],
    warnings: ["로컬 데모의 예시 결과입니다(확률 · 주가 흐름 모두 예시)."],
    skippedCardIds: skipped.map((c) => c.id),
  };
}

/** 잠깐 기다린 뒤 고정 예시 결과를 돌려주고, 다시 열어도 보이게 브라우저에 남긴다. */
export async function runLocalAnalystView(cards: Card[], company: string, asOfDate: string | null, titleOf: (id: string) => string, signal?: AbortSignal, allCards: Card[] = cards, links: Link[] = []): Promise<AnalystViewRun> {
  await sleep(1200, signal);
  const run = buildLocalAnalystView(cards, company, asOfDate, titleOf, `local-${crypto.randomUUID()}`, allCards, links);
  writeRuns(KEY, { ...readRuns<AnalystViewRun>(KEY), [run.id]: run });
  return run;
}

/** 연간 인사이트 결과의 실행 번호(로컬 예시). 회사 · 연도로 정해져 다시 만들어도 같다 */
export const annualRunId = (company: string, year: number) => `annual-${company}-${year}`;

/**
 * 둘러보기 연간 인사이트(#658) 고정 예시: 회사 · 연도별 애널리스트 Agent 결과와 근거 테이블(대시보드 패널).
 * 확률 · 주가 흐름은 예시다(캔버스 예시와 같음). 근거 cite는 패널을 가리킨다.
 */
export function annualAnalystView(company: string, year: number): AnalystViewRun {
  // backend 7.11과 같은 모양: 근거 표 셀 { tableId, rows, cols }와 표 셀 cite. 로컬 예시 표는 회사의 연결 손익계산서(영업수익 · 영업비용 행)
  const tableId = `${company === "LGU+" ? "LGU" : company}_2026Q1:1:1`;
  const tables = [{ tableId, rows: [0, 1], cols: [0, 1] }];
  const cites = [
    { cite: `[${tableId}#r0c1]`, cardId: null, label: `${company} 영업수익`, source: "공시", publishedDate: `${year}-12-31` },
    { cite: `[${tableId}#r1c1]`, cardId: null, label: `${company} 영업비용`, source: "공시", publishedDate: `${year}-12-31` },
  ];
  const history = examplePriceHistory(company, `${year}-12-31`);
  return {
    id: annualRunId(company, year), asOfDate: `${year}-12-31`, company, selectedCardIds: [], evidenceCards: [], annual: true, evidenceTables: tables,
    title: `${company} ${year} 연간 애널리스트 Agent 예시`,
    opinion: OPINION, targetDirection: DIRECTION,
    priceHistory: history, currentPrice: lastPrice(history),
    agenda: ["감가상각비", "CapEx"],
    body: `${cites.map((c) => `${c.label} 흐름을 옮기는 자리입니다 ${c.cite}.`).join(" ")} 로컬 데모의 고정 예시 결과입니다.`,
    cites, evidenceCardIds: [], missingInputs: ["직전 리포트"], warnings: ["로컬 데모의 예시 결과입니다(확률 · 주가 흐름 모두 예시)."], skippedCardIds: [],
  };
}

export const loadLocalAnalystView = (id: string): AnalystViewRun | null => {
  const m = /^annual-(.+)-(\d{4})$/.exec(id);
  return m ? annualAnalystView(m[1], Number(m[2])) : readRuns<AnalystViewRun>(KEY)[id] ?? null;
};
