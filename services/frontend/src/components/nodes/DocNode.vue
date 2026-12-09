<script setup lang="ts">
// IR·AR·뉴스·사내 자료 카드. 내용은 요약본과 핵심 수치(f번호 = 프롬프트의 [doc:ID#f번호])
// 공시 원문 · IR · 잠정실적은 처음부터 에이전트 보고서(.aview .doc)와 동일한 연속 보고서 형태로 보여 준다(#400, #494, #524)
import { computed, nextTick, ref, watch } from "vue";
import { displayQuarter } from "../../local/period";
import { api, docQuarter, docRceptNo, docTitle, isTableMissingError, KIND_LABEL, SOURCE_TEXT_KINDS } from "../../api";
import type { DocUnit, DocUnitText } from "../../sync/http";
import { useCanvas, type DocCard } from "../../stores/canvas";
import { FILING_SYNC_MODE } from "../../sync/config";
import { splitUnitTitle } from "../docReport";
import ReportContent from "../ReportContent.vue";
import CardMemo from "./CardMemo.vue";
import CardChrome from "./CardChrome.vue";
import KindChip from "./KindChip.vue";
import CardCompany from "./CardCompany.vue";
import { cardChip, MISSING_CHIP } from "../cardKind";
import SideHandles from "./SideHandles.vue";
import { cardSize as vCardSize } from "../cardSize";

defineOptions({ inheritAttrs: false });  // 장식(CardChrome) + 카드 두 뿌리라 Vue Flow 속성은 넘기지 않음
const props = defineProps<{ data: { cardId: string; onFlag?: (id: string) => void } }>();
const cv = useCanvas();
const card = computed(() => cv.cards.find((c) => c.id === props.data.cardId) as DocCard);
const d = computed(() => api.docs.get(card.value.docId));
const chip = computed(() => cardChip("doc", d.value?.kind));
const summary = computed(() => {
  const s = d.value?.summary?.trim() ?? "";
  return s && s !== d.value?.title ? s : "";
});
const hasSource = computed(() => !!d.value && SOURCE_TEXT_KINDS.includes(d.value.kind));
const units = ref<DocUnit[]>([]);
const unitsSt = ref<"" | "loading" | "error">("");
const unitMap = ref<Record<string, DocUnitText>>({});
const unitErr = ref<Record<string, boolean>>({});
const loadedCount = ref(0);
const loadingMore = ref(false);
const bodyEl = ref<HTMLElement | null>(null);

const BATCH = 8;
let loadRun = 0;

async function fetchSingleUnit(u: DocUnit, run = loadRun): Promise<boolean> {
  const doc = d.value;
  if (!doc) return false;
  if (unitMap.value[u.unitId]) return true;
  try {
    const got = await api.docUnitText(doc, u.unitId);
    if (run !== loadRun) return false;
    unitMap.value = { ...unitMap.value, [u.unitId]: got };
    if (unitErr.value[u.unitId]) {
      const next = { ...unitErr.value };
      delete next[u.unitId];
      unitErr.value = next;
    }
    return true;
  } catch {
    if (run !== loadRun) return false;
    unitErr.value = { ...unitErr.value, [u.unitId]: true };
    return false;
  }
}

async function retryUnit(u: DocUnit) {
  const nextErr = { ...unitErr.value };
  delete nextErr[u.unitId];
  unitErr.value = nextErr;
  const ok = await fetchSingleUnit(u, loadRun);
  if (ok && card.value && myHighlight.value?.unitId === u.unitId) {
    cv.markDocHighlightReady(card.value.id, u.unitId, myHighlight.value.token);
  }
}

let activeBatches = 0;
async function fetchRange(start: number, end: number, run = loadRun) {
  const doc = d.value;
  if (!doc) return;
  const targetEnd = Math.min(end, units.value.length);
  const slice = units.value.slice(start, targetEnd);
  if (!slice.length) return;
  // 표시 범위를 요청 전에 먼저 확보해 완료된 섹션과 섹션별 로딩·오류를 즉시 표시한다(#524)
  loadedCount.value = Math.max(loadedCount.value, targetEnd);
  activeBatches++;
  loadingMore.value = true;
  try {
    for (let i = 0; i < slice.length; i += 4) {
      if (run !== loadRun) return;
      const chunk = slice.slice(i, i + 4);
      await Promise.all(chunk.map((u) => fetchSingleUnit(u, run)));
    }
  } finally {
    activeBatches = Math.max(0, activeBatches - 1);
    if (run === loadRun) loadingMore.value = activeBatches > 0;
  }
}

