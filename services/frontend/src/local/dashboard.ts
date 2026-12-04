// 자료 검색 대시보드 · 회사 재무 · 인사이트 패널 레지스트리 (v01-stella DART 대시보드를 패널 단위로 옮김). 값은 dart.ts (DART 공시, 억원)
// 패널 하나 = 자료 검색 화면의 카드 하나 = 캔버스 대시보드 카드 하나. 비율·합계·증감은 모두 여기서 코드로 계산한다 (LLM에 맡기지 않음)
// 실제 서비스: GET /api/v1/dashboard 가 같은 모양(패널 id · 제목 · 기준 · 차트 데이터)을 돌려준다
import { YEARS as YR, QP, PEERS, CONS, SEP, CAPEX, PEER, PEER_DEP, QTR, OPEX_2025, OP_BRIDGE, CASH_BRIDGE, ANNUAL_INSIGHTS, finVersion, findMetricValues, type Peer } from "./dart";
import { quarterIndex, withinQuarter } from "./period";

export type Fmt = (v: number) => string;
export interface Series { name: string; v: number[]; c: string; fade?: boolean; bold?: boolean }
export type Chart =
  | { type: "bars"; labels: string[]; series: Series[]; labelLast?: boolean; fmt?: Fmt; W?: number; bw?: number }
  | { type: "lines"; labels: string[]; series: Series[]; fmt?: Fmt; axfmt?: Fmt; min?: number; max?: number; ref?: number; refLabel?: string; W?: number; pr?: number }
  | { type: "stack"; labels: string[]; series: Series[]; norm?: boolean; W?: number }
  | { type: "waterfall"; steps: [string, number, boolean?][] }
  | { type: "scatter"; points: { n: string; x: number; y: number; r: number; c: string }[]; xr: [number, number]; yr: [number, number]; xl: string; yl: string }
  | { type: "hbars"; items: { n: string; v: number; c: string }[]; fmt: Fmt; max: number }
  | { type: "treemap"; items: [string, number][]; colors: string[] }
  | { type: "heat"; cols: string[]; rows: { n: string; v: number[]; pct?: boolean }[] }
  | { type: "table"; cols: string[]; rows: { n: string; v: (number | string)[]; b?: boolean }[]; hl?: string; metrics?: { tag: string; unit: string }[]; period?: string }
  | { type: "kpis"; items: { l: string; tag: string; v: string; d: string; s: number[]; raw: number; unit: string }[] };
export interface Panel { id: string; title: string; sub: string; span: number; unit: string; chart: () => Chart; cap?: () => string; evidenceTag?: string;
  insight?: boolean; src?: string }  // insight: 인사이트 패널 (AI 해석·근거 뉴스 미연결 안내). src: XBRL이 아닌 출처

// ---------- 계산 ----------
// 없는 값(NaN)은 "—" (api-spec 4.4 missing)
export const com = (v: number) => Number.isNaN(v) ? "—" : (v < 0 ? "−" : "") + Math.round(Math.abs(v)).toLocaleString("ko-KR");
export const pct = (a: number, b: number) => (a / b - 1) * 100;
export const sgn = (v: number, d = 1, u = "%") => Number.isNaN(v) ? "—" : (v >= 0 ? "+" : "−") + Math.abs(v).toFixed(d) + u;
const last = <T>(xs: readonly T[]) => xs[xs.length - 1];
const div = (a: number[], b: number[], k = 100) => a.map((x, i) => (x / b[i]) * k);
const capexSum = () => CONS.capex;  // SKT 연결(자회사 포함) 유형자산 취득
const ratio = () => capexSum().map((v, i) => v / CONS.ppeDep[i]);
const opm = () => div(CONS.op, CONS.rev);
const dr = () => div(CONS.L, CONS.E);
const fcf = () => CONS.cfo.map((v, i) => v + CONS.cfi[i]);
const otherOpex = () => CONS.opex.map((t, i) => t - CONS.fee[i] - CONS.dep[i] - CONS.pay[i]);
const cum = (a: number[]) => a.reduce<number[]>((o, v, i) => (o.push(v + (i ? o[i - 1] : 0)), o), []);
// 3사 (각 사 자회사 포함)
const p3 = (): Record<Peer, { rev: number[]; op: number[]; L: number[]; E: number[]; cx: number[]; c: string }> => ({
  SKT: { rev: CONS.rev, op: CONS.op, L: CONS.L, E: CONS.E, cx: capexSum(), c: "--s1" },
  KT: { ...PEER.KT, cx: CAPEX.kt, c: "--s2" }, "LGU+": { ...PEER["LGU+"], cx: CAPEX.lgu, c: "--s3" } });
