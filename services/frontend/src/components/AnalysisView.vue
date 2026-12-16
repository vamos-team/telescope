<script setup lang="ts">
import { displayQuarter } from "../local/period";
// 분석 화면 (페이지의 두 번째 화면). 헤더 "분석하기"를 누르면 이 화면으로 바뀌고 새 분석을 시작(#220, 서버 분석 모드는 검토 기준을 먼저 받음)
// 분석 = 검토(검토 내역) → 질문하기 버튼 → 질문(애널리스트 질문) → 평가(예측 평가, 다음 분기 자료가 들어온 뒤). v01-stella 보고서 모양의 문서 (목차 없음)
// 분석마다 세션이 하나씩 쌓이고(고치지 않음), 왼쪽 목록에서 지난 세션을 다시 봄. local 모드는 요청한 본인만, 서버 분석 모드는 캔버스 권한자 모두가 봄(#220)
import { ref, computed, watch, nextTick, onUnmounted } from "vue";
import { api, docTitle, isTableMissingError } from "../api";
import { review as makeReview, questions as makeQuestions, assumptions as makeAssumptions, askContext, evaluate, normalizeEvaluation, evalSummary, issueReports, MISSED_KIND, topicName, claimPrompt, analysisMd, sessionCiteOf, formatMissingInputs, normalizePredictionResult, sortQuestions,
  type Session, type Review, type Question } from "../local/ai";
import { useCanvas } from "../stores/canvas";
import { quarterIndex } from "../local/period";
import { ANALYSIS_SYNC_MODE, EVALUATION_SYNC_MODE, EXTERNAL_AI_ANALYZE_NOTICE, EXTERNAL_AI_EVALUATION_NOTICE } from "../sync/config";
import { evaluationErrorMessage, getAnalysis, predictionErrorMessage, startAnalysis, startEvaluation, startPrediction, waitJob } from "../sync/http";
import { normalizeReview, quarterOfAsOf } from "../sync/analysisSessions";
import AnalyzeCriteria from "./AnalyzeCriteria.vue";
import SummaryCiteChips from "./nodes/SummaryCiteChips.vue";
import { shortCiteName, type SummaryCite } from "./summaryCard";
import { format as routeHref } from "../router";
import NoticeBanner from "./NoticeBanner.vue";
import AnalysisSkeleton from "./AnalysisSkeleton.vue";
import {
  analysisLoadingMessage,
  matchesFailedSession,
  retryAvailability,
  staleNotice,
  type AnalysisJobState,
  type FailedAnalysisAction,
  type QuestionsResume,
  type ReviewResume,
} from "./analysisLoading";

export interface CiteContext {
  analysisId: number | null;
  asOfDate: string | null;
  quarter: string | null;
}

// run: 헤더 분석하기(n 누른 횟수, userInput 검토 기준), flag: 캔버스 지적 라벨에서 넘어옴
const props = defineProps<{ run: { n: number; userInput: string }; flag: { id: string; n: number } | null }>();
const emit = defineEmits<{ cite: [c: string, ctx: CiteContext]; card: [id: string] }>();
const cv = useCanvas();
const A = api.analysis;
const PREDICTION_URL: string | undefined = import.meta.env.VITE_PREDICTION_URL;  // 로컬 예측 브리지
const PREDICTION_TIMEOUT_MS = 90_000;
// 서버 분석·질문 폴링 대기 상한(초과 시 폴링만 중단하고 재시도 가능 상태로 복구). 서버는 10분이 넘으면 작업을 실패로 끝내므로(#332)
// 그보다 조금 길게 기다려, 서버가 아직 돌리는 중에 화면이 먼저 멈춰 사용자가 다시 눌러 같은 분석이 두 번 도는 일을 막는다
const SERVER_JOB_TIMEOUT_MS = 660_000;
type Step = "review" | "questions" | "eval";
const part = ref<Step>("review"), alOpen = ref(true), exportOpen = ref(false);
const doing = ref<Step | null>(null), live = ref<{ review: Review | null; questions: Question[] | null }>({ review: null, questions: null });
const analysisInterrupted = ref(false);
const actionError = ref("");
const jobStatus = ref<AnalysisJobState>(null);
const elapsedSec = ref(0);
const lastFailedAction = ref<FailedAnalysisAction | null>(null);
const loadingMsg = computed(() =>
  analysisLoadingMessage(doing.value === "questions" ? "questions" : "review", jobStatus.value, elapsedSec.value),
);
const curId = ref<string | null>(cv.analyses[0]?.id ?? null);
const canRetryFailed = computed(() => matchesFailedSession(lastFailedAction.value, curId.value));
const visibleActionError = computed(() => {
  if (!actionError.value) return "";
  if (evalErrorId.value && evalErrorId.value !== curId.value) return "";
  if (lastFailedAction.value && !canRetryFailed.value) return "";
  return actionError.value;
});
const retryState = computed(() => retryAvailability(lastFailedAction.value, {
  currentSessionId: curId.value,
  doing: !!doing.value,
  hasCards: cv.cards.length > 0,
  hasQuestions: !!cur.value?.questions,
  stale: stale.value,
  canAsk: canAsk.value,
  canQuestion: canQuestion.value,
}));
// aria-busy 바깥에 미리 마운트해 두는 상태 라이브 영역 문구(경과 초는 넣지 않아 1초마다 반복 낭독을 피함)
const liveStatusText = computed(() =>
  doing.value ? loadingMsg.value : listLoading.value ? "분석 목록을 불러오는 중…" : "",
);
const cur = computed<Session | null>(() => cv.analyses.find((s) => s.id === curId.value) ?? null);
const rv = computed(() => doing.value ? live.value.review : cur.value?.review ?? null);
const qs = computed(() => doing.value ? live.value.questions : cur.value?.questions ?? null);
const ev = computed(() => normalizeEvaluation(cur.value?.eval));
const evaluating = ref(false), evalErrorId = ref<string | null>(null);
// 평가 분기: 캔버스 분기의 다음 분기(agent-evaluation.md 2.2). 서버 평가는 결과의 target.label을 쓴다
const nextLabel = computed(() => {
  if (ev.value?.target.label) return ev.value.target.label;
  if (ANALYSIS_SYNC_MODE !== "server") return A.next_quarter.label;
  const i = quarterIndex(cur.value?.quarter);
  return i === undefined ? "다음 분기" : `${((i) % 4) + 1}Q${String(Math.floor(i / 4)).slice(-2)}`;
});
function openCite(c: string) {
  const sid = cur.value?.serverId;
  const analysisId = sid && /^[1-9]\d*$/.test(sid) ? Number(sid) : null;
  emit("cite", c, {
    analysisId,
    asOfDate: cur.value?.asOfDate ?? null,
    quarter: cur.value?.quarter ?? cv.pageQuarter ?? null,
  });
}
// 근거 ID는 화면에 그대로 내지 않고 AI 요약 카드와 같은 출처 태그("KT 공시")로 보인다(#743). 누르면 openCite로 근거로 간다
const citeOf = computed(() => sessionCiteOf(rv.value));
const citeName = (g: SummaryCite[]) => shortCiteName(g[0]);
const always = () => true;  // 분석 근거는 App.focusCite가 캔버스 카드 · 미리보기로 찾아가므로 늘 누를 수 있다
// 세션 = 처음 분석과 그 업데이트 버전들(base로 묶음). 결과는 고치지 않고 버전으로 쌓는다. 목록은 최근에 바뀐 세션이 위
const lineOf = (s: Session) => s.base ?? s.id;
const lines = computed(() => { const m = new Map<string, Session[]>();
  for (const s of cv.analyses) m.set(lineOf(s), [s, ...(m.get(lineOf(s)) ?? [])]);  // analyses는 최신이 앞 → 버전은 오래된 것부터
  return [...m].map(([key, vers]) => ({ key, vers })); });
