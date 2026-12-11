<script setup lang="ts">
// 보고서 화면(#832, docs/ai/agent-report.md 5장 · 9장). 생성 한 번이 왼쪽 목록 한 줄이고, 묶음마다 탭 하나다.
// 진행 중 탭은 스켈레톤, 실패 탭은 작업의 실패 문구를 보인다. 본문 차례는 설계 5.1이다.
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import ReportDoc from "./ReportDoc.vue";
import SkeletonBlock from "./SkeletonBlock.vue";
import type { ReportRunView, ReportSession, ReportSessionSummary } from "./report";
import { pdfFileName, savePdf } from "./reportPdf";
import { listLabel, tabLabel } from "./reportView";

// cardTitle: 캔버스의 카드 이름(스토어 cardTitle). 서버 이름표가 종류 이름뿐일 때 쓴다
const props = defineProps<{ session: ReportSession | null; sessions: ReportSessionSummary[]; loading?: boolean; error?: string; cardTitle?: (cardId: string) => string; canvasName?: string }>();
const emit = defineEmits<{ open: [reportId: string]; card: [cardId: string] }>();

const tab = ref(0);
const listOpen = ref(true);  // 목록 접기(좁은 화면에서는 본문 위에 뜨는 서랍, analysis.css .alist)
watch(() => props.session?.reportId, () => { tab.value = 0; menuOpen.value = false; });
watch(tab, () => { menuOpen.value = false; });
const run = computed(() => props.session?.runs[tab.value] ?? null);
const doc = computed(() => run.value?.doc ?? null);
const doneRuns = computed(() => (props.session?.runs ?? []).filter((r) => r.status === "SUCCEEDED" && r.doc));

const time = (iso: string) => iso.replace("T", " ").slice(0, 16);
const running = (status: string) => status === "QUEUED" || status === "RUNNING";

const pdfRuns = ref<ReportRunView[]>([]);
const pdfDocs: (InstanceType<typeof ReportDoc> | null)[] = [];
const exporting = ref(false);
const pdfError = ref("");
const menuOpen = ref(false);

const pdfActs = ref<HTMLElement | null>(null);
const hasMenu = computed(() => doneRuns.value.length > 1);

function onPdfClick() {
  if (hasMenu.value) menuOpen.value = !menuOpen.value;
  else void exportPdf(true);
}

function onOutside(e: PointerEvent) {
  if (!pdfActs.value?.contains(e.target as Node)) menuOpen.value = false;
}

watch(menuOpen, async (open) => {
  if (!open) return document.removeEventListener("pointerdown", onOutside);
  document.addEventListener("pointerdown", onOutside);
  await nextTick();
  pdfActs.value?.querySelector<HTMLButtonElement>(".rpdf-menu button:not(:disabled)")?.focus();
});
onBeforeUnmount(() => document.removeEventListener("pointerdown", onOutside));

function pick(all: boolean) {
  menuOpen.value = false;
  void exportPdf(all);
}

function onMenuBlur(e: FocusEvent) {
  const next = e.relatedTarget as Node | null;
  if (!next || !(e.currentTarget as HTMLElement).contains(next)) menuOpen.value = false;
}

function unitsOf(article: HTMLElement | null | undefined): HTMLElement[] {
  if (!article) return [];
  return [...article.children].flatMap((el) => (el.tagName === "SECTION" ? [...el.children] : [el])) as HTMLElement[];
}

async function exportPdf(all: boolean) {
  const runs = all ? doneRuns.value : run.value?.doc ? [run.value] : [];
  if (!runs.length || exporting.value) return;
  const canvas = props.canvasName?.trim() || "캔버스";
  const name = pdfFileName(runs.map((r) => ({ title: r.doc?.title, bundleName: r.bundleName })));
  const root = document.documentElement, theme = root.dataset.theme;
  exporting.value = true;
  pdfError.value = "";
  pdfDocs.length = 0;
  pdfRuns.value = runs;
  try {
    root.dataset.theme = "light";
    await nextTick();
    await document.fonts?.ready;
    await savePdf(pdfDocs.map((d) => unitsOf(d?.article)), name, canvas);
  } catch {
    pdfError.value = "PDF를 만들지 못했어요. 잠시 뒤 다시 시도해 주세요.";
  } finally {
    if (theme === undefined) delete root.dataset.theme;
    else root.dataset.theme = theme;
    pdfRuns.value = [];
    exporting.value = false;
  }
}
</script>

