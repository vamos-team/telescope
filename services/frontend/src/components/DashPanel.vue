<script setup lang="ts">
import { displayQuarter } from "../local/period";
// 대시보드 패널 본문 하나 (자료 검색 화면과 캔버스 대시보드 카드가 함께 씀). 패널 정의는 local/dashboard.ts
import { computed, watchEffect } from "vue";
import { finVersion } from "../local/dart";
import { ensurePanelSpec, retryPanelSpec, panelOf, parseV2PanelId, com, missingOf, noTableCountOf, type Chart, type Series } from "../local/dashboard";
import SvgChart from "./dash/SvgChart.vue";
import SkeletonBlock from "./SkeletonBlock.vue";

const props = defineProps<{ panel: string; compact?: boolean }>();
watchEffect(() => ensurePanelSpec(props.panel));  // 서버 모드 9종 패널은 ChartSpec을 받아 그린다
const p = computed(() => { void finVersion.value; return panelOf(props.panel); });
const c = computed(() => { void finVersion.value; return p.value?.chart(); });
const miss = computed(() => { void finVersion.value; return p.value ? missingOf(p.value) : 0; });
const noTable = computed(() => { void finVersion.value; return p.value ? noTableCountOf(p.value.id) : 0; });
const legend = computed(() => { const x = c.value; if (!x) return [];
  if (x.type === "bars" || x.type === "lines" || x.type === "stack") return x.series.length > 1 ? x.series.map((s: Series) => [s.name, s.c]) : [];
  if (x.type === "combo") return [...x.bars.map((s: Series) => [s.name, s.c]), ...x.lines.map((s: Series) => [s.name, s.c])];
  if (x.type === "waterfall") return p.value!.id.startsWith("v2:cash_bridge:") || p.value!.id === "cash_bridge" ? [["기초·기말 현금", "--s1"], ["유출", "--s2"], ["유입", "--s3"]] : [["영업이익", "--s1"], ["감소 요인", "--s2"], ["증가 요인", "--s3"]];
  if (x.type === "treemap") return x.items.slice(0, 3).map(([n], i) => [n, x.colors[i]]).concat([["그 밖", x.colors[3]]]);
  return []; });
const legendUnit = computed(() => {
  const x = c.value;
  if (!x || !p.value) return "";
  if (x.type === "combo") return [x.leftUnit, x.rightUnit].filter(Boolean).join(" · ") || p.value.unit;
  return p.value.unit;
});
function hasChartData(x: Chart): boolean {
  switch (x.type) {
    case "bars": case "lines": return x.series.some((s) => s.v.some(Number.isFinite));
    // 누적 막대는 SvgChart처럼 열마다 모든 계열 합계를 본다: 합계가 유한한 열이 하나라도 있어야 그림(구성비는 합계가 양수여야 함)
    case "stack": return x.labels.some((_, i) => { const t = x.series.reduce((a, s) => a + s.v[i], 0); return Number.isFinite(t) && (!x.norm || t > 0); });
    case "combo": return x.bars.some((s) => s.v.some(Number.isFinite));
    case "donut": return x.items.some(([, v]) => Number.isFinite(v) && v > 0);
    case "waterfall": return x.steps.length > 0 && x.steps.every(([, v]) => Number.isFinite(v));
    case "scatter": return x.points.some((pt) => Number.isFinite(pt.x) && Number.isFinite(pt.y) && Number.isFinite(pt.r) && pt.r >= 0);
    case "hbars": return x.items.some((it) => Number.isFinite(it.v)) && x.max > 0;
    case "treemap": return x.items.some(([, v]) => Number.isFinite(v) && v > 0);
    default: return true;
  }
}
// 히트맵: 전년 대비 증감(비율 행은 %p). 셀 농도 = 변화폭(30% 이상 최대)
const yoy = (v: number[], pctRow?: boolean) => v.map((x, i) => (!i || Number.isNaN(x) || Number.isNaN(v[i - 1]) ? null : (pctRow ? x - v[i - 1] : (x / v[i - 1] - 1) * 100)));
function spark(v: number[]) {
  const valid = v.filter((x) => !Number.isNaN(x));
  if (!valid.length) return { line: "", end: null as number[] | null };
  const w = 72, h = 34, mn = Math.min(...valid), mx = Math.max(...valid);
  const pts = v.map((x, i) => Number.isNaN(x) ? null : [i * (w - 6) / Math.max(1, v.length - 1) + 3, h - 4 - (x - mn) / ((mx - mn) || 1) * (h - 8)]).filter((q): q is number[] => q !== null);
  return { line: pts.map((q) => q.join(",")).join(" "), end: pts[pts.length - 1] ?? null };
}
const fmtCell = (x: number | string, rowUnit?: string, colUnit?: string, tableFmt?: (v: number) => string) => {
  if (typeof x !== "number") return x;
  if (!Number.isFinite(x)) return "—";
  const u = colUnit || rowUnit;
  if (u === "%") return x.toFixed(1) + "%";
  if (u === "배") return x.toFixed(2) + "배";
  return tableFmt ? tableFmt(x) : com(x);
};
</script>

