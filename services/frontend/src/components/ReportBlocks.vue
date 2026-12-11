<script setup lang="ts">
// 보고서 장 안의 블록(#832, ai-contract 2.21). 숫자 · 원문은 agent가 채운 값(filled) 그대로 그린다.
// 글 속 [[id]]는 "근거 n" 고리로 바꾸고, 없는 블록을 가리키면 글자 그대로 둔다.
import { computed } from "vue";
import type { ChartSpec } from "../local/chartSpec";
import SummaryChart from "./nodes/SummaryChart.vue";
import type { CalcFilled, ChartFilled, QuoteFilled, ReportBlock, TableFilled } from "./report";
import { OP_LABEL, calcText, cardName, cellText, groupBlocks, quoteParts, quoteSource, segments } from "./reportView";

// cardTitle: 캔버스 카드 이름(스토어 cardTitle). 인용 출처의 문서 제목이 내부 id일 때 쓴다
const props = defineProps<{ blocks: ReportBlock[]; evidence: Map<string, number>; cardTitle?: (cardId: string) => string; sources?: Map<string, string> }>();
const emit = defineEmits<{ ref: [blockId: string]; card: [cardId: string] }>();

const table = (b: ReportBlock) => b.filled as unknown as TableFilled;
const quote = (b: ReportBlock) => b.filled as unknown as QuoteFilled;
const calc = (b: ReportBlock) => b.filled as unknown as CalcFilled;
const chartSpec = (b: ReportBlock) => (b.filled as unknown as ChartFilled).spec as unknown as ChartSpec;
/** 칠할 칸: 블록의 cols 차례로 머리 칸 위치를 찾는다 */
const lit = (b: ReportBlock, r: number, i: number) => (b.highlight ?? []).some((h) => h.r === r && b.cols?.[i] === h.c);
const shown = computed(() => props.blocks.filter((b) => b.type === "text" || b.type === "note" || b.filled));
const groups = computed(() => groupBlocks(shown.value));
/** 묶음 머리의 근거 번호: 하나면 "3", 여럿이면 "2–4" */
const evidenceSpan = (bs: ReportBlock[]) => {
  const ns = bs.map((b) => b.evidenceNo).filter((n): n is number => typeof n === "number");
  return ns.length > 1 ? `${ns[0]}–${ns[ns.length - 1]}` : `${ns[0] ?? ""}`;
};
const inputCount = (bs: ReportBlock[]) => bs.reduce((n, b) => n + calc(b).inputs.length, 0);
const sourceOf = (id: string) => props.sources?.get(id) ?? "";
const groupSource = (bs: ReportBlock[]) => [...new Set(bs.map((b) => sourceOf(b.id)).filter(Boolean))].join(" · ");
</script>

<template>
  <template v-for="(g, gi) in groups" :key="g.kind === 'one' ? g.block.id : `calc-${gi}`">
    <figure v-if="g.kind === 'calc'" class="rblock rcalcs" data-type="calc" :data-block="g.blocks[0].id">
      <figcaption>
        <span v-if="sources" class="rno">{{ groupSource(g.blocks) }}</span>
        <span v-else class="rno">근거 {{ evidenceSpan(g.blocks) }}</span>
        <span class="rcap">계산</span>
      </figcaption>
      <div class="tbl">
        <table>
          <thead><tr><th>항목</th><th class="n">값</th></tr></thead>
          <tbody>
            <tr v-for="c in g.blocks" :key="c.id" :data-block="c.id">
              <td>{{ c.caption || OP_LABEL[c.op ?? ""] || c.op }}</td>
              <td class="n">{{ calcText(calc(c).value, calc(c).display) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <details class="rinputs" :open="!!sources">
        <summary>계산에 쓴 값 {{ inputCount(g.blocks) }}개</summary>
        <ul>
          <template v-for="c in g.blocks" :key="c.id">
            <li v-for="(x, i) in calc(c).inputs" :key="`${c.id}-${i}`">{{ [x.period, x.label].filter(Boolean).join(" ") }} {{ calcText(x.value, x.display) }}</li>
          </template>
        </ul>
      </details>
    </figure>

    <template v-else>
      <p v-if="g.block.type === 'text'" class="rtext">
        <template v-for="(sg, i) in segments(g.block.text ?? '', evidence)" :key="i">
          <span v-if="sg.t === 'ref' && sources" class="rref">{{ sourceOf(sg.blockId) || sg.label }}</span>
          <button v-else-if="sg.t === 'ref'" type="button" class="rref" @click="emit('ref', sg.blockId)">{{ sg.label }}</button>
          <template v-else>{{ sg.text }}</template>
        </template>
      </p>

      <p v-else-if="g.block.type === 'note'" class="rnote" role="note"><b>확인하지 못한 것</b>{{ g.block.text }}</p>

      <figure v-else class="rblock" :data-block="g.block.id" :data-type="g.block.type">
        <figcaption>
          <span class="rno">{{ sources ? sourceOf(g.block.id) : `근거 ${g.block.evidenceNo}` }}</span>
          <span class="rcap">{{ g.block.caption }}</span>
          <button v-if="g.block.cardId && !sources" type="button" class="rcard" @click="emit('card', g.block.cardId)">카드 보기</button>
        </figcaption>

        <div v-if="g.block.type === 'table'" class="tbl">
          <table>
            <thead><tr><th>항목</th><th v-for="(h, i) in table(g.block).header" :key="i" class="n">{{ h }}</th></tr></thead>
            <tbody>
              <tr v-for="row in table(g.block).rows" :key="row.r">
                <td>{{ row.label }}</td>
                <td v-for="(v, i) in row.values" :key="i" class="n" :class="{ lit: lit(g.block, row.r, i) }">{{ cellText(v, table(g.block).unit) }}</td>
              </tr>
            </tbody>
          </table>
          <small class="rsrc">단위 {{ table(g.block).unit }}<template v-if="table(g.block).rceptDate"> · 접수 {{ table(g.block).rceptDate }}</template></small>
        </div>

        <blockquote v-else-if="g.block.type === 'quote'" class="rquote">
          <p>…{{ quoteParts(quote(g.block)).before }}<mark v-if="quoteParts(quote(g.block)).match" class="rmatch">{{ quoteParts(quote(g.block)).match }}</mark>{{ quoteParts(quote(g.block)).after }}…</p>
          <small class="rsrc">{{ quoteSource(quote(g.block), cardName({ cardId: g.block.cardId ?? "", kind: "doc", label: "" }, cardTitle)) }}</small>
        </blockquote>

        <SummaryChart v-else-if="g.block.type === 'chart'" :spec="chartSpec(g.block)" />
      </figure>
    </template>
  </template>
</template>
