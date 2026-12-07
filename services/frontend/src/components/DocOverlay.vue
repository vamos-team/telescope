<script setup lang="ts">
import { displayQuarter } from "../local/period";
// IR·공시 문서 보고서 창(#494, #524): 에이전트 보고서(.aview .doc)와 동일한 단일 연속 문서 레이아웃(페이지 분할 없음)
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { api, docAfterCutoff, docQuarter, KIND_LABEL } from "../api";
import type { DocUnit, DocUnitText } from "../sync/http";
import { useCanvas } from "../stores/canvas";
import CompanyTag from "./CompanyTag.vue";
import ReportContent from "./ReportContent.vue";
import { splitUnitTitle } from "./docReport";

const props = defineProps<{
  docId: string | null;
  initialUnitId?: string;
}>();
const emit = defineEmits<{ close: [] }>();
const cv = useCanvas();

const doc = computed(() => (props.docId ? api.docs.get(props.docId) ?? null : null));
const units = ref<DocUnit[]>([]);
const unitsSt = ref<"" | "loading" | "error">("");
const unitMap = ref<Record<string, DocUnitText>>({});
const unitErr = ref<Record<string, boolean>>({});
const loadedCount = ref(0);
const loadingMore = ref(false);

const scrollEl = ref<HTMLElement | null>(null);
const dialogRef = ref<HTMLElement | null>(null);
const closeBtnRef = ref<HTMLButtonElement | null>(null);
let previousFocus: HTMLElement | null = null;
let loadRun = 0;

const BATCH = 10;

async function fetchRange(start: number, end: number, run: number) {
  const d = doc.value;
  if (!d) return;
  const slice = units.value.slice(start, Math.min(end, units.value.length));
  if (!slice.length) return;
  loadingMore.value = true;
  // 동시 4개씩 순차 배치로 불러와 백엔드 부하를 줄이면서 빠르게 이어 붙인다
  for (let i = 0; i < slice.length; i += 4) {
    if (run !== loadRun) return;
    const chunk = slice.slice(i, i + 4);
    await Promise.all(
      chunk.map(async (u) => {
        if (unitMap.value[u.unitId]) return;
        try {
          const got = await api.docUnitText(d, u.unitId);
          if (run !== loadRun) return;
          unitMap.value = { ...unitMap.value, [u.unitId]: got };
          if (unitErr.value[u.unitId]) {
            const next = { ...unitErr.value };
            delete next[u.unitId];
            unitErr.value = next;
          }
        } catch {
          if (run !== loadRun) return;
          unitErr.value = { ...unitErr.value, [u.unitId]: true };
        }
      }),
    );
  }
  if (run === loadRun) {
    loadedCount.value = Math.max(loadedCount.value, Math.min(end, units.value.length));
    loadingMore.value = false;
  }
}

async function retryUnit(u: DocUnit) {
  const d = doc.value;
  if (!d) return;
  const run = loadRun;
  const nextErr = { ...unitErr.value };
  delete nextErr[u.unitId];
  unitErr.value = nextErr;
  try {
    const got = await api.docUnitText(d, u.unitId);
    if (run !== loadRun) return;
    unitMap.value = { ...unitMap.value, [u.unitId]: got };
  } catch {
    if (run !== loadRun) return;
    unitErr.value = { ...unitErr.value, [u.unitId]: true };
  }
}

async function loadAll() {
  const d = doc.value;
  const run = ++loadRun;
  units.value = [];
  unitMap.value = {};
  unitErr.value = {};
  loadedCount.value = 0;
  loadingMore.value = false;
  if (!d) { unitsSt.value = ""; return; }
  unitsSt.value = "loading";
  try {
    const list = await api.docUnits(d);
    if (run !== loadRun) return;
    units.value = list;
    unitsSt.value = "";
    if (!list.length) return;
    const targetIdx = props.initialUnitId ? list.findIndex((u) => u.unitId === props.initialUnitId) : -1;
    const initialEnd = Math.min(list.length, Math.max(BATCH, targetIdx >= 0 ? targetIdx + 3 : BATCH));
    await fetchRange(0, initialEnd, run);
    if (run === loadRun && targetIdx >= 0) {
      await nextTick();
      scrollEl.value?.querySelector(`[data-uid="${CSS.escape(list[targetIdx].unitId)}"]`)?.scrollIntoView({ block: "start" });
    }
  } catch {
    if (run !== loadRun) return;
    unitsSt.value = "error";
  }
}

function onScroll() {
  const el = scrollEl.value;
  if (!el || loadingMore.value || loadedCount.value >= units.value.length) return;
  if (el.scrollHeight - el.scrollTop - el.clientHeight < 640) {
    void fetchRange(loadedCount.value, loadedCount.value + BATCH, loadRun);
  }
}

watch([() => props.docId, () => props.initialUnitId], ([id], [prevId]) => {
  if (!id) {
    loadRun++;
    units.value = [];
    unitMap.value = {};
    unitErr.value = {};
    loadedCount.value = 0;
    unitsSt.value = "";
    if (prevId) restoreFocus();
    return;
  }
  if (!prevId) {
    previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    void nextTick(() => closeBtnRef.value?.focus());
  }
  if (id !== prevId) {
    void loadAll();
  } else if (props.initialUnitId && units.value.length) {
    const idx = units.value.findIndex((u) => u.unitId === props.initialUnitId);
    if (idx >= 0) {
      const run = loadRun;
      const need = idx + 3;
      const go = () => nextTick(() => {
        scrollEl.value?.querySelector(`[data-uid="${CSS.escape(props.initialUnitId!)}"]`)?.scrollIntoView({ block: "start" });
      });
      if (need > loadedCount.value) void fetchRange(loadedCount.value, need, run).then(go);
      else void go();
    }
  }
}, { immediate: true });

