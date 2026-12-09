<script setup lang="ts">
// 공시·뉴스 → 뉴스: 네이버 뉴스 실시간 검색과 기사 고르기(#694, api-spec 7.3).
// 결과는 저장되지 않고, 고른 기사도 다음 데이터 적재 전에는 문서로 열리지 않는다(404 C002).
// 그래서 실시간 카드는 끌기 · 두 번 누르기로 캔버스에 올리지 않고 [고르기]만 둔다.
import { ref } from "vue";
import { api, companyLabel, liveNewsError, LIVE_NEWS_COMPANIES, LIVE_NEWS_QUERY_MAX, type Doc } from "../api";
import type { LiveNews } from "../sync/http";
import NewsCard from "./NewsCard.vue";
import PeriodPicker from "./PeriodPicker.vue";

const props = defineProps<{ companies: string[] }>();
const coOptions = LIVE_NEWS_COMPANIES.map((c) => ({ value: c, label: c }));
const first = props.companies.map(companyLabel).find((c) => (LIVE_NEWS_COMPANIES as readonly string[]).includes(c));
const company = ref<string>(first ?? "SKT");
const q = ref("");
// 지금 보이는 결과의 회사 · 검색어: 고르기는 입력창이 아니라 이 값으로 보낸다
const shown = ref<{ company: string; q: string; items: LiveNews[] } | null>(null);
const st = ref<"" | "loading">(""), err = ref("");
// 고른 기사 ID(= 응답 articleId = 카드 id). 같은 기사를 다시 골라도 같은 ID라 한 번만 표시된다
const picked = ref(new Set<string>()), pinning = ref(""), note = ref("");
let run = 0;

async function search() {
  const s = q.value.trim();
  if (!s || st.value) return;
  const id = ++run, co = company.value;
  st.value = "loading"; err.value = "";
  try {
    const items = await api.liveNews(co, s);
    if (id === run) shown.value = { company: co, q: s, items };
  } catch (e) {
    if (id === run) err.value = liveNewsError(e);
  } finally {
    if (id === run) st.value = "";
  }
}

async function pin(x: LiveNews) {
  if (!shown.value || pinning.value) return;
  pinning.value = x.id; err.value = "";
  try {
    // item은 받은 그대로 보낸다(고치지 않음)
    const r = await api.pinNews(shown.value.company, shown.value.q, x.item);
    picked.value = new Set(picked.value).add(r.articleId);
    note.value = r.note;
  } catch (e) {
    err.value = liveNewsError(e);
  } finally {
    pinning.value = "";
  }
}

// 카드 모양은 적재된 뉴스와 같게(NewsCard). 가짜 모드는 company가 비어 오므로 검색한 회사로 채운다
const asDoc = (x: LiveNews): Doc => ({ id: x.id, kind: "news", company: x.company || shown.value!.company, title: x.title, publisher: x.publisher,
  date: x.date, summary: x.summary, figures: [], url: x.url, tags: [] });
</script>

<template>
  <div class="nlive">
    <form class="nlive-form" role="search" aria-label="뉴스 실시간 검색" @submit.prevent="search">
      <PeriodPicker class="source-filter" :model-value="company" :label="company" :options="coOptions" align="left"
        aria-label="실시간 검색 회사" @update:model-value="(v) => company = v" />
      <input v-model="q" type="search" :maxlength="LIVE_NEWS_QUERY_MAX" placeholder="최신 기사 실시간 검색" aria-label="실시간 검색어" @keydown.esc.stop="q = ''">
      <button type="submit" class="act-btn" :disabled="!q.trim() || st === 'loading'">{{ st === "loading" ? "찾는 중" : "검색" }}</button>
    </form>
    <p class="ai-notice" role="note">검색어는 네이버 뉴스 검색으로 보냅니다. 결과는 저장되지 않으며, 고른 기사는 다음 데이터 적재 뒤 자료 검색과 캔버스에 놓을 수 있어요.</p>
    <p v-if="err" class="nlive-msg err" role="alert">{{ err }}</p>
    <p v-if="note" class="nlive-msg" role="status">{{ note }}</p>
    <template v-if="shown">
      <p class="nlive-count">실시간 검색 결과 <b>{{ shown.items.length }}</b>건 · {{ shown.company }} '{{ shown.q }}'</p>
      <div class="news" :aria-busy="st === 'loading'">
        <NewsCard v-for="x in shown.items" :key="x.id" :doc="asDoc(x)" live placeholder title="실시간 결과는 고른 뒤 다음 데이터 적재 때 캔버스에 놓을 수 있어요">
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
