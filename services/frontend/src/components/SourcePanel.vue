<script setup lang="ts">
// 캔버스 오른쪽 사이드바: 자료 검색 (하단 도구 "자료 추가", ⌘K)
// - 위 탭 3개: 회사 재무(주요 지표 · 영업이익 증감 요인 · 3사 산점도 · 현금 증감 · CapEx/감가상각비 · 주요 지표 전년 대비 증감 히트맵 + 손익 · 재무상태 · 현금흐름 · 설비투자 · 동종사 비교) / IR·공시(회사 × 분기 둘러보기) / 인사이트(연간 인사이트 + 관련 뉴스)
// - 아래 고정 검색창: 입력하는 즉시 통합 검색(재무제표 + 보고서 + IR + 뉴스, 실제 서비스는 임베딩 검색 자리). Esc = 검색 지우고 탭 화면으로
// - 검색창을 고르고 검색어가 없으면 검색창 위에 추천 검색어 3개 팝업(탭 · 탭 내용은 그대로). 입력하거나 선택이 풀리면 사라짐 (검색 결과는 Esc 전까지 유지)
// - 항목은 끌어서 캔버스에 놓음 (두 번 누르면 캔버스 가운데에 올림). 선택 목록 · 추가하기 없음
// - 검색창 왼쪽 +: 데이터 입력 창 (포맷 · 회사 검증 뒤 사내 자료 카드로)
import { ref, watch, computed } from "vue";
import { api, companyLabel, defaultFilingVersion, docAfterCutoff, defaultDocQuarter, docQuarter, docQuarters, docRceptNo, docTitle, filingAfterCutoff, groupDocsByKind, KIND_LABEL, parseTableTitle, periodLabel, sortFilingsByCutoff, type DocGroup, type SearchResult, type Doc } from "../api";
import { useCanvas } from "../stores/canvas";
import { FILING_SYNC_MODE } from "../sync/config";
import { LAYOUT, SOURCE_TABS, panelOf, type SourceTab } from "../local/dashboard";
import { quarterIndex, withinQuarter } from "../local/period";
import DashPanel from "./DashPanel.vue";
import SourceOverlay from "./SourceOverlay.vue";
import PeriodPicker from "./PeriodPicker.vue";
import { pickSuggestions } from "./suggest";
import DataInputDialog from "./DataInputDialog.vue";

// 캔버스로 보내는 항목. 끌기 데이터(application/x-canvas)와 "추가하기"가 같은 모양을 씀
export interface Pick { key: string; label: string; tag: string; src: string; kind: "doc" | "table" | "dash";
  id?: string; tableId?: string; rows?: number[]; cols?: number[]; panel?: string }

