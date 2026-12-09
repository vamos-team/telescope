<script setup lang="ts">
// 애널리스트 Agent 결과의 본문 칸(#658): 캔버스의 애널리스트 Agent 카드와 둘러보기 연간 인사이트가 같은 칸을 쓴다.
// 디자인 기준 이미지(#658 코멘트)를 따른다:
// - 투자의견: 핵심 말을 색으로 칠한 머리 문장 + 3분류(매도 · 중립 · 매수) 세로 막대(막대 위 %, 오른쪽 축, 옅은 격자). 매도 · 중립은 회색, 매수는 연한 빨강(결과가 매수면 진한 빨강)
// - 목표주가 방향: 머리 문장 + 기준 시점까지의 주가 선(회색, 마지막 점) + 오른쪽 점선 부채꼴 3개와 이름표(상향 빨강 · 유지 초록 · 하향 파랑, 방향과 확률만)
//   부채꼴의 높이는 방향을 보이는 그림일 뿐 가격이 아니다. 목표가 금액 · 예상 상승률은 보이지 않는다(#656 결정 유지, 2026-12-09)
// 차트는 대시보드 차트와 같은 SVG 글자 · 격자 클래스(svg.dchart)를 쓰고 새 차트 라이브러리를 쓰지 않는다.
import { computed } from "vue";
import {
  ANALYST_VIEW_DISCLAIMER, ANALYST_VIEW_DISCLAIMER_ANNUAL, DIRECTION_FAN_ORDER, DIRECTION_LABEL, directionHeadline, fanLabel, missingText, OPINION_BAR_ORDER, OPINION_LABEL,
  opinionHeadline, percent, pricePoints, priceText, type AnalystViewRun, type Direction,
} from "./analystView";
import { bodyBlocks, type SummaryCite } from "./summaryCard";
import SummaryParts from "./nodes/SummaryParts.vue";

const props = defineProps<{ run: AnalystViewRun; alive: (c: SummaryCite) => boolean }>();
const emit = defineEmits<{ focus: [cite: SummaryCite] }>();

// 투자의견 막대: 그림 폭 340 · 높이 150, 막대 영역 x 8~286, y 22~116, 오른쪽에 0 · 50 · 100% 축
const BAR = { w: 340, h: 150, x0: 8, x1: 286, top: 22, base: 116 };
const opHead = computed(() => opinionHeadline(props.run.opinion, !!props.run.annual));
const bars = computed(() => {
  const gw = (BAR.x1 - BAR.x0) / OPINION_BAR_ORDER.length, bw = 34;
  return OPINION_BAR_ORDER.map((k, i) => {
    const pct = percent(props.run.opinion?.probs[k]), h = ((BAR.base - BAR.top) * pct) / 100, cx = BAR.x0 + gw * (i + 0.5);
    const picked = props.run.opinion?.label === k;
    const fill = k === "BUY" ? (picked ? "var(--av-up)" : "var(--av-up-soft)") : picked ? "var(--text-placeholder)" : "var(--av-muted)";
    return { k, label: OPINION_LABEL[k], pct, picked, x: cx - bw / 2, cx, y: BAR.base - h, h, w: bw, fill };
  });
});
const ticks = [0, 50, 100].map((v) => ({ v, y: BAR.base - ((BAR.base - BAR.top) * v) / 100 }));

// 목표주가 방향: 주가 선 영역 x 8~196, y 22~110. 부채꼴은 마지막 점에서 x 226까지, 이름표는 그 오른쪽
const FAN = { w: 340, h: 150, x0: 8, x1: 196, top: 22, bottom: 110, end: 226 };
const dirHead = computed(() => directionHeadline(props.run.targetDirection));
const history = computed(() => props.run.priceHistory ?? []);
const pts = computed(() => pricePoints(history.value, { x: FAN.x0, y: FAN.top + 10, w: FAN.x1 - FAN.x0, h: FAN.bottom - FAN.top - 20 }));
const line = computed(() => pts.value.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(""));
// 주가 흐름이 없으면 선 없이 가운데 점에서 부채꼴만 그린다
const last = computed<[number, number]>(() => pts.value[pts.value.length - 1] ?? [FAN.x1, (FAN.top + FAN.bottom) / 2]);
const DIR_STYLE: Record<Direction, { c: string; bg: string; dy: number }> = {
  UP: { c: "var(--av-up)", bg: "var(--av-up-weak)", dy: -34 },
  KEEP: { c: "var(--av-keep)", bg: "var(--av-keep-weak)", dy: -6 },
  DOWN: { c: "var(--av-down)", bg: "var(--av-down-weak)", dy: 26 },
};
const fans = computed(() => DIRECTION_FAN_ORDER.map((d) => {
  const s = DIR_STYLE[d], pct = percent(props.run.targetDirection?.probs[d]);
  const y = Math.min(FAN.h - 30, Math.max(12, last.value[1] + s.dy));
  return { d, y, ...s, text: fanLabel(d, pct), picked: props.run.targetDirection?.label === d };
}));
// x축 날짜: 처음 · 가운데 · 마지막(YY.MM)
const months = computed(() => {
  const h = history.value, n = h.length;
  if (!n) return [];
  return [...new Set([0, Math.floor((n - 1) / 2), n - 1])].map((i) => ({ x: pts.value[i][0], t: h[i].date.slice(2, 7).replace("-", ".") }));
});

const body = computed(() => bodyBlocks(props.run.body, props.run.cites));
const missing = computed(() => missingText(props.run.missingInputs));
</script>

