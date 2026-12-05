<script setup lang="ts">
// 뉴스 썸네일 카드: 자료 검색 통합 검색과 공시·뉴스 탭에서 공통 사용한다.
import type { Doc } from "../api";
import CompanyTag from "./CompanyTag.vue";

defineProps<{
  doc: Doc;
  selected?: boolean;
}>();

const date = (d: string) => d.slice(2).replace(/-/g, ".");
const noImg = (e: Event) => {
  const el = e.target as HTMLImageElement;
  el.parentElement?.classList.add("noimg");
  el.remove();
};
</script>

<template>
  <article class="ncard" :class="{ sel: selected }">
    <span class="lk">뉴스</span>
    <div class="nimg">
      <img v-if="doc.img" :src="doc.img" alt="" loading="lazy" referrerpolicy="no-referrer" draggable="false" @error="noImg">
      <span>{{ doc.publisher.slice(0, 1) }}</span>
    </div>
    <div class="ntext">
      <div class="nm">{{ doc.publisher }}<span class="dotsep">·</span>{{ date(doc.date) }}</div>
      <div class="nt" :title="doc.title">{{ doc.title }}</div>
      <div class="nft">
        <CompanyTag :company="doc.company" size="sm" />
        <a v-if="doc.url" :href="doc.url" target="_blank" rel="noopener" draggable="false" @click.stop>원본</a>
      </div>
    </div>
  </article>
</template>
