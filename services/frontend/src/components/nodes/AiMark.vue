<script setup lang="ts">
// 카드 밖 오른쪽 위 스텔라: stella(telescope-cli 에이전트)가 만든 카드(#569). 하단바 AI 버튼과 같은 그림. 표시용이고 권한과 무관.
// AI 카드 구성 실행 번호(cardPlanRunId)는 카드에 남기기만 하고 여기서는 표시하지 않는다
import type { Card } from "../../stores/canvas";
import stellaImg from "../../assets/ai/stella.png";

defineProps<{ card: Card }>();
</script>

<template>
  <span v-if="card.createdSource === 'stela'" class="aimark" data-tip="stella가 만든 카드"><img :src="stellaImg" alt="stella가 만든 카드" draggable="false" /></span>
</template>
