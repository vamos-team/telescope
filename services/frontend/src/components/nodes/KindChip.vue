<script setup lang="ts">
// 카드 머리 왼쪽의 종류 칩(#689): 종류 아이콘 + 종류색 틴트. 이름은 머리 부제의 첫머리 글자(.klbl)가 맡는다
import { KIND_ICON, type KindChip } from "../cardKind";
defineProps<{ chip: KindChip }>();
</script>

<template>
  <span class="kchip" :data-k="chip.family" aria-hidden="true"><svg viewBox="0 0 20 20" v-html="KIND_ICON[chip.icon]" /></span>
</template>
