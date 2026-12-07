// 공통 시각화 스펙 ChartSpec v1 (docs/ai/visualization.md 3장, 정본 services/retrieval/viz/spec.py). 화면 HTTP는 camelCase
// 서버 모드에서 둘러보기 9종 패널은 POST /api/v1/dashboard/charts(#452)로 받은 스펙을 그대로 그린다. 숫자는 서버가 계산한다
import { reactive } from "vue";
import { FILING_SYNC_MODE } from "../sync/config";
import { fetchChartSpec } from "../sync/http";

export interface ChartSpecPoint { value: number | null; cites: string[]; publishedDate: string | null; citesComplete: boolean }
export interface ChartSpecSeries {
  name: string; company: string; format: "amount" | "percent"; mark: "bar" | "line"; axis: "left" | "right"; highlight: boolean;
  points: ChartSpecPoint[];
}
export interface ChartSpec {
  specVersion: 1; kind: SpecKind; chartType: "kpis" | "bars" | "lines" | "combo" | "hbars";
  title: string; subtitle: string; companies: string[]; basis: "consolidated" | "separate"; period: "y" | "q";
  unit: "eok" | "bil" | "tril"; unitLabel: string; asOfDate: string | null;
  labels: string[]; series: ChartSpecSeries[];
  referenceLines: { value: number; label: string; axis: "left" | "right" }[];
  missingCount: number;
  dataset?: { dataVersionId?: number | null };
}

export const SPEC_KINDS = ["kpis", "perf_combo", "margin_lines", "growth_rev_op", "stab_ratios", "bs_le", "cf_act", "capex_combo", "peer_opm"] as const;
export type SpecKind = typeof SPEC_KINDS[number];
export const isSpecKind = (k: string): k is SpecKind => (SPEC_KINDS as readonly string[]).includes(k);
// 둘러보기에서 연간 전용 섹션(요약·안정성·현금·동종사)의 패널은 카드 period가 q여도 연간으로 받는다. agent(#454)도 같은 규칙
const ANNUAL_ONLY = new Set<SpecKind>(["kpis", "stab_ratios", "bs_le", "cf_act", "capex_combo", "peer_opm"]);

export interface SpecParams { company: string; period: "y" | "q"; basis: "consolidated" | "separate"; unit: "eok" | "bil" | "tril" }
export const specRequest = (kind: SpecKind, p: SpecParams) =>
  ({ kind, company: p.company, period: ANNUAL_ONLY.has(kind) ? "y" as const : p.period, basis: p.basis, unit: p.unit });

/** 패널 ID → 받은 스펙. "loading"·"error"는 요청 상태. 반응형이라 패널이 받는 즉시 다시 그린다 */
export type SpecState = ChartSpec | "loading" | "error";
const SPECS = reactive(new Map<string, SpecState>());
let generation = 0;  // 비운 뒤 늦게 도착한 이전 응답을 버린다

export const useServerSpecs = () => FILING_SYNC_MODE === "server";
export const specOf = (id: string): SpecState | undefined => SPECS.get(id);

/** 서버 모드에서 패널 스펙을 한 번 받는다. 이미 받았거나 받는 중이면 다시 부르지 않는다. 실패해도 로컬 계산으로 되돌아가지 않는다 */
// 받는 중인 요청. 근거 수집처럼 결과를 기다려야 하는 쪽이 같은 요청을 기다린다
const PENDING = new Map<string, Promise<void>>();
export function ensureChartSpec(id: string, kind: SpecKind, p: SpecParams): Promise<void> {
  if (!useServerSpecs()) return Promise.resolve();
  if (SPECS.has(id)) return PENDING.get(id) ?? Promise.resolve();
  const g = generation;
  SPECS.set(id, "loading");
  const run = fetchChartSpec(specRequest(kind, p)).then(
    (spec) => { if (g === generation) SPECS.set(id, spec); },
    () => { if (g === generation) SPECS.set(id, "error"); },
  ).finally(() => { if (PENDING.get(id) === run) PENDING.delete(id); });
  PENDING.set(id, run);
  return run;
}

/** 실패한 패널만 다시 요청한다(다시 시도). 받은 스펙·받는 중인 요청은 그대로 둔다 */
export function retryChartSpec(id: string, kind: SpecKind, p: SpecParams): Promise<void> {
  if (SPECS.get(id) === "error") SPECS.delete(id);
  return ensureChartSpec(id, kind, p);
}

/** 로그인 사용자·데이터 판이 바뀌면 받은 스펙을 비운다 */
export function resetChartSpecs() { generation++; SPECS.clear(); PENDING.clear(); }
