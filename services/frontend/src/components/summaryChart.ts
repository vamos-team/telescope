// AI 정리 카드 안의 차트(#628): 공통 시각화 스펙(ChartSpec v1, docs/ai/visualization.md)을 대시보드 카드와 같은 변환으로 그린다.
// 숫자는 서버(build_chart)가 계산한 값 그대로다. 화면은 표시 자릿수만 정한다.
import type { ChartSpec } from "../local/chartSpec";
import { specTitle, specToChart, type Chart } from "../local/dashboard";

/** 정리 카드 안 차트의 그림 폭(SVG 좌표). 대시보드 카드(560~640)보다 좁다 */
const CARD_CHART_W = 420;

export interface SummaryChartView { title: string; sub: string; unit: string; legend: [string, string][]; chart: Chart }

/**
 * 스펙을 SvgChart가 그릴 모양으로 바꾼다. 그릴 값이 없거나 SvgChart가 그리지 않는 종류(지표 타일)면 null(아무것도 그리지 않음).
 */
export function summaryChartView(spec: ChartSpec): SummaryChartView | null {
  let chart: Chart;
  try { chart = specToChart(spec); } catch { return null; }  // 계약과 다른 모양의 스펙
  if (!chart) return null;
  const has = (xs: { v: number[] }[]) => xs.some((s) => s.v.some(Number.isFinite));
  let legend: [string, string][] = [], unit = spec.unitLabel;
  if (chart.type === "bars" || chart.type === "lines") {
    if (!has(chart.series)) return null;
    if (chart.series.length > 1) legend = chart.series.map((s) => [s.name, s.c]);
    if (spec.series.every((s) => s.format === "percent")) unit = "%";
  } else if (chart.type === "combo") {
    if (!has(chart.bars) && !has(chart.lines)) return null;
    legend = [...chart.bars, ...chart.lines].map((s) => [s.name, s.c]);
    unit = [chart.leftUnit, chart.rightUnit].filter(Boolean).join(" · ") || unit;
  } else if (chart.type === "hbars") {
    if (!chart.items.some((it) => Number.isFinite(it.v)) || chart.max <= 0) return null;
    unit = "%";
  } else return null;
  // 카드 폭(380)에 맞춰 그림 폭을 줄여 축 글자가 읽히게 한다(값은 그대로)
  if (chart.type !== "hbars") chart.W = Math.min(chart.W ?? CARD_CHART_W, CARD_CHART_W);
  return { title: specTitle(spec), sub: spec.subtitle, unit, legend, chart };
}
