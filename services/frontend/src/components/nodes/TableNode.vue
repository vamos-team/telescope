<script setup lang="ts">
// 캔버스 위 원본 슬라이스 카드. 원본 값은 store의 SourceTable, 편집은 card.edits 레이어.
import { computed, ref, watch } from "vue";
import { api, companyLabel, isTableMissingError, parseTableTitle, periodLabel, shown, type SourceTable } from "../../api";
import { finVersion } from "../../local/dart";
import { useCanvas, type TableCard } from "../../stores/canvas";
import CardMemo from "./CardMemo.vue";
import { cardStatus } from "../tableCardStatus";
import { canConvertTable, cellFactor, displayUnitLabel, formatTableCell } from "../tableUnit";
import CardChrome from "./CardChrome.vue";
import PeriodPicker from "../PeriodPicker.vue";
import { displayQuarter } from "../../local/period";
import SideHandles from "./SideHandles.vue";

defineOptions({ inheritAttrs: false });  // 장식(CardChrome) + 카드 두 뿌리라 Vue Flow 속성은 넘기지 않음
const props = defineProps<{ data: { cardId: string; onFlag?: (id: string) => void } }>();
const cv = useCanvas();
const prototypeMode = import.meta.env.MODE === "prototype";
const card = computed(() => cv.cards.find((c) => c.id === props.data.cardId) as TableCard);
const isPureDashEvidence = computed(() => { void finVersion.value; return card.value ? cv.isPureDashEvidenceTable(card.value.id) : false; });
const t = ref<SourceTable | null>(null);
const failedStatus = ref<"missing" | "error" | null>(null);
const loadErr = computed<"missing" | "error" | null>(() => {
  if (t.value) return null;
  const st = card.value ? api.tableStatus(card.value.tableId) : "idle";
  if (st === "missing" || st === "error") return st;
  return failedStatus.value;
});
// 캔버스를 바꾸면 같은 카드 ID에 다른 표가 올 수 있어 tableId를 감시해 다시 읽음. 늦게 온 이전 응답은 버림
watch(() => card.value?.tableId, async (id) => {
  t.value = null; failedStatus.value = null;
  if (!id) return;
  try {
    const loaded = await api.table(id);
    if (card.value?.tableId === id) t.value = loaded;
  } catch (err) {
    if (card.value?.tableId === id) {
      const st = api.tableStatus(id);
      failedStatus.value = st === "missing" || st === "error" ? st : (isTableMissingError(err) ? "missing" : "error");
    }
  }
}, { immediate: true });

// 화면 표시값: negated 행은 부호를 뒤집어 보인다(#411). 저장 · 수정값은 원본 부호
const val = (r: number, c: number) => {
  const k = `${r},${c}`, row = t.value!.rows[r];
  return shown(row, k in card.value.edits ? card.value.edits[k] : row.values[c]);
};
// 적재 판이 바뀌어 저장한 행이 표에 없을 수 있어 있는 행만 그림
const rows = computed(() => {
  const rs = card.value.rows.filter((r) => t.value && r < t.value.rows.length); const s = card.value.sort; if (!s || !t.value) return rs;
  const get = (r: number) => (s.key === "label" ? t.value!.rows[r].label : val(r, s.key as number));
  return rs.sort((a, b) => { const x = get(a), y = get(b); const d = typeof x === "string" ? x.localeCompare(y as string, "ko") : (x ?? 0) - ((y as number) ?? 0); return s.desc ? -d : d; });
});
function cycleSort(key: string | number) {
  const s = card.value.sort;
  if (!s || s.key !== key) cv.sortCard(card.value.id, key, key !== "label");
  else if (s.desc === (key !== "label")) cv.sortCard(card.value.id, key, !s.desc);
  else cv.sortCard(card.value.id, null);
}
// 표시 단위: 원본 그대로 또는 십억원 환산 (편집은 원본 단위로 되돌려 저장, 비금액 셀은 환산 제외)
const titleInfo = computed(() => t.value ? parseTableTitle(t.value.table_id, t.value.title, t.value.title_detail) : null);
const cardSub = computed(() => t.value && titleInfo.value
  ? [t.value.basis, titleInfo.value.shortDetail, periodLabel(t.value.period) || t.value.rcept_no].filter(Boolean).join(" · ")
  : "");
const unitLabel = computed(() => t.value ? displayUnitLabel(t.value.unit, cv.unit, canConvertTable(t.value)) : "");
// 값 없는 칸 · 찾지 못한 행 · 옮기지 못한 수정값 (api-spec 8장, 카드 바닥에 따로 표시)
const status = computed(() => t.value ? cardStatus(t.value, card.value) : { lostRows: 0, lostEdits: 0, missingCells: 0 });
const fmt = (r: number, c: number, v: number | null | undefined) =>
  t.value ? formatTableCell(t.value, r, c, v, cv.unit) : "—";
