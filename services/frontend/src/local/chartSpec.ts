// 공통 시각화 스펙 ChartSpec v1 (docs/ai/visualization.md 3장, 정본 services/retrieval/viz/spec.py). 화면 HTTP는 camelCase
// 서버 모드에서 둘러보기 9종 패널은 POST /api/v1/dashboard/charts(#452)로 받은 스펙을 그대로 그린다. 숫자는 서버가 계산한다
import { reactive } from "vue";
import { FILING_SYNC_MODE } from "../sync/config";
import { fetchChartSpec, type ChartSpecRequest } from "../sync/http";
import { SyncError } from "../sync/outbox";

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
export const specRequest = (kind: SpecKind, p: SpecParams, analysisId?: number): ChartSpecRequest => ({
  kind,
  company: p.company,
  period: ANNUAL_ONLY.has(kind) ? "y" as const : p.period,
  basis: p.basis,
  unit: p.unit,
  ...(analysisId !== undefined ? { analysisId } : {}),
});

/** 패널 ID → 받은 스펙. "loading"·"error"는 요청 상태. 반응형이라 패널이 받는 즉시 다시 그린다 */
export type SpecState = ChartSpec | "loading" | "error";
const SPECS = reactive(new Map<string, SpecState>());
let generation = 0;  // 비운 뒤 늦게 도착한 이전 응답을 버린다

/** 분석 당시 차트(#483) 오류 코드 → 화면 문구 매핑. #482 오류 코드 확정 시 이 테이블만 맞추면 된다 */
export const ANALYSIS_CHART_ERROR_MESSAGES: Record<string, string> = {
  A002: "로그인이 필요합니다. 다시 로그인해 주세요.",
  A003: "로그인이 만료되었습니다. 다시 로그인해 주세요.",
  A004: "이 분석의 근거 차트를 볼 권한이 없습니다.",
  K001: "이 캔버스와 분석 결과를 볼 권한이 없습니다.",
  C001: "차트 요청 형식이 올바르지 않습니다.",
  C002: "해당 분석 결과를 찾을 수 없습니다.",
  F001: "분석 당시 데이터 판을 더 이상 열 수 없습니다.",
  F002: "분석 당시 재무 자료를 불러올 수 없습니다. 잠시 후 다시 시도해 주세요.",
  // 아래 두 코드는 #482 계약 확정 전 가정 코드(dataVersionId 없음 / 이전 판 파일 열기 불가)
  F003: "이 분석에는 저장된 데이터 판 정보가 없어 당시 차트를 보여 줄 수 없습니다.",
  F004: "분석 당시 데이터 판 파일을 열 수 없습니다.",
};

export interface AnalysisSpecError {
  code: string | null;
  httpStatus: number;
  message: string;
  retryable: boolean;
}

export type AnalysisSpecState =
  | { status: "loading" }
  | { status: "ok"; spec: ChartSpec }
  | ({ status: "error" } & AnalysisSpecError);

