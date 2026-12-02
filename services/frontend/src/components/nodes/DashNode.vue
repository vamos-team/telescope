<script setup lang="ts">
// 대시보드 카드: 자료 검색 대시보드 패널을 캔버스로 가져온 것. 시각화처럼 흰 블러 카드
import { computed, nextTick, ref } from "vue";
import { useVueFlow } from "@vue-flow/core";
import { useCanvas, type DashCard } from "../../stores/canvas";
import { finVersion } from "../../local/dart";
import { panelEvidenceSources, panelOf } from "../../local/dashboard";
import DashPanel from "../DashPanel.vue";
import CardMemo from "./CardMemo.vue";
import CardChrome from "./CardChrome.vue";
import SideHandles from "./SideHandles.vue";

defineOptions({ inheritAttrs: false });  // 장식(CardChrome) + 카드 두 뿌리라 Vue Flow 속성은 넘기지 않음
const props = defineProps<{ data: { cardId: string; onFlag?: (id: string) => void } }>();
const cv = useCanvas();
const flow = useVueFlow("canvas");
const card = computed(() => cv.cards.find((c) => c.id === props.data.cardId) as DashCard);
const p = computed(() => panelOf(card.value?.panel ?? ""));
const evidence = computed(() => { void finVersion.value; return p.value ? panelEvidenceSources(p.value.id) : { tables: [], noTableCount: 0 }; });
const expanding = ref(false);
async function expand() {
  if (!card.value || expanding.value) return;
  const dashId = card.value.id;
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
  <CardChrome v-if="card" :id="card.id" @flag="(id) => data.onFlag?.(id)" />
  <section v-if="card" class="card chart dash" :class="{ focus: cv.focus === card.id }">
    <SideHandles />
    <header class="drag-handle"><span class="co">대시보드</span>
      <div class="t"><b>{{ p ? p.title : "패널 없음" }}</b><small>{{ p ? [p.sub, p.src ?? "DART XBRL"].filter(Boolean).join(" · ") : card.panel }}</small></div>
      <button v-if="cv.canEdit && p && evidence.tables.length" type="button" class="nodrag txt" :disabled="expanding"
        :title="`원본 공시 표 ${evidence.tables.length}장을 캔버스에 펼쳐 연결합니다`" @click.stop="expand">
        {{ expanding ? "펼치는 중…" : `근거 펼치기 (${evidence.tables.length})` }}
      </button>
      <button class="nodrag" @click="cv.remove(card.id)" aria-label="카드 닫기">✕</button></header>
    <DashPanel v-if="p" :panel="card.panel" compact />
    <p v-else class="empty" role="alert">패널을 찾을 수 없습니다. 자료가 바뀌었을 수 있습니다.</p>
    <CardMemo :id="card.id" :text="card.memo" />
  </section>
</template>
