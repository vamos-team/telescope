<script setup lang="ts">
// 검토 결과 대시보드 근거([dash:패널#계열@기간])의 분석 당시 차트 미리보기 창(#483).
// 캔버스 카드는 실시간 최신 값으로 유지하고, 이 창에서는 분석 당시 판·기준 시점으로 계산된 차트를 보여 준다.
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import {
  analysisSpecOf,
  clearScopeMismatchSpec,
  ensureAnalysisChartSpec,
  isSpecKind,
  retryAnalysisChartSpec,
  useServerSpecs,
  type AnalysisSpecState,
  type ChartSpec,
} from "../local/chartSpec";
import { formatAmount } from "../local/dart";
import {
  com,
  panelOf,
  parseV2PanelId,
  specTitle,
  specToChart,
  type Chart,
  type Series,
} from "../local/dashboard";
import SvgChart from "./dash/SvgChart.vue";

export interface DashPreviewTarget {
  cite: string;
  panel: string;
  series: string | null;
  period: string | null;
  analysisId: number | null;
  asOfDate: string | null;
  quarter: string | null;
}

const props = defineProps<{
  target: DashPreviewTarget;
  liveCardId?: string | null;
}>();
const emit = defineEmits<{ close: []; jump: [cardId: string] }>();

const dialogRef = ref<HTMLElement | null>(null);
const closeBtnRef = ref<HTMLButtonElement | null>(null);
let previousFocus: HTMLElement | null = null;

const parsed = computed(() => parseV2PanelId(props.target.panel));
const serverMode = computed(() => useServerSpecs());
const specKind = computed(() => (parsed.value && isSpecKind(parsed.value.kind) ? parsed.value.kind : null));

watch(
  () => [serverMode.value, props.target.analysisId, props.target.panel, props.target.asOfDate, specKind.value] as const,
  ([isServer, analysisId, panel, asOfDate, kind]) => {
    if (!isServer || !parsed.value || !kind || analysisId === null) return;
    void ensureAnalysisChartSpec(analysisId, panel, kind, parsed.value.params, asOfDate);
  },
  { immediate: true },
);

const serverState = computed<AnalysisSpecState | null>(() => {
  if (!serverMode.value) return null;
  if (!parsed.value || !specKind.value) {
    return {
      status: "error",
      code: null,
      httpStatus: 0,
      message: "이 패널은 분석 당시 차트 조회를 지원하지 않습니다.",
      retryable: false,
    };
  }
  if (props.target.analysisId === null) {
    return {
      status: "error",
      code: null,
      httpStatus: 0,
      message: "분석 ID가 없어 분석 당시 차트를 불러올 수 없습니다.",
      retryable: false,
    };
  }
  const state = analysisSpecOf(props.target.analysisId, props.target.panel) ?? { status: "loading" as const };
  // 캐시에 외부 경로로 들어온 응답이라도 기준 시점이 없거나 다르면 화면에 표시하지 않는다
  if (state.status === "ok") {
    const resAsOf = state.spec.asOfDate;
    if (!resAsOf || (props.target.asOfDate && resAsOf !== props.target.asOfDate)) {
      return {
        status: "error",
        code: null,
        httpStatus: 0,
        message: "분석 당시 차트를 확인할 수 없습니다.",
        retryable: false,
      };
    }
  }
  return state;
});

const spec = computed<ChartSpec | null>(() =>
  serverState.value?.status === "ok" ? serverState.value.spec : null,
);

const localPanel = computed(() => (!serverMode.value ? panelOf(props.target.panel) : undefined));

const chart = computed<Chart | null>(() => {
  if (serverMode.value) return spec.value ? specToChart(spec.value) : null;
  return localPanel.value?.chart() ?? null;
});

const title = computed(() => {
  if (spec.value) return specTitle(spec.value);
  if (localPanel.value) return localPanel.value.title;
  return panelOf(props.target.panel)?.title ?? props.target.panel;
});

const subtitle = computed(() => {
  if (spec.value) return spec.value.subtitle;
  if (localPanel.value) return localPanel.value.sub;
  return "";
});