const peerSeries = (f: (k: Peer, p: ReturnType<typeof p3>) => number[]) => {
  const m = p3();
  return PEERS.map((k) => ({ name: k, v: f(k, m), c: m[k].c, bold: k === "SKT" }));
};
const nan = (f: Fmt): Fmt => (v) => Number.isNaN(v) ? "—" : f(v);
const f1 = nan((v) => v.toFixed(1)), fp = nan((v) => v.toFixed(1) + "%"), f2 = nan((v) => v.toFixed(2));
const qPer = `(${QTR.lab[0]}–${last(QTR.lab)})`;

/** 연간 인사이트 제목을 실제 적재된 3사 값에서 계산한다. 값이 부족하면 strict=true일 때 null, 아니면 확인 가능한 중립 제목 반환. */
export function annualInsightTitle(id: "ins_op" | "ins_capex", strict = false): string | null {
  void finVersion.value;
  const metric = id === "ins_op" ? "op" : "capex";
  const periods = id === "ins_op" ? ["2024", "2025"] : ["2023", "2024", "2025"];
  const vals = findMetricValues([metric], PEERS, periods, "consolidated");
  const byKey = new Map<string, number>();
  for (const v of vals) {
    if (v.value != null && Number.isFinite(v.value)) byKey.set(`${v.company}|${v.period}`, v.value);
  }
  for (const co of PEERS) for (const p of periods) {
    if (!byKey.has(`${co}|${p}`)) {
      if (strict) return null;
      return id === "ins_op" ? "2025년 3사 영업이익" : "2023–2025년 3사 CapEx";
    }
  }
  if (id === "ins_op") {
    const down = PEERS.filter((c) => byKey.get(`${c}|2025`)! < byKey.get(`${c}|2024`)!);
    const up = PEERS.filter((c) => byKey.get(`${c}|2025`)! > byKey.get(`${c}|2024`)!);
    if (down.length === 1 && up.length === 2) return `3사 중 ${down[0]}만 2025년 영업이익이 줄었어요`;
    if (up.length === 1 && down.length === 2) return `3사 중 ${up[0]}만 2025년 영업이익이 늘었어요`;
    if (down.length === 3) return "3사 모두 2025년 영업이익이 줄었어요";
    if (up.length === 3) return "3사 모두 2025년 영업이익이 늘었어요";
    return "2025년 3사 영업이익";
  }
  const down2 = PEERS.filter((c) => byKey.get(`${c}|2024`)! < byKey.get(`${c}|2023`)! && byKey.get(`${c}|2025`)! < byKey.get(`${c}|2024`)!);
  const up25 = PEERS.filter((c) => byKey.get(`${c}|2025`)! > byKey.get(`${c}|2024`)!);
  if (down2.length && up25.length) return `${down2.join("·")}는 2년째 CapEx를 줄였고 ${up25.join("·")}는 2025년에 늘렸어요`;
  if (down2.length === 3) return "3사 모두 2년째 CapEx를 줄였어요";
  return "2023–2025년 3사 CapEx";
}

