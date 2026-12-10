/**
 * 보고서 생성 요청과 결과 읽기(#832). 서버는 research 보고서 API(api-spec 7.12), 로컬(데모)은 `local/reportMock.ts`의 고정 예시다.
 * 서버 결과(ai-contract 2.21)를 화면 모양(`components/report.ts`)으로 맞추는 곳은 `toReportSession` 하나다.
 */
import type { Direction, Opinion } from "../components/analystView";
import type { BundlePreview } from "../components/reportBundle";
import type { OpinionStatus, ReportBlock, ReportDoc, ReportOpinion, ReportRunView, ReportSession, ReportSessionSummary } from "../components/report";
import { addLocalReport, localReport, localReportDoc, localReportList } from "../local/reportMock";
import { labelProbs } from "./analystView";
import { REPORT_SYNC_MODE, type SyncMode } from "./config";
import { getReport, listReports, startReport, waitJob, type ServerReportResponse, type ServerReportResult } from "./http";

const OPINIONS: readonly Opinion[] = ["BUY", "HOLD", "SELL"];
const DIRECTIONS: readonly Direction[] = ["UP", "KEEP", "DOWN"];
const STATUSES: readonly OpinionStatus[] = ["OK", "FAILED", "NO_DATA_VERSION"];
const BLOCK_TYPES = new Set(["text", "note", "table", "quote", "chart", "calc"]);
const FINISHED = new Set(["SUCCEEDED", "FAILED"]);

export interface ReportOptions { signal?: AbortSignal; onUpdate?: (s: ReportSession) => void; mode?: SyncMode; delayMs?: number }

const str = (v: unknown): string => (typeof v === "string" ? v : "");
/** 빈 글자 · 글자 아닌 값을 뺀 낱말 목록 */
const words = (xs: readonly unknown[] | null | undefined): string[] =>
  (xs ?? []).filter((x): x is string => typeof x === "string" && x.trim().length > 0).map((x) => x.trim());

function toOpinion(o: NonNullable<NonNullable<ServerReportResult["report"]>["opinions"]>[number]): ReportOpinion | null {
  const status = STATUSES.find((s) => s === o.status);
  if (!o.company || !status) return null;
  const p = o.currentPrice;
  return { company: o.company, status, opinion: labelProbs(o.opinion, OPINIONS), targetDirection: labelProbs(o.targetDirection, DIRECTIONS),
    agenda: words(o.agenda), message: o.message ?? null,
    currentPrice: p && typeof p.value === "number" && Number.isFinite(p.value) ? { value: p.value, unit: p.unit || "원", date: p.date ?? null } : null,
    evidenceTypes: words((o.evidenceTypes ?? []).map((e) => e?.name)),
    missingInputs: words(o.missingInputs),
    model: o.model?.name?.trim() || null };
}

function toBlock(b: Record<string, unknown>): ReportBlock | null {
  if (typeof b.id !== "string" || !BLOCK_TYPES.has(str(b.type))) return null;
  return { ...b, id: b.id, type: b.type as ReportBlock["type"] } as ReportBlock;
}

function toDoc(result: ServerReportResult | null, bundleName: string): ReportDoc | null {
  const r = result?.report;
  if (!r) return null;
  return {
    title: r.title ?? "",
    lead: r.lead ?? "",
    bundleName: r.bundle?.name || bundleName,
    quarter: r.quarter ?? "",
    asOfDate: r.asOfDate ?? "",
    sections: (r.sections ?? []).map((s) => ({ heading: s.heading ?? "", blocks: (s.blocks ?? []).flatMap((b) => toBlock(b) ?? []) })),
    notes: (r.notes ?? []).filter((n): n is string => typeof n === "string"),
    opinions: (r.opinions ?? []).flatMap((o) => toOpinion(o) ?? []),
    opinionsSkippedReason: r.opinionsSkippedReason ?? null,
    aiCards: (r.aiCards ?? []).flatMap((c) => (c.cardId && (c.kind === "summary" || c.kind === "analyst_view")
      ? [{ cardId: c.cardId, kind: c.kind, text: c.text ?? "" }] : [])),
    appendix: (r.appendix ?? []).flatMap((a) => (a.cardId ? [{ cardId: a.cardId, kind: a.kind ?? "", label: a.label ?? a.cardId, content: a.content ?? {} }] : [])),
    basis: (r.basis ?? []).flatMap((b) => (b.cardId ? [{ cardId: b.cardId, kind: b.kind ?? "", label: b.label ?? b.cardId, usedInBody: !!b.usedInBody }] : [])),
    warnings: (result?.meta?.warnings ?? []).filter((w): w is string => typeof w === "string"),
  };
}

