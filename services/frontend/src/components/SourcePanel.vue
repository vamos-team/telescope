<script setup lang="ts">
// 캔버스 오른쪽 사이드바: 자료 검색 (하단 도구 "자료 추가", ⌘K)
// - 위 탭 2개: 둘러보기(단일 스크롤: 요약 → 실적 → 수익성 → 성장성 → 안정성 → 현금·투자 → 동종사 → 연간 인사이트) / 공시·뉴스(단일 스크롤: 재무제표 · 보고서 · IR · 뉴스)
// - 헤더 우측: 둘러보기는 회사, 공시·뉴스는 분기(전체 또는 한 분기). 둘러보기의 연간|분기는 헤더 아래 오른쪽에 떠 있고 내려 읽으면 숨음.
//   가운데는 지금 보는 섹션 이름이며 누르면 섹션 목록이 그라데이션 블러 위에 펼쳐짐
// - 아래 고정 검색창: 입력하는 즉시 통합 검색(재무제표 + 보고서 + IR + 뉴스, 실제 서비스는 임베딩 검색 자리). Esc = 검색 지우고 탭 화면으로
// - 검색창을 고르고 검색어가 없으면 검색창 위에 추천 검색어 3개 팝업(탭 · 탭 내용은 그대로). 입력하거나 선택이 풀리면 사라짐 (검색 결과는 Esc 전까지 유지)
// - 항목은 끌어서 캔버스에 놓음 (두 번 누르면 캔버스 가운데에 올림). 선택 목록 · 추가하기 없음
// - 검색창 왼쪽 +: 데이터 입력 창 (포맷 · 회사 검증 뒤 사내 자료 카드로)
import { ref, watch, computed, nextTick, onBeforeUnmount } from "vue";
import { isImeKey } from "./ime";
import { api, companyLabel, NEWS_LIST_LIMIT, defaultDocQuarter, defaultFilingVersion, docAfterCutoff, docQuarter, docQuarters, docTitle, filingAfterCutoff, filingQuarter, statementOf, STATEMENT_NAMES, groupDocsByKind, KIND_LABEL, parseTableTitle, periodLabel, sortFilingsByCutoff, type DocGroup, type SearchResult, type Doc } from "../api";
import { displayQuarter, quarterIndex } from "../local/period";
import { useCanvas } from "../stores/canvas";
import { FILING_SYNC_MODE } from "../sync/config";
import { companies as targets, companyNames, listedNames } from "../companies";
import type { FinPeriod } from "../local/dart";
import { BROWSE_SECTIONS, SOURCE_TABS, panelOf, v2PanelId, type BrowseParams, type SourceTab, type V2Kind } from "../local/dashboard";
import DashPanel from "./DashPanel.vue";
import SourceOverlay from "./SourceOverlay.vue";
import PeriodPicker from "./PeriodPicker.vue";
import CompanyTag from "./CompanyTag.vue";
import NewsCard from "./NewsCard.vue";
import NewsLive from "./NewsLive.vue";
import { needsNewsLoad } from "./newsBrowse";
import { pickSuggestions } from "./suggest";
import DataInputDialog from "./DataInputDialog.vue";
import SkeletonBlock from "./SkeletonBlock.vue";
import AnalystViewBody from "./AnalystViewBody.vue";
import type { AnalystViewRun } from "./analystView";
import { loadAnnualAnalystView, type AnnualInsight } from "../sync/analystView";

// 캔버스로 보내는 항목. 끌기 데이터(application/x-canvas)와 "추가하기"가 같은 모양을 씀
// analyst: 둘러보기 연간 인사이트의 애널리스트 Agent 결과(runId). 캔버스에 놓으면 근거 테이블 카드와 함께 놓인다(#658)
export interface Pick { key: string; label: string; tag: string; src: string; kind: "doc" | "table" | "dash" | "analyst";
  id?: string; tableId?: string; rows?: number[]; cols?: number[]; panel?: string; runId?: string }

const props = defineProps<{ open: boolean }>();
const emit = defineEmits<{ close: []; add: [items: Pick[]] }>();
const cv = useCanvas();
const A = api.analysis;
const TABS = SOURCE_TABS;
const tab = ref<SourceTab>("browse");
const q = ref(""), sq = ref(""), input = ref<HTMLInputElement>(), inputOpen = ref(false), focused = ref(false);
const dart = ref<SearchResult[]>([]), irar = ref<Doc[]>([]), found = ref<Doc[]>([]);
const pickedVer = ref<Record<string, string>>({});
// 서버 공시 모드: IR·AR 묶음은 서버 공용 문서(공시 원문·잠정실적 포함), 뉴스는 서버 뉴스 조회(#612)
const SERVER_DOCS = FILING_SYNC_MODE === "server";
const IRAR: Doc["kind"][] = SERVER_DOCS ? ["ir", "prelim", "ar", "dart"] : ["ir", "ar"];
type Sec = "dart" | "irar" | "news";
const st = ref<Record<Sec, "" | "loading" | "error">>({ dart: "", irar: "", news: "" });
// 둘러보기 탭 상태: 헤더 파라미터(연간/분기 · 회사) + 요약표 접기/펼치기. 기준은 연결, 표시 단위는 억원 고정
const firstCo = () => (listedNames.value.includes(A.focus) ? A.focus : listedNames.value[0] ?? A.focus);
const browseCo = ref(firstCo());
watch(listedNames, (xs) => { if (!xs.includes(browseCo.value)) browseCo.value = firstCo(); });  // 대상 회사에서 빠졌으면 첫 회사로(#903)
const browsePeriod = ref<FinPeriod>("y");
const expandedTables = ref<Record<string, boolean>>({});
const activeSec = ref<string>(BROWSE_SECTIONS[0].id);
const pickedPanel = ref<string | null>(null);
const stageEl = ref<HTMLElement | null>(null);
const coOptions = computed(() => listedNames.value.map((c) => ({ value: c, label: c })));
const browseParams = computed<BrowseParams>(() => ({
  company: browseCo.value,
  period: browsePeriod.value,
  basis: "consolidated",
  unit: "eok",
}));
const toggleTable = (k: string) => { expandedTables.value = { ...expandedTables.value, [k]: !expandedTables.value[k] }; };
const panelId = (kind: V2Kind) => v2PanelId(kind, browseParams.value);
// 연간 인사이트(#658): 지금 회사의 연간 애널리스트 Agent 결과. 회사를 바꾸면 다시 읽는다(로딩 · 실패 · 결과 없음)
const INSIGHT_YEAR = 2025;
const insight = ref<AnnualInsight | "loading" | "error">("loading");
function loadInsight() {
  const co = browseCo.value;
  insight.value = "loading";
  loadAnnualAnalystView(co, INSIGHT_YEAR).then((r) => { if (browseCo.value === co) insight.value = r; }, () => { if (browseCo.value === co) insight.value = "error"; });
}
watch(browseCo, loadInsight, { immediate: true });
const insightRun = computed(() => (typeof insight.value === "object" && insight.value.status === "READY" ? insight.value.run : null));
const insightStatus = computed(() => (typeof insight.value === "object" ? insight.value.status : insight.value));
// 캔버스로 옮기면 의견 카드와 근거 표 카드를 함께 놓는다(서버 캔버스는 #679 to-canvas로 캔버스 실행을 만든 뒤, App.vue placeAnalyst)
const INSIGHT_DROP_NOTE = "캔버스로 옮기면 근거 표 카드와 함께 놓여요";
const analystPick = (r: AnalystViewRun): Pick => ({ key: `analyst:${r.id}`, label: r.title || "애널리스트 Agent", tag: "애널리스트 Agent", src: "ai", kind: "analyst", runId: r.id });
const selectPanel = (id: string, e: MouseEvent) => { if (!inner(e)) pickedPanel.value = id; };
// 헤더 목차: 두 탭 모두 [data-sec] 섹션을 한 스크롤에 두고, 지금 보이는 섹션을 강조한다
// 끝쪽 섹션은 맨 위까지 올라오지 못하므로, 목차로 이동한 뒤에는 사용자가 직접 본문을 움직이기 전까지 누른 항목을 강조한다
let jumped = false;
const unpin = () => { jumped = false; };
const updateActiveSec = () => {
  const el = stageEl.value;
  if (!el || sq.value || jumped) return;
  const secs = Array.from(el.querySelectorAll<HTMLElement>("[data-sec]"));
  const threshold = el.getBoundingClientRect().top + 36;
  const current = el.scrollTop < 16 ? secs[0]
    : el.scrollTop + el.clientHeight >= el.scrollHeight - 24 ? secs[secs.length - 1]
    : secs.filter((s) => s.getBoundingClientRect().top <= threshold).pop() ?? secs[0];
  if (current) activeSec.value = current.dataset.sec!;
};
watch([() => props.open, tab, sq, browseCo, browsePeriod], () => { void nextTick(updateActiveSec); }, { immediate: true });
// 공시·뉴스 탭 상태 (docs에는 쓰지 않고 캔버스에 올릴 때 pkDoc으로 등록)
const browseDocs = ref<Doc[]>([]);
const browseSt = ref<"" | "loading" | "error">("");
const browseLoaded = ref(false);
// 공시·뉴스 탭 섹션: 재무제표 · 보고서 · IR · 뉴스
const DOC_SIDES = { 재무제표: ["dart"], 보고서: ["dart", "prelim"], IR: ["ir", "ar"], 뉴스: ["news"] } as const satisfies Record<string, readonly Doc["kind"][]>;
type DocSide = keyof typeof DOC_SIDES;
const sides = Object.keys(DOC_SIDES) as DocSide[];
const toc = computed(() => tab.value === "browse"
  ? BROWSE_SECTIONS.map((section) => ({ value: section.id, label: section.label }))
  : sides.map((side) => ({ value: side, label: side })));