// 연속 보고서 섹션 목록: 같은 장(chapter)이 이어지면 장 제목은 처음 한 번만, 같은 절/슬라이드 제목이 연속이면 중복 생략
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

const quarter = computed(() => (doc.value ? docQuarter(doc.value) : null));
const afterCutoff = computed(() => !!doc.value && docAfterCutoff(doc.value, cv.pageQuarter));
const headerMeta = computed(() => {
  const d = doc.value;
  if (!d) return "";
  return [quarter.value ? `기준 ${quarter.value}` : "", d.publisher, d.date].filter(Boolean).join(" · ");
});

const highlightedUnitId = computed(() => {
  if (!doc.value || !cv.docHighlight?.unitId) return null;
  const card = cv.cards.find((c) => c.id === cv.docHighlight?.cardId && c.kind === "doc" && c.docId === doc.value?.id);
  return card ? cv.docHighlight.unitId : null;
});

function restoreFocus() {
  const prev = previousFocus;
  previousFocus = null;
  if (prev && prev.isConnected) void nextTick(() => prev.focus());
}

function close() {
  emit("close");
  restoreFocus();
}

function onKeydown(e: KeyboardEvent) {
  if (!props.docId || !doc.value) return;
  if (cv.overlay.tableId) return;
  if (e.key === "Escape") {
    e.preventDefault();
    e.stopPropagation();
    close();
    return;
  }
  if (e.key === "Tab" && dialogRef.value) {
    const focusables = [...dialogRef.value.querySelectorAll<HTMLElement>(
      'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
    )];
    if (!focusables.length) return;
    const first = focusables[0];
    const last = focusables[focusables.length - 1];
    const active = document.activeElement;
    if (!dialogRef.value.contains(active)) {
      e.preventDefault();
      (e.shiftKey ? last : first).focus();
    } else if (e.shiftKey && active === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && active === last) {
      e.preventDefault();
      first.focus();
    }
  }
}
onMounted(() => window.addEventListener("keydown", onKeydown, true));
onBeforeUnmount(() => {
  window.removeEventListener("keydown", onKeydown, true);
  restoreFocus();
});
</script>

<template>
  <div v-if="props.docId && doc" class="scrim doc-scrim" @click.self="close">
    <div ref="dialogRef" class="overlay docrep-overlay" role="dialog" aria-modal="true" :aria-label="doc.title">
      <div class="docrep-bar">
        <div class="docrep-bar-l">
          <span class="kind" :data-kind="doc.kind">{{ KIND_LABEL[doc.kind] }}</span>
          <CompanyTag :company="doc.company" />
        </div>
        <div class="docrep-bar-r">
          <a v-if="doc.url" class="act-btn docrep-ext" :href="doc.url" target="_blank" rel="noopener">출처 열기</a>
          <button ref="closeBtnRef" type="button" class="x" aria-label="닫기" title="닫기" @click="close">✕</button>
        </div>
      </div>

      <div ref="scrollEl" class="docrep-scroll" @scroll="onScroll">
        <article class="docrep-doc">
          <div class="dtop">
            <h1>{{ displayQuarter(doc.title) }}</h1>
            <div class="meta">
              <span>{{ displayQuarter(headerMeta) }}</span>
            </div>
            <div v-if="afterCutoff" class="overlay-notice docrep-cutoff" role="status">
              <b>기준 시점 이후 문서</b>
              <span>페이지 기준 시점({{ displayQuarter(cv.pageQuarter) }}) 이후에 공개된 자료입니다. 분석 근거에서는 제외됩니다.</span>
            </div>
          </div>

          <p v-if="unitsSt === 'loading'" class="docrep-st" role="status">보고서를 불러오는 중…</p>
          <div v-else-if="unitsSt === 'error'" class="docrep-st" role="alert">
            보고서를 불러오지 못했습니다.
            <button type="button" class="docrep-link" @click="loadAll">다시 시도</button>
          </div>
          <template v-else-if="units.length">
            <section
              v-for="s in visibleSections"
              :key="s.unit.unitId"
              :data-uid="s.unit.unitId"
              class="docrep-section"
              :class="{ hl: highlightedUnitId === s.unit.unitId }"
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
                :highlighted="highlightedUnitId === s.unit.unitId"
              />
              <p v-else class="cap">불러오는 중…</p>
            </section>

            <p v-if="loadingMore" class="docrep-st">이어서 불러오는 중…</p>
            <div v-else-if="loadedCount < units.length" class="docrep-loadmore">
              <button type="button" class="docrep-link" @click="fetchRange(loadedCount, loadedCount + BATCH, loadRun)">
                내용 더 불러오기 ({{ loadedCount }} / {{ units.length }})
              </button>
            </div>
          </template>
          <p v-else class="docrep-st">표시할 보고서 원문이 없습니다.</p>
        </article>
      </div>
    </div>
  </div>
</template>
