<script setup lang="ts">
// 회사 컬러 태그: 자료 검색(공시·뉴스·통합 검색), 왼쪽 사이드바(근거 데이터), C12 원본 창에서 공통 사용한다.
import { computed } from "vue";
import { companyLabel } from "../api";

const props = withDefaults(defineProps<{
  company: string;
  size?: "sm" | "md";
}>(), {
  size: "md",
});

const isCommon = computed(() => /3사|업계/.test(props.company));
const label = computed(() => (isCommon.value ? "3사 공통" : companyLabel(props.company)));
const dataCo = computed(() => (isCommon.value ? "" : label.value));
</script>

<template>
  <span class="co-tag" :class="{ sm: size === 'sm' }" :data-co="dataCo">{{ label }}</span>
</template>
