<script setup lang="ts">
// 카드 밖 오른쪽 위 스텔라 그림. 하단바 AI 버튼과 같은 그림이고 표시용이라 권한과 무관하다.
// - stella(telescope-cli 에이전트)가 만든 카드(#569)
// - AI 요약 카드(#628) · 애널리스트 의견 카드(#658): 방금 만들었거나 다시 생성했을 때만 노란 글로우 테두리와 함께 잠깐 붙인다(#713, freshAi.ts).
//   stella가 올린 AI 카드도 그림은 하나만 붙이고 문구로 구분한다
// AI 카드 구성 실행 번호(cardPlanRunId)는 카드에 남기기만 하고 여기서는 표시하지 않는다
import { computed } from "vue";
import type { Card } from "../../stores/canvas";
import { freshCards } from "../freshAi";
import stellaImg from "../../assets/ai/stella.png";

const props = defineProps<{ card: Card }>();
const AI_TIP: Record<string, string> = { summary: "AI가 요약한 카드", analyst_view: "애널리스트 Agent가 추정한 카드" };
const tip = computed(() => AI_TIP[props.card.kind] && !freshCards[props.card.id] ? "" : AI_TIP[props.card.kind]
  ? (props.card.createdSource === "stela" ? `${AI_TIP[props.card.kind]} · stella가 만듦` : AI_TIP[props.card.kind])
  : props.card.createdSource === "stela" ? "stella가 만든 카드" : "");
</script>

<template>
  <Transition name="ai-fresh">
    <span v-if="tip" class="aimark" :data-tip="tip"><img :src="stellaImg" :alt="tip" draggable="false" /></span>
  </Transition>
</template>
