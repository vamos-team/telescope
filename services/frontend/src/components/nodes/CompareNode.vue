<script setup lang="ts">
// 비교 카드(compare · 예전 chart): 원본 표를 받은 뒤 계산(api.compare). 이벤트가 반영될 때마다(version) 다시 계산한다.
// 상단 '비교 계정'(이름 같음 + 확인 완료)에서 계정을 선택하고 아래 '시각화'를 누르면 선택한 계정만 막대그래프로 펼친다.
import { computed, ref, watch } from "vue";
import { api, type CompareResult, type CompareLine, type SourceTable } from "../../api";
import { useCanvas, type ChartCard, type CompareCard, type TableCard } from "../../stores/canvas";
import CardChrome from "./CardChrome.vue";
import PeriodPicker from "../PeriodPicker.vue";
import CompanyTag from "../CompanyTag.vue";
import SideHandles from "./SideHandles.vue";
import KindChip from "./KindChip.vue";
import CardCompany from "./CardCompany.vue";
import { cardChip } from "../cardKind";
import { cardSize as vCardSize } from "../cardSize";

defineOptions({ inheritAttrs: false });  // 장식(CardChrome) + 카드 두 뿌리라 Vue Flow 속성은 넘기지 않음
const props = defineProps<{ data: { cardId: string; onFlag?: (id: string) => void } }>();
const cv = useCanvas();
const card = computed(() => cv.cards.find((c): c is CompareCard | ChartCard => c.id === props.data.cardId && (c.kind === "compare" || c.kind === "chart")));
const chip = cardChip("compare");
const sources = computed(() => (card.value?.sources ?? []).map((id) => cv.cards.find((c): c is TableCard => c.id === id && c.kind === "table")).filter((c) => c !== undefined));
const srcTables = ref<Record<string, SourceTable>>({});
const res = ref<CompareResult | null>(null);
const loading = ref(false);
const loadError = ref(false);
const open = ref(false);
const pickedKeys = ref<string[]>([]);

