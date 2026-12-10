// AI 요약 요청과 결과 읽기(#628). 로컬(데모)은 고정 예시, 서버는 research 요약 API(#630)를 쓴다.
import { reactive } from "vue";
import { evidenceOf, type SummaryRun } from "../components/summaryCard";
import { loadLocalSummary, runLocalSummary } from "../local/summaryMock";
import type { ChartSpec } from "../local/chartSpec";
import type { Card, Link } from "../stores/canvas";
import { SUMMARY_SYNC_MODE, SYNC_MODE, type SyncMode } from "./config";
import { getSummary, startSummary, waitJob, type Job, type ServerSummaryResponse } from "./http";
import { toLocalCard } from "./snapshot";

/** 그릴 수 있는 ChartSpec v1인지(계열 · 라벨 목록이 있는지). 아니면 그 차트는 그리지 않는다 */
const isChartSpec = (x: unknown): x is ChartSpec => {
  const s = x as Partial<ChartSpec> | null;
  return !!s && s.specVersion === 1 && Array.isArray(s.labels) && Array.isArray(s.series) && s.series.every((r) => Array.isArray(r?.points)) && Array.isArray(s.referenceLines);
};

/**
 * 서버 응답을 화면 모양으로 맞춘다. 계약(#627 · #660)이 바뀌면 여기만 고친다.
 * 주장(claims)이 있는 예전 결과(schemaVersion 1)는 주장 구역 없이 그리고 legacy로 표시한다. 본문이 비어 있을 때만 주장 문장을 본문 문단으로 옮긴다.
 */
export function toSummaryRun(r: ServerSummaryResponse): SummaryRun {
  const s = r.result?.summary, meta = r.result?.meta;
  const claims = s?.claims ?? [];
  const body = s?.body?.trim() ? s.body : claims.map((c) => [c.text, ...(c.cites ?? [])].join(" ")).join("\n\n");
  return {
    id: String(r.id),
    // schemaVersion이 오면 그것으로(2 미만이면 예전 형식), 없으면 주장 유무로 가린다
    legacy: typeof r.result?.schemaVersion === "number" ? r.result.schemaVersion < 2 : claims.length > 0,
    asOfDate: r.asOfDate ?? null,
    selectedCardIds: r.selectedCardIds ?? [],
    // 서버 카드 모양을 화면 카드로 바꾼 뒤 같은 함수로 근거 내용만 남겨, 지금 카드와 같은 기준으로 견준다
    evidenceCards: (r.evidenceCards ?? []).flatMap((c) => { const local = toLocalCard({ ...c, x: 0, y: 0 }, () => ""); return local ? [evidenceOf(local)] : []; }),
    evidenceLinks: r.evidenceLinks?.map((l) => ({ source: l.source, target: l.target, memo: l.memo || undefined })),
    title: s?.title?.trim() || undefined,
    charts: (s?.charts ?? []).flatMap((c, i) => (isChartSpec(c?.spec) ? [{ key: c.key || `ch${i + 1}`, spec: c.spec }] : [])),
    body,
    insights: s?.insights?.flatMap((x, i) => (x?.text?.trim() ? [{ key: x.key || `in${i + 1}`, text: x.text, cites: x.cites ?? [], ...(Number.isInteger(x.paragraph) ? { paragraph: x.paragraph! } : {}) }] : [])),
    gaps: s?.gaps ?? [],
    cites: s?.cites ?? [],
    warnings: meta?.warnings ?? [],
    skippedCardIds: (meta?.skippedCards ?? []).flatMap((c) => (c?.cardId ? [c.cardId] : [])),
  };
}

/**
 * 고른 근거 카드로 요약을 만든다(지시 입력 없음, #660). 끝날 때까지 기다렸다가 결과를 돌려준다.
 *
 * @param cards 고른 근거 카드(로컬 예시가 근거 링크와 스냅샷을 채우는 데 쓴다)
 * @throws 작업이 실패하면 서버 실패 문구를 담은 Error
 */
export async function requestSummary(
  canvasId: string, cards: Card[],
  options: { signal?: AbortSignal; asOfDate?: string; titleOf?: (id: string) => string; onProgress?: (status: Job["status"]) => void; mode?: SyncMode; allCards?: Card[]; links?: Link[] } = {},
): Promise<SummaryRun> {
  if ((options.mode ?? SUMMARY_SYNC_MODE) !== "server") {
    options.onProgress?.("RUNNING");
    return runLocalSummary(cards, options.asOfDate ?? null, options.titleOf ?? ((id) => id), options.signal, options.allCards, options.links);
  }
  const { jobId, summaryId } = await startSummary(canvasId, cards.map((c) => c.id), options.signal);
  const job = await waitJob(jobId, options.signal, (j) => options.onProgress?.(j.status));
  if (job.status === "FAILED") throw new Error(job.errorMessage || "요약을 만들지 못했습니다. 잠시 후 다시 시도해 주세요.");
  return toSummaryRun(await getSummary(summaryId, options.signal));
}

/** 요약 결과 하나를 읽는다. 없으면 null(로컬 예시가 지워진 경우 등). 서버 캔버스의 카드는 실행 가능 여부와 상관없이 서버에서 읽는다. */
export async function loadSummary(id: string | number, mode: SyncMode = SYNC_MODE): Promise<SummaryRun | null> {
  if (mode !== "server") return loadLocalSummary(String(id));
  return toSummaryRun(await getSummary(id));
}

/** 읽어 둔 요약 결과(실행 번호 → 결과). 결과는 바뀌지 않으므로 한 번 읽으면 다시 읽지 않는다. */
export const summaryRuns = reactive<Record<string, SummaryRun | "loading" | "error">>({});

/** 방금 만든 결과를 넣어 둔다(카드가 다시 읽지 않게). */
export function cacheSummary(run: SummaryRun) { summaryRuns[run.id] = run; }

/** 요약 카드가 보일 때 결과를 읽는다. retry면 실패한 결과를 다시 읽는다. */
export function ensureSummary(id: string | number, retry = false) {
  const key = String(id);
  if (!key || (summaryRuns[key] && !(retry && summaryRuns[key] === "error"))) return;
  summaryRuns[key] = "loading";
  loadSummary(id).then((r) => { summaryRuns[key] = r ?? "error"; }, () => { summaryRuns[key] = "error"; });
}
