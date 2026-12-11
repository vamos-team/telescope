// DART 대시보드 데이터: 로컬 DuckDB 적재 판(XBRL)에서 뽑은 지표 값 목록 financials.json (api-spec 4.4 응답 `values` · `missing`과 같은 모양)
// 값은 원 단위. 억원 환산과 비율·합계·증감은 여기와 dashboard.ts에서 코드로 계산한다 (LLM에 맡기지 않음)
// 서버 모드(FILING_SYNC_MODE=server)에서는 GET /api/v1/dashboard 응답을 load()로 주입한다. 없는 값은 NaN (차트 빈 칸, 표 "—")
import { ref } from "vue";
import { FILING_SYNC_MODE } from "../sync/config";
import FIN from "./financials.json";

// derived: 공시 행을 그대로 읽지 않고 계산한 값(4분기 손익 = 연간 − 3분기 누적). 입력이 사업보고서·3분기보고서 두 공시에 있어
// tableId 하나로 가리킬 수 없다 → tableId는 null이고 두 원본은 inputs[]에 있다 (api-spec 4.4 계산한 값의 원본)
export interface DerivedInput { role: "annual" | "ytd_q3"; tableId: string; conceptId: string; period: string; value: number }
export interface Derived { op: "subtract"; expr: string; inputs: DerivedInput[] }
export interface MetricValue { metric: string; company: string; basis: string; period: string; value: number; unit: string;
  conceptId: string; tableId: string | null; member?: string; derived?: Derived }
export interface DashboardData {
  values: MetricValue[];
  missing?: unknown[];
  dataset?: Record<string, unknown>;
}

export type FinBasis = "consolidated" | "separate";
export type FinPeriod = "y" | "q";
export type DisplayUnit = "eok" | "bil" | "tril";

export const DISPLAY_UNITS: readonly { key: DisplayUnit; label: string; divisor: number }[] = [
  { key: "eok", label: "억원", divisor: 1e8 },
  { key: "bil", label: "십억원", divisor: 1e9 },
  { key: "tril", label: "조원", divisor: 1e12 },
];

export const unitLabelOf = (u: DisplayUnit): string =>
  DISPLAY_UNITS.find((x) => x.key === u)?.label ?? "억원";

export function scaleWon(won: number, unit: DisplayUnit): number {
  if (!Number.isFinite(won)) return NaN;
  if (unit === "eok") return Math.round(won / 1e8);
  if (unit === "bil") return +(won / 1e9).toFixed(1);
  return +(won / 1e12).toFixed(2);
}

