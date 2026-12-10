<script setup lang="ts">
// 공시·뉴스 → 뉴스: 네이버 뉴스 실시간 검색과 기사 고르기(#694, api-spec 7.3).
// 결과는 저장되지 않고, 고른 기사도 다음 데이터 적재 전에는 문서로 열리지 않는다(404 C002).
// 그래서 실시간 카드는 끌기 · 두 번 누르기로 캔버스에 올리지 않고 [고르기]만 둔다.
import { computed, watch } from "vue";
import { docAfterCutoff, LIVE_NEWS_COMPANIES, LIVE_NEWS_QUERY_MAX, type Doc } from "../api";
import type { LiveNews, LiveNewsSort } from "../sync/http";
import { useCanvas } from "../stores/canvas";
import NewsCard from "./NewsCard.vue";
import PeriodPicker from "./PeriodPicker.vue";
import { useNewsLive } from "./useNewsLive";

// auto: 적재된 뉴스가 0건일 때 통합 검색이 넘기는 검색어(#734). 주면 검색창 없이 그 검색어를 관련도순으로 자동 검색한다
const props = defineProps<{ companies: string[]; auto?: string }>();
const isAuto = computed(() => props.auto !== undefined);
const cv = useCanvas();
const coOptions = LIVE_NEWS_COMPANIES.map((c) => ({ value: c, label: c }));
// 정렬(#734): 최신순(date) · 관련도순(sim). 관련도순은 과거 기사(사건 낱말)까지 찾는다
const SORT_LABEL: Record<LiveNewsSort, string> = { date: "최신순", sim: "관련도순" };
const SORTS = Object.keys(SORT_LABEL) as LiveNewsSort[];
const { company, choose, q, sort, chooseSort, autoSearch, shown, st, err, picked, pinning, note, search, pin } = useNewsLive(() => props.companies);
// 발행일이 캔버스 기준 시점보다 뒤면 이 캔버스 근거로는 쓰이지 않음을 알린다(고르기는 막지 않음)
const afterCutoff = (x: LiveNews) => docAfterCutoff({ date: x.date, title: x.title }, cv.pageQuarter);
// 서버가 검색어에서 회사를 찾지 못함(응답 company = null, #734 B안): 결과 대신 회사명을 넣어 다시 찾으라고 안내한다
const noCompany = computed(() => !!shown.value && shown.value.company === null);

// 자동 모드: 통합 검색어가 바뀔 때만 관련도순으로 한 번 검색한다(autoSearch가 같은 검색어 반복 호출을 막는다)
watch(() => props.auto, (a) => void autoSearch(a), { immediate: true });

// 카드 모양은 적재된 뉴스와 같게(NewsCard). 서버는 가짜 모드에서도 회사를 채워 주지만(#693), 비어 오면 서버가 정한 회사로 채운다
const asDoc = (x: LiveNews): Doc => ({ id: x.id, kind: "news", company: x.company || shown.value!.company || "", title: x.title, publisher: x.publisher,
  date: x.date, summary: x.summary, figures: [], url: x.url, tags: [], img: x.img ?? undefined });
</script>

<template>
  <div class="nlive" :class="{ auto: isAuto }">
    <!-- 수동 검색: 회사 + 검색어. 정렬은 아래 공통 토글 -->
    <form v-if="!isAuto" class="nlive-form" role="search" aria-label="뉴스 실시간 검색" @submit.prevent="search">
      <PeriodPicker class="source-filter" :model-value="company" :label="company" :options="coOptions" align="left"
        aria-label="실시간 검색 회사" @update:model-value="choose" />
      <input v-model="q" type="search" :maxlength="LIVE_NEWS_QUERY_MAX" placeholder="최신·과거 기사 실시간 검색" aria-label="실시간 검색어" @keydown.esc.stop="q = ''">
      <button type="submit" class="act-btn" :disabled="!q.trim() || st === 'loading'">{{ st === "loading" ? "찾는 중" : "검색" }}</button>
    </form>
    <p v-if="!isAuto" class="ai-notice" role="note">검색어는 네이버로 보내고, 결과는 저장하지 않아요.</p>
    <!-- 결과 머리(공통): 왼쪽은 무엇을 찾은 결과인지 한 줄(+ 자동 모드는 짧은 이유 한 줄), 오른쪽은 정렬 토글. 아래 선으로 결과와 나눈다.
         회사를 못 찾은 자동 결과면 머리 없이 아래 안내만 -->
    <div v-if="!(isAuto && noCompany)" class="nlive-bar" :class="{ split: isAuto || shown }">
      <div v-if="isAuto || shown" class="nlive-head">
        <p class="nlive-title">
          <b>네이버 실시간</b>
          <span v-if="shown" class="nlive-meta">{{ shown.company }} · <q>{{ shown.q }}</q> · {{ shown.items.length }}건</span>
          <span v-else class="nlive-meta">찾는 중</span>
        </p>
        <p v-if="isAuto" class="nlive-sub">적재된 기사에 없어 네이버에서 찾았어요</p>
      </div>
      <div class="nlive-sort" role="tablist" aria-label="뉴스 정렬">
        <button v-for="s in SORTS" :key="s" type="button" role="tab" :aria-selected="sort === s" @click="chooseSort(s)">{{ SORT_LABEL[s] }}</button>
      </div>
    </div>
    <p v-if="err" class="nlive-msg err" role="alert">{{ err }}</p>
    <p v-if="note" class="nlive-msg" role="status">{{ note }}</p>
    <p v-if="noCompany" class="none">회사명을 포함해서 검색하면 더 적절한 기사를 찾아드릴 수 있어요.</p>
    <template v-else-if="shown">
      <div class="news" :aria-busy="st === 'loading'">
        <NewsCard v-for="x in shown.items" :key="x.id" :doc="asDoc(x)" live :after="afterCutoff(x)" placeholder title="실시간 결과는 고른 뒤 다음 데이터 적재 때 캔버스에 놓을 수 있어요">
          <button type="button" class="act-btn" :disabled="picked.has(x.id) || !!pinning" :aria-pressed="picked.has(x.id)" @click.stop="pin(x)">
            <svg v-if="picked.has(x.id)" class="pick-ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5" /></svg>
            {{ picked.has(x.id) ? "고름" : pinning === x.id ? "고르는 중" : "고르기" }}
          </button>
        </NewsCard>
      </div>
      <p v-if="!shown.items.length" class="none">'{{ shown.q }}'에 맞는 {{ shown.company }} 최신 기사가 없습니다.</p>
    </template>
  </div>
