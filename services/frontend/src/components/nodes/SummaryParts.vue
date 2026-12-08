<script setup lang="ts">
// AI 정리 카드의 한 줄: 글 조각(굵게 · 기울임 · 코드)과 근거 칩. 칩을 누르면 그 근거 카드로 이동한다(#628)
import type { SummaryCite, SummaryPart } from "../summaryCard";

defineProps<{ parts: SummaryPart[]; alive: (c: SummaryCite) => boolean; tip: (c: SummaryCite) => string }>();
const emit = defineEmits<{ focus: [cardId: string] }>();
</script>

<template>
  <template v-for="(p, i) in parts" :key="i">
    <button v-if="'cite' in p" type="button" class="sm-cite" :disabled="!alive(p.cite)" :title="tip(p.cite)"
      :aria-label="`${p.cite.source || '근거'} 근거: ${tip(p.cite)}`" @click="emit('focus', p.cite.cardId!)">{{ p.cite.source || "근거" }}</button>
    <strong v-else-if="p.style === 'bold'">{{ p.text }}</strong>
    <em v-else-if="p.style === 'italic'">{{ p.text }}</em>
    <code v-else-if="p.style === 'code'" class="docrep-code">{{ p.text }}</code>
    <template v-else>{{ p.text }}</template>
  </template>
</template>