<template>
  <div v-if="p && c" class="dpanel" :data-company="parseV2PanelId(panel)?.params.company">
    <div v-if="legend.length" class="dleg"><span v-for="[n, col] in legend" :key="n"><i :style="{ background: `var(${col})` }" />{{ n }}</span><small>{{ legendUnit }}</small></div>

    <div v-if="c.type === 'kpis'" class="dkpis">
      <div v-for="k in c.items" :key="k.l" class="dkpi"><div class="l">{{ k.l }}
        <svg v-if="spark(k.s).end" viewBox="0 0 72 34" aria-hidden="true"><polyline :points="spark(k.s).line" class="sp" /><circle :cx="spark(k.s).end![0]" :cy="spark(k.s).end![1]" r="3" class="spd" /></svg></div>
        <div class="v">{{ k.v }}</div><div class="d" :title="k.d">{{ k.d }}</div><span class="tag">{{ displayQuarter(k.tag) }}</span></div>
    </div>

    <div v-else-if="c.type === 'heat'" class="tbl"><table class="heat">
      <thead><tr><th /><th v-for="y in c.cols" :key="y">{{ displayQuarter(y) }}</th></tr></thead>
      <tbody><tr v-for="r in c.rows" :key="r.n"><td>{{ r.n }}</td>
        <td v-for="(x, i) in r.v" :key="i"><span class="cell" :style="{ background: `color-mix(in srgb,var(--s1) ${Math.round(Math.min(Math.abs(yoy(r.base ?? r.v, r.pct)[i] ?? 0) / 30, 1) * 38)}%,transparent)` }">
          {{ Number.isNaN(x) ? "—" : r.pct ? x.toFixed(1) + "%" : (c.fmt ? c.fmt(x) : com(x)) }}<small v-if="yoy(r.base ?? r.v, r.pct)[i] === null">&nbsp;</small>
          <small v-else>{{ yoy(r.base ?? r.v, r.pct)[i]! >= 0 ? "▲" : "▼" }} {{ Math.abs(yoy(r.base ?? r.v, r.pct)[i]!).toFixed(1) }}{{ r.pct ? "%p" : "%" }}</small></span></td></tr></tbody>
    </table></div>

    <div v-else-if="c.type === 'table'" class="tbl"><table class="ftbl">
      <thead><tr><th>{{ c.hl }}</th><th v-for="h in c.cols" :key="h" class="n">{{ displayQuarter(h) }}</th></tr></thead>
      <tbody><tr v-for="r in c.rows" :key="r.n" :class="{ b: r.b }"><td>{{ r.n }}</td><td v-for="(x, i) in r.v" :key="i" class="n">{{ fmtCell(x, r.unit, c.metrics?.[i]?.unit, c.fmt) }}</td></tr></tbody>
    </table></div>

    <div v-else-if="p.state?.() === 'loading'" class="dskel" aria-busy="true" role="status" aria-label="차트를 불러오는 중">
      <div class="dskel-leg" aria-hidden="true">
        <SkeletonBlock width="52px" height="11px" />
        <SkeletonBlock width="64px" height="11px" />
      </div>
      <div class="dskel-bars" aria-hidden="true">
        <SkeletonBlock v-for="(h, i) in [54, 72, 64, 86, 78, 92]" :key="i" width="100%" :height="`${h}%`" radius="6px 6px 2px 2px" />
      </div>
    </div>
    <p v-else-if="p.state?.() === 'error'" class="cap empty-chart">차트를 불러오지 못했습니다. <button type="button" class="retry" @click.stop="retryPanelSpec(props.panel)">다시 시도</button></p>
    <SvgChart v-else-if="hasChartData(c)" :chart="c" />
    <p v-else class="cap empty-chart">선택한 조건의 공시 데이터가 없습니다.</p>

    <div v-if="p.cap" class="cap">{{ p.cap() }}</div>
    <div v-if="miss" class="cap miss">값 {{ miss }}개 없음 · 적재 자료에 없거나 계정 대응이 없는 칸은 비워 둠</div>
    <div v-if="noTable" class="cap miss">근거 표 없는 값 {{ noTable }}개 · 2021~2022년 등 표 묶음이 없는 공시는 표로 올릴 수 없음</div>
    <div v-if="p.insight" class="aip"><div class="ai-lab">AI 해석 · 근거 뉴스</div><p>AI 해석과 근거 뉴스는 아직 가져오지 못했습니다.</p></div>
  </div>
</template>
