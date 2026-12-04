<script setup lang="ts">
// 원본 표 오버레이: 병합 셀 그대로 렌더링하고, 행 드래그/Shift+클릭으로 범위를 고른다.
import { ref, watch, computed } from "vue";
import { api, filingAfterCutoff, periodLabel, type SearchResult, type SourceTable } from "../api";
import { useCanvas, type TableCard } from "../stores/canvas";
import PeriodPicker from "./PeriodPicker.vue";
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
const emit = defineEmits<{
  close: [];
  add: [tableId: string, rows: number[], cols: number[]];
  openNote: [noteNo: string];
  selectVersion: [tableId: string];
}>();
const t = ref<SourceTable | null>(null);
const sel = ref(new Set<number>()); const cols = ref(new Set<number>());
let anchor: number | null = null, dragging = false, mode = true, base = new Set<number>(), loadSeq = 0;

watch(() => props.tableId, async (id) => {
  const seq = ++loadSeq;
  anchor = null;  // 이전 표의 Shift+클릭 기준 행이 남지 않게
  if (!id) { t.value = null; return; }
  const loaded = await api.table(id);
  if (seq !== loadSeq) return;
  t.value = loaded;
  const card = props.cardId ? cv.cards.find((c) => c.id === props.cardId) as TableCard : null;
  sel.value = new Set(card?.rows ?? props.match);
  cols.value = new Set(card?.cols ?? loaded.cols.map((_, i) => i));
}, { immediate: true });

const matchSet = computed(() => new Set(props.match));
const convertible = computed(() => !!t.value && canConvertTable(t.value));
const unitLabel = computed(() => t.value ? displayUnitLabel(t.value.unit, cv.unit, convertible.value) : "");
const currentPeriod = computed(() => t.value ? (periodLabel(t.value.period) || t.value.period) : "");
const periodOptions = computed(() => {
  if (!props.cardId && props.versions && props.versions.length > 1) {
    return props.versions.map((v) => ({ value: v.table_id, label: periodLabel(v.period) || v.period }));
  }
  return t.value && currentPeriod.value ? [{ value: t.value.table_id, label: currentPeriod.value }] : [];
});
const afterCutoff = computed(() => !!t.value && filingAfterCutoff(t.value, cv.pageQuarter));
function down(b: number, e: PointerEvent) {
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
  if (!t.value || !sel.value.size || !cols.value.size) return;
  emit("add", t.value.table_id, [...sel.value].sort((a, b) => a - b), [...cols.value].sort((a, b) => a - b));
}
</script>

<template>
  <div v-if="t" class="scrim" :class="{ top: pick }" @pointerup="dragging = false">
    <div class="overlay" role="dialog" :aria-label="t.title">
      <header>
        <h2>{{ t.company }} · {{ t.title }} <small>{{ currentPeriod }}</small></h2>
        <p>{{ t.basis }} 기준 / 단위 {{ unitLabel }} / 접수번호 {{ t.rcept_no }}</p>
        <button type="button" class="x" aria-label="닫기" title="닫기" @click="emit('close')">✕</button>
      </header>
      <div class="cols">
        <div v-if="currentPeriod" class="per-group">
          <span class="tlab">분기</span>
          <PeriodPicker
            :model-value="t.table_id"
            :label="currentPeriod"
            :options="periodOptions"
            align="left"
            aria-label="공시 분기 선택"
            @update:model-value="(id) => emit('selectVersion', id)"
          />
        </div>
        <div v-if="!cardId" class="col-picks">
          <span class="tlab">가져올 열</span>
          <label v-for="(c, i) in t.cols" :key="i"><input type="checkbox" :checked="cols.has(i)"
            @change="cols.has(i) ? cols.delete(i) : cols.add(i)" /> {{ c }}</label>
        </div>
        <div v-if="convertible" class="seg unit-seg" role="group" aria-label="표시 단위">
          <button type="button" :aria-pressed="cv.unit === 'raw'" @click="cv.unit = 'raw'">원본 단위</button>
          <button type="button" :aria-pressed="cv.unit === 'bil'" @click="cv.unit = 'bil'">십억원</button>
        </div>
      </div>
      <div v-if="afterCutoff" class="overlay-notice" role="status">
        <b>기준 시점 이후 공시</b>
        <span>페이지 기준 시점({{ cv.pageQuarter }}) 이후에 공개된 공시입니다. 분석 근거에서는 제외됩니다.</span>
      </div>
      <div v-if="t.caption.length" class="caps">
        <p v-for="c in t.caption" :key="c" class="cap">{{ c }}</p>
      </div>
      <div class="body">
        <table class="raw">
          <thead v-if="t.header_rows > 0">
            <tr v-for="(row, r) in t.raw.slice(0, t.header_rows)" :key="'h' + r">
              <component :is="cell[0]" v-for="cell in row" :key="cell[4]" :rowspan="cell[2] > 1 ? cell[2] : undefined" :colspan="cell[3] > 1 ? cell[3] : undefined"
                :class="{ lab: cell[4] < t.label_cols, off: cell[4] >= t.label_cols && !cols.has(cell[4] - t.label_cols) }">{{ formatRawCell(t, r, cell, cv.unit) }}</component>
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
        <button @click="t.rows.forEach((_, i) => sel.add(i))">전체 행 선택</button>
        <button @click="sel.clear()">선택 해제</button>
        <button class="primary" @click="add">{{ cardId ? "카드에 반영" : "캔버스에 올리기" }}</button></footer>
    </div>
  </div>
</template>
