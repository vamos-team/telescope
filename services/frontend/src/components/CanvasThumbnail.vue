<script setup lang="ts">
// 홈 화면 페이지 타일의 캔버스 축소 미리보기.
// 실제 캔버스 카드(공시 표 · 문서 · 메모 · 비교 · 시각화 · 대시보드)와 연결선을 비율에 맞춰 그대로 축소 렌더링한다.
import { computed, onMounted, onUnmounted, ref } from "vue";
import { api, docQuarter, docTitle, KIND_LABEL, periodLabel, shown, type Doc, type SourceTable } from "../api";
import { panelOf } from "../local/dashboard";
import { memberOf } from "../stores/canvas";
import DashPanel from "./DashPanel.vue";
import {
  buildCompareSummary,
  computeThumbnailLayout,
  type CanvasPreview,
  type PreviewCard,
  type PreviewCompareSummary,
} from "./canvasThumbnail";

const props = defineProps<{
  preview: CanvasPreview | null;
  count: number;
  loading?: boolean;
}>();

const host = ref<HTMLElement | null>(null);
const hostSize = ref({ w: 280, h: 175 });
let ro: ResizeObserver | null = null;

onMounted(() => {
  const el = host.value;
  if (!el) return;
  const update = () => {
    if (el.clientWidth > 0 && el.clientHeight > 0) {
      hostSize.value = { w: el.clientWidth, h: el.clientHeight };
    }
  };
  update();
  if (typeof ResizeObserver !== "undefined") {
    ro = new ResizeObserver(update);
    ro.observe(el);
  }
});

onUnmounted(() => {
  ro?.disconnect();
  ro = null;
});

const layout = computed(() => computeThumbnailLayout(props.preview));

const stageStyle = computed(() => {
  const l = layout.value;
  if (!l) return {};
  const scale = Math.min(hostSize.value.w / l.boxW, hostSize.value.h / l.boxH);
  return {
    width: `${l.boxW}px`,
    height: `${l.boxH}px`,
    transform: `translate(-50%, -50%) scale(${scale})`,
  };
});

function tableInfoOf(tableId?: string): SourceTable | null {
  if (!tableId) return null;
  try {
    return api.tableInfo(tableId);
  } catch {
    return null;
  }
}

function docOf(card: PreviewCard): Doc | null {
  return card.doc ?? (card.docId ? api.docs.get(card.docId) ?? null : null);
}

function tableCols(card: PreviewCard, t: SourceTable): number[] {
  const cols = card.cols?.length ? card.cols : t.cols.map((_, i) => i);
  return cols.filter((c) => c >= 0 && c < t.cols.length).slice(0, 4);
}

function tableRows(card: PreviewCard, t: SourceTable): number[] {
  const rows = card.rows?.length ? card.rows : t.rows.map((r) => r.r);
  return rows.filter((r) => t.rows[r]).slice(0, 8);
}

function tableCell(card: PreviewCard, t: SourceTable, r: number, c: number): number | null | undefined {
  const k = `${r},${c}`;
  const row = t.rows[r];
  return row && shown(row, card.edits && k in card.edits ? card.edits[k] : row.values[c]);
}

function fmtNum(v: number | null | undefined, frac = false): string {
  if (v == null) return "—";
  const x = Math.abs(v);
  const s = frac
    ? x.toLocaleString("ko-KR", { minimumFractionDigits: 1, maximumFractionDigits: 1 })
    : x.toLocaleString("ko-KR");
  return v < 0 ? `(${s})` : s;
}

const compareMap = computed(() => {
  const out = new Map<string, PreviewCompareSummary>();
  const all = props.preview?.cards ?? [];
  for (const c of all) {
    if (c.kind === "compare" || c.kind === "chart") {
      out.set(c.id, buildCompareSummary(c.sources, all, tableInfoOf));
    }
  }
  return out;
});
</script>

