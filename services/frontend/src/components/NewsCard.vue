<script setup lang="ts">
// 뉴스 카드(썸네일 · 제목 · 출처 · 날짜, 로컬 예시 모드는 오른쪽 썸네일 줄): 자료 검색 통합 검색과 공시·뉴스 탭에서 공통 사용한다.
import type { Doc } from "../api";
import { displayQuarter } from "../local/period";
import CompanyTag from "./CompanyTag.vue";

defineProps<{
  doc: Doc;
  selected?: boolean;
  placeholder?: boolean;
  after?: boolean;  // 페이지 기준 시점 이후 발행(IR 줄과 같은 표시)
  live?: boolean;  // 뉴스 실시간 검색 결과(#694 · #734): 적재 뉴스와 같은 카드(위 썸네일 · 아래 정보). 고르기는 카드 누르기(고른 카드는 테두리)
}>();

const date = (d: string) => d.slice(2).replace(/-/g, ".");
const noImg = (e: Event) => {
  const el = e.target as HTMLImageElement;
  el.parentElement?.classList.add("noimg");
  el.remove();
};
</script>

<template>
  <article class="ncard" :class="{ sel: selected, 'news-placeholder': placeholder, live }">
    <span class="lk">뉴스</span>
    <div class="nimg" :aria-hidden="placeholder ? true : undefined">
      <img v-if="!placeholder && doc.img" :src="doc.img" alt="" loading="lazy" referrerpolicy="no-referrer" draggable="false" @error="noImg">
      <span v-if="!placeholder">{{ doc.publisher.slice(0, 1) }}</span>
    </div>
    <div class="ntext">
      <div class="nt" :title="doc.title">{{ displayQuarter(doc.title) }}</div>
      <!-- 기준 시점 이후: 정보 줄에 끼우면 좁은 카드에서 잘려 따로 한 줄 -->
      <p v-if="after" class="nafter">기준 시점 이후</p>
      <div class="nft">
        <CompanyTag :company="doc.company" size="sm" />
        <!-- 좁은 카드에서는 언론사만 말줄임으로 줄이고 날짜는 늘 다 보인다 -->
        <div class="nm" :title="`${doc.publisher}${doc.date ? ' · ' + date(doc.date) : ''}`"><span class="pub">{{ doc.publisher }}</span><template v-if="doc.date"><span class="dotsep">·</span><span class="ndate">{{ date(doc.date) }}</span></template></div>
        <a v-if="doc.url" class="act-btn" :href="doc.url" target="_blank" rel="noopener" draggable="false" @click.stop @keydown.stop>원본</a>
      </div>
    </div>
  </article>
</template>

<style scoped>
/* 정보 줄: 회사 태그 · 원본 버튼 사이 남는 폭만 쓰고, 넘치면 언론사를 말줄임(날짜는 줄이지 않음) */
.ntext .nm {
  flex: 1 1 auto;
  min-width: 0;
}

.ntext .nm .pub {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}

.ntext .nm .ndate,
.ntext .nm .dotsep {
  flex: none;
}

.nafter {
  margin: 0;
  font-size: var(--text-2xs);
  color: var(--text-caption);
}

/* 끌 수 없을 때(place 없음)만 손가락. 끌 수 있으면 적재 뉴스와 같은 잡기 손(.pickable) */
.ncard.live:not(.pickable) {
  cursor: pointer;
}

/* 실시간 썸네일은 목록 뒤에 늦게 온다(#822): 칸 크기는 그대로(aspect-ratio) 두고 그림만 살짝 나타나게 */
.ncard.live .nimg img {
  animation: nimg-in var(--dur-base, 200ms) var(--ease-standard);
}

@keyframes nimg-in {
  from { opacity: 0; }
}

@media (prefers-reduced-motion: reduce) {
  .ncard.live .nimg img { animation: none; }
}

.ncard.live:focus-visible {
  outline: 2px solid var(--text-strong);
  outline-offset: 2px;
}
</style>