const curKey = computed(() => cur.value ? lineOf(cur.value) : null);
// 보고 있는 세션을 만든 뒤 캔버스가 바뀌었는지. 바뀌면 업데이트(이 세션을 다시 분석) · 새로 분석하기(새 세션) 중 고름
const stale = computed(() => !doing.value && !!cur.value && cur.value.sig !== cv.sig);
// 낡음 배너: 캔버스 변경 · 분석 중단 · 결과와 지금 페이지의 기준 시점(분기) 차이(#617). 하나의 배너에 다시 분석 버튼을 붙인다
const staleText = computed(() => staleNotice({ interrupted: analysisInterrupted.value, stale: stale.value,
  resultQuarter: doing.value ? null : cur.value?.quarter && displayQuarter(cur.value.quarter), pageQuarter: displayQuarter(cv.pageQuarter) }));

// 프로세스 바: 검토 → 질문이 한 줄로 끝까지 채워짐. 평가는 다음 분기 자료가 들어와야 하는 별도 단계(점선 뒤)라 바가 중간에 멈추지 않음
const st = (k: Step) => k === "eval" ? (ev.value && !doing.value ? "done" : "wait")
  : doing.value === k ? "doing" : doing.value === "questions" && k === "review" ? "done" : doing.value ? "wait"
  : k === "questions" ? (cur.value?.questions ? "done" : "wait") : cur.value ? "done" : "wait";
const fill = computed(() => st("questions") === "done" ? 100 : st("questions") === "doing" ? 50 : 0);  // 검토 → 질문 구간

