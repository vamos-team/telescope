<script setup lang="ts">
// 공통 로딩 스켈레톤 블록(#495). 장식용 도형이라 스크린 리더에서 숨긴다(aria-hidden).
withDefaults(defineProps<{
  width?: string;
  height?: string;
  radius?: string;
  lines?: number;
  lastWidth?: string;
}>(), {
  width: "100%",
  height: "14px",
  lines: 1,
  lastWidth: "68%",
});
</script>

<template>
  <div v-if="lines > 1" class="skel-lines" aria-hidden="true">
    <span
      v-for="i in lines"
      :key="i"
      class="skel"
      :style="{ width: i === lines ? lastWidth : width, height, borderRadius: radius }"
    />
  </div>
  <span
    v-else
    class="skel"
    aria-hidden="true"
    :style="{ width, height, borderRadius: radius }"
  />
</template>
