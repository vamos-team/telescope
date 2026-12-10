<script setup lang="ts">
// AI 요약 카드(#628): 요약 에이전트(#627 · #660)가 쓴 요약 본문 · 차트 · 근거 카드 링크(주장 목록은 #660에서 없어짐). 머리는 다른 카드와 같고, 노란 글로우 테두리와 카드 밖 오른쪽 위 스텔라 그림(AiMark)으로 AI가 쓴 카드임을 알린다.
// 본문 근거는 칩으로 달지 않는다: 근거가 달린 글에 마우스를 올리면 옅은 보라로 칠하고 누르면 근거 카드로 이동한다(SummaryParts).
// 본문 · 차트 아래 AI 해석 구역(#713)만 문장마다 근거 칩을 단다.
// 제목은 말줄임 없이 다 보인다. 본문은 IR · 공시 문서 보고서와 같은 타이포그래피(.docrep-doc)로 그린다.
// 글은 사용자가 고치지 않는다. 근거가 바뀌면 카드 맨 아래 다시 생성 아이콘이 켜진다.
import { computed, reactive, watch } from "vue";
import { useCanvas, type SummaryCard } from "../../stores/canvas";
import { ensureSummary, summaryRuns } from "../../sync/summary";
import { bodyBlocks, citedSegments, evidenceChanges, evidenceLinkChanges, insightView, nextCite, summarySources, titleSize, type SummaryCite } from "../summaryCard";
import SummaryChart from "./SummaryChart.vue";
import SummaryParts from "./SummaryParts.vue";
import SkeletonBlock from "../SkeletonBlock.vue";
import CardChrome from "./CardChrome.vue";
import SideHandles from "./SideHandles.vue";
import { cardSize as vCardSize } from "../cardSize";

defineOptions({ inheritAttrs: false });  // 장식(CardChrome) + 카드 두 뿌리라 Vue Flow 속성은 넘기지 않음
const props = defineProps<{ data: { cardId: string; onFlag?: (id: string) => void; onFocus?: (id: string, cite?: string) => void; onRegenerate?: (id: string) => void } }>();
const cv = useCanvas();
const card = computed(() => cv.cards.find((c) => c.id === props.data.cardId) as SummaryCard | undefined);
const state = computed(() => (card.value ? summaryRuns[String(card.value.summaryRunId)] : undefined));
const run = computed(() => (typeof state.value === "object" ? state.value : null));
watch(() => card.value?.summaryRunId, (id) => { if (id != null) ensureSummary(id); }, { immediate: true });

const sources = computed(() => (card.value ? summarySources(card.value.id, cv.cards, cv.links) : []));
const changed = computed(() => (run.value ? evidenceChanges(run.value, cv.cards, sources.value) : 0));
const linkChanged = computed(() => (run.value ? evidenceLinkChanges(run.value, cv.cards, cv.links, sources.value) : 0));
const staleText = computed(() => [changed.value ? `카드 ${changed.value}장` : "", linkChanged.value ? `연결 ${linkChanged.value}개` : ""].filter(Boolean).join(" · "));
// 다시 생성은 카드 맨 아래 아이콘 하나로 한다: 근거가 바뀌었거나 예전 형식(주장 있음) 결과일 때만 켜진다(보라색을 쓰지 않는 중립 회색)
const canRegen = computed(() => !!staleText.value || !!run.value?.legacy);
const regenTip = computed(() => (staleText.value ? `근거가 바뀌었어요 · 다시 생성 (${staleText.value})` : run.value?.legacy ? "예전 형식의 요약이에요 · 다시 생성" : "근거가 바뀌면 다시 생성할 수 있어요"));
function regenerate() { if (canRegen.value && card.value) props.data.onRegenerate?.(card.value.id); }
const body = computed(() => bodyBlocks(run.value?.body ?? "", run.value?.cites ?? []));
const insights = computed(() => run.value?.insights?.map((x) => ({ key: x.key, ...insightView(x, run.value!.cites) })));
const lastCite = reactive<Record<string, number>>({});  // 칩마다 바로 전에 간 근거 순번
const chipName = (g: SummaryCite[]) => (g[0].label || g[0].source || "근거") + (g.length > 1 ? ` 외 ${g.length - 1}` : "");
function chipTip(g: SummaryCite[]) {
  if (!g.some(alive)) return g[0].cardId ? "근거 카드가 지워져 이동할 수 없습니다" : "캔버스 카드에 없는 근거라 이동할 수 없습니다";
  return g.length > 1 ? `근거 ${g.length}개 · 누르면 근거 카드로 이동, 다시 누르면 다음 근거` : `누르면 근거 ${[g[0].source, g[0].label].filter(Boolean).join(" · ") || "카드"}(으)로 이동`;
}
function goChip(key: string, g: SummaryCite[]) {
  const i = nextCite(g, alive, lastCite[key] ?? -1);
  if (i < 0) return;
  lastCite[key] = i;
  props.data.onFocus?.(g[i].cardId!, g[i].cite);
}
const title = computed(() => card.value?.text || "AI 요약");
const alive = (c: SummaryCite) => !!c.cardId && cv.cards.some((k) => k.id === c.cardId);
</script>

