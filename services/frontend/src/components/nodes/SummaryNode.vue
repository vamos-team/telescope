<script setup lang="ts">
// AI 정리 카드(#628): 정리 에이전트(#627)가 쓴 주장 목록 · 정리 본문 · 근거 카드 링크. 보라색 머리로 AI가 쓴 카드임을 알린다.
// 머리 안에는 스텔라 그림을 두지 않는다. 스텔라 그림(AiMark, #569)은 "stella가 올린 카드"라는 뜻으로 카드 밖에 따로 붙는다.
// 글은 사용자가 고치지 않는다. 근거가 바뀌면 "근거 바뀜"을 보이고 다시 생성하게 한다.
import { computed, watch } from "vue";
import { useCanvas, type SummaryCard } from "../../stores/canvas";
import { ensureSummary, summaryRuns } from "../../sync/summary";
import { claimParts, evidenceChanges, evidenceLinkChanges, paragraphs, splitCites, summarySources, type SummaryCite } from "../summaryCard";
import SkeletonBlock from "../SkeletonBlock.vue";
import CardChrome from "./CardChrome.vue";
import SideHandles from "./SideHandles.vue";

defineOptions({ inheritAttrs: false });  // 장식(CardChrome) + 카드 두 뿌리라 Vue Flow 속성은 넘기지 않음
const props = defineProps<{ data: { cardId: string; onFlag?: (id: string) => void; onFocus?: (id: string) => void; onSummary?: (id: string) => void } }>();
const cv = useCanvas();
const card = computed(() => cv.cards.find((c) => c.id === props.data.cardId) as SummaryCard | undefined);
const state = computed(() => (card.value ? summaryRuns[String(card.value.summaryRunId)] : undefined));
const run = computed(() => (typeof state.value === "object" ? state.value : null));
watch(() => card.value?.summaryRunId, (id) => { if (id != null) ensureSummary(id); }, { immediate: true });

const sources = computed(() => (card.value ? summarySources(card.value.id, cv.cards, cv.links) : []));
const changed = computed(() => (run.value ? evidenceChanges(run.value, cv.cards, sources.value) : 0));
const linkChanged = computed(() => (run.value ? evidenceLinkChanges(run.value, cv.cards, cv.links, sources.value) : 0));
const staleText = computed(() => [changed.value ? `카드 ${changed.value}장` : "", linkChanged.value ? `연결 ${linkChanged.value}개` : ""].filter(Boolean).join(" · "));
const claims = computed(() => (run.value?.claims ?? []).map((c) => claimParts(c, run.value!.cites)));
const body = computed(() => paragraphs(run.value?.body ?? "").map((p) => splitCites(p, run.value!.cites)));
const alive = (c: SummaryCite) => !!c.cardId && cv.cards.some((k) => k.id === c.cardId);
const citeTip = (c: SummaryCite) => (alive(c) ? [c.label, c.publishedDate].filter(Boolean).join(" · ") || "근거 카드로 이동" : "지워진 근거 카드");
</script>

<template>
  <CardChrome v-if="card" :id="card.id" :card="card" @flag="(id) => data.onFlag?.(id)" />
  <section v-if="card" class="card summary" :class="{ focus: cv.focus === card.id }">
    <SideHandles />
    <header class="drag-handle"><span class="co">AI 정리</span>
      <div class="t"><b :title="card.text">{{ card.text || "AI 정리" }}</b></div>
      <button v-if="!cv.readOnly" class="nodrag" aria-label="카드 닫기" @click="cv.remove(card.id)">✕</button></header>
    <div class="sm-body nodrag nowheel">
      <div v-if="staleText" class="sm-stale" role="status">
        <span>근거 바뀜 · {{ staleText }}{{ linkChanged ? "가" : "이" }} 바뀌었습니다</span>
        <button v-if="!cv.readOnly" type="button" @click="data.onSummary?.(card.id)">다시 생성</button>
      </div>
      <template v-if="run">
        <template v-if="claims.length">
          <h4>주장</h4>
          <ol>
            <li v-for="(parts, i) in claims" :key="i"><template v-for="(p, j) in parts" :key="j"><template v-if="'text' in p">{{ p.text }}</template><button
              v-else type="button" class="sm-cite" :disabled="!alive(p.cite)" :title="citeTip(p.cite)" :aria-label="`${p.cite.source || '근거'} 근거: ${citeTip(p.cite)}`" @click="data.onFocus?.(p.cite.cardId!)">{{ p.cite.source || "근거" }}</button></template></li>
          </ol>
        </template>
        <template v-if="body.length">
          <h4>정리</h4>
          <p v-for="(parts, i) in body" :key="i"><template v-for="(p, j) in parts" :key="j"><template v-if="'text' in p">{{ p.text }}</template><button
            v-else type="button" class="sm-cite" :disabled="!alive(p.cite)" :title="citeTip(p.cite)" :aria-label="`${p.cite.source || '근거'} 근거: ${citeTip(p.cite)}`" @click="data.onFocus?.(p.cite.cardId!)">{{ p.cite.source || "근거" }}</button></template></p>
        </template>
        <template v-if="run.gaps.length">
          <h4>확인되지 않는 부분</h4>
          <ul class="sm-gaps"><li v-for="(g, i) in run.gaps" :key="i">{{ g }}</li></ul>
        </template>
        <p v-if="!claims.length && !body.length" class="cempty">정리된 내용이 없습니다.</p>
      </template>
      <p v-else-if="state === 'error'" class="cempty">정리 결과를 불러오지 못했습니다.<button type="button" @click="ensureSummary(card.summaryRunId, true)">다시 시도</button></p>
      <div v-else class="sm-skel" role="status" aria-label="정리 결과를 불러오는 중"><SkeletonBlock :lines="3" /><SkeletonBlock :lines="4" /></div>
    </div>
    <footer>
      <span>근거 {{ sources.length }}장<template v-if="run?.asOfDate"> · 기준 {{ run.asOfDate }}</template></span>
      <button v-if="!cv.readOnly" type="button" class="act-btn nodrag" @click="data.onSummary?.(card.id)">다시 생성</button>
    </footer>
  </section>
</template>