// ---------- 패널 ----------
const PANELS: Panel[] = [
  // 대시보드
  { id: "kpis", title: "주요 지표 (2025)", sub: "SKB 포함 · CapEx는 현금흐름표 유형자산 취득", span: 12, unit: "억원", chart: () => {
    const k = (l: string, s: number[], unit = "억원", p = false) => ({ l, tag: "SKB 포함", s, raw: last(s), unit,
      v: p ? fp(last(s)) : com(last(s)), d: "2025 · 전년 대비 " + (p ? sgn(last(s) - s[3], 1, "%p") : sgn(pct(last(s), s[3]))) });
    return { type: "kpis", items: [k("매출", CONS.rev), k("영업이익", CONS.op), k("영업이익률", opm(), "%", true), k("당기순이익", CONS.ni),
      k("부채비율", dr(), "%", true), { ...k("CapEx", capexSum()), tag: "현금흐름표" }] }; } },
  { id: "op_bridge", title: "영업이익 증감 요인 (2024–2025)", sub: "SKB 포함", span: 7, unit: "억원", chart: () => ({ type: "waterfall", steps: OP_BRIDGE }),
    cap: () => `영업이익 증감 ${com(CONS.op[4] - CONS.op[3])}억원` },
  { id: "peer_scatter", title: "영업이익률·부채비율 3사 비교 (2025)", sub: "각 사 자회사 포함", span: 5, unit: "%", cap: () => "원 크기: 매출",
    chart: () => { const m = p3(); return { type: "scatter", xr: [4, 10], yr: [110, 140], xl: "영업이익률", yl: "부채비율",
      points: PEERS.map((k) => ({ n: k, x: (last(m[k].op) / last(m[k].rev)) * 100, y: (last(m[k].L) / last(m[k].E)) * 100, r: last(m[k].rev), c: m[k].c })) }; } },
  { id: "cash_bridge", title: "현금 증감 내역 (2025)", sub: "SKB 포함", span: 7, unit: "억원", chart: () => ({ type: "waterfall", steps: CASH_BRIDGE }) },
  { id: "capex_ratio", title: "CapEx/감가상각비 비율 (2021–2025)", sub: "SKB 포함", span: 5, unit: "배", cap: () => "기준선 1.0: CapEx = 유형자산 감가상각비",
    chart: () => ({ type: "lines", labels: YR, series: [{ name: "CapEx/감가상각비", v: ratio(), c: "--s1", bold: true }], fmt: f2, min: 0.6, max: 1.2, ref: 1, refLabel: "1.0", W: 420, pr: 44 }) },
  { id: "yoy_heat", title: "주요 지표 전년 대비 증감 (2021–2025)", sub: "SKB 포함", span: 12, unit: "억원", cap: () => "셀 농도: 전년 대비 변화폭",
    chart: () => ({ type: "heat", cols: YR, rows: [{ n: "매출", v: CONS.rev }, { n: "영업이익", v: CONS.op }, { n: "영업이익률", v: opm(), pct: true }, { n: "당기순이익", v: CONS.ni },
      { n: "영업활동 현금흐름", v: CONS.cfo }, { n: "부채비율", v: dr(), pct: true }, { n: "자산총계", v: CONS.A }, { n: "현금및현금성자산", v: CONS.cash }] }) },

  // 회사 재무 › 손익 (연간 · 분기)
  ...(["y", "q"] as const).flatMap((p): Panel[] => {
    const q = p === "q", per = q ? qPer : "(2021–2025)", pre = q ? "plq_" : "pl_";
    const labs = () => q ? QTR.lab : YR, rev = () => q ? QTR.cons.rev : CONS.rev, op = () => q ? QTR.cons.op : CONS.op;
    return [
      { id: pre + "rev", title: "매출 " + per, sub: "SKB 포함", span: 4, unit: "억원", chart: () => ({ type: "bars", labels: labs(), series: [{ name: "매출", v: rev(), c: "--s1", fade: true }], labelLast: true, W: 420 }) },
      { id: pre + "op", title: "영업이익 " + per, sub: "SKB 포함", span: 4, unit: "억원", chart: () => ({ type: "bars", labels: labs(), series: [{ name: "영업이익", v: op(), c: "--s1", fade: true }], labelLast: true, W: 420 }) },
      { id: pre + "opm", title: "영업이익률 " + per, sub: "SKB 포함", span: 4, unit: "%", chart: () => ({ type: "lines", labels: labs(), series: [{ name: "", v: div(op(), rev()), c: "--s1", bold: true }], fmt: fp, axfmt: (a) => a + "%", W: 420, pr: 50 }) },
    ];
  }),
  { id: "plq_sep", title: "SKT 단독 분기 매출·영업이익 " + qPer, sub: "SKT 단독", span: 12, unit: "억원",
    chart: () => ({ type: "bars", labels: QTR.lab, series: [{ name: "매출", v: QTR.sep.rev, c: "--s1" }, { name: "영업이익", v: QTR.sep.op, c: "--s2" }], W: 900, bw: 22 }) },
  { id: "pl_opex_mix", title: "영업비용 구성비 (2021–2025)", sub: "SKB 포함", span: 7, unit: "억원",
    chart: () => ({ type: "stack", norm: true, labels: YR, W: 720, series: [{ name: "지급수수료", v: CONS.fee, c: "--s1" }, { name: "감가상각비", v: CONS.dep, c: "--s2" },
      { name: "종업원급여", v: CONS.pay, c: "--s3" }, { name: "그 밖의 비용", v: otherOpex(), c: "--s4" }] }) },
  { id: "pl_opex_tree", title: "영업비용 구성 (2025)", sub: "SKB 포함", span: 5, unit: "억원", chart: () => ({ type: "treemap", items: OPEX_2025, colors: ["--s1", "--s2", "--s3", "--s4"] }) },
  { id: "pl_table", title: "손익계산서 (2021–2025)", sub: "SKB 포함", span: 12, unit: "억원", chart: () => ({ type: "table", cols: YR, hl: "억원", rows: [
    { n: "매출", v: CONS.rev, b: true }, { n: "이동전화수익", v: CONS.mob }, { n: "영업비용", v: CONS.opex, b: true }, { n: "감가상각비", v: CONS.dep }, { n: "종업원급여", v: CONS.pay },
    { n: "지급수수료", v: CONS.fee }, { n: "영업이익", v: CONS.op, b: true }, { n: "금융수익", v: CONS.finI }, { n: "금융비용", v: CONS.finC }, { n: "법인세비용", v: CONS.tax },
    { n: "당기순이익", v: CONS.ni, b: true }] }) },

  // 회사 재무 › 재무상태
  { id: "bs_le", title: "부채·자본 (2021–2025)", sub: "SKB 포함", span: 8, unit: "억원",
    chart: () => ({ type: "stack", labels: YR, W: 720, series: [{ name: "부채", v: CONS.L, c: "--s2" }, { name: "자본", v: CONS.E, c: "--s1" }] }) },
  { id: "bs_dr", title: "부채비율 (2021–2025)", sub: "SKB 포함", span: 4, unit: "%",
    chart: () => ({ type: "lines", labels: YR, series: [{ name: "", v: dr(), c: "--s1", bold: true }], fmt: fp, axfmt: (a) => a + "%", W: 420, pr: 56 }) },
  { id: "bs_sep_dr", title: "SKT 단독 부채비율 (2021–2025)", sub: "SKT 단독", span: 4, unit: "%",
    chart: () => ({ type: "lines", labels: YR, series: [{ name: "", v: div(SEP.L, SEP.E), c: "--s1", bold: true }], fmt: fp, axfmt: (a) => a + "%", W: 420, pr: 56 }) },
  { id: "bs_cur", title: "유동자산·유동부채 (2021–2025)", sub: "SKB 포함", span: 6, unit: "억원",
    chart: () => ({ type: "bars", labels: YR, series: [{ name: "유동자산", v: CONS.curA, c: "--s1" }, { name: "유동부채", v: CONS.curL, c: "--s2" }], bw: 24 }) },
  { id: "bs_assets", title: "유형자산·무형자산·현금 (2021–2025)", sub: "SKB 포함", span: 6, unit: "억원",
    chart: () => ({ type: "lines", labels: YR, min: 0, series: [{ name: "유형", v: CONS.ppe, c: "--s1", bold: true }, { name: "무형", v: CONS.intg, c: "--s2" }, { name: "현금", v: CONS.cash, c: "--s3" }] }) },
  { id: "bs_table", title: "재무상태표 (2021–2025)", sub: "SKB 포함", span: 12, unit: "억원", chart: () => ({ type: "table", cols: YR, hl: "억원", rows: [
    { n: "자산총계", v: CONS.A, b: true }, { n: "유동자산", v: CONS.curA }, { n: "현금및현금성자산", v: CONS.cash }, { n: "비유동자산", v: CONS.A.map((a, i) => a - CONS.curA[i]) },
    { n: "유형자산", v: CONS.ppe }, { n: "무형자산", v: CONS.intg }, { n: "부채총계", v: CONS.L, b: true }, { n: "유동부채", v: CONS.curL },
    { n: "비유동부채", v: CONS.L.map((l, i) => l - CONS.curL[i]) }, { n: "자본총계", v: CONS.E, b: true }, { n: "부채비율", v: dr().map(fp) }] }) },

  // 회사 재무 › 현금흐름
  { id: "cf_act", title: "활동별 현금흐름 (2021–2025)", sub: "SKB 포함", span: 8, unit: "억원",
    chart: () => ({ type: "bars", labels: YR, W: 720, bw: 24, series: [{ name: "영업", v: CONS.cfo, c: "--s1" }, { name: "투자", v: CONS.cfi, c: "--s2" }, { name: "재무", v: CONS.cff, c: "--s3" }] }) },
  { id: "cf_fcf", title: "잉여현금흐름 (2021–2025)", sub: "SKB 포함", span: 4, unit: "억원", cap: () => "잉여현금흐름 = 영업활동 + 투자활동",
    chart: () => ({ type: "bars", labels: YR, W: 420, labelLast: true, series: [{ name: "잉여현금흐름", v: fcf(), c: "--s1", fade: true }] }) },
  { id: "cf_cash", title: "현금및현금성자산 (2021–2025)", sub: "SKB 포함", span: 6, unit: "억원",
    chart: () => ({ type: "lines", labels: YR, min: 0, pr: 60, series: [{ name: "", v: CONS.cash, c: "--s1", bold: true }] }) },
  { id: "cf_table", title: "현금흐름표 (2021–2025)", sub: "SKB 포함", span: 12, unit: "억원", chart: () => ({ type: "table", cols: YR, hl: "억원", rows: [
    { n: "영업활동 현금흐름", v: CONS.cfo, b: true }, { n: "투자활동 현금흐름", v: CONS.cfi }, { n: "재무활동 현금흐름", v: CONS.cff }, { n: "잉여현금흐름", v: fcf(), b: true }, { n: "기말 현금", v: CONS.cash }] }) },

  // 회사 재무 › 설비투자 (capex: 예전 대시보드 패널 id 유지)
  { id: "cx_stack", title: "CapEx (SKT 단독·자회사, 2021–2025)", sub: "SKB 포함", span: 6, unit: "억원",
    chart: () => ({ type: "stack", labels: YR, W: 560, series: [{ name: "SKT 단독", v: CAPEX.skt, c: "--s1" }, { name: "자회사 등", v: CAPEX.sub, c: "--s2" }] }) },
  { id: "capex", title: "CapEx·유형자산 감가상각비 (2021–2025)", sub: "SKB 포함", span: 6, unit: "억원",
    chart: () => ({ type: "bars", labels: YR, bw: 24, series: [{ name: "CapEx", v: capexSum(), c: "--s1" }, { name: "유형자산 감가상각비", v: CONS.ppeDep, c: "--s2" }] }) },
  { id: "cx_cum", title: "누적 CapEx 3사 비교 (2021–2025)", sub: "각 사 자회사 포함", span: 6, unit: "억원", evidenceTag: "capex_cumulative",
    chart: () => ({ type: "lines", labels: YR, series: peerSeries((k, m) => cum(m[k].cx)) }) },
  { id: "cx_dep3", title: "유형자산 감가상각비 3사 비교 (2021–2025)", sub: "각 사 자회사 포함", span: 6, unit: "억원",
    chart: () => ({ type: "lines", labels: YR, series: peerSeries((k) => PEER_DEP[k]) }) },
  { id: "cx_table", title: "CapEx (2021–2025)", sub: "", span: 12, unit: "억원", chart: () => ({ type: "table", cols: YR, hl: "억원", rows: [
    { n: "SKT 단독", v: CAPEX.skt }, { n: "자회사 등", v: CAPEX.sub }, { n: "SKT 연결", v: capexSum(), b: true }, { n: "KT", v: CAPEX.kt }, { n: "LGU+", v: CAPEX.lgu },
    { n: "유형자산 감가상각비 (SKB 포함)", v: CONS.ppeDep }, { n: "CapEx/감가상각비", v: ratio().map(f2), b: true }] }) },

  // 회사 재무 › 동종사 비교 (opi · peer: 예전 대시보드 패널 id 유지)
  { id: "opi", title: "3사 영업이익 추이 (2021–2025)", sub: "각 사 자회사 포함", span: 6, unit: "억원", chart: () => ({ type: "lines", labels: YR, series: peerSeries((k, m) => m[k].op) }) },
  { id: "peer_rev_idx", title: "매출 지수 3사 비교 (2021=100)", sub: "각 사 자회사 포함", span: 6, unit: "지수", evidenceTag: "rev_index",
    chart: () => ({ type: "lines", labels: YR, fmt: f1, ref: 100, refLabel: "100", axfmt: (a) => String(a), series: peerSeries((k, m) => m[k].rev.map((v) => (v / m[k].rev[0]) * 100)) }) },
  { id: "peer_opm", title: "영업이익률 3사 비교 (2025)", sub: "각 사 자회사 포함", span: 6, unit: "%",
    chart: () => { const m = p3(); return { type: "hbars", fmt: fp, max: 10, items: PEERS.map((k) => ({ n: k, v: (last(m[k].op) / last(m[k].rev)) * 100, c: m[k].c })).sort((a, b) => b.v - a.v) }; } },
  { id: "peer_dr", title: "부채비율 3사 비교 (2021–2025)", sub: "각 사 자회사 포함", span: 6, unit: "%",
    chart: () => ({ type: "lines", labels: YR, fmt: fp, axfmt: (a) => a + "%", series: peerSeries((k, m) => div(m[k].L, m[k].E)) }) },
  { id: "peer_capex", title: "CapEx 3사 비교 (2021–2025)", sub: "각 사 자회사 포함", span: 6, unit: "억원", chart: () => ({ type: "lines", labels: YR, series: peerSeries((k, m) => m[k].cx) }) },
  { id: "peer", title: "주요 지표 3사 비교 (2025)", sub: "각 사 자회사 포함", span: 12, unit: "", chart: () => { const m = p3(); return { type: "table", cols: ["매출", "영업이익", "영업이익률", "부채비율", "CapEx"], hl: "", period: "2025",
    metrics: [{ tag: "rev", unit: "억원" }, { tag: "opi", unit: "억원" }, { tag: "opm", unit: "%" }, { tag: "debt_ratio", unit: "%" }, { tag: "capex", unit: "억원" }],
    rows: PEERS.map((k) => { const p = m[k]; return { n: k, b: k === "SKT", v: [last(p.rev), last(p.op), (last(p.op) / last(p.rev)) * 100, (last(p.L) / last(p.E)) * 100, last(p.cx)] }; }) }; } },

  // 인사이트 (연간, 사실 표 + 미연결 안내 — 제목은 실제 적재된 3사 값으로 동적 계산)
  ...ANNUAL_INSIGHTS.map((x): Panel => ({
    id: x.id,
    get title() { return annualInsightTitle(x.id, false)!; },
    sub: x.ft, span: 6, unit: "억원", insight: true,
    chart: () => {
      const m = p3();
      const row = (n: string, a: number, b: number, u = "") => ({ n, b: n.startsWith("SKT"), v: [com(a) + u, com(b) + u, sgn(pct(b, a))] });
      if (x.id === "ins_op") return { type: "table", cols: ["2024", "2025", "증감"], hl: "", rows: PEERS.map((k) => row(k, m[k].op[3], m[k].op[4])) };
      return { type: "table", cols: ["2023", "2025", "증감"], hl: "", rows: PEERS.map((k) => row(k, m[k].cx[2], m[k].cx[4])) };
    },
  })),
];
export const panelOf = (id: string) => PANELS.find((p) => p.id === id);
// 자료 검색 화면 배치(#400): 위 탭 둘러보기(회사 재무 · 연간 인사이트 · 뉴스) | 공시(재무제표 · 보고서 · IR)와 패널 id
export const SOURCE_TABS = [["browse", "둘러보기"], ["docs", "공시"]] as const;
export type SourceTab = typeof SOURCE_TABS[number][0];

