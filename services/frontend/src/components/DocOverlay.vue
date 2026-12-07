<script setup lang="ts">
// IR·공시 문서 보고서 원본 창(#494): 표지 메타 · 좌측 목차(장/절 트리 · 페이지) · 우측 구조화 본문
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { api, docAfterCutoff, docQuarter, KIND_LABEL } from "../api";
import type { DocUnit, DocUnitText } from "../sync/http";
import { useCanvas } from "../stores/canvas";
import CompanyTag from "./CompanyTag.vue";
import { buildDocToc, extraUnitTables, parseReportBlocks, splitUnitTitle } from "./docReport";

const props = defineProps<{
  docId: string | null;
  initialUnitId?: string;
}>();
const emit = defineEmits<{ close: [] }>();
const cv = useCanvas();

const doc = computed(() => (props.docId ? api.docs.get(props.docId) ?? null : null));
const units = ref<DocUnit[]>([]);
const unitsSt = ref<"" | "loading" | "error">("");
const cur = ref(0);
const unit = ref<DocUnitText | null>(null);
const unitSt = ref<"" | "loading" | "error">("");
const tocQuery = ref("");
const paperEl = ref<HTMLElement | null>(null);
const dialogRef = ref<HTMLElement | null>(null);
const closeBtnRef = ref<HTMLButtonElement | null>(null);
let previousFocus: HTMLElement | null = null;

let unitsReq = 0;
let unitReq = 0;

async function loadUnits() {
  const d = doc.value;
  const req = ++unitsReq;
  units.value = [];
  unit.value = null;
  unitSt.value = "";
  tocQuery.value = "";
  if (!d) { unitsSt.value = ""; return; }
  unitsSt.value = "loading";
  try {
    const list = await api.docUnits(d);
    if (req !== unitsReq) return;
    units.value = list;
    unitsSt.value = "";
    const targetIdx = props.initialUnitId ? list.findIndex((u) => u.unitId === props.initialUnitId) : -1;
    cur.value = targetIdx >= 0 ? targetIdx : 0;
    if (list.length) void loadUnit();
  } catch {
    if (req !== unitsReq) return;
    unitsSt.value = "error";
  }
}

async function loadUnit() {
  const d = doc.value;
  const u = units.value[cur.value];
  if (!d || !u) return;
  const req = ++unitReq;
  unitSt.value = "loading";
  unit.value = null;
  try {
    const got = await api.docUnitText(d, u.unitId);
    if (req !== unitReq) return;
    unit.value = got;
    unitSt.value = "";
    await nextTick();
    if (paperEl.value) paperEl.value.scrollTop = 0;
  } catch {
    if (req !== unitReq) return;
    unitSt.value = "error";
  }
}

watch([() => props.docId, () => props.initialUnitId], ([id], [prevId]) => {
  if (!id) {
    units.value = [];
    unit.value = null;
    unitsSt.value = "";
    unitSt.value = "";
    if (prevId) restoreFocus();
    return;
  }
  if (!prevId) {
    previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    void nextTick(() => closeBtnRef.value?.focus());
  }
  if (id !== prevId) {
    void loadUnits();
  } else if (props.initialUnitId && units.value.length) {
    const idx = units.value.findIndex((u) => u.unitId === props.initialUnitId);
    if (idx >= 0 && idx !== cur.value) cur.value = idx;
  }
}, { immediate: true });

watch(cur, () => {
  if (doc.value && units.value[cur.value]) void loadUnit();
});

const tocGroups = computed(() => buildDocToc(units.value));
const filteredToc = computed(() => {
  const q = tocQuery.value.trim().toLowerCase();
  if (!q) return tocGroups.value;
  return tocGroups.value
    .map((g) => ({
      chapter: g.chapter,
      items: g.items.filter(
        (it) =>
          it.fullTitle.toLowerCase().includes(q)
          || g.chapter.toLowerCase().includes(q)
          || (it.page != null && `p.${it.page}`.includes(q)),
      ),
    }))
    .filter((g) => g.items.length > 0);
});