const props = defineProps<{ open: boolean }>();
const emit = defineEmits<{ close: []; add: [items: Pick[]]; example: [] }>();
const cv = useCanvas();
const A = api.analysis;
const TABS = SOURCE_TABS;
const tab = ref<SourceTab>("browse"), ftab = ref("pl"), period = ref<"y" | "q">("y");
const q = ref(""), sq = ref(""), input = ref<HTMLInputElement>(), inputOpen = ref(false), focused = ref(false);
const dart = ref<SearchResult[]>([]), irar = ref<Doc[]>([]), found = ref<Doc[]>([]);
const pickedVer = ref<Record<string, string>>({});
const pickedDoc = ref<Record<string, string>>({});
// 서버 공시 모드: IR·AR 묶음은 서버 공용 문서(공시 원문·잠정실적 포함), 뉴스·추천은 예시 데이터(서버 API 전)
const SERVER_DOCS = FILING_SYNC_MODE === "server";
const IRAR: Doc["kind"][] = SERVER_DOCS ? ["ir", "prelim", "ar", "dart"] : ["ir", "ar"];
type Sec = "dart" | "irar" | "news";
const st = ref<Record<Sec, "" | "loading" | "error">>({ dart: "", irar: "", news: "" });
const nf = ref("전체");
// IR·공시 탭 둘러보기 상태 (docs에는 쓰지 않고 캔버스에 올릴 때 pkDoc으로 등록)
const browseDocs = ref<Doc[]>([]);
const browseSt = ref<"" | "loading" | "error">("");
const browseLoaded = ref(false);
// 회사는 여러 개를 골라 분기마다 나란히 비교한다(기본: 모두). 끈 회사만 기억하고, 마지막 하나는 끌 수 없다
const hiddenCos = ref<string[]>([]);
// 공시 탭 전환: 재무제표(공시 원문의 재무상태표 · 손익계산서 · 현금흐름표) · 보고서(공시 원문 · 잠정실적) · IR(IR 자료 + 애널리스트 리포트)
const DOC_SIDES = { 재무제표: ["dart"], 보고서: ["dart", "prelim"], IR: ["ir", "ar"] } as const satisfies Record<string, readonly Doc["kind"][]>;
const docSide = ref<keyof typeof DOC_SIDES>("재무제표");
// 재무제표: 공시 원문 접수번호 + XBRL 표 코드로 원본 표를 연다. 코드 후보를 차례로 찾아 처음 있는 표를 쓴다(DocNode 재무제표 보기와 같은 방식)
const STATEMENTS = [
  { key: "bs", label: "재무상태표", roles: ["D210000", "D220000"] },
  { key: "is", label: "손익계산서", roles: ["D310000", "D320000"] },
  { key: "cf", label: "현금흐름표", roles: ["D520000", "D510000"] },
] as const;
const stmtTable = ref<string | null>(null);
const stmtBusy = ref("");
const stmtErr = ref<Record<string, string>>({});
async function openStatement(d: Doc, s: typeof STATEMENTS[number]) {
  const rcept = docRceptNo(d), key = `${d.id}|${s.key}`;
  if (!rcept || stmtBusy.value) return;
  stmtBusy.value = key;
  stmtErr.value = { ...stmtErr.value, [key]: "" };
  try {
    for (const role of s.roles) {
      try { await api.table(`${rcept}:${role}`); stmtTable.value = `${rcept}:${role}`; return; } catch { /* 다음 코드 */ }
    }
    stmtErr.value = { ...stmtErr.value, [key]: "표 없음" };
  } finally { stmtBusy.value = ""; }
}
function stmtPicked(tableId: string, rows: number[], cols: number[]) {
  const t = api.tableInfo(tableId);
  emit("add", [{ key: "tbl:" + tableId, label: `${t.company} ${t.title}`, tag: "공시", src: "dart", kind: "table", tableId, rows, cols }]);
  stmtTable.value = null;
}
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
watch([tab, () => props.open], ([t, o]) => { if (o && t === "docs") loadBrowseDocs(); });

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
  dart.value = []; irar.value = []; found.value = []; pickedVer.value = {}; pickedDoc.value = {};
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
function esc(e: KeyboardEvent) { e.stopPropagation(); q.value = ""; sq.value = ""; input.value?.blur(); }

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
function pickHi(e: KeyboardEvent) { if (showSugg.value && hi.value >= 0) { e.preventDefault(); q.value = sugg.value[hi.value].t; hi.value = -1; } }
// 사이드바를 다시 열면 지난 검색을 지우고 탭 화면부터
watch(() => props.open, (o) => { if (o) { q.value = ""; sq.value = ""; } });