const headerMid = computed(() => (toc.value.find((x) => x.value === activeSec.value) ?? toc.value[0]).label);
const tocOpen = ref(false), tocBtn = ref<HTMLButtonElement | null>(null), tocEl = ref<HTMLElement | null>(null);
function closeToc() { tocOpen.value = false; tocBtn.value?.focus({ preventScroll: true }); }
function escToc(e: KeyboardEvent) { if (tocOpen.value) { e.stopPropagation(); closeToc(); } }
// 열면 지금 항목(없으면 첫 항목)으로 포커스를 옮긴다
async function toggleToc() {
  tocOpen.value = !tocOpen.value;
  if (!tocOpen.value) return;
  await nextTick();
  (tocEl.value?.querySelector<HTMLElement>("[aria-current]") ?? tocEl.value?.querySelector<HTMLElement>("button"))?.focus({ preventScroll: true });
}
// 포커스나 포인터가 목차 · 트리거 바깥으로 가면 닫고, 포커스는 옮겨 간 대상에 남긴다
const inToc = (n: EventTarget | null) => n instanceof Node && !!(tocEl.value?.contains(n) || tocBtn.value?.contains(n));
function tocFocusOut(e: FocusEvent) { if (e.relatedTarget && !inToc(e.relatedTarget)) tocOpen.value = false; }
function tocOutside(e: PointerEvent) { if (!inToc(e.target)) tocOpen.value = false; }
watch(tocOpen, (o) => {
  if (o) document.addEventListener("pointerdown", tocOutside, true);
  else document.removeEventListener("pointerdown", tocOutside, true);
});
onBeforeUnmount(() => document.removeEventListener("pointerdown", tocOutside, true));
// 목록이 패널보다 길어 스크롤되면 목록 안의 휠은 스크롤에 쓰고, 그 밖의 휠은 목차를 닫는다
function tocWheel(e: WheelEvent) {
  const ul = (e.target as Element).closest("ul");
  if (!ul || ul.scrollHeight <= ul.clientHeight) closeToc();
}
watch([tab, sq, () => props.open], () => { tocOpen.value = false; });
function jumpSection(value: string) {
  const id = tab.value === "browse" ? `bsec-${value}` : `doc-${value}`;
  const section = document.getElementById(id);
  if (!section || !stageEl.value?.contains(section)) return;
  jumped = true;
  activeSec.value = value;
  section.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" });
}
// 탭을 바꾸거나 패널을 다시 열면 맨 위에서 시작한다(다시 열면 스크롤 요소가 새로 만들어짐)
watch([tab, () => props.open], () => { unpin(); if (stageEl.value) stageEl.value.scrollTop = 0; });
// 재무제표: 공시 표 검색(통합 검색 재무제표와 같은 API)으로 회사마다 재무상태표 · 손익계산서 · 현금흐름표를 찾고,
// 통합 검색과 같은 방식(회사 + 표 이름 + 기준 한 줄 + 분기별 토글)으로 묶는다
const STATEMENT_QUERIES = [["재무상태표", "자산총계"], ["손익계산서", "영업이익"], ["현금흐름표", "영업활동현금흐름"]] as const;
// 공시 재무 데이터는 비상장(SK브로드밴드)을 정식 이름으로 적으므로 검색어도 그 이름을 쓴다(backend company-master.md 5.2)
const stmtCompanies = () => targets.value.map((c) => (c.listed ? c.shortName : c.name));
const stmts = ref<SearchResult[]>([]);
const stmtSt = ref<"" | "loading" | "error">("");
const stmtLoaded = ref(false);
// 일부 요청만 실패하면 받은 표는 보여 주고, 목록 위에 다시 시도를 띄운다(다시 시도한 결과는 table_id로 합침)
const stmtPartial = ref(false);
let stmtRun = 0;  // 요청 번호. 늦게 끝난 앞 요청(옛 회사 목록)이 새 결과를 덮지 않게
async function loadStatements(force = false) {
  if (!force && (stmtLoaded.value || stmtSt.value === "loading")) return;
  const id = ++stmtRun;
  stmtSt.value = "loading";
  try {
    const got = await Promise.allSettled(stmtCompanies().flatMap((co) => STATEMENT_QUERIES.map(([, q]) => api.searchQuestion(`${co} ${q}`))));
    if (id !== stmtRun) return;
    if (got.every((x) => x.status === "rejected")) throw new Error("statements");
    const groups = new Map<string, Map<string, SearchResult>>();
    for (const r of stmts.value) for (const v of r.versions ?? [r]) {
      const gKey = `${companyLabel(v.company)}|${filingName(v)}|${v.basis}`;
      let byId = groups.get(gKey);
      if (!byId) groups.set(gKey, byId = new Map());
      byId.set(v.table_id, v);
    }
    for (const x of got) {
      if (x.status !== "fulfilled") continue;
      for (const r of x.value) {
        for (const v of r.versions ?? [r]) {
          const stName = statementOf(v);
          if (!stName) continue;
          const gKey = `${companyLabel(v.company)}|${filingName(v)}|${v.basis}`;
          let byId = groups.get(gKey);
          if (!byId) groups.set(gKey, byId = new Map());
          if (!byId.has(v.table_id)) byId.set(v.table_id, v);
        }
      }
    }
    const merged: SearchResult[] = [];
    for (const byId of groups.values()) {
      const vers = [...byId.values()].sort((a, b) => b.period.localeCompare(a.period) || b.table_id.localeCompare(a.table_id));
      merged.push({ ...vers[0], versions: vers });
    }
    stmts.value = merged;
    stmtPartial.value = got.some((x) => x.status === "rejected");
    stmtLoaded.value = !stmtPartial.value;
    stmtSt.value = "";
  } catch { if (id === stmtRun) stmtSt.value = "error"; }
}
// 회사 목록이 바뀌면 앞 결과와 진행 중인 요청을 버리고 새 목록으로 처음부터 찾는다(합치면 빠진 회사의 표가 남는다)
watch(() => stmtCompanies().join(), () => {
  stmtRun++;
  stmts.value = []; stmtSt.value = ""; stmtLoaded.value = stmtPartial.value = false;
  if (props.open && tab.value === "docs") void loadStatements();
});
let browseRun = 0;
async function loadBrowseDocs(force = false) {
  if (!force && (browseLoaded.value || browseSt.value === "loading")) return;
  const id = ++browseRun;
  browseSt.value = "loading";
  try {
    const xs = await api.searchDocs("", IRAR);
    if (id !== browseRun) return;
    browseDocs.value = xs.map((x) => x.doc);
    browseLoaded.value = true;
    browseSt.value = "";
  } catch {
    if (id !== browseRun) return;
    browseSt.value = "error";
  }
}
watch([tab, () => props.open], ([t, o]) => { if (o && t === "docs") { loadBrowseDocs(); loadStatements(); } });