<template>
  <article class="docrep-doc card-view av-doc">
    <section class="av-sec" aria-label="투자의견">
      <h4 class="av-h">투자의견</h4>
      <p class="av-lead"><span>{{ opHead.pre }}</span><b :data-tone="opHead.tone">{{ opHead.key }}</b><span>{{ opHead.post }}</span></p>
      <svg class="dchart av-chart" :viewBox="`0 0 ${BAR.w} ${BAR.h}`" role="img"
        :aria-label="`투자의견 확률: ${bars.map((b) => `${b.label} ${b.pct}%`).join(', ')}`">
        <line v-for="t in ticks" :key="t.v" class="gl" :x1="BAR.x0" :x2="BAR.x1" :y1="t.y" :y2="t.y" />
        <line class="axis" :x1="BAR.x0" :x2="BAR.x1" :y1="BAR.base" :y2="BAR.base" />
        <text v-for="t in ticks" :key="'t' + t.v" :x="BAR.w - 4" :y="t.y + 3" text-anchor="end">{{ t.v }}%</text>
        <g v-for="b in bars" :key="b.k">
          <rect :x="b.x" :y="b.y" :width="b.w" :height="Math.max(b.h, 1)" rx="2" :style="{ fill: b.fill }" />
          <text :x="b.cx" :y="b.y - 5" text-anchor="middle" :class="b.picked ? 'b' : 'm'">{{ b.pct }}%</text>
          <text :x="b.cx" :y="BAR.base + 16" text-anchor="middle" :class="{ b: b.picked }">{{ b.label }}</text>
        </g>
      </svg>
    </section>

    <section class="av-sec" aria-label="목표주가 방향">
      <h4 class="av-h">목표주가 방향</h4>
      <p class="av-lead"><span>{{ dirHead.pre }}</span><b :data-tone="dirHead.tone">{{ dirHead.key }}</b><span>{{ dirHead.post }}</span></p>
      <svg class="dchart av-chart" :viewBox="`0 0 ${FAN.w} ${FAN.h}`" role="img"
        :aria-label="`목표주가 방향 확률: ${fans.map((f) => f.text).join(', ')}`">
        <line class="gl" :x1="FAN.x0" :x2="FAN.w" :y1="FAN.top" :y2="FAN.top" />
        <line class="gl" :x1="FAN.x0" :x2="FAN.w" :y1="(FAN.top + FAN.bottom) / 2" :y2="(FAN.top + FAN.bottom) / 2" />
        <line class="gl" :x1="FAN.x0" :x2="FAN.w" :y1="FAN.bottom" :y2="FAN.bottom" />
        <path v-if="line" :d="line" class="av-price-line" />
        <g v-for="f in fans" :key="f.d">
          <line :x1="last[0]" :y1="last[1]" :x2="FAN.end" :y2="f.y" class="av-fan" :style="{ stroke: f.c }" />
          <circle :cx="FAN.end" :cy="f.y" r="3" class="av-fan-end" :style="{ stroke: f.c }" />
          <rect :x="FAN.end + 8" :y="f.y - 9" :width="FAN.w - FAN.end - 10" height="18" rx="4" :style="{ fill: f.bg }" />
          <text :x="FAN.end + 14" :y="f.y + 4" :class="{ b: f.picked }" :style="{ fill: f.c }">{{ f.text }}</text>
        </g>
        <circle :cx="last[0]" :cy="last[1]" r="3.5" class="av-last" />
        <text v-for="m in months" :key="m.t" :x="m.x" :y="FAN.h - 6" text-anchor="middle">{{ m.t }}</text>
        <text v-if="!line" :x="FAN.x0" :y="FAN.h - 6">주가 흐름 없음</text>
      </svg>
      <p class="av-note av-cap">부채꼴은 방향과 확률만 보이는 그림이며 목표주가 금액이 아닙니다.</p>
    </section>

    <div class="av-row">
      <p class="av-label">현재 주가</p>
      <span class="av-price" :class="{ none: !run.currentPrice }">{{ priceText(run.currentPrice) }}</span>
    </div>
    <div v-if="run.agenda.length" class="av-row">
      <p class="av-label">아젠다</p>
      <ul class="av-tags"><li v-for="k in run.agenda" :key="k">{{ k }}</li></ul>
    </div>
    <template v-for="(b, i) in body" :key="i">
      <h4 v-if="b.type === 'heading'"><SummaryParts :segs="b.segs" :alive="alive" @focus="(c) => emit('focus', c)" /></h4>
      <component :is="b.ordered ? 'ol' : 'ul'" v-else-if="b.type === 'list'" class="docrep-list" :class="{ ordered: b.ordered }">
        <li v-for="(it, j) in b.items" :key="j"><span class="docrep-list-mk">{{ it.marker }}</span>
          <span class="docrep-list-tx"><SummaryParts :segs="it.segs" :alive="alive" @focus="(c) => emit('focus', c)" /></span></li>
      </component>
      <p v-else class="docrep-p"><SummaryParts :segs="b.segs" :alive="alive" @focus="(c) => emit('focus', c)" /></p>
    </template>
    <p v-if="missing" class="av-note">{{ missing }}</p>
    <!-- 연간 결과는 카드를 고르지 않았으므로 "고른 자료 기준"을 빼고 표기한다 -->
    <p class="av-note">{{ run.annual ? ANALYST_VIEW_DISCLAIMER_ANNUAL : ANALYST_VIEW_DISCLAIMER }}</p>
  </article>
</template>
