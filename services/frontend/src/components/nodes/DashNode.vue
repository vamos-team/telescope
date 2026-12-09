<script setup lang="ts">
// 대시보드 카드: 자료 검색 대시보드 패널을 캔버스로 가져온 것. 시각화처럼 흰 블러 카드
// 선택 시 왼쪽 위에 메모 버튼(.addmemo)과 대칭으로 근거 펼치기/접기 버튼(.expandev)이 뜬다.
import { computed, nextTick, ref } from "vue";
import { useVueFlow } from "@vue-flow/core";
import { api, type SourceTable } from "../../api";
import { pickEvidenceTables, useCanvas, type DashCard, type TableCard } from "../../stores/canvas";
import { finVersion } from "../../local/dart";
import { panelEvidenceSources, panelOf } from "../../local/dashboard";
import { quarterIndex } from "../../local/period";
import DashPanel from "../DashPanel.vue";
import CardMemo from "./CardMemo.vue";
import CardChrome from "./CardChrome.vue";
import SideHandles from "./SideHandles.vue";
import KindChip from "./KindChip.vue";
import CardCompany from "./CardCompany.vue";
import { cardChip } from "../cardKind";
import { cardSize as vCardSize } from "../cardSize";

defineOptions({ inheritAttrs: false });  // 장식(CardChrome · 근거 토글) + 카드 뿌리라 Vue Flow 속성은 넘기지 않음
const props = defineProps<{ data: { cardId: string; onFlag?: (id: string) => void } }>();
const cv = useCanvas();
const flow = useVueFlow("canvas");
const card = computed(() => cv.cards.find((c) => c.id === props.data.cardId) as DashCard);
const chip = cardChip("dash");
const p = computed(() => { void finVersion.value; return panelOf(card.value?.panel ?? ""); });
const evidence = computed(() => { void finVersion.value; return p.value ? panelEvidenceSources(p.value.id) : { tables: [], noTableCount: 0 }; });
const evTableIds = computed(() => new Set(evidence.value.tables.map((t) => t.tableId)));
const linkedEvCount = computed(() => {
  if (!card.value || !evTableIds.value.size) return 0;
  const ids = new Set<string>();
  for (const l of cv.links) {
    if (l.memo) continue;
    const otherId = l.target === card.value.id ? l.source : l.source === card.value.id ? l.target : null;
    if (otherId && cv.cards.some((c): c is TableCard => c.id === otherId && c.kind === "table" && evTableIds.value.has(c.tableId))) {
      ids.add(otherId);
    }
  }
  return ids.size;
});
const isExpanded = computed(() => linkedEvCount.value > 0);
const plannedEvCount = computed<number | null>(() => {
  if (!evidence.value.tables.length) return 0;
  const loaded: { src: typeof evidence.value.tables[number]; t: SourceTable }[] = [];
  for (const src of evidence.value.tables) {
    if (api.tableStatus(src.tableId) !== "ready") return null;
    try { loaded.push({ src, t: api.tableInfo(src.tableId) }); } catch { return null; }
  }
  return pickEvidenceTables(loaded, quarterIndex(cv.pageQuarter)).length;
});
const expandTip = computed(() => expanding.value
  ? "근거 표 불러오는 중…"
  : isExpanded.value
    ? `근거 접기 (${linkedEvCount.value})`
    : plannedEvCount.value != null ? `근거 펼치기 (${plannedEvCount.value})` : "근거 펼치기");
const showExpand = computed(() => !!card.value && !!p.value && cv.canEdit && evidence.value.tables.length > 0
  && cv.active === card.value.id && cv.selected.length <= 1);
const expanding = ref(false);

async function toggleExpand() {
  if (!card.value || expanding.value) return;
  const dashId = card.value.id;
  if (isExpanded.value) {
    cv.collapseDashEvidence(dashId);
    return;
  }
  expanding.value = true;
  try {
    const res = await cv.expandDashEvidence(dashId);
    if (res.cardIds.length) {
      await nextTick();
      setTimeout(() => flow.fitView({ nodes: [dashId, ...res.cardIds], padding: 0.2, duration: 300, maxZoom: 1 }), 80);
    }
  } finally {
    expanding.value = false;
  }
}
</script>

<template>
  <CardChrome v-if="card" :id="card.id" :card="card" @flag="(id) => data.onFlag?.(id)" />
  <button v-if="showExpand" type="button" class="expandev nodrag" :class="{ open: isExpanded }" :disabled="expanding"
    :data-tip="expandTip"
    :aria-label="isExpanded ? '근거 표 접기' : '근거 표 펼치기'" @click.stop="toggleExpand">
    <svg v-if="isExpanded" viewBox="0 0 20 20" aria-hidden="true"><path d="M5 10h10M11 6l4 4-4 4" /></svg>
    <svg v-else viewBox="0 0 20 20" aria-hidden="true"><rect x="3.5" y="4" width="13" height="12" rx="1.8" /><path d="M3.5 8h13M8 8v8" /></svg>
  </button>
  <section v-card-size="{ kind: 'dash' }" v-if="card" class="card chart dash drag-handle" :data-k="chip.family" :class="{ focus: cv.focus === card.id }">
    <SideHandles />
    <header class="drag-handle"><KindChip :chip="chip" /><CardCompany :card="card" />
      <div class="t"><b>{{ p ? p.title : "패널 없음" }}</b><small><span class="klbl">{{ chip.label }}</span> · {{ p ? [p.sub, p.src ?? "DART XBRL"].filter(Boolean).join(" · ") : card.panel }}</small></div>
      <button class="nodrag" @click="cv.remove(card.id)" aria-label="카드 닫기">✕</button></header>
    <div class="card-body">
      <DashPanel v-if="p" :panel="card.panel" compact />
      <p v-else class="empty" role="alert">패널을 찾을 수 없습니다. 자료가 바뀌었을 수 있습니다.</p>
    </div>
    <CardMemo :id="card.id" :text="card.memo" />
  </section>
</template>
