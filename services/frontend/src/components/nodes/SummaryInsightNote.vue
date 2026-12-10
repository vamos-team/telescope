<script setup lang="ts">
// AI 해석 한 항목(#713): 노란 테두리(채움 없음) · 작은 스텔라 별(이름 'AI 해석') · 근거 칩으로 사실 문장과 가른다.
import { computed, reactive } from "vue";
import { insightView, nextCite, type SummaryCite, type SummaryInsight } from "../summaryCard";
import SummaryParts from "./SummaryParts.vue";
import stellaImg from "../../assets/ai/stella.png";

const props = defineProps<{ insight: SummaryInsight; cites: SummaryCite[]; alive: (c: SummaryCite) => boolean }>();
const emit = defineEmits<{ focus: [cite: SummaryCite] }>();
const view = computed(() => insightView(props.insight, props.cites));
const last = reactive<Record<string, number>>({});  // 칩마다 바로 전에 간 근거 순번
const name = (g: SummaryCite[]) => (g[0].label || g[0].source || "근거") + (g.length > 1 ? ` 외 ${g.length - 1}` : "");
function tip(g: SummaryCite[]) {
  if (!g.some(props.alive)) return g[0].cardId ? "근거 카드가 지워져 이동할 수 없습니다" : "캔버스 카드에 없는 근거라 이동할 수 없습니다";
  return g.length > 1 ? `근거 ${g.length}개 · 누르면 근거 카드로 이동, 다시 누르면 다음 근거` : `누르면 근거 ${[g[0].source, g[0].label].filter(Boolean).join(" · ") || "카드"}(으)로 이동`;
}
function go(g: SummaryCite[]) {
  const i = nextCite(g, props.alive, last[g[0].cite] ?? -1);
  if (i < 0) return;
  last[g[0].cite] = i;
  emit("focus", g[i]);
}
</script>

<template>
  <aside class="sm-insight" aria-label="AI 해석">
    <p><img class="sm-insight-star" :src="stellaImg" alt="AI 해석" title="AI 해석 · 근거를 이어 본 AI의 해석이에요. 확인된 사실이 아닐 수 있어요." draggable="false" />
      <SummaryParts :segs="[{ parts: view.parts, cites: [] }]" :alive="alive" /></p>
    <div v-if="view.chips.length" class="sm-chips">
      <button v-for="g in view.chips" :key="g[0].cite" type="button" class="sm-chip" :aria-disabled="g.some(alive) ? undefined : 'true'"
        :title="tip(g)" :aria-label="`${name(g)} (${tip(g)})`" @click="go(g)">{{ name(g) }}</button>
    </div>
  </aside>
</template>