export const LAYOUT = {
  // 회사 재무 탭 맨 위(하위 탭과 상관없이): 주요 지표, 영업이익 증감 요인, 3사 영업이익률 · 부채비율, 현금 증감, CapEx/감가상각비, 주요 지표 전년 대비 증감 히트맵
  finTop: ["kpis", "op_bridge", "peer_scatter", "cash_bridge", "capex_ratio", "yoy_heat"],
  fin: {
    pl: { label: "손익", y: ["pl_rev", "pl_op", "pl_opm", "pl_opex_mix", "pl_opex_tree", "pl_table"], q: ["plq_rev", "plq_op", "plq_opm", "plq_sep"] },
    bs: { label: "재무상태", y: ["bs_le", "bs_dr", "bs_cur", "bs_assets", "bs_sep_dr", "bs_table"] },
    cf: { label: "현금흐름", y: ["cf_act", "cf_fcf", "cf_cash", "cf_table"] },
    capex: { label: "설비투자", y: ["cx_stack", "capex", "cx_cum", "cx_dep3", "cx_table"] },
    peer: { label: "동종사 비교", y: ["opi", "peer_rev_idx", "peer_opm", "peer_dr", "peer_capex", "peer"] },
  } as Record<string, { label: string; y: string[]; q?: string[] }>,
  insights: ANNUAL_INSIGHTS.map((x) => x.id) as string[],
};