export function formatAmount(v: number, unit: DisplayUnit): string {
  if (!Number.isFinite(v)) return "—";
  const sign = v < 0 ? "−" : "";
  const abs = Math.abs(v);
  if (unit === "eok") return sign + Math.round(abs).toLocaleString("ko-KR");
  if (unit === "bil") return sign + abs.toLocaleString("ko-KR", { maximumFractionDigits: 1 });
  return sign + abs.toLocaleString("ko-KR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export function formatAxisAmount(v: number, unit: DisplayUnit): string {
  if (!Number.isFinite(v)) return "—";
  const sign = v < 0 ? "−" : "";
  const abs = Math.abs(v);
  if (unit === "eok") {
    if (abs >= 10000) return sign + (abs / 10000).toFixed(abs % 10000 ? 1 : 0) + "만";
    return Number.isInteger(v) ? formatAmount(v, "eok") : sign + (+abs.toFixed(2));
  }
  if (unit === "bil") {
    if (abs >= 1000) return sign + (abs / 1000).toFixed(abs % 1000 ? 1 : 0) + "천";
    return Number.isInteger(v) ? sign + Math.round(abs).toLocaleString("ko-KR") : sign + (+abs.toFixed(1));
  }
  return sign + (+abs.toFixed(1));
}

export const YEARS = ["2021", "2022", "2023", "2024", "2025"];
// 예전 대시보드 패널(로컬 데모 · 이미 캔버스에 올린 카드)의 고정 3사. 둘러보기는 대상 회사 목록(companies.ts)을 쓴다(#903)
export const PEERS = ["SKT", "KT", "LGU+"] as const;
export type Peer = typeof PEERS[number];
export const QP = ["2024Q1", "2024Q2", "2024Q3", "2024Q4", "2025Q1", "2025Q2", "2025Q3", "2025Q4", "2026Q1", "2026Q2", "2026Q3"];
export const QTR_LABELS = QP.map((p) => `${p.slice(2, 4)}.${p.slice(5)}Q`);
const sub = (a: number[], b: number[]) => a.map((x, i) => x - b[i]);

let VALUES: MetricValue[] = [];
/** 지표 하나를 기간 순서대로 원 단위로. 없는 칸은 NaN */
export const seriesWon = (metric: string, company: string, periods: readonly string[], basis: FinBasis = "consolidated", member?: string): number[] =>
  periods.map((p) => {
    const found = VALUES.find((x) => x.metric === metric && x.company === company && x.basis === basis && x.period === p && (x.member ?? undefined) === member);
    return found ? Number(found.value) : NaN;
  });

/** 지표 하나를 기간 순서대로 지정 표시 단위(억원 · 십억원 · 조원)로 환산. 없는 칸은 NaN */
export const seriesScaled = (metric: string, company: string, periods: readonly string[], unit: DisplayUnit = "eok", basis: FinBasis = "consolidated"): number[] =>
  seriesWon(metric, company, periods, basis).map((v) => scaleWon(v, unit));

/** 지표 하나를 기간 순서대로 억원(정수, 공시 원 단위에서 반올림)으로. 없는 칸은 NaN */
export const series = (metric: string, company: string, periods: readonly string[], basis: FinBasis = "consolidated", member?: string) =>
  seriesWon(metric, company, periods, basis, member).map((v) => scaleWon(v, "eok"));

export function hasSeparateData(company: string): boolean {
  return VALUES.some((x) => x.company === company && x.basis === "separate" && !x.member);
}

/** 지표·회사·기간·기준에 해당하는 원본 MetricValue 목록을 돌려준다(D31·D32 출처 추적용). */
export function findMetricValues(metrics: readonly string[], companies: readonly string[], periods: readonly string[], basis = "consolidated"): MetricValue[] {
  const ms = new Set(metrics), cs = new Set(companies), ps = new Set(periods);
  return VALUES.filter((x) => ms.has(x.metric) && cs.has(x.company) && x.basis === basis && ps.has(x.period) && !x.member);
}

const of = (co: string, keys: readonly string[], basis: FinBasis = "consolidated") => Object.fromEntries(keys.map((k) => [k, series(k, co, YEARS, basis)]));

export const finVersion = ref(0);
export let DATASET: Record<string, unknown> | undefined;
export let CONS: Record<string, number[]> = {};
export let SEP: Record<string, number[]> = {};
export let CAPEX: { skt: number[]; sub: number[]; kt: number[]; lgu: number[] } = { skt: [], sub: [], kt: [], lgu: [] };
export let PEER: Record<"KT" | "LGU+", { rev: number[]; op: number[]; L: number[]; E: number[] }> = {
  KT: { rev: [], op: [], L: [], E: [] }, "LGU+": { rev: [], op: [], L: [], E: [] },
};
export let PEER_DEP: Record<Peer, number[]> = { SKT: [], KT: [], "LGU+": [] };
export let QTR: { lab: string[]; cons: { rev: number[]; op: number[] }; sep: { rev: number[]; op: number[] } } = {
  lab: [], cons: { rev: [], op: [] }, sep: { rev: [], op: [] },
};
export let OPEX_2025: [string, number][] = [];
export let OP_BRIDGE: [string, number, boolean?][] = [];
export let CASH_BRIDGE: [string, number, boolean?][] = [];

export function load(fin: DashboardData) {
  DATASET = fin.dataset;
  VALUES = (fin.values ?? []) as MetricValue[];

  // SKT 연결(SKB 등 자회사 포함). 영업비용 = 매출 − 영업이익, 이동전화수익은 XBRL 차원 값이라 이번 범위 밖(빈 칸)
  const C = of("SKT", ["rev", "op", "ni", "fee", "dep", "pay", "finI", "finC", "tax", "A", "L", "E", "cash", "curA", "curL", "ppe", "intg", "cfo", "cfi", "cff", "ppeDep", "capex"]);
  CONS = { ...C, opex: sub(C.rev, C.op), mob: YEARS.map(() => NaN) };
  // SKT 별도(SKT 단독)
  SEP = of("SKT", ["rev", "op", "L", "E", "capex"], "separate");
  // CapEx = 현금흐름표 유형자산 취득. SKT는 연결(자회사 포함) = 단독 + 자회사 등 (api-spec 9장: 정의 미정)
  // KT 값의 개념 이름에는 IntangibleAsset이 들어 있지만 이름표는 `유형자산 및 투자부동산의 취득`이다(KT가 요소 이름을 잘못 지음).
  // 무형자산 취득은 별도 행이고 여기에 넣지 않는다 — 개념 이름만 보고 고치지 말 것 (api-spec 4.4 주의)
  CAPEX = { skt: SEP.capex, sub: sub(CONS.capex, SEP.capex), kt: series("capex", "KT", YEARS), lgu: series("capex", "LGU+", YEARS) };
  // 동종사(각 사 자회사 포함)
  PEER = { KT: of("KT", ["rev", "op", "L", "E"]), "LGU+": of("LGU+", ["rev", "op", "L", "E"]) } as Record<"KT" | "LGU+", { rev: number[]; op: number[]; L: number[]; E: number[] }>;
  PEER_DEP = { SKT: CONS.ppeDep, KT: series("ppeDep", "KT", YEARS), "LGU+": series("ppeDep", "LGU+", YEARS) };
  // 분기: 1~3분기는 3개월 값, 4분기는 연간 − 3분기 누적 (추출할 때 계산)
  QTR = {
    lab: QP.map((p) => `${p.slice(2, 4)}.${p.slice(5)}Q`),
    cons: { rev: series("rev", "SKT", QP), op: series("op", "SKT", QP) },
    sep: { rev: series("rev", "SKT", QP, "separate"), op: series("op", "SKT", QP, "separate") },
  };
  const at = (k: string, y: number) => CONS[k][YEARS.indexOf(String(y))];
  const otherOpex = (y: number) => at("opex", y) - at("fee", y) - at("dep", y) - at("pay", y);
  // 2025 영업비용 구성 (SKT 연결, 억원)
  OPEX_2025 = [["지급수수료", at("fee", 2025)], ["감가상각비", at("dep", 2025)], ["종업원급여", at("pay", 2025)], ["그 밖의 비용", otherOpex(2025)]];
  // 영업이익 증감 요인 (2024 → 2025): 매출 증감 − 비용 계정별 증감
  const d = (k: string) => at(k, 2025) - at(k, 2024);
  OP_BRIDGE = [["2024 영업이익", at("op", 2024), true], ["매출", d("rev")], ["지급수수료", -d("fee")], ["감가상각비", -d("dep")],
    ["종업원급여", -d("pay")], ["그 밖의 비용", -(otherOpex(2025) - otherOpex(2024))], ["2025 영업이익", at("op", 2025), true]];
  // 현금 증감 (2025): 환율 효과 등 = 기말 − 기초 − 세 활동 합계
  CASH_BRIDGE = [["기초 현금", at("cash", 2024), true], ["영업활동", at("cfo", 2025)], ["투자활동", at("cfi", 2025)],
    ["재무활동", at("cff", 2025)], ["환율 효과 등", at("cash", 2025) - at("cash", 2024) - at("cfo", 2025) - at("cfi", 2025) - at("cff", 2025)], ["기말 현금", at("cash", 2025), true]];
  finVersion.value++;
}

load(FILING_SYNC_MODE === "server" ? { values: [], missing: [] } : (FIN as unknown as DashboardData));

// ---------- 연간 인사이트 (사실 = 공시·계산, AI 해석·근거 뉴스는 아직 미연결) ----------
export const ANNUAL_INSIGHTS = [
  { id: "ins_op", t: "3사 중 SKT만 2025년 영업이익이 줄었어요", ft: "영업이익, 억원 · 각 사 자회사 포함" },
  { id: "ins_capex", t: "SKT·LGU+는 2년째 CapEx를 줄였고 KT는 2025년에 늘렸어요", ft: "CapEx(현금흐름표 유형자산 취득), 억원 · 각 사 자회사 포함" },
] as const;
