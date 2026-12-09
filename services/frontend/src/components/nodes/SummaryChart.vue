<script setup lang="ts">
// AI 정리 카드 안의 작은 차트(#628). 대시보드 카드와 같은 SvgChart · 범례(.dpanel .dleg)를 쓴다. 그릴 것이 없으면 아무것도 그리지 않는다
import { computed } from "vue";
import type { ChartSpec } from "../../local/chartSpec";
import SvgChart from "../dash/SvgChart.vue";
import { summaryChartView } from "../summaryChart";

const props = defineProps<{ spec: ChartSpec }>();
const view = computed(() => summaryChartView(props.spec));
</script>

<template>
  <figure v-if="view" class="dpanel sm-chart" :aria-label="`${view.title} 차트`">
    <figcaption><b>{{ view.title }}</b><small>{{ view.sub }}</small></figcaption>
    <div class="dleg"><span v-for="[n, col] in view.legend" :key="n"><i :style="{ background: `var(${col})` }" />{{ n }}</span><small>{{ view.unit }}</small></div>
    <SvgChart :chart="view.chart" />
  </figure>
</template>