// 분석의 기준 시점이 없을 때 페이지 분기(cv.pageQuarter)로 대신 표시하지 않는다
const asOfLabel = computed(() => spec.value?.asOfDate ?? props.target.asOfDate ?? null);
const dataVersionId = computed(() => spec.value?.dataset?.dataVersionId ?? null);
const missingCount = computed(() => spec.value?.missingCount ?? 0);

const highlight = computed(() => ({
  series: props.target.series,
  period: props.target.period,
}));

const legend = computed<[string, string][]>(() => {
  const x = chart.value;
  if (!x) return [];
  if (x.type === "bars" || x.type === "lines" || x.type === "stack") {
    return x.series.length > 1 ? x.series.map((s: Series): [string, string] => [s.name, s.c]) : [];
  }
  if (x.type === "combo") {
    return [
      ...x.bars.map((s: Series): [string, string] => [s.name, s.c]),
      ...x.lines.map((s: Series): [string, string] => [s.name, s.c]),
    ];
  }
  return [];
});

const legendUnit = computed(() => {
  const x = chart.value;
  if (!x) return "";
  if (x.type === "combo") return [x.leftUnit, x.rightUnit].filter(Boolean).join(" · ");
  if (spec.value) return spec.value.series.every((s) => s.format === "percent") ? "%" : spec.value.unitLabel;
  return localPanel.value?.unit ?? "";
});

function hasChartData(x: Chart): boolean {
  switch (x.type) {
    case "bars":
    case "lines":
      return x.series.some((s) => s.v.some(Number.isFinite));
    case "stack":
      return x.labels.some((_, i) => {
        const t = x.series.reduce((a, s) => a + s.v[i], 0);
        return Number.isFinite(t) && (!x.norm || t > 0);
      });
    case "combo":
      return x.bars.some((s) => s.v.some(Number.isFinite));
    case "donut":
      return x.items.some(([, v]) => Number.isFinite(v) && v > 0);
    case "waterfall":
      return x.steps.length > 0 && x.steps.every(([, v]) => Number.isFinite(v));
    case "scatter":
      return x.points.some((pt) => Number.isFinite(pt.x) && Number.isFinite(pt.y) && Number.isFinite(pt.r) && pt.r >= 0);
    case "hbars":
      return x.items.some((it) => Number.isFinite(it.v)) && x.max > 0;
    case "treemap":
      return x.items.some(([, v]) => Number.isFinite(v) && v > 0);
    default:
      return true;
  }
}

const yoy = (v: number[], pctRow?: boolean) =>
  v.map((x, i) => (!i || Number.isNaN(x) || Number.isNaN(v[i - 1]) ? null : (pctRow ? x - v[i - 1] : (x / v[i - 1] - 1) * 100)));

const fmtCell = (x: number | string, rowUnit?: string, colUnit?: string, tableFmt?: (v: number) => string) => {
  if (typeof x !== "number") return x;
  if (!Number.isFinite(x)) return "—";
  const u = colUnit || rowUnit;
  if (u === "%") return x.toFixed(1) + "%";
  if (u === "배") return x.toFixed(2) + "배";
  return tableFmt ? tableFmt(x) : com(x);
};

function formatSpecVal(v: number | null, format: "amount" | "percent", unitLabel: string, unit: ChartSpec["unit"]): string {
  if (v === null || !Number.isFinite(v)) return "—";
  if (format === "percent") return `${v.toFixed(1)}%`;
  const num = formatAmount(v, unit);
  return unitLabel ? `${num}${unitLabel}` : num;
}