// 추천 기준: 캔버스 표·문서 카드의 회사, 카드 개념 태그. 캔버스가 비면 분석 대상 회사(focus)
const companies = computed(() => {
  const cos = new Set<string>();
  for (const c of cv.cards) {
    if (c.kind === "table") {
      try { cos.add(api.tableInfo(c.tableId).company); } catch { /* 삭제되거나 오래된 원본 표 */ }
    }
    if (c.kind === "doc") { const co = api.docs.get(c.docId)?.company; if (co && !/3사|업계/.test(co)) cos.add(co); }
  }
  return cos.size ? [...cos] : [A.focus];
});
const tags = computed(() => [...new Set(Object.values(cv.tags).flat())]);
// 통합 검색: 입력하는 즉시(짧게 묶어서) 공시 · IR·AR · 뉴스를 함께 찾음. 입력을 다 지우면 탭 화면으로
let timer = 0, runId = 0;
async function search() {
  const s = q.value.trim(); sq.value = s;
  if (!s) return;
  // 새 검색은 이전 결과를 비우고 묶음마다 찾는 중으로 시작한다
  const id = ++runId;
  dart.value = []; irar.value = []; found.value = []; pickedVer.value = {};
  st.value = { dart: "loading", irar: "loading", news: "loading" };
  // 묶음마다 따로 받는다: 하나가 실패해도 나머지는 보이고, 실패한 묶음만 오류 표시. 더 새 검색이 시작되면 버림(같은 검색어 재검색 포함)
  const live = () => id === runId && q.value.trim() === s;
  const run = <T>(k: Sec, req: Promise<T>, set: (x: T | null) => void) => req.then(
    (x) => { if (live()) { set(x); st.value[k] = ""; } },
    () => { if (live()) { set(null); st.value[k] = "error"; } });
  await Promise.all([
    run("dart", api.searchQuestion(s), (d) => { dart.value = d ?? []; }),
    run("irar", api.searchDocs(s, IRAR), (x) => { irar.value = x?.map((y) => y.doc) ?? []; }),
    run("news", api.searchDocs(s, ["news"]), (x) => { found.value = x?.map((y) => y.doc) ?? []; }),
  ]);
}
watch(q, () => { clearTimeout(timer); if (!q.value.trim()) { sq.value = ""; return; } timer = window.setTimeout(search, 150); });
// Esc: 검색어를 지우고 입력창 선택을 풀어 탭 화면으로 (캔버스 Esc 처리로 넘기지 않음)
function esc(e: KeyboardEvent) { e.stopPropagation(); if (isImeKey(e)) return; q.value = ""; sq.value = ""; input.value?.blur(); }

// 추천 검색어: 캔버스 회사 × 개념(캔버스가 비면 분석 대상 회사 × 전체 개념) 중 공시 · IR·AR · 뉴스에서 결과가 나오는 것을 하나씩, 겹치지 않게 3개
const SUGG = [["dart", "재무제표"], ["irar", "보고서 · IR"], ["news", "뉴스"]] as const;
const sugg = ref<{ t: string; kind: string }[]>([]);
// 후보 검색어별 결과 개수는 패널이 떠 있는 동안 재사용한다: 입력창을 다시 열 때 같은 회사 · 개념 조합으로 서버를 또 부르지 않음.
// 실패는 캐시하지 않고 결과 없음으로 본다. ponytail: 데이터 판이 바뀌어도 패널을 다시 만들 때까지 개수 유지(추천 노출 여부에만 쓰임)
// 칸(공시 · IR·AR · 뉴스)별로 따로 부르고 캐시한다: 이미 찬 칸은 뒤 후보에서 검색하지 않음(#417)
type SuggKind = (typeof SUGG)[number][0];
const SUGG_SEARCH: Record<SuggKind, (t: string) => Promise<unknown[]>> = {
  dart: (t) => api.searchQuestion(t), irar: (t) => api.searchDocs(t, IRAR), news: (t) => api.searchDocs(t, ["news"]),
};
const suggHits = new Map<string, Promise<number>>();
function countOf(t: string, k: SuggKind): Promise<number> {
  const key = `${k}|${t}`;
  let h = suggHits.get(key);
  if (!h) {
    h = SUGG_SEARCH[k](t).then((xs) => xs.length);
    suggHits.set(key, h);
    h.catch(() => suggHits.delete(key));
  }
  return h.catch(() => 0);
}
async function suggest() {
  const names = (tags.value.length ? tags.value : Object.keys(A.tag_names)).map(api.tagName);
  const cands = [...new Set(companies.value.flatMap((co) => names.map((n) => `${co} ${n}`)))].slice(0, 16);  // ponytail: 후보 16개만 검사, 개념이 많아져 추천이 빈약하면 늘리기
  sugg.value = await pickSuggestions(cands, countOf, SUGG);
}
function onFocus() { focused.value = true; hi.value = -1; suggest(); }
// 추천 검색어는 입력창 포커스를 둔 채 ↑ · ↓로 고르고 Enter로 검색 (Tab은 기본 포커스 이동)
const hi = ref(-1);
const showSugg = computed(() => focused.value && !q.value && sugg.value.length > 0);
function moveHi(d: number) { if (!showSugg.value) return; const n = sugg.value.length + 1; hi.value = (hi.value + 1 + d + n) % n - 1; }  // -1 = 고르지 않음
function pickHi(e: KeyboardEvent) { if (isImeKey(e)) return; if (showSugg.value && hi.value >= 0) { e.preventDefault(); q.value = sugg.value[hi.value].t; hi.value = -1; } }
// 사이드바를 다시 열면 지난 검색을 지우고 탭 화면부터
watch(() => props.open, (o) => { if (o) { q.value = ""; sq.value = ""; } });