// 인사이트 탭: 관련 뉴스는 캔버스 회사 · 개념과 겹치는 순, 회사 필터
const NF = ["전체", "SKT", "KT", "LGU+", "3사 공통"];
const coOk = (co: string) => nf.value === "전체" || (nf.value === "3사 공통" ? /3사|업계/.test(co) : co === nf.value);
const news = computed(() => api.recommend(companies.value, tags.value, ["news"]).map((x) => x.doc).filter((d) => coOk(d.company)));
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
const docVersionOptions = (g: DocGroup) => g.versions.map((v) => ({ value: v.id, label: docOptLabel(v, g.versions) }));
const activeDoc = (g: DocGroup) => g.versions.find((v) => v.id === pickedDoc.value[g.key]) ?? g.doc;
const pickDoc = (g: DocGroup, id: string) => { pickedDoc.value = { ...pickedDoc.value, [g.key]: id }; };
const docPeriod = (d: Doc) => docQuarter(d) ?? d.date.slice(2, 7);
const docOptLabel = (v: Doc, versions: Doc[]) => {
  const p = docPeriod(v);
  return versions.filter((x) => docPeriod(x) === p).length > 1 ? `${p} · ${v.title.slice(0, 14)}` : p;
};
// IR·공시 탭: 최신 분기부터 분기별로 문서 카드(분기 안은 회사 → 종류 순)
const CO_ORDER = ["SKT", "SKB", "KT", "LGU+"];
const KIND_ORDER: Record<Doc["kind"], number> = { ir: 0, prelim: 1, dart: 2, ar: 3, news: 4, internal: 5 };
const browseCompanies = computed(() => {
  const present = new Set(browseDocs.value.map((d) => d.company).filter(Boolean));
  const ordered = CO_ORDER.filter((c) => present.has(c));
  const extra = [...present].filter((c) => !CO_ORDER.includes(c)).sort();
  return [...ordered, ...extra];
});
const shownCos = computed(() => browseCompanies.value.filter((c) => !hiddenCos.value.includes(c)));
const toggleCo = (c: string) => {
  if (hiddenCos.value.includes(c)) hiddenCos.value = hiddenCos.value.filter((x) => x !== c);
  else if (shownCos.value.length > 1) hiddenCos.value = [...hiddenCos.value, c];
};
const coDocs = computed(() => browseDocs.value.filter((d) => (DOC_SIDES[docSide.value] as readonly Doc["kind"][]).includes(d.kind) && shownCos.value.includes(d.company)));
const browseQuarters = computed(() => docQuarters(coDocs.value));
const quarterLate = (q: string) => q !== "기타" && !withinQuarter(q, quarterIndex(cv.pageQuarter));
const coRank = (c: string) => { const i = CO_ORDER.indexOf(c); return i < 0 ? CO_ORDER.length : i; };
const byDoc = (a: Doc, b: Doc) => coRank(a.company) - coRank(b.company) || a.company.localeCompare(b.company) || KIND_ORDER[a.kind] - KIND_ORDER[b.kind] || b.date.localeCompare(a.date);
const docQ = ref<string>();  // 툴바에서 고른 분기. 목록에 없으면 기본 분기(페이지 기준 시점 → 그 이하 최신)
const activeQ = computed(() => docQ.value && browseQuarters.value.includes(docQ.value) ? docQ.value : defaultDocQuarter(browseQuarters.value, cv.pageQuarter) ?? "");
const quarterOptions = computed(() => browseQuarters.value.map((q) => ({ value: q, label: quarterLate(q) ? `${q} · 기준 시점 이후` : q })));
const quarterDocs = computed(() => coDocs.value.filter((d) => (docQuarter(d) ?? "기타") === activeQ.value).sort(byDoc));
const finPanels = computed(() => { const t = LAYOUT.fin[ftab.value]; return period.value === "q" && t.q ? t.q : t.y; });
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
const noImg = (e: Event) => { const el = e.target as HTMLImageElement; el.parentElement?.classList.add("noimg"); el.remove(); };