const citedValue = computed<string | null>(() => {
  const seriesName = props.target.series;
  const periodLabel = props.target.period;
  if (!seriesName) return null;
  if (spec.value) {
    if (!periodLabel) return null;
    const s = spec.value.series.find((x) => x.name === seriesName);
    if (!s) return null;
    const idx = spec.value.labels.indexOf(periodLabel);
    if (idx < 0) return null;
    return formatSpecVal(s.points[idx]?.value ?? null, s.format, spec.value.unitLabel, spec.value.unit);
  }
  const c = chart.value;
  if (!c) return null;
  if (c.type === "donut") {
    const valid = c.items.filter(([, v]) => Number.isFinite(v) && v > 0);
    const tot = valid.reduce((a, x) => a + x[1], 0);
    const hit = valid.find(([n]) => n === seriesName);
    if (hit && tot > 0) {
      const f = c.fmt ?? com;
      return `${f(hit[1])} (${((hit[1] / tot) * 100).toFixed(1)}%)`;
    }
    return null;
  }
  if (!periodLabel) return null;
  if (c.type === "bars" || c.type === "lines" || c.type === "stack") {
    const s = c.series.find((x) => x.name === seriesName);
    const idx = c.labels.indexOf(periodLabel);
    if (s && idx >= 0) {
      const v = s.v[idx];
      return Number.isFinite(v) ? (c.fmt ? c.fmt(v) : com(v)) : "—";
    }
  } else if (c.type === "combo") {
    const idx = c.labels.indexOf(periodLabel);
    if (idx >= 0) {
      const b = c.bars.find((x) => x.name === seriesName);
      if (b) return Number.isFinite(b.v[idx]) ? (c.leftFmt ? c.leftFmt(b.v[idx]) : com(b.v[idx])) : "—";
      const l = c.lines.find((x) => x.name === seriesName);
      if (l) {
        const f = l.left ? (c.leftFmt ?? com) : (c.rightFmt ?? ((n: number) => `${n.toFixed(1)}%`));
        return Number.isFinite(l.v[idx]) ? f(l.v[idx]) : "—";
      }
    }
  } else if (c.type === "hbars") {
    if (!c.label || c.label === periodLabel) {
      const it = c.items.find((x) => x.n === seriesName);
      if (it) return Number.isFinite(it.v) ? c.fmt(it.v) : "—";
    }
  } else if (c.type === "kpis") {
    const it = c.items.find((x) => x.l === seriesName);
    const idx = c.labels ? c.labels.indexOf(periodLabel) : -1;
    if (it && idx >= 0) {
      const v = it.s[idx];
      return Number.isFinite(v) ? (it.unit === "%" ? `${v.toFixed(1)}%` : `${com(v)}${it.unit}`) : "—";
    }
  } else if (c.type === "heat") {
    const r = c.rows.find((x) => x.n === seriesName);
    const idx = c.cols.indexOf(periodLabel);
    if (r && idx >= 0) {
      const v = r.v[idx];
      return Number.isFinite(v) ? (r.pct ? `${v.toFixed(1)}%` : (c.fmt ? c.fmt(v) : com(v))) : "—";
    }
  } else if (c.type === "table") {
    const r = c.rows.find((x) => x.n === seriesName);
    const idx = c.cols.indexOf(periodLabel);
    if (r && idx >= 0) {
      return fmtCell(r.v[idx], r.unit, c.metrics?.[idx]?.unit, c.fmt);
    }
  }
  return null;
});

function kpiSpark(v: number[], labels?: string[]) {
  const valid = v.filter((x) => !Number.isNaN(x));
  if (!valid.length) return { line: "", end: null as number[] | null, cited: null as number[] | null };
  const w = 72, h = 34, mn = Math.min(...valid), mx = Math.max(...valid);
  const coords = v.map((x, i) =>
    Number.isNaN(x) ? null : [i * (w - 6) / Math.max(1, v.length - 1) + 3, h - 4 - (x - mn) / ((mx - mn) || 1) * (h - 8)],
  );
  const pts = coords.filter((q): q is number[] => q !== null);
  const citedIdx = labels && props.target.period ? labels.indexOf(props.target.period) : -1;
  return {
    line: pts.map((q) => q.join(",")).join(" "),
    end: pts[pts.length - 1] ?? null,
    cited: citedIdx >= 0 ? coords[citedIdx] : null,
  };
}

