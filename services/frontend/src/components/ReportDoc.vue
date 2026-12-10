<script setup lang="ts">
import { computed, ref } from "vue";
import { DIRECTION_LABEL, OPINION_LABEL, priceText } from "./analystView";
import ReportBlocks from "./ReportBlocks.vue";
import type { ReportDoc, ReportOpinion } from "./report";
import { sourceNames } from "./reportPdf";
import { cardName, docOrder, evidenceMap, kindLabel, opinionBars, opinionMessage, referenceList, DIRECTION_ORDER, OPINION_ORDER } from "./reportView";
import { displayQuarter } from "../local/period";

const props = defineProps<{ doc: ReportDoc; createdAt: string; cardTitle?: (cardId: string) => string; pdf?: boolean }>();
const emit = defineEmits<{ card: [cardId: string] }>();

const evidence = computed(() => evidenceMap(props.doc));
const sources = computed(() => (props.pdf ? sourceNames(props.doc, props.cardTitle) : undefined));
const parts = computed(() => docOrder(props.doc));
const article = ref<HTMLElement | null>(null);
defineExpose({ article });

const day = (iso: string | undefined) => (iso ? iso.slice(0, 10) : "");
const opinionGroups = (o: ReportOpinion) => [
  ...(o.opinion ? [{ title: "투자의견", pick: OPINION_LABEL[o.opinion.label], bars: opinionBars(o.opinion, OPINION_ORDER) }] : []),
  ...(o.targetDirection ? [{ title: "목표가 방향", pick: DIRECTION_LABEL[o.targetDirection.label], bars: opinionBars(o.targetDirection, DIRECTION_ORDER) }] : []),
];

function goTo(blockId: string) {
  article.value?.querySelector(`[data-block="${CSS.escape(blockId)}"]`)?.scrollIntoView({ behavior: "smooth", block: "center" });
}
</script>

<template>
  <article ref="article" class="doc rdoc" :class="{ pdf }">
    <div class="dtop">
      <h1>{{ doc.title }}</h1>
      <div class="meta"><span class="when">작성 일자 {{ day(createdAt) }} · 기준 분기 {{ displayQuarter(doc.quarter) }}</span></div>
    </div>

    <template v-for="p in parts" :key="p.key">
      <section v-if="p.key === 'lead'" class="rlead">
        <h2>{{ p.title }}</h2>
        <ReportBlocks :blocks="[{ id: '_lead', type: 'text', text: doc.lead }]" :evidence="evidence" :sources="sources" @ref="goTo" />
      </section>

      <template v-else-if="p.key === 'sections'">
        <section v-for="(s, si) in doc.sections" :key="si" class="rsec">
          <h2>{{ si + 1 }}. {{ s.heading }}</h2>
          <ReportBlocks :blocks="s.blocks" :evidence="evidence" :card-title="cardTitle" :sources="sources" @ref="goTo" @card="emit('card', $event)" />
        </section>
      </template>

      <section v-else-if="p.key === 'opinions'" class="ropin" aria-label="참고 의견">
        <p v-if="doc.opinionsSkippedReason" class="none">{{ doc.opinionsSkippedReason }}</p>
        <div v-for="o in doc.opinions" :key="o.company" class="ropin-box" :data-st="o.status">
          <div class="ropin-head"><span class="ropin-tag">참고</span><b>모델 기반 애널리스트 의견</b></div>
          <p class="ropin-sub">{{ o.company }} · 기준 시점 {{ doc.asOfDate }}<template v-if="o.model"> · 예측모델 {{ o.model }}</template></p>
          <p v-if="opinionMessage(o)" class="none">{{ opinionMessage(o) }}</p>
          <template v-else>
            <div v-for="g in opinionGroups(o)" :key="g.title" class="ropin-grp">
              <p class="ropin-pick">{{ g.title }} <b>{{ g.pick }}</b></p>
              <ul class="ropin-bars">
                <li v-for="r in g.bars" :key="r.key" :class="{ picked: r.picked }">
                  <span class="ropin-lb">{{ r.label }}</span>
                  <span class="ropin-bar"><i :style="{ width: `${r.pct}%` }" /></span>
                  <span class="ropin-pct">{{ r.pct }}%</span>
                </li>
              </ul>
            </div>
            <dl class="ropin-facts">
              <div v-if="o.currentPrice"><dt>현재 주가</dt><dd>{{ priceText(o.currentPrice) }}</dd></div>
              <div v-if="o.agenda.length"><dt>쟁점</dt><dd>{{ o.agenda.join(" · ") }}</dd></div>
              <div v-if="o.evidenceTypes.length"><dt>주로 본 근거</dt><dd>{{ o.evidenceTypes.join(" · ") }}</dd></div>
              <div v-if="o.missingInputs.length"><dt>입력에 없던 것</dt><dd>{{ o.missingInputs.join(" · ") }}</dd></div>
            </dl>
          </template>
          <p class="ropin-note">모델 추정이며 투자 권유가 아닙니다. 본문의 결론 근거로 쓰지 않고, 목표주가 금액은 싣지 않습니다.</p>
        </div>
      </section>

      <section v-else-if="p.key === 'aiCards'" class="rai">
        <h2>{{ p.title }}</h2>
        <div v-for="c in doc.aiCards" :key="c.cardId" class="rbox" :data-kind="c.kind">
          <b>{{ c.kind === "summary" ? "AI 요약" : "참고 의견" }}</b>
          <p>{{ c.text }}</p>
          <button v-if="!pdf" type="button" class="rcard" @click="emit('card', c.cardId)">카드 보기</button>
        </div>
      </section>

      <section v-else-if="p.key === 'notes'" class="rnotes">
        <h2>{{ p.title }}</h2>
        <ul><li v-for="(n, i) in doc.notes" :key="i">{{ n }}</li></ul>
      </section>

      <section v-else-if="p.key === 'refs'" class="rrefs">
        <h2>{{ p.title }}</h2>
        <p class="cap">이 보고서가 바탕으로 삼은 캔버스 카드입니다. 본문에 쓴 카드에는 표시가 붙습니다.</p>
        <ul class="rref-list">
          <li v-for="c in referenceList(doc)" :key="c.cardId">
            <span class="rref-kind">{{ kindLabel(c.kind) }}</span>
            <div class="rref-main">
              <span v-if="pdf" class="rlink">{{ cardName(c, cardTitle) }}</span>
                <button v-else type="button" class="rlink" @click="emit('card', c.cardId)">{{ cardName(c, cardTitle) }}</button>
              <span v-if="c.inReport" class="rref-in">보고서에 실림</span>
              <ul v-if="c.lines.length" class="rref-lines"><li v-for="(ln, i) in c.lines" :key="i">{{ ln }}</li></ul>
            </div>
          </li>
        </ul>
      </section>

      <details v-else-if="p.key === 'warnings' && !pdf" class="rlog">
        <summary>{{ p.title }} {{ doc.warnings.length }}개</summary>
        <ul><li v-for="(w, i) in doc.warnings" :key="i">{{ w }}</li></ul>
      </details>
    </template>
  </article>
</template>
