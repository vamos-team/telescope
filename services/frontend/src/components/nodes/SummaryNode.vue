<script setup lang="ts">
// AI 정리 카드(#628): 정리 에이전트(#627)가 쓴 주장 목록 · 정리 본문 · 근거 카드 링크. 머리는 다른 카드와 같고, 노란 글로우 테두리와 카드 밖 오른쪽 위 스텔라 그림(AiMark)으로 AI가 쓴 카드임을 알린다.
// 근거는 칩으로 달지 않는다: 근거가 달린 글에 마우스를 올리면 옅은 보라로 칠하고 누르면 근거 카드로 이동한다(SummaryParts).
// 제목은 말줄임 없이 다 보인다. 본문은 IR · 공시 문서 보고서와 같은 타이포그래피(.docrep-doc)로 그린다.
// 글은 사용자가 고치지 않는다. 근거가 바뀌면 카드 맨 아래 다시 생성 아이콘이 켜진다.
import { computed, watch } from "vue";
import { useCanvas, type SummaryCard } from "../../stores/canvas";
import { ensureSummary, summaryRuns } from "../../sync/summary";
import { bodyBlocks, chartsByClaim, claimSegment, evidenceChanges, evidenceLinkChanges, summarySources, titleSize, type SummaryCite } from "../summaryCard";
import SummaryChart from "./SummaryChart.vue";
import SummaryParts from "./SummaryParts.vue";
import SkeletonBlock from "../SkeletonBlock.vue";
import CardChrome from "./CardChrome.vue";
import SideHandles from "./SideHandles.vue";

defineOptions({ inheritAttrs: false });  // 장식(CardChrome) + 카드 두 뿌리라 Vue Flow 속성은 넘기지 않음
const props = defineProps<{ data: { cardId: string; onFlag?: (id: string) => void; onFocus?: (id: string, cite?: string) => void; onSummary?: (id: string) => void } }>();
const cv = useCanvas();
const card = computed(() => cv.cards.find((c) => c.id === props.data.cardId) as SummaryCard | undefined);
const state = computed(() => (card.value ? summaryRuns[String(card.value.summaryRunId)] : undefined));
const run = computed(() => (typeof state.value === "object" ? state.value : null));
watch(() => card.value?.summaryRunId, (id) => { if (id != null) ensureSummary(id); }, { immediate: true });

const sources = computed(() => (card.value ? summarySources(card.value.id, cv.cards, cv.links) : []));
const changed = computed(() => (run.value ? evidenceChanges(run.value, cv.cards, sources.value) : 0));
const linkChanged = computed(() => (run.value ? evidenceLinkChanges(run.value, cv.cards, cv.links, sources.value) : 0));
const staleText = computed(() => [changed.value ? `카드 ${changed.value}장` : "", linkChanged.value ? `연결 ${linkChanged.value}개` : ""].filter(Boolean).join(" · "));
// 다시 생성은 카드 맨 아래 아이콘 하나로 한다: 근거가 바뀌었을 때만 켜진다(보라색을 쓰지 않는 중립 회색)
const regenTip = computed(() => (staleText.value ? `근거가 바뀌었어요 · 다시 생성 (${staleText.value})` : "근거가 바뀌면 다시 생성할 수 있어요"));
function regenerate() { if (staleText.value && card.value) props.data.onSummary?.(card.value.id); }
const claims = computed(() => (run.value?.claims ?? []).map((c) => [claimSegment(c, run.value!.cites)]));
// 차트는 이어진 주장 아래에, 이어진 주장이 없으면 주장 목록 뒤('주장'과 '정리' 사이)에 둔다
const charts = computed(() => chartsByClaim(run.value?.charts, claims.value.length));
const body = computed(() => bodyBlocks(run.value?.body ?? "", run.value?.cites ?? []));
const title = computed(() => card.value?.text || "AI 정리");
const alive = (c: SummaryCite) => !!c.cardId && cv.cards.some((k) => k.id === c.cardId);
</script>