// 공시·뉴스 탭 관련 뉴스: 서버 모드는 캔버스 회사로 뉴스 목록 API(#612), 로컬은 예시 추천
const browseNews = ref<Doc[]>([]), newsCapped = ref(false), newsSt = ref<"" | "loading" | "error">("");
let newsRun = 0, newsKey: string | null = null;
async function loadBrowseNews() {
  const id = ++newsRun;
  newsKey = companies.value.join();
  newsSt.value = "loading";
  try {
    const xs = await api.newsByCompany(companies.value);
    if (id === newsRun) { browseNews.value = xs.docs; newsCapped.value = xs.capped; newsSt.value = ""; }
  } catch { if (id === newsRun) newsSt.value = "error"; }
}
watch([tab, () => props.open, () => companies.value.join()], ([t, o, key]) => {
  if (SERVER_DOCS && o && t === "docs" && needsNewsLoad(key, newsKey, browseNews.value.length > 0, newsSt.value)) loadBrowseNews();
}, { immediate: true });
const news = computed(() => SERVER_DOCS ? browseNews.value : api.recommend(companies.value, tags.value, ["news"]).map((x) => x.doc));
const newsAfter = (d: Doc) => docAfterCutoff(d, cv.pageQuarter);
const selectedQuarter = ref("all");
const filingQuarterIndex = (r: SearchResult) => quarterIndex(filingQuarter(r) ?? r.period);
const materialQuarter = (d: Doc) => quarterIndex(docQuarter(d) ?? undefined) ?? quarterIndex(d.date);
const quarterOptions = computed(() => {
  const quarters = new Set([
    ...stmts.value.flatMap((r) => (r.versions ?? [r]).map(filingQuarterIndex)),
    ...browseDocs.value.map(materialQuarter),
    ...news.value.map(materialQuarter),
  ].filter((value): value is number => value !== undefined));
  return [{ value: "all", label: "전체" }, ...[...quarters].sort((a, b) => b - a).map((q) => ({
    value: String(q), label: `${Math.floor((q - 1) / 4)}년 ${((q - 1) % 4) + 1}분기`,
  }))];
});
const quarterMatch = (q: number | undefined) => selectedQuarter.value === "all" || Number(selectedQuarter.value) === q;
const filteredNews = computed(() => news.value.filter((d) => quarterMatch(materialQuarter(d))));
const date = (d: string) => d.slice(2).replace(/-/g, ".");
// 요약이 없는 서버 공용 문서(제목·회사·발행일만): 사이드 패널은 메타 줄을 숨기므로 요약 자리에 종류 · 회사 · 발행일
const docSub = (d: Doc) => [KIND_LABEL[d.kind], d.company, date(d.date)].filter(Boolean).join(" · ");
// 공시 표 시점(periodLabel): 서버 표는 기말 날짜 → 3Q26 · 2025, 로컬 예시는 당분기 · 전분기 그대로.
// 기본 버전과 목록 순서는 페이지 기준 시점에 맞는 공시를 먼저 보여 준다(기준 시점 이후 안내는 원본 창에서 표시)
const filingPeriod = (r: SearchResult) => periodLabel(r.period);
const filingName = (r: SearchResult) => parseTableTitle(r.table_id, r.title, r.title_detail).name;
const sortedDart = computed(() => sortFilingsByCutoff(dart.value, cv.pageQuarter));
const activeResult = (r: SearchResult) =>
  r.versions?.find((v) => v.table_id === pickedVer.value[r.table_id]) ?? defaultFilingVersion(r, cv.pageQuarter);
const versionOptions = (r: SearchResult) => {
  const list = r.versions?.length ? r.versions : [r];
  const counts = new Map<string, number>();
  for (const v of list) {
    const p = filingPeriod(v) || v.period;
    counts.set(p, (counts.get(p) ?? 0) + 1);
  }
  return list.map((v) => {
    const p = filingPeriod(v) || v.period;
    const sd = (counts.get(p) ?? 0) > 1 ? parseTableTitle(v.table_id, v.title, v.title_detail).shortDetail : "";
    return { value: v.table_id, label: sd ? `${p} (${sd})` : p };
  });
};
const pickVersion = (r: SearchResult, tableId: string) => { pickedVer.value = { ...pickedVer.value, [r.table_id]: tableId }; };
const afterCutoff = (r: SearchResult) => filingAfterCutoff(r, cv.pageQuarter);
// 통합 검색 IR·AR 묶기(회사 + 종류 한 줄 + 분기 선택)
const irarGroups = computed(() => groupDocsByKind(irar.value));
// 검색 결과 분류는 공시 탭과 같게: 재무제표(공시 재무 데이터) · 보고서(공시 원문 · 잠정실적) · IR(IR · AR)
const DOC_SECS = (["보고서", "IR"] as const).map((label) => ({ label, kinds: DOC_SIDES[label] as readonly Doc["kind"][] }));
const docSecs = computed(() => DOC_SECS.map((x) => ({ ...x, groups: irarGroups.value.filter((g) => x.kinds.includes(g.doc.kind)) })));
// 보고서 · IR 묶음의 기본 버전: 기준 시점 분기 → 기준 시점 이하 최신 분기 → 최신(공시 표 기본 버전과 같은 규칙)
const defaultDocVersion = (g: DocGroup) => {
  const qd = defaultDocQuarter(docQuarters(g.versions), cv.pageQuarter);
  return g.versions.find((v) => (docQuarter(v) ?? "기타") === qd) ?? g.doc;
};
const activeDoc = defaultDocVersion;
// 공시·뉴스 탭: 재무제표 · 보고서 · IR은 통합 검색과 같은 행, 뉴스는 오른쪽 썸네일 줄. 분기는 헤더에서만 고른다
const coRank = (c: string) => { const i = companyNames.value.indexOf(companyLabel(c)); return i < 0 ? companyNames.value.length : i; };
const BASIS_ORDER = (b: string) => b === "연결" ? 0 : 1;
const filteredStmts = computed(() =>
  sortFilingsByCutoff(stmts.value.flatMap((r) => {
    if (selectedQuarter.value === "all") return [r];
    const versions = (r.versions ?? [r]).filter((v) => quarterMatch(filingQuarterIndex(v)));
    return versions.length ? [{ ...versions[0], versions }] : [];
  }), cv.pageQuarter)
    .sort((a, b) => coRank(a.company) - coRank(b.company)
      || STATEMENT_NAMES.indexOf(statementOf(a)!) - STATEMENT_NAMES.indexOf(statementOf(b)!)
      || BASIS_ORDER(a.basis) - BASIS_ORDER(b.basis)),
);
// 전체: 회사 + 종류당 기준 시점 문서 한 줄. 분기를 고르면 묶지 않고 그 분기 문서를 모두 보여 준다(줄에 분기 선택이 없어 숨는 문서가 없게)
const filteredDocGroups = computed(() => Object.fromEntries(sides.map((side) => {
  const kinds: readonly Doc["kind"][] = DOC_SIDES[side];
  const docs = browseDocs.value.filter((d) => kinds.includes(d.kind) && quarterMatch(materialQuarter(d)));
  const rows: DocGroup[] = selectedQuarter.value === "all" ? groupDocsByKind(docs) : docs.map((d) => ({ key: d.id, doc: d, versions: [d] }));
  return [side, rows.sort((a, b) => coRank(a.doc.company) - coRank(b.doc.company) || a.doc.company.localeCompare(b.doc.company) || b.doc.date.localeCompare(a.doc.date))];
})) as Record<DocSide, DocGroup[]>);
const stmtSub = (r: SearchResult) => {
  const hits = r.hits.slice(0, 4).map((h) => h.label).join(", ");
  return [hits || parseTableTitle(r.table_id, r.title, r.title_detail).detail, afterCutoff(r) ? "기준 시점 이후" : ""].filter(Boolean).join(" · ");
};
const span = (id: string) => `s${panelOf(id)?.span ?? 12}`;