<template>
  <div class="aview rview">
    <aside v-if="listOpen" class="alist" aria-label="보고서 목록">
      <div class="alh"><b>보고서 <small>{{ sessions.length }}</small></b>
        <button class="pclose" data-tip="목록 접기" aria-label="목록 접기" @click="listOpen = false"><svg viewBox="0 0 20 20" aria-hidden="true"><rect x="2.5" y="3.5" width="15" height="13" rx="2" /><path d="M7.5 3.5v13" /></svg></button></div>
      <p v-if="!sessions.length" class="none">아직 만든 보고서가 없습니다.</p>
      <button v-for="s in sessions" :key="s.reportId" type="button" class="ai rrow" :aria-current="s.reportId === session?.reportId ? 'true' : undefined"
        @click="emit('open', s.reportId)">
        <b>{{ s.runs.map(listLabel).join(" · ") }}</b>
        <small>{{ time(s.createdAt) }}<template v-if="s.runs.some((r) => running(r.status))"> · 만드는 중</template></small>
      </button>
      <p class="own">이 캔버스를 볼 수 있는 사람 모두가 보고서를 봅니다.</p>
    </aside>
    <button v-else class="float fl" data-tip="목록 보기" aria-label="목록 보기" @click="listOpen = true">
      <svg viewBox="0 0 20 20" aria-hidden="true"><rect x="2.5" y="3.5" width="15" height="13" rx="2" /><path d="M7.5 3.5v13" /></svg></button>

    <main class="abody" :class="{ folded: !listOpen }">
      <p v-if="error" class="rerr" role="alert">{{ error }}</p>
      <div v-if="!session && loading" class="rep"><SkeletonBlock :lines="6" /></div>
      <div v-else-if="!session" class="aempty">
        <h2>보고서를 만듭니다</h2>
        <p>캔버스 헤더의 [생성하기]를 누르면 메모와 이어진 카드 묶음마다 보고서 한 편을 만듭니다.</p>
      </div>

      <template v-else>
        <div class="rbar">
          <div class="rtabs" role="tablist" aria-label="묶음">
            <button v-for="(r, i) in session.runs" :key="r.runId" type="button" role="tab" :aria-selected="i === tab" :data-st="r.status" @click="tab = i">
              {{ tabLabel(r) }}<small v-if="running(r.status)">만드는 중</small>
            </button>
          </div>
          <div ref="pdfActs" class="rpdf-acts" @focusout="onMenuBlur">
            <button type="button" class="btn sm line" :disabled="!doneRuns.length || exporting" :aria-expanded="hasMenu ? menuOpen : undefined"
              :aria-haspopup="hasMenu ? 'menu' : undefined" @click="onPdfClick" @keydown.esc="menuOpen = false">{{ exporting ? "PDF 만드는 중" : "PDF 내려받기" }}</button>
            <!-- 항목을 누를 때 포커스를 옮기지 않는다. Safari는 버튼에 포커스를 주지 않고 지금 포커스를 지우므로,
                 focusout(relatedTarget null)으로 onMenuBlur가 메뉴를 먼저 닫아 클릭이 항목에 닿지 않는다(#956) -->
            <div v-if="menuOpen" class="rpdf-menu" role="menu" @keydown.esc="menuOpen = false">
              <button type="button" role="menuitem" :disabled="!doc" @mousedown.prevent @click="pick(false)">지금 묶음<small>{{ run ? tabLabel(run) : "" }}</small></button>
              <button type="button" role="menuitem" @mousedown.prevent @click="pick(true)">묶음 전체<small>{{ doneRuns.length }}개 묶음</small></button>
            </div>
          </div>
        </div>
        <p v-if="pdfError" class="rerr" role="alert">{{ pdfError }}</p>

        <div class="rep">
          <div v-if="run && running(run.status)" class="doc" aria-busy="true">
            <p class="cap">보고서를 쓰고 있어요. 묶음 자료를 읽고 숫자를 확인하느라 몇 분 걸릴 수 있어요.</p>
            <SkeletonBlock height="28px" width="70%" />
            <SkeletonBlock :lines="5" />
            <SkeletonBlock :lines="4" />
          </div>
          <div v-else-if="run && run.status === 'FAILED'" class="doc"><p class="rerr" role="alert">{{ run.errorMessage }}</p></div>

          <ReportDoc v-else-if="doc" :doc="doc" :created-at="session.createdAt" :card-title="cardTitle" @card="emit('card', $event)" />
        </div>
      </template>
    </main>

    <div v-if="pdfRuns.length" class="rpdf" aria-hidden="true">
      <div v-for="(r, i) in pdfRuns" :key="r.runId" class="rep">
        <ReportDoc :ref="(el) => { pdfDocs[i] = el as InstanceType<typeof ReportDoc> | null; }" :doc="r.doc!" :created-at="session!.createdAt" :card-title="cardTitle" pdf />
      </div>
    </div>
  </div>
</template>
