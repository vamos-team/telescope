<script setup lang="ts">
// 비교 카드(compare · 예전 chart): 원본 표를 받은 뒤 계산(api.compare). 이벤트가 반영될 때마다(version) 다시 계산한다.
// 표 아래 가운데 '시각화' 토글로 같은 카드 안에 막대그래프를 펼친다(펼침 상태는 저장하지 않음).
import { computed, ref, watch } from "vue";
import { api, type CompareResult, type CompareLine, type SourceTable } from "../../api";
import { useCanvas, type ChartCard, type CompareCard, type TableCard } from "../../stores/canvas";
import CardMemo from "./CardMemo.vue";
import CardChrome from "./CardChrome.vue";
import SideHandles from "./SideHandles.vue";

defineOptions({ inheritAttrs: false });  // 장식(CardChrome) + 카드 두 뿌리라 Vue Flow 속성은 넘기지 않음
const props = defineProps<{ data: { cardId: string; onFlag?: (id: string) => void } }>();
const cv = useCanvas();
const card = computed(() => cv.cards.find((c): c is CompareCard | ChartCard => c.id === props.data.cardId && (c.kind === "compare" || c.kind === "chart")));
const sources = computed(() => (card.value?.sources ?? []).map((id) => cv.cards.find((c): c is TableCard => c.id === id && c.kind === "table")).filter((c) => c !== undefined));
const srcTables = ref<Record<string, SourceTable>>({});
const res = ref<CompareResult | null>(null);
const loading = ref(false);
const loadError = ref(false);
const open = ref(false);

watch(() => card.value?.id, (id) => {
  open.value = !!card.value && (card.value.kind === "chart" || (!!id && cv.openCharts.has(id)));
}, { immediate: true });

// 원본 표를 모두 받은 뒤 api.compare를 부른다. 실패하면 이전 결과를 유지하고 안내한다.
watch([() => cv.sessionId, () => card.value?.id, () => card.value?.version, () => sources.value.map((s) => s.tableId).join("|")], async ([sid, id], previous, onCleanup) => {
  let current = true;
  onCleanup(() => { current = false; });
  if (sid !== previous?.[0] || id !== previous?.[1]) res.value = null;
  loadError.value = false;
  if (!id) return;
  const ss = sources.value;
  loading.value = true;
  try {
    const loaded = await Promise.all(ss.map(async (s) => [s.tableId, await api.table(s.tableId)] as const));
    if (!current) return;
    for (const [tid, tbl] of loaded) srcTables.value[tid] = tbl;
    const result = await api.compare(sid, id);
    if (current) res.value = result;
  } catch {
    if (current) loadError.value = true;
  } finally {
    if (current) loading.value = false;
  }
}, { immediate: true, flush: "sync" });

