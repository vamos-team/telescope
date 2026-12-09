<script setup lang="ts">
// 카드 윗선 왼쪽 끝의 종류 탭(#689): 윗선이 아래로 내려온 폴더 탭 모양, 안에 종류 이름. 색 · 모양은 canvas.css .ktab
import type { KindChip } from "../cardKind";
defineProps<{ chip: KindChip }>();
</script>

<template>
  <span class="ktab" aria-hidden="true">{{ chip.label }}</span>
</template>