const tick = () => new Promise((ok) => setTimeout(ok, 600));  // ponytail: 목업 AI는 즉시 끝나 진행이 안 보여 단계마다 짧게 쉼. LLM 연결 뒤 삭제
let mounted = true;
let activeController: AbortController | null = null;
let elapsedTimer: number | null = null;
function stopElapsed() {
  if (elapsedTimer !== null) { clearInterval(elapsedTimer); elapsedTimer = null; }
}
function abortActive() { activeController?.abort(); activeController = null; }
onUnmounted(() => { mounted = false; stopElapsed(); abortActive(); cv.analyzing = false; });
// 검토 · 질문이 진행 중이면 헤더 분석하기를 막고, 경과 시간을 1초마다 갱신한다(#220, #495)
watch(doing, (d) => {
  cv.analyzing = !!d;
  stopElapsed();
  if (d) {
    elapsedSec.value = 0;
    const startedAt = Date.now();
    elapsedTimer = window.setInterval(() => {
      elapsedSec.value = Math.floor((Date.now() - startedAt) / 1000);
    }, 1000);
  } else {
    jobStatus.value = null;
    elapsedSec.value = 0;
  }
});
function retryFailed() {
  const failed = lastFailedAction.value;
  if (!failed || !retryState.value.enabled) return;
  if (failed.kind === "questions") void ask(failed.resume);
  else void start(failed.mode, failed.userInput, failed.resume);
}
// mode new: 새 세션. update: 보고 있는 세션의 새 버전(이전 버전과 그 평가는 그대로 남음, 새 버전은 평가 대기)
// 서버 분석 모드에서 이 화면의 분석하기 · 업데이트 · 새로 분석하기는 검토 기준 입력창을 먼저 띄운다. 업데이트는 그 세션의 기준을 채워 둔다
const critFor = ref<{ mode: "new" | "update"; initial: string } | null>(null);
function begin(mode: "new" | "update") {
  if (!cv.cards.length || doing.value || evaluating.value) return;
  if (ANALYSIS_SYNC_MODE !== "server") { void start(mode); return; }
  critFor.value = { mode, initial: mode === "update" ? cur.value?.userInput ?? "" : "" };
}
function onCriteria(text: string) { const m = critFor.value?.mode ?? "new"; critFor.value = null; void start(m, text); }
async function start(mode: "new" | "update" = "new", userInput = "", resume?: ReviewResume) {
  if ((!resume && !cv.cards.length) || doing.value || evaluating.value) return;
  const target = mode === "update" ? cur.value : null;
  const targetSessionId = target?.id ?? null;
  const sid = cv.sessionId;
  analysisInterrupted.value = false;
  actionError.value = "";
  lastFailedAction.value = null;
  jobStatus.value = null;
  live.value = { review: null, questions: null }; doing.value = "review"; part.value = "review";
  if (!resume) {
    const flushed = await cv.flush();
    if (!mounted || sid !== cv.sessionId) { doing.value = null; return; }
    if (!flushed) { doing.value = null; return; }  // 보내지 못한 조작이 남으면 sig를 기록하지 않고 멈춤 (안내는 cv.error)
  }
  const sig = resume?.sig ?? cv.sig;
  const cardsCount = resume?.cards ?? cv.cards.length;
  const quarter = resume?.quarter ?? cv.pageQuarter;
  const baseLine = resume ? resume.base : target ? lineOf(target) : undefined;
  const staleRun = () => {
    const sameSession = mounted && sid === cv.sessionId;
    if (sameSession && sig === cv.sig && quarter === cv.pageQuarter) return false;
    analysisInterrupted.value = sameSession;
    doing.value = null;
    return true;
  };
  if (ANALYSIS_SYNC_MODE === "server") {
    abortActive();
    const controller = activeController = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), SERVER_JOB_TIMEOUT_MS);
    let startedJob: ReviewResume | undefined = resume;
    try {
      if (!startedJob) {
        const created = await startAnalysis(cv.canvasId, { userInput }, controller.signal);
        startedJob = {
          jobId: created.jobId,
          analysisId: created.analysisId,
          jobDone: false,
          sig,
          cards: cardsCount,
          quarter,
          base: baseLine,
        };
      }
      if (!startedJob.jobDone) {
        const job = await waitJob(startedJob.jobId, controller.signal, (j) => {
          if (mounted) jobStatus.value = j.status === "QUEUED" || j.status === "RUNNING" ? j.status : null;
        });
        if (job.status === "FAILED") {
          startedJob = undefined;
          throw new Error(job.errorMessage || "검토를 완료하지 못했습니다.");
        }
        startedJob = { ...startedJob, jobDone: true };
      }
      const res = await getAnalysis(startedJob.analysisId, controller.signal);
      if (!res.review) throw new Error("서버에서 검토 결과를 받지 못했습니다.");
      const review = normalizeReview(res.review);  // 서버 결과에 빠진 필드를 채워 화면이 멈추지 않게(#220)
      // 서버 결과는 요청 시점 스냅샷 기준이라 대기 중 캔버스가 바뀌어도 버리지 않는다(낡음 표시는 stale 배너)
      if (!mounted || sid !== cv.sessionId) { doing.value = null; return; }
      live.value.review = review;
      const s: Session = {
        id: "a" + String(res.id),
        serverId: String(res.id),
        asOfDate: res.asOfDate,
        base: startedJob.base,
        at: res.createdAt || new Date().toISOString(),
        sig: startedJob.sig,
        cards: startedJob.cards,
        quarter: res.asOfDate ? quarterOfAsOf(res.asOfDate) : startedJob.quarter,
        review,
        questions: null,
        assume: res.assumptions ?? [],
        eval: normalizeEvaluation(res.evaluation),
        userInput: res.userInput?.trim() || undefined,
        by: cv.user?.name ?? "나",  // 서버 목록과 같게 만든 사람 표시(#220)
      };
      cv.pushAnalysis(s);
      curId.value = s.id; doing.value = null;
    } catch (e) {
      if (mounted) {
        doing.value = null;
        actionError.value = predictionErrorMessage(e);
        lastFailedAction.value = { kind: "review", mode, userInput, sessionId: targetSessionId, resume: startedJob };
      }
    } finally {
      clearTimeout(timer);
      if (activeController === controller) activeController = null;
    }
    return;
  }
  try {
    await tick();
    if (staleRun()) return;
    const tableIds = [...new Set(cv.cards.filter((c) => c.kind === "table").map((c) => c.tableId))];
    const missingTableIds: string[] = [];
    if (tableIds.length) {
      const settled = await Promise.allSettled(tableIds.map((id) => api.table(id)));
      if (staleRun()) return;
      for (let i = 0; i < settled.length; i++) {
        const res = settled[i];
        if (res.status === "rejected") {
          if (isTableMissingError(res.reason) || api.tableStatus(tableIds[i]) === "missing") {
            missingTableIds.push(tableIds[i]);
          } else {
            throw res.reason;
          }
        }
      }
    }
    const evs = await api.evidence(sid, quarterIndex(quarter));
    if (staleRun()) return;
    const tags: Record<string, string[]> = {};
    for (const { card_id, tag } of evs) {
      const cardTags = tags[card_id] ??= [];
      if (!cardTags.includes(tag)) cardTags.push(tag);
    }
    const r = await makeReview(A, { canvas: cv.canvasName, quarter, cards: cv.cards, links: cv.links, memos: cv.memos, notes: cv.notes,
      sessionId: sid, title: cv.cardTitle, ev: evs, tags });
    if (staleRun()) return;
    live.value.review = r;
    // 질문은 만들지 않고 검토 화면에 머문다. 질문은 사용자가 질문하기를 누를 때 (ask)
    const s: Session = { id: "a" + Date.now().toString(36), base: target ? lineOf(target) : undefined, at: new Date().toISOString(), sig, cards: cv.cards.length, quarter,
      review: r, questions: null, assume: makeAssumptions(A, evs), eval: null };
    if (staleRun()) return;
    cv.pushAnalysis(s);
    curId.value = s.id; doing.value = null;
    if (missingTableIds.length) {
      actionError.value = `원본이 사라진 공시 표 ${missingTableIds.length}건은 제외하고 검토했습니다.`;
    }
  } catch (e) {
    if (mounted) {
      doing.value = null;
      actionError.value = e instanceof Error && e.message ? e.message : "공시 표를 불러오지 못해 검토를 완료하지 못했습니다.";
      lastFailedAction.value = { kind: "review", mode, userInput, sessionId: targetSessionId };
    }
  }
}
// 질문하기: 근거 충분 판정을 받은 주장의 근거만 컨텍스트로 질문을 만들어 보고 있는 세션에 붙인다
const canAsk = computed(() => !!rv.value?.claims.some((c) => c.verdict === "충분" && c.evidence.length));
// 질문 생성은 소유자 · 편집 권한만(#220, 서버도 보기 권한이면 403 K002). 보기 권한이면 버튼을 막고 이유를 보인다
const canQuestion = computed(() => cv.canEdit);
async function ask(resume?: QuestionsResume) {
  const s = cur.value;
  if (!s || s.questions || (!resume && stale.value) || doing.value || evaluating.value || !canAsk.value || !canQuestion.value) return;
  const sid = cv.sessionId;
  actionError.value = "";
  lastFailedAction.value = null;
  jobStatus.value = null;
  live.value = { review: s.review, questions: null }; doing.value = "questions"; part.value = "questions";
  const staleAsk = () => {
    const sameSession = mounted && sid === cv.sessionId;
    if (sameSession && s.sig === cv.sig) return false;
    analysisInterrupted.value = sameSession;
    doing.value = null;
    part.value = "review";
    return true;
  };
  if (ANALYSIS_SYNC_MODE === "server" && s.serverId) {
    abortActive();
    const controller = activeController = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), SERVER_JOB_TIMEOUT_MS);
    let startedJob: QuestionsResume | undefined = resume;
    try {
      if (!startedJob) {
        const created = await startPrediction(s.serverId, controller.signal);
        startedJob = { jobId: created.jobId, jobDone: false };
      }
      if (!startedJob.jobDone) {
        const job = await waitJob(startedJob.jobId, controller.signal, (j) => {
          if (mounted) jobStatus.value = j.status === "QUEUED" || j.status === "RUNNING" ? j.status : null;
        });
        if (job.status === "FAILED") {
          startedJob = undefined;
          throw new Error(job.errorMessage || "질문을 만들지 못했습니다.");
        }
        startedJob = { ...startedJob, jobDone: true };
      }
      const updated = await getAnalysis(s.serverId, controller.signal);
      const parsed = normalizePredictionResult(updated);
      // 서버에 이미 저장된 질문이므로 캔버스 변경(sig)으로 버리지 않는다. 버리면 재시도가 같은 분석에 중복 요청이 된다
      if (!mounted || sid !== cv.sessionId) { doing.value = null; return; }
      cv.attachQuestions(s.id, parsed.questions, {
        report: parsed.report,
        assume: parsed.assumptions ?? s.assume,
        missingInputs: updated.missingInputs ?? undefined,  // 서버는 최상위 missingInputs만 내린다(#219)
      });
      doing.value = null;
    } catch (e) {
      if (mounted) {
        doing.value = null;
        part.value = "review";
        actionError.value = predictionErrorMessage(e);
        lastFailedAction.value = { kind: "questions", sessionId: s.id, resume: startedJob };
      }
    } finally {
      clearTimeout(timer);
      if (activeController === controller) activeController = null;
    }
    return;
  }
  await tick();
  // 기다리는 동안 캔버스 · 세션이 바뀌면 이 검토와 맞지 않는 근거가 섞이므로 멈춤
  if (staleAsk()) return;
  const evs = await api.evidence(sid, quarterIndex(s.quarter));
  // VITE_PREDICTION_URL이 있으면 예측 브리지(정식 PREDICTION 결과 스키마)로 리포트와 질문을 만든다
  if (PREDICTION_URL) {
    abortActive();
    const controller = activeController = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), PREDICTION_TIMEOUT_MS);
    try {
      const res = await fetch(PREDICTION_URL, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ quarter: s.quarter, review: s.review, evidence: evs }),
        signal: controller.signal,
      });
      const raw = await res.json().catch(() => null);
      if (!res.ok) throw new Error(raw?.error ?? raw?.message ?? (res.statusText || `HTTP ${res.status}`));
      const parsed = normalizePredictionResult(raw);
      if (staleAsk()) return;
      cv.attachQuestions(s.id, parsed.questions, {
        report: parsed.report,
        assume: parsed.assumptions ?? s.assume,
        missingInputs: parsed.missingInputs,
      });
      doing.value = null;
    } catch (e) {
      // 실패하면 세션에 붙이지 않고 검토 화면으로 돌아간다(다시 질문하기 가능)
      if (mounted) {
        doing.value = null;
        part.value = "review";
        actionError.value = `질문 브리지 실패: ${predictionErrorMessage(e)}`;
        lastFailedAction.value = { kind: "questions", sessionId: s.id };
      }
    } finally {
      clearTimeout(timer);
      if (activeController === controller) activeController = null;
    }
    return;
  }
  const q = makeQuestions(A, askContext(s.review, evs));
  if (staleAsk()) return;
  cv.attachQuestions(s.id, q);
  doing.value = null;
}
// 서버 분석 모드: 목록은 캔버스를 다 연 뒤 store가 읽는다(cv.loadServerAnalyses, #220). 캔버스를 바꾸면 화면이 다시 만들어지고 다시 읽는다
const serverList = ANALYSIS_SYNC_MODE === "server";
const serverEval = EVALUATION_SYNC_MODE === "server";
// 서버 목록을 아직 다 읽지 않음(캔버스 열기 중이거나 목록 요청 중). 이때 "아직 분석하지 않았습니다" 빈 화면이 잠깐 보이지 않게 한다
// 캔버스 열기가 실패하면(cv.error) 다 열린 캔버스가 없어도 불러오는 중으로 두지 않는다
const listLoading = computed(() => serverList && !cv.analyses.length && (cv.analysesLoading || (cv.openedCanvasId !== cv.canvasId && !cv.error)));
// 헤더 분석하기: 누를 때마다 새 분석. 지난 결과는 분석 탭에서 봄(#220)
watch(() => props.run.n, (n, o) => { if (n && n !== o) void start("new", props.run.userInput); }, { immediate: true });
watch(() => cv.analyses, (xs) => { if (!xs.some((s) => s.id === curId.value)) curId.value = xs[0]?.id ?? null; });
// 캔버스 지적 라벨을 누르고 넘어오면 검토의 그 카드 항목으로
watch(() => props.flag?.n, async () => {
  if (!props.flag) return;
  part.value = "review"; curId.value = cv.analyses[0]?.id ?? null;
  await nextTick();
  const el = document.querySelector(`.aview [data-card="${props.flag.id}"]`) as HTMLElement | null;
  el?.scrollIntoView({ block: "center", behavior: "smooth" });  // 이동만, 강조 표시 없음
}, { immediate: true });
// 지우기 = 내 목록에서 숨김 (결과는 저장소에 남음)
function delSession(key: string) {
  if (!confirm(serverList
    ? "이 분석을 내 목록에서 숨길까요? 서버의 분석 결과는 지워지지 않고, 이 캔버스의 다른 권한자에게는 계속 보입니다."
    : "이 분석을 목록에서 지울까요?")) return;
  const was = curKey.value === key;
  cv.hideAnalysis(key);
  if (was) { curId.value = cv.analyses[0]?.id ?? null; part.value = "review"; }
}
function applyNext() { if (cur.value?.questions) { cv.attachEval(cur.value.id, evaluate(A, cur.value.questions, cur.value.assume)); part.value = "eval"; } }
// 서버 평가: 다음 분기 실적과 그 기간의 애널리스트 리포트로 이 세션의 질문·가정을 대조한다. 결과는 쌓이고 가장 최근 것을 보여 준다
async function runEvaluation() {
  const s = cur.value;
  if (!serverEval || !s?.questions || !s.serverId || evaluating.value || doing.value) return;
  const sid = cv.sessionId;
  abortActive();
  const controller = activeController = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), SERVER_JOB_TIMEOUT_MS);
  evaluating.value = true; actionError.value = ""; evalErrorId.value = null; lastFailedAction.value = null;
  try {
    const { jobId } = await startEvaluation(s.serverId, controller.signal);
    const job = await waitJob(jobId, controller.signal);
    if (job.status === "FAILED") throw new Error(job.errorMessage || "평가 결과를 만들지 못했습니다.");
    const updated = await getAnalysis(s.serverId, controller.signal);
    const result = normalizeEvaluation(updated.evaluation);
    if (!result) throw new Error("서버에서 평가 결과를 받지 못했습니다.");
    if (!mounted || sid !== cv.sessionId) return;
    cv.attachEval(s.id, result);
  } catch (e) {
    if (mounted) { actionError.value = evaluationErrorMessage(e); evalErrorId.value = s.id; }
  } finally {
    clearTimeout(timer);
    if (activeController === controller) activeController = null;
    evaluating.value = false;
  }
}
const evalLabel = (iso: string) => iso ? iso.replaceAll("-", ".") : "발행일 미상";

