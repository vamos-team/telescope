<script setup lang="ts">
// 연간 애널리스트 Agent 실행(C03 아래쪽, 관리자, #860): 회사 · 연도별로 결과가 있는지 보고, 없는 것을 만든다. 규약은 backend api-spec 7.11.
// 서버는 이미 있거나 만드는 중인 것을 건너뛴다. 만드는 중인 칸이 있으면 5초마다 그 칸만 다시 읽는다
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { getAnalystInsight, startAnalystInsights, type AnalystInsightStatus } from "../sync/http";
import { listedNames } from "../companies";
import { dataAdminMessage, INSIGHT, insightYears, startedText } from "./dataSyncRows";
import NoticeBanner from "./NoticeBanner.vue";
import PeriodPicker from "./PeriodPicker.vue";

const POLL_MS = 5000;
const SETTLE_POLLS = 6;  // 새 데이터가 들어온 뒤 자동 실행이 시작되기를 기다리는 횟수(30초)
const years = insightYears();
type Cell = { status: AnalystInsightStatus; error: string | null };
/** 회사:연도 → 상태. 읽지 못한 칸은 없다 */
const cells = ref<Record<string, Cell>>({});
const loading = ref(true), starting = ref(false), err = ref(""), done = ref("");
const company = ref(""), year = ref("");  // 빈 값은 전체
const companyOptions = computed(() => [{ value: "", label: "회사 전체" }, ...listedNames.value.map((c) => ({ value: c, label: c }))]);
const yearOptions = [{ value: "", label: "연도 전체" }, ...years.map((y) => ({ value: String(y), label: `${y}년` }))];
const key = (c: string, y: number) => `${c}:${y}`;
const all = computed(() => listedNames.value.flatMap((c) => years.map((y) => ({ c, y }))));
const picked = computed(() => all.value.filter(({ c, y }) => (!company.value || c === company.value) && (!year.value || y === Number(year.value))));
/** 실패한 칸과 사유. 표 아래에 바로 보인다 */
const failures = computed(() => all.value.flatMap(({ c, y }) => {
  const x = cells.value[key(c, y)];
  return x?.status === "FAILED" ? [{ name: `${c} ${y}년`, error: x.error || "실패 사유가 남아 있지 않습니다." }] : [];
}));
let timer: ReturnType<typeof setTimeout> | undefined;
let abort: AbortController | null = null;
let alive = true;  // 시작 요청 중에 화면을 떠나면 응답이 와도 다시 읽기를 시작하지 않는다(서버 실행은 계속됨)
let settle = 0;
/** 다시 읽을 칸: 만드는 중이거나, 적재 직후라 곧 자동 실행이 시작될 수 있는 빈 칸 */
const watching = (x?: Cell) => x?.status === "PENDING" || (settle > 0 && x?.status === "NONE");

/** 상태를 읽는다. quiet면 지켜보는 칸만 조용히 다시 읽는다. 앞선 읽기는 취소한다 */
async function load(quiet = false) {
  clearTimeout(timer);
  abort?.abort();
  const mine = (abort = new AbortController());
  if (!quiet) { loading.value = true; err.value = ""; }
  const targets = quiet ? all.value.filter(({ c, y }) => watching(cells.value[key(c, y)])) : all.value;
  if (quiet && settle) settle--;
  const got = await Promise.allSettled(targets.map(({ c, y }) => getAnalystInsight(c, y, mine.signal)));
  if (mine.signal.aborted) return;
  const next = { ...cells.value };
  got.forEach((r, i) => {
    const k = key(targets[i].c, targets[i].y);
    if (r.status === "fulfilled") next[k] = { status: r.value.status, error: r.value.errorMessage };
    else if (next[k]?.status !== "PENDING" && !quiet) delete next[k];  // 만드는 중인 칸은 읽지 못해도 계속 지켜본다
  });
  cells.value = next;
  const failed = got.find((r) => r.status === "rejected");
  if (!quiet && failed) err.value = `일부 상태를 읽지 못했습니다. ${dataAdminMessage(failed.reason)}`;
  loading.value = false;
  if (Object.values(next).some(watching)) timer = setTimeout(() => load(true), POLL_MS);
}

async function start() {
  if (starting.value) return;
  // 여러 건이면 AI 실행이 한꺼번에 시작되므로 몇 건인지 알리고 묻는다
  const missing = picked.value.filter(({ c, y }) => !["READY", "PENDING"].includes(cells.value[key(c, y)]?.status ?? "NONE")).length;
  if (missing > 1 && !confirm(`아직 없는 결과 ${missing}건을 AI로 만듭니다. 시작할까요?`)) return;
  starting.value = true; err.value = ""; done.value = "";
  try {
    const started = await startAnalystInsights({ ...(company.value && { company: company.value }), ...(year.value && { year: Number(year.value) }) });
    if (!alive) return;
    done.value = startedText(started);
    for (const s of started) cells.value[key(s.company, s.year)] = { status: "PENDING", error: null };
    await load();
  } catch (e) { err.value = dataAdminMessage(e); } finally { starting.value = false; }
}

/** 부모(적재 관리)가 부르는 다시 읽기. 적재로 새 데이터가 들어왔으면 자동 실행이 시작될 때까지 빈 칸도 잠시 지켜본다 */
defineExpose({ load: (newData = false) => { settle = newData ? SETTLE_POLLS : 0; return load(); } });
// 대상 회사 목록이 늦게 오거나 바뀌면 새 목록으로 다시 읽는다
watch(() => listedNames.value.join(), () => { if (!listedNames.value.includes(company.value)) company.value = ""; void load(); });
onMounted(() => load());
onUnmounted(() => { alive = false; clearTimeout(timer); abort?.abort(); });
</script>

<template>
  <div class="ds-head">
    <h2>연간 애널리스트 Agent</h2>
    <PeriodPicker v-model="company" :label="companyOptions.find((o) => o.value === company)?.label ?? company" :options="companyOptions" aria-label="회사 선택" :disabled="starting" />
    <PeriodPicker v-model="year" :label="yearOptions.find((o) => o.value === year)!.label" :options="yearOptions" aria-label="연도 선택" :disabled="starting" />
    <button class="primary" :disabled="loading || starting" @click="start">{{ starting ? "시작 중…" : "결과 만들기" }}</button>
  </div>
  <NoticeBanner v-if="done" tone="info">{{ done }}</NoticeBanner>
  <NoticeBanner v-if="err" tone="error">{{ err }}</NoticeBanner>
  <table class="ds-insights">
    <thead><tr><th>회사</th><th v-for="y in years" :key="y">{{ y }}년</th></tr></thead>
    <tbody>
      <tr v-for="c in listedNames" :key="c">
        <td><b>{{ c }}</b></td>
        <td v-for="y in years" :key="y">
          <span v-if="cells[key(c, y)]" class="badge" :data-tone="INSIGHT[cells[key(c, y)].status].tone">{{ INSIGHT[cells[key(c, y)].status].label }}</span>
          <template v-else>{{ loading ? "…" : "—" }}</template>
        </td>
      </tr>
    </tbody>
  </table>
  <ul v-if="failures.length" class="ds-fails" aria-label="실패 사유">
    <li v-for="f in failures" :key="f.name"><b>{{ f.name }}</b> {{ f.error }}</li>
  </ul>
</template>
