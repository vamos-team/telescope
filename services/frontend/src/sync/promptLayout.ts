// 캔버스 AI 프롬프트 카드 배치 요청 · 응답 정규화 · 자동 배치 적용(#528, #527 PR #532 계약)
import { api, type SourceTable } from "../api";
import { computeAutoLayout, defaultCardSize, findOpenOrigin, type CardSize, type LayoutEdge, type LayoutRect } from "../components/canvasLayout";
import { runLocalPromptLayout } from "../local/promptMock";
import { PROMPT_SYNC_MODE, SYNC_MODE, type SyncMode } from "./config";
import {
  getCardPlan,
  startCardPlan,
  waitJob,
  type Job,
  type ServerCardPlanCard,
  type ServerCardPlanResponse,
} from "./http";

export type PromptPlanCard =
  | { key: string; kind: "table"; tableId: string; rows?: number[]; cols?: number[]; vcol?: number; reason?: string }
  | { key: string; kind: "compare"; sources: string[]; openChart?: boolean; reason?: string }
  | { key: string; kind: "dash"; panel: string; reason?: string }
  | { key: string; kind: "doc"; documentId: string; reason?: string };

export interface PromptPlanLink {
  source: string;
  target: string;
  memo?: string;
}

export interface PromptLayoutPlan {
  asOfDate?: string | null;
  droppedCount?: number;
  cards: PromptPlanCard[];
  links: PromptPlanLink[];
  warnings: string[];
}

export interface PromptJobProgress {
  status: Job["status"];
  jobId?: number;
}

/**
 * 실제 DOM 측정 전 카드 크기를 보수적으로 추정한다.
 * 공시 표 카드의 .tw 영역은 CSS max-height: 420px 이므로 행 수에 따라 최대 536px까지 반영해 겹침을 방지한다.
 */
export function estimatePromptCardSize(card: PromptPlanCard, table?: SourceTable | null): CardSize {
  if (card.kind === "table") {
    const rowCount = card.rows?.length ? card.rows.length : (table?.rows.length ?? 8);
    const colCount = card.cols?.length ? card.cols.length : (table?.cols.length ?? 2);
    const bodyHeight = Math.min(420, 38 + rowCount * 30);
    return {
      width: Math.max(420, Math.min(640, 220 + colCount * 110)),
      height: Math.max(260, 116 + bodyHeight),
    };
  }
  if (card.kind === "compare") return { width: 480, height: 420 };
  if (card.kind === "doc") return { width: 360, height: 340 };
  if (card.kind === "dash") return { width: 640, height: 400 };
  return defaultCardSize();
}

/** GET /api/v1/card-plans/{id} 응답을 프론트엔드 배치안으로 정규화한다. */
export function normalizePromptLayout(res: ServerCardPlanResponse): PromptLayoutPlan {
  const rawCards: ServerCardPlanCard[] = res.plan?.cards ?? [];
  const rawLinks = res.plan?.links ?? [];
  const warnings = [...(res.warnings ?? [])];

  const cards: PromptPlanCard[] = [];
  rawCards.forEach((c, idx) => {
    const key = String(c.key || `p${idx + 1}`);
    const reason = c.reason?.trim() || undefined;
    if (c.kind === "table") {
      const tableId = String(c.tableId ?? "").trim();
      if (!tableId) return;
      cards.push({
        key,
        kind: "table",
        tableId,
        rows: Array.isArray(c.rows) ? c.rows : undefined,
        cols: Array.isArray(c.cols) ? c.cols : undefined,
        vcol: typeof c.vcol === "number" ? c.vcol : undefined,
        ...(reason ? { reason } : {}),
      });
    } else if (c.kind === "compare") {
      if (!Array.isArray(c.sources) || c.sources.length < 2) return;
      cards.push({ key, kind: "compare", sources: c.sources.map(String), openChart: Boolean(c.openChart), ...(reason ? { reason } : {}) });
    } else if (c.kind === "dash") {
      if (!c.panel) return;
      cards.push({ key, kind: "dash", panel: String(c.panel), ...(reason ? { reason } : {}) });
    } else if (c.kind === "doc") {
      if (c.documentId == null || String(c.documentId).trim() === "") return;
      cards.push({ key, kind: "doc", documentId: String(c.documentId), ...(reason ? { reason } : {}) });
    }
  });

  const validKeys = new Set(cards.map((c) => c.key));
  const links: PromptPlanLink[] = [];
  for (const l of rawLinks) {
    const source = String(l.source ?? "");
    const target = String(l.target ?? "");
    if (!source || !target || source === target || !validKeys.has(source) || !validKeys.has(target)) continue;
    const memo = (l.memo ?? "").trim();
    links.push({ source, target, ...(memo ? { memo } : {}) });
  }

  return {
    asOfDate: res.asOfDate ?? null,
    droppedCount: res.droppedCount,
    cards,
    links,
    warnings,
  };
}

/**
 * 프롬프트 카드 배치안을 요청하고 완료될 때까지 폴링한다.
 * 서버 캔버스(SYNC_MODE=server)에서 VITE_PROMPT_SYNC=server가 꺼져 있으면 목업 결과가 공유 캔버스에 저장되지 않도록 차단한다.
 */