// ---------- 패널 → 표 (컨텍스트 글 · 컨텍스트 층 · 근거 줄이 함께 씀) ----------
interface PanelRow { n: string; v: (number | string | null)[]; unit?: string }
export interface PanelTable { cols: string[]; rows: PanelRow[]; unit: string; metrics?: { tag: string; unit: string }[]; period?: string }
// 없는 값(NaN)은 null: 컨텍스트 · 근거에서 빠지고 표시는 "—"
const nn = (x: number) => Number.isNaN(x) ? null : +x.toFixed(2);
export function tableOf(p: Panel): PanelTable {
  const c = p.chart(), u = p.unit;
  switch (c.type) {
    case "bars": case "lines": case "stack": return { cols: c.labels, rows: c.series.map((s) => ({ n: s.name || p.title.replace(/ \(.*$/, ""), v: s.v.map(nn) })), unit: u };
    case "waterfall": return { cols: ["값"], rows: c.steps.map(([n, v]) => ({ n, v: [v] })), unit: u, period: "2025" };
    case "scatter": return { cols: [c.xl, c.yl, "매출"], rows: c.points.map((x) => ({ n: x.n, v: [+x.x.toFixed(1), +x.y.toFixed(1), x.r] })),
      unit: "", period: "2025", metrics: [{ tag: "opm", unit: "%" }, { tag: "debt_ratio", unit: "%" }, { tag: "rev", unit: "억원" }] };
    case "hbars": return { cols: ["2025"], rows: c.items.map((x) => ({ n: x.n, v: [+x.v.toFixed(1)] })), unit: u };
    case "treemap": return { cols: ["2025"], rows: c.items.map(([n, v]) => ({ n, v: [v] })), unit: u };
    case "heat": return { cols: c.cols, rows: c.rows.map((r) => ({ n: r.n, v: r.v.map(nn), unit: r.pct ? "%" : u })), unit: "" };
    case "table": return { cols: c.cols, rows: c.rows.map((r) => ({ ...r, v: r.v.map((x) => typeof x === "number" ? nn(x) : x === "—" ? null : x) })), unit: u, metrics: c.metrics, period: c.period };
    case "kpis": return { cols: ["2025", "전년 대비"], rows: c.items.map((k) => ({ n: k.l, v: [k.raw, k.d.replace(/^2025 · 전년 대비 /, "")], unit: k.unit })), unit: "" };
  }
}
/** 패널에서 값이 없는 칸 수 (카드 바닥 "값 {n}개 없음") */
export const missingOf = (p: Panel) => tableOf(p).rows.reduce((n, r) => n + r.v.filter((x) => x === null).length, 0);

// ---------- 대시보드 패널별 원본 공시 표 출처 (D31 · D32) ----------
interface MetricQuery { metrics: readonly string[]; companies: readonly string[]; periods: readonly string[]; basis?: "consolidated" | "separate" }
export interface PanelTableSource { tableId: string; conceptIds: string[]; periods: string[]; exprs: string[] }
export interface PanelEvidenceSources { tables: PanelTableSource[]; noTableCount: number }

const SKT = ["SKT"] as const;
const Y25 = ["2025"] as const;
const Y24_25 = ["2024", "2025"] as const;
const Y23_25 = ["2023", "2025"] as const;
const q = (metrics: readonly string[], companies: readonly string[] = SKT, periods: readonly string[] = YR, basis: "consolidated" | "separate" = "consolidated"): MetricQuery =>
  ({ metrics, companies, periods, basis });

const PANEL_QUERIES: Record<string, MetricQuery[]> = {
  kpis: [q(["rev", "op", "ni", "L", "E", "capex"])],
  op_bridge: [q(["rev", "op", "fee", "dep", "pay"], SKT, Y24_25)],
  peer_scatter: [q(["rev", "op", "L", "E"], PEERS, Y25)],
  cash_bridge: [q(["cash"], SKT, Y24_25), q(["cfo", "cfi", "cff"], SKT, Y25)],
  capex_ratio: [q(["capex", "ppeDep"])],
  yoy_heat: [q(["rev", "op", "ni", "cfo", "L", "E", "A", "cash"])],
  pl_rev: [q(["rev"])],
  pl_op: [q(["op"])],
  pl_opm: [q(["rev", "op"])],
  plq_rev: [q(["rev"], SKT, QP)],
  plq_op: [q(["op"], SKT, QP)],
  plq_opm: [q(["rev", "op"], SKT, QP)],
  plq_sep: [q(["rev", "op"], SKT, QP, "separate")],
  pl_opex_mix: [q(["rev", "op", "fee", "dep", "pay"])],
  pl_opex_tree: [q(["rev", "op", "fee", "dep", "pay"], SKT, Y25)],
  pl_table: [q(["rev", "op", "dep", "pay", "fee", "finI", "finC", "tax", "ni"])],
  bs_le: [q(["L", "E"])],
  bs_dr: [q(["L", "E"])],
  bs_sep_dr: [q(["L", "E"], SKT, YR, "separate")],
  bs_cur: [q(["curA", "curL"])],
  bs_assets: [q(["ppe", "intg", "cash"])],
  bs_table: [q(["A", "curA", "cash", "ppe", "intg", "L", "curL", "E"])],
  cf_act: [q(["cfo", "cfi", "cff"])],
  cf_fcf: [q(["cfo", "cfi"])],
  cf_cash: [q(["cash"])],
  cf_table: [q(["cfo", "cfi", "cff", "cash"])],
  cx_stack: [q(["capex"]), q(["capex"], SKT, YR, "separate")],
  capex: [q(["capex", "ppeDep"])],
  cx_cum: [q(["capex"], PEERS)],
  cx_dep3: [q(["ppeDep"], PEERS)],
  cx_table: [q(["capex", "ppeDep"]), q(["capex"], SKT, YR, "separate"), q(["capex"], ["KT", "LGU+"])],
  opi: [q(["op"], PEERS)],
  peer_rev_idx: [q(["rev"], PEERS)],
  peer_opm: [q(["rev", "op"], PEERS, Y25)],
  peer_dr: [q(["L", "E"], PEERS)],
  peer_capex: [q(["capex"], PEERS)],
  peer: [q(["rev", "op", "L", "E", "capex"], PEERS, Y25)],
  ins_op: [q(["op"], PEERS, Y24_25)],
  ins_capex: [q(["capex"], PEERS, Y23_25)],
};

/** 패널이 쓰는 지표 값에서 원본 공시 표 목록(tableId 기준 묶음)과 근거 표가 없는 값 수를 계산한다(D31·D32). */
export function panelEvidenceSources(id: string): PanelEvidenceSources {
  const queries = PANEL_QUERIES[id];
  if (!queries) return { tables: [], noTableCount: 0 };
  const byTable = new Map<string, { conceptIds: Set<string>; periods: Set<string>; exprs: Set<string> }>();
  const addTable = (tableId: string, conceptId: string, period: string, expr?: string) => {
    let e = byTable.get(tableId);
    if (!e) byTable.set(tableId, e = { conceptIds: new Set(), periods: new Set(), exprs: new Set() });
    if (conceptId) e.conceptIds.add(conceptId);
    if (period) e.periods.add(period);
    if (expr) e.exprs.add(expr);
  };
  let noTableCount = 0;
  const seen = new Set<string>();
  for (const mq of queries) {
    for (const v of findMetricValues(mq.metrics, mq.companies, mq.periods, mq.basis)) {
      const k = `${v.metric}|${v.company}|${v.basis}|${v.period}`;
      if (seen.has(k)) continue;
      seen.add(k);
      if (v.tableId) {
        addTable(v.tableId, v.conceptId, v.period);
      } else if (v.derived?.inputs?.length) {
        let linked = false;
        for (const inp of v.derived.inputs) {
          if (inp.tableId) { addTable(inp.tableId, inp.conceptId, inp.period, v.derived.expr); linked = true; }
        }
        if (!linked) noTableCount++;
      } else {
        noTableCount++;
      }
    }
  }
  return {
    tables: [...byTable.entries()].map(([tableId, x]) => ({
      tableId, conceptIds: [...x.conceptIds], periods: [...x.periods], exprs: [...x.exprs],
    })),
    noTableCount,
  };
}
/** 패널에서 값은 있지만 근거 표가 없는 칸 수 (D32, 카드 바닥 "근거 표 없는 값 {n}개") */
export const noTableCountOf = (id: string) => panelEvidenceSources(id).noTableCount;
/** 두 카드가 대시보드와 그 산출 근거 공시 표 쌍인지 판별하고 { table, dash }로 정규화한다. */
export function matchDashEvidencePair<
  T extends { kind: string; tableId?: string; panel?: string }
>(a: T | undefined, b: T | undefined): { table: T; dash: T } | null {
  if (!a || !b) return null;
  const pair = a.kind === "table" && b.kind === "dash" ? { table: a, dash: b }
    : a.kind === "dash" && b.kind === "table" ? { table: b, dash: a }
    : null;
  if (!pair?.table.tableId || !pair.dash.panel) return null;
  const ev = panelEvidenceSources(pair.dash.panel);
  return ev.tables.some((t) => t.tableId === pair.table.tableId) ? pair : null;
}
// 인용 ID = 패널#행@열. 카드 이동은 패널만 봄, 같은 행의 다른 열(값 · 증감)을 구분
export const dashCite = (id: string, row: string, col: number) => `dash:${id}#${encodeURIComponent(row)}@${col}`;
export function dashPeriod(t: PanelTable, i: number): string {
  const col = t.cols[i];
  if (col === "증감" || col === "전년 대비") return t.cols[i - 1];
  return quarterIndex(col) === undefined ? t.period ?? col : col;
}
export const dashColumnIndices = (t: PanelTable, cutoff?: number) =>
  t.cols.map((_, i) => i).filter((i) => withinQuarter(dashPeriod(t, i), cutoff));
export function dashText(t: PanelTable, cols = dashColumnIndices(t)) {
  const headings = cols.map((i) => t.metrics ? `${t.cols[i]}(${t.metrics[i].unit})` : t.cols[i]);
  return [`항목\t${headings.join("\t")}`, ...t.rows.map((r) => {
    const cells = cols.map((i) => r.v[i] === null ? "—" : typeof r.v[i] === "number" && r.unit ? `${r.v[i]}${r.unit}` : r.v[i]);
    return `${r.n}\t${cells.join("\t")}`;
  })].join("\n");
}
export function dashColumns(t: PanelTable, row: PanelRow, cols: number[]) {
  const available = cols.filter((i) => row.v[i] != null);
  if (t.metrics || !available.length) return available;
  const latest = available.map((i) => typeof row.v[i] === "number").lastIndexOf(true);
  return [available[latest < 0 ? available.length - 1 : latest]];
}
// 패널 → 근거 줄: 행마다 마지막 숫자 열(열마다 단위가 다르면 열마다 한 줄). 억원 → 십억원은 코드로 환산. 개념 태그는 행·열·패널 이름으로 붙임 (질문 생성 입력)
// 비율은 금액 태그와 따로 둠: 금액 주장의 직접 근거로 쓰이지 않게
const TAG: [RegExp, string][] = [[/CapEx\/감가상각/i, "capex_ratio"], [/영업이익률/, "opm"], [/부채비율/, "debt_ratio"], [/배당성향/, "payout"], [/CapEx/i, "capex"], [/감가상각/, "da"], [/배당/, "dividend"], [/순이익/, "ni"], [/영업이익/, "opi"], [/영업비용|비용 구성/, "opex"],
  [/수수료/, "comm"], [/종업원급여|인건비/, "labor"], [/부채/, "debt"], [/매출|수익/, "rev"]];
const tagOf = (s: string) => TAG.find(([re]) => re.test(s))?.[1];
const CO = (n: string) => (/^SKT/.test(n) ? "SKT" : /^KT/.test(n) ? "KT" : /^LG/.test(n) ? "LGU+" : null);
export function dashEvidence(id: string, cutoff?: number) {
  const p = panelOf(id); if (!p) return [];
  const t = tableOf(p);
  const cols = dashColumnIndices(t, cutoff);
  return t.rows.flatMap((r) => dashColumns(t, r, cols).flatMap((i) => {
    const col = t.cols[i], raw = r.v[i];
    const tag = t.metrics?.[i].tag ?? p.evidenceTag ?? tagOf(r.n) ?? tagOf(p.title);
    if (!tag || typeof raw !== "number") return [];
    const co = CO(r.n), unit = t.metrics?.[i].unit ?? r.unit ?? t.unit, bil = unit === "억원";
    const label = t.metrics ? `${r.n} ${col}` : co ? p.title.replace(/ \(.*$/, "") : r.n;
    return [{ tag, company: co ?? "SKT", label, value: bil ? +(raw / 10).toFixed(1) : raw, unit: bil ? "십억원" : unit,
      period: dashPeriod(t, i), cite: dashCite(id, r.n, i) }];
  }));
}