function isSameHighlight(uid: string, token: number | undefined): boolean {
  const h = myHighlight.value;
  return !!h && h.unitId === uid && h.token === token;
}

async function loadUnits() {
  if (!d.value || !hasSource.value) return;
  const run = ++loadRun;
  activeBatches = 0;
  loadingMore.value = false;
  unitsSt.value = "loading";
  unitMap.value = {};
  unitErr.value = {};
  loadedCount.value = 0;
  try {
    const list = await api.docUnits(d.value);
    if (run !== loadRun) return;
    units.value = list;
    unitsSt.value = "";
    if (!list.length) return;
    const hl = myHighlight.value;
    const uid = hl?.unitId;
    const hlToken = hl?.token;
    const targetIdx = uid ? list.findIndex((u) => u.unitId === uid) : -1;
    if (targetIdx >= 0 && uid) {
      // 뒤쪽 근거로 이동할 때는 대상 섹션을 최우선 로드하고 성공 시점에만 강조 수명을 시작한다(#524)
      loadedCount.value = Math.max(loadedCount.value, targetIdx + 1);
      const ok = await fetchSingleUnit(list[targetIdx], run);
      if (run !== loadRun) return;
      if (isSameHighlight(uid, hlToken)) {
        await nextTick();
        if (run === loadRun && isSameHighlight(uid, hlToken)) {
          bodyEl.value?.querySelector(`[data-uid="${CSS.escape(uid)}"]`)?.scrollIntoView({ block: "start" });
          if (ok && card.value) cv.markDocHighlightReady(card.value.id, uid, hlToken);
        }
      }
      void fetchRange(0, Math.min(list.length, Math.max(BATCH, targetIdx + 2)), run);
      return;
    }
    void fetchRange(0, Math.min(list.length, BATCH), run);
  } catch {
    if (run !== loadRun) return;
    unitsSt.value = "error";
  }
}
watch(() => d.value?.id, loadUnits, { immediate: true });

function onCardScroll() {
  const el = bodyEl.value;
  if (!el || loadingMore.value || loadedCount.value >= units.value.length) return;
  if (el.scrollHeight - el.scrollTop - el.clientHeight < 300) {
    void fetchRange(loadedCount.value, loadedCount.value + BATCH, loadRun);
  }
}

const quarter = computed(() => (d.value ? docQuarter(d.value) : null));
const reportMeta = computed(() => {
  const doc = d.value;
  if (!doc) return "";
  return [quarter.value ? `기준 ${quarter.value}` : "", doc.publisher, doc.date].filter(Boolean).join(" · ");
});

const visibleSections = computed(() => {
  const list = units.value.slice(0, loadedCount.value);
  let prevChapter = "";
  let prevSection = "";
  return list.map((u) => {
    const { chapter, section } = splitUnitTitle(unitMap.value[u.unitId]?.title || u.title);
    const showChapter = !!chapter && chapter !== prevChapter;
    const showSection = !!section && (showChapter || section !== prevSection);
    if (chapter) prevChapter = chapter;
    if (section) prevSection = section;
    return {
      unit: u,
      chapter: showChapter ? chapter : "",
      section: showSection ? section : "",
      hasChapter: !!chapter,
      data: unitMap.value[u.unitId] ?? null,
      error: !!unitErr.value[u.unitId],
    };
  });
});

function openReportModal(unitId?: string) {
  if (!d.value) return;
  cv.openDocReport(d.value.id, unitId);
}

