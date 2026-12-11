<script setup lang="ts">
// 적재 관리(C03, 관리자, #860): 재무 데이터 적재를 직접 시작하고 최근 실행을 본다. 아래에는 연간 애널리스트 Agent 실행이 붙는다.
// 규약은 backend api-spec 7.4. 끝나지 않은 실행이 있는 동안 5초마다 다시 읽는다
import { computed, onMounted, onUnmounted, ref } from "vue";
import { authErrorMessage, fetchDataSyncRuns, startDataSync, type DataSyncRun } from "../sync/http";
import { SyncError } from "../sync/outbox";
import AnalystInsightRuns from "./AnalystInsightRuns.vue";
import NoticeBanner from "./NoticeBanner.vue";
import { isRunning, notReadyText, runBadge, runNotes, runResult, runTook } from "./dataSyncRows";
import { formatJoined } from "./memberRows";

const POLL_MS = 5000;
const RECENT = 5;  // 처음에 보이는 실행 수. 아래 연간 Agent가 화면 밖으로 밀리지 않게
const runs = ref<DataSyncRun[]>([]);
const loading = ref(true), starting = ref(false), force = ref(false), err = ref(""), done = ref("");
const insights = ref<InstanceType<typeof AnalystInsightRuns> | null>(null);
const running = computed(() => runs.value.some(isRunning));
const more = ref(false);
const shown = computed(() => (more.value ? runs.value : runs.value.slice(0, RECENT)));
let timer: ReturnType<typeof setTimeout> | undefined;
let abort: AbortController | null = null;
let alive = true;  // 시작 요청 중에 화면을 떠나면 응답이 와도 다시 읽기를 시작하지 않는다(서버 실행은 계속됨)

const message = (e: unknown) => e instanceof SyncError && e.code === "A004" ? "관리자만 적재 관리를 볼 수 있습니다. 다시 로그인해 보세요." : authErrorMessage(e);

/** 이력을 다시 읽는다. 앞선 읽기는 취소한다. 자동 갱신(quiet)이 실패하면 보던 목록을 두고 다음 차례에 다시 읽는다 */
async function load(quiet = false) {
  clearTimeout(timer);
  abort?.abort();
  const mine = (abort = new AbortController());
  if (!quiet) { loading.value = true; err.value = ""; }
  const before = running.value;
  try {
    const list = await fetchDataSyncRuns(mine.signal);
    if (mine.signal.aborted) return;
    runs.value = list; err.value = "";
    // 적재가 끝나면 새 데이터로 연간 결과를 다시 만들기 시작하므로 그 상태도 새로 읽는다
    if (before && !running.value) { done.value = ""; insights.value?.load(!!list[0]?.dataVersionId); }
  } catch (e) {
    if (mine.signal.aborted) return;
    err.value = message(e);
  }
  loading.value = false;
  if (running.value) timer = setTimeout(() => load(true), POLL_MS);
}

async function start() {
  if (starting.value) return;
  if (force.value && !confirm("바뀌지 않은 자료까지 전부 다시 만듭니다. 오래 걸릴 수 있습니다. 시작할까요?")) return;
  starting.value = true; err.value = ""; done.value = "";
  try {
    const { started, run } = await startDataSync(force.value);
    if (!alive) return;
    done.value = started ? "적재를 시작했습니다." : "이미 진행 중인 적재가 있습니다. 아래에서 확인해 주세요.";
    force.value = false;
    runs.value = [run, ...runs.value.filter((r) => r.id !== run.id)];
    await load(true);
  } catch (e) { err.value = message(e); } finally { starting.value = false; }
}

function refresh() { void load(); insights.value?.load(); }

onMounted(() => load());
onUnmounted(() => { alive = false; clearTimeout(timer); abort?.abort(); });
</script>

<template>
  <section class="members datasync" aria-labelledby="datasync-title">
    <header>
      <h1 id="datasync-title">적재 관리</h1>
      <button class="ghost" :disabled="loading" @click="refresh">새로고침</button>
    </header>

    <div class="ds-head">
      <h2>재무 데이터 적재</h2>
      <label class="ds-check"><input v-model="force" type="checkbox" :disabled="starting || running" />전체 다시 만들기</label>
      <button class="primary" :disabled="loading || starting || running" @click="start">{{ running ? "적재 중…" : starting ? "시작 중…" : "지금 적재" }}</button>
    </div>
    <NoticeBanner v-if="done" tone="info">{{ done }}</NoticeBanner>
    <NoticeBanner v-if="err" tone="error">{{ err }}</NoticeBanner>
    <p v-if="loading && !runs.length" class="none">불러오는 중…</p>
    <p v-else-if="!runs.length && !err" class="none">아직 적재한 적이 없습니다.</p>
    <table v-else-if="runs.length" class="ds-runs">
      <thead><tr><th>상태</th><th>시작</th><th>걸린 시간</th><th>실행</th><th>결과</th></tr></thead>
      <tbody>
        <tr v-for="r in shown" :key="r.id">
          <td><span class="badge" :data-tone="runBadge(r).tone">{{ runBadge(r).label }}</span></td>
          <td>{{ formatJoined(r.startedAt ?? r.createdAt) }}</td>
          <td>{{ runTook(r) }}</td>
          <td>{{ r.requestedBy == null ? "예약" : "관리자" }}<small v-if="r.forceRebuild">전체 다시 만들기</small></td>
          <td class="ds-result">{{ runResult(r) }}<span v-if="r.active" class="ds-active">사용 중</span>
            <small v-for="n in runNotes(r)" :key="n">{{ n }}</small>
            <details v-if="r.warnings?.notReadyDocuments.length">
              <summary>빠진 문서 {{ r.warnings.notReadyDocuments.length }}건</summary>
              <ul><li v-for="(d, i) in r.warnings.notReadyDocuments" :key="i">{{ notReadyText(d) }}</li></ul>
            </details></td>
        </tr>
      </tbody>
    </table>
    <button v-if="runs.length > RECENT" class="ds-more" :aria-expanded="more" @click="more = !more">{{ more ? "접기" : `${runs.length - RECENT}건 더 보기` }}</button>

    <AnalystInsightRuns ref="insights" />
  </section>
</template>