</template>

<style scoped>
.nlive {
  display: grid;
  gap: var(--space-2);
  margin-bottom: var(--space-3);
}

.nlive-form {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}

.nlive-form input {
  flex: 1;
  min-width: 0;
  height: 28px;
  padding: 0 var(--space-2);
  border: 1px solid var(--border-default);
  border-radius: var(--radius-md);
  background: var(--surface-elevated);
  color: var(--text-strong);
  font-size: var(--text-sm);
}

.nlive-form input::placeholder {
  color: var(--text-placeholder);
}

.nlive .ai-notice {
  margin: 0;
}

/* 결과 머리: 무엇을 찾은 결과인지(왼쪽) + 정렬 토글(오른쪽). 결과가 있으면 아래 선으로 카드와 나눈다 */
.nlive-bar {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: var(--space-3);
}

.nlive-bar.split {
  padding-bottom: var(--space-2);
  border-bottom: 1px solid var(--border-default);
}

.nlive-head {
  flex: 1;
  min-width: 0;
  display: grid;
  gap: 2px;
}

.nlive-title {
  display: flex;
  align-items: baseline;
  gap: var(--space-1-5);
  min-width: 0;
  margin: 0;
  font-size: var(--text-sm);
  color: var(--text-strong);
}

.nlive-title b {
  flex: none;
  font-weight: var(--weight-bold);
}

/* 회사 · 검색어 · 건수: 길면 말줄임(한 줄 유지) */
.nlive-meta {
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
  font-size: var(--text-xs);
  color: var(--text-secondary);
}

.nlive-meta q {
  quotes: "\2018" "\2019";
}

.nlive-sub {
  margin: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
  font-size: var(--text-2xs);
  color: var(--text-caption);
}

/* 정렬: 배경 · 선 없는 글자 탭. 고른 쪽만 진한 글자, 사이에 점 구분 */
.nlive-sort {
  flex: none;
  display: flex;
  align-items: center;
  gap: var(--space-1-5);
}

.nlive-sort button + button::before {
  content: "·";
  margin-right: var(--space-1-5);
  color: var(--text-placeholder);
  font-weight: var(--weight-regular);
}

.nlive-sort button {
  height: 24px;
  padding: 0;
  border: 0;
  background: none;
  color: var(--text-caption);
  font-size: var(--text-xs);
  white-space: nowrap;
  transition: color var(--dur-fast) var(--ease-standard);
}

.nlive-sort button:hover {
  color: var(--text-primary);
}

.nlive-sort button[aria-selected="true"] {
  color: var(--text-strong);
  font-weight: var(--weight-bold);
}

.nlive-sort button:focus-visible {
  outline: 2px solid var(--text-strong);
  outline-offset: 2px;
  border-radius: var(--radius-sm);
}

/* 카드 버튼: [원본] · [고르기]를 오른쪽에 한 묶음으로(공용 규칙은 둘 다 margin-left: auto라 원본이 가운데로 뜬다).
   원본은 보조라 테두리 없이 글자만, 고르기는 기본 act-btn. 고른 뒤에는 테두리를 걷고 체크 + 진한 글자(상태 표시) */
/* 실시간 카드는 끌기 · 선택이 없어 카드 hover 회색 배경을 끈다(누를 수 있는 건 버튼뿐) */
.news :deep(.ncard:hover) {
  background: transparent;
}

.news :deep(.nft .act-btn + .act-btn) {
  margin-left: 0;
}

.news :deep(.nft a.act-btn) {
  padding: 0 var(--space-1-5);
  border-color: transparent;
  background: none;
  color: var(--text-secondary);
  font-weight: var(--weight-medium);
}

.news :deep(.nft a.act-btn:hover) {
  background: none;
  border-color: transparent;
  color: var(--text-strong);
  text-decoration: underline;
  text-underline-offset: 3px;
}

.news button.act-btn {
  gap: var(--space-1);
}

.news button.act-btn[aria-pressed="true"] {
  padding: 0 var(--space-1-5);
  border-color: transparent;
  background: none;
  color: var(--text-strong);
}

.pick-ic {
  width: 14px;
  height: 14px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.6;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.nlive-msg {
  margin: 0;
  font-size: var(--text-xs);
  color: var(--text-primary);
}
</style>