const currentUnit = computed(() => units.value[cur.value] ?? null);
const currentSplit = computed(() => splitUnitTitle(unit.value?.title || currentUnit.value?.title || ""));
const blocks = computed(() => (unit.value ? parseReportBlocks(unit.value.text) : []));
const extraTables = computed(() => extraUnitTables(unit.value?.tableIds, blocks.value));

const quarter = computed(() => (doc.value ? docQuarter(doc.value) : null));
const afterCutoff = computed(() => !!doc.value && docAfterCutoff(doc.value, cv.pageQuarter));
const unitCountLabel = computed(() => {
  if (!units.value.length) return "";
  const isPage = units.value.some((u) => u.page != null);
  return isPage ? `총 ${units.value.length}쪽` : `총 ${units.value.length}개 섹션`;
});
const headerMeta = computed(() => {
  const d = doc.value;
  if (!d) return "";
  return [d.publisher, d.date, quarter.value ? `기준 ${quarter.value}` : "", unitCountLabel.value].filter(Boolean).join(" · ");
});

const highlightedUnitId = computed(() => {
  if (!doc.value || !cv.docHighlight?.unitId) return null;
  const card = cv.cards.find((c) => c.id === cv.docHighlight?.cardId && c.kind === "doc" && c.docId === doc.value?.id);
  return card ? cv.docHighlight.unitId : null;
});
const isCurrentHighlighted = computed(() => !!currentUnit.value && highlightedUnitId.value === currentUnit.value.unitId);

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
  if (cv.overlay.tableId) return;  // 위에 공시 원본 표 창이 열려 있으면 그쪽 키 처리를 우선한다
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
onMounted(() => window.addEventListener("keydown", onKeydown));
onBeforeUnmount(() => {
  window.removeEventListener("keydown", onKeydown);
  restoreFocus();
});
</script>