const PH = "재무제표 · 보고서 · IR · 뉴스 통합 검색 (예: SKT 감가상각비)";
</script>
<template>
  <aside v-if="open" class="adder spanel" aria-label="자료 검색">
    <header class="sph">
      <button class="pclose" data-tip="사이드바 접기" aria-label="오른쪽 사이드바 접기" @click="emit('close')"><svg viewBox="0 0 20 20" aria-hidden="true"><rect x="2.5" y="3.5" width="15" height="13" rx="2" /><path d="M12.5 3.5v13" /></svg></button>
      <b v-if="sq" class="sqt">검색 결과</b>
      <div v-else class="tabs3" role="tablist" aria-label="자료 검색 보기">
        <button v-for="[k, l] in TABS" :key="k" role="tab" :aria-selected="tab === k" @click="tab = k">{{ l }}</button>
      </div>
      <button v-if="api.meta.example && cv.canEdit" class="ex" @click="emit('example')">예시 불러오기</button>
    </header>

    <main class="stage">
      <div class="inner dz">
        <!-- 통합 검색 결과 -->
        <template v-if="sq">
          <div class="sech first"><h3>재무제표 <small>{{ dart.length }}</small></h3></div>
          <div class="ilist">
            <article v-for="r in sortedDart" :key="r.table_id" class="irow" v-bind="pk(tablePick(activeResult(r)))">
              <span class="lk">공시</span>
              <span class="src" data-src="dart">공시</span>
              <div class="tx">
                <div class="ftitle">
                  <span class="co-tag" :data-co="activeResult(r).company">{{ companyLabel(activeResult(r).company) }}</span>
                  <b class="tt">{{ filingName(activeResult(r)) }}</b>
                  <span v-if="activeResult(r).basis" class="basis-tag" :data-basis="activeResult(r).basis">{{ activeResult(r).basis }}</span>
                </div>
                <span>{{ activeResult(r).hits.slice(0, 4).map((h) => h.label).join(", ") }}</span>
              </div>
              <span class="meta">{{ [activeResult(r).basis, activeResult(r).period, activeResult(r).unit].filter(Boolean).join(" · ") }}</span>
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
            <p v-else-if="!dart.length" class="none">{{ st.dart === "loading" ? "찾는 중…" : "일치하는 계정이 없습니다." }}</p>
          </div>
          <template v-for="sec in docSecs" :key="sec.label">
          <div class="sech"><h3>{{ sec.label }} <small>{{ sec.groups.length }}</small></h3></div>
          <div class="ilist">
            <article v-for="g in sec.groups" :key="g.key" class="irow" v-bind="pkDoc(activeDoc(g))">
              <span class="lk">{{ KIND_LABEL[activeDoc(g).kind] }}</span>
              <span class="src" :data-src="activeDoc(g).kind">{{ KIND_LABEL[activeDoc(g).kind] }}</span>
              <div class="tx">
                <div class="ftitle">
                  <span class="co-tag" :data-co="activeDoc(g).company">{{ companyLabel(activeDoc(g).company) }}</span>
                  <b class="tt" :title="activeDoc(g).title">{{ activeDoc(g).title }}</b>
                </div>
                <span>{{ [KIND_LABEL[activeDoc(g).kind], activeDoc(g).publisher, date(activeDoc(g).date), docAfterCutoff(activeDoc(g), cv.pageQuarter) ? "기준 시점 이후" : ""].filter(Boolean).join(" · ") }}</span>
              </div>
              <div class="iacts">
                <a v-if="activeDoc(g).url" class="act-btn" :href="activeDoc(g).url" target="_blank" rel="noopener" draggable="false" @click.stop>원본</a>
                <PeriodPicker v-if="docQuarter(activeDoc(g)) || g.versions.length > 1" :model-value="activeDoc(g).id" :label="docPeriod(activeDoc(g))"
                  :options="docVersionOptions(g)" align="right" aria-label="문서 분기 선택" @update:model-value="(id) => pickDoc(g, id)" />
              </div>
            </article>
            <p v-if="st.irar === 'error'" class="none">{{ sec.label }} 자료를 불러오지 못했습니다.</p>
            <p v-else-if="!sec.groups.length" class="none">{{ st.irar === "loading" ? "찾는 중…" : !SERVER_DOCS && sec.label === "보고서" ? "공시 원문 · 잠정실적은 서버 공시 모드에서만 보입니다." : `맞는 ${sec.label} 자료가 없습니다.` }}</p>
          </div>
          </template>
          <div class="sech"><h3>뉴스 <small>{{ found.length }}</small><small v-if="SERVER_DOCS" class="ex-tag" title="뉴스 서버 API 전이라 예시 데이터입니다">예시</small></h3></div>
          <div class="news">
            <article v-for="d in found" :key="d.id" class="ncard" v-bind="pk(docPick(d))">
              <span class="lk">뉴스</span>
              <div class="nimg"><img v-if="d.img" :src="d.img" alt="" loading="lazy" referrerpolicy="no-referrer" draggable="false" @error="noImg"><span>{{ d.publisher.slice(0, 1) }}</span></div>
              <div class="ntext"><div class="nm">{{ d.publisher }}<span class="dotsep">·</span>{{ date(d.date) }}</div>
                <div class="nt" :title="d.title">{{ d.title }}</div>
                <div class="nft"><span class="tag">{{ /3사|업계/.test(d.company) ? "3사 공통" : d.company }}</span><a v-if="d.url" :href="d.url" target="_blank" rel="noopener" draggable="false">원본</a></div></div>
            </article>
            <p v-if="st.news === 'error'" class="none">뉴스를 불러오지 못했습니다.</p>
            <p v-else-if="!found.length" class="none">{{ st.news === "loading" ? "찾는 중…" : "맞는 뉴스가 없습니다." }}</p>
          </div>
        </template>

        <!-- 공시: 원본 창 툴바처럼 [재무제표 | 보고서 | IR] · 분기 · 회사를 고르고, 그 분기 자료를 검색 결과 줄 모양으로 -->
        <template v-else-if="tab === 'docs'">
          <div class="sech first"><h3>{{ docSide }} <small>{{ quarterDocs.length }}</small></h3></div>
          <div class="cols dtool">
            <div class="seg unit-seg" role="group" aria-label="공시 자료 종류">
              <button v-for="x in (Object.keys(DOC_SIDES) as (keyof typeof DOC_SIDES)[])" :key="x" type="button" :aria-pressed="docSide === x" @click="docSide = x">{{ x }}</button>
            </div>
            <div v-if="activeQ" class="per-group">
              <span class="tlab">분기</span>
              <PeriodPicker :model-value="activeQ" :label="activeQ" :options="quarterOptions" align="left" aria-label="문서 분기 선택" @update:model-value="(q) => docQ = q" />
            </div>
            <div v-if="browseCompanies.length" class="col-picks">
              <span class="tlab">회사</span>
              <label v-for="c in browseCompanies" :key="c"><input type="checkbox" :checked="shownCos.includes(c)" @change="toggleCo(c)" /> {{ c }}</label>
            </div>
          </div>
          <div v-if="activeQ && quarterLate(activeQ)" class="overlay-notice" role="status">
            <b>기준 시점 이후 분기</b>
            <span>페이지 기준 시점({{ cv.pageQuarter }}) 이후 자료입니다. 분석 근거에서는 제외됩니다.</span>
          </div>
          <p v-if="browseSt === 'loading' && !browseDocs.length" class="none">공시 자료를 불러오는 중…</p>
          <div v-else-if="browseSt === 'error' && !browseDocs.length" class="none">
            공시 자료를 불러오지 못했습니다.
            <button type="button" class="retry-btn" @click="loadBrowseDocs(true)">다시 시도</button>
          </div>
          <p v-else-if="!SERVER_DOCS && docSide !== 'IR'" class="none">공시 원문 · 잠정실적은 서버 공시 모드에서만 보입니다(로컬 예시 데이터에 없음).</p>
          <p v-else-if="!quarterDocs.length" class="none">{{ `${shownCos.join(" · ")} ${docSide} 자료가 없습니다.` }}</p>
          <!-- 재무제표: 공시 원문마다 재무상태표 · 손익계산서 · 현금흐름표 한 줄씩, 원문을 누르면 원본 창에서 행을 골라 올림 -->
          <div v-else-if="docSide === '재무제표'" class="ilist">
            <template v-for="d in quarterDocs" :key="d.id">
              <article v-for="st2 in STATEMENTS" :key="st2.key" class="irow">
                <div class="tx">
                  <div class="ftitle">
                    <span class="co-tag" :data-co="d.company">{{ companyLabel(d.company) }}</span>
                    <b class="tt">{{ st2.label }}</b>
                  </div>
                  <span :title="d.title">{{ [d.title, date(d.date), docAfterCutoff(d, cv.pageQuarter) ? "기준 시점 이후" : ""].filter(Boolean).join(" · ") }}</span>
                </div>
                <div class="iacts">
                  <small v-if="stmtErr[`${d.id}|${st2.key}`]" class="none-tag">{{ stmtErr[`${d.id}|${st2.key}`] }}</small>
                  <button type="button" class="act-btn" :disabled="!docRceptNo(d) || !!stmtBusy" @click.stop="openStatement(d, st2)">{{ stmtBusy === `${d.id}|${st2.key}` ? "여는 중…" : "원문" }}</button>
                </div>
              </article>
            </template>
          </div>
          <div v-else class="ilist">
            <article v-for="d in quarterDocs" :key="d.id" class="irow" v-bind="pkDoc(d)">
              <span class="lk">{{ KIND_LABEL[d.kind] }}</span>
              <span class="src" :data-src="d.kind">{{ KIND_LABEL[d.kind] }}</span>
              <div class="tx">
                <div class="ftitle">
                  <span class="co-tag" :data-co="d.company">{{ companyLabel(d.company) }}</span>
                  <b class="tt" :title="d.title">{{ d.title }}</b>
                </div>
                <span>{{ [KIND_LABEL[d.kind], d.publisher, date(d.date), docAfterCutoff(d, cv.pageQuarter) ? "기준 시점 이후" : ""].filter(Boolean).join(" · ") }}</span>
              </div>
              <div class="iacts"><a v-if="d.url" class="act-btn" :href="d.url" target="_blank" rel="noopener" draggable="false" @click.stop>원본</a></div>
            </article>
          </div>
        </template>
        <!-- 둘러보기: 회사 재무 → 연간 인사이트 → 관련 뉴스 (토스형 섹션 페이지는 다음 단계) -->
        <template v-else>
          <div class="sech first"><h3>SK텔레콤 회사 재무 <small>017670 · 2021–2025 · DART 공시, 단위 억원</small></h3></div>
          <div class="dgrid">
            <section v-for="id in LAYOUT.finTop" :key="id" class="dk" :class="span(id)" v-bind="pk(dashPick(id))">
              <span class="lk">대시보드</span>
              <header><b>{{ panelOf(id)!.title }}</b><span class="tag">{{ panelOf(id)!.sub }}</span></header>
              <DashPanel :panel="id" />
            </section>
          </div>
          <div class="sech">
            <div class="seg" role="tablist" aria-label="재무 보기">
              <button v-for="(t, k) in LAYOUT.fin" :key="k" role="tab" :aria-selected="ftab === k" @click="ftab = String(k)">{{ t.label }}</button></div>
            <div v-if="LAYOUT.fin[ftab].q" class="seg" role="radiogroup" aria-label="기간">
              <button :aria-pressed="period === 'y'" @click="period = 'y'">연간</button><button :aria-pressed="period === 'q'" @click="period = 'q'">분기</button></div>
          </div>
          <div class="dgrid">
            <section v-for="id in finPanels" :key="id" class="dk" :class="span(id)" v-bind="pk(dashPick(id))">
              <span class="lk">대시보드</span>
              <header><b>{{ panelOf(id)!.title }}</b><span v-if="panelOf(id)!.sub" class="tag">{{ panelOf(id)!.sub }}</span></header>
              <DashPanel :panel="id" />
            </section>
          </div>
          <div class="sech"><h3>연간 인사이트 <small>2025 · {{ LAYOUT.insights.length }}</small></h3></div>
          <div class="dgrid hrow">
            <section v-for="id in LAYOUT.insights" :key="id" class="dk icard2" :class="span(id)" v-bind="pk(dashPick(id))">
              <span class="lk">대시보드</span>
              <header><b>{{ panelOf(id)!.title }}</b></header>
              <div class="lab2">사실 <span class="tag">공시</span><span class="tag">계산</span><small>{{ panelOf(id)!.sub }}</small></div>
              <DashPanel :panel="id" />
            </section>
          </div>
          <div class="sech"><h3>관련 뉴스 <small>{{ news.length }}</small><small v-if="SERVER_DOCS" class="ex-tag" title="뉴스 서버 API 전이라 예시 데이터입니다">예시</small></h3>
            <div class="seg" role="radiogroup" aria-label="뉴스 회사"><button v-for="x in NF" :key="x" :aria-pressed="nf === x" @click="nf = x">{{ x }}</button></div></div>
          <div class="news">
            <article v-for="d in news" :key="d.id" class="ncard" v-bind="pk(docPick(d))">
              <span class="lk">뉴스</span>
              <div class="nimg"><img v-if="d.img" :src="d.img" alt="" loading="lazy" referrerpolicy="no-referrer" draggable="false" @error="noImg"><span>{{ d.publisher.slice(0, 1) }}</span></div>
              <div class="ntext"><div class="nm">{{ d.publisher }}<span class="dotsep">·</span>{{ date(d.date) }}</div>
                <div class="nt" :title="d.title">{{ d.title }}</div>
                <div class="nft"><span class="tag">{{ /3사|업계/.test(d.company) ? "3사 공통" : d.company }}</span><a v-if="d.url" :href="d.url" target="_blank" rel="noopener" draggable="false">원본</a></div></div>
            </article>
            <p v-if="!news.length" class="none">맞는 뉴스가 없습니다.</p>
          </div>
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
    <SourceOverlay v-if="stmtTable" :table-id="stmtTable" :match="[]" pick @close="stmtTable = null" @add="stmtPicked" />
    <DataInputDialog v-if="inputOpen" @close="inputOpen = false" @add="(ps) => { inputOpen = false; emit('add', ps); }" />
  </aside>
</template>