/** 분석 당시 차트 요청 실패를 화면 문구와 재시도 가능 여부로 바꾼다. 실패 시 최신 값으로 폴백하지 않는다 */
export function toAnalysisChartError(err: unknown): AnalysisSpecError {
  if (err instanceof SyncError) {
    if (err.status === 0) {
      return { code: null, httpStatus: 0, message: "서버에 연결할 수 없습니다. 잠시 후 다시 시도해 주세요.", retryable: true };
    }
    const mapped = err.code ? ANALYSIS_CHART_ERROR_MESSAGES[err.code] : undefined;
    if (mapped) {
      const retryable = err.code === "F002" || err.status >= 500;
      return { code: err.code, httpStatus: err.status, message: mapped, retryable };
    }
    const serverMsg = err.message?.trim();
    if (err.status === 401) {
      return { code: err.code, httpStatus: err.status, message: "로그인이 만료되었습니다. 다시 로그인해 주세요.", retryable: false };
    }
    if (err.status === 403) {
      return { code: err.code, httpStatus: err.status, message: serverMsg || "이 분석의 근거 차트를 볼 권한이 없습니다.", retryable: false };
    }
    if (err.status === 404) {
      return { code: err.code, httpStatus: err.status, message: serverMsg || "해당 분석 결과를 찾을 수 없습니다.", retryable: false };
    }
    if (err.status === 409) {
      return { code: err.code, httpStatus: err.status, message: serverMsg || "이 분석에는 저장된 데이터 판 정보가 없어 당시 차트를 보여 줄 수 없습니다.", retryable: false };
    }
    if (err.status === 410) {
      return { code: err.code, httpStatus: err.status, message: serverMsg || "분석 당시 데이터 판을 더 이상 열 수 없습니다.", retryable: false };
    }
    if (err.status >= 500) {
      return { code: err.code, httpStatus: err.status, message: serverMsg || "분석 당시 재무 자료를 불러올 수 없습니다. 잠시 후 다시 시도해 주세요.", retryable: true };
    }
    return { code: err.code, httpStatus: err.status, message: serverMsg || "분석 당시 차트를 불러오지 못했습니다.", retryable: false };
  }
  const msg = err instanceof Error && err.message.trim() ? err.message.trim() : "분석 당시 차트를 불러오지 못했습니다.";
  return { code: null, httpStatus: -1, message: msg, retryable: true };
}

/** 분석 당시 차트 캐시: 최신 차트(SPECS)와 저장소·키를 완전히 분리해 서로 덮어쓰지 않는다 */
const ANALYSIS_SPECS = reactive(new Map<string, AnalysisSpecState>());
const ANALYSIS_PENDING = new Map<string, Promise<void>>();
export const analysisSpecKey = (analysisId: number, panelId: string) => `${analysisId}:${panelId}`;
export const analysisSpecOf = (analysisId: number, panelId: string): AnalysisSpecState | undefined =>
  ANALYSIS_SPECS.get(analysisSpecKey(analysisId, panelId));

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

/** 분석 당시 판·기준 시점의 ChartSpec을 요청한다(#483). 최신 차트 캐시(SPECS)와 키·맵을 분리하며 실패 시 최신 값으로 폴백하지 않는다 */
export function ensureAnalysisChartSpec(analysisId: number, panelId: string, kind: SpecKind, p: SpecParams): Promise<void> {
  if (!useServerSpecs()) return Promise.resolve();
  const key = analysisSpecKey(analysisId, panelId);
  if (ANALYSIS_SPECS.has(key)) return ANALYSIS_PENDING.get(key) ?? Promise.resolve();
  const g = generation;
  ANALYSIS_SPECS.set(key, { status: "loading" });
  const run = fetchChartSpec(specRequest(kind, p, analysisId)).then(
    (spec) => { if (g === generation) ANALYSIS_SPECS.set(key, { status: "ok", spec }); },
    (err) => { if (g === generation) ANALYSIS_SPECS.set(key, { status: "error", ...toAnalysisChartError(err) }); },
  ).finally(() => { if (ANALYSIS_PENDING.get(key) === run) ANALYSIS_PENDING.delete(key); });
  ANALYSIS_PENDING.set(key, run);
  return run;
}

/** 실패한 분석 당시 차트만 다시 요청한다 */
export function retryAnalysisChartSpec(analysisId: number, panelId: string, kind: SpecKind, p: SpecParams): Promise<void> {
  const key = analysisSpecKey(analysisId, panelId);
  if (ANALYSIS_SPECS.get(key)?.status === "error") ANALYSIS_SPECS.delete(key);
  return ensureAnalysisChartSpec(analysisId, panelId, kind, p);
}

/** 로그인 사용자·데이터 판이 바뀌면 받은 스펙(최신·분석 당시 모두)을 비운다 */
export function resetChartSpecs() {
  generation++;
  SPECS.clear();
  PENDING.clear();
  ANALYSIS_SPECS.clear();
  ANALYSIS_PENDING.clear();
}
