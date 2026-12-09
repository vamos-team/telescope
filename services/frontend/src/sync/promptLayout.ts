// 캔버스 AI 프롬프트 카드 배치 요청 · 응답 정규화 · 자동 배치 적용(#528, #527 PR #532 계약)
import { api, SOURCE_TEXT_KINDS, type Doc, type SourceTable } from "../api";
import { computeAutoLayout, defaultCardSize, findOpenOrigin, startCards, type CardSize, type LayoutEdge, type LayoutRect } from "../components/canvasLayout";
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
  /** 서버 배치안 실행 번호(GET /card-plans/{id}의 id). 놓은 카드 이벤트에 cardPlanRunId로 싣는다(#569). 로컬 모드는 없음 */
  planId?: number;
  asOfDate?: string | null;
  droppedCount?: number;
  /** 사용자가 입력한 문장. 놓을 때 이 문장으로 메모 카드를 만들어 올린 카드와 잇는다(#677) */
  prompt?: string;
  cards: PromptPlanCard[];
  links: PromptPlanLink[];
  warnings: string[];
}

export interface PromptJobProgress {
  status: Job["status"];
  jobId?: number;
}

export interface PlacedLinkReason {
  linkId: string;
  sourceId: string;
  targetId: string;
  reason: string;
}

/**
 * 실제 DOM 측정 전 카드 크기를 보수적으로 추정한다.
 * 공시 표·비교 카드의 .tw 영역은 CSS max-height: 420px 이므로 행 수와 크롬 높이를 반영해 겹침을 방지한다.
 */
/**
 * 놓기 전 카드 크기 추정값. 저장 전 정렬이 그려진 크기로 다시 놓지만, 그 전에 보이는 첫 배치가 덜 겹치도록 실제 크기에 맞춘다(#712).
 * @param docKind 문서 카드의 자료 종류. 공시 원문 · IR · 잠정실적은 원문 보고서 카드(너비 620, 본문 높이 520 고정)라 크다
 */
export function estimatePromptCardSize(card: PromptPlanCard, table?: SourceTable | null, docKind?: Doc["kind"]): CardSize {
  if (card.kind === "table") {
    const rowCount = card.rows?.length ? card.rows.length : (table?.rows.length ?? 8);
    const colCount = card.cols?.length ? card.cols.length : (table?.cols.length ?? 2);
    const bodyHeight = Math.min(420, 38 + rowCount * 30);
    return {
      width: Math.max(420, Math.min(640, 220 + colCount * 110)),
      height: Math.max(260, 116 + bodyHeight),
    };
  }
  if (card.kind === "compare") return { width: 480, height: 540 };
  if (card.kind === "doc") {
    if (docKind && SOURCE_TEXT_KINDS.includes(docKind)) return { width: 620, height: 640 };
    if (docKind === "news" || card.documentId.startsWith("news:")) return { width: 360, height: 360 };
    return { width: 360, height: 340 };
  }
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
    } else if (c.kind === "news") {
      // 뉴스 카드(#611)는 문서 카드로 올린다: 문서 ID news:{articleId}
      const articleId = String(c.articleId ?? "").trim().replace(/^news:/, "");
      if (!articleId) return;
      cards.push({ key, kind: "doc", documentId: `news:${articleId}`, ...(reason ? { reason } : {}) });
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
    ...(Number.isInteger(res.id) && res.id > 0 ? { planId: res.id } : {}),  // 0 이하면 서버가 묶음 전체를 거절(400 C001)
    asOfDate: res.asOfDate ?? null,
    droppedCount: res.droppedCount,
    ...(res.prompt?.trim() ? { prompt: res.prompt.trim() } : {}),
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
    const plan = await runLocalPromptLayout(prompt, {
      signal: options.signal,
      onProgress: options.onProgress,
      pageQuarter: options.pageQuarter,
    });
    return { ...plan, prompt: prompt.trim() };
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
  addTableCard: (tableId: string, rows: number[], cols: number[], vcol: number, pos?: { x: number; y: number }, planRunId?: number) => string;
  addDocCard: (docId: string, pos?: { x: number; y: number }, planRunId?: number) => string;
  addDash: (panel: string, pos?: { x: number; y: number }, planRunId?: number) => string;
  createCompare: (ids?: string[], openChart?: boolean, pos?: { x: number; y: number }, planRunId?: number) => string | null;
  /** 프롬프트 메모 카드(#677). 없으면 메모 카드를 만들지 않는다. focus=false면 쓰는 중으로 열지 않는다 */
  addMemo?: (text: string, pos?: { x: number; y: number }, author?: string, focus?: boolean) => string;
  addLink: (source: string, target: string) => string | undefined;
}

