<script setup lang="ts">
// 요약 카드의 근거 알약(#713): 다른 카드의 태그와 같은 .tag 모양. 짧은 이름이 같은 근거는 알약 하나이고, 누르면 첫 근거 카드로,
// 다시 누를 때마다 다음 근거로 이동한다. 툴팁 · 접근 이름은 모인 근거를 모두 읽는다. 본문 글머리표와 AI 해석 말풍선이 함께 쓴다.
import { reactive } from "vue";
import { citeGroups, nextCite, type SummaryCite } from "../summaryCard";

const props = defineProps<{ cites: SummaryCite[]; alive: (c: SummaryCite) => boolean; name: (g: SummaryCite[]) => string }>();
const emit = defineEmits<{ focus: [cite: SummaryCite] }>();
const last = reactive<Record<string, number>>({});  // 알약마다 바로 전에 간 근거 순번
const full = (c: SummaryCite) => [c.source, c.label].filter(Boolean).join(" · ") || "근거 카드";
function tip(g: SummaryCite[]) {
  if (!g.some(props.alive)) return g[0].cardId ? "근거 카드가 지워져 이동할 수 없습니다" : "캔버스 카드에 없는 근거라 이동할 수 없습니다";
  return g.length > 1 ? `근거 ${g.length}개: ${g.map(full).join(", ")} · 누르면 근거 카드로 이동, 다시 누르면 다음 근거` : `누르면 근거 ${full(g[0])}(으)로 이동`;
}
function go(g: SummaryCite[]) {
  const i = nextCite(g, props.alive, last[g[0].cite] ?? -1);
  if (i < 0) return;
  last[g[0].cite] = i;
  emit("focus", g[i]);
}
</script>

<template>
  <button v-for="g in citeGroups(cites)" :key="g[0].cite" type="button" class="tag sm-chip" :aria-disabled="g.some(alive) ? undefined : 'true'"
    :title="tip(g)" :aria-label="`${name(g)} (${tip(g)})`" @click="go(g)">{{ name(g) }}</button>
</template>