<template>
  <CardChrome v-if="card" :id="card.id" :card="card" @flag="(id) => data.onFlag?.(id)" />
  <!-- 노란 글로우: 카드 뒤에 깔린 층의 투명도만 천천히 바꾼다(카드를 고르거나 근거 이동으로 강조한 동안에는 끈다) -->
  <span v-if="card" class="sm-glow" :class="{ off: cv.focus === card.id }" aria-hidden="true" />
  <section v-card-size="{ kind: 'summary' }" v-if="card" class="card summary" data-k="summary" aria-label="AI 요약 카드" :class="{ focus: cv.focus === card.id }">
    <SideHandles />
    <header class="drag-handle"><span class="kind" data-kind="summary">AI 요약</span>
      <div class="t"><b :class="titleSize(title)">{{ title }}</b></div>
      <button v-if="!cv.readOnly" class="nodrag" aria-label="카드 닫기" @click="cv.remove(card.id)">✕</button></header>
    <div class="sm-body nodrag nowheel">
      <!-- 구역 머리 · 번호 목록 · 문단은 문서 보고서와 같은 클래스(.docrep-doc.card-view)를 쓴다 -->
      <article v-if="run" class="docrep-doc card-view">
        <p v-if="run.legacy" class="sm-legacy">예전 형식의 요약이에요. 다시 생성하면 새 형식으로 만들어요.</p>
        <template v-if="body.length">
          <template v-for="(b, i) in body" :key="i">
            <h4 v-if="b.type === 'heading'"><SummaryParts :segs="b.segs" :alive="alive" @focus="(c) => data.onFocus?.(c.cardId!, c.cite)" /></h4>
            <component :is="b.ordered ? 'ol' : 'ul'" v-else-if="b.type === 'list'" class="docrep-list" :class="{ ordered: b.ordered }">
              <li v-for="(it, j) in b.items" :key="j"><span class="docrep-list-mk">{{ it.marker }}</span>
                <span class="docrep-list-tx"><SummaryParts :segs="it.segs" :alive="alive" @focus="(c) => data.onFocus?.(c.cardId!, c.cite)" /></span></li>
            </component>
            <p v-else class="docrep-p"><SummaryParts :segs="b.segs" :alive="alive" @focus="(c) => data.onFocus?.(c.cardId!, c.cite)" /></p>
          </template>
        </template>
        <!-- 차트는 본문 뒤에 순서대로(#660에서 주장 연결이 없어짐) -->
        <SummaryChart v-for="c in run.charts ?? []" :key="c.key" :spec="c.spec" />
        <!-- AI 해석(#713): 사실만 쓰는 본문과 선 · 제목 · 안내 한 줄로 갈라, AI의 해석임을 알린다 -->
        <section v-if="insights" class="sm-insights" aria-label="AI 해석">
          <h3>AI 해석</h3>
          <template v-if="insights.length">
            <p class="sm-insights-note">근거를 이어 본 AI의 해석이에요. 확인된 사실이 아닐 수 있어요.</p>
            <ul>
              <li v-for="x in insights" :key="x.key">
                <p class="docrep-p"><SummaryParts :segs="[{ parts: x.parts, cites: [] }]" :alive="alive" /></p>
                <div v-if="x.chips.length" class="sm-chips">
                  <button v-for="g in x.chips" :key="g[0].cite" type="button" class="sm-chip" :aria-disabled="g.some(alive) ? undefined : 'true'"
                    :title="chipTip(g)" :aria-label="`${chipName(g)} (${chipTip(g)})`" @click="goChip(x.key + g[0].cite, g)">{{ chipName(g) }}</button>
                </div>
              </li>
            </ul>
          </template>
          <p v-else class="sm-insights-note">이번 근거로는 덧붙일 해석이 없어요.</p>
        </section>
        <template v-if="run.gaps.length">
          <h3>확인되지 않는 부분</h3>
          <ul class="docrep-list sm-gaps">
            <li v-for="(g, i) in run.gaps" :key="i"><span class="docrep-list-mk">•</span><span class="docrep-list-tx"><SummaryParts :segs="citedSegments(g, [])" :alive="alive" /></span></li>
          </ul>
        </template>
        <p v-if="!body.length && !run.charts?.length" class="cempty">요약된 내용이 없습니다.</p>
      </article>
      <p v-else-if="state === 'error'" class="cempty">요약 결과를 불러오지 못했습니다.<button type="button" @click="ensureSummary(card.summaryRunId, true)">다시 시도</button></p>
      <div v-else class="sm-skel" role="status" aria-label="요약 결과를 불러오는 중"><SkeletonBlock :lines="3" /><SkeletonBlock :lines="4" /></div>
    </div>
    <footer>
      <span>근거 {{ sources.length }}장<template v-if="run?.asOfDate"> · 기준 {{ run.asOfDate }}</template></span>
      <!-- 누를 수 없을 때도 Tab으로 닿아 이유(툴팁 · 이름)를 알 수 있게 disabled 대신 aria-disabled를 쓴다 -->
      <button v-if="!cv.readOnly" type="button" class="sm-regen nodrag" :class="{ on: canRegen }" :aria-disabled="canRegen ? undefined : 'true'"
        :title="regenTip" :aria-label="regenTip" @click="regenerate"><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M15.5 8.2A5.8 5.8 0 0 0 5 6.6M4.5 11.8A5.8 5.8 0 0 0 15 13.4" /><path d="M5 3.6v3h3M15 16.4v-3h-3" /></svg></button>
    </footer>
  </section>
</template>
