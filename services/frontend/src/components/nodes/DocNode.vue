<script setup lang="ts">
// IR·AR·뉴스·사내 자료 카드. 내용은 요약본과 핵심 수치(f번호 = 프롬프트의 [doc:ID#f번호])
// 공시 원문 · IR · 잠정실적은 보고서 형태(목차 미리보기 · 카드 내 미니 보고서 · 보고서 원본 창)로 읽는다(#400, #494)
import { computed, ref, watch } from "vue";
import { api, docRceptNo, docTitle, isTableMissingError, KIND_LABEL, SOURCE_TEXT_KINDS } from "../../api";
import type { DocUnit, DocUnitText } from "../../sync/http";
import { useCanvas, type DocCard } from "../../stores/canvas";
import { FILING_SYNC_MODE } from "../../sync/config";
import { extraUnitTables, parseReportBlocks, splitUnitTitle, tocPreview, unitDisplayLabel } from "../docReport";
import CardMemo from "./CardMemo.vue";
import CardChrome from "./CardChrome.vue";
import SideHandles from "./SideHandles.vue";

defineOptions({ inheritAttrs: false });  // 장식(CardChrome) + 카드 두 뿌리라 Vue Flow 속성은 넘기지 않음
const props = defineProps<{ data: { cardId: string; onFlag?: (id: string) => void } }>();
const cv = useCanvas();
const card = computed(() => cv.cards.find((c) => c.id === props.data.cardId) as DocCard);
const d = computed(() => api.docs.get(card.value.docId));
const summary = computed(() => {
  const s = d.value?.summary?.trim() ?? "";
  return s && s !== d.value?.title ? s : "";
});
// 원문 단위: 펼침 여부 · 현재 단위는 이 카드 화면에서만 쓰는 상태(공동 편집 상태에 넣지 않음)
const hasSource = computed(() => !!d.value && SOURCE_TEXT_KINDS.includes(d.value.kind));
const units = ref<DocUnit[]>([]);
const unitsSt = ref<"" | "loading" | "error">("");
const open = ref(false);
const cur = ref(0);
const unit = ref<DocUnitText | null>(null);
const unitSt = ref<"" | "loading" | "error">("");

async function loadUnits() {
  if (!d.value || !hasSource.value) return;
  unitsSt.value = "loading";
  try {
    units.value = await api.docUnits(d.value);
    unitsSt.value = "";
    applyUnitHighlight();
  } catch {
    unitsSt.value = "error";
  }
}
watch(() => d.value?.id, loadUnits, { immediate: true });

// 단위를 빨리 바꾸면 요청이 겹친다: 가장 최근 요청의 성공 · 실패만 화면에 반영한다
let unitReq = 0;
async function loadUnit() {
  const u = units.value[cur.value];
  if (!d.value || !u) return;
  const req = ++unitReq;
  unitSt.value = "loading"; unit.value = null;
  try {
    const got = await api.docUnitText(d.value, u.unitId);
    if (req === unitReq) { unit.value = got; unitSt.value = ""; }
  } catch { if (req === unitReq) unitSt.value = "error"; }
}
watch([open, cur], () => { if (open.value) void loadUnit(); });

const preview = computed(() => tocPreview(units.value, 4));
const unitCountLabel = computed(() => {
  if (!units.value.length) return "";
  return units.value.some((u) => u.page != null) ? `총 ${units.value.length}쪽` : `총 ${units.value.length}개 섹션`;
});
const currentUnit = computed(() => units.value[cur.value] ?? null);
const currentSplit = computed(() => splitUnitTitle(unit.value?.title || currentUnit.value?.title || ""));
const blocks = computed(() => (unit.value ? parseReportBlocks(unit.value.text) : []));
const extraTables = computed(() => extraUnitTables(unit.value?.tableIds, blocks.value));

function openSection(idx: number) {
  cur.value = idx;
  open.value = true;
}
function openReportModal() {
  if (!d.value) return;
  cv.openDocReport(d.value.id, units.value[cur.value]?.unitId);
}

// 근거 클릭 연동(#494): 해당 카드의 수치(f번호) 또는 단위(unitId)를 강조
const myHighlight = computed(() => (card.value && cv.docHighlight?.cardId === card.value.id ? cv.docHighlight : null));
const isCurrentHighlighted = computed(() => !!currentUnit.value && myHighlight.value?.unitId === currentUnit.value.unitId);
function applyUnitHighlight() {
  const uid = myHighlight.value?.unitId;
  if (!uid || !units.value.length) return;
  const idx = units.value.findIndex((u) => u.unitId === uid);
  if (idx >= 0) {
    cur.value = idx;
    open.value = true;
  }
}
watch(() => myHighlight.value?.unitId, applyUnitHighlight);