const fmt = (v: number | null | undefined) => {
  if (v == null) return "—";
  const s = Math.abs(v).toLocaleString("ko-KR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  return v < 0 ? `(${s})` : s;
};
const fmtBar = (v: number | null | undefined) => v == null ? "—" : v.toLocaleString("ko-KR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const tip = (l: CompareLine, i: number) => (l.values[i] ?? []).map((p) => `${p.label} [${p.cell_id}]`).join(" + ");
const diff = (l: CompareLine) => l.totals && l.totals[0] != null && l.totals[1] != null ? l.totals[1]! - l.totals[0]! : null;
// 확인 ✓: 계산에는 영향 없이 확인 표시만 기록. 이미 확인한 줄을 다시 누르면 취소
function confirm(l: CompareLine) {
  if (!l.concept_id) return;
  const next = l.confirmed ? null : true;
  res.value?.groups.forEach((g, i) => l.values[i] && cv.confirmMapping(l.concept_id!, g.company, l.values[i]!.map((p) => p.cell_id), next));
}
const plain = computed(() => !!res.value?.lines.length && res.value.lines.every((l) => l.why === "표 그대로"));
const sub = computed(() => res.value ? [new Set(res.value.groups.map((g) => g.basis)).size > 1 ? "연결 · 별도 섞임" : res.value.groups[0]?.basis, "단위 십억원"].filter(Boolean).join(" · ") : "");
const shown = computed(() => (res.value?.lines ?? []).filter((l) => l.totals?.some((v) => v != null)));
const max = computed(() => Math.max(1, ...shown.value.flatMap((l) => (l.totals ?? []).map((v) => Math.abs(v ?? 0)))));
</script>

<template>
  <CardChrome v-if="card" :id="card.id" @flag="(id) => data.onFlag?.(id)" />
  <section v-if="card" class="card cmp" :class="{ focus: cv.focus === card.id }">
    <SideHandles />
    <header class="drag-handle"><span class="co">비교</span>
      <div class="t">
        <b v-if="res">{{ plain ? "표 모음" : "계정 대응 비교" }}: {{ res.groups.map((g) => g.company + " " + g.basis).join(" vs ") }}</b>
        <b v-else>계정 대응 비교</b>
        <small>{{ sub || "단위 십억원" }}</small>
      </div>
      <button class="nodrag" @click="cv.remove(card.id)" aria-label="카드 닫기">✕</button>
    </header>
    <p v-if="!res" class="cempty" role="status">{{ loadError ? "원본 표를 불러오지 못했습니다." : "원본 표를 불러오는 중…" }}</p>
    <template v-else>
      <p v-if="loadError" class="cempty" role="status">원본 표를 불러오지 못했습니다.</p>
      <div class="periods nodrag">
        <label v-for="s in sources" :key="s.id"><span>{{ srcTables[s.tableId]?.company }} {{ srcTables[s.tableId]?.title }}</span>
          <select :value="s.vcol" @change="cv.setPeriod(s.id, +($event.target as HTMLSelectElement).value)">
            <option v-for="c in s.cols" :key="c" :value="c">{{ srcTables[s.tableId]?.cols[c] }}</option></select></label>
      </div>
      <div class="tw nodrag nowheel"><table class="g">
        <thead><tr><th>계정 (근거)</th><th v-for="g in res.groups" :key="g.company + g.basis">{{ g.company }}</th>
          <th v-if="res.groups.length === 2">{{ res.groups[1].company }} − {{ res.groups[0].company }}</th><th v-if="!plain">확인</th></tr></thead>
        <tbody>
          <tr v-for="(l, i) in res.lines" :key="l.label + i" :class="{ okrow: l.confirmed }">
            <td :title="l.note ?? ''">{{ l.label }} <small v-if="l.why !== '표 그대로'">{{ l.why }}</small></td>
            <td v-for="(_, gi) in res.groups" :key="gi" :title="tip(l, gi)">{{ fmt(l.totals?.[gi]) }}<small v-if="(l.values[gi]?.length ?? 0) > 1"> Σ{{ l.values[gi]!.length }}</small></td>
            <td v-if="res.groups.length === 2">{{ fmt(diff(l)) }}</td>
            <td v-if="!plain" class="cf">
              <template v-if="l.concept_id">
                <button :aria-pressed="!!l.confirmed" :title="l.confirmed ? '확인 취소' : '대응 확인'" @click="confirm(l)">✓</button>
                <small v-if="l.recheck" class="recheck">다시 확인 필요</small>
              </template>
              <small v-else-if="l.why === '동일 계정명'">이름 같음</small>
            </td>
          </tr>
        </tbody></table></div>
      <footer v-if="plain">공통 계정이 없어 고른 표의 행을 그대로 모았어요 · {{ res.lines.length }}행</footer>
      <footer v-else>대응 {{ res.lines.length }}개 · 확인 {{ res.lines.filter((l) => l.confirmed).length }}개 · Σ는 여러 계정 합산 · 셀에 마우스를 올리면 구성 계정</footer>
      <div v-if="open" class="cmp-chart">
        <div class="legend2"><span v-for="(g, i) in res.groups" :key="g.company + g.basis"><i :data-i="i" />{{ g.company }}</span></div>
        <p v-if="!shown.length" class="cempty">고른 표에 그릴 값이 없어요.</p>
        <div v-else class="bars nodrag nowheel">
          <div v-for="(l, i) in shown" :key="l.label + i" class="bl">
            <b>{{ l.label }}</b>
            <div v-for="(g, gi) in res.groups" :key="g.company + g.basis" class="br">
              <span class="n">{{ g.company }}</span>
              <span class="track"><span class="fill" :data-i="gi" :class="{ neg: (l.totals?.[gi] ?? 0) < 0 }"
                :style="{ width: (Math.abs(l.totals?.[gi] ?? 0) / max * 100) + '%' }" /></span>
              <span class="v">{{ fmtBar(l.totals?.[gi]) }}</span>
            </div>
          </div>
        </div>
      </div>
      <div class="cmp-toggle nodrag">
        <button type="button" :aria-expanded="open" @click="open = !open">{{ open ? "시각화 접기" : "시각화" }}</button>
      </div>
    </template>
    <CardMemo :id="card.id" :text="card.memo" />
  </section>
</template>
