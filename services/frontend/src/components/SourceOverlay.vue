<script setup lang="ts">
// 원본 표 오버레이: 병합 셀 그대로 렌더링하고, 행 드래그/Shift+클릭으로 범위를 고른다.
import { ref, watch, computed, nextTick, onMounted, onBeforeUnmount } from "vue";
import { api, filingAfterCutoff, isTableMissingError, parseTableTitle, periodLabel, type SearchResult, type SourceTable } from "../api";
import { useCanvas, type TableCard } from "../stores/canvas";
import CompanyTag from "./CompanyTag.vue";
import PeriodPicker from "./PeriodPicker.vue";
import NoticeBanner from "./NoticeBanner.vue";
import { displayQuarter } from "../local/period";
import { canConvertTable, displayUnitLabel, formatRawCell } from "./tableUnit";

// pick: 자료 검색 사이드바에서 열면 위에 띄움 (고른 행을 캔버스에 바로 올림)
const props = defineProps<{
  tableId: string | null;
  match: number[];
  cardId?: string | null;
  pick?: boolean;
  versions?: SearchResult[];
}>();
const cv = useCanvas();
const prototypeMode = import.meta.env.MODE === "prototype";
const emit = defineEmits<{
  close: [];
  add: [tableId: string, rows: number[], cols: number[]];
  openNote: [noteNo: string];
  selectVersion: [tableId: string];
}>();
const t = ref<SourceTable | null>(null);
const loading = ref(false);
const loadError = ref<"missing" | "error" | null>(null);
const reloadTick = ref(0);
const sel = ref(new Set<number>()); const cols = ref(new Set<number>());
const dialogRef = ref<HTMLElement | null>(null);
const closeBtnRef = ref<HTMLButtonElement | null>(null);
let previousFocus: HTMLElement | null = null;
let anchor: number | null = null, dragging = false, mode = true, base = new Set<number>(), loadSeq = 0;

function restoreFocus() {
  const prev = previousFocus;
  previousFocus = null;
  if (prev && prev.isConnected) void nextTick(() => prev.focus());
}

function close() {
  emit("close");
  restoreFocus();
}

watch(() => props.tableId, (id, prevId) => {
  if (id && !prevId) {
    previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    void nextTick(() => closeBtnRef.value?.focus());
  } else if (!id && prevId) {
    restoreFocus();
  }
}, { immediate: true });

