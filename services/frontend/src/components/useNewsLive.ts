// 뉴스 실시간 검색 · 기사 고르기 상태(#694, NewsLive.vue). 화면 없이 테스트할 수 있게 따로 둔다.
import { ref, watch } from "vue";
import { api, companyLabel, liveNewsError } from "../api";
import { companyNames } from "../companies";
import type { LiveNews, LiveNewsSort } from "../sync/http";

/** 캔버스 회사 중 실시간 검색이 받는 첫 회사(없으면 목록의 첫 회사). */
export const liveDefaultCompany = (companies: string[]) =>
  companies.map(companyLabel).find((c) => companyNames.value.includes(c)) ?? companyNames.value[0] ?? "";

/** companies: 캔버스 회사. 사용자가 회사를 직접 고르기 전까지는 캔버스 회사가 바뀌면 기본 회사도 따라간다 */
export function useNewsLive(companies: () => string[]) {
  const company = ref(liveDefaultCompany(companies()));
  let chosen = false;
  watch(() => liveDefaultCompany(companies()), (c) => { if (!chosen) company.value = c; });
  const choose = (c: string) => { chosen = true; company.value = c; };
  const q = ref("");
  // 정렬(#734): 최신순(date, 기본) · 관련도순(sim, 과거 기사). 바꾸면 보이는 결과를 같은 검색으로 다시 찾는다
  const sort = ref<LiveNewsSort>("date");
  // 지금 보이는 결과: company는 서버가 정한 회사(null = 검색어에서 못 찾음), asked는 보낸 회사(자동 호출은 없음).
  // 고르기는 입력창이 아니라 이 값으로 보내고, 정렬을 바꿀 때도 같은 방식(asked)으로 다시 찾는다
  const shown = ref<{ company: string | null; asked?: string; q: string; sort: LiveNewsSort; items: LiveNews[] } | null>(null);
  const st = ref<"" | "loading">(""), err = ref("");
  // 고른 기사 ID(= 응답 articleId = 카드 id). 같은 기사를 다시 골라도 같은 ID라 한 번만 표시된다
  // pinning: 고르는 중인 기사 ID. 기사마다 따로 진행한다(끌어 놓기 · 두 번 누르기는 막지 않으므로 겹쳐도 빠지지 않게, #823 리뷰)
  const picked = ref(new Set<string>()), pinning = ref(new Set<string>()), note = ref("");
  // 썸네일(#822): 기사 주소 → 원문 썸네일(null = 없음). 목록을 먼저 보인 뒤 한 번 받아 채운다. 새 결과가 뜨면 비우고 다시 받는다
  const thumbs = ref<Record<string, string | null>>({});
  let run = 0;

  async function find(s: string, so: LiveNewsSort, asked?: string) {
    if (!s || st.value) return;
    const id = ++run;
    // 지난 고르기 안내는 새 결과 위에 남기지 않는다
    st.value = "loading"; err.value = ""; note.value = "";
    try {
      const r = await api.liveNews(s, so, asked);
      if (id === run) { shown.value = { company: r.company, asked, q: s, sort: so, items: r.items }; thumbs.value = {}; void fillThumbs(id, r.items); }
    } catch (e) {
      if (id === run) err.value = liveNewsError(e);
    } finally {
      if (id === run) st.value = "";
    }
  }
  // 썸네일 채우기: 목록을 막지 않는다. 늦게 온 이전 검색의 응답은 버리고(run), 실패하면 그대로 둔다(언론사 첫 글자)
  async function fillThumbs(id: number, items: LiveNews[]) {
    const urls = [...new Set(items.map((x) => x.url).filter(Boolean))];
    if (!urls.length) return;
    try {
      const got = await api.liveThumbs(urls);
      if (id === run) thumbs.value = got;
    } catch { /* 썸네일은 없어도 목록을 쓴다(429 등도 조용히 첫 글자) */ }
  }

  // 수동 검색: 고른 회사로 좁힌다
  const search = () => find(q.value.trim(), sort.value, company.value);

  // 정렬을 바꾸면 보이는 결과가 있을 때만 같은 검색(검색어 · 보낸 회사)으로 다시 찾는다(검색 전에는 입력만 바꿔 둔다)
  function chooseSort(s: LiveNewsSort) {
    if (sort.value === s) return;
    sort.value = s;
    const x = shown.value;
    if (x) { q.value = x.q; if (x.asked) company.value = x.asked; void find(x.q, s, x.asked); }
  }

  // 자동 검색(#734 B안): 적재된 뉴스가 0건일 때 통합 검색어로 관련도순 실시간 검색을 한 번 부른다.
  // 회사는 보내지 않는다(서버가 검색어에서 정함, 화면은 파싱 안 함). 같은 검색어는 다시 부르지 않는다(서버 빈도 제한·60초 캐시와 맞춤)
  let lastAuto: string | null = null;
  async function autoSearch(query: string | undefined) {
    const s = query?.trim();
    if (!s || s === lastAuto) return;
    lastAuto = s;
    sort.value = "sim"; q.value = s;  // 과거 기사를 찾는 용도라 관련도순으로 시작
    await find(s, "sim");
  }

  async function pin(x: LiveNews) {
    const co = shown.value?.company, q0 = shown.value?.q;
    // 카드 누르기로 고르므로 고른 · 고르는 중인 같은 기사는 다시 보내지 않는다. 다른 기사는 진행 중이어도 따로 보낸다
    if (!co || !q0 || pinning.value.has(x.id) || picked.value.has(x.id)) return;
    pinning.value = new Set(pinning.value).add(x.id); err.value = "";
    try {
      // item은 받은 그대로 보낸다(고치지 않음)
      const r = await api.pinNews(co, q0, x.item);
      picked.value = new Set(picked.value).add(r.articleId);
      note.value = r.note;
    } catch (e) {
      err.value = liveNewsError(e);
    } finally {
      const left = new Set(pinning.value); left.delete(x.id); pinning.value = left;
    }
  }

  return { company, choose, q, sort, chooseSort, autoSearch, shown, st, err, picked, pinning, note, thumbs, search, pin };
}