export interface ApplyPromptLayoutResult {
  /** AI 배치안으로 올린 카드. 프롬프트 메모 카드는 넣지 않는다 */
  cardIds: string[];
  /** AI 배치안의 연결 */
  linkIds: string[];
  linkReasons: PlacedLinkReason[];
  skipped: number;
  /** 프롬프트 메모 카드(#677). 만들지 않았으면 없음 */
  memoId?: string;
  /** 프롬프트 메모 카드 → 올린 카드 선 */
  memoLinkIds: string[];
}

/** 자동 배치 계산에서 프롬프트 메모 카드를 가리키는 임시 키. 배치안 키(p1, p2…)와 겹치지 않는다 */
const PROMPT_MEMO_KEY = "__prompt_memo";

/** 프롬프트 메모 카드 크기 추정. 메모 카드 폭(280px)에 한 줄 약 18자, 줄 높이 22px로 본다 */
export function estimatePromptMemoSize(text: string): CardSize {
  const base = defaultCardSize("memo");
  const lines = text.split("\n").reduce((n, line) => n + Math.max(1, Math.ceil(line.length / 18)), 0);
  return { width: base.width, height: Math.max(base.height, 90 + lines * 22) };
}

interface ResolvedTableSlice {
  table: SourceTable;
  rows: number[];
  cols: number[];
  vcol: number;
}

/** 원본 공시 표 기준으로 요청된 행·열 슬라이스를 검증한다. 유효한 행이나 열이 없으면 null을 돌려준다. */
function resolveTableSlice(card: Extract<PromptPlanCard, { kind: "table" }>, tbl: SourceTable): ResolvedTableSlice | null {
  const validRowSet = new Set(tbl.rows.map((r) => r.r));
  const rows = card.rows !== undefined
    ? [...new Set(card.rows.filter((r) => Number.isInteger(r) && validRowSet.has(r)))]
    : tbl.rows.map((r) => r.r);
  if (!rows.length) return null;

  const cols = card.cols !== undefined
    ? [...new Set(card.cols.filter((i) => Number.isInteger(i) && i >= 0 && i < tbl.cols.length))]
    : tbl.cols.map((_, i) => i);
  if (!cols.length) return null;

  const vcol = card.vcol != null && cols.includes(card.vcol) ? card.vcol : cols[0];
  return { table: tbl, rows, cols, vcol };
}

