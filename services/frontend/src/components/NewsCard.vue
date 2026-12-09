<script setup lang="ts">
// 뉴스 줄(제목 · 출처 · 날짜, 오른쪽 썸네일): 자료 검색 통합 검색과 공시·뉴스 탭에서 공통 사용한다.
import type { Doc } from "../api";
import { displayQuarter } from "../local/period";
import CompanyTag from "./CompanyTag.vue";

defineProps<{
  doc: Doc;
  selected?: boolean;
  placeholder?: boolean;
  after?: boolean;  // 페이지 기준 시점 이후 발행(IR 줄과 같은 표시)
  live?: boolean;  // 뉴스 실시간 검색 결과(#694): 저장 전이라 `실시간` 표시와 요약을 함께 보이고, 기본 슬롯에 고르기 버튼
}>();

const date = (d: string) => d.slice(2).replace(/-/g, ".");
const noImg = (e: Event) => {
  const el = e.target as HTMLImageElement;
  el.parentElement?.classList.add("noimg");
  el.remove();
};
</script>

<template>
  <article class="ncard" :class="{ sel: selected, 'news-placeholder': placeholder }">
    <span class="lk">뉴스</span>
    <div v-if="!live" class="nimg" :aria-hidden="placeholder ? true : undefined">
      <img v-if="!placeholder && doc.img" :src="doc.img" alt="" loading="lazy" referrerpolicy="no-referrer" draggable="false" @error="noImg">
      <span v-if="!placeholder">{{ doc.publisher.slice(0, 1) }}</span>
    </div>
    <div class="ntext">
      <div class="nt" :title="doc.title">{{ displayQuarter(doc.title) }}</div>
      <p v-if="live && doc.summary" class="nsum">{{ doc.summary }}</p>
      <div class="nft">
        <CompanyTag :company="doc.company" size="sm" />
        <div class="nm"><span v-if="live" class="live-tag">실시간</span><span class="pub">{{ doc.publisher }}</span><template v-if="doc.date"><span class="dotsep">·</span>{{ date(doc.date) }}</template><template v-if="after"><span class="dotsep">·</span>기준 시점 이후</template></div>
        <a v-if="doc.url" class="act-btn" :href="doc.url" target="_blank" rel="noopener" draggable="false" @click.stop>원본</a>
        <slot />
      </div>
    </div>
  </article>
</template>

<style scoped>
.live-tag {
  flex: none;
  padding: 0 5px;
  border: 1px solid var(--border-default);
  border-radius: var(--radius-sm);
  color: var(--text-primary);
  font-weight: var(--weight-semibold);
}

.nsum {
  margin: 0;
  font-size: var(--text-xs);
  line-height: var(--leading-snug);
  color: var(--text-caption);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
</style>