function onKeydown(e: KeyboardEvent) {
  if (!props.tableId) return;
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

watch([() => props.tableId, reloadTick], async ([id]) => {
  const seq = ++loadSeq;
  anchor = null;  // 이전 표의 Shift+클릭 기준 행이 남지 않게
  dragging = false;
  sel.value = new Set();
  cols.value = new Set();
  loadError.value = null;
  if (!id) { t.value = null; loading.value = false; return; }
  loading.value = true;
  try {
    const loaded = await api.table(id);
    if (seq !== loadSeq) return;
    t.value = loaded;
    const card = props.cardId ? cv.cards.find((c) => c.id === props.cardId) as TableCard : null;
    sel.value = new Set(card?.rows ?? props.match);
    cols.value = new Set(card?.cols ?? loaded.cols.map((_, i) => i));
  } catch (err) {
    if (seq !== loadSeq) return;
    t.value = null;
    const st = api.tableStatus(id);
    loadError.value = st === "missing" || st === "error" ? st : (isTableMissingError(err) ? "missing" : "error");
  } finally {
    if (seq === loadSeq) loading.value = false;
  }
}, { immediate: true });

/** 요청한 tableId와 실제 로드된 표가 일치하고 로딩·오류가 없을 때만 표시·추가를 허용한다 */
const ready = computed(() => !loading.value && !loadError.value && !!t.value && t.value.table_id === props.tableId);
const activeVersion = computed(() => props.versions?.find((v) => v.table_id === props.tableId) ?? null);
const headerSource = computed(() => (ready.value && t.value ? t.value : activeVersion.value ?? t.value));
const matchSet = computed(() => new Set(props.match));
const convertible = computed(() => ready.value && !!t.value && canConvertTable(t.value));
const unitLabel = computed(() => ready.value && t.value ? displayUnitLabel(t.value.unit, cv.unit, convertible.value) : (activeVersion.value?.unit ?? ""));
const titleInfo = computed(() => headerSource.value
  ? parseTableTitle(headerSource.value.table_id, headerSource.value.title, headerSource.value.title_detail)
  : null);
const currentPeriod = computed(() => {
  const src = activeVersion.value ?? (ready.value ? t.value : null);
  return src ? (periodLabel(src.period) || src.period) : "";
});
const headerMeta = computed(() => {
  const src = ready.value && t.value ? t.value : null;
  if (!src || !titleInfo.value) {
    const fb = activeVersion.value;
    return fb ? [fb.basis ? `${fb.basis} 기준` : "", titleInfo.value?.detail ?? "", fb.unit ? `단위 ${fb.unit}` : ""].filter(Boolean).join(" / ") : "";
  }
  return [
    src.basis ? `${src.basis} 기준` : "",
    titleInfo.value.detail,
    unitLabel.value ? `단위 ${unitLabel.value}` : "",
    src.rcept_no ? `접수번호 ${src.rcept_no}` : "",
  ].filter(Boolean).join(" / ");
});
const periodOptions = computed(() => {
  if (!props.cardId && props.versions && props.versions.length > 1) {
    const counts = new Map<string, number>();
    for (const v of props.versions) {
      const p = periodLabel(v.period) || v.period;
      counts.set(p, (counts.get(p) ?? 0) + 1);
    }
    return props.versions.map((v) => {
      const p = periodLabel(v.period) || v.period;
      const sd = (counts.get(p) ?? 0) > 1 ? parseTableTitle(v.table_id, v.title, v.title_detail).shortDetail : "";
      return { value: v.table_id, label: sd ? `${p} (${sd})` : p };
    });
  }
  return props.tableId && currentPeriod.value ? [{ value: props.tableId, label: currentPeriod.value }] : [];
});
const afterCutoff = computed(() => ready.value && !!t.value && filingAfterCutoff(t.value, cv.pageQuarter));
const canAdd = computed(() => ready.value && sel.value.size > 0 && cols.value.size > 0);
function retry() { reloadTick.value++; }
function down(b: number, e: PointerEvent) {
  if (!ready.value) return;
  if (e.shiftKey && anchor !== null) { for (let i = Math.min(anchor, b); i <= Math.max(anchor, b); i++) sel.value.add(i); return; }
  dragging = true; anchor = b; mode = !sel.value.has(b); base = new Set(sel.value); over(b);
}
function over(b: number) {
  if (!dragging || anchor === null) return;
  const s = new Set(base);
  for (let i = Math.min(anchor, b); i <= Math.max(anchor, b); i++) mode ? s.add(i) : s.delete(i);
  sel.value = s;
}
function add() {
  if (!canAdd.value || !t.value) return;
  emit("add", t.value.table_id, [...sel.value].sort((a, b) => a - b), [...cols.value].sort((a, b) => a - b));
}
</script>

<template>
  <div v-if="props.tableId" class="scrim" :class="{ top: pick }" @pointerup="dragging = false">
    <div ref="dialogRef" class="overlay" role="dialog" aria-modal="true" :aria-label="titleInfo?.name ?? '공시 원본 표'">
      <header>
        <h2 v-if="headerSource && titleInfo" class="ftitle">
          <CompanyTag :company="headerSource.company" />
          <span class="tt">{{ titleInfo.name }}</span>
          <span v-if="headerSource.basis" class="basis-tag" :data-basis="headerSource.basis">{{ headerSource.basis }}</span>
        </h2>
        <h2 v-else>공시 원본 표</h2>
        <p>{{ headerMeta || (loading ? "표를 불러오는 중…" : props.tableId) }}</p>
        <button ref="closeBtnRef" type="button" class="x" aria-label="닫기" title="닫기" @click="close">✕</button>
      </header>
      <div class="cols">
        <div v-if="currentPeriod && props.tableId" class="per-group">
          <span class="tlab">분기</span>
          <PeriodPicker
            :model-value="props.tableId"
            :label="currentPeriod"
            :options="periodOptions"
            align="left"
            aria-label="공시 분기 선택"
            @update:model-value="(id) => emit('selectVersion', id)"
          />
        </div>
        <div v-if="!cardId && ready && t" class="col-picks">
          <span class="tlab">가져올 열</span>
          <label v-for="(c, i) in t.cols" :key="i"><input type="checkbox" :checked="cols.has(i)"
            @change="cols.has(i) ? cols.delete(i) : cols.add(i)" /> {{ c }}</label>
        </div>
        <div v-if="convertible" class="seg unit-seg" role="group" aria-label="표시 단위">
          <button type="button" :aria-pressed="cv.unit === 'raw'" @click="cv.unit = 'raw'">{{ prototypeMode ? "원본" : "원본 단위" }}</button>
          <button type="button" :aria-pressed="cv.unit === (prototypeMode ? 'eok' : 'bil')" @click="cv.unit = prototypeMode ? 'eok' : 'bil'">{{ prototypeMode ? "억원" : "십억원" }}</button>
        </div>
      </div>
      <NoticeBanner v-if="afterCutoff" tone="warn" title="기준 시점 이후 공시">
        페이지 기준 시점({{ cv.pageQuarter }}) 이후에 공개된 공시입니다. 분석 근거에서는 제외됩니다.
      </NoticeBanner>
      <div v-if="ready && t && t.caption.length" class="caps">
        <p v-for="c in t.caption" :key="c" class="cap">{{ c }}</p>
      </div>
      <div class="body">
        <p v-if="loading" class="empty" role="status">표를 불러오는 중…</p>
        <p v-else-if="loadError === 'missing'" class="empty" role="alert">원본 표를 찾을 수 없습니다. 자료가 바뀌었을 수 있습니다.</p>
        <div v-else-if="loadError === 'error'" class="empty" role="alert">
          <p>원본 표를 불러오지 못했습니다. 잠시 후 다시 시도하세요.</p>
          <button type="button" class="retry" @click="retry">다시 시도</button>
        </div>
        <table v-else-if="ready && t" class="raw">
          <thead v-if="t.header_rows > 0">
            <tr v-for="(row, r) in t.raw.slice(0, t.header_rows)" :key="'h' + r">
              <component :is="cell[0]" v-for="cell in row" :key="cell[4]" :rowspan="cell[2] > 1 ? cell[2] : undefined" :colspan="cell[3] > 1 ? cell[3] : undefined"
                :class="{ lab: cell[4] < t.label_cols, off: cell[4] >= t.label_cols && !cols.has(cell[4] - t.label_cols) }">{{ displayQuarter(formatRawCell(t, r, cell, cv.unit)) }}</component>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(row, br) in t.raw.slice(t.header_rows)" :key="'b' + br" class="b" :class="{ s: sel.has(br), m: matchSet.has(br) }"
                @pointerdown="down(br, $event)" @pointerover="over(br)">
              <component :is="cell[0]" v-for="cell in row" :key="cell[4]" :rowspan="cell[2] > 1 ? cell[2] : undefined" :colspan="cell[3] > 1 ? cell[3] : undefined"
                :class="{ lab: cell[4] < t.label_cols, off: cell[4] >= t.label_cols && !cols.has(cell[4] - t.label_cols) }">{{ formatRawCell(t, br + t.header_rows, cell, cv.unit) }}</component>
            </tr>
          </tbody>
        </table>
      </div>
      <footer><span>선택 {{ sel.size }}행 × {{ cols.size }}열</span>
        <button type="button" :disabled="!ready || !t" @click="t && t.rows.forEach((_, i) => sel.add(i))">전체 행 선택</button>
        <button type="button" :disabled="!ready || !sel.size" @click="sel.clear()">선택 해제</button>
        <button type="button" class="primary" :disabled="!canAdd" @click="add">{{ cardId ? "카드에 반영" : "캔버스에 올리기" }}</button></footer>
    </div>
  </div>
</template>