const kpiItems = computed(() => {
  const x = chart.value;
  if (!x || x.type !== "kpis") return [];
  return x.items.map((k) => ({ ...k, spark: kpiSpark(k.s, x.labels) }));
});

function retry() {
  if (!parsed.value || !specKind.value || props.target.analysisId === null) return;
  void retryAnalysisChartSpec(props.target.analysisId, props.target.panel, specKind.value, parsed.value.params, props.target.asOfDate);
}

function close() {
  const prev = previousFocus;
  previousFocus = null;
  emit("close");
  if (prev && prev.isConnected) nextTick(() => prev.focus());
}

function jump(cardId: string) {
  previousFocus = null;
  emit("jump", cardId);
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === "Escape") {
    e.preventDefault();
    close();
    return;
  }
  if (e.key === "Tab" && dialogRef.value) {
    const focusables = [...dialogRef.value.querySelectorAll<HTMLElement>(
      'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
    )];
    if (!focusables.length) return;
    const first = focusables[0];
    const last = focusables[focusables.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  }
}

onMounted(() => {
  previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  window.addEventListener("keydown", onKeydown);
  void nextTick(() => closeBtnRef.value?.focus());
});
onUnmounted(() => {
  window.removeEventListener("keydown", onKeydown);
  if (props.target.analysisId !== null) {
    clearScopeMismatchSpec(props.target.analysisId, props.target.panel);
  }
});
</script>