/**
 * 배치안을 기존 카드와 겹치지 않게 자동 배치하고,
 * 카드 → 비교 카드 → 연결 순으로 기존 캔버스 이벤트 한 묶음(requestId 하나)에 저장·동기화한다.
 * - #528 정책에 따라 연결은 add_link만 저장하고, 연결 이유(links[].memo)는 선 메모로 저장하지 않고
 *   반환값(linkReasons)으로 넘겨 배치 직후 결과 화면에만 표시한다.
 * - 원본에서 찾지 못한 표 슬라이스·조회 실패 문서 카드와 종속 비교 카드·연결은 제외하고 skipped로 집계한다.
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
    /** 문서 카드의 자료 종류(크기 추정용). 기본은 미리 불러온 문서 메타 */
    docKind?: (docId: string) => Doc["kind"] | undefined;
    sizeOf?: (key: string, kind: string) => CardSize;
  },
): Promise<ApplyPromptLayoutResult> {
  if (!cv.canEdit || !plan.cards.length) return { cardIds: [], linkIds: [], linkReasons: [], skipped: 0, memoLinkIds: [] };
  const isValid = options.isStillValid ?? (() => true);
  const fetchTable = options.fetchTable ?? ((id: string) => api.table(id));
  const hasDoc = options.hasDoc ?? ((id: string) => api.docs.has(id));
  const docKind = options.docKind ?? ((id: string) => api.docs.get(id)?.kind);

  // 일부 선택 시: 빠진 카드 제외 → 원본이 2개 미만이 된 비교 카드 제외
  const baseCards = options.selectedKeys
    ? plan.cards.filter((c) => options.selectedKeys!.has(c.key))
    : plan.cards;
  const nonCompareKeys = new Set(baseCards.filter((c) => c.kind !== "compare").map((c) => c.key));
  const chosenCards = baseCards.filter((c) =>
    c.kind !== "compare" || c.sources.filter((s) => nonCompareKeys.has(s)).length >= 2,
  );
  if (!chosenCards.length) return { cardIds: [], linkIds: [], linkReasons: [], skipped: 0, memoLinkIds: [] };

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

  if (!isValid()) return { cardIds: [], linkIds: [], linkReasons: [], skipped: 0, memoLinkIds: [] };
  const tableByKey = new Map<string, SourceTable | null>(tableEntries);

  // 2) 조회 실패하거나 유효한 행·열 슬라이스가 없는 표 · 조회 실패 문서와 종속 비교 카드 · 연결 제외
  let skipped = 0;
  const sliceByKey = new Map<string, ResolvedTableSlice>();
  const readyNonCompare: PromptPlanCard[] = [];
  for (const c of chosenCards) {
    if (c.kind === "compare") continue;
    if (c.kind === "table") {
      const tbl = tableByKey.get(c.key);
      const slice = tbl ? resolveTableSlice(c, tbl) : null;
      if (!slice) { skipped++; continue; }
      sliceByKey.set(c.key, slice);
    } else if (c.kind === "doc" && !hasDoc(c.documentId)) {
      skipped++;
      continue;
    }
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
  if (!readyCards.length) return { cardIds: [], linkIds: [], linkReasons: [], skipped, memoLinkIds: [] };

  // 3) 메타 조회 직후 최신 캔버스 좌표 기준으로 빈 영역 및 보수적 카드 크기 기반 자동 배치 계산
  const latestRects = typeof options.existingRects === "function" ? options.existingRects() : options.existingRects;
  const origin = findOpenOrigin(latestRects);
  const cardByKey = new Map(readyCards.map((c) => [c.key, c]));
  const edges: LayoutEdge[] = [];
  for (const c of readyCompare) {
    for (const s of c.sources) if (readyBaseKeys.has(s)) edges.push({ source: s, target: c.key });
  }
  for (const l of readyLinks) edges.push({ source: l.source, target: l.target });
  // 프롬프트 메모 카드(#677): 시작 카드(들어오는 선이 없는 카드)에만 선을 긋고 맨 왼쪽 열에 놓는다.
  // 나머지 카드는 시작 카드를 거쳐 이어지므로 결과는 메모에서 출발하는 그래프 하나다.
  // 모든 카드에 그으면 메모 옆 열에 카드가 쌓이고, 열을 건너뛰는 선을 피하느라 세로로 길어진다
  const promptText = plan.prompt?.trim() ?? "";
  const withMemo = Boolean(promptText && cv.addMemo);
  const layoutNodes = readyCards.map((c) => ({ id: c.key, kind: c.kind as string }));
  const memoTargets = withMemo ? startCards(layoutNodes, edges) : [];
  if (withMemo) {
    layoutNodes.unshift({ id: PROMPT_MEMO_KEY, kind: "memo" });
    for (const key of memoTargets) edges.push({ source: PROMPT_MEMO_KEY, target: key });
  }

  const sizeOf = options.sizeOf ?? ((key: string, kind: string) => {
    if (key === PROMPT_MEMO_KEY) return estimatePromptMemoSize(promptText);
    const card = cardByKey.get(key);
    if (!card) return defaultCardSize(kind);
    if (card.kind === "table") {
      const slice = sliceByKey.get(key);
      return estimatePromptCardSize(
        slice ? { ...card, rows: slice.rows, cols: slice.cols } : card,
        slice?.table ?? null,
      );
    }
    if (card.kind === "doc") return estimatePromptCardSize(card, null, docKind(card.documentId));
    return estimatePromptCardSize(card);
  });
  const positions = computeAutoLayout(layoutNodes, edges, sizeOf, origin);

  // 4) 임시 키(p1, p2…) → 새 UUID로 치환하며 카드(table·doc·dash) → 비교 카드(compare) → 연결(add_link) 순으로 생성
  const keyToUuid = new Map<string, string>();
  const cardIds: string[] = [];
  const linkIds: string[] = [];
  const linkReasons: PlacedLinkReason[] = [];

  for (const c of readyNonCompare) {
    const pos = positions.get(c.key) ?? origin;
    let realId = "";
    if (c.kind === "table") {
      const slice = sliceByKey.get(c.key)!;
      realId = cv.addTableCard(c.tableId, slice.rows, slice.cols, slice.vcol, pos, plan.planId);
    } else if (c.kind === "doc") {
      realId = cv.addDocCard(c.documentId, pos, plan.planId);
    } else if (c.kind === "dash") {
      realId = cv.addDash(c.panel, pos, plan.planId);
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
    const realId = cv.createCompare(realSources, Boolean(c.openChart), pos, plan.planId);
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
      if (l.memo) linkReasons.push({ linkId, sourceId: src, targetId: tgt, reason: l.memo });
    }
  }

  // 5) 프롬프트 메모 카드와 그 선. 같은 동기 실행이라 되돌리기 한 번에 카드와 함께 되돌아간다.
  //    작성자는 요청한 사용자(스토어 기본값)다. 사용자가 쓴 문장이라 메모 정책(K9)을 지킨다
  let memoId: string | undefined;
  const memoLinkIds: string[] = [];
  if (withMemo && cardIds.length) {
    memoId = cv.addMemo!(promptText, positions.get(PROMPT_MEMO_KEY) ?? origin, undefined, false) || undefined;
    if (memoId) {
      for (const key of memoTargets) {
        const target = keyToUuid.get(key);
        const linkId = target ? cv.addLink(memoId, target) : undefined;
        if (linkId) memoLinkIds.push(linkId);
      }
    }
  }

  return { cardIds, linkIds, linkReasons, skipped, ...(memoId ? { memoId } : {}), memoLinkIds };
}