export async function requestPromptLayout(
  canvasId: string,
  prompt: string,
  options: {
    signal?: AbortSignal;
    onProgress?: (p: PromptJobProgress) => void;
    mode?: SyncMode;
    syncMode?: SyncMode;
    pageQuarter?: string;
  } = {},
): Promise<PromptLayoutPlan> {
  const syncMode = options.syncMode ?? SYNC_MODE;
  const mode = options.mode ?? PROMPT_SYNC_MODE;
  if (syncMode === "server" && mode !== "server") {
    throw new Error("AI 카드 배치 서버 연동(#527)이 아직 준비되지 않아 서버 캔버스에서는 실행할 수 없습니다.");
  }
  if (mode !== "server") {
    return runLocalPromptLayout(prompt, {
      signal: options.signal,
      onProgress: options.onProgress,
      pageQuarter: options.pageQuarter,
    });
  }

  options.onProgress?.({ status: "QUEUED" });
  const started = await startCardPlan(canvasId, prompt, options.signal);
  const job = await waitJob(started.jobId, options.signal, (j) => {
    options.onProgress?.({ status: j.status, jobId: j.id });
  });
  if (job.status === "FAILED") {
    throw new Error(job.errorMessage || "AI가 카드 배치안을 만들지 못했습니다.");
  }
  const result = await getCardPlan(started.planId, options.signal);
  if (result.status === "FAILED") {
    throw new Error(result.errorMessage || "AI가 카드 배치안을 만들지 못했습니다.");
  }
  return normalizePromptLayout(result);
}

/** 배치 적용에 필요한 최소 캔버스 인터페이스(Pinia 스토어 및 단위 테스트 공용). */
export interface PromptCanvasTarget {
  canEdit: boolean;
  loadServerDocs: (ids: string[], refresh?: boolean) => Promise<void>;
  addTableCard: (tableId: string, rows: number[], cols: number[], vcol: number, pos?: { x: number; y: number }) => string;
  addDocCard: (docId: string, pos?: { x: number; y: number }) => string;
  addDash: (panel: string, pos?: { x: number; y: number }) => string;
  createCompare: (ids?: string[], openChart?: boolean, pos?: { x: number; y: number }) => string | null;
  addLink: (source: string, target: string) => string | undefined;
  setLinkMemo: (id: string, text: string) => void;
}

export interface ApplyPromptLayoutResult {
  cardIds: string[];
  linkIds: string[];
  skipped: number;
}

/**
 * 배치안을 기존 카드와 겹치지 않게 자동 배치하고,
 * 카드 → 비교 카드 → 연결 순으로 기존 캔버스 이벤트 한 묶음(requestId 하나)에 저장·동기화한다.
 * - 메타 조회가 실패한 표·문서 카드와 그에 닿는 연결, 원본이 2개 미만이 된 비교 카드는 제외하고 skipped로 집계한다.
 * - existingRects가 함수면 메타 조회 직후 최신 캔버스 좌표를 다시 읽어 동시 편집 충돌을 피한다.
 */