<template>
  <div class="scrim top dpv-scrim" @click.self="close">
    <section ref="dialogRef" class="share dpv" role="dialog" aria-modal="true" aria-label="분석 당시 근거 차트">
      <header class="dpv-head">
        <div class="dpv-title-wrap">
          <div class="dpv-badges">
            <template v-if="serverMode">
              <span class="dpv-badge">분석 당시 값</span>
              <span v-if="asOfLabel" class="dpv-meta">기준 시점 {{ asOfLabel }}</span>
              <span v-if="dataVersionId !== null" class="dpv-meta">데이터 판 #{{ dataVersionId }}</span>
            </template>
            <span v-else class="dpv-badge">현재 로컬 값</span>
          </div>
          <h2>{{ title }}</h2>
          <p v-if="subtitle" class="dpv-sub">{{ subtitle }}</p>
        </div>
        <button ref="closeBtnRef" type="button" class="x" aria-label="닫기" @click="close">✕</button>
      </header>

      <div v-if="target.series || target.period" class="dpv-cite-bar">
        <span class="dpv-cite-lab">인용 근거</span>
        <strong v-if="target.series">{{ target.series }}</strong>
        <span v-if="target.period" class="dpv-cite-period">{{ target.period }}</span>
        <span v-if="citedValue !== null" class="dpv-cite-val">{{ citedValue }}</span>
      </div>

      <div class="dpv-body">
        <p v-if="serverState?.status === 'loading'" class="cap empty-chart">분석 당시 차트를 불러오는 중입니다.</p>
        <div v-else-if="serverState?.status === 'error'" class="dpv-error" role="alert">
          <p class="dpv-error-msg">{{ serverState.message }}</p>
          <p class="dpv-error-note">최신 값으로 대신 표시하지 않습니다.</p>
          <button v-if="serverState.retryable" type="button" class="line dpv-retry" @click="retry">다시 시도</button>
        </div>
        <div v-else-if="!chart" class="dpv-error" role="alert">
          <p class="dpv-error-msg">해당 대시보드 패널을 찾을 수 없습니다.</p>
        </div>
        <div v-else class="dpanel">
          <div v-if="legend.length" class="dleg">
            <span v-for="[n, col] in legend" :key="n" :class="{ hl: target.series === n }">
              <i :style="{ background: `var(${col})` }" />{{ n }}
            </span>
            <small>{{ legendUnit }}</small>
          </div>

          <div v-if="chart.type === 'kpis'" class="dkpis">
            <div v-for="k in kpiItems" :key="k.l" class="dkpi" :class="{ cited: target.series === k.l }">
              <div class="l">
                {{ k.l }}
                <svg v-if="k.spark.end" viewBox="0 0 72 34" aria-hidden="true">
                  <polyline :points="k.spark.line" class="sp" />
                  <circle :cx="k.spark.end[0]" :cy="k.spark.end[1]" r="3" class="spd" />
                  <circle
                    v-if="target.series === k.l && k.spark.cited"
                    :cx="k.spark.cited[0]"
                    :cy="k.spark.cited[1]"
                    r="4.5"
                    class="spc"
                  />
                </svg>
              </div>
              <div class="v">{{ k.v }}</div>
              <div class="d" :title="k.d">{{ k.d }}</div>
              <div v-if="target.series === k.l && target.period && citedValue !== null" class="dpv-kpi-hit">
                {{ target.period }} · {{ citedValue }}
              </div>
              <span class="tag">{{ k.tag }}</span>
            </div>
          </div>

          <div v-else-if="chart.type === 'heat'" class="tbl">
            <table class="heat">
              <thead><tr><th /><th v-for="y in chart.cols" :key="y" :class="{ 'cited-col': target.period === y }">{{ y }}</th></tr></thead>
              <tbody>
                <tr v-for="r in chart.rows" :key="r.n">
                  <td>{{ r.n }}</td>
                  <td
                    v-for="(x, i) in r.v"
                    :key="i"
                    :class="{ 'cited-cell': target.series === r.n && target.period === chart.cols[i] }"
                  >
                    <span
                      class="cell"
                      :style="{ background: `color-mix(in srgb,var(--s1) ${Math.round(Math.min(Math.abs(yoy(r.base ?? r.v, r.pct)[i] ?? 0) / 30, 1) * 38)}%,transparent)` }"
                    >
                      {{ Number.isNaN(x) ? "—" : r.pct ? x.toFixed(1) + "%" : (chart.fmt ? chart.fmt(x) : com(x)) }}
                      <small v-if="yoy(r.base ?? r.v, r.pct)[i] === null">&nbsp;</small>
                      <small v-else>{{ yoy(r.base ?? r.v, r.pct)[i]! >= 0 ? "▲" : "▼" }} {{ Math.abs(yoy(r.base ?? r.v, r.pct)[i]!).toFixed(1) }}{{ r.pct ? "%p" : "%" }}</small>
                    </span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <div v-else-if="chart.type === 'table'" class="tbl">
            <table class="ftbl">
              <thead><tr><th>{{ chart.hl }}</th><th v-for="h in chart.cols" :key="h" class="n" :class="{ 'cited-col': target.period === h }">{{ h }}</th></tr></thead>
              <tbody>
                <tr v-for="r in chart.rows" :key="r.n" :class="{ b: r.b }">
                  <td>{{ r.n }}</td>
                  <td
                    v-for="(x, i) in r.v"
                    :key="i"
                    class="n"
                    :class="{ 'cited-cell': target.series === r.n && target.period === chart.cols[i] }"
                  >
                    {{ fmtCell(x, r.unit, chart.metrics?.[i]?.unit, chart.fmt) }}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <SvgChart v-else-if="hasChartData(chart)" :chart="chart" :highlight="highlight" />
          <p v-else class="cap empty-chart">분석 당시 기준 시점에 표시할 공시 데이터가 없습니다.</p>

          <div v-if="missingCount" class="cap miss">값 {{ missingCount }}개 없음 · 적재 자료에 없거나 계정 대응이 없는 칸은 비워 둠</div>
        </div>
      </div>

      <footer class="dpv-foot">
        <span class="dpv-foot-note">
          {{ liveCardId ? "캔버스 카드는 최신 값으로 유지됩니다." : "현재 캔버스에 이 카드가 없거나 삭제되었습니다." }}
        </span>
        <div class="dpv-foot-actions">
          <button v-if="liveCardId" type="button" class="line" @click="jump(liveCardId)">현재 카드로 이동</button>
          <button type="button" class="primary" @click="close">닫기</button>
        </div>
      </footer>
    </section>
  </div>
</template>
