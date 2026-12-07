<script setup lang="ts">
// 뉴스 썸네일 카드: 자료 검색 통합 검색과 공시·뉴스 탭에서 공통 사용한다.
import type { Doc } from "../api";
import { displayQuarter } from "../local/period";
import CompanyTag from "./CompanyTag.vue";

defineProps<{
  doc: Doc;
  selected?: boolean;
  placeholder?: boolean;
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
    <div class="nimg" :aria-hidden="placeholder ? true : undefined">
      <img v-if="!placeholder && doc.img" :src="doc.img" alt="" loading="lazy" referrerpolicy="no-referrer" draggable="false" @error="noImg">
      <span v-if="!placeholder">{{ doc.publisher.slice(0, 1) }}</span>
    </div>
    <div class="ntext">
      <div class="nm">{{ doc.publisher }}<span class="dotsep">·</span>{{ date(doc.date) }}</div>
      <div class="nt" :title="doc.title">{{ displayQuarter(doc.title) }}</div>
      <div class="nft">
        <CompanyTag :company="doc.company" size="sm" />
        <a v-if="doc.url" class="act-btn" :href="doc.url" target="_blank" rel="noopener" draggable="false" @click.stop>원본</a>
      </div>
    </div>
  </article>
</template>