// 근거 클릭 연동(#494, #524): 대상 섹션을 최우선 로드하고 성공 시점에만 강조 수명을 시작한다
const myHighlight = computed(() => (card.value && cv.docHighlight?.cardId === card.value.id ? cv.docHighlight : null));
async function scrollToHighlight() {
  const hl = myHighlight.value;
  const uid = hl?.unitId;
  const hlToken = hl?.token;
  if (!uid || !units.value.length) return;
  const idx = units.value.findIndex((u) => u.unitId === uid);
  if (idx < 0) return;
  const run = loadRun;
  loadedCount.value = Math.max(loadedCount.value, idx + 1);
  const ok = await fetchSingleUnit(units.value[idx], run);
  if (run !== loadRun || !isSameHighlight(uid, hlToken)) return;
  await nextTick();
  if (run !== loadRun || !isSameHighlight(uid, hlToken)) return;
  bodyEl.value?.querySelector(`[data-uid="${CSS.escape(uid)}"]`)?.scrollIntoView({ block: "start" });
  if (ok && card.value) cv.markDocHighlightReady(card.value.id, uid, hlToken);
  if (idx > 0) void fetchRange(0, Math.min(units.value.length, idx + 2), run);
}
watch(() => [myHighlight.value?.unitId, myHighlight.value?.token] as const, () => { void scrollToHighlight(); });

const rceptNo = computed(() => d.value && FILING_SYNC_MODE === "server" ? docRceptNo(d.value) : null);
const stmtLoading = ref(false);
const stmtErr = ref("");
// 연결 재무제표 코드를 먼저, 연결이 없는 공시는 별도(끝자리 5) 코드로 찾는다
const STMT_ROLES = ["D320000", "D310000", "D210000", "D520000", "D320005", "D310005", "D210005", "D520005"] as const;
async function openStatements() {
  if (!rceptNo.value || stmtLoading.value) return;
  stmtLoading.value = true;
  stmtErr.value = "";
  try {
    for (const role of STMT_ROLES) {
      const tableId = `${rceptNo.value}:${role}`;
      try {
        await api.table(tableId);
        cv.openSource(tableId);
        return;
      } catch (err) {
        // 표가 없을 때(404 · 410)만 다음 코드를 찾는다. 연결 · 서버 오류는 부재로 단정하지 않고 다시 시도하게 함
        if (!isTableMissingError(err)) { stmtErr.value = "재무제표를 불러오지 못했습니다. 다시 시도해 주세요."; return; }
      }
    }
    stmtErr.value = "이 공시의 재무제표 표가 없습니다.";
  } finally {
    stmtLoading.value = false;
  }
}
</script>