// ---------- 항목 → Pick ----------
const docPick = (d: Doc): Pick => ({ key: "doc:" + d.id, label: docTitle(d), tag: KIND_LABEL[d.kind], src: d.kind, kind: "doc", id: d.id });
const tablePick = (r: SearchResult, rows = r.hits.map((h) => h.r), cols?: number[]): Pick =>
  ({ key: "tbl:" + r.table_id, label: `${r.company} ${r.title}`, tag: "공시", src: "dart", kind: "table", tableId: r.table_id, rows, cols });
const dashPick = (id: string): Pick => ({ key: "dash:" + id, label: panelOf(id)?.title ?? id, tag: "대시보드", src: "viz", kind: "dash", panel: id });

// 재무 데이터 행 → 원본 창에서 행 고르기 → 캔버스에 바로 올림 (원본 창 안에서 분기를 바꾸면 그 버전으로 올림)
const detailGroup = ref<SearchResult | null>(null);
const detail = computed(() => detailGroup.value ? activeResult(detailGroup.value) : null);
function picked(tableId: string, rows: number[], cols: number[]) {
  const target = detailGroup.value?.versions?.find((v) => v.table_id === tableId) ?? detail.value;
  if (target) emit("add", [tablePick(target, rows, cols)]);
  detailGroup.value = null;
}

// ---------- 끌어서 캔버스에 놓기 (두 번 누르면 가운데에 올림). 차트 안 조작 버튼(.nodrag)은 끌기 · 올리기 아님 ----------
const inner = (e: Event) => !!(e.target as HTMLElement).closest("a,button,input,label,select,.nodrag,.per-wrap,.per-pop");
function dragStart(p: Pick, e: DragEvent) {
  if (cv.readOnly || inner(e)) { e.preventDefault(); return; }
  e.dataTransfer!.setData("application/x-canvas", JSON.stringify([p]));
  e.dataTransfer!.effectAllowed = "copy";
}
const pk = (p: Pick) => ({ class: "pickable", draggable: !cv.readOnly, "data-src": p.src, title: "캔버스로 끌어 놓기 (두 번 누르면 가운데에 올림)",
  onDragstart: (e: DragEvent) => dragStart(p, e), onDblclick: (e: MouseEvent) => { if (!inner(e) && !cv.readOnly) emit("add", [p]); } });
// 문서 항목: 캔버스에 올리는 순간(끌기 시작 · 두 번 누르기) 화면에 보이는 그 문서를 docs에 등록한다. 서버 문서는 cacheServerDoc(다시 열 때 재조회 대상)
const pkDoc = (d: Doc) => {
  const h = pk(docPick(d)), keep = () => { if (api.docs.get(d.id) !== d) cv.cacheServerDoc(d); };  // 로컬 예시 문서는 이미 같은 객체
  return { ...h, onDragstart: (e: DragEvent) => { keep(); h.onDragstart(e); }, onDblclick: (e: MouseEvent) => { keep(); h.onDblclick(e); } };
};

