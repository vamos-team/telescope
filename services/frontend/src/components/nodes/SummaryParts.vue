<script setup lang="ts">
// AI 요약 카드 · 애널리스트 의견 카드의 한 줄(#628, #658). 근거가 달린 구간은 칩을 달지 않고, 마우스를 올리거나 포커스하면 옅은 보라로 칠하고
// 누르면(Enter · Space 포함) 그 근거 카드로 이동한다. 근거가 여러 개면 다시 누를 때마다 다음 근거로 간다.
import { reactive } from "vue";
import { nextCite, type SummaryCite, type SummarySegment } from "../summaryCard";

const props = defineProps<{ segs: SummarySegment[]; alive: (c: SummaryCite) => boolean }>();
const emit = defineEmits<{ focus: [cite: SummaryCite] }>();
const last = reactive<Record<number, number>>({});  // 구간마다 바로 전에 간 근거 순번

const text = (s: SummarySegment) => s.parts.map((p) => p.text).join("");
const usable = (s: SummarySegment) => s.cites.filter(props.alive).length;
/** 구간의 안내: 다음에 갈 근거와 전체 개수. 갈 근거가 없으면 그 이유 */
function tip(s: SummarySegment, i: number): string {
  const n = usable(s);
  if (!n) return s.cites.some((c) => c.cardId) ? "근거 카드가 지워져 이동할 수 없습니다" : "캔버스 카드에 없는 근거라 이동할 수 없습니다";
  const next = s.cites[nextCite(s.cites, props.alive, last[i] ?? -1)];
  const name = [next.source, next.label].filter(Boolean).join(" · ") || "근거 카드";
  return n > 1 ? `근거 ${n}개 · 누르면 ${name}(으)로 이동, 다시 누르면 다음 근거` : `누르면 근거 ${name}(으)로 이동`;
}
function go(s: SummarySegment, i: number) {
  const k = nextCite(s.cites, props.alive, last[i] ?? -1);
  if (k < 0) return;
  last[i] = k;
  emit("focus", s.cites[k]);
}
</script>

<template>
  <template v-for="(s, i) in segs" :key="i">
    <span v-if="s.cites.length" class="sm-ref" :class="{ off: !usable(s) }" role="link" :tabindex="usable(s) ? 0 : undefined" :aria-disabled="usable(s) ? undefined : 'true'"
      :title="tip(s, i)" :aria-label="`${text(s)} (${tip(s, i)})`" @click="go(s, i)" @keydown.enter.prevent="go(s, i)" @keydown.space.prevent="go(s, i)"><template
        v-for="(p, j) in s.parts" :key="j"><strong v-if="p.style === 'bold'">{{ p.text }}</strong><em v-else-if="p.style === 'italic'">{{ p.text }}</em><code
          v-else-if="p.style === 'code'" class="docrep-code">{{ p.text }}</code><template v-else>{{ p.text }}</template></template></span>
    <template v-else><template v-for="(p, j) in s.parts" :key="j"><strong v-if="p.style === 'bold'">{{ p.text }}</strong><em v-else-if="p.style === 'italic'">{{ p.text }}</em><code
      v-else-if="p.style === 'code'" class="docrep-code">{{ p.text }}</code><template v-else>{{ p.text }}</template></template></template>
  </template>
</template>