<template>
  <span ref="host" class="th" :class="{ has: !!layout, loading: !layout && count > 0 && loading }">
    <span v-if="layout" class="th-stage" :style="stageStyle" aria-hidden="true">
      <!-- 연결선 레이어 -->
      <svg
        class="th-edges"
        :width="layout.boxW"
        :height="layout.boxH"
        :viewBox="layout.viewBox"
      >
        <template v-for="e in layout.edges" :key="e.id">
          <path
            :d="e.path"
            :class="['th-edge', e.kind, { hasm: e.hasMemo }]"
            :stroke-width="(e.kind === 'link' && e.hasMemo ? 3 : 2) * layout.strokeScale"
            :stroke-dasharray="e.kind === 'link' && !e.hasMemo ? `${8 * layout.strokeScale} ${6 * layout.strokeScale}` : undefined"
          />
          <circle
            v-if="e.kind === 'link' && e.hasMemo"
            class="th-edge-dot"
            :cx="e.midX"
            :cy="e.midY"
            :r="10 * layout.strokeScale"
          />
        </template>
      </svg>

      <!-- 실제 캔버스 카드 레이어 -->
      <div
        v-for="item in layout.cards"
        :key="item.id"
        class="th-node"
        :style="{
          left: `${item.x - layout.boxX}px`,
          top: `${item.y - layout.boxY}px`,
          width: `${item.w}px`,
          maxHeight: `${item.h}px`,
        }"
      >
        <!-- 공시 표 카드 -->
        <template v-if="item.kind === 'table'">
          <section v-if="tableInfoOf(item.card.tableId)" class="card" data-src="dart">
            <header>
              <span class="co">공시 {{ tableInfoOf(item.card.tableId)!.company }}</span>
              <div class="t">
                <b>{{ tableInfoOf(item.card.tableId)!.title }}</b>
                <small>{{ tableInfoOf(item.card.tableId)!.basis }} / {{ periodLabel(tableInfoOf(item.card.tableId)!.period) || tableInfoOf(item.card.tableId)!.rcept_no }}</small>
              </div>
            </header>
            <div class="tw">
              <table class="g">
                <thead>
                  <tr>
                    <th>계정</th>
                    <th v-for="col in tableCols(item.card, tableInfoOf(item.card.tableId)!)" :key="col">
                      {{ tableInfoOf(item.card.tableId)!.cols[col] }}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="row in tableRows(item.card, tableInfoOf(item.card.tableId)!)" :key="row">
                    <td :style="{ paddingLeft: 8 + (tableInfoOf(item.card.tableId)!.rows[row]?.depth ?? 0) * 12 + 'px' }">
                      {{ tableInfoOf(item.card.tableId)!.rows[row]?.label }}
                    </td>
                    <td
                      v-for="col in tableCols(item.card, tableInfoOf(item.card.tableId)!)"
                      :key="col"
                      class="v"
                      :class="{ edited: !!(item.card.edits && `${row},${col}` in item.card.edits) }"
                    >
                      {{ fmtNum(tableCell(item.card, tableInfoOf(item.card.tableId)!, row, col)) }}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <footer>단위 {{ tableInfoOf(item.card.tableId)!.unit }} · {{ item.card.rows?.length ?? tableInfoOf(item.card.tableId)!.rows.length }}행</footer>
            <div v-if="item.card.memo" class="cmemo">
              <span class="mlab">메모</span>
              <p class="mtext">{{ item.card.memo }}</p>
            </div>
          </section>
          <section v-else class="card" data-src="dart">
            <header>
              <span class="co">공시</span>
              <div class="t"><b>재무 표</b><small>{{ item.card.tableId }}</small></div>
            </header>
          </section>
        </template>

        <!-- 문서 카드 (IR · AR · 뉴스 · 사내 자료) -->
        <template v-else-if="item.kind === 'doc'">
          <section v-if="docOf(item.card)" class="card doc" :data-kind="docOf(item.card)!.kind">
            <header>
              <span class="kind" :data-kind="docOf(item.card)!.kind">{{ KIND_LABEL[docOf(item.card)!.kind] }}</span>
              <div class="t">
                <b>{{ docTitle(docOf(item.card)!) }}</b>
                <small>{{ docOf(item.card)!.company }} / {{ docOf(item.card)!.publisher }} / {{ docOf(item.card)!.date }}</small>
              </div>
            </header>
            <p v-if="docOf(item.card)!.summary.trim() && docOf(item.card)!.summary !== docOf(item.card)!.title" class="sum">{{ docOf(item.card)!.summary }}</p>
            <p v-else-if="!docOf(item.card)!.figures.length" class="sum empty">{{ [docQuarter(docOf(item.card)!), KIND_LABEL[docOf(item.card)!.kind]].filter(Boolean).join(" · ") }}</p>
            <table v-if="docOf(item.card)!.figures.length" class="g">
              <tbody>
                <tr v-for="(f, fi) in docOf(item.card)!.figures.slice(0, 4)" :key="fi">
                  <td>{{ f.label }}<small>{{ f.period }}</small></td>
                  <td>{{ f.value.toLocaleString("ko-KR") }} {{ f.unit }}</td>
                </tr>
              </tbody>
            </table>
            <div v-if="item.card.memo" class="cmemo">
              <span class="mlab">메모</span>
              <p class="mtext">{{ item.card.memo }}</p>
            </div>
          </section>
          <section v-else class="card doc" data-kind="internal">
            <header>
              <span class="kind" data-kind="internal">자료</span>
              <div class="t"><b>문서 자료</b><small>{{ item.card.docId }}</small></div>
            </header>
          </section>
        </template>

        <!-- 메모 카드 -->
        <section v-else-if="item.kind === 'memo'" class="card memo" data-src="memo">
          <header>
            <div class="t">
              <b>{{ item.card.author || "메모" }}</b>
              <small v-if="item.card.author && memberOf(item.card.author)">
                {{ memberOf(item.card.author)!.dept }} · {{ memberOf(item.card.author)!.job }}
              </small>
            </div>
          </header>
          <div class="medit">
            <p class="mtext">{{ item.card.text || "메모 내용 없음" }}</p>
          </div>
        </section>

        <!-- AI 카드(AI 요약 · 애널리스트 의견) -->
        <section v-else-if="item.kind === 'summary' || item.kind === 'analyst_view'" class="card summary">
          <header><div class="t"><b>{{ item.card.text || (item.kind === "summary" ? "AI 요약" : "애널리스트 Agent") }}</b></div></header>
        </section>

        <!-- 비교표 카드 -->
        <section v-else-if="item.kind === 'compare'" class="card cmp">
          <header>
            <span class="co">비교</span>
            <div class="t">
              <b>{{ compareMap.get(item.id)?.companies.length ? `${compareMap.get(item.id)!.companies.join(" · ")} 계정 비교` : "계정 대응 비교" }}</b>
              <small>단위 십억원</small>
            </div>
          </header>
          <div v-if="compareMap.get(item.id)?.lines.length" class="tw">
            <table class="g">
              <thead>
                <tr>
                  <th>계정</th>
                  <th v-for="co in compareMap.get(item.id)!.companies" :key="co">{{ co }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(line, li) in compareMap.get(item.id)!.lines" :key="li">
                  <td>{{ line.label }}</td>
                  <td v-for="(v, vi) in line.values" :key="vi">{{ fmtNum(v, true) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-if="item.card.memo" class="cmemo">
            <span class="mlab">메모</span>
            <p class="mtext">{{ item.card.memo }}</p>
          </div>
        </section>

        <!-- 시각화 카드 -->
        <section v-else-if="item.kind === 'chart'" class="card chart">
          <header>
            <span class="co">시각화</span>
            <div class="t">
              <b>{{ compareMap.get(item.id)?.companies.length ? `${compareMap.get(item.id)!.companies.join(" · ")} 계정 비교` : "계정 시각화" }}</b>
              <small>단위 십억원</small>
            </div>
          </header>
          <template v-if="compareMap.get(item.id)?.lines.length">
            <div class="legend2">
              <span v-for="(co, ci) in compareMap.get(item.id)!.companies" :key="co"><i :data-i="ci" />{{ co }}</span>
            </div>
            <div class="bars">
              <div v-for="(line, li) in compareMap.get(item.id)!.lines.slice(0, 3)" :key="li" class="bl">
                <b>{{ line.label }}</b>
                <div v-for="(co, ci) in compareMap.get(item.id)!.companies" :key="co" class="br">
                  <span class="n">{{ co }}</span>
                  <span class="track">
                    <span
                      class="fill"
                      :data-i="ci"
                      :class="{ neg: (line.values[ci] ?? 0) < 0 }"
                      :style="{ width: `${(Math.abs(line.values[ci] ?? 0) / compareMap.get(item.id)!.maxAbs) * 100}%` }"
                    />
                  </span>
                  <span class="v">{{ fmtNum(line.values[ci], true) }}</span>
                </div>
              </div>
            </div>
          </template>
          <div v-if="item.card.memo" class="cmemo">
            <span class="mlab">메모</span>
            <p class="mtext">{{ item.card.memo }}</p>
          </div>
        </section>

        <!-- 대시보드 카드 -->
        <section v-else-if="item.kind === 'dash' && item.card.panel && panelOf(item.card.panel)" class="card chart dash">
          <header>
            <span class="co">대시보드</span>
            <div class="t">
              <b>{{ panelOf(item.card.panel)!.title }}</b>
              <small>{{ [panelOf(item.card.panel)!.sub, "DART 공시"].filter(Boolean).join(" · ") }}</small>
            </div>
          </header>
          <DashPanel :panel="item.card.panel" compact />
          <div v-if="item.card.memo" class="cmemo">
            <span class="mlab">메모</span>
            <p class="mtext">{{ item.card.memo }}</p>
          </div>
        </section>
      </div>
    </span>
    <span v-else-if="count > 0 && loading" class="th-loading">미리보기 불러오는 중…</span>
    <span v-else>{{ count ? `카드 ${count}장` : "빈 페이지" }}</span>
  </span>
</template>
