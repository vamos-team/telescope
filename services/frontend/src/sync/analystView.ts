// 애널리스트 의견 요청과 결과 읽기(#658). 로컬(데모)은 고정 예시, 서버는 research 애널리스트 의견 API(#657)를 쓴다.
import { reactive } from "vue";
import type { AnalystViewRun, Direction, LabelProbs, Opinion } from "../components/analystView";
import { evidenceOf } from "../components/summaryCard";
import { annualAnalystView, loadLocalAnalystView, runLocalAnalystView } from "../local/analystViewMock";
import type { Card, Link } from "../stores/canvas";
import { ANALYST_VIEW_SYNC_MODE, SYNC_MODE, type SyncMode } from "./config";
import { getAnalystInsight, getAnalystView, insightToCanvas, startAnalystView, waitJob, type Job, type ServerAnalystInsightResponse, type ServerAnalystViewResponse } from "./http";
import { toLocalCard } from "./snapshot";

const OPINIONS: readonly Opinion[] = ["BUY", "HOLD", "SELL"];
const DIRECTIONS: readonly Direction[] = ["UP", "KEEP", "DOWN"];
/** 정해진 라벨이 아니면 그 칸은 없는 것으로 본다(research가 저장 때 이미 거르지만 화면도 지킨다). */
export const labelProbs = <L extends string>(v: { label: string; probs?: Partial<Record<string, number>> | null } | null | undefined, keys: readonly L[]): LabelProbs<L> | null =>
  v && (keys as readonly string[]).includes(v.label) ? { label: v.label as L, probs: Object.fromEntries(keys.map((k) => [k, v.probs?.[k]])) as Partial<Record<L, number>> } : null;

/** 서버 응답을 화면 모양으로 맞춘다. 계약(#657 api-spec 7.10)이 바뀌면 여기만 고친다. */
export function toAnalystViewRun(r: ServerAnalystViewResponse): AnalystViewRun {
  const x = r.result, s = x?.summary, meta = x?.meta, p = x?.currentPrice;
  return {
    id: String(r.id),
    asOfDate: r.asOfDate ?? null,
    company: x?.company || r.company,
    selectedCardIds: r.selectedCardIds ?? [],
    evidenceCards: (r.evidenceCards ?? []).flatMap((c) => { const local = toLocalCard({ ...c, x: 0, y: 0 }, () => ""); return local ? [evidenceOf(local)] : []; }),
    evidenceLinks: r.evidenceLinks?.map((l) => ({ source: l.source, target: l.target, memo: l.memo || undefined })),
    title: s?.title?.trim() || undefined,
    opinion: labelProbs(x?.opinion, OPINIONS),
    targetDirection: labelProbs(x?.targetDirection, DIRECTIONS),
    currentPrice: p && Number.isFinite(p.value) ? { value: p.value, unit: p.unit || "원", date: p.date ?? null } : null,
    priceHistory: (x?.priceHistory ?? []).filter((h) => h && Number.isFinite(h.close) && typeof h.date === "string"),
    agenda: (x?.agenda ?? []).map((a) => a?.keyword?.trim()).filter((k): k is string => !!k),
    body: s?.body ?? "",
    cites: s?.cites ?? [],
    evidenceCardIds: x?.evidenceCardIds ?? [],
    missingInputs: meta?.missingInputs ?? [],
    warnings: meta?.warnings ?? [],
    skippedCardIds: (meta?.skippedCards ?? []).flatMap((c) => (c?.cardId ? [c.cardId] : [])),
  };
}

/**
 * 고른 카드로 애널리스트 의견을 만든다. 끝날 때까지 기다렸다가 결과를 돌려준다.
 * 같은 카드 묶음 · 회사로 끝나지 않은 실행이 있으면 서버가 그 실행을 돌려주므로, 그 실행을 기다린다.
 *
 * @param company 대상 회사(SKT · KT · LGU+). 다른 회사 카드는 비교 근거로만 쓰인다
 * @throws 작업이 실패하면 서버 실패 문구를 담은 Error
 */
export async function requestAnalystView(
  canvasId: string, cards: Card[], company: string,
  options: { signal?: AbortSignal; asOfDate?: string; titleOf?: (id: string) => string; onProgress?: (status: Job["status"]) => void; mode?: SyncMode; allCards?: Card[]; links?: Link[] } = {},
): Promise<AnalystViewRun> {
  if ((options.mode ?? ANALYST_VIEW_SYNC_MODE) !== "server") {
    options.onProgress?.("RUNNING");
    return runLocalAnalystView(cards, company, options.asOfDate ?? null, options.titleOf ?? ((id) => id), options.signal, options.allCards, options.links);
  }
  const { jobId, analystViewId } = await startAnalystView(canvasId, cards.map((c) => c.id), company, options.signal);
  const job = await waitJob(jobId, options.signal, (j) => options.onProgress?.(j.status));
  if (job.status === "FAILED") throw new Error(job.errorMessage || "애널리스트 Agent 결과를 만들지 못했습니다. 잠시 후 다시 시도해 주세요.");
  return toAnalystViewRun(await getAnalystView(analystViewId, options.signal));
}

