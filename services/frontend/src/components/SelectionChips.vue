<script setup lang="ts">
// 고른 카드 목록(#628): 하단 중앙 바(또는 열린 stella 입력창) 바로 위에 가로 한 줄로 늘어놓는다. 많으면 가로 스크롤.
// 선택을 푸는 버튼은 따로 두지 않는다: 항목의 ×, Esc, 캔버스 빈 곳 클릭으로 푼다.
defineProps<{ items: { id: string; kind: string; family?: string; cc?: string; title: string }[] }>();
const emit = defineEmits<{ unpick: [id: string] }>();
</script>

<template>
  <div class="selchips" role="group" :aria-label="`선택한 카드 ${items.length}장`">
    <ul class="slist">
      <li v-for="it in items" :key="it.id" class="lend"><span class="tag" :data-k="it.family" :data-cc="it.cc">{{ it.kind }}</span><b :title="it.title">{{ it.title }}</b>
        <button type="button" class="unpick" :aria-label="`${it.title} 선택에서 빼기`" title="선택에서 빼기" @click="emit('unpick', it.id)">
          <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M6 6l8 8M14 6l-8 8" /></svg></button></li>
    </ul>
  </div>
</template>
