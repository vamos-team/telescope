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
  date: x.date, summary: x.summary, figures: [], url: x.url, tags: [] });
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
    <!-- 정렬 토글(공통): 최신순 · 관련도순. 자동 모드는 안내 문구와 한 줄. 회사를 못 찾은 결과면 토글 대신 아래 안내만 -->
    <div v-if="!(isAuto && noCompany)" class="nlive-bar">
      <p v-if="isAuto" class="ai-notice auto-note" role="note">
        <template v-if="shown?.company">적재된 기사에 없어 <b>{{ shown.company }}</b> 뉴스를 네이버에서 찾은 결과예요. 고르면 다음 적재 뒤 캔버스에 놓을 수 있어요.</template>
        <template v-else>적재된 기사에 없어 네이버 뉴스에서 찾고 있어요.</template>
      </p>
      <div class="seg nlive-sort" role="tablist" aria-label="뉴스 정렬">
        <button v-for="s in SORTS" :key="s" type="button" role="tab" :aria-selected="sort === s" @click="chooseSort(s)">{{ SORT_LABEL[s] }}</button>
      </div>
    </div>
    <p v-if="!isAuto" class="ai-notice" role="note">검색어는 네이버 뉴스 검색으로 보냅니다. 결과는 저장되지 않으며, 고른 기사는 다음 데이터 적재 뒤 자료 검색과 캔버스에 놓을 수 있어요.</p>
    <p v-if="err" class="nlive-msg err" role="alert">{{ err }}</p>
    <p v-if="note" class="nlive-msg" role="status">{{ note }}</p>
    <p v-if="noCompany" class="none">회사명을 포함해서 검색하면 더 적절한 기사를 찾아드릴 수 있어요.</p>
    <template v-else-if="shown">
      <p class="nlive-count">실시간 검색 결과 <b>{{ shown.items.length }}</b>건 · {{ shown.company }} '{{ shown.q }}' · {{ SORT_LABEL[shown.sort] }}</p>
      <div class="news" :aria-busy="st === 'loading'">
        <NewsCard v-for="x in shown.items" :key="x.id" :doc="asDoc(x)" live :after="afterCutoff(x)" placeholder title="실시간 결과는 고른 뒤 다음 데이터 적재 때 캔버스에 놓을 수 있어요">
          <button type="button" class="act-btn" :disabled="picked.has(x.id) || !!pinning" :aria-pressed="picked.has(x.id)" @click.stop="pin(x)">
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

/* 정렬 토글 줄: 자동 모드는 안내 문구 + 토글을 한 줄에, 수동 모드는 토글만 오른쪽에 */
.nlive-bar {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}

.nlive:not(.auto) .nlive-bar {
  justify-content: flex-end;
}

.nlive-bar .auto-note {
  flex: 1;
  min-width: 0;
}

/* .seg primitive 재사용(회원 · 도구 토글과 같은 모양) */
.nlive-sort {
  flex: none;
}

.nlive-sort button {
  height: 26px;
  padding: 0 var(--space-2-5);
  border-radius: var(--radius-md);
  background: none;
  color: var(--text-secondary);
  font-size: var(--text-xs);
  white-space: nowrap;
}

.nlive-sort button[aria-selected="true"] {
  background: var(--surface-elevated);
  color: var(--text-strong);
  font-weight: var(--weight-bold);
  box-shadow: var(--shadow-xs);
}

.nlive-count {
  margin: var(--space-1) 0 0;
  font-size: var(--text-xs);
  color: var(--text-caption);
}

.nlive-msg {
  margin: 0;
  font-size: var(--text-xs);
  color: var(--text-primary);
}
</style>
