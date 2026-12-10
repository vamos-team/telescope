<script setup lang="ts">
// 보고서 본문 인라인 표(#524): 에이전트 보고서(.aview .tbl)와 동일한 미니멀 테이블 디자인
import { computed, ref, watch } from "vue";
import { api, isTableMissingError, shown, type SourceTable } from "../api";
import type { ServerDocumentTable } from "../sync/http";
import { useCanvas } from "../stores/canvas";
import { isNumericCell } from "./docReport";
import { formatTableCell } from "./tableUnit";

const props = defineProps<{
  tableId: string;
  title?: string;
  xbrl: boolean;
  vlm?: boolean;
  compact?: boolean;
}>();

const cv = useCanvas();
const status = ref<"loading" | "ready" | "missing" | "error">("loading");
const docTbl = ref<ServerDocumentTable | null>(null);
const xbrlTbl = ref<SourceTable | null>(null);
const expanded = ref(false);

let reqSeq = 0;

async function load() {
  const seq = ++reqSeq;
  status.value = "loading";
  docTbl.value = null;
  xbrlTbl.value = null;
  expanded.value = false;
  try {
    if (props.xbrl) {
      const got = await api.table(props.tableId);
      if (seq !== reqSeq) return;
      xbrlTbl.value = got;
    } else {
      const got = await api.documentTable(props.tableId);
      if (seq !== reqSeq) return;
      docTbl.value = got;
    }
    status.value = "ready";
  } catch (err) {
    if (seq !== reqSeq) return;
    status.value = props.xbrl && isTableMissingError(err) ? "missing" : "error";
  }
}

watch(() => [props.tableId, props.xbrl] as const, () => { void load(); }, { immediate: true });

const displayTitle = computed(() => {
  const fromApi = props.xbrl ? xbrlTbl.value?.title : docTbl.value?.title;
  const t = (props.title && props.title !== props.tableId ? props.title : "") || fromApi || "";
  return t.trim();
});

const displayUnit = computed(() => (props.xbrl ? xbrlTbl.value?.unit : docTbl.value?.unit) || "");
const isVlm = computed(() => !!props.vlm || docTbl.value?.origin === "vlm");

const grid = computed<{ headers: string[]; rows: string[][] }>(() => {
  if (props.xbrl && xbrlTbl.value) {
    const t = xbrlTbl.value;
    const headers = ["항목", ...t.cols];
    const rows = t.rows.map((r, ri) => [
      `${"  ".repeat(Math.max(0, r.depth - 1))}${r.label}`,
      ...t.cols.map((_, ci) => formatTableCell(t, ri, ci, shown(r, r.values[ci]), "raw")),
    ]);
    return { headers, rows };
  }
  if (!props.xbrl && docTbl.value?.rows?.length) {
    const all = docTbl.value.rows;
    const width = Math.max(...all.map((r) => r.length), 0);
    const pad = (r: string[]) => (r.length < width ? [...r, ...Array(width - r.length).fill("")] : r);
    const normalized = all.map((r) => pad(r.map((c) => String(c ?? "").trim())));
    if (normalized.length === 1) return { headers: [], rows: normalized };
    return { headers: normalized[0], rows: normalized.slice(1) };
  }
  return { headers: [], rows: [] };
});

const rowLimit = computed(() => (props.compact ? 6 : 24));
const visibleRows = computed(() =>
  expanded.value || grid.value.rows.length <= rowLimit.value
    ? grid.value.rows
    : grid.value.rows.slice(0, rowLimit.value),
);
const hiddenCount = computed(() => Math.max(0, grid.value.rows.length - visibleRows.value.length));
</script>

<template>
  <div class="docrep-tbl-wrap">
    <div class="docrep-tbl-bar">
      <span class="docrep-tbl-l">
        <b v-if="displayTitle">{{ displayTitle }}</b>
        <span v-if="displayUnit" class="cap">단위: {{ displayUnit }}</span>
        <span v-if="isVlm" class="tag">이미지에서 추출</span>
      </span>
      <span class="docrep-tbl-r">
        <button v-if="xbrl" type="button" class="docrep-link" @click="cv.openSource(tableId)">원본 표 열기</button>
      </span>
    </div>

    <p v-if="status === 'loading'" class="cap">표를 불러오는 중…</p>
    <p v-else-if="status === 'missing'" class="cap">
      공시 표를 찾을 수 없습니다. 자료가 바뀌었으면 페이지를 새로고침해 주세요.
    </p>
    <p v-else-if="status === 'error'" class="cap">
      표를 불러오지 못했습니다.
      <button type="button" class="docrep-link" @click="load">다시 시도</button>
    </p>
    <template v-else-if="grid.headers.length || grid.rows.length">
      <div class="docrep-tbl">
        <table>
          <thead v-if="grid.headers.length">
            <tr>
              <th v-for="(h, hi) in grid.headers" :key="hi" :class="{ n: hi > 0 && isNumericCell(h) }">{{ h }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(row, ri) in visibleRows" :key="ri">
              <td v-for="(cell, ci) in row" :key="ci" :class="{ n: ci > 0 && isNumericCell(cell) }">{{ cell }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <button
        v-if="hiddenCount > 0 || (expanded && grid.rows.length > rowLimit)"
        type="button"
        class="docrep-link docrep-more"
        @click="expanded = !expanded"
      >
        {{ expanded ? "표 접기" : `+ ${hiddenCount}행 더 보기` }}
      </button>
    </template>
  </div>
</template>