// ---------- 보기 도우미 ----------
const when = (iso: string) => new Date(iso).toLocaleString("ko-KR", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });
const day = (iso?: string) => (iso ? new Date(iso) : new Date()).toLocaleDateString("sv-SE");
const VCLS: Record<string, string> = { 충분: "ok", 보통: "mid", 부족: "bad" };
const cnt = (v: string) => rv.value?.claims.filter((c) => c.verdict === v).length ?? 0;
// 총평 표: 주장 출처별(메모 · IR · 뉴스 …) 주장 수와 판정
const bySource = computed(() => { const m = new Map<string, number[]>();
  for (const c of rv.value?.claims ?? []) { const r = m.get(c.source) ?? [0, 0, 0, 0]; r[0]++; r[c.verdict === "충분" ? 1 : c.verdict === "보통" ? 2 : 3]++; m.set(c.source, r); }
  return [...m]; });
// 카드 이름: 화면 지적 표와 Markdown 내보내기가 함께 쓴다. 카드 ID는 화면 글자로 내지 않는다(#743)
const cardName = (id: string) => (cv.cards.some((c) => c.id === id) ? cv.cardTitle(id) : "삭제된 카드");
const findingsByCard = computed(() => {
  const m = new Map<string, { id: string; title: string; items: Review["findings"] }>();
  for (const f of rv.value?.findings ?? []) { if (!m.has(f.cardId)) m.set(f.cardId, { id: f.cardId, title: cardName(f.cardId), items: [] }); m.get(f.cardId)!.items.push(f); }
  return [...m.values()];
});
const needs = computed(() => [...new Set((rv.value?.claims ?? []).filter((c) => c.need && c.verdict !== "충분").map((c) => c.need!))]);
const newsOf = (id: string) => api.docs.get(id);
const sortedQs = computed(() => sortQuestions(qs.value ?? []));
const missingNote = computed(() => formatMissingInputs(cur.value?.missingInputs));
const hasReportSummary = computed(() => {
  const rep = cur.value?.report;
  return !!rep && (!!rep.summary?.trim() || !!rep.title?.trim() || !!rep.sections?.length);
});
const fmtNum = (v: number) => (Number.isFinite(v) ? v.toLocaleString("ko-KR", { maximumFractionDigits: 1 }) : "—");
// ---------- 내보내기 팝업: 캔버스 정리 글을 프롬프트로 복사 / Markdown 파일 ----------
const fileName = (what: string) => `${cv.canvasName}_${what}_${day().replace(/-/g, "")}.md`.replace(/[\\/:*?"<>|]/g, "_");
function download(name: string, text: string) {
  const a = document.createElement("a");
  const url = URL.createObjectURL(new Blob([text], { type: "text/markdown;charset=utf-8" }));
  a.href = url; a.download = name; a.click();
  // 누르자마자 주소를 지우면 Safari가 내려받기를 시작하지 못한다(#981). 내려받기가 시작된 뒤에 지운다
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
// 위 전환: 프롬프트로 추출(주장 · 근거 컨텍스트를 LLM에 물을 프롬프트, 복사) / Markdown으로 내보내기(검토 → 질문 → 평가 한 파일)
const xmode = ref<"prompt" | "md">("prompt"), copied = ref(false);
const xtext = computed(() => !rv.value ? "" : xmode.value === "prompt"
  ? claimPrompt(A, rv.value, cv.canvasName, cur.value?.quarter ?? cv.pageQuarter)
  : cur.value ? analysisMd(A, cur.value, cv.canvasName, location.href.split("#")[0] + routeHref({ canvasId: cv.canvasId, view: "canvas", homePage: "pages" }), cardName) : "");
async function copyX() { try { await navigator.clipboard.writeText(xtext.value); copied.value = true; setTimeout(() => (copied.value = false), 1500); } catch { /* 권한 없음 */ } }
</script>

<template>
  <div class="aview">
    <!-- 왼쪽: 분석 세션 목록 (접기 버튼은 안에) -->
    <aside v-if="alOpen" class="alist" aria-label="분석 세션">
      <div class="alh"><b>분석 세션 <small>{{ lines.length }}</small></b>
        <button class="pclose" data-tip="세션 목록 접기" aria-label="세션 목록 접기" @click="alOpen = false"><svg viewBox="0 0 20 20" aria-hidden="true"><rect x="2.5" y="3.5" width="15" height="13" rx="2" /><path d="M7.5 3.5v13" /></svg></button></div>
      <AnalysisSkeleton v-if="!cv.analyses.length && listLoading" mode="list-sidebar" />
      <p v-else-if="!cv.analyses.length" class="none">아직 분석하지 않았습니다.</p>
      <div v-for="(ln, i) in lines" :key="ln.key" class="arow">
      <button class="ai" :aria-current="ln.key === curKey && !doing ? 'true' : undefined" :disabled="!!doing" @click="curId = ln.vers[ln.vers.length - 1].id; part = 'review'">
        <b>{{ i === 0 ? "최신 분석" : `분석 ${lines.length - i}` }}<span v-if="ln.vers.length > 1" class="ver">v{{ ln.vers.length }}</span><span v-if="ln.vers[ln.vers.length - 1].sig !== cv.sig" class="old">이전 캔버스</span></b>
        <small>{{ when(ln.vers[ln.vers.length - 1].at) }}<template v-if="ln.vers[ln.vers.length - 1].by"> · {{ ln.vers[ln.vers.length - 1].by }}</template></small>
        <span class="st" :data-v="ln.vers[ln.vers.length - 1].review.overall.verdict">근거 {{ ln.vers[ln.vers.length - 1].review.overall.verdict }}</span><span v-if="!ln.vers[ln.vers.length - 1].questions" class="st" data-v="wait">질문 대기</span><span v-else class="st" :data-v="ln.vers[ln.vers.length - 1].eval ? 'done' : 'wait'">{{ ln.vers[ln.vers.length - 1].eval ? "평가 완료" : "평가 대기" }}</span>
      </button>
      <div v-if="ln.vers.length > 1 && ln.key === curKey" class="vers" role="tablist" aria-label="버전">
        <button v-for="(v, k) in ln.vers" :key="v.id" role="tab" :aria-selected="v.id === curId" :title="when(v.at)" :disabled="!!doing" @click="curId = v.id; part = 'review'">v{{ k + 1 }}</button></div>
      <button class="adel" data-tip="분석 지우기" aria-label="분석 지우기" :disabled="!!doing" @click="delSession(ln.key)"><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M4 6h12M8 6V4.5h4V6M6 6l.7 9.5h6.6L14 6" /></svg></button>
      </div>
      <p v-if="serverList && cv.analysesPending" class="none">검토 중인 분석 {{ cv.analysesPending }}건은 끝나면 목록에 나타납니다.</p>
      <p v-if="serverList && cv.analysesError" class="none" role="alert">{{ cv.analysesError }}</p>
      <p class="own">{{ serverList ? "이 캔버스를 볼 수 있는 사람 모두가 분석 결과를 봅니다." : "분석 결과는 요청한 본인만 봅니다." }}</p>
    </aside>
    <button v-else class="float fl" data-tip="세션 목록 보기" aria-label="세션 목록 보기" @click="alOpen = true">
      <svg viewBox="0 0 20 20" aria-hidden="true"><rect x="2.5" y="3.5" width="15" height="13" rx="2" /><path d="M7.5 3.5v13" /></svg></button>

    <main class="abody">
      <p class="sr" role="status" aria-live="polite" aria-atomic="true">{{ liveStatusText }}</p>
      <NoticeBanner v-if="staleText" variant="bar" tone="warn">
        {{ staleText }}
        <template #actions>
          <button v-if="cur" type="button" class="btn line sm" data-tip="이 세션을 지금 캔버스로 다시 분석" @click="begin('update')">업데이트</button>
          <button type="button" class="btn fill sm" :disabled="!cv.cards.length" data-tip="새 세션으로 분석" @click="begin('new')">새로 분석하기</button>
        </template>
        <template #sub>{{ EXTERNAL_AI_ANALYZE_NOTICE }}</template>
      </NoticeBanner>
      <NoticeBanner v-if="visibleActionError" variant="bar" tone="error" dismissible @dismiss="actionError = ''; lastFailedAction = null">
        {{ visibleActionError }}
        <template v-if="canRetryFailed && lastFailedAction" #actions>
          <button type="button" class="btn fill sm" :disabled="!retryState.enabled" @click="retryFailed">
            {{ lastFailedAction.kind === "questions" ? "다시 질문하기" : "다시 시도" }}
          </button>
        </template>
        <template v-if="retryState.reason" #sub>{{ retryState.reason }}</template>
      </NoticeBanner>

      <AnalysisSkeleton v-if="!cur && !doing && listLoading" mode="list-body" />
      <div v-else-if="!cur && !doing" class="aempty">
        <h2>캔버스를 분석합니다</h2>
        <p>AI가 캔버스의 근거를 검토합니다(주장 · 근거 충분/부족 · 인사이트). 검토 뒤 질문하기를 누르면 근거가 충분한 주장으로 애널리스트가 던질 질문을 예측합니다.<br>평가는 다음 분기 자료가 올라오면 진행합니다.</p>
        <button class="big" :disabled="!cv.cards.length" @click="begin('new')">분석하기</button>
        <small v-if="!cv.cards.length">캔버스에 근거 카드를 먼저 올리세요.</small>
        <p class="ai-notice" role="note">{{ EXTERNAL_AI_ANALYZE_NOTICE }}</p>
      </div>

      <template v-else>
        <!-- 위: 프로세스 바(검토 ─ 질문 ┄ 평가) + 내보내기 -->
        <div class="atop">
          <!-- 검토 ─ 질문(실선, 진행만큼 채움) ┄ 평가(다음 분기 자료 전까지 점선, 평가 뒤 실선) -->
          <div class="steps" role="tablist" aria-label="분석 단계">
            <span class="seg1" aria-hidden="true"><i :style="{ width: fill + '%' }" /></span>
            <span class="seg2" :class="{ on: !!ev && !doing }" aria-hidden="true" />
            <button role="tab" :aria-selected="part === 'review'" :data-st="st('review')" :disabled="!rv" @click="part = 'review'">
              <span class="dot">{{ st("review") === "done" ? "✓" : 1 }}</span><span class="nm">검토</span><small v-if="st('review') === 'doing'">진행 중</small></button>
            <button role="tab" :aria-selected="part === 'questions'" :data-st="st('questions')" :disabled="!qs" @click="part = 'questions'">
              <span class="dot">{{ st("questions") === "done" ? "✓" : 2 }}</span><span class="nm">질문</span><small v-if="st('questions') === 'doing'">진행 중</small></button>
            <button class="evstep" role="tab" :aria-selected="part === 'eval'" :data-st="st('eval')" :disabled="!cur?.questions || !!doing" @click="part = 'eval'">
              <span class="dot">{{ st("eval") === "done" ? "✓" : 3 }}</span><span class="nm">평가</span></button>
          </div>
          <div class="atop-acts">
            <button class="exp" :disabled="!rv" @click="exportOpen = true">
              <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 3v10M6 9l4 4 4-4M4 16h12" /></svg>내보내기</button>
            <button v-if="part === 'review' && cur && !doing" class="btn fill" :disabled="!cur.questions && (!canAsk || stale || !canQuestion)"
              :data-tip="!cur.questions && !canQuestion ? '편집 권한이 있어야 질문을 만들 수 있어요' : undefined" @click="cur.questions ? (part = 'questions') : ask()">질문하기</button>
            <button v-else-if="part === 'questions' && cur?.questions && !doing" class="btn fill" @click="part = 'eval'">평가하기</button>
          </div>
        </div>

        <div class="rep">

          <!-- 검토 -->
          <article v-if="part === 'review'" class="doc">
            <div class="dtop">
              <h1 class="qtitle">검토 내역</h1>
              <div class="meta">
                <span class="when">기준 시점 {{ displayQuarter(cur?.quarter ?? cv.pageQuarter) }} · 작성 일자 {{ day(cur?.at) }}</span>
              </div>
              <p v-if="cur?.userInput && !doing" class="crit-used"><b>검토 기준</b>{{ cur.userInput }}</p>
              <p v-if="cur && !doing && !cur.questions && canAsk && !canQuestion" class="cap">질문하기는 편집 권한이 있어야 해요. 이 캔버스는 보기 권한이라 검토 결과만 볼 수 있어요.</p>
              <p v-if="cur && !doing && !cur.questions && !canAsk" class="cap">근거가 충분한 주장이 없어 질문을 만들 수 없어요. 아래 ‘보완하면 좋을 근거’를 참고해 근거를 채운 뒤 다시 분석하세요.</p>
              <p v-if="cur && !doing && !cur.questions && canAsk && canQuestion" class="ai-notice" role="note">{{ EXTERNAL_AI_ANALYZE_NOTICE }}</p>
            </div>
            <AnalysisSkeleton v-if="!rv" mode="review" :message="loadingMsg" :elapsed-sec="elapsedSec" />
            <template v-else>
              <h2 id="r1">1. 총평</h2>
              <p>{{ rv.overall.text }}<template v-if="findingsByCard.length"> 캔버스 카드 {{ findingsByCard.length }}장에 고칠 점을 표시했어요.</template></p>
              <div class="tbl"><table><thead><tr><th>주장 출처</th><th class="n">주장</th><th class="n">근거 충분</th><th class="n">보통</th><th class="n">근거 부족</th></tr></thead>
                <tbody><tr v-for="[k, r] in bySource" :key="k"><td>{{ k }}</td><td class="n">{{ r[0] }}</td><td class="n">{{ r[1] }}</td><td class="n">{{ r[2] }}</td><td class="n" :class="{ 'st-bad': r[3] }">{{ r[3] }}</td></tr>
                  <tr class="sum"><td>합계</td><td class="n">{{ rv.claims.length }}</td><td class="n">{{ cnt("충분") }}</td><td class="n">{{ cnt("보통") }}</td><td class="n" :class="{ 'st-bad': cnt('부족') }">{{ cnt("부족") }}</td></tr></tbody></table></div>

              <h2 id="r2">2. 근거 검토</h2>
              <!-- 지적이 있으면 먼저 표로 -->
              <div v-if="rv.findings.length" class="tbl"><table><thead><tr><th>카드</th><th>지적</th><th /></tr></thead>
                <tbody><tr v-for="g in findingsByCard" :key="g.id" :data-card="g.id"><td>{{ g.title }}</td><td><span v-for="(f, i) in g.items" :key="i" class="tag" :class="f.level === 'warn' ? 'mid' : 'bad'">{{ f.text }}</span></td>
                  <td class="n"><button class="link" @click="emit('card', g.id)">캔버스에서 보기</button></td></tr></tbody></table></div>
              <p v-if="!rv.claims.length" class="none">검토할 주장이 없어요. 의견 메모나 IR · 뉴스 카드를 올리면 주장으로 검토해요.</p>
              <section v-for="c in rv.claims" :key="c.id" class="cbox" :data-card="c.cardId">
                <header><b>{{ c.from }}</b><span class="tag" :class="VCLS[c.verdict]">근거 {{ c.verdict }}</span>
                  <span v-for="f in (rv.findings.filter((x) => x.cardId === c.cardId && x.text !== '근거 부족'))" :key="f.text" class="tag" :class="f.level === 'warn' ? 'mid' : 'bad'">{{ f.text }}</span>
                  <button v-if="c.cardId" class="srcbox" @click="emit('card', c.cardId)">캔버스에서 보기</button></header>
                <p class="ctext">{{ c.text }}</p>
                <div class="blk"><div class="lab">근거별 평가</div>
                  <div v-if="c.evidence.length" class="evl">
                    <div v-for="e in c.evidence" :key="e.cite"><span class="el"><b>{{ e.label }}</b><small :class="{ okf: e.ok }">{{ e.fit ?? "" }}</small></span>
                      <span><SummaryCiteChips :cites="[citeOf(e.cite)]" :alive="always" :name="citeName" @focus="(x) => openCite(x.cite)" /></span></div></div>
                  <p v-else class="none">캔버스에 이 주장을 받칠 근거가 없어요</p></div>
                <div v-if="c.need" class="aip"><div class="ai-lab">{{ c.verdict === "부족" ? "부족한 근거" : "보완하면 좋을 근거" }} · AI 판단</div><p>{{ c.need }}</p></div>
              </section>

              <h2 id="r3">3. AI 인사이트</h2>
              <p v-if="!rv.insights.length" class="none">캔버스 근거와 맞는 인사이트가 없어요.</p>
              <section v-for="i in rv.insights" :key="i.id" class="ins">
                <h3>{{ i.title }}</h3>
                <div class="blk"><div class="lab">사실 · 공시 · 계산</div>
                  <ul class="facts"><li v-for="(f, k) in i.facts" :key="k">{{ f.text }} <SummaryCiteChips v-if="f.cite" :cites="[citeOf(f.cite)]" :alive="always" :name="citeName" @focus="(x) => openCite(x.cite)" /></li></ul></div>
                <div v-if="i.ai" class="aip"><div class="ai-lab">AI 해석</div><p>{{ i.ai }}</p>
                  <div v-if="i.news.length" class="srcs"><template v-for="n in i.news" :key="n"><a v-if="newsOf(n)" :href="newsOf(n)!.url || undefined" target="_blank" rel="noopener">{{ newsOf(n)!.publisher }} · {{ docTitle(newsOf(n)!) }}</a></template></div></div>
              </section>

              <h2 id="r4">4. 보완하면 좋을 근거</h2>
              <ol v-if="needs.length" class="fix"><li v-for="n in needs" :key="n">{{ n }}</li></ol>
              <p v-else class="none">모든 주장에 근거가 충분해요.</p>
            </template>
          </article>

          <!-- 애널리스트 리포트 · 예상 질문 보고서 -->
          <article v-else-if="part === 'questions'" class="doc">
            <div class="dtop">
              <h1 class="qtitle" :title="cur?.report?.title?.trim() || '애널리스트 질문'">{{ cur?.report?.title?.trim() || "애널리스트 질문" }}</h1>
              <div class="meta">
                <span class="when">기준 시점 {{ displayQuarter(cur?.quarter ?? cv.pageQuarter) }} · 작성 일자 {{ day(cur?.at) }}</span>
              </div>
            </div>
            <AnalysisSkeleton v-if="!qs" mode="questions" :message="loadingMsg" :elapsed-sec="elapsedSec" />
            <template v-else>
              <!-- 투자 요지 -->
              <section v-if="hasReportSummary" class="blk">
                <h2>투자 요지</h2>
                <p>{{ cur?.report?.summary?.trim() || "근거가 확인된 투자 요지가 없어 핵심 쟁점과 예상 질문 중심으로 정리했어요." }}</p>
              </section>

              <!-- 기준 재무 요약 표 -->
              <template v-if="cur?.assume?.length">
                <h2>기준 재무 요약</h2>
                <div class="tbl"><table><thead><tr><th>항목</th><th>기준 분기</th><th class="n">공시 값 (십억원)</th><th>근거</th></tr></thead>
                  <tbody><tr v-for="a in cur.assume" :key="`${a.tag}-${a.cite}`"><td>{{ a.name }}</td><td>{{ displayQuarter(a.period) }}</td>
                    <td class="n">{{ fmtNum(a.value) }}</td>
                    <td><SummaryCiteChips :cites="[citeOf(a.cite)]" :alive="always" :name="citeName" @focus="(x) => openCite(x.cite)" /></td></tr></tbody></table></div>
              </template>

              <!-- 쟁점별 본문과 cite 링크 -->
              <template v-if="cur?.report?.sections?.length">
                <h2>핵심 쟁점</h2>
                <section v-for="(sec, sIdx) in cur.report.sections" :key="`${sec.heading}-${sIdx}`" class="blk">
                  <h3>{{ sec.heading }}</h3>
                  <p>{{ sec.body }}</p>
                  <div v-if="sec.cite.length" class="blk"><div class="lab">근거</div>
                    <p class="sm-chips"><SummaryCiteChips :cites="sec.cite.map(citeOf)" :alive="always" :name="citeName" @focus="(x) => openCite(x.cite)" /></p></div>
                </section>
              </template>

              <!-- 중요도와 애널리스트 관점 중심의 예상 질문 -->
              <h2>예상 질문</h2>
              <p v-if="!sortedQs.length" class="none">질문을 만들 근거가 없어요. 공시 표나 IR 자료를 캔버스에 올리세요.</p>
              <div v-for="(q, idx) in sortedQs" :key="`${q.topic}-${idx}`" class="qa">
                <div class="no"><b>Q{{ idx + 1 }}</b><span class="tag" :class="{ bad: q.level === '높음' }">중요도 {{ q.level }}</span><span class="tag">{{ topicName(A, q) }}</span></div>
                <div class="qt">{{ q.q }}</div>
                <div v-if="q.why" class="blk"><div class="lab">애널리스트 관점</div><p>{{ q.why }}</p></div>
                <div class="blk"><div class="lab">미리 준비할 근거</div>
                  <p v-if="q.cite.length" class="sm-chips"><SummaryCiteChips :cites="q.cite.map(citeOf)" :alive="always" :name="citeName" @focus="(x) => openCite(x.cite)" /></p><p v-else class="none">캔버스에 없어요</p></div>
              </div>

              <!-- 미반영 입력 안내 각주 (내부 신호·기술 경고는 기본 화면에서 숨김) -->
              <p v-if="missingNote" class="cap foot">※ {{ missingNote }} 자료는 이번 분석에 반영되지 않았습니다.</p>
            </template>
          </article>

          <!-- 예측 평가 -->
          <article v-else-if="cur?.questions" class="doc">
            <div class="dtop"><h1>예측 평가</h1><div class="meta"><span>예상 질문 {{ cur.questions.length }}개, 기준 시점 {{ displayQuarter(cur.quarter) }} 이전 자료로 예측 / 비교 대상 {{ displayQuarter(nextLabel) }} 실적 · 리포트<template v-if="ev?.target.from"> ({{ evalLabel(ev.target.from) }} ~ {{ evalLabel(ev.target.asOfDate ?? ev.target.to ?? "") }})</template><template v-else-if="!serverList"> ({{ A.next_quarter.date }} 이후)</template></span></div></div>
            <div v-if="!ev || evaluating" class="ewait">
              <b>{{ evaluating ? "다음 분기 자료를 읽고 평가하는 중이에요" : "다음 분기 자료를 기다리는 중이에요" }}</b>
              <p>{{ displayQuarter(nextLabel) }} 실적과 그 기간에 나온 애널리스트 리포트로 이 세션의 질문 {{ cur.questions.length }}개와 가정 {{ cur.assume.length }}개를 대조해요. 기준 시점 이후 자료는 평가에만 써요.</p>
              <p v-if="serverEval && cur.serverId" class="ai-notice" role="note">{{ EXTERNAL_AI_EVALUATION_NOTICE }}</p>
              <button v-if="serverEval && cur.serverId" class="btn fill" :disabled="evaluating || !!doing" @click="runEvaluation">{{ evaluating ? "평가 중…" : "평가하기" }}</button>
              <button v-else class="btn fill" @click="applyNext">다음 분기 자료 반영 (데모)</button>
            </div>
            <template v-else>
              <h2 id="e1">1. 총평</h2>
              <p>{{ evalSummary(ev) }}<template v-if="ev.precision != null && ev.recall != null"> 정밀도는 {{ ev.precision }}%, 재현율은 {{ ev.recall }}%예요.</template></p>
              <p v-if="ev.issueBasis === 'report' && ev.reports.length" class="cap">애널리스트 리포트 {{ ev.reports.length }}건({{ [...new Set(ev.reports.map((r) => r.broker))].join(", ") }})을 읽고 대조했어요.</p>
              <ul v-if="ev.warnings.length" class="cap"><li v-for="(w, k) in ev.warnings" :key="k">{{ w }}</li></ul>
              <template v-if="ev.issueBasis">
                <h2 id="e2">2. 질문별 판정</h2>
                <div class="tbl"><table><thead><tr><th>예상 질문</th><th>대응한 리포트 쟁점</th><th>판정</th></tr></thead>
                  <tbody><tr v-for="m in ev.matches" :key="m.questionId"><td>{{ m.question }}<div v-if="m.reason" class="cap">{{ m.reason }}</div></td>
                    <td v-if="m.issueId">{{ ev.issues.find((x) => x.id === m.issueId)?.title }}
                      <div class="cap"><template v-for="(r, k) in issueReports(ev, m.issueId)" :key="r.id"><template v-if="k">, </template><a :href="r.url" target="_blank" rel="noopener">{{ r.broker }} · {{ evalLabel(r.publishedDate) }}</a></template></div></td>
                    <td v-else class="cap">없음</td>
                    <td :class="m.verdict === 'hit' ? 'v-hit' : 'v-miss'">{{ m.verdict === "hit" ? "맞힘" : "빗나감" }}</td></tr></tbody></table></div>
                <h2 id="e3">3. 놓친 쟁점</h2>
                <p v-if="!ev.missed.length" class="none">놓친 쟁점이 없어요.</p>
                <div v-else class="tbl"><table><thead><tr><th>리포트 쟁점</th><th>출처</th><th>놓친 이유</th></tr></thead>
                  <tbody><tr v-for="m in ev.missed" :key="m.issueId"><td>{{ ev.issues.find((x) => x.id === m.issueId)?.title }}</td>
                    <td class="cap"><template v-for="(r, k) in issueReports(ev, m.issueId)" :key="r.id"><template v-if="k">, </template><a :href="r.url" target="_blank" rel="noopener">{{ r.broker }} · {{ evalLabel(r.publishedDate) }}</a></template></td>
                    <td>{{ MISSED_KIND[m.kind] }}<div v-if="m.reason && m.reason !== MISSED_KIND[m.kind]" class="cap">{{ m.reason }}</div></td></tr></tbody></table></div>
              </template>
              <h2 :id="ev.issueBasis ? 'e4' : 'e2'">{{ ev.issueBasis ? 4 : 2 }}. 가정과 실적</h2>
              <div v-if="ev.checks.length" class="tbl"><table><thead><tr><th>항목</th><th class="n">기준 분기 값 유지 가정</th><th class="n">{{ displayQuarter(ev.target.label || nextLabel) }} 실적</th><th class="n">차이</th><th>판정</th></tr></thead>
                <tbody><tr v-for="c in ev.checks" :key="c.tag"><td>{{ c.name }}</td><td class="n">{{ c.value.toLocaleString("ko-KR") }}</td><td class="n">{{ c.actual.toLocaleString("ko-KR") }}</td>
                  <td class="n">{{ c.diff > 0 ? "+" : "" }}{{ c.diff.toFixed(1) }}%</td><td :class="c.ok ? 'v-hit' : 'v-miss'">{{ c.ok ? "유지" : "재검토" }}</td></tr></tbody></table></div>
              <p v-else-if="!cur.assume.length" class="none">캔버스에 {{ ev.target.company || A.focus }} 기준 분기 공시값이 근거로 인용되지 않아 가정을 대조하지 않았어요. 손익계산서 표 카드를 캔버스에 두고 검토 근거로 연결하면 대조해요.</p>
              <p v-else class="none">{{ nextLabel }} 실적을 아직 찾지 못해 가정을 대조하지 않았어요.</p>
              <p v-if="serverEval && cur.serverId" class="ai-notice" role="note">{{ EXTERNAL_AI_EVALUATION_NOTICE }}</p>
              <button v-if="serverEval && cur.serverId" class="btn" :disabled="evaluating || !!doing" @click="runEvaluation">다시 평가하기</button>
            </template>
          </article>
        </div>
      </template>
    </main>

    <!-- 내보내기 팝업 -->
    <div v-if="exportOpen && rv" class="scrim top xport-bg" @click.self="exportOpen = false">
      <section class="share xport" role="dialog" aria-modal="true" aria-label="내보내기">
        <header><h2>내보내기</h2><button class="x" aria-label="닫기" @click="exportOpen = false">✕</button></header>
        <div class="xseg" role="tablist" aria-label="내보내기 방식">
          <button role="tab" :aria-selected="xmode === 'prompt'" @click="xmode = 'prompt'">프롬프트로 추출</button>
          <button role="tab" :aria-selected="xmode === 'md'" @click="xmode = 'md'">Markdown으로 내보내기</button>
        </div>
        <pre class="xpre">{{ xtext }}</pre>
        <footer class="xfoot">
          <button v-if="xmode === 'prompt'" class="btn fill" @click="copyX">{{ copied ? "복사했어요" : "프롬프트 복사" }}</button>
          <button v-else class="btn fill" :disabled="!cur" @click="download(fileName('분석'), xtext)">Markdown 내려받기</button>
        </footer>
      </section>
    </div>
    <AnalyzeCriteria v-if="critFor" :initial="critFor.initial" @submit="onCriteria" @cancel="critFor = null" />
  </div>
</template>
