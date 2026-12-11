// 자료 검색 대시보드 · 회사 재무 · 인사이트 패널 레지스트리 (v01-stella DART 대시보드를 패널 단위로 옮김). 값은 dart.ts (DART 공시, 억원)
// 패널 하나 = 자료 검색 화면의 카드 하나 = 캔버스 대시보드 카드 하나. 비율·합계·증감은 모두 여기서 코드로 계산한다 (LLM에 맡기지 않음)
// 실제 서비스: GET /api/v1/dashboard 가 같은 모양(패널 id · 제목 · 기준 · 차트 데이터)을 돌려준다
import {
  YEARS as YR, QP, PEERS, CONS, SEP, CAPEX, PEER, PEER_DEP, QTR, QTR_LABELS, OPEX_2025, OP_BRIDGE, CASH_BRIDGE, ANNUAL_INSIGHTS,
  finVersion, findMetricValues, seriesWon, scaleWon, formatAmount, formatAxisAmount, unitLabelOf,
  type Peer, type FinBasis, type FinPeriod, type DisplayUnit,
} from "./dart";
import { quarterIndex, withinQuarter } from "./period";
import { isUnlisted, leadingCompany, listedNames } from "../companies";
import { ensureChartSpec, retryChartSpec, isSpecKind, specOf, useServerSpecs, type ChartSpec, type SpecKind } from "./chartSpec";

export type Fmt = (v: number) => string;
// tag: 근거 개념 태그. 없으면 계열 이름 · 패널 제목에서 찾고, null이면 근거에서 뺀다(예: 활동별 현금흐름의 영업 · 투자 · 재무)
// left: combo에서 왼쪽(금액) 축을 쓰는 선 (활동별 현금흐름의 FCF)
export interface Series { name: string; v: number[]; c: string; fade?: boolean; bold?: boolean; tag?: string | null; left?: boolean }
export type Chart =
  | { type: "bars"; labels: string[]; series: Series[]; labelLast?: boolean; fmt?: Fmt; axfmt?: Fmt; W?: number; bw?: number }
  | { type: "lines"; labels: string[]; series: Series[]; fmt?: Fmt; axfmt?: Fmt; min?: number; max?: number; ref?: number; refLabel?: string; W?: number; pr?: number }
  | { type: "stack"; labels: string[]; series: Series[]; norm?: boolean; fmt?: Fmt; axfmt?: Fmt; W?: number }
  | { type: "combo"; labels: string[]; bars: Series[]; lines: Series[]; leftFmt?: Fmt; rightFmt?: Fmt; leftAxFmt?: Fmt; rightAxFmt?: Fmt; leftUnit?: string; rightUnit?: string; ref?: number; refLabel?: string; refLeft?: boolean; W?: number; bw?: number }
  | { type: "donut"; items: [string, number][]; colors: string[]; centerLabel?: string; centerValue?: string; fmt?: Fmt; period?: string; W?: number }
  | { type: "waterfall"; steps: [string, number, boolean?][]; fmt?: Fmt; axfmt?: Fmt }
  | { type: "scatter"; points: { n: string; x: number; y: number; r: number; c: string; bold?: boolean }[]; xr: [number, number]; yr: [number, number]; xl: string; yl: string; rFmt?: Fmt; rUnit?: string }
  | { type: "hbars"; items: { n: string; v: number; c: string; bold?: boolean }[]; fmt: Fmt; max: number; label?: string }  // label: 기간(표 열 이름)
  | { type: "treemap"; items: [string, number][]; colors: string[] }
  | { type: "heat"; cols: string[]; rows: { n: string; v: number[]; pct?: boolean; base?: number[] }[]; fmt?: Fmt }  // base: 증감률 계산용 환산 전 값
  | { type: "table"; cols: string[]; rows: { n: string; v: (number | string)[]; b?: boolean; unit?: string }[]; hl?: string; metrics?: { tag: string; unit: string }[]; period?: string; fmt?: Fmt }
  | { type: "kpis"; items: { l: string; tag: string; v: string; d: string; s: number[]; raw: number; unit: string }[]; labels?: string[] };  // labels: s의 기간(표 열 = labels + 전년 대비)
export interface Panel { id: string; title: string; sub: string; span: number; unit: string; chart: () => Chart; cap?: () => string; evidenceTag?: string;
  insight?: boolean; src?: string; company?: string;  // insight: 인사이트 패널 (AI 해석·근거 뉴스 미연결 안내). src: XBRL이 아닌 출처
  state?: () => "loading" | "error" | undefined }  // 서버 스펙을 받는 중·실패

// ---------- 계산 ----------
// 없는 값(NaN)은 "—" (api-spec 4.4 missing)
const LGU_CHART_COLOR = "--company-lgu";

export const com = (v: number) => Number.isNaN(v) ? "—" : (v < 0 ? "−" : "") + Math.round(Math.abs(v)).toLocaleString("ko-KR");
export const pct = (a: number, b: number) => (a / b - 1) * 100;
export const sgn = (v: number, d = 1, u = "%") => Number.isNaN(v) ? "—" : (v >= 0 ? "+" : "−") + Math.abs(v).toFixed(d) + u;
const last = <T>(xs: readonly T[]) => xs[xs.length - 1];
const div = (a: number[], b: number[], k = 100) => a.map((x, i) => (x / b[i]) * k);
const capexSum = () => CONS.capex;  // SKT 연결(자회사 포함) 유형자산 취득
const ratio = () => capexSum().map((v, i) => v / CONS.ppeDep[i]);
const opm = () => div(CONS.op, CONS.rev);
const dr = () => div(CONS.L, CONS.E);
const fcf = () => calcFcf(CONS.cfo, capexSum());
const otherOpex = () => CONS.opex.map((t, i) => t - CONS.fee[i] - CONS.dep[i] - CONS.pay[i]);
export const calcYoy = (values: readonly number[], lag = 1): number[] =>
  values.map((v, i) => (i < lag || !Number.isFinite(v) || !Number.isFinite(values[i - lag]) || values[i - lag] <= 0
    ? NaN
    : ((v / values[i - lag]) - 1) * 100));
export const calcCurrentRatio = (curA: readonly number[], curL: readonly number[]): number[] =>
  curA.map((a, i) => (Number.isFinite(a) && Number.isFinite(curL[i]) && curL[i] > 0 ? (a / curL[i]) * 100 : NaN));
// FCF = 영업활동 현금흐름 − CapEx(유형자산 취득, 양수). retrieval viz와 같은 산식(#406 결정)
export const calcFcf = (cfo: readonly number[], capex: readonly number[]): number[] =>
  cfo.map((v, i) => (Number.isFinite(v) && Number.isFinite(capex[i]) ? v - capex[i] : NaN));
export const calcMargin = (num: readonly number[], rev: readonly number[]): number[] =>
  num.map((v, i) => (Number.isFinite(v) && Number.isFinite(rev[i]) && rev[i] > 0 ? (v / rev[i]) * 100 : NaN));