const PH = "재무제표 · 보고서 · IR · 뉴스 통합 검색";
</script>
<template>
  <aside v-if="open" class="adder spanel" aria-label="자료 검색" @keydown.esc="escToc">
    <header class="sph" :class="{ 'has-sub': !sq }">
      <div v-if="!sq" class="tabs sphtabs" role="tablist" aria-label="자료 검색 보기">
        <button v-for="[k, l] in TABS" :key="k" role="tab" :aria-selected="tab === k" @click="tab = k">{{ l }}</button>
      </div>
      <button v-if="!sq" ref="tocBtn" type="button" class="sph-mid toc-btn" :aria-expanded="tocOpen" :aria-label="`자료 목차 (지금: ${headerMid})`" @click="toggleToc">{{ headerMid }}</button>
      <b v-else class="sph-mid" aria-live="polite">검색 결과</b>
      <!-- 열기 버튼(App의 .float.fr)이 있던 자리. 탭 · 검색 결과와 상관없이 늘 같은 자리에 둔다(#855) -->
      <button type="button" class="sph-close" data-tip="사이드바 닫기" aria-label="오른쪽 사이드바 닫기" @click="emit('close')">
        <svg viewBox="0 0 20 20" aria-hidden="true"><path d="m5.5 5.5 9 9m0-9-9 9" /></svg></button>
      <div v-if="!sq" class="sph-right">
        <div v-if="tab === 'browse'" class="seg browse-period" role="group" aria-label="기간 선택">
          <button type="button" :aria-pressed="browsePeriod === 'y'" @click="browsePeriod = 'y'">연간</button>
          <button type="button" :aria-pressed="browsePeriod === 'q'" @click="browsePeriod = 'q'">분기</button>
        </div>
        <PeriodPicker v-if="tab === 'browse'" class="source-filter" :model-value="browseCo" :label="browseCo"
          :options="coOptions" aria-label="회사 선택" @update:model-value="(v) => browseCo = v" />
        <PeriodPicker v-else class="source-filter" :model-value="selectedQuarter"
          :label="quarterOptions.find((q) => q.value === selectedQuarter)?.label ?? '전체'"
          :options="quarterOptions" aria-label="공시·뉴스 분기 선택" @update:model-value="(v) => selectedQuarter = v" />
      </div>
    </header>

    <!-- 헤더 목차: 아무 곳이나 누르거나 바깥으로 포커스가 가면 닫힘 -->
    <nav v-if="tocOpen" ref="tocEl" class="stoc" aria-label="자료 목차" @click="closeToc" @wheel.passive="tocWheel" @focusout="tocFocusOut">
      <ul>
        <li v-for="(x, i) in toc" :key="x.value" :style="{ '--d': i * 30 + 'ms' }">
          <button type="button" :aria-current="activeSec === x.value ? 'location' : undefined" @click="jumpSection(x.value)">{{ x.label }}</button>
        </li>
      </ul>
    </nav>

    <main ref="stageEl" class="stage" @scroll="updateActiveSec" @wheel.passive="unpin" @pointerdown="unpin" @keydown="unpin">
      <div class="inner dz">
        <!-- 통합 검색 결과 -->
        <template v-if="sq">
          <div class="sech first"><h3>재무제표 <small>{{ dart.length }}</small></h3></div>
          <div class="ilist">
            <article v-for="r in sortedDart" :key="r.table_id" class="irow" :class="{ sel: pickedPanel === `tbl:${r.table_id}` }" v-bind="pk(tablePick(activeResult(r)))" @click="selectPanel(`tbl:${r.table_id}`, $event)">
              <span class="lk">공시</span>
              <span class="src" data-src="dart">공시</span>
              <div class="tx">
                <div class="ftitle">
                  <CompanyTag :company="activeResult(r).company" />
                  <b class="tt">{{ filingName(activeResult(r)) }}</b>
                  <span v-if="activeResult(r).basis" class="basis-tag" :data-basis="activeResult(r).basis">{{ activeResult(r).basis }}</span>
                </div>
                <span>{{ activeResult(r).hits.slice(0, 4).map((h) => h.label).join(", ") }}</span>
              </div>
              <span class="meta">{{ [activeResult(r).basis, periodLabel(activeResult(r).period), activeResult(r).unit].filter(Boolean).join(" · ") }}</span>
              <div class="iacts">
                <button type="button" class="act-btn" @click.stop="detailGroup = r">원문</button>
                <PeriodPicker
                  v-if="filingPeriod(activeResult(r))"
                  :model-value="activeResult(r).table_id"
                  :label="filingPeriod(activeResult(r))"
                  :options="versionOptions(r)"
                  align="right"
                  aria-label="공시 분기 선택"
                  @update:model-value="(id) => pickVersion(r, id)"
                />
              </div>
            </article>
            <p v-if="st.dart === 'error'" class="none">공시를 불러오지 못했습니다.</p>
            <div v-else-if="st.dart === 'loading' && !dart.length" class="sskel" aria-busy="true" role="status" aria-label="재무제표를 찾는 중">
              <div v-for="i in 3" :key="i" class="sskel-row" aria-hidden="true">
                <div class="sskel-tx">
                  <div class="sskel-head"><SkeletonBlock width="38px" height="19px" radius="5px" /><SkeletonBlock width="58%" height="14px" /></div>
                  <SkeletonBlock width="76%" height="11px" />
                </div>
                <div class="sskel-acts"><SkeletonBlock width="42px" height="24px" radius="6px" /><SkeletonBlock width="56px" height="24px" radius="6px" /></div>
              </div>
            </div>
            <p v-else-if="!dart.length" class="none">일치하는 계정이 없습니다.</p>
          </div>
          <template v-for="sec in docSecs" :key="sec.label">
          <div class="sech"><h3>{{ sec.label }} <small>{{ sec.groups.length }}</small></h3></div>
          <div class="ilist">
            <article v-for="g in sec.groups" :key="g.key" class="irow" :class="{ sel: pickedPanel === `doc:${g.key}` }" v-bind="pkDoc(activeDoc(g))" @click="selectPanel(`doc:${g.key}`, $event)">
              <span class="lk">{{ KIND_LABEL[activeDoc(g).kind] }}</span>
              <span class="src" :data-src="activeDoc(g).kind">{{ KIND_LABEL[activeDoc(g).kind] }}</span>
              <div class="tx">
                <div class="ftitle">
                  <CompanyTag :company="activeDoc(g).company" />
                  <b class="tt" :title="activeDoc(g).title">{{ displayQuarter(activeDoc(g).title) }}</b>
                </div>
                <span>{{ [KIND_LABEL[activeDoc(g).kind], activeDoc(g).publisher, date(activeDoc(g).date), docAfterCutoff(activeDoc(g), cv.pageQuarter) ? "기준 시점 이후" : ""].filter(Boolean).join(" · ") }}</span>
              </div>
              <div class="iacts">
                <a v-if="activeDoc(g).url" class="act-btn" :href="activeDoc(g).url" target="_blank" rel="noopener" draggable="false" @click.stop>원본</a>
              </div>
            </article>
            <p v-if="st.irar === 'error'" class="none">{{ sec.label }} 자료를 불러오지 못했습니다.</p>
            <div v-else-if="st.irar === 'loading' && !sec.groups.length" class="sskel" aria-busy="true" role="status" :aria-label="`${sec.label} 자료를 찾는 중`">
              <div v-for="i in 2" :key="i" class="sskel-row" aria-hidden="true">
                <div class="sskel-tx">
                  <div class="sskel-head"><SkeletonBlock width="38px" height="19px" radius="5px" /><SkeletonBlock width="64%" height="14px" /></div>
                  <SkeletonBlock width="52%" height="11px" />
                </div>
                <div class="sskel-acts"><SkeletonBlock width="56px" height="24px" radius="6px" /></div>
              </div>
            </div>
            <p v-else-if="!sec.groups.length" class="none">{{ !SERVER_DOCS && sec.label === "보고서" ? "공시 원문 · 잠정실적은 서버 공시 모드에서만 보입니다." : `맞는 ${sec.label} 자료가 없습니다.` }}</p>
          </div>
          </template>
          <div class="sech"><h3>뉴스 <small>{{ found.length }}</small></h3></div>
          <div class="news">
            <NewsCard v-for="d in found" :key="d.id" :doc="d" :placeholder="!SERVER_DOCS" :after="newsAfter(d)" :selected="pickedPanel === `news:${d.id}`" v-bind="pkDoc(d)" @click="selectPanel(`news:${d.id}`, $event)" />
            <p v-if="st.news === 'error'" class="none">뉴스를 불러오지 못했습니다.</p>
            <div v-else-if="st.news === 'loading' && !found.length" class="sskel" aria-busy="true" role="status" aria-label="뉴스를 찾는 중">
              <div v-for="i in 2" :key="i" class="sskel-row" aria-hidden="true">
                <div class="sskel-tx">
                  <SkeletonBlock width="78%" height="14px" />
                  <SkeletonBlock width="46%" height="11px" />
                </div>
              </div>
            </div>
            <!-- 적재된 뉴스가 0건이면 같은 검색어를 실시간(관련도순)으로 자동 조회해 그 자리에 보여 준다(#734 B안).
                 회사는 보내지 않고 서버가 검색어에서 정한다. 안내 문구는 응답 company로 NewsLive가 가른다 -->
            <NewsLive v-else-if="!found.length" :companies="companies" :auto="sq" :place="pkDoc" />
          </div>
        </template>

        <!-- 공시·뉴스: 재무제표 · 보고서 · IR은 통합 검색과 같은 줄, 뉴스는 오른쪽 썸네일 줄 -->
        <template v-else-if="tab === 'docs'">
          <section v-for="side in sides" :id="`doc-${side}`" :key="side" :data-sec="side" class="doc-section">
          <div class="sech" :class="{ first: side === sides[0] }"><h3>{{ side }}</h3></div>
          <template v-if="side === '재무제표'">
            <!-- 일부 조회 실패: 표시할 줄이 있든 없든 안내와 다시 시도를 함께 띄운다(빈 목록이 실패 때문인지 알 수 있게) -->
            <div v-if="stmtPartial" class="none">일부 회사의 재무제표를 불러오지 못했습니다.
              <button type="button" class="retry-btn" :disabled="stmtSt === 'loading'" @click="loadStatements(true)">다시 시도</button></div>
            <div v-if="stmtSt === 'loading' && !stmts.length" class="sskel" aria-busy="true" role="status" aria-label="재무제표를 불러오는 중">
              <div v-for="i in 5" :key="i" class="sskel-row" aria-hidden="true">
                <div class="sskel-tx">
                  <div class="sskel-head"><SkeletonBlock width="38px" height="19px" radius="5px" /><SkeletonBlock width="54%" height="14px" /><SkeletonBlock width="34px" height="18px" radius="5px" /></div>
                  <SkeletonBlock width="72%" height="11px" />
                </div>
                <div class="sskel-acts"><SkeletonBlock width="42px" height="24px" radius="6px" /><SkeletonBlock width="56px" height="24px" radius="6px" /></div>
              </div>
            </div>
            <div v-else-if="stmtSt === 'error' && !stmts.length" class="none">
              재무제표를 불러오지 못했습니다.
              <button type="button" class="retry-btn" @click="loadStatements(true)">다시 시도</button>
            </div>
            <p v-else-if="!filteredStmts.length" class="none">재무제표가 없습니다.</p>
            <div v-else class="ilist">
              <article v-for="r in filteredStmts" :key="r.table_id" class="irow" :class="{ sel: pickedPanel === `stmt:${r.table_id}` }" v-bind="pk(tablePick(activeResult(r)))" @click="selectPanel(`stmt:${r.table_id}`, $event)">
                <span class="lk">공시</span>
                <span class="src" data-src="dart">공시</span>
                <div class="tx">
                  <div class="ftitle">
                    <CompanyTag :company="activeResult(r).company" />
                    <b class="tt">{{ filingName(activeResult(r)) }}</b>
                    <span v-if="activeResult(r).basis" class="basis-tag" :data-basis="activeResult(r).basis">{{ activeResult(r).basis }}</span>
                  </div>
                  <span>{{ stmtSub(activeResult(r)) }}</span>
                </div>
                <div class="iacts">
                  <button type="button" class="act-btn" @click.stop="detailGroup = r">원문</button>
                </div>
              </article>
            </div>
          </template>
          <template v-else-if="side === '뉴스'">
            <NewsLive :companies="companies" :place="pkDoc" />
            <div class="news">
              <NewsCard v-for="d in filteredNews" :key="d.id" :doc="d" :placeholder="!SERVER_DOCS" :after="newsAfter(d)" :selected="pickedPanel === `news:${d.id}`" v-bind="pkDoc(d)" @click="selectPanel(`news:${d.id}`, $event)" />
              <p v-if="newsSt === 'error' && !filteredNews.length" class="none">
                뉴스를 불러오지 못했습니다.
                <button type="button" class="retry-btn" @click="loadBrowseNews">다시 시도</button>
              </p>
              <div v-else-if="newsSt === 'loading' && !filteredNews.length" class="sskel" aria-busy="true" role="status" aria-label="뉴스를 불러오는 중">
                <div v-for="i in 2" :key="i" class="sskel-row" aria-hidden="true">
                  <div class="sskel-tx">
                    <SkeletonBlock width="78%" height="14px" />
                    <SkeletonBlock width="46%" height="11px" />
                  </div>
                </div>
              </div>
              <p v-else-if="!filteredNews.length" class="none">{{ newsCapped ? `회사별 최근 ${NEWS_LIST_LIMIT}건 중 맞는 뉴스가 없습니다.` : "맞는 뉴스가 없습니다." }}</p>
              <p v-else-if="newsCapped" class="none">회사별 최근 {{ NEWS_LIST_LIMIT }}건 기준입니다.</p>
            </div>
          </template>
          <div v-else-if="browseSt === 'loading' && !browseDocs.length" class="sskel" aria-busy="true" role="status" aria-label="공시 자료를 불러오는 중">
            <div v-for="i in 5" :key="i" class="sskel-row" aria-hidden="true">
              <div class="sskel-tx">
                <div class="sskel-head"><SkeletonBlock width="38px" height="19px" radius="5px" /><SkeletonBlock width="62%" height="14px" /></div>
                <SkeletonBlock width="50%" height="11px" />
              </div>
              <div class="sskel-acts"><SkeletonBlock width="56px" height="24px" radius="6px" /></div>
            </div>
          </div>
          <div v-else-if="browseSt === 'error' && !browseDocs.length" class="none">
            공시 자료를 불러오지 못했습니다.
            <button type="button" class="retry-btn" @click="loadBrowseDocs(true)">다시 시도</button>
          </div>
          <p v-else-if="!SERVER_DOCS && side !== 'IR'" class="none">공시 원문 · 잠정실적은 서버 공시 모드에서만 보입니다(로컬 예시 데이터에 없음).</p>
          <p v-else-if="!filteredDocGroups[side].length" class="none">{{ side }} 자료가 없습니다.</p>
          <div v-else class="ilist">
            <article v-for="g in filteredDocGroups[side]" :key="g.key" class="irow" :class="{ sel: pickedPanel === `bdoc:${g.key}` }" v-bind="pkDoc(activeDoc(g))" @click="selectPanel(`bdoc:${g.key}`, $event)">
              <span class="lk">{{ KIND_LABEL[activeDoc(g).kind] }}</span>
              <span class="src" :data-src="activeDoc(g).kind">{{ KIND_LABEL[activeDoc(g).kind] }}</span>
              <div class="tx">
                <div class="ftitle">
                  <CompanyTag :company="activeDoc(g).company" />
                  <b class="tt" :title="activeDoc(g).title">{{ displayQuarter(activeDoc(g).title) }}</b>
                </div>
                <span>{{ [KIND_LABEL[activeDoc(g).kind], activeDoc(g).publisher, date(activeDoc(g).date), docAfterCutoff(activeDoc(g), cv.pageQuarter) ? "기준 시점 이후" : ""].filter(Boolean).join(" · ") }}</span>
              </div>
              <div class="iacts">
                <a v-if="activeDoc(g).url" class="act-btn" :href="activeDoc(g).url" target="_blank" rel="noopener" draggable="false" @click.stop>원본</a>
              </div>
            </article>
          </div>
          </section>
        </template>
        <!-- 둘러보기: 토스증권형 8개 섹션 -->
        <template v-else>
          <section v-for="(sec, idx) in BROWSE_SECTIONS.slice(0, 7)" :id="`bsec-${sec.id}`" :key="sec.id" :data-sec="sec.id" class="bsec">
            <div class="sech" :class="{ first: idx === 0 }">
              <h3>{{ sec.title }}</h3>
              <span v-if="browsePeriod === 'q' && sec.annualOnly" class="tag">연간 기준</span>
              <button
                v-if="sec.tableKind"
                type="button"
                class="act-btn sec-tbl-btn"
                :aria-expanded="!!expandedTables[sec.tableKind]"
                @click="toggleTable(sec.tableKind)"
              >{{ expandedTables[sec.tableKind] ? "표 접기" : "표 보기" }}</button>
            </div>
            <div class="dgrid">
              <section
                v-for="kind in sec.kinds"
                :key="kind"
                class="dk"
                :class="[span(panelId(kind)), { sel: pickedPanel === panelId(kind) }]"
                v-bind="pk(dashPick(panelId(kind)))"
                @click="selectPanel(panelId(kind), $event)"
              >
                <span class="lk">대시보드</span>
                <header>
                  <b>{{ displayQuarter(panelOf(panelId(kind))!.title) }}</b>
                  <span v-if="panelOf(panelId(kind))!.sub" class="tag">{{ panelOf(panelId(kind))!.sub }}</span>
                </header>
                <DashPanel :panel="panelId(kind)" />
              </section>
              <section
                v-if="sec.tableKind && expandedTables[sec.tableKind]"
                class="dk s12"
                :class="{ sel: pickedPanel === panelId(sec.tableKind) }"
                v-bind="pk(dashPick(panelId(sec.tableKind)))"
                @click="selectPanel(panelId(sec.tableKind), $event)"
              >
                <span class="lk">대시보드</span>
                <header>
                  <b>{{ panelOf(panelId(sec.tableKind))!.title }}</b>
                  <span v-if="panelOf(panelId(sec.tableKind))!.sub" class="tag">{{ panelOf(panelId(sec.tableKind))!.sub }}</span>
                </header>
                <DashPanel :panel="panelId(sec.tableKind)" />
              </section>
            </div>
          </section>

          <section id="bsec-insights" data-sec="insights" class="bsec">
            <div class="sech">
              <h3>연간 인사이트 <small>{{ INSIGHT_YEAR }} · {{ browseCo }}</small></h3>
              <span class="tag">애널리스트 Agent</span>
            </div>
            <!-- 애널리스트 Agent 결과(#658): 캔버스 카드와 같은 칸. 끌어 놓거나 두 번 누르면 의견 카드와 근거 테이블 카드를 함께 놓는다 -->
            <section v-if="insightRun" class="dk s12 icard2 av-insight" v-bind="pk(analystPick(insightRun))">
              <span class="lk">애널리스트 Agent</span>
              <header><b>{{ insightRun.title || "애널리스트 Agent" }}</b></header>
              <AnalystViewBody :run="insightRun" :alive="() => false" />
              <p v-if="insightRun.evidenceTables?.length" class="av-note">근거 표 {{ insightRun.evidenceTables.length }}개 · {{ INSIGHT_DROP_NOTE }}</p>
            </section>
            <div v-else-if="insight === 'loading'" class="dk s12" role="status" aria-label="연간 인사이트를 불러오는 중"><SkeletonBlock :lines="4" /></div>
            <p v-else-if="insight === 'error'" class="none">연간 인사이트를 불러오지 못했습니다. <button type="button" class="stella-retry" @click="loadInsight">다시 시도</button></p>
            <!-- backend 7.11 상태: PENDING 만드는 중, FAILED 실패(관리자가 다시 실행), NONE 아직 없음 -->
            <p v-else-if="insightStatus === 'PENDING'" class="none" role="status">{{ browseCo }}의 {{ INSIGHT_YEAR }}년 애널리스트 Agent 결과를 만드는 중이에요.</p>
            <p v-else-if="insightStatus === 'FAILED'" class="none">{{ browseCo }}의 {{ INSIGHT_YEAR }}년 애널리스트 Agent 결과를 만들지 못했어요. {{ (insight as { error?: string }).error }}
              <button type="button" class="stella-retry" @click="loadInsight">다시 불러오기</button></p>
            <p v-else class="none">{{ browseCo }}의 {{ INSIGHT_YEAR }}년 애널리스트 Agent 결과는 준비 중이에요.</p>
          </section>
        </template>
      </div>
    </main>

    <!-- 아래 고정: [+ | 통합 검색] -->
    <div class="dock">
      <!-- 추천 검색어 3개: 검색창 위로 그라데이션 블러와 함께 아래부터 차례로 뜸. 누르면 그 검색어로 통합 검색 (mousedown.prevent로 입력창 선택 유지) -->
      <ul v-if="showSugg" id="sugg" class="sugg" role="listbox" aria-label="추천 검색어">
        <li v-for="(x, i) in sugg" :id="`sugg-${i}`" :key="x.t" role="option" :aria-selected="hi === i" :style="{ '--d': (sugg.length - 1 - i) * 60 + 'ms' }">
          <button type="button" tabindex="-1" :class="{ on: hi === i }" @mousedown.prevent @click="q = x.t">
            <svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="9" cy="9" r="5" /><path d="M13 13l3.5 3.5" /></svg>{{ x.t }}<small>{{ x.kind }}</small></button></li>
      </ul>
      <form class="cin" @submit.prevent="search">
        <button v-if="cv.canEdit" type="button" class="plus" title="데이터 입력 (사내 자료)" aria-label="데이터 입력" @click="inputOpen = true">+</button>
        <input ref="input" v-model="q" type="search" :placeholder="PH" :aria-label="PH" autocomplete="off" @focus="onFocus" @blur="focused = false" @keydown.esc="esc"
          :aria-controls="showSugg ? 'sugg' : undefined" :aria-activedescendant="showSugg && hi >= 0 ? `sugg-${hi}` : undefined"
          @keydown.down.prevent="moveHi(1)" @keydown.up.prevent="moveHi(-1)" @keydown.enter="pickHi" />
      </form>
    </div>
    <SourceOverlay
      v-if="detail && detailGroup"
      :table-id="detail.table_id"
      :match="detail.hits.map((h) => h.r)"
      :versions="detailGroup.versions"
      pick
      @close="detailGroup = null"
      @select-version="(id) => detailGroup && pickVersion(detailGroup, id)"
      @add="picked"
    />
    <DataInputDialog v-if="inputOpen" @close="inputOpen = false" @add="(ps) => { inputOpen = false; emit('add', ps); }" />
  </aside>
</template>
