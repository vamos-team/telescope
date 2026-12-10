// 뉴스 실시간 검색 · 기사 고르기 상태(#694, NewsLive.vue). 화면 없이 테스트할 수 있게 따로 둔다.
import { ref, watch } from "vue";
import { api, companyLabel, liveNewsError, LIVE_NEWS_COMPANIES } from "../api";
import type { LiveNews, LiveNewsSort } from "../sync/http";

/** 캔버스 회사 중 실시간 검색이 받는 첫 회사(없으면 SKT). */
export const liveDefaultCompany = (companies: string[]) =>
  companies.map(companyLabel).find((c) => (LIVE_NEWS_COMPANIES as readonly string[]).includes(c)) ?? "SKT";

/** companies: 캔버스 회사. 사용자가 회사를 직접 고르기 전까지는 캔버스 회사가 바뀌면 기본 회사도 따라간다 */
export function useNewsLive(companies: () => string[]) {
  const company = ref(liveDefaultCompany(companies()));
  let chosen = false;
  watch(() => liveDefaultCompany(companies()), (c) => { if (!chosen) company.value = c; });
  const choose = (c: string) => { chosen = true; company.value = c; };
  const q = ref("");
  // 정렬(#734): 최신순(date, 기본) · 관련도순(sim, 과거 기사). 바꾸면 보이는 결과를 같은 회사·검색어로 다시 검색한다
  const sort = ref<LiveNewsSort>("date");
  // 지금 보이는 결과의 회사 · 검색어 · 정렬: 고르기는 입력창이 아니라 이 값으로 보낸다
  const shown = ref<{ company: string; q: string; sort: LiveNewsSort; items: LiveNews[] } | null>(null);
  const st = ref<"" | "loading">(""), err = ref("");
  // 고른 기사 ID(= 응답 articleId = 카드 id). 같은 기사를 다시 골라도 같은 ID라 한 번만 표시된다
  const picked = ref(new Set<string>()), pinning = ref(""), note = ref("");
  let run = 0;

  async function search() {
    const s = q.value.trim();
    if (!s || st.value) return;
    const id = ++run, co = company.value, so = sort.value;
    // 지난 고르기 안내는 새 결과 위에 남기지 않는다
    st.value = "loading"; err.value = ""; note.value = "";
    try {
      const items = await api.liveNews(co, s, so);
      if (id === run) shown.value = { company: co, q: s, sort: so, items };
    } catch (e) {
      if (id === run) err.value = liveNewsError(e);
    } finally {
      if (id === run) st.value = "";
    }
  }

  // 정렬을 바꾸면 보이는 결과가 있을 때만 같은 회사·검색어로 다시 검색한다(검색 전에는 입력만 바꿔 둔다)
  function chooseSort(s: LiveNewsSort) {
    if (sort.value === s) return;
    sort.value = s;
    if (shown.value) { company.value = shown.value.company; q.value = shown.value.q; void search(); }
  }

  // 자동 검색(#734): 적재된 뉴스가 0건일 때 통합 검색어로 관련도순 실시간 검색을 한 번 부른다.
  // 같은 검색어는 다시 부르지 않는다(서버 빈도 제한·60초 캐시와 맞춤). 사용자가 토글로 정렬은 바꿀 수 있다
  let lastAuto: string | null = null;
  async function autoSearch(query: string | undefined) {
    const s = query?.trim();
    if (!s || s === lastAuto) return;
    lastAuto = s;
    sort.value = "sim"; q.value = s;  // 과거 기사를 찾는 용도라 관련도순으로 시작
    await search();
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

  return { company, choose, q, sort, chooseSort, autoSearch, shown, st, err, picked, pinning, note, search, pin };
}