const noteId = (n: string) => api.noteTable(t.value!.rcept_no, n);
function edit(r: number, c: number, e: Event) {
  const s = (e.target as HTMLElement).innerText.trim();
  if (s === fmt(r, c, val(r, c)) || (!s && val(r, c) == null)) return;  // 포커스만 두었다 벗어나면 저장하지 않음 (표시용 반올림이 원본을 바꾸지 않게)
  const neg = /^\(.*\)$/.test(s) || s.startsWith("-");
  const n = s ? parseFloat(s.replace(/[(),\s-]/g, "")) : null;
  const f = t.value ? cellFactor(t.value, r, c, cv.unit) : 1;
  if (n === null || !Number.isNaN(n)) cv.editCell(card.value.id, r, c, shown(t.value!.rows[r], n === null ? null : (neg ? -n : n) / f));
}
</script>

<template>
  <CardChrome v-if="card" :id="card.id" @flag="(id) => data.onFlag?.(id)" />
  <section v-if="card" class="card drag-handle" data-src="dart" :class="{ focus: cv.focus === card.id }">
    <SideHandles />
    <header class="drag-handle">
      <template v-if="t"><span class="co">공시 {{ companyLabel(t.company) }}</span><div class="t"><b>{{ titleInfo!.name }}</b><small>{{ cardSub }}</small></div>
        <button class="nodrag txt" @click="cv.openSource(card.tableId, [], card.id)" title="원본 표에서 행 고르기">원본</button></template>
      <template v-else><span class="co">공시</span><div class="t"><b>{{ loadErr === "error" ? "조회 실패" : loadErr === "missing" ? "원본 없음" : "공시 표" }}</b><small>{{ card.tableId }}</small></div></template>
      <button v-if="!isPureDashEvidence" class="nodrag" @click="cv.remove(card.id)" aria-label="카드 닫기">✕</button>
    </header>
    <p v-if="loadErr === 'error'" class="empty" role="alert">공시 표를 불러오지 못했습니다. 잠시 후 다시 시도하세요.</p>
    <p v-else-if="loadErr === 'missing'" class="empty" role="alert">원본을 찾을 수 없습니다. 자료가 바뀌었을 수 있습니다.</p>
    <p v-else-if="!t" class="empty" role="status">표를 불러오는 중…</p>
    <template v-else>
    <p v-if="!t.rows.length" class="empty">표에 값이 없습니다.</p>
    <p v-else-if="!rows.length" class="empty">{{ status.lostRows ? "저장한 행을 원본 표에서 찾지 못했습니다." : "표시할 행이 없습니다." }}</p>
    <div v-else class="tw nodrag nowheel">
      <table class="g"><thead><tr>
        <th @click="cycleSort('label')">계정</th>
        <th v-for="c in card.cols" :key="c" @click="cycleSort(c)">{{ displayQuarter(t.cols[c]) }}</th>
      </tr></thead><tbody>
        <tr v-for="r in rows" :key="r">
          <td :style="{ paddingLeft: 8 + t.rows[r].depth * 12 + 'px' }">{{ t.rows[r].label }}<small v-if="t.rows[r].grp"> {{ t.rows[r].grp }}</small>
            <template v-for="n in t.rows[r].notes" :key="n"><button v-if="noteId(n)" class="note"
              @click="cv.openSource(noteId(n))">주{{ n }}</button></template>
            <button class="rm" @click="cv.removeRow(card.id, r)" aria-label="행 제거">✕</button></td>
          <td v-for="c in card.cols" :key="c" class="v" :class="{ edited: `${r},${c}` in card.edits }" contenteditable
              :title="`${r},${c}` in card.edits ? '원본: ' + fmt(r, c, shown(t.rows[r], t.rows[r].values[c])) : ''" @blur="edit(r, c, $event)">{{ fmt(r, c, val(r, c)) }}</td>
        </tr>
      </tbody></table>
    </div>
    <footer>단위 {{ unitLabel }} · {{ rows.length }}행<b v-if="status.missingCells" class="miss"> · 값 {{ status.missingCells }}개 없음</b><b v-if="status.lostRows" class="miss"> · 행 {{ status.lostRows }}개를 찾지 못했습니다</b><b v-if="status.lostEdits" class="miss"> · 수정한 값 {{ status.lostEdits }}개를 옮기지 못했습니다</b>
      <span v-if="prototypeMode" class="compare-column nodrag">
        <span>비교 열</span>
        <PeriodPicker :model-value="String(card.vcol)" :label="t.cols[card.vcol] ?? '선택'"
          :options="card.cols.map((c) => ({ value: String(c), label: t!.cols[c] }))"
          aria-label="비교 열 선택" @update:model-value="(c) => cv.setPeriod(card.id, Number(c))" />
      </span>
      <select v-else class="nodrag" :value="card.vcol" @change="cv.setPeriod(card.id, +($event.target as HTMLSelectElement).value)">
        <option v-for="c in card.cols" :key="c" :value="c">비교 열: {{ displayQuarter(t.cols[c]) }}</option></select></footer>
    </template>
    <CardMemo :id="card.id" :text="card.memo" />
  </section>
</template>