/** 둘러보기 연간 인사이트의 상태(backend 7.11). READY일 때만 결과가 있다 */
export type AnnualInsight =
  | { status: "READY"; run: AnalystViewRun }
  | { status: "PENDING" | "NONE" }
  | { status: "FAILED"; error: string };

/** 연간 결과(backend 7.11)를 화면 결과 모양으로 맞춘다. 7.10과 같은 칸 + 근거 표 셀(evidenceTables). 계약이 바뀌면 여기만 고친다. */
export function toAnnualRun(r: ServerAnalystInsightResponse): AnalystViewRun {
  const base = toAnalystViewRun({ id: r.analystInsightId ?? 0, canvasId: 0, jobId: r.jobId ?? 0, status: "SUCCEEDED", errorMessage: null,
    asOfDate: r.asOfDate, company: r.company, selectedCardIds: [], result: r.result });
  const tables = (r.result?.evidenceTables ?? []).flatMap((t) => (t?.tableId && t.rows?.length && t.cols?.length ? [{ tableId: t.tableId, rows: t.rows, cols: t.cols }] : []));
  return { ...base, id: `insight-${r.analystInsightId}`, annual: true, evidenceTables: tables };
}

/**
 * 둘러보기 연간 인사이트(#658 · backend #669): 회사 · 연도의 애널리스트 Agent 결과와 상태를 읽는다(`GET /api/v1/analyst-insights`).
 * 서버 캔버스는 애널리스트 연동(VITE_ANALYST_VIEW_SYNC=server)이 켜져 있을 때만 서버에서 읽고, 꺼져 있으면 준비 중(NONE)으로 둔다.
 * 고정 예시는 로컬 데모 캔버스에서만 쓴다: 서버 캔버스에서 예시를 끌어 놓으면 로컬 실행 번호로 이벤트를 보내 서버가 묶음을 거절하기 때문이다.
 *
 * @param canvasMode 캔버스 연동 방식
 */
export async function loadAnnualAnalystView(company: string, year: number, mode: SyncMode = ANALYST_VIEW_SYNC_MODE, canvasMode: SyncMode = SYNC_MODE, signal?: AbortSignal): Promise<AnnualInsight> {
  if (canvasMode === "server") {
    if (mode !== "server") return { status: "NONE" };
    const r = await getAnalystInsight(company, year, signal);
    if (r.status === "READY" && r.result) { const run = toAnnualRun(r); cacheAnalystView(run); return { status: "READY", run }; }
    if (r.status === "FAILED") return { status: "FAILED", error: r.errorMessage || "연간 인사이트를 만들지 못했습니다." };
    return { status: r.status === "PENDING" ? "PENDING" : "NONE" };
  }
  const run = annualAnalystView(company, year);
  cacheAnalystView(run);
  return { status: "READY", run };
}

/**
 * 연간 결과를 캔버스로 옮긴다(#679): 연간 결과를 그 캔버스의 애널리스트 Agent 실행으로 복사하고, 그 실행 결과를 읽어 둔다.
 * 돌려받은 실행은 캔버스에서 만든 실행과 같아서 카드 조회 · 다시 생성 · 근거 바뀜 판정이 그대로 동작한다.
 *
 * @param insightRunId 둘러보기 결과의 화면 실행 번호(`insight-{analystInsightId}`)
 * @param cards 함께 놓을 근거 표 카드(화면이 만든 UUID + 결과 evidenceTables의 셀). 같은 ID로 add_card를 보낸다
 * @return 캔버스 실행 결과(실행 번호는 analystViewId)
 */
export async function moveInsightToCanvas(insightRunId: string, canvasId: string, cards: { id: string; tableId: string; rows: number[]; cols: number[] }[], signal?: AbortSignal): Promise<AnalystViewRun> {
  const m = /^insight-([1-9]\d*)$/.exec(insightRunId);
  if (!m) throw new Error("서버의 연간 결과만 캔버스로 옮길 수 있어요.");
  const { analystViewId } = await insightToCanvas(Number(m[1]), canvasId, cards, signal);
  const run = toAnalystViewRun(await getAnalystView(analystViewId, signal));
  cacheAnalystView(run);
  return run;
}

/** 읽어 둔 애널리스트 의견 결과(실행 번호 → 결과). 결과는 바뀌지 않으므로 한 번 읽으면 다시 읽지 않는다. */
export const analystViewRuns = reactive<Record<string, AnalystViewRun | "loading" | "error">>({});

export function cacheAnalystView(run: AnalystViewRun) { analystViewRuns[run.id] = run; }

/** 의견 카드가 보일 때 결과를 읽는다. retry면 실패한 결과를 다시 읽는다. 서버 캔버스의 카드는 실행 가능 여부와 상관없이 서버에서 읽는다. */
export function ensureAnalystView(id: string | number, retry = false, mode: SyncMode = SYNC_MODE) {
  const key = String(id);
  if (!key || (analystViewRuns[key] && !(retry && analystViewRuns[key] === "error"))) return;
  analystViewRuns[key] = "loading";
  const load = mode !== "server" ? Promise.resolve(loadLocalAnalystView(key)) : getAnalystView(id).then(toAnalystViewRun);
  load.then((r) => { analystViewRuns[key] = r ?? "error"; }, () => { analystViewRuns[key] = "error"; });
}
