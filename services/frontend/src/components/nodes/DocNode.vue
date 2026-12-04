<script setup lang="ts">
// IR·AR·뉴스·사내 자료 카드. 내용은 요약본과 핵심 수치(f번호 = 프롬프트의 [doc:ID#f번호])
// 공시 원문 · IR · 잠정실적은 요약 대신 원문 첫 문장으로 접어 두고, 원문 펼치기로 카드 안에서 페이지 · 섹션 단위 원문을 읽는다(#400)
import { computed, ref, watch } from "vue";
import { api, docRceptNo, docTitle, KIND_LABEL, SOURCE_TEXT_KINDS } from "../../api";
import type { DocUnit, DocUnitText } from "../../sync/http";
import { useCanvas, type DocCard } from "../../stores/canvas";
import { FILING_SYNC_MODE } from "../../sync/config";
import CardMemo from "./CardMemo.vue";
import CardChrome from "./CardChrome.vue";
import SideHandles from "./SideHandles.vue";

defineOptions({ inheritAttrs: false });  // 장식(CardChrome) + 카드 두 뿌리라 Vue Flow 속성은 넘기지 않음
const props = defineProps<{ data: { cardId: string; onFlag?: (id: string) => void } }>();
const cv = useCanvas();
const card = computed(() => cv.cards.find((c) => c.id === props.data.cardId) as DocCard);
const d = computed(() => api.docs.get(card.value.docId));
const summary = computed(() => {
  const s = d.value?.summary?.trim() ?? "";
  return s && s !== d.value?.title ? s : "";
});
// 원문 단위: 펼침 여부 · 현재 단위는 이 카드 화면에서만 쓰는 상태(공동 편집 상태에 넣지 않음)
const hasSource = computed(() => !!d.value && SOURCE_TEXT_KINDS.includes(d.value.kind));
const units = ref<DocUnit[]>([]);
const unitsSt = ref<"" | "loading" | "error">("");
const open = ref(false);
const cur = ref(0);
const unit = ref<DocUnitText | null>(null);
const unitSt = ref<"" | "loading" | "error">("");
async function loadUnits() {
  if (!d.value || !hasSource.value) return;
  unitsSt.value = "loading";
  try { units.value = await api.docUnits(d.value); unitsSt.value = ""; } catch { unitsSt.value = "error"; }
}
watch(() => d.value?.id, loadUnits, { immediate: true });
const firstLine = computed(() => (units.value[0]?.preview ?? "").trim().split(/(?<=[.!?。])\s|\n/)[0] ?? "");
async function loadUnit() {
  const u = units.value[cur.value];
  if (!d.value || !u) return;
  unitSt.value = "loading"; unit.value = null;
  try {
    const got = await api.docUnitText(d.value, u.unitId);
    if (units.value[cur.value]?.unitId === u.unitId) { unit.value = got; unitSt.value = ""; }
  } catch { unitSt.value = "error"; }
}
watch([open, cur], () => { if (open.value) loadUnit(); });
const unitLabel = (u: DocUnit) => [u.page ? `p.${u.page}` : "", u.title].filter(Boolean).join(" · ") || u.unitId;
const rceptNo = computed(() => d.value && FILING_SYNC_MODE === "server" ? docRceptNo(d.value) : null);
const stmtLoading = ref(false);
const stmtErr = ref("");
const STMT_ROLES = ["D320000", "D310000", "D210000", "D520000"] as const;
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
      } catch { /* 다음 재무제표 코드 시도 */ }
    }
    stmtErr.value = "이 공시의 재무제표 표가 없습니다.";
  } finally {
    stmtLoading.value = false;
  }
}
</script>

