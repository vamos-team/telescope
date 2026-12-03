<script setup lang="ts">
// 사용자 연결선: 기본 회색, 선택 시 보라색, 메모가 있으면 회색 선 위에 메모 아이콘 표시
// 아이콘에 마우스를 올리면 작성자와 메모, 누르면 연결 바가 열림
import { computed } from "vue";
import { BaseEdge, EdgeLabelRenderer, getBezierPath, type EdgeProps } from "@vue-flow/core";
import { memberOf } from "../../stores/canvas";

const props = defineProps<EdgeProps<{ memo?: string; by?: string; onOpen?: (id: string) => void }>>();
const path = computed(() => getBezierPath(props));
const who = computed(() => props.data?.by ?? "");
const m = computed(() => memberOf(who.value));
</script>

<template>
  <BaseEdge :id="id" :path="path[0]" :marker-end="markerEnd" :style="style" :interaction-width="24" />
  <EdgeLabelRenderer v-if="data?.memo">
    <button type="button" class="eav nodrag nopan" :style="{ transform: `translate(-50%, -50%) translate(${path[1]}px, ${path[2]}px) scale(var(--iz, 1))` }"
      :data-tip="`${who}${m ? ' · ' + m.dept : ''}: ${data.memo}`" :aria-label="`${who} 메모: ${data.memo}`" @click.stop="data.onOpen?.(id)">
      <svg viewBox="0 0 20 20" aria-hidden="true">
        <path d="M4.5 3.5h11a1 1 0 0 1 1 1v7.6L12.6 16H4.5a1 1 0 0 1-1-1V4.5a1 1 0 0 1 1-1Z" />
        <path d="M12.5 16v-3.5a.5.5 0 0 1 .5-.5h3.5M7 8h6M7 11h4" />
      </svg>
    </button>
  </EdgeLabelRenderer>
</template>