const rceptNo = computed(() => d.value && FILING_SYNC_MODE === "server" ? docRceptNo(d.value) : null);
const stmtLoading = ref(false);
const stmtErr = ref("");
// 연결 재무제표 코드를 먼저, 연결이 없는 공시는 별도(끝자리 5) 코드로 찾는다
const STMT_ROLES = ["D320000", "D310000", "D210000", "D520000", "D320005", "D310005", "D210005", "D520005"] as const;
async function openStatements() {
  if (!rceptNo.value || stmtLoading.value) return;
  stmtLoading.value = true;
  stmtErr.value = "";
  try {
    for (const role of STMT_ROLES) {
      const tableId = `${rceptNo.value}:${role}`;
      try {
        await api.table(tableId);
        cv.openSource(tableId);
        return;
      } catch (err) {
        // 표가 없을 때(404 · 410)만 다음 코드를 찾는다. 연결 · 서버 오류는 부재로 단정하지 않고 다시 시도하게 함
        if (!isTableMissingError(err)) { stmtErr.value = "재무제표를 불러오지 못했습니다. 다시 시도해 주세요."; return; }
      }
    }
    stmtErr.value = "이 공시의 재무제표 표가 없습니다.";
  } finally {
    stmtLoading.value = false;
  }
}
</script>