<template>
  <CardChrome v-if="card" :id="card.id" :card="card" @flag="(id) => data.onFlag?.(id)" />
  <section v-if="d" v-card-size="{ kind: 'doc', report: hasSource }" class="card doc" :data-kind="d.kind" :data-k="chip.family" :class="{ focus: cv.focus === card.id, 'doc-report': hasSource }">
    <SideHandles />
    <header class="drag-handle"><KindChip :chip="chip" /><CardCompany :card="card" />
      <div class="t"><b :title="d.title">{{ docTitle(d) }}</b><small><span class="klbl">{{ chip.label }}</span> · {{ d.company }} / {{ d.publisher }} / {{ d.date }}</small></div>
      <button v-if="hasSource && (units.length || summary)" type="button" class="nodrag docrep-expand" title="크게 보기" aria-label="보고서 크게 보기" @click="openReportModal()"><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M12.5 3.5h4v4M7.5 16.5h-4v-4M16.5 3.5l-5 5M3.5 16.5l5-5" /></svg></button>
      <button class="nodrag" @click="cv.remove(card.id)" aria-label="카드 닫기">✕</button></header>
    <div v-if="d.img" class="nimg"><img :src="d.img" alt="" loading="lazy" referrerpolicy="no-referrer" draggable="false" @error="($event.target as HTMLElement).remove()"><span>{{ d.publisher.slice(0, 1) }}</span></div>

    <template v-if="hasSource">
      <div ref="bodyEl" class="docrep-card-scroll nodrag nowheel" @scroll="onCardScroll">
        <article class="docrep-doc card-view">
          <div class="dtop">
            <h1>{{ displayQuarter(d.title) }}</h1>
            <div class="meta"><span>{{ displayQuarter(reportMeta) }}</span></div>
          </div>

          <p v-if="unitsSt === 'loading' && !units.length" class="docrep-st">보고서를 불러오는 중…</p>
          <p v-else-if="unitsSt === 'error' && !units.length" class="docrep-st">
            보고서를 불러오지 못했습니다.
            <button type="button" class="docrep-link" @click="loadUnits">다시 시도</button>
          </p>
          <template v-else-if="units.length">
            <section
              v-for="s in visibleSections"
              :key="s.unit.unitId"
              :data-uid="s.unit.unitId"
              class="docrep-section"
              :class="{ hl: myHighlight?.unitId === s.unit.unitId }"
            >
              <h2 v-if="s.chapter" class="docrep-ch">{{ s.chapter }}</h2>
              <component :is="s.hasChapter ? 'h3' : 'h2'" v-if="s.section" class="docrep-sh">
                {{ s.section }}
              </component>
              <p v-if="s.error" class="cap">
                내용을 불러오지 못했습니다.
                <button type="button" class="docrep-link" @click="retryUnit(s.unit)">다시 시도</button>
              </p>
              <ReportContent
                v-else-if="s.data"
                :text="s.data.text"
                :table-ids="s.data.tableIds"
                :section-title="s.section || s.chapter"
                :highlighted="myHighlight?.unitId === s.unit.unitId"
              />
              <p v-else class="cap">불러오는 중…</p>
            </section>
            <p v-if="loadingMore" class="cap">이어서 불러오는 중…</p>
            <div v-if="loadedCount < units.length" class="docrep-loadmore">
              <button type="button" class="docrep-link" @click="fetchRange(loadedCount, loadedCount + BATCH, loadRun)">
                내용 더 불러오기 ({{ loadedCount }} / {{ units.length }})
              </button>
            </div>
          </template>
          <ReportContent v-else-if="summary" :text="summary" />
          <p v-else class="cap">표시할 보고서 내용이 없습니다.</p>
        </article>
      </div>
    </template>
    <div class="doc-rest" :class="{ 'card-body': !hasSource }">
    <p v-if="!hasSource && summary" class="sum">{{ summary }}</p>

    <table v-if="d.figures.length" class="g"><tbody>
      <tr v-for="(f, i) in d.figures" :key="i" :class="{ hl: myHighlight?.figureIdx === i }"><td>{{ f.label }}<small>{{ displayQuarter(f.period) }}</small></td>
        <td>{{ f.value.toLocaleString("ko-KR") }} {{ f.unit }}</td><td class="fid">f{{ i }}</td></tr>
    </tbody></table>
    <p v-if="stmtErr" class="stmt-err">{{ stmtErr }}</p>
    </div>
    <footer><span class="tags"><span v-for="t in d.tags" :key="t" class="tag">{{ api.analysis.tag_names[t] ?? t }}</span></span>
      <span class="factions">
        <button v-if="rceptNo" type="button" class="nodrag act-btn" :disabled="stmtLoading" @click="openStatements">{{ stmtLoading ? "여는 중…" : "재무제표 보기" }}</button>
        <a v-if="d.url" class="nodrag act-btn" :href="d.url" target="_blank" rel="noopener">출처 열기</a>
        <span v-else-if="d.kind === 'internal' || d.uploaded">사내 보관</span>
      </span></footer>
    <CardMemo :id="card.id" :text="card.memo" />
  </section>
  <!-- 문서를 찾을 수 없을 때(예: 지난 데이터의 자료)도 카드를 숨기지 않고 상태를 보여 줌 -->
  <section v-else-if="card" class="card doc missing" :data-k="MISSING_CHIP.family" :class="{ focus: cv.focus === card.id }">
    <SideHandles />
    <header class="drag-handle"><KindChip :chip="MISSING_CHIP" />
      <div class="t"><b>자료를 찾을 수 없습니다</b><small><span class="klbl">{{ MISSING_CHIP.label }}</span> · {{ card.docId }}</small></div>
      <button class="nodrag" @click="cv.remove(card.id)" aria-label="카드 닫기">✕</button></header>
  </section>
</template>
