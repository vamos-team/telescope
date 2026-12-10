<script setup lang="ts">
// 애널리스트 Agent 카드(#658): 애널리스트 Agent(#659, 요약 Agent와 별개)가 고른 카드로 추정한 결과. 본문 칸은 AnalystViewBody(둘러보기 연간 인사이트와 같음).
// 틀 · 노란 글로우 · 스텔라 그림 · 근거 구간 · 다시 생성 아이콘은 AI 요약 카드와 같다. 글은 사용자가 고치지 않는다.
// 둘러보기에서 옮긴 연간 결과(annual)는 캔버스 실행이 아니라 근거 바뀜 · 다시 생성을 쓰지 않고, 근거는 같은 패널의 대시보드 카드로 이동한다.
import { endFresh, endFreshOnSelect, freshCards } from "../freshAi";
import { computed, watch } from "vue";
import { useCanvas, type AnalystViewCard } from "../../stores/canvas";
import { analystViewRuns, ensureAnalystView } from "../../sync/analystView";
import { analystInputs, resolveCite } from "../analystView";
import { evidenceChanges, evidenceLinkChanges, summarySources, titleSize, type SummaryCite } from "../summaryCard";
import AnalystViewBody from "../AnalystViewBody.vue";
import SkeletonBlock from "../SkeletonBlock.vue";
import CardChrome from "./CardChrome.vue";
import SideHandles from "./SideHandles.vue";
import { cardSize as vCardSize } from "../cardSize";

defineOptions({ inheritAttrs: false });  // 장식(CardChrome) + 카드 두 뿌리라 Vue Flow 속성은 넘기지 않음
const props = defineProps<{ data: { cardId: string; onFlag?: (id: string) => void; onFocus?: (id: string, cite?: string) => void; onRegenerate?: (id: string) => void } }>();
const cv = useCanvas();
const card = computed(() => cv.cards.find((c) => c.id === props.data.cardId) as AnalystViewCard | undefined);
endFreshOnSelect(cv, () => card.value?.id);
const state = computed(() => (card.value ? analystViewRuns[String(card.value.analystViewRunId)] : undefined));
// 연간 결과의 근거(패널)는 캔버스의 같은 패널 대시보드 카드로 이어 준다
const run = computed(() => (typeof state.value === "object" ? { ...state.value, cites: state.value.cites.map((c) => resolveCite(c, cv.cards)) } : null));
watch(() => card.value?.analystViewRunId, (id) => { if (id != null) ensureAnalystView(id); }, { immediate: true });

const sources = computed(() => (card.value ? summarySources(card.value.id, cv.cards, cv.links) : []));
// 근거 바뀜은 근거 선 카드가 아니라 실행 입력(인용되지 않은 고른 카드 포함)으로 본다. 선은 인용한 카드에만 긋기 때문이다
const inputs = computed(() => analystInputs(sources.value, cv.cards, run.value));
const changed = computed(() => (run.value && !run.value.annual ? evidenceChanges(run.value, cv.cards, inputs.value) : 0));
const linkChanged = computed(() => (run.value && !run.value.annual ? evidenceLinkChanges(run.value, cv.cards, cv.links, inputs.value) : 0));
const staleText = computed(() => [changed.value ? `카드 ${changed.value}장` : "", linkChanged.value ? `연결 ${linkChanged.value}개` : ""].filter(Boolean).join(" · "));
const regenTip = computed(() => (staleText.value ? `근거가 바뀌었어요 · 다시 생성 (${staleText.value})` : run.value?.annual ? "둘러보기 연간 인사이트에서 옮긴 결과라 다시 생성하지 않아요" : "근거가 바뀌면 다시 생성할 수 있어요"));
function regenerate() { if (staleText.value && card.value) props.data.onRegenerate?.(card.value.id); }
const title = computed(() => card.value?.text || "애널리스트 Agent");
const alive = (c: SummaryCite) => !!c.cardId && cv.cards.some((k) => k.id === c.cardId);
</script>

<template>
  <CardChrome v-if="card" :id="card.id" :card="card" @flag="(id) => data.onFlag?.(id)" />
  <Transition name="ai-fresh"><span v-if="card && freshCards[card.id]" class="sm-glow" aria-hidden="true" /></Transition>
  <section v-card-size="{ kind: 'analyst_view' }" v-if="card" class="card analyst" data-k="analyst" @pointerdown.capture="endFresh(card.id)" aria-label="애널리스트 Agent 카드" :class="{ focus: cv.focus === card.id }">
    <SideHandles />
    <header class="drag-handle"><span class="kind" data-kind="analyst">애널리스트</span>
      <div class="t"><b :class="titleSize(title)">{{ title }}</b></div>
      <button v-if="!cv.readOnly" class="nodrag" aria-label="카드 닫기" @click="cv.remove(card.id)">✕</button></header>
    <div class="sm-body nodrag nowheel">
      <AnalystViewBody v-if="run" :run="run" :alive="alive" @focus="(c) => data.onFocus?.(c.cardId!, c.cite)" />
      <p v-else-if="state === 'error'" class="cempty">애널리스트 Agent 결과를 불러오지 못했습니다.<button type="button" @click="ensureAnalystView(card.analystViewRunId, true)">다시 시도</button></p>
      <div v-else class="sm-skel" role="status" aria-label="애널리스트 Agent 결과를 불러오는 중"><SkeletonBlock :lines="3" /><SkeletonBlock :lines="4" /></div>
    </div>
    <footer>
      <span>근거 {{ sources.length }}장<template v-if="run?.asOfDate"> · 기준 {{ run.asOfDate }}</template><template v-if="run?.company"> · {{ run.company }}</template></span>
      <button v-if="!cv.readOnly" type="button" class="sm-regen nodrag" :class="{ on: !!staleText }" :aria-disabled="staleText ? undefined : 'true'"
        :title="regenTip" :aria-label="regenTip" @click="regenerate"><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M15.5 8.2A5.8 5.8 0 0 0 5 6.6M4.5 11.8A5.8 5.8 0 0 0 15 13.4" /><path d="M5 3.6v3h3M15 16.4v-3h-3" /></svg></button>
    </footer>
  </section>
</template>