<template>
  <CardChrome v-if="card" :id="card.id" :card="card" @flag="(id) => data.onFlag?.(id)" />
  <!-- 노란 글로우: 카드 뒤에 깔린 층의 투명도만 천천히 바꾼다(카드를 고르거나 근거 이동으로 강조한 동안에는 끈다) -->
  <span v-if="card" class="sm-glow" :class="{ off: cv.focus === card.id }" aria-hidden="true" />
  <section v-if="card" class="card summary" aria-label="AI 정리 카드" :class="{ focus: cv.focus === card.id }">
    <SideHandles />
    <header class="drag-handle">
      <div class="t"><b :class="titleSize(title)">{{ title }}</b></div>
      <button v-if="!cv.readOnly" class="nodrag" aria-label="카드 닫기" @click="cv.remove(card.id)">✕</button></header>
    <div class="sm-body nodrag nowheel">
      <!-- 구역 머리 · 번호 목록 · 문단은 문서 보고서와 같은 클래스(.docrep-doc.card-view)를 쓴다 -->
      <article v-if="run" class="docrep-doc card-view">
        <template v-if="claims.length">
          <h3>주장</h3>
          <ol class="docrep-list ordered">
            <li v-for="(segs, i) in claims" :key="i"><span class="docrep-list-mk">{{ i + 1 }}.</span>
              <span class="docrep-list-tx"><SummaryParts :segs="segs" :alive="alive" @focus="(c) => data.onFocus?.(c.cardId!, c.cite)" />
                <SummaryChart v-for="c in charts.under.get(i) ?? []" :key="c.key" :spec="c.spec" /></span></li>
          </ol>
        </template>
        <SummaryChart v-for="c in charts.rest" :key="c.key" :spec="c.spec" />
        <template v-if="body.length">
          <h3>정리</h3>
          <template v-for="(b, i) in body" :key="i">
            <h4 v-if="b.type === 'heading'"><SummaryParts :segs="b.segs" :alive="alive" @focus="(c) => data.onFocus?.(c.cardId!, c.cite)" /></h4>
            <component :is="b.ordered ? 'ol' : 'ul'" v-else-if="b.type === 'list'" class="docrep-list" :class="{ ordered: b.ordered }">
              <li v-for="(it, j) in b.items" :key="j"><span class="docrep-list-mk">{{ it.marker }}</span>
                <span class="docrep-list-tx"><SummaryParts :segs="it.segs" :alive="alive" @focus="(c) => data.onFocus?.(c.cardId!, c.cite)" /></span></li>
            </component>
            <p v-else class="docrep-p"><SummaryParts :segs="b.segs" :alive="alive" @focus="(c) => data.onFocus?.(c.cardId!, c.cite)" /></p>
          </template>
        </template>
        <template v-if="run.gaps.length">
          <h3>확인되지 않는 부분</h3>
          <ul class="docrep-list sm-gaps">
            <li v-for="(g, i) in run.gaps" :key="i"><span class="docrep-list-mk">•</span><span class="docrep-list-tx"><SummaryParts :segs="[claimSegment({ text: g, cites: [] }, [])]" :alive="alive" /></span></li>
          </ul>
        </template>
        <p v-if="!claims.length && !body.length" class="cempty">정리된 내용이 없습니다.</p>
      </article>
      <p v-else-if="state === 'error'" class="cempty">정리 결과를 불러오지 못했습니다.<button type="button" @click="ensureSummary(card.summaryRunId, true)">다시 시도</button></p>
      <div v-else class="sm-skel" role="status" aria-label="정리 결과를 불러오는 중"><SkeletonBlock :lines="3" /><SkeletonBlock :lines="4" /></div>
    </div>
    <footer>
      <span>근거 {{ sources.length }}장<template v-if="run?.asOfDate"> · 기준 {{ run.asOfDate }}</template></span>
      <!-- 누를 수 없을 때도 Tab으로 닿아 이유(툴팁 · 이름)를 알 수 있게 disabled 대신 aria-disabled를 쓴다 -->
      <button v-if="!cv.readOnly" type="button" class="sm-regen nodrag" :class="{ on: !!staleText }" :aria-disabled="staleText ? undefined : 'true'"
        :title="regenTip" :aria-label="regenTip" @click="regenerate"><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M15.5 8.2A5.8 5.8 0 0 0 5 6.6M4.5 11.8A5.8 5.8 0 0 0 15 13.4" /><path d="M5 3.6v3h3M15 16.4v-3h-3" /></svg></button>
    </footer>
  </section>
</template>
