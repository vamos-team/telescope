<script setup lang="ts">
// IR·공시 보고서 마크다운·구조화 본문 렌더러(#524) — 에이전트 보고서(.aview .doc) 디자인 통일
import { computed } from "vue";
import { displayQuarter } from "../local/period";
import { extraUnitTables, isNumericCell, parseInline, parseReportBlocks, VISION_LINES_SHOWN } from "./docReport";
import ReportTableBlock from "./ReportTableBlock.vue";

const props = defineProps<{
  text: string;
  tableIds?: string[];
  sectionTitle?: string;
  compact?: boolean;
  highlighted?: boolean;
}>();

const blocks = computed(() => {
  const all = parseReportBlocks(props.text);
  const st = props.sectionTitle?.trim();
  if (st && all.length && (all[0].type === "heading" || all[0].type === "paragraph") && all[0].text.trim() === st) {
    return all.slice(1);
  }
  return all;
});
const extraTables = computed(() => extraUnitTables(props.tableIds, blocks.value));
const inlineTokens = (text: string) => parseInline(displayQuarter(text));
</script>

<template>
  <div class="docrep-sec-body" :class="{ compact, hl: highlighted }">
    <template v-for="(b, bi) in blocks" :key="bi">
      <component
        :is="b.type === 'heading' ? (b.level === 1 ? 'h2' : b.level === 2 ? 'h3' : 'h4') : 'div'"
        v-if="b.type === 'heading'"
        class="docrep-h"
        :data-lv="b.level"
      >
        <template v-for="(tk, ti) in inlineTokens(b.text)" :key="ti">
          <strong v-if="tk.type === 'bold'">{{ tk.text }}</strong>
          <em v-else-if="tk.type === 'italic'">{{ tk.text }}</em>
          <code v-else-if="tk.type === 'code'" class="docrep-code">{{ tk.text }}</code>
          <template v-else>{{ tk.text }}</template>
        </template>
      </component>

      <p v-else-if="b.type === 'paragraph'" class="docrep-p">
        <template v-for="(tk, ti) in inlineTokens(b.text)" :key="ti">
          <strong v-if="tk.type === 'bold'">{{ tk.text }}</strong>
          <em v-else-if="tk.type === 'italic'">{{ tk.text }}</em>
          <code v-else-if="tk.type === 'code'" class="docrep-code">{{ tk.text }}</code>
          <template v-else>{{ tk.text }}</template>
        </template>
      </p>

      <component :is="b.ordered ? 'ol' : 'ul'" v-else-if="b.type === 'list'" class="docrep-list" :class="{ ordered: b.ordered }">
        <li v-for="(it, li) in b.items" :key="li">
          <span class="docrep-list-mk">{{ it.marker }}</span>
          <span class="docrep-list-tx">
            <template v-for="(tk, ti) in inlineTokens(it.text)" :key="ti">
              <strong v-if="tk.type === 'bold'">{{ tk.text }}</strong>
              <em v-else-if="tk.type === 'italic'">{{ tk.text }}</em>
              <code v-else-if="tk.type === 'code'" class="docrep-code">{{ tk.text }}</code>
              <template v-else>{{ tk.text }}</template>
            </template>
          </span>
        </li>
      </component>

      <div v-else-if="b.type === 'mdtable'" class="docrep-tbl">
        <table>
          <thead>
            <tr>
              <th v-for="(h, hi) in b.headers" :key="hi" :class="{ n: hi > 0 && isNumericCell(h) }">
                <template v-for="(tk, ti) in inlineTokens(h)" :key="ti">
                  <strong v-if="tk.type === 'bold'">{{ tk.text }}</strong>
                  <em v-else-if="tk.type === 'italic'">{{ tk.text }}</em>
                  <code v-else-if="tk.type === 'code'" class="docrep-code">{{ tk.text }}</code>
                  <template v-else>{{ tk.text }}</template>
                </template>
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(row, ri) in b.rows" :key="ri">
              <td v-for="(cell, ci) in row" :key="ci" :class="{ n: ci > 0 && isNumericCell(cell) }">
                <template v-for="(tk, ti) in inlineTokens(cell)" :key="ti">
                  <strong v-if="tk.type === 'bold'">{{ tk.text }}</strong>
                  <em v-else-if="tk.type === 'italic'">{{ tk.text }}</em>
                  <code v-else-if="tk.type === 'code'" class="docrep-code">{{ tk.text }}</code>
                  <template v-else>{{ tk.text }}</template>
                </template>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <ReportTableBlock
        v-else-if="b.type === 'table'"
        :table-id="b.tableId"
        :title="b.title"
        :xbrl="b.xbrl"
        :vlm="b.vlm"
        :compact="compact"
      />

      <div v-else-if="b.type === 'vision'" class="docrep-vision">
        <div class="docrep-vision-head">
          <div v-if="b.title" class="docrep-vision-titles">
            <span class="docrep-vision-title">{{ displayQuarter(b.title) }}</span>
            <span v-if="b.subtitle" class="docrep-vision-sub">{{ displayQuarter(b.subtitle) }}</span>
          </div>
          <span class="docrep-vision-badge">확인 필요</span>
        </div>
        <p v-if="b.lead" class="docrep-vision-lead">{{ displayQuarter(b.lead) }}</p>
        <div v-if="b.chips.length" class="docrep-vision-chips">
          <span v-for="(c, ci) in b.chips" :key="ci">{{ displayQuarter(c) }}</span>
        </div>
        <template v-if="b.lines.length">
          <p class="docrep-vision-lines">{{ b.lines.slice(0, VISION_LINES_SHOWN).map(displayQuarter).join("\n") }}</p>
          <details v-if="b.lines.length > VISION_LINES_SHOWN" class="docrep-vision-more">
            <summary>나머지 {{ b.lines.length - VISION_LINES_SHOWN }}줄 펼치기</summary>
            <p class="docrep-vision-lines">{{ b.lines.slice(VISION_LINES_SHOWN).map(displayQuarter).join("\n") }}</p>
          </details>
        </template>
        <div class="docrep-vision-foot">이미지에서 추출한 내용입니다.</div>
      </div>

      <div v-else-if="b.type === 'callout'" class="docrep-note" :data-kind="b.kind">
        <div class="docrep-note-lab">{{ b.label }}</div>
        <p>
          <template v-for="(tk, ti) in inlineTokens(b.text)" :key="ti">
            <strong v-if="tk.type === 'bold'">{{ tk.text }}</strong>
            <em v-else-if="tk.type === 'italic'">{{ tk.text }}</em>
            <code v-else-if="tk.type === 'code'" class="docrep-code">{{ tk.text }}</code>
            <template v-else>{{ tk.text }}</template>
          </template>
        </p>
      </div>

      <p v-else-if="b.type === 'footnote'" class="cap foot">
        <template v-for="(tk, ti) in inlineTokens(b.text)" :key="ti">
          <strong v-if="tk.type === 'bold'">{{ tk.text }}</strong>
          <em v-else-if="tk.type === 'italic'">{{ tk.text }}</em>
          <code v-else-if="tk.type === 'code'" class="docrep-code">{{ tk.text }}</code>
          <template v-else>{{ tk.text }}</template>
        </template>
      </p>

      <hr v-else-if="b.type === 'hr'" class="docrep-hr" />
    </template>

    <ReportTableBlock
      v-for="tbl in extraTables"
      :key="tbl.tableId"
      :table-id="tbl.tableId"
      :xbrl="tbl.xbrl"
      :compact="compact"
    />
  </div>
</template>