/** 서버 응답을 화면 모양으로 맞춘다. 계약(api-spec 7.12 · ai-contract 2.21)이 바뀌면 여기만 고친다. */
export function toReportSession(r: ServerReportResponse): ReportSession {
  const runs: ReportRunView[] = [...r.runs].sort((a, b) => a.bundleIndex - b.bundleIndex).map((run) => ({
    runId: String(run.runId), jobId: run.jobId, bundleIndex: run.bundleIndex, bundleName: run.bundleName, status: run.status,
    errorMessage: run.status === "FAILED" ? run.errorMessage || "보고서를 만들지 못했습니다. 잠시 뒤 다시 시도하세요." : null,
    doc: run.status === "SUCCEEDED" ? toDoc(run.result, run.bundleName) : null,
  }));
  return { reportId: String(r.reportId), createdAt: r.createdAt, runs };
}

/**
 * 끝나지 않은 실행의 작업을 함께 기다린다. 하나가 끝날 때마다 보고서를 다시 읽어 알린다.
 * 두 작업이 거의 함께 끝나면 다시 읽기가 겹친다. 나중에 보낸 읽기가 더 새 상태이므로, 그보다 먼저 보낸 읽기가 늦게 도착하면 버린다.
 */
async function follow(reportId: string, session: ReportSession, opts: ReportOptions): Promise<ReportSession> {
  let latest = session, sent = 0, applied = 0;
  const pending = session.runs.filter((r) => !FINISHED.has(r.status) && r.jobId != null);
  await Promise.all(pending.map(async (run) => {
    await waitJob(run.jobId!, opts.signal);
    const no = ++sent;
    const next = toReportSession(await getReport(reportId, opts.signal));
    if (no < applied) return;
    applied = no; latest = next;
    opts.onUpdate?.(latest);
  }));
  return latest;
}

const sleep = (ms: number, signal?: AbortSignal) => new Promise<void>((resolve, reject) => {
  const t = setTimeout(resolve, ms);
  signal?.addEventListener("abort", () => { clearTimeout(t); reject(signal.reason); }, { once: true });
});

async function requestLocal(canvasId: string, bundles: BundlePreview[], opts: ReportOptions): Promise<ReportSession> {
  const now = new Date();
  const asOf = now.toISOString().slice(0, 10);
  const session: ReportSession = { reportId: `local-${now.getTime()}`, createdAt: now.toISOString(),
    runs: bundles.map((b, i) => ({ runId: `local-${now.getTime()}-${i}`, jobId: null, bundleIndex: i, bundleName: b.name,
      status: "RUNNING", errorMessage: null, doc: null })) };
  opts.onUpdate?.(session);
  await sleep(opts.delayMs ?? 1200, opts.signal);
  const done: ReportSession = { ...session, runs: session.runs.map((r, i) => ({ ...r, status: "SUCCEEDED",
    doc: localReportDoc(bundles[i]!, asOf, "예시 분기") })) };
  addLocalReport(canvasId, done);
  opts.onUpdate?.(done);
  return done;
}

/**
 * 고른 묶음마다 보고서를 만든다. 접수하면 곧바로 진행 중 모양을 알리고, 실행이 끝날 때마다 다시 알린다.
 *
 * @throws 시작 요청이 거절되면 서버 오류(`SyncError`). 문구는 `reportErrorMessage`로 보인다(400 C001은 서버 문구 그대로)
 */
export async function requestReports(canvasId: string, bundles: BundlePreview[], opts: ReportOptions = {}): Promise<ReportSession> {
  if ((opts.mode ?? REPORT_SYNC_MODE) !== "server") return requestLocal(canvasId, bundles, opts);
  const started = await startReport(canvasId, bundles.map((b) => ({ cardIds: b.cardIds })), opts.signal);
  const first: ReportSession = { reportId: String(started.reportId), createdAt: new Date().toISOString(),
    runs: started.runs.map((r) => ({ runId: String(r.runId), jobId: r.jobId, bundleIndex: r.bundleIndex,
      bundleName: bundles[r.bundleIndex]?.name ?? "", status: "QUEUED", errorMessage: null, doc: null })) };
  opts.onUpdate?.(first);
  return resumeReport(first.reportId, opts);
}

/** 보고서 하나를 읽고, 끝나지 않은 실행이 있으면 끝날 때까지 이어서 기다린다(보고서 화면을 다시 열 때). */
export async function resumeReport(reportId: string, opts: ReportOptions = {}): Promise<ReportSession> {
  if ((opts.mode ?? REPORT_SYNC_MODE) !== "server") {
    const local = localReport(reportId);
    if (!local) throw new Error("보고서를 찾을 수 없습니다.");
    opts.onUpdate?.(local);
    return local;
  }
  const session = toReportSession(await getReport(reportId, opts.signal));
  opts.onUpdate?.(session);
  return follow(reportId, session, opts);
}

/** 캔버스의 보고서 목록(최근 순). */
export async function listReportSessions(canvasId: string, mode: SyncMode = REPORT_SYNC_MODE, signal?: AbortSignal): Promise<ReportSessionSummary[]> {
  if (mode !== "server") return localReportList(canvasId);
  return (await listReports(canvasId, signal)).map((r) => ({ reportId: String(r.reportId), createdAt: r.createdAt,
    runs: r.runs.map((run) => ({ runId: String(run.runId), status: run.status, bundleName: run.bundleName, title: run.title })) }));
}