<template>
  <CardChrome v-if="card" :id="card.id" @flag="(id) => data.onFlag?.(id)" />
  <section v-if="d" class="card doc" :data-kind="d.kind" :class="{ focus: cv.focus === card.id }">
    <SideHandles />
    <header class="drag-handle"><span class="kind" :data-kind="d.kind">{{ KIND_LABEL[d.kind] }}</span>
      <div class="t"><b :title="d.title">{{ docTitle(d) }}</b><small>{{ d.company }} / {{ d.publisher }} / {{ d.date }}</small></div>
      <button class="nodrag" @click="cv.remove(card.id)" aria-label="카드 닫기">✕</button></header>
    <div v-if="d.img" class="nimg"><img :src="d.img" alt="" loading="lazy" referrerpolicy="no-referrer" draggable="false" @error="($event.target as HTMLElement).remove()"><span>{{ d.publisher.slice(0, 1) }}</span></div>
    <template v-if="hasSource">
      <p v-if="!open" class="sum line" :class="{ empty: !firstLine }">{{ firstLine || "…" }}</p>
      <div v-else class="srcx nodrag nowheel">
        <div class="srcnav">
          <button type="button" :disabled="cur === 0" aria-label="이전 단위" @click="cur--">‹</button>
          <select :value="cur" aria-label="원문 단위 선택" @change="cur = Number(($event.target as HTMLSelectElement).value)">
            <option v-for="(u, i) in units" :key="u.unitId" :value="i">{{ unitLabel(u) }}</option></select>
          <button type="button" :disabled="cur >= units.length - 1" aria-label="다음 단위" @click="cur++">›</button>
        </div>
        <p v-if="unitSt === 'loading' && !unit" class="srcst">원문을 불러오는 중…</p>
        <p v-else-if="unitSt === 'error'" class="srcst">원문을 불러오지 못했습니다. <button type="button" @click="loadUnit">다시 시도</button></p>
        <pre v-else-if="unit" class="srctext">{{ unit.text || "원문이 비어 있습니다." }}</pre>
      </div>
    </template>
    <p v-else-if="summary" class="sum">{{ summary }}</p>
    <table v-if="d.figures.length" class="g"><tbody>
      <tr v-for="(f, i) in d.figures" :key="i"><td>{{ f.label }}<small>{{ f.period }}</small></td>
        <td>{{ f.value.toLocaleString("ko-KR") }} {{ f.unit }}</td><td class="fid">f{{ i }}</td></tr>
    </tbody></table>
    <p v-if="stmtErr" class="stmt-err">{{ stmtErr }}</p>
    <footer><span class="tags"><span v-for="t in d.tags" :key="t" class="tag">{{ api.analysis.tag_names[t] ?? t }}</span></span>
      <span class="factions">
        <button v-if="hasSource && units.length" type="button" class="nodrag stmt-btn" :aria-expanded="open" @click="open = !open">{{ open ? "원문 접기" : "원문 펼치기" }}</button>
        <button v-else-if="hasSource && unitsSt === 'error'" type="button" class="nodrag stmt-btn" @click="loadUnits">원문 다시 불러오기</button>
        <button v-if="rceptNo" type="button" class="nodrag stmt-btn" :disabled="stmtLoading" @click="openStatements">{{ stmtLoading ? "여는 중…" : "재무제표 보기" }}</button>
        <a v-if="d.url" class="nodrag" :href="d.url" target="_blank" rel="noopener">출처 열기</a>
        <span v-else-if="d.kind === 'internal' || d.uploaded">사내 보관</span>
      </span></footer>
    <CardMemo :id="card.id" :text="card.memo" />
  </section>
  <!-- 문서를 찾을 수 없을 때(예: 지난 데이터의 자료)도 카드를 숨기지 않고 상태를 보여 줌 -->
  <section v-else-if="card" class="card doc missing" :class="{ focus: cv.focus === card.id }">
    <SideHandles />
    <header class="drag-handle"><span class="kind">자료 없음</span>
      <div class="t"><b>자료를 찾을 수 없습니다</b><small>{{ card.docId }}</small></div>
      <button class="nodrag" @click="cv.remove(card.id)" aria-label="카드 닫기">✕</button></header>
  </section>
</template>