export async function applyPromptLayout(
  cv: PromptCanvasTarget,
  plan: PromptLayoutPlan,
  options: {
    existingRects: LayoutRect[] | (() => LayoutRect[]);
    selectedKeys?: Set<string>;
    isStillValid?: () => boolean;
    fetchTable?: (tableId: string) => Promise<SourceTable>;
    hasDoc?: (docId: string) => boolean;
    sizeOf?: (key: string, kind: string) => CardSize;
  },
): Promise<ApplyPromptLayoutResult> {
  if (!cv.canEdit || !plan.cards.length) return { cardIds: [], linkIds: [], skipped: 0 };
  const isValid = options.isStillValid ?? (() => true);
  const fetchTable = options.fetchTable ?? ((id: string) => api.table(id));
  const hasDoc = options.hasDoc ?? ((id: string) => api.docs.has(id));

  // 일부 선택 시: 빠진 카드 제외 → 원본이 2개 미만이 된 비교 카드 제외 → 양쪽 카드가 남은 연결만 유지
  const baseCards = options.selectedKeys
    ? plan.cards.filter((c) => options.selectedKeys!.has(c.key))
    : plan.cards;
  const nonCompareKeys = new Set(baseCards.filter((c) => c.kind !== "compare").map((c) => c.key));
  const chosenCards = baseCards.filter((c) =>
    c.kind !== "compare" || c.sources.filter((s) => nonCompareKeys.has(s)).length >= 2,
  );
  if (!chosenCards.length) return { cardIds: [], linkIds: [], skipped: 0 };

  // 1) 서버 문서 메타와 공시 표 메타 선조회
  const docIds = chosenCards.filter((c): c is Extract<PromptPlanCard, { kind: "doc" }> => c.kind === "doc").map((c) => c.documentId);
  const tableCards = chosenCards.filter((c): c is Extract<PromptPlanCard, { kind: "table" }> => c.kind === "table");

  const [tableEntries] = await Promise.all([
    Promise.all(tableCards.map(async (tc) => {
      try {
        const tbl = await fetchTable(tc.tableId);
        return [tc.key, tbl] as const;
      } catch {
        return [tc.key, null] as const;
      }
    })),
    docIds.length ? cv.loadServerDocs(docIds, false) : Promise.resolve(),
  ]);

  if (!isValid()) return { cardIds: [], linkIds: [], skipped: 0 };
  const tableByKey = new Map<string, SourceTable | null>(tableEntries);

  // 2) 조회 실패한 표 · 문서 카드와 그에 종속된 비교 카드 · 연결을 제외하고 skipped로 집계
  let skipped = 0;
  const readyNonCompare: PromptPlanCard[] = [];
  for (const c of chosenCards) {
    if (c.kind === "compare") continue;
    if (c.kind === "table" && !tableByKey.get(c.key)) { skipped++; continue; }
    if (c.kind === "doc" && !hasDoc(c.documentId)) { skipped++; continue; }
    readyNonCompare.push(c);
  }
  const readyBaseKeys = new Set(readyNonCompare.map((c) => c.key));
  const readyCompare: Extract<PromptPlanCard, { kind: "compare" }>[] = [];
  for (const c of chosenCards) {
    if (c.kind !== "compare") continue;
    if (c.sources.filter((s) => readyBaseKeys.has(s)).length < 2) { skipped++; continue; }
    readyCompare.push(c);
  }
  const readyCards: PromptPlanCard[] = [...readyNonCompare, ...readyCompare];
  const readyKeys = new Set(readyCards.map((c) => c.key));
  const readyLinks = plan.links.filter((l) => readyKeys.has(l.source) && readyKeys.has(l.target));
  if (!readyCards.length) return { cardIds: [], linkIds: [], skipped };

  // 3) 메타 조회 직후 최신 캔버스 좌표 기준으로 빈 영역 및 보수적 카드 크기 기반 자동 배치 계산
  const latestRects = typeof options.existingRects === "function" ? options.existingRects() : options.existingRects;
  const origin = findOpenOrigin(latestRects);
  const cardByKey = new Map(readyCards.map((c) => [c.key, c]));
  const edges: LayoutEdge[] = [];
  for (const c of readyCompare) {
    for (const s of c.sources) if (readyBaseKeys.has(s)) edges.push({ source: s, target: c.key });
  }
  for (const l of readyLinks) edges.push({ source: l.source, target: l.target });

  const positions = computeAutoLayout(
    readyCards.map((c) => ({ id: c.key, kind: c.kind })),
    edges,
    options.sizeOf ?? ((key, kind) => {
      const card = cardByKey.get(key);
      return card ? estimatePromptCardSize(card, card.kind === "table" ? tableByKey.get(key) : null) : defaultCardSize(kind);
    }),
    origin,
  );

  // 4) 임시 키(p1, p2…) → 새 UUID로 치환하며 카드(table·doc·dash) → 비교 카드(compare) → 연결(add_link + set_link_memo) 순으로 생성
  const keyToUuid = new Map<string, string>();
  const cardIds: string[] = [];
  const linkIds: string[] = [];

  for (const c of readyNonCompare) {
    const pos = positions.get(c.key) ?? origin;
    let realId = "";
    if (c.kind === "table") {
      const tbl = tableByKey.get(c.key)!;
      const allCols = tbl.cols.map((_, i) => i);
      const cols = c.cols?.length ? c.cols.filter((i) => i >= 0 && i < tbl.cols.length) : allCols;
      const safeCols = cols.length ? cols : allCols;
      const rows = c.rows?.length ? c.rows : tbl.rows.map((r) => r.r);
      const vcol = c.vcol != null && safeCols.includes(c.vcol) ? c.vcol : (safeCols[0] ?? 0);
      realId = cv.addTableCard(c.tableId, rows, safeCols, vcol, pos);
    } else if (c.kind === "doc") {
      realId = cv.addDocCard(c.documentId, pos);
    } else if (c.kind === "dash") {
      realId = cv.addDash(c.panel, pos);
    }
    if (realId) {
      keyToUuid.set(c.key, realId);
      cardIds.push(realId);
    } else {
      skipped++;
    }
  }

  for (const c of readyCompare) {
    const realSources = c.sources.map((s) => keyToUuid.get(s)).filter((x): x is string => !!x);
    if (realSources.length < 2) { skipped++; continue; }
    const pos = positions.get(c.key) ?? origin;
    const realId = cv.createCompare(realSources, Boolean(c.openChart), pos);
    if (realId) {
      keyToUuid.set(c.key, realId);
      cardIds.push(realId);
    } else {
      skipped++;
    }
  }

  for (const l of readyLinks) {
    const src = keyToUuid.get(l.source);
    const tgt = keyToUuid.get(l.target);
    if (!src || !tgt || src === tgt) continue;
    const linkId = cv.addLink(src, tgt);
    if (linkId) {
      linkIds.push(linkId);
      if (l.memo) cv.setLinkMemo(linkId, l.memo);
    }
  }

  return { cardIds, linkIds, skipped };
}
