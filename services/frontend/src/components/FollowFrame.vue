<script setup lang="ts">
// 협업자 화면 따라가기 표시(#637): 전체 화면 가장자리에 그 사람 색 테두리, 상단 가운데에 이름과 따라가기 중지 버튼.
// 테두리는 눌리지 않는 층이라 아래 화면 조작을 막지 않는다. 중지는 따라가기 전 내 화면으로 돌아간다(useCollaboratorFollow.unfollow).
import { toneStyle } from "../stores/canvas";
defineProps<{ name: string; color: string }>();
const emit = defineEmits<{ stop: [] }>();
</script>

<template>
  <div class="follow-frame" :style="toneStyle(color)" aria-hidden="true" />
  <div class="follow-chip" :style="toneStyle(color)" role="status" aria-live="polite">
    <span class="fav" aria-hidden="true">{{ name[0] }}</span>
    <span class="ftext"><b>{{ name }}</b>님 화면 따라가는 중</span>
    <button type="button" title="따라가기 전 내 화면으로 돌아가기 (Esc)" @click="emit('stop')">따라가기 중지</button>
  </div>
</template>