const subArr = (a: readonly number[], b: readonly number[]) => a.map((x, i) => (Number.isFinite(x) && Number.isFinite(b[i]) ? x - b[i] : NaN));
const cum = (a: number[]) => a.reduce<number[]>((o, v, i) => (o.push(v + (i ? o[i - 1] : 0)), o), []);
// 3사 (각 사 자회사 포함)
const p3 = (): Record<Peer, { rev: number[]; op: number[]; L: number[]; E: number[]; cx: number[]; c: string }> => ({
  SKT: { rev: CONS.rev, op: CONS.op, L: CONS.L, E: CONS.E, cx: capexSum(), c: "--s1" },
  KT: { ...PEER.KT, cx: CAPEX.kt, c: "--s2" }, "LGU+": { ...PEER["LGU+"], cx: CAPEX.lgu, c: LGU_CHART_COLOR } });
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
  { id: "cf_fcf", title: "잉여현금흐름 (2021–2025)", sub: "SKB 포함", span: 4, unit: "억원", cap: () => "잉여현금흐름 = 영업활동 현금흐름 − CapEx",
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
export const SOURCE_TABS = [["browse", "둘러보기"], ["docs", "공시·뉴스"]] as const;
export type SourceTab = typeof SOURCE_TABS[number][0];

export interface BrowseParams { company: string; period: FinPeriod; basis: FinBasis; unit: DisplayUnit }
export type V2Kind =
  | "kpis" | "yoy_heat"
  | "perf_combo" | "op_bridge" | "pl_table"
  | "margin_lines" | "opex_donut" | "opex_mix"
  | "growth_rev_op" | "growth_ni_cfo"
  | "stab_ratios" | "bs_le" | "bs_assets" | "bs_table"
  | "cf_act" | "cash_bridge" | "capex_combo" | "cf_table"
  | "peer_scatter" | "peer_rev_idx" | "peer_opm" | "peer_op_lines" | "peer_table"
  | "ins_op" | "ins_capex";

const V2_KINDS = new Set<V2Kind>([
  "kpis", "yoy_heat", "perf_combo", "op_bridge", "pl_table",
  "margin_lines", "opex_donut", "opex_mix", "growth_rev_op", "growth_ni_cfo",
  "stab_ratios", "bs_le", "bs_assets", "bs_table",
  "cf_act", "cash_bridge", "capex_combo", "cf_table",
  "peer_scatter", "peer_rev_idx", "peer_opm", "peer_op_lines", "peer_table",
  "ins_op", "ins_capex",
]);

export interface BrowseSectionMeta {
  id: string;
  label: string;
  title: string;
  kinds?: readonly V2Kind[];
  tableKind?: V2Kind;
  annualOnly?: boolean;
}

export const BROWSE_SECTIONS: readonly BrowseSectionMeta[] = [
  { id: "overview", label: "요약", title: "요약", kinds: ["kpis", "yoy_heat"], annualOnly: true },
  { id: "perf", label: "실적", title: "실적", kinds: ["perf_combo", "op_bridge"], tableKind: "pl_table" },
  { id: "profit", label: "수익성", title: "수익성", kinds: ["margin_lines", "opex_donut", "opex_mix"] },
  { id: "growth", label: "성장성", title: "성장성", kinds: ["growth_rev_op", "growth_ni_cfo"] },
  { id: "stability", label: "안정성", title: "안정성", kinds: ["stab_ratios", "bs_le", "bs_assets"], tableKind: "bs_table", annualOnly: true },
  { id: "cash", label: "현금·투자", title: "현금흐름 · 설비투자", kinds: ["cf_act", "cash_bridge", "capex_combo"], tableKind: "cf_table", annualOnly: true },
  { id: "peer", label: "동종사", title: "동종사 비교", kinds: ["peer_scatter", "peer_rev_idx", "peer_opm", "peer_op_lines", "peer_table"], annualOnly: true },
  { id: "insights", label: "인사이트", title: "연간 인사이트", annualOnly: true },
];

export const v2PanelId = (kind: V2Kind, p: BrowseParams): string =>
  `v2:${kind}:${p.company}:${p.period}:${p.basis}:${p.unit}`;

export function parseV2PanelId(id: string): { kind: V2Kind; params: BrowseParams } | null {
  if (!id.startsWith("v2:")) return null;
  const parts = id.split(":");
  if (parts.length !== 6) return null;
  const [, kind, company, period, basis, unit] = parts;
  if (!V2_KINDS.has(kind as V2Kind)) return null;
  // 비상장만 막는다. 목록에 없는 회사는 꺼졌거나 아직 목록을 받기 전이라, 저장된 카드가 계속 열리게 둔다(#903)
  if (!company || isUnlisted(company)) return null;
  if (period !== "y" && period !== "q") return null;
  if (basis !== "consolidated" && basis !== "separate") return null;
  if (unit !== "eok" && unit !== "bil" && unit !== "tril") return null;
  return {
    kind: kind as V2Kind,
    params: { company, period, basis, unit },
  };
}

const PEER_COLORS: Record<string, string> = { SKT: "--s1", KT: "--s2", "LGU+": LGU_CHART_COLOR };
/** 동종사 비교의 회사 색. 정해 둔 3사 말고는 차트에 나오는 회사(among) 순서대로 남은 차트 색을 돌려 쓴다.
 * 서버 스펙에는 대상 회사 목록에 없는 회사(꺼진 회사)도 있으므로 스펙의 회사 순서를 넘긴다 */
const peerColor = (co: string, among: readonly string[] = listedNames.value): string => PEER_COLORS[co]
  ?? ["--s3", "--s4"][Math.max(0, among.filter((c) => !(c in PEER_COLORS)).indexOf(co)) % 2];
/** 동종사 비교 제목의 회사 묶음: 상장 대상 회사 수 */
const peersText = () => `${listedNames.value.length}사`;

// ---------- ChartSpec v1 → Chart (서버 모드 둘러보기 9종, docs/ai/visualization.md 3장) ----------
// 값은 서버가 단위 환산까지 끝낸 숫자다. null은 NaN(빈 칸), 표시 자릿수만 여기서 정한다. 계열 이름은 스펙 그대로(인용 dash:{패널}#{계열}@{열})
const COLORS = ["--s1", "--s2", "--s3", "--s4"];
const quarterLabel = (l: string) => /^\d{4}Q[1-4]$/.test(l) ? `${l.slice(2, 4)}.${l.slice(5)}Q` : l;
export function specToChart(spec: ChartSpec): Chart {
  // 열 머리 = 스펙 labels 원문(2025, 2025Q3). 인용 @{기간 라벨}이 같은 칸을 찾는다
  const unit = spec.unit, labels = spec.labels;
  const amt: Fmt = (v) => formatAmount(v, unit), amtAx: Fmt = (v) => formatAxisAmount(v, unit);
  const pctAx: Fmt = (v) => (+v.toFixed(1)) + "%";
  const vals = (s: ChartSpec["series"][number]) => s.points.map((x) => x.value ?? NaN);
  const isPct = (s: ChartSpec["series"][number]) => s.format === "percent";
  const color = (s: ChartSpec["series"][number], i: number) =>
    spec.companies.length > 1 && s.company ? peerColor(s.company, spec.companies) : COLORS[i % COLORS.length];
  // 활동별 현금흐름의 영업·투자·재무는 근거 개념에서 뺀다(FCF만 fcf). 로컬 패널과 같은 규칙
  const tag = (s: ChartSpec["series"][number]) => spec.kind === "cf_act" && s.name !== "FCF" ? null : undefined;
  const series = spec.series.map((s, i): Series => ({ name: s.name, v: vals(s), c: color(s, i), bold: s.highlight || undefined, tag: tag(s) }));
  const allPct = spec.series.length > 0 && spec.series.every(isPct);
  const fmt = allPct ? fp : amt, axfmt = allPct ? pctAx : amtAx;
  const ref = spec.referenceLines[0];
  switch (spec.chartType) {
    case "kpis": {
      const tagOfKpi = (s: ChartSpec["series"][number]) => spec.basis === "separate" ? "별도" : s.name === "CapEx" ? "현금흐름표" : "연결";
      // 전년 값은 목록 위치가 아니라 기간 라벨로 찾는다(빠진 해가 있으면 증감을 비움). 2025 → 2024, 2025Q3 → 2024Q3
      const lastLabel = spec.labels[spec.labels.length - 1] ?? "";
      const prevIdx = spec.labels.indexOf(`${Number(lastLabel.slice(0, 4)) - 1}${lastLabel.slice(4)}`);
      return { type: "kpis", labels, items: spec.series.map((s, i) => {
        const v = series[i].v, cur = v[v.length - 1] ?? NaN, prev = prevIdx < 0 ? NaN : v[prevIdx], pc = isPct(s);
        const delta = pc ? (Number.isFinite(cur) && Number.isFinite(prev) ? sgn(cur - prev, 1, "%p") : "—")
          : (Number.isFinite(cur) && Number.isFinite(prev) && prev > 0 ? sgn(pct(cur, prev)) : "—");
        return { l: s.name, tag: tagOfKpi(s), s: v, raw: cur, unit: pc ? "%" : spec.unitLabel, v: pc ? fp(cur) : amt(cur),
          d: `${labels[labels.length - 1] ?? ""} · 전년 대비 ${delta}` };
      }) };
    }
    case "bars": return { type: "bars", labels, series, fmt, axfmt, W: 560, bw: 22 };  // 0 기준선은 막대 축선과 같다
    case "lines": return { type: "lines", labels, series, fmt, axfmt, ref: ref?.value, refLabel: ref?.label, W: 480, pr: 96 };
    case "combo": {
      const bars = series.filter((_, i) => spec.series[i].mark === "bar");
      const lines = series.filter((_, i) => spec.series[i].mark === "line").map((s) => ({ ...s, left: spec.series.find((x) => x.name === s.name)?.axis === "left" }));
      const right = spec.series.some((s) => s.axis === "right");
      return { type: "combo", labels, bars, lines, leftFmt: amt, leftAxFmt: amtAx, rightFmt: fp, rightAxFmt: pctAx,
        leftUnit: spec.unitLabel, rightUnit: right ? "%" : undefined, ref: ref?.value, refLabel: ref?.label, refLeft: ref?.axis === "left", W: 640 };
    }
    case "hbars": {
      const items = spec.series.map((s, i) => ({ n: s.name, v: series[i].v[0] ?? NaN, c: color(s, i), bold: s.highlight }));
      const finiteVals = items.map((it) => it.v).filter(Number.isFinite);
      return { type: "hbars", fmt: fp, max: finiteVals.length ? Math.max(10, Math.ceil(Math.max(...finiteVals) + 1)) : 10, items, label: spec.labels[0] };
    }
  }
}

export function specTitle(spec: ChartSpec): string {
  const range = spec.labels.length > 1
    ? ` (${quarterLabel(spec.labels[0])}–${quarterLabel(spec.labels[spec.labels.length - 1])})`
    : spec.labels.length ? ` (${quarterLabel(spec.labels[0])})` : "";
  return spec.title + range;
}

/** 서버 모드 9종 패널: 제목·기준·차트를 받은 스펙으로 바꾼다. 받기 전·실패하면 빈 차트(로컬 계산으로 되돌아가지 않음) */
function specPanel(local: Panel): Panel {
  const spec = () => { const x = specOf(local.id); return typeof x === "object" ? x : undefined; };
  return {
    ...local,
    get title() { const sp = spec(); return sp ? specTitle(sp) : local.title; },
    get sub() { return spec()?.subtitle ?? local.sub; },
    chart: () => { const sp = spec(); return sp ? specToChart(sp) : { type: "bars", labels: [], series: [] }; },
    state: () => { const x = specOf(local.id); return x === "loading" || x === "error" ? x : x ? undefined : "loading"; },
  };
}

function buildV2Panel(id: string): Panel | undefined {
  const panel = localV2Panel(id), parsed = parseV2PanelId(id);
  if (!panel || !parsed || !useServerSpecs() || !isSpecKind(parsed.kind)) return panel;
  return specPanel(panel);
}

/** 실패한 9종 패널 스펙을 다시 요청한다(패널의 다시 시도 버튼) */
export function retryPanelSpec(id: string): void {
  const parsed = parseV2PanelId(id);
  if (parsed && useServerSpecs() && isSpecKind(parsed.kind)) void retryChartSpec(id, parsed.kind as SpecKind, parsed.params);
}

/** 근거·컨텍스트를 만들기 전에 패널 스펙을 모두 받는다. 실패한 것은 한 번 다시 받고, 그래도 없으면 오류를 던진다(빈 근거로 넘어가지 않게) */
export async function loadPanelSpecs(ids: readonly string[]): Promise<void> {
  if (!useServerSpecs()) return;
  const targets = ids.map((id) => ({ id, parsed: parseV2PanelId(id) }))
    .filter((x): x is { id: string; parsed: NonNullable<ReturnType<typeof parseV2PanelId>> } => !!x.parsed && isSpecKind(x.parsed.kind));
  await Promise.all(targets.map(({ id, parsed }) => ensureChartSpec(id, parsed.kind as SpecKind, parsed.params)));
  await Promise.all(targets.filter(({ id }) => specOf(id) === "error").map(({ id, parsed }) => retryChartSpec(id, parsed.kind as SpecKind, parsed.params)));
  const failed = targets.filter(({ id }) => typeof specOf(id) !== "object");
  if (failed.length) throw new Error(`대시보드 차트를 불러오지 못했습니다: ${failed.map((x) => panelOf(x.id)?.title ?? x.id).join(", ")}`);
}

/** 서버 모드에서 9종 패널이면 스펙을 받아 둔다(패널을 그리는 쪽이 부름). 다른 패널·로컬 모드는 아무것도 안 함 */
export function ensurePanelSpec(id: string): void {
  const parsed = parseV2PanelId(id);
  if (parsed && useServerSpecs() && isSpecKind(parsed.kind)) void ensureChartSpec(id, parsed.kind as SpecKind, parsed.params);
}

function localV2Panel(id: string): Panel | undefined {
  const parsed = parseV2PanelId(id);
  if (!parsed) return undefined;
  const { kind, params: p } = parsed;
  const uLab = unitLabelOf(p.unit);
  const amtFmt: Fmt = (v) => formatAmount(v, p.unit);
  const amtAxFmt: Fmt = (v) => formatAxisAmount(v, p.unit);
  const sc = (w: number) => scaleWon(w, p.unit);
  const won = (m: string, periods: readonly string[] = YR, co: string = p.company, basis: FinBasis = p.basis) =>
    seriesWon(m, co, periods, basis);
  const coBasis = `${p.company} ${p.basis === "separate" ? "별도" : "연결"}`;
  const annSub = p.period === "q" ? `${coBasis} · 연간` : coBasis;
  const peerSub = p.period === "q" ? "각 사 자회사 포함 · 연간" : "각 사 자회사 포함";

  const opexParts2025 = () => {
    const revW = won("rev"), opW = won("op"), feeW = won("fee"), depW = won("dep"), payW = won("pay");
    const opex = subArr(revW, opW);
    if (!Number.isFinite(opex[4])) return { total: NaN, items: [] as [string, number][] };
    const total = sc(opex[4]);
    if ([feeW[4], depW[4], payW[4]].every(Number.isFinite)) {
      const other = opex[4] - feeW[4] - depW[4] - payW[4];
      return { total, items: [["지급수수료", sc(feeW[4])], ["감가상각비", sc(depW[4])], ["종업원급여", sc(payW[4])], ["그 밖의 비용", sc(other)]] as [string, number][] };
    }
    if (Number.isFinite(depW[4])) {
      return { total, items: [["감가상각비", sc(depW[4])], ["그 밖의 비용", sc(opex[4] - depW[4])]] as [string, number][] };
    }
    return { total, items: [["영업비용", total]] as [string, number][] };
  };

  switch (kind) {
    case "kpis": return {
      id, title: `${p.company} 주요 지표 (2025)`, sub: annSub, span: 12, unit: uLab, company: p.company,
      chart: () => {
        const revW = won("rev"), opW = won("op"), niW = won("ni"), lW = won("L"), eW = won("E"), cxW = won("capex");
        const mk = (l: string, rawVals: number[], unitStr = uLab, isPct = false) => {
          const vals = isPct ? rawVals : rawVals.map(sc);
          const cur = last(vals), prev = vals[vals.length - 2];
          // 금액 성장률은 표시 단위로 반올림하기 전 값으로 계산한다(단위를 바꿔도 성장률이 같게)
          const rawCur = last(rawVals), rawPrev = rawVals[rawVals.length - 2];
          const delta = isPct
            ? (Number.isFinite(cur) && Number.isFinite(prev) ? sgn(cur - prev, 1, "%p") : "—")
            : (Number.isFinite(rawCur) && Number.isFinite(rawPrev) && rawPrev > 0 ? sgn(pct(rawCur, rawPrev)) : "—");
          return {
            l,
            tag: p.basis === "separate" ? "별도" : (l === "CapEx" ? "현금흐름표" : "연결"),
            s: vals,
            raw: cur,
            unit: unitStr,
            v: isPct ? fp(cur) : amtFmt(cur),
            d: "2025 · 전년 대비 " + delta,
          };
        };
        return {
          type: "kpis", labels: YR,
          items: [
            mk("매출", revW),
            mk("영업이익", opW),
            mk("영업이익률", calcMargin(opW, revW), "%", true),
            mk("당기순이익", niW),
            mk("부채비율", calcMargin(lW, eW), "%", true),
            mk("CapEx", cxW),
          ],
        };
      },
    };
    case "yoy_heat": return {
      id, title: `${p.company} 주요 지표 전년 대비 증감 (2021–2025)`, sub: annSub, span: 12, unit: uLab, company: p.company,
      cap: () => "셀 농도: 전년 대비 변화폭",
      chart: () => {
        const revW = won("rev"), opW = won("op"), niW = won("ni"), cfoW = won("cfo");
        const lW = won("L"), eW = won("E"), aW = won("A"), cashW = won("cash");
        return {
          type: "heat", cols: YR, fmt: amtFmt,
          rows: [
            // 금액 행의 전년 대비 증감률은 표시 단위로 반올림하기 전 원 단위 값(base)으로 계산한다
            { n: "매출", v: revW.map(sc), base: revW },
            { n: "영업이익", v: opW.map(sc), base: opW },
            { n: "영업이익률", v: calcMargin(opW, revW), pct: true },
            { n: "당기순이익", v: niW.map(sc), base: niW },
            { n: "영업활동 현금흐름", v: cfoW.map(sc), base: cfoW },
            { n: "부채비율", v: calcMargin(lW, eW), pct: true },
            { n: "자산총계", v: aW.map(sc), base: aW },
            { n: "현금및현금성자산", v: cashW.map(sc), base: cashW },
          ],
        };
      },
    };
    case "perf_combo": return {
      id,
      title: p.period === "q"
        ? `${p.company} 분기 매출·영업이익 · 영업이익률 (${QTR_LABELS[0]}–${last(QTR_LABELS)})`
        : `${p.company} 매출·영업이익 · 영업이익률 (2021–2025)`,
      sub: coBasis, span: 12, unit: uLab, company: p.company,
      chart: () => {
        const per = p.period === "q" ? QP : YR, labs = p.period === "q" ? QTR_LABELS : YR;
        const revW = won("rev", per), opW = won("op", per);
        return {
          type: "combo", labels: labs,
          bars: [{ name: "매출", v: revW.map(sc), c: "--s1" }, { name: "영업이익", v: opW.map(sc), c: "--s2" }],
          lines: [{ name: "영업이익률", v: calcMargin(opW, revW), c: "--s3", bold: true }],
          leftFmt: amtFmt, leftAxFmt: amtAxFmt, rightFmt: fp, rightAxFmt: (v) => (+v.toFixed(1)) + "%",
          leftUnit: uLab, rightUnit: "%", W: 640,
        };
      },
    };
    case "op_bridge": return {
      id, title: `${p.company} 영업이익 증감 요인 (2024–2025)`, sub: annSub, span: 12, unit: uLab, company: p.company,
      cap: () => {
        const opW = won("op");
        return Number.isFinite(opW[4]) && Number.isFinite(opW[3]) ? `영업이익 증감 ${amtFmt(sc(opW[4] - opW[3]))}${uLab}` : "";
      },
      chart: () => {
        const revW = won("rev"), opW = won("op"), opexW = subArr(revW, opW);
        if (![revW[3], revW[4], opW[3], opW[4]].every(Number.isFinite)) return { type: "waterfall", steps: [] };
        const feeW = won("fee"), depW = won("dep"), payW = won("pay");
        const has4 = [feeW, depW, payW].every((arr) => Number.isFinite(arr[3]) && Number.isFinite(arr[4]));
        const hasDep = Number.isFinite(depW[3]) && Number.isFinite(depW[4]);
        const steps: [string, number, boolean?][] = [
          ["2024 영업이익", sc(opW[3]), true],
          ["매출", sc(revW[4] - revW[3])],
        ];
        if (has4) {
          const oth3 = opexW[3] - feeW[3] - depW[3] - payW[3];
          const oth4 = opexW[4] - feeW[4] - depW[4] - payW[4];
          steps.push(
            ["지급수수료", -sc(feeW[4] - feeW[3])],
            ["감가상각비", -sc(depW[4] - depW[3])],
            ["종업원급여", -sc(payW[4] - payW[3])],
            ["그 밖의 비용", -sc(oth4 - oth3)],
          );
        } else if (hasDep) {
          const oth3 = opexW[3] - depW[3], oth4 = opexW[4] - depW[4];
          steps.push(["감가상각비", -sc(depW[4] - depW[3])], ["그 밖의 비용", -sc(oth4 - oth3)]);
        } else {
          steps.push(["영업비용", -sc(opexW[4] - opexW[3])]);
        }
        steps.push(["2025 영업이익", sc(opW[4]), true]);
        return { type: "waterfall", steps, fmt: amtFmt, axfmt: amtAxFmt };
      },
    };
    case "pl_table": return {
      id, title: `${p.company} 요약 손익계산서 (2021–2025)`, sub: annSub, span: 12, unit: uLab, company: p.company,
      chart: () => {
        const revW = won("rev"), opW = won("op"), opexW = subArr(revW, opW);
        return {
          type: "table", cols: YR, hl: uLab, fmt: amtFmt,
          rows: [
            { n: "매출", v: revW.map(sc), b: true },
            { n: "영업비용", v: opexW.map(sc), b: true },
            { n: "감가상각비", v: won("dep").map(sc) },
            { n: "종업원급여", v: won("pay").map(sc) },
            { n: "지급수수료", v: won("fee").map(sc) },
            { n: "영업이익", v: opW.map(sc), b: true },
            { n: "금융수익", v: won("finI").map(sc) },
            { n: "금융비용", v: won("finC").map(sc) },
            { n: "법인세비용", v: won("tax").map(sc) },
            { n: "당기순이익", v: won("ni").map(sc), b: true },
          ],
        };
      },
    };
    case "margin_lines": return {
      id,
      title: p.period === "q"
        ? `${p.company} 분기 영업이익률 (${QTR_LABELS[0]}–${last(QTR_LABELS)})`
        : `${p.company} 이익률 추이 (2021–2025)`,
      sub: coBasis, span: 6, unit: "%", company: p.company,
      chart: () => {
        if (p.period === "q") {
          const revW = won("rev", QP), opW = won("op", QP);
          return { type: "lines", labels: QTR_LABELS, series: [{ name: "영업이익률", v: calcMargin(opW, revW), c: "--s1", bold: true }], fmt: fp, axfmt: (a) => a + "%", W: 440, pr: 86 };
        }
        const revW = won("rev"), opW = won("op"), niW = won("ni");
        const seriesList: Series[] = [{ name: "영업이익률", v: calcMargin(opW, revW), c: "--s1", bold: true }];
        if (niW.some(Number.isFinite)) seriesList.push({ name: "순이익률", v: calcMargin(niW, revW), c: "--s2" });
        return { type: "lines", labels: YR, series: seriesList, fmt: fp, axfmt: (a) => a + "%", W: 440, pr: 86 };
      },
    };
    case "opex_donut": return {
      id, title: `${p.company} 영업비용 구성비 (2025)`, sub: annSub, span: 6, unit: uLab, company: p.company,
      chart: () => {
        const { total, items } = opexParts2025();
        return {
          type: "donut", items, colors: ["--s1", "--s2", "--s3", "--s4"],
          centerLabel: "영업비용", centerValue: Number.isFinite(total) ? `${amtFmt(total)}${uLab}` : "",
          fmt: amtFmt, period: "2025",
        };
      },
    };
    case "opex_mix": return {
      id, title: `${p.company} 연도별 영업비용 구성비 (2021–2025)`, sub: annSub, span: 12, unit: uLab, company: p.company,
      chart: () => {
        const revW = won("rev"), opW = won("op"), opexW = subArr(revW, opW);
        const feeW = won("fee"), depW = won("dep"), payW = won("pay");
        const has4Any = YR.some((_, i) => [opexW[i], feeW[i], depW[i], payW[i]].every(Number.isFinite));
        const hasDepAny = YR.some((_, i) => Number.isFinite(opexW[i]) && Number.isFinite(depW[i]));
        let sers: Series[] = [];
        if (has4Any) {
          const othW = opexW.map((t, i) => t - feeW[i] - depW[i] - payW[i]);
          sers = [
            { name: "지급수수료", v: feeW.map(sc), c: "--s1" },
            { name: "감가상각비", v: depW.map(sc), c: "--s2" },
            { name: "종업원급여", v: payW.map(sc), c: "--s3" },
            { name: "그 밖의 비용", v: othW.map(sc), c: "--s4" },
          ];
        } else if (hasDepAny) {
          const othW = subArr(opexW, depW);
          sers = [
            { name: "감가상각비", v: depW.map(sc), c: "--s2" },
            { name: "그 밖의 비용", v: othW.map(sc), c: "--s4" },
          ];
        }
        return { type: "stack", norm: true, labels: YR, W: 640, fmt: amtFmt, series: sers };
      },
    };
    case "growth_rev_op": return {
      id,
      title: p.period === "q"
        ? `${p.company} 매출·영업이익 분기 성장률 (${QTR_LABELS[4]}–${last(QTR_LABELS)})`
        : `${p.company} 매출·영업이익 성장률 (2022–2025)`,
      sub: `${coBasis} · ${p.period === "q" ? "전년 동분기 대비" : "전년 대비"}`, span: 6, unit: "%", company: p.company,
      chart: () => {
        const q = p.period === "q";
        const labs = q ? QTR_LABELS.slice(4) : YR.slice(1);
        const revYoy = q ? calcYoy(won("rev", QP), 4).slice(4) : calcYoy(won("rev"), 1).slice(1);
        const opYoy = q ? calcYoy(won("op", QP), 4).slice(4) : calcYoy(won("op"), 1).slice(1);
        return {
          type: "bars", labels: labs, W: 480, bw: q ? 14 : 22,
          fmt: (v) => sgn(v), axfmt: (v) => v + "%",
          series: [{ name: "매출 성장률", v: revYoy, c: "--s1" }, { name: "영업이익 성장률", v: opYoy, c: "--s2" }],
        };
      },
    };
    case "growth_ni_cfo": return {
      id, title: `${p.company} 순이익·영업현금흐름 성장률 (2022–2025)`, sub: `${annSub} · 전년 대비`, span: 6, unit: "%", company: p.company,
      chart: () => ({
        type: "bars", labels: YR.slice(1), W: 480, bw: 22,
        fmt: (v) => sgn(v), axfmt: (v) => v + "%",
        series: [
          { name: "당기순이익 성장률", v: calcYoy(won("ni"), 1).slice(1), c: "--s1" },
          { name: "영업현금흐름 성장률", v: calcYoy(won("cfo"), 1).slice(1), c: "--s3" },
        ],
      }),
    };
    case "stab_ratios": return {
      id, title: `${p.company} 부채비율·유동비율 (2021–2025)`, sub: annSub, span: 6, unit: "%", company: p.company,
      cap: () => "기준선 100%",
      chart: () => {
        const sers: Series[] = [{ name: "부채비율", v: calcMargin(won("L"), won("E")), c: "--s1", bold: true }];
        const cr = calcCurrentRatio(won("curA"), won("curL"));
        if (cr.some(Number.isFinite)) sers.push({ name: "유동비율", v: cr, c: "--s3" });
        return { type: "lines", labels: YR, series: sers, fmt: fp, axfmt: (a) => a + "%", ref: 100, refLabel: "100%", W: 440, pr: 86 };
      },
    };
    case "bs_le": return {
      id, title: `${p.company} 부채·자본 (2021–2025)`, sub: annSub, span: 6, unit: uLab, company: p.company,
      chart: () => ({
        type: "stack", labels: YR, W: 560, fmt: amtFmt, axfmt: amtAxFmt,
        series: [{ name: "부채총계", v: won("L").map(sc), c: "--s2" }, { name: "자본총계", v: won("E").map(sc), c: "--s1" }],
      }),
    };
    case "bs_assets": return {
      id, title: `${p.company} 유형자산·무형자산·현금 (2021–2025)`, sub: annSub, span: 12, unit: uLab, company: p.company,
      chart: () => ({
        type: "lines", labels: YR, min: 0, fmt: amtFmt, axfmt: amtAxFmt, W: 600, pr: 96,
        series: [
          { name: "유형자산", v: won("ppe").map(sc), c: "--s1", bold: true },
          { name: "무형자산", v: won("intg").map(sc), c: "--s2" },
          { name: "현금", v: won("cash").map(sc), c: "--s3" },
        ],
      }),
    };
    case "bs_table": return {
      id, title: `${p.company} 요약 재무상태표 (2021–2025)`, sub: annSub, span: 12, unit: uLab, company: p.company,
      chart: () => {
        const aW = won("A"), curAW = won("curA"), cashW = won("cash"), ppeW = won("ppe"), intgW = won("intg");
        const lW = won("L"), curLW = won("curL"), eW = won("E");
        return {
          type: "table", cols: YR, hl: uLab, fmt: amtFmt,
          rows: [
            { n: "자산총계", v: aW.map(sc), b: true },
            { n: "유동자산", v: curAW.map(sc) },
            { n: "현금및현금성자산", v: cashW.map(sc) },
            { n: "비유동자산", v: subArr(aW, curAW).map(sc) },
            { n: "유형자산", v: ppeW.map(sc) },
            { n: "무형자산", v: intgW.map(sc) },
            { n: "부채총계", v: lW.map(sc), b: true },
            { n: "유동부채", v: curLW.map(sc) },
            { n: "비유동부채", v: subArr(lW, curLW).map(sc) },
            { n: "자본총계", v: eW.map(sc), b: true },
            { n: "부채비율", v: calcMargin(lW, eW), unit: "%" },
            { n: "유동비율", v: calcCurrentRatio(curAW, curLW), unit: "%" },
          ],
        };
      },
    };
    case "cf_act": return {
      id, title: `${p.company} 활동별 현금흐름 · FCF (2021–2025)`, sub: annSub, span: 7, unit: uLab, company: p.company,
      cap: () => "잉여현금흐름(FCF) = 영업활동 현금흐름 − CapEx(유형자산 취득)",
      chart: () => {
        const cfoW = won("cfo"), cfiW = won("cfi"), cffW = won("cff"), fcfW = calcFcf(cfoW, won("capex"));
        return {
          type: "bars", labels: YR, W: 580, bw: 18, fmt: amtFmt, axfmt: amtAxFmt,
          series: [
            { name: "영업활동", v: cfoW.map(sc), c: "--s1", tag: null },
            { name: "투자활동", v: cfiW.map(sc), c: "--s2", tag: null },
            { name: "재무활동", v: cffW.map(sc), c: "--s3", tag: null },
            { name: "FCF", v: fcfW.map(sc), c: "--s4", tag: "fcf" },
          ],
        };
      },
    };
    case "cash_bridge": return {
      id, title: `${p.company} 현금 증감 내역 (2025)`, sub: annSub, span: 5, unit: uLab, company: p.company,
      chart: () => {
        const cashW = won("cash"), cfoW = won("cfo"), cfiW = won("cfi"), cffW = won("cff");
        if (![cashW[3], cashW[4], cfoW[4], cfiW[4], cffW[4]].every(Number.isFinite)) return { type: "waterfall", steps: [] };
        const fx = cashW[4] - cashW[3] - cfoW[4] - cfiW[4] - cffW[4];
        return {
          type: "waterfall", fmt: amtFmt, axfmt: amtAxFmt,
          steps: [
            ["기초 현금", sc(cashW[3]), true],
            ["영업활동", sc(cfoW[4])],
            ["투자활동", sc(cfiW[4])],
            ["재무활동", sc(cffW[4])],
            ["환율 효과 등", sc(fx)],
            ["기말 현금", sc(cashW[4]), true],
          ],
        };
      },
    };
    case "capex_combo": return {
      id, title: `${p.company} CapEx · 감가상각비 · 투자 비율 (2021–2025)`, sub: annSub, span: 12, unit: uLab, company: p.company,
      cap: () => "기준선 100%: CapEx = 유형자산 감가상각비",
      chart: () => {
        const cxW = won("capex"), depW = won("ppeDep");
        const r = calcMargin(cxW, depW);
        return {
          type: "combo", labels: YR,
          bars: [{ name: "CapEx", v: cxW.map(sc), c: "--s1" }, { name: "유형자산 감가상각비", v: depW.map(sc), c: "--s2" }],
          lines: [{ name: "CapEx/유형자산 감가상각비", v: r, c: "--s3", bold: true }],
          leftFmt: amtFmt, leftAxFmt: amtAxFmt, rightFmt: fp, rightAxFmt: (v) => (+v.toFixed(1)) + "%",
          leftUnit: uLab, rightUnit: "%", ref: 100, refLabel: "100%", W: 640,
        };
      },
    };
    case "cf_table": return {
      id, title: `${p.company} 요약 현금흐름 · 설비투자표 (2021–2025)`, sub: annSub, span: 12, unit: uLab, company: p.company,
      chart: () => {
        const cfoW = won("cfo"), cfiW = won("cfi"), cffW = won("cff"), cashW = won("cash"), cxW = won("capex"), depW = won("ppeDep");
        const fcfW = calcFcf(cfoW, cxW);
        const cxRatio = cxW.map((v, i) => (Number.isFinite(v) && Number.isFinite(depW[i]) && depW[i] > 0 ? v / depW[i] : NaN));
        return {
          type: "table", cols: YR, hl: uLab, fmt: amtFmt,
          rows: [
            { n: "영업활동 현금흐름", v: cfoW.map(sc), b: true },
            { n: "투자활동 현금흐름", v: cfiW.map(sc) },
            { n: "재무활동 현금흐름", v: cffW.map(sc) },
            { n: "잉여현금흐름(FCF)", v: fcfW.map(sc), b: true },
            { n: "기말 현금", v: cashW.map(sc) },
            { n: "CapEx", v: cxW.map(sc), b: true },
            { n: "유형자산 감가상각비", v: depW.map(sc) },
            { n: "CapEx/감가상각비", v: cxRatio, unit: "배" },
          ],
        };
      },
    };
    case "peer_scatter": return {
      id, title: `영업이익률·부채비율 ${peersText()} 포지셔닝 (2025)`, sub: peerSub, span: 6, unit: "%",
      cap: () => "원 크기: 매출",
      chart: () => {
        const pts = listedNames.value.map((k) => {
          const rev25 = last(won("rev", YR, k, "consolidated"));
          const op25 = last(won("op", YR, k, "consolidated"));
          const l25 = last(won("L", YR, k, "consolidated"));
          const e25 = last(won("E", YR, k, "consolidated"));
          return { n: k, x: rev25 > 0 ? (op25 / rev25) * 100 : NaN, y: e25 > 0 ? (l25 / e25) * 100 : NaN, r: sc(rev25), c: peerColor(k), bold: k === p.company };
        });
        const xs = pts.map((pt) => pt.x).filter(Number.isFinite);
        const ys = pts.map((pt) => pt.y).filter(Number.isFinite);
        const xr: [number, number] = xs.length ? [Math.min(4, Math.floor(Math.min(...xs) - 1)), Math.max(10, Math.ceil(Math.max(...xs) + 1))] : [4, 10];
        const yr: [number, number] = ys.length ? [Math.min(110, Math.floor((Math.min(...ys) - 5) / 10) * 10), Math.max(140, Math.ceil((Math.max(...ys) + 5) / 10) * 10)] : [110, 140];
        return { type: "scatter", xr, yr, xl: "영업이익률", yl: "부채비율", points: pts, rFmt: (v) => `${amtFmt(v)}${uLab}`, rUnit: uLab };
      },
    };
    case "peer_rev_idx": return {
      id, title: `매출 성장 지수 ${peersText()} 비교 (2021=100)`, sub: peerSub, span: 6, unit: "지수", evidenceTag: "rev_index",
      chart: () => ({
        type: "lines", labels: YR, fmt: f1, ref: 100, refLabel: "100", axfmt: (a) => String(a),
        series: listedNames.value.map((k) => {
          const r = won("rev", YR, k, "consolidated");
          return { name: k, v: r.map((v) => (Number.isFinite(v) && r[0] > 0 ? (v / r[0]) * 100 : NaN)), c: peerColor(k), bold: k === p.company };
        }),
      }),
    };
    case "peer_opm": return {
      id, title: `영업이익률 ${peersText()} 순위 (2025)`, sub: peerSub, span: 6, unit: "%",
      chart: () => {
        const items = listedNames.value.map((k) => {
          const r = last(won("rev", YR, k, "consolidated")), o = last(won("op", YR, k, "consolidated"));
          return { n: k, v: r > 0 ? (o / r) * 100 : NaN, c: peerColor(k), bold: k === p.company };
        }).sort((a, b) => (Number.isFinite(b.v) ? b.v : -Infinity) - (Number.isFinite(a.v) ? a.v : -Infinity));
        const vals = items.map((it) => it.v).filter(Number.isFinite);
        const max = vals.length ? Math.max(10, Math.ceil(Math.max(...vals) + 1)) : 10;
        return { type: "hbars", fmt: fp, max, items };
      },
    };
    case "peer_op_lines": return {
      id, title: `${peersText()} 영업이익 추이 (2021–2025)`, sub: peerSub, span: 6, unit: uLab,
      chart: () => ({
        type: "lines", labels: YR, fmt: amtFmt, axfmt: amtAxFmt,
        series: listedNames.value.map((k) => ({ name: k, v: won("op", YR, k, "consolidated").map(sc), c: peerColor(k), bold: k === p.company })),
      }),
    };
    case "peer_table": return {
      id, title: `주요 지표 ${peersText()} 비교 (2025)`, sub: peerSub, span: 12, unit: "",
      chart: () => ({
        type: "table",
        cols: ["매출", "영업이익", "영업이익률", "부채비율", "CapEx", "FCF"],
        hl: "", period: "2025", fmt: amtFmt,
        metrics: [
          { tag: "rev", unit: uLab }, { tag: "opi", unit: uLab }, { tag: "opm", unit: "%" },
          { tag: "debt_ratio", unit: "%" }, { tag: "capex", unit: uLab }, { tag: "fcf", unit: uLab },
        ],
        rows: listedNames.value.map((k) => {
          const rev = last(won("rev", YR, k, "consolidated")), op = last(won("op", YR, k, "consolidated"));
          const l = last(won("L", YR, k, "consolidated")), e = last(won("E", YR, k, "consolidated"));
          const cx = last(won("capex", YR, k, "consolidated"));
          const fcfW = last(won("cfo", YR, k, "consolidated")) - cx;
          return {
            n: k, b: k === p.company,
            v: [sc(rev), sc(op), rev > 0 ? (op / rev) * 100 : NaN, e > 0 ? (l / e) * 100 : NaN, sc(cx), sc(fcfW)],
          };
        }),
      }),
    };
    // 연간 인사이트: 둘러보기 표시 단위를 따른다(기존 ins_op · ins_capex 패널은 억원 그대로 둠, 이미 캔버스에 올린 카드 호환)
    case "ins_op": case "ins_capex": {
      const op = kind === "ins_op", [a, b] = op ? [3, 4] : [2, 4];
      return {
        id, get title() { return annualInsightTitle(kind, false)!; },
        sub: (ANNUAL_INSIGHTS.find((x) => x.id === kind)?.ft ?? "").replace("억원", uLab), span: 6, unit: uLab, insight: true,
        chart: () => ({
          type: "table", cols: [YR[a], YR[b], "증감"], hl: uLab,
          rows: PEERS.map((k) => {
            const w = won(op ? "op" : "capex", YR, k, "consolidated");
            const d = Number.isFinite(w[a]) && Number.isFinite(w[b]) && w[a] > 0 ? sgn(pct(w[b], w[a])) : "—";
            return { n: k, b: k === p.company, v: [amtFmt(sc(w[a])), amtFmt(sc(w[b])), d] };
          }),
        }),
      };
    }
  }
}

export const panelOf = (id: string): Panel | undefined => PANELS.find((p) => p.id === id) ?? buildV2Panel(id);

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
interface PanelRow { n: string; v: (number | string | null)[]; unit?: string; tag?: string | null }
export interface PanelTable { cols: string[]; rows: PanelRow[]; unit: string; metrics?: { tag: string; unit: string }[]; period?: string }
// 없는 값(NaN)은 null: 컨텍스트 · 근거에서 빠지고 표시는 "—"
const nn = (x: number) => Number.isNaN(x) ? null : +x.toFixed(2);
export function tableOf(p: Panel): PanelTable {
  const c = p.chart(), u = p.unit;
  switch (c.type) {
    case "bars": case "lines": case "stack": return { cols: c.labels, rows: c.series.map((s) => ({ n: s.name || p.title.replace(/ \(.*$/, ""), v: s.v.map(nn), tag: s.tag })), unit: u };
    case "combo": return {
      cols: c.labels,
      rows: [
        ...c.bars.map((s) => ({ n: s.name, v: s.v.map(nn), unit: c.leftUnit, tag: s.tag })),
        ...c.lines.map((s) => ({ n: s.name, v: s.v.map(nn), unit: s.left ? c.leftUnit : c.rightUnit, tag: s.tag })),
      ],
      unit: c.leftUnit ?? u,
    };
    case "donut": return { cols: [c.period ?? "2025"], rows: c.items.map(([n, v]) => ({ n, v: [nn(v)] })), unit: u, period: c.period };
    case "waterfall": return { cols: ["값"], rows: c.steps.map(([n, v]) => ({ n, v: [v] })), unit: u, period: "2025" };
    case "scatter": return { cols: [c.xl, c.yl, "매출"], rows: c.points.map((x) => ({ n: x.n, v: [+x.x.toFixed(1), +x.y.toFixed(1), x.r] })),
      unit: "", period: "2025", metrics: [{ tag: "opm", unit: "%" }, { tag: "debt_ratio", unit: "%" }, { tag: "rev", unit: c.rUnit ?? "억원" }] };
    case "hbars": return { cols: [c.label ?? "2025"], rows: c.items.map((x) => ({ n: x.n, v: [nn(x.v)] })), unit: u };
    case "treemap": return { cols: ["2025"], rows: c.items.map(([n, v]) => ({ n, v: [v] })), unit: u };
    case "heat": return { cols: c.cols, rows: c.rows.map((r) => ({ n: r.n, v: r.v.map(nn), unit: r.pct ? "%" : u })), unit: "" };
    case "table": return { cols: c.cols, rows: c.rows.map((r) => ({ ...r, v: r.v.map((x) => typeof x === "number" ? nn(x) : x === "—" ? null : x) })), unit: u, metrics: c.metrics, period: c.period };
    // labels가 있으면 열 = 기간 전부 + 전년 대비(인용 @열 = 기간 순서, #454). 없으면 예전 대시보드 kpis 모양
    case "kpis": {
      const delta = (k: { d: string }) => k.d.replace(/^.* · 전년 대비 /, "");
      if (c.labels) return { cols: [...c.labels, "전년 대비"], rows: c.items.map((k) => ({ n: k.l, v: [...k.s.map(nn), delta(k)], unit: k.unit })), unit: "" };
      return { cols: ["2025", "전년 대비"], rows: c.items.map((k) => ({ n: k.l, v: [k.raw, delta(k)], unit: k.unit })), unit: "" };
    }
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
  cf_fcf: [q(["cfo", "capex"])],
  cf_cash: [q(["cash"])],
  cf_table: [q(["cfo", "cfi", "cff", "cash", "capex"])],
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

// 받은 스펙. 스펙 패널의 근거 표·접수일은 GET /dashboard 값이 아니라 같은 스펙 점(cites·publishedDate)에서 읽는다
const loadedSpec = (id: string) => { const x = useServerSpecs() ? specOf(id) : undefined; return typeof x === "object" ? x : undefined; };
// 스펙 점의 근거 표 셀 `{tableId}#r{행}c{열}` → 원본 표 목록(기간별). cites가 없는 값은 근거 표 없는 값으로 센다
function specEvidenceSources(sp: ChartSpec): PanelEvidenceSources {
  const byTable = new Map<string, Set<string>>();
  let noTableCount = 0;
  for (const s of sp.series) s.points.forEach((pt, i) => {
    if (pt.value === null) return;
    if (!pt.cites.length) { noTableCount++; return; }
    for (const c of pt.cites) {
      const tableId = c.replace(/^\[|\]$/g, "").split("#")[0];
      if (tableId) (byTable.get(tableId) ?? byTable.set(tableId, new Set()).get(tableId)!).add(sp.labels[i]);
    }
  });
  return { tables: [...byTable].map(([tableId, periods]) => ({ tableId, conceptIds: [], periods: [...periods], exprs: [] })), noTableCount };
}
function v2PanelQueries(id: string): MetricQuery[] | null {
  const parsed = parseV2PanelId(id);
  if (!parsed) return null;
  const { kind, params } = parsed;
  const co = [params.company] as const;
  const b = params.basis;
  const qOrY = params.period === "q" ? QP : YR;
  switch (kind) {
    case "kpis": return [q(["rev", "op", "ni", "L", "E", "capex"], co, YR, b)];
    case "yoy_heat": return [q(["rev", "op", "ni", "cfo", "L", "E", "A", "cash"], co, YR, b)];
    case "perf_combo": return [q(["rev", "op"], co, qOrY, b)];
    case "op_bridge": return [q(["rev", "op", "fee", "dep", "pay"], co, Y24_25, b)];
    case "pl_table": return [q(["rev", "op", "dep", "pay", "fee", "finI", "finC", "tax", "ni"], co, YR, b)];
    case "margin_lines": return [q(params.period === "q" ? ["rev", "op"] : ["rev", "op", "ni"], co, qOrY, b)];
    case "opex_donut": return [q(["rev", "op", "fee", "dep", "pay"], co, Y25, b)];
    case "opex_mix": return [q(["rev", "op", "fee", "dep", "pay"], co, YR, b)];
    case "growth_rev_op": return [q(["rev", "op"], co, qOrY, b)];
    case "growth_ni_cfo": return [q(["ni", "cfo"], co, YR, b)];
    case "stab_ratios": return [q(["L", "E", "curA", "curL"], co, YR, b)];
    case "bs_le": return [q(["L", "E"], co, YR, b)];
    case "bs_assets": return [q(["ppe", "intg", "cash"], co, YR, b)];
    case "bs_table": return [q(["A", "curA", "cash", "ppe", "intg", "L", "curL", "E"], co, YR, b)];
    case "cf_act": return [q(["cfo", "cfi", "cff", "capex"], co, YR, b)];
    case "cash_bridge": return [q(["cash"], co, Y24_25, b), q(["cfo", "cfi", "cff"], co, Y25, b)];
    case "capex_combo": return [q(["capex", "ppeDep"], co, YR, b)];
    case "cf_table": return [q(["cfo", "cfi", "cff", "cash", "capex", "ppeDep"], co, YR, b)];
    case "peer_scatter": return [q(["rev", "op", "L", "E"], listedNames.value, Y25)];
    case "peer_rev_idx": return [q(["rev"], listedNames.value, YR)];
    case "peer_opm": return [q(["rev", "op"], listedNames.value, Y25)];
    case "peer_op_lines": return [q(["op"], listedNames.value, YR)];
    case "peer_table": return [q(["rev", "op", "L", "E", "capex", "cfo"], listedNames.value, Y25)];
    case "ins_op": return [q(["op"], PEERS, Y24_25)];
    case "ins_capex": return [q(["capex"], PEERS, Y23_25)];
  }
}

/** 패널이 쓰는 지표 값에서 원본 공시 표 목록(tableId 기준 묶음)과 근거 표가 없는 값 수를 계산한다(D31·D32). */
export function panelEvidenceSources(id: string): PanelEvidenceSources {
  const sp = loadedSpec(id);
  if (sp) return specEvidenceSources(sp);
  const queries = PANEL_QUERIES[id] ?? v2PanelQueries(id);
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
// 열은 번호가 아니라 열 머리(기간 라벨, 예 2025 · 2025Q3)로 적는다. 화면(최신 스펙)과 agent(기준 시점으로 거른 스펙)의 열 순서가 달라도 같은 기간을 가리키게
export const dashCite = (id: string, row: string, period: string) => `dash:${id}#${encodeURIComponent(row)}@${period}`;
export interface ParsedDashCite { panel: string; row: string | null; period: string | null }
/** 대시보드 인용 문자열을 파싱한다. 최신 패널 표를 조회하지 않으므로 삭제된 카드나 분석 당시 스펙에도 안전하다 */
export function parseDashCite(cite: string): ParsedDashCite | null {
  const raw = cite.trim().replace(/^\[|\]$/g, "");
  if (!raw.startsWith("dash:")) return null;
  const body = raw.slice(5);
  if (!body) return null;
  const hashIdx = body.indexOf("#");
  if (hashIdx < 0) return { panel: body, row: null, period: null };
  const panel = body.slice(0, hashIdx);
  if (!panel) return null;
  const rest = body.slice(hashIdx + 1);
  const atIdx = rest.lastIndexOf("@");
  const decode = (s: string) => { try { return decodeURIComponent(s); } catch { return s; } };
  if (atIdx < 0) {
    const row = decode(rest);
    return { panel, row: row || null, period: null };
  }
  const row = decode(rest.slice(0, atIdx));
  const period = rest.slice(atIdx + 1);
  return { panel, row: row || null, period: period || null };
}
/** 인용 → 지금 패널 표의 칸. 기간 라벨이 표에 없거나 예전 숫자 인용(@0)이면 col은 null(패널만 연다) */
export function dashCiteCell(cite: string): { panel: string; row: string; col: number | null } | null {
  const parsed = parseDashCite(cite);
  if (!parsed || parsed.row === null || parsed.period === null) return null;
  const { panel, row, period } = parsed, p = panelOf(panel);
  if (!p) return { panel, row, col: null };
  const t = tableOf(p), i = t.cols.indexOf(period);
  return { panel, row, col: i >= 0 && t.rows.some((r) => r.n === row) ? i : null };
}
export function dashPeriod(t: PanelTable, i: number): string {
  const col = t.cols[i];
  if (col === "증감" || col === "전년 대비") return t.cols[i - 1];
  return quarterIndex(col) === undefined ? t.period ?? col : col;
}
export const dashColumnIndices = (t: PanelTable, cutoff?: number) =>
  t.cols.map((_, i) => i).filter((i) => withinQuarter(dashPeriod(t, i), cutoff));
// 패널 값의 원본 공시 접수일을 기간(분기 번호)별로 모은다: 표 ID 앞 8자리, 계산한 값은 입력 표 전부
function panelSourceDates(id: string): Map<number, string[]> {
  const out = new Map<number, string[]>();
  // 스펙 패널은 같은 스펙 점의 접수일(publishedDate)로 거른다. 지표 값(GET /dashboard) 요청 성공 여부와 상관없게
  const sp = loadedSpec(id);
  if (sp) {
    sp.labels.forEach((label, i) => {
      const k = quarterIndex(label), dates = sp.series.flatMap((s) => s.points[i]?.publishedDate ?? []);
      if (k !== undefined && dates.length) out.set(k, dates);
    });
    return out;
  }
  const queries = PANEL_QUERIES[id] ?? v2PanelQueries(id);
  if (!queries) return out;
  const add = (period: string, tableId: string | null | undefined) => {
    const m = /^(\d{4})(\d{2})(\d{2})\d{6}:/.exec(tableId ?? ""), k = quarterIndex(period);
    if (!m || k === undefined) return;
    out.set(k, [...(out.get(k) ?? []), `${m[1]}-${m[2]}-${m[3]}`]);
  };
  for (const mq of queries) for (const v of findMetricValues(mq.metrics, mq.companies, mq.periods, mq.basis)) {
    add(v.period, v.tableId);
    for (const inp of v.derived?.inputs ?? []) add(v.period, inp.tableId);
  }
  return out;
}
/** 근거 · 컨텍스트에 넣을 열: 표시 기간이 기준 시점 이내이고, 그 기간 값의 원본 공시(계산값은 입력 전부)도 기준 시점 이내에 접수된 열만.
 *  기간이 같은 열은 회사 · 지표를 가리지 않고 함께 거른다(하나라도 늦게 접수됐으면 그 열을 뺌). 원본 표가 없는 값(2021~2022 등)은 기간으로만 판단 */
export function dashPanelColumns(id: string, t: PanelTable, cutoff?: number): number[] {
  const cols = dashColumnIndices(t, cutoff);
  if (cutoff === undefined) return cols;
  const dates = panelSourceDates(id);
  return cols.filter((i) => {
    const k = quarterIndex(dashPeriod(t, i));
    if (k === undefined) return true;
    // 전년 대비 열은 이번 기간과 전년 같은 기간 값을 함께 쓴다. 두 입력의 접수일을 모두 본다
    const ks = t.cols[i] === "전년 대비" ? [k, k - 4] : [k];
    return ks.every((x) => (dates.get(x) ?? []).every((d) => withinQuarter(d, cutoff)));
  });
}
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
const TAG: [RegExp, string][] = [
  [/CapEx\/(유형자산 )?감가상각/i, "capex_ratio"], [/영업이익률/, "opm"], [/순이익률/, "npm"], [/부채비율/, "debt_ratio"], [/유동비율/, "current_ratio"], [/배당성향/, "payout"],
  [/매출.*성장/i, "rev_yoy"], [/영업이익.*성장/i, "op_yoy"], [/순이익.*성장/i, "ni_yoy"], [/현금흐름.*성장/i, "cfo_yoy"],
  [/잉여현금|FCF/i, "fcf"], [/CapEx/i, "capex"], [/감가상각/, "da"], [/배당/, "dividend"], [/순이익/, "ni"], [/영업이익/, "opi"], [/영업비용|비용 구성/, "opex"],
  [/수수료/, "comm"], [/종업원급여|인건비/, "labor"], [/부채/, "debt"], [/매출|수익/, "rev"],
];
const tagOf = (s: string) => TAG.find(([re]) => re.test(s))?.[1];
export function dashEvidence(id: string, cutoff?: number) {
  const p = panelOf(id); if (!p) return [];
  const t = tableOf(p);
  const cols = dashPanelColumns(id, t, cutoff);
  return t.rows.flatMap((r) => dashColumns(t, r, cols).flatMap((i) => {
    const col = t.cols[i], raw = r.v[i];
    // 계열에 태그를 정했으면 그것만 쓴다(null = 근거에서 뺌). 정하지 않았을 때만 이름 · 패널 제목으로 찾는다
    const tag = t.metrics?.[i].tag ?? (r.tag !== undefined ? r.tag : p.evidenceTag ?? tagOf(r.n) ?? tagOf(p.title));
    if (!tag || typeof raw !== "number") return [];
    const co = leadingCompany(r.n), unit = t.metrics?.[i].unit ?? r.unit ?? t.unit;
    const val = unit === "억원" ? +(raw / 10).toFixed(1) : unit === "조원" ? +(raw * 1000).toFixed(1) : raw;
    const outUnit = unit === "억원" || unit === "조원" ? "십억원" : unit;
    const label = t.metrics ? `${r.n} ${col}` : co ? p.title.replace(/ \(.*$/, "") : r.n;
    return [{ tag, company: co ?? p.company ?? "SKT", label, value: val, unit: outUnit,
      period: dashPeriod(t, i), cite: dashCite(id, r.n, col) }];
  }));
}
