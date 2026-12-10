<script setup lang="ts">
// AI 해석 한 항목(#713): 스텔라 별(이름 'AI 해석')이 말하는 말풍선으로 사실 문장과 가른다. 말풍선(아주 옅은 노란 바탕, 테두리 없음) 안에 글과 근거 출처 태그.
import { computed } from "vue";
import { insightView, type SummaryCite, type SummaryInsight } from "../summaryCard";
import SummaryCiteChips from "./SummaryCiteChips.vue";
import SummaryParts from "./SummaryParts.vue";
import stellaImg from "../../assets/ai/stella.png";

const props = defineProps<{ insight: SummaryInsight; cites: SummaryCite[]; alive: (c: SummaryCite) => boolean }>();
const emit = defineEmits<{ focus: [cite: SummaryCite] }>();
const view = computed(() => insightView(props.insight, props.cites));
const name = (g: SummaryCite[]) => (g[0].label || g[0].source || "근거") + (g.length > 1 ? ` 외 ${g.length - 1}` : "");
</script>

<template>
  <aside class="sm-insight" aria-label="AI 해석">
    <img class="sm-insight-star" :src="stellaImg" alt="AI 해석" title="AI 해석 · 근거를 이어 본 AI의 해석이에요. 확인된 사실이 아닐 수 있어요." draggable="false" />
    <div class="sm-insight-body">
      <p><SummaryParts :segs="[{ parts: view.parts, cites: [] }]" :alive="alive" /></p>
      <div v-if="view.chips.length" class="sm-chips">
        <SummaryCiteChips :cites="view.chips.flat()" :alive="alive" :name="name" @focus="(c) => emit('focus', c)" />
      </div>
    </div>
  </aside>
</template>