<template>
  <CardChrome v-if="card" :id="card.id" @flag="(id) => data.onFlag?.(id)" />
  <section v-if="d" class="card doc" :data-kind="d.kind" :class="{ focus: cv.focus === card.id, expanded: hasSource && open }">
    <SideHandles />
    <header class="drag-handle"><span class="kind" :data-kind="d.kind">{{ KIND_LABEL[d.kind] }}</span>
      <div class="t"><b :title="d.title">{{ docTitle(d) }}</b><small>{{ d.company }} / {{ d.publisher }} / {{ d.date }}</small></div>
      <button class="nodrag" @click="cv.remove(card.id)" aria-label="카드 닫기">✕</button></header>
    <div v-if="d.img" class="nimg"><img :src="d.img" alt="" loading="lazy" referrerpolicy="no-referrer" draggable="false" @error="($event.target as HTMLElement).remove()"><span>{{ d.publisher.slice(0, 1) }}</span></div>

    <template v-if="hasSource">
      <!-- 접힌 상태: 보고서 목차 미리보기 (단위가 없으면 요약 → … 폴백) -->
      <template v-if="!open">
        <p v-if="unitsSt === 'loading' && !units.length" class="sum empty">보고서 목차를 불러오는 중…</p>
        <div v-else-if="units.length" class="doc-toc-preview nodrag">
          <div class="doc-toc-bar">
            <span>보고서 목차</span>
            <small>{{ unitCountLabel }}</small>
          </div>
          <ol class="doc-toc-list">
            <li v-for="it in preview.items" :key="it.unitId">
              <button type="button" :class="{ hl: myHighlight?.unitId === it.unitId }" @click="openSection(it.index)">
                <span class="toc-idx">{{ it.badge }}</span>
                <span class="toc-t">{{ it.title }}</span>
              </button>
            </li>
          </ol>
          <button v-if="preview.rest > 0" type="button" class="doc-toc-more" @click="openReportModal">
            + {{ preview.rest }}개 섹션 더 보기 · 보고서 열기
          </button>
        </div>
        <p v-else-if="summary" class="sum">{{ summary }}</p>
        <p v-else class="sum line empty">…</p>
      </template>

      <!-- 펼친 상태: 카드 안 미니 보고서 -->
      <div v-else class="srcx nodrag nowheel">
        <div class="srcnav">
          <button type="button" :disabled="cur === 0" aria-label="이전 섹션" @click="cur--">‹</button>
          <select :value="cur" aria-label="보고서 섹션 선택" @change="cur = Number(($event.target as HTMLSelectElement).value)">
            <option v-for="(u, i) in units" :key="u.unitId" :value="i">{{ unitDisplayLabel(u, i) }}</option></select>
          <button type="button" :disabled="cur >= units.length - 1" aria-label="다음 섹션" @click="cur++">›</button>
        </div>
        <div class="rep-card-sec" :class="{ hl: isCurrentHighlighted }">
          <span v-if="currentSplit.chapter" class="rep-card-ch">{{ currentSplit.chapter }}</span>
          <div class="rep-card-trow">
            <b>{{ currentSplit.section || currentUnit?.unitId }}</b>
            <span v-if="currentUnit?.page != null" class="rep-page">p.{{ currentUnit.page }}</span>
            <span v-if="isCurrentHighlighted" class="rep-hl-badge">근거</span>
          </div>
        </div>
        <p v-if="unitSt === 'loading' && !unit" class="srcst">본문을 불러오는 중…</p>
        <p v-else-if="unitSt === 'error'" class="srcst">본문을 불러오지 못했습니다. <button type="button" @click="loadUnit">다시 시도</button></p>
        <div v-else-if="unit" class="rep-card-body" :class="{ hl: isCurrentHighlighted }">
          <p v-if="!blocks.length" class="srcst">이 섹션에 표시할 본문이 없습니다.</p>
          <template v-for="(b, bi) in blocks" :key="bi">
            <h4 v-if="b.type === 'heading'" class="rep-h">{{ b.text }}</h4>
            <p v-else-if="b.type === 'paragraph'" class="rep-p">{{ b.text }}</p>
            <div v-else-if="b.type === 'chart'" class="rep-chart">
              <span class="rep-chart-lab">차트</span>
              <p>{{ b.text }}</p>
            </div>
            <div v-else-if="b.type === 'table'" class="rep-tbl">
              <span class="rep-tbl-tag">{{ b.xbrl ? "공시 표" : "원문 표" }}</span>
              <div class="rep-tbl-meta">
                <span v-if="b.title && b.title !== b.tableId" class="rep-tbl-title" :title="b.title">{{ b.title }}</span>
                <code class="rep-tbl-id">{{ b.tableId }}</code>
              </div>
              <button v-if="b.xbrl" type="button" class="rep-tbl-btn" @click="cv.openSource(b.tableId)">열기</button>
            </div>
          </template>
          <div v-if="extraTables.length" class="rep-rel-tables">
            <span class="rep-rel-lab">포함된 표</span>
            <template v-for="tbl in extraTables" :key="tbl.tableId">
              <button v-if="tbl.xbrl" type="button" class="rep-tbl-btn" @click="cv.openSource(tbl.tableId)">공시 표 · {{ tbl.tableId }}</button>
              <span v-else class="rep-tbl-chip"><span class="rep-tbl-tag">원문 표</span><code class="rep-tbl-id">{{ tbl.tableId }}</code></span>
            </template>
          </div>
        </div>
      </div>
    </template>
    <p v-else-if="summary" class="sum">{{ summary }}</p>

    <table v-if="d.figures.length" class="g"><tbody>
      <tr v-for="(f, i) in d.figures" :key="i" :class="{ hl: myHighlight?.figureIdx === i }"><td>{{ f.label }}<small>{{ f.period }}</small></td>
        <td>{{ f.value.toLocaleString("ko-KR") }} {{ f.unit }}</td><td class="fid">f{{ i }}</td></tr>
    </tbody></table>
    <p v-if="stmtErr" class="stmt-err">{{ stmtErr }}</p>
    <footer><span class="tags"><span v-for="t in d.tags" :key="t" class="tag">{{ api.analysis.tag_names[t] ?? t }}</span></span>
      <span class="factions">
        <button v-if="hasSource && units.length" type="button" class="nodrag stmt-btn" :aria-expanded="open" @click="open = !open">{{ open ? "접기" : "카드에서 읽기" }}</button>
        <button v-if="hasSource && (units.length || summary)" type="button" class="nodrag stmt-btn primary" @click="openReportModal">보고서 열기</button>
        <button v-else-if="hasSource && unitsSt === 'error'" type="button" class="nodrag stmt-btn" @click="loadUnits">원문 다시 불러오기</button>
        <button v-if="rceptNo" type="button" class="nodrag stmt-btn" :disabled="stmtLoading" @click="openStatements">{{ stmtLoading ? "여는 중…" : "재무제표 보기" }}</button>
        <a v-if="d.url" class="nodrag" :href="d.url" target="_blank" rel="noopener">출처 열기</a>
        <span v-else-if="d.kind === 'internal' || d.uploaded">사내 보관</span>
      </span></footer>
    <CardMemo :id="card.id" :text="card.memo" />
  </section>
  <!-- 문서를 찾을 수 없을 때(예: 지난 데이터의 자료)도 카드를 숨기지 않고 상태를 보여 줌 -->
  <section v-else-if="card" class="card doc missing" :class="{ focus: cv.focus === card.id }">
    <SideHandles />
    <header class="drag-handle"><span class="kind">자료 없음</span>
      <div class="t"><b>자료를 찾을 수 없습니다</b><small>{{ card.docId }}</small></div>
      <button class="nodrag" @click="cv.remove(card.id)" aria-label="카드 닫기">✕</button></header>
  </section>
</template>
