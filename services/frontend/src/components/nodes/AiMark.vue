<script setup lang="ts">
// 카드 밖 오른쪽 위 스텔라 그림. 하단바 AI 버튼과 같은 그림이고 표시용이라 권한과 무관하다.
// - stella(telescope-cli 에이전트)가 만든 카드(#569)
// - AI 정리 카드(#628): 누가 올렸든(화면 · stella) AI가 쓴 카드이므로 늘 붙이고 노란 글로우 테두리와 함께 AI 카드임을 알린다.
//   stella가 올린 정리 카드도 그림은 하나만 붙이고 문구로 구분한다
// AI 카드 구성 실행 번호(cardPlanRunId)는 카드에 남기기만 하고 여기서는 표시하지 않는다
import { computed } from "vue";
import type { Card } from "../../stores/canvas";
import stellaImg from "../../assets/ai/stella.png";

const props = defineProps<{ card: Card }>();
const tip = computed(() => props.card.kind === "summary"
  ? (props.card.createdSource === "stela" ? "AI가 정리한 카드 · stella가 만듦" : "AI가 정리한 카드")
  : props.card.createdSource === "stela" ? "stella가 만든 카드" : "");
</script>

<template>
  <span v-if="tip" class="aimark" :data-tip="tip"><img :src="stellaImg" :alt="tip" draggable="false" /></span>
</template>