<template>
  <div v-if="props.docId && doc" class="scrim doc-scrim" @click.self="close">
    <div ref="dialogRef" class="overlay doc-overlay" role="dialog" aria-modal="true" :aria-label="doc.title">
      <header>
        <h2 class="ftitle">
          <span class="kind" :data-kind="doc.kind">{{ KIND_LABEL[doc.kind] }}</span>
          <CompanyTag :company="doc.company" />
          <span class="tt" :title="doc.title">{{ doc.title }}</span>
        </h2>
        <p>{{ headerMeta }}</p>
        <div class="doc-ov-hacts">
          <a v-if="doc.url" class="doc-ov-ext" :href="doc.url" target="_blank" rel="noopener">출처 열기</a>
          <button ref="closeBtnRef" type="button" class="x" aria-label="닫기" title="닫기" @click="close">✕</button>
        </div>
      </header>

      <div v-if="afterCutoff" class="overlay-notice" role="status">
        <b>기준 시점 이후 문서</b>
        <span>페이지 기준 시점({{ cv.pageQuarter }}) 이후에 공개된 자료입니다. 분석 근거에서는 제외됩니다.</span>
      </div>

      <div class="doc-ov-grid">
        <aside v-if="units.length" class="doc-ov-toc" aria-label="보고서 목차">
          <div class="doc-ov-toc-search">
            <input v-model="tocQuery" type="search" placeholder="목차 찾기…" aria-label="목차 찾기" />
          </div>
          <nav class="doc-ov-toc-list">
            <p v-if="!filteredToc.length" class="doc-ov-toc-empty">일치하는 목차가 없습니다.</p>
            <div v-for="(g, gi) in filteredToc" :key="gi" class="doc-ov-toc-grp">
              <div v-if="g.chapter" class="doc-ov-toc-ch">{{ g.chapter }}</div>
              <button
                v-for="it in g.items"
                :key="it.unitId"
                type="button"
                class="doc-ov-toc-it"
                :class="{ on: cur === it.index, hl: highlightedUnitId === it.unitId }"
                @click="cur = it.index"
              >
                <span class="toc-idx">{{ it.page != null ? `p.${it.page}` : it.index + 1 }}</span>
                <span class="toc-t">{{ it.title }}</span>
              </button>
            </div>
          </nav>
        </aside>

        <article ref="paperEl" class="doc-ov-paper">
          <div v-if="unitsSt === 'loading'" class="empty" role="status">보고서 목차를 불러오는 중…</div>
          <div v-else-if="unitsSt === 'error'" class="empty" role="alert">
            <p>보고서 원문을 불러오지 못했습니다.</p>
            <button type="button" class="retry" @click="loadUnits">다시 시도</button>
          </div>
          <template v-else-if="units.length">
            <div class="rep-head" :class="{ hl: isCurrentHighlighted }">
              <div v-if="currentSplit.chapter" class="rep-eyebrow">{{ currentSplit.chapter }}</div>
              <div class="rep-title-row">
                <h3>{{ currentSplit.section || currentUnit?.unitId }}</h3>
                <span v-if="currentUnit?.page != null" class="rep-page">p.{{ currentUnit.page }}</span>
                <span v-if="isCurrentHighlighted" class="rep-hl-badge">근거 섹션</span>
              </div>
            </div>

            <div v-if="unitSt === 'loading' && !unit" class="empty" role="status">본문을 불러오는 중…</div>
            <div v-else-if="unitSt === 'error'" class="empty" role="alert">
              <p>이 섹션의 본문을 불러오지 못했습니다.</p>
              <button type="button" class="retry" @click="loadUnit">다시 시도</button>
            </div>
            <div v-else-if="unit" class="rep-body" :class="{ hl: isCurrentHighlighted }">
              <p v-if="!blocks.length" class="rep-empty">이 섹션에 표시할 본문이 없습니다.</p>
              <template v-for="(b, bi) in blocks" :key="bi">
                <h4 v-if="b.type === 'heading'" class="rep-h">{{ b.text }}</h4>
                <p v-else-if="b.type === 'paragraph'" class="rep-p">{{ b.text }}</p>
                <div v-else-if="b.type === 'chart'" class="rep-chart">
                  <span class="rep-chart-lab">차트 텍스트</span>
                  <p>{{ b.text }}</p>
                </div>
                <div v-else-if="b.type === 'table'" class="rep-tbl">
                  <span class="rep-tbl-tag">{{ b.xbrl ? "공시 표" : "원문 표" }}</span>
                  <div class="rep-tbl-meta">
                    <span v-if="b.title && b.title !== b.tableId" class="rep-tbl-title" :title="b.title">{{ b.title }}</span>
                    <code class="rep-tbl-id">{{ b.tableId }}</code>
                  </div>
                  <button v-if="b.xbrl" type="button" class="rep-tbl-btn" @click="cv.openSource(b.tableId)">표 열기</button>
                </div>
              </template>

              <div v-if="extraTables.length" class="rep-rel-tables">
                <span class="rep-rel-lab">포함된 표</span>
                <template v-for="tbl in extraTables" :key="tbl.tableId">
                  <button v-if="tbl.xbrl" type="button" class="rep-tbl-btn" @click="cv.openSource(tbl.tableId)">공시 표 · {{ tbl.tableId }}</button>
                  <span v-else class="rep-tbl-chip"><span class="rep-tbl-tag">원문 표</span><code class="rep-tbl-id">{{ tbl.tableId }}</code></span>
                </template>
              </div>
            </div>
          </template>
          <div v-else-if="doc.summary" class="rep-body">
            <p class="rep-p">{{ doc.summary }}</p>
          </div>
          <div v-else class="empty">표시할 보고서 원문이 없습니다.</div>
        </article>
      </div>

      <footer>
        <span v-if="units.length">{{ cur + 1 }} / {{ units.length }} · {{ doc.publisher }} ({{ doc.date }})</span>
        <span v-else>{{ doc.publisher }} ({{ doc.date }})</span>
        <template v-if="units.length > 1">
          <button type="button" :disabled="cur === 0" @click="cur--">‹ 이전</button>
          <button type="button" :disabled="cur >= units.length - 1" @click="cur++">다음 ›</button>
        </template>
        <button type="button" class="primary" @click="close">닫기</button>
      </footer>
    </div>
  </div>
</template>
