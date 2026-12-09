<script setup lang="ts">
// 카드 맨 위 종류 띠(#689)의 왼쪽 종류 이름. 띠 자체(색 · 모양)는 canvas.css header::before, 이 글자는 .ktab
import type { KindChip } from "../cardKind";
defineProps<{ chip: KindChip }>();
</script>

<template>
  <span class="ktab" aria-hidden="true">{{ chip.label }}</span>
</template>