watch(() => card.value?.id, (id) => {
  open.value = !!card.value && (card.value.kind === "chart" || (!!id && cv.openCharts.has(id)));
  pickedKeys.value = [];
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

// 비교 결과는 십억원이라 화면에는 억원(×10)으로 바꿔 보인다. 막대 길이는 비율이라 그대로 둔다
const eok = (v: number) => (v * 10).toLocaleString("ko-KR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const fmt = (v: number | null | undefined) => v == null ? "—" : v < 0 ? `(${eok(-v)})` : eok(v);
const fmtBar = (v: number | null | undefined) => v == null ? "—" : eok(v);
const tip = (l: CompareLine, i: number) => (l.values[i] ?? []).map((p) => `${p.label} [${p.cell_id}]`).join(" + ");
const diff = (l: CompareLine) => l.totals && l.totals[0] != null && l.totals[1] != null ? l.totals[1]! - l.totals[0]! : null;
const lineKey = (l: CompareLine) => {
  const ids = l.values.flatMap((ps, gi) => (ps ?? []).map((p) => `${gi}:${p.card_id}:${p.cell_id}`)).join(",");
  return `${l.concept_id ?? ""}|${l.label}|${ids}`;
};

// 비교 계정의 출처 열 표시: 어떻게 맞춰진 계정인지
const SOURCE: Record<string, string> = { "동일 계정명": "같음", "계정 사전": "매핑", "표준 계정": "표준" };

// 확인 ✓ / 취소 ✕: 승인하면 상단 '비교 계정'으로 올라가고, 상단에서 ✕를 누르면 다시 '계정 매핑'으로 내려감
// 같은 회사의 연결·별도 그룹이 함께 있으면 회사별 셀 목록을 합쳐 한 번만 기록한다.
function confirm(l: CompareLine) {
  if (!l.concept_id) return;
  const next = l.confirmed ? null : true;
  if (next === null) pickedKeys.value = pickedKeys.value.filter((k) => k !== lineKey(l));
  const byCompany = new Map<string, string[]>();
  res.value?.groups.forEach((g, i) => {
    const ps = l.values[i];
    if (!ps) return;
    const cur = byCompany.get(g.company) ?? [];
    for (const p of ps) if (!cur.includes(p.cell_id)) cur.push(p.cell_id);
    byCompany.set(g.company, cur);
  });
  for (const [company, cells] of byCompany) cv.confirmMapping(l.concept_id, company, cells, next);
}

const isLegacyChart = computed(() => card.value?.kind === "chart");
const plain = computed(() => !!res.value?.lines.length && res.value.lines.every((l) => l.why === "표 그대로"));
const confirmedLines = computed(() => plain.value ? [] : (res.value?.lines ?? []).filter((l) => l.why === "동일 계정명" || l.confirmed));
const pendingLines = computed(() => plain.value ? [] : (res.value?.lines ?? []).filter((l) => l.why !== "동일 계정명" && !l.confirmed));
const selectableLines = computed(() => plain.value ? (res.value?.lines ?? []) : confirmedLines.value);
const isPicked = (l: CompareLine) => pickedKeys.value.includes(lineKey(l));
function togglePick(l: CompareLine) {
  const k = lineKey(l);
  pickedKeys.value = pickedKeys.value.includes(k) ? pickedKeys.value.filter((x) => x !== k) : [...pickedKeys.value, k];
}
const pickedLines = computed(() => selectableLines.value.filter((l) => isPicked(l)));
watch(pickedLines, (xs) => {
  if (open.value && !isLegacyChart.value && !xs.length) open.value = false;
});
// 일반 비교 카드는 선택한 계정만 그린다(D35). 예전 chart 카드는 처음 열 때 값이 있는 기존 대응 행을 유지한다.
const chartSource = computed(() => pickedLines.value.length ? pickedLines.value : (isLegacyChart.value ? (res.value?.lines ?? []) : []));
const shown = computed(() => chartSource.value.filter((l) => l.totals?.some((v) => v != null)));
const max = computed(() => Math.max(1, ...shown.value.flatMap((l) => (l.totals ?? []).map((v) => Math.abs(v ?? 0)))));
const sub = computed(() => res.value ? [new Set(res.value.groups.map((g) => g.basis)).size > 1 ? "연결 · 별도 섞임" : res.value.groups[0]?.basis, "단위 억원"].filter(Boolean).join(" · ") : "");

// 원본 표를 비교에서만 뺀다(표 카드는 남김). 원본 목록을 바꾸는 이벤트가 없어 남은 표로 같은 자리에 다시 만든다.
// 비교는 표 2개 이상이라 3개부터 ✕를 보인다. 비교 카드의 메모 · 연결은 함께 사라진다
function dropSource(tableCardId: string) {
  const c = card.value;
  if (!c) return;
  const rest = c.sources.filter((s) => s !== tableCardId), pos = { x: c.x, y: c.y };
  // 비교 카드를 다시 만들면 이 카드에 닿은 사용자 연결(원본 표와 직접 이은 선 포함) · 선 메모와 카드 메모가 사라지므로 미리 묻는다.
  // 원본 표 점선은 화면이 따로 그리는 것이라 cv.links에 없다
  const lost = cv.links.filter((l) => l.source === c.id || l.target === c.id);
  const memos = lost.filter((l) => l.memo).length;
  const parts = [lost.length && `연결 ${lost.length}개${memos ? `(선 메모 ${memos}개 포함)` : ""}`, c.memo && "카드 메모"].filter(Boolean);
  if (parts.length && !window.confirm(`이 표를 빼면 비교 카드를 다시 만들어 ${parts.join(" · ")}가 사라집니다. 뺄까요?`)) return;
  cv.replaceCompareSources(c.id, rest, pos);
}

function toggleViz() {
  if (open.value) { open.value = false; return; }
  if (!pickedLines.value.length && !isLegacyChart.value) return;
  open.value = true;
}
</script>

<template>
  <CardChrome v-if="card" :id="card.id" :card="card" @flag="(id) => data.onFlag?.(id)" />
  <section v-card-size="{ kind: 'compare' }" v-if="card" class="card cmp" :data-k="chip.family" :class="{ focus: cv.focus === card.id }">
    <SideHandles />
    <header class="drag-handle"><KindChip :chip="chip" /><CardCompany :card="card" />
      <div class="t">
        <b v-if="res">{{ plain ? "표 모음" : "계정 대응 비교" }}: {{ res.groups.map((g) => g.company + " " + g.basis).join(" vs ") }}</b>
        <b v-else>계정 대응 비교</b>
        <small><span class="klbl">{{ chip.label }}</span> · {{ sub || "단위 억원" }}</small>
      </div>
      <button class="nodrag" @click="cv.remove(card.id)" aria-label="카드 닫기">✕</button>
    </header>
    <div class="card-body">
    <p v-if="!res" class="cempty" role="status">{{ loadError ? "원본 표를 불러오지 못했습니다." : "원본 표를 불러오는 중…" }}</p>
    <template v-else>
      <p v-if="loadError" class="cempty" role="status">원본 표를 불러오지 못했습니다.</p>
      <div class="periods nodrag nowheel">
        <!-- 이어진 원본 표: 표마다 내용 크기만큼 한 칸, 빼기 ✕는 맨 오른쪽(#553) -->
        <div v-for="s in sources" :key="s.id" class="src">
          <CompanyTag :company="srcTables[s.tableId]?.company ?? ''" size="sm" />
          <b>{{ srcTables[s.tableId]?.title }}</b>
          <PeriodPicker :model-value="String(s.vcol)"
            :label="srcTables[s.tableId]?.cols[s.vcol] ?? '비교 열'"
            :options="s.cols.map((c) => ({ value: String(c), label: srcTables[s.tableId]?.cols[c] ?? String(c + 1) }))"
            aria-label="비교 열 선택" @update:model-value="(c) => cv.setPeriod(s.id, Number(c))" />
          <button v-if="sources.length > 2 && !cv.readOnly" type="button" class="drop" :aria-label="`${srcTables[s.tableId]?.company} ${srcTables[s.tableId]?.title} 비교에서 빼기`" title="비교에서 빼기" @click="dropSource(s.id)">✕</button>
        </div>
      </div>
      <div class="tw nodrag nowheel"><table class="g">
        <thead><tr><th>{{ plain ? "계정" : `비교 계정 (${confirmedLines.length})` }}</th><th v-for="g in res.groups" :key="g.company + g.basis">{{ g.company }}</th>
          <th v-if="res.groups.length === 2">{{ res.groups[1].company }} − {{ res.groups[0].company }}</th><th v-if="!plain" class="chk">출처</th></tr></thead>
        <tbody>
          <template v-if="plain">
            <tr v-for="l in res.lines" :key="lineKey(l)" class="pickrow" :class="{ picked: isPicked(l) }" @click="togglePick(l)">
              <td :title="l.note ?? ''">
                <button type="button" class="row-pick" :aria-pressed="isPicked(l)" @click.stop="togglePick(l)">{{ l.label }}</button>
              </td>
              <td v-for="(_, gi) in res.groups" :key="gi" :title="tip(l, gi)">{{ fmt(l.totals?.[gi]) }}<small v-if="(l.values[gi]?.length ?? 0) > 1"> Σ{{ l.values[gi]!.length }}</small></td>
              <td v-if="res.groups.length === 2">{{ fmt(diff(l)) }}</td>
            </tr>
          </template>
          <template v-else>
            <tr v-for="l in confirmedLines" :key="'c|' + lineKey(l)" class="pickrow" :class="{ picked: isPicked(l) }" @click="togglePick(l)">
              <td :title="l.note ?? ''">
                <button type="button" class="row-pick" :aria-pressed="isPicked(l)" @click.stop="togglePick(l)">{{ l.label }}</button>
                <button v-if="l.concept_id && l.confirmed" type="button" class="rm" title="확인 취소 (계정 매핑으로 내림)" aria-label="확인 취소" @click.stop="confirm(l)">✕</button>
              </td>
              <td v-for="(_, gi) in res.groups" :key="gi" :title="tip(l, gi)">{{ fmt(l.totals?.[gi]) }}<small v-if="(l.values[gi]?.length ?? 0) > 1"> Σ{{ l.values[gi]!.length }}</small></td>
              <td v-if="res.groups.length === 2">{{ fmt(diff(l)) }}</td>
              <td class="chk"><small>{{ SOURCE[l.why] ?? l.why }}</small></td>
            </tr>
            <tr v-if="pendingLines.length" class="grp">
              <td>계정 매핑 ({{ pendingLines.length }})</td>
              <td v-for="g in res.groups" :key="'mh' + g.company + g.basis">{{ g.company }}</td>
              <td v-if="res.groups.length === 2">{{ res.groups[1].company }} − {{ res.groups[0].company }}</td>
              <td class="chk">확인</td>
            </tr>
            <tr v-for="(l, i) in pendingLines" :key="'m' + l.label + i">
              <td :title="l.note ?? ''">{{ l.label }} <small>{{ l.why }}</small></td>
              <td v-for="(_, gi) in res.groups" :key="gi" :title="tip(l, gi)">{{ fmt(l.totals?.[gi]) }}<small v-if="(l.values[gi]?.length ?? 0) > 1"> Σ{{ l.values[gi]!.length }}</small></td>
              <td v-if="res.groups.length === 2">{{ fmt(diff(l)) }}</td>
              <td class="cf chk">
                <template v-if="l.concept_id">
                  <button type="button" :title="'대응 확인 (위로 올림)'" @click="confirm(l)">✓</button>
                  <small v-if="l.recheck" class="recheck">다시 확인 필요</small>
                </template>
              </td>
            </tr>
          </template>
        </tbody></table></div>
      <div v-if="open" class="cmp-chart">
        <div class="legend2"><span v-for="(g, i) in res.groups" :key="g.company + g.basis"><i :data-i="i" :data-company="g.company" />{{ g.company }}</span></div>
        <p v-if="!shown.length" class="cempty">고른 계정에 그릴 값이 없어요.</p>
        <div v-else class="bars nodrag nowheel">
          <div v-for="l in shown" :key="lineKey(l)" class="bl">
            <b>{{ l.label }}</b>
            <div v-for="(g, gi) in res.groups" :key="g.company + g.basis" class="br">
              <span class="n">{{ g.company }}</span>
              <span class="track"><span class="fill" :data-i="gi" :data-company="g.company" :class="{ neg: (l.totals?.[gi] ?? 0) < 0 }"
                :style="{ width: (Math.abs(l.totals?.[gi] ?? 0) / max * 100) + '%' }" /></span>
              <span class="v">{{ fmtBar(l.totals?.[gi]) }}</span>
            </div>
          </div>
        </div>
      </div>
      <div class="cmp-toggle nodrag">
        <button type="button" :class="{ primary: !open && (pickedLines.length > 0 || isLegacyChart) }" :disabled="!open && !pickedLines.length && !isLegacyChart"
          :aria-expanded="open" @click="toggleViz">
          {{ open ? "시각화 접기" : pickedLines.length ? `시각화 (${pickedLines.length})` : "시각화" }}
        </button>
      </div>
    </template>
    </div>
  </section>
</template>
