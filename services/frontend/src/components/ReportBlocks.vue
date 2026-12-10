<script setup lang="ts">
// 보고서 장 안의 블록(#832, ai-contract 2.21). 숫자 · 원문은 agent가 채운 값(filled) 그대로 그린다.
// 글 속 [[id]]는 "근거 n" 고리로 바꾸고, 없는 블록을 가리키면 글자 그대로 둔다.
import { computed } from "vue";
import type { ChartSpec } from "../local/chartSpec";
import SummaryChart from "./nodes/SummaryChart.vue";
import type { CalcFilled, ChartFilled, QuoteFilled, ReportBlock, TableFilled } from "./report";
import { OP_LABEL, cardName, cellText, quoteSource, segments } from "./reportView";

// cardTitle: 캔버스 카드 이름(스토어 cardTitle). 인용 출처의 문서 제목이 내부 id일 때 쓴다
const props = defineProps<{ blocks: ReportBlock[]; evidence: Map<string, number>; cardTitle?: (cardId: string) => string }>();
const emit = defineEmits<{ ref: [blockId: string]; card: [cardId: string] }>();

const table = (b: ReportBlock) => b.filled as unknown as TableFilled;
const quote = (b: ReportBlock) => b.filled as unknown as QuoteFilled;
const calc = (b: ReportBlock) => b.filled as unknown as CalcFilled;
const chartSpec = (b: ReportBlock) => (b.filled as unknown as ChartFilled).spec as unknown as ChartSpec;
/** 칠할 칸: 블록의 cols 차례로 머리 칸 위치를 찾는다 */
const lit = (b: ReportBlock, r: number, i: number) => (b.highlight ?? []).some((h) => h.r === r && b.cols?.[i] === h.c);
const shown = computed(() => props.blocks.filter((b) => b.type === "text" || b.type === "note" || b.filled));
</script>

<template>
  <template v-for="b in shown" :key="b.id">
    <p v-if="b.type === 'text'" class="rtext">
      <template v-for="(sg, i) in segments(b.text ?? '', evidence)" :key="i">
        <button v-if="sg.t === 'ref'" type="button" class="rref" @click="emit('ref', sg.blockId)">{{ sg.label }}</button>
        <template v-else>{{ sg.text }}</template>
      </template>
    </p>

    <p v-else-if="b.type === 'note'" class="rnote" role="note"><b>확인하지 못한 것</b>{{ b.text }}</p>

    <figure v-else class="rblock" :data-block="b.id" :data-type="b.type">
      <figcaption>
        <span class="rno">근거 {{ b.evidenceNo }}</span>
        <span class="rcap">{{ b.caption }}</span>
        <button v-if="b.cardId" type="button" class="rcard" @click="emit('card', b.cardId)">카드 보기</button>
      </figcaption>

      <div v-if="b.type === 'table'" class="tbl">
        <table>
          <thead><tr><th>항목</th><th v-for="(h, i) in table(b).header" :key="i" class="n">{{ h }}</th></tr></thead>
          <tbody>
            <tr v-for="row in table(b).rows" :key="row.r">
              <td>{{ row.label }}</td>
              <td v-for="(v, i) in row.values" :key="i" class="n" :class="{ lit: lit(b, row.r, i) }">{{ cellText(v, table(b).unit) }}</td>
            </tr>
          </tbody>
        </table>
        <small class="rsrc">단위 {{ table(b).unit }}<template v-if="table(b).rceptDate"> · 접수 {{ table(b).rceptDate }}</template></small>
      </div>

      <blockquote v-else-if="b.type === 'quote'" class="rquote">
        <p>…{{ quote(b).before }}<mark class="rmatch">{{ quote(b).match }}</mark>{{ quote(b).after }}…</p>
        <small class="rsrc">{{ quoteSource(quote(b), cardName({ cardId: b.cardId ?? "", kind: "doc", label: "" }, cardTitle)) }}</small>
      </blockquote>

      <div v-else-if="b.type === 'calc'" class="rcalc">
        <strong>{{ calc(b).display }}</strong>
        <span class="rop">{{ OP_LABEL[b.op ?? ""] ?? b.op }}</span>
        <ul>
          <li v-for="(x, i) in calc(b).inputs" :key="i">{{ [x.period, x.label].filter(Boolean).join(" ") }} {{ x.display }}</li>
        </ul>
      </div>

      <SummaryChart v-else-if="b.type === 'chart'" :spec="chartSpec(b)" />
    </figure>
  </template>
</template>
