// 홈 화면 캔버스 축소 미리보기(썸네일)의 데이터 모델과 레이아웃 · 연결선 · viewBox 계산 유틸리티.
import { UNIT_TO_BIL, type Doc, type SourceTable } from "../api";
import { matchDashEvidencePair } from "../local/dashboard";
import type { Card, Link } from "../stores/canvas";
import { isSummaryEvidenceLink } from "./summaryCard";

export interface PreviewCard {
  id: string;
  kind: Card["kind"];
  x: number;
  y: number;
  memo?: string;
  /** 공시 표 카드(table) */
  tableId?: string;
  rows?: number[];
  cols?: number[];
  vcol?: number;
  edits?: Record<string, number | null>;
  /** 문서 카드(doc) */
  docId?: string;
  docKind?: string;
  doc?: Doc;
  /** 메모 카드(memo) */
  author?: string;
  text?: string;
  /** 대시보드 카드(dash) */
  panel?: string;
  /** 크기 추정용 보조 필드(테스트 · 경량 스냅샷 호환) */
  rowCount?: number;
  textLen?: number;
  hasMemo?: boolean;
  /** 비교·시각화 카드의 원본 표 카드 ID 목록 */
  sources?: string[];
}

export interface PreviewLink {
  id: string;
  source: string;
  target: string;
  hasMemo?: boolean;
}

export interface CanvasPreview {
  updatedAt?: string;
  cards: PreviewCard[];
  links: PreviewLink[];
}

export interface ThumbnailCard {
  id: string;
  kind: Card["kind"];
  /** 카드 성격색 키: dart · ir · news · internal · doc · memo · viz · ai(AI 정리) */
  src: string;
  x: number;
  y: number;
  w: number;
  h: number;
  card: PreviewCard;
}

export interface ThumbnailEdge {
  id: string;
  kind: "src" | "link";
  path: string;
  hasMemo: boolean;
  midX: number;
  midY: number;
}

export interface ThumbnailLayout {
  viewBox: string;
  boxX: number;
  boxY: number;
  boxW: number;
  boxH: number;
  /** 축소 비율에 따라 선 굵기가 사라지지 않도록 보정하는 계수(최소 1) */
  strokeScale: number;
  cards: ThumbnailCard[];
  edges: ThumbnailEdge[];
}

const MIN_VIEW_W = 1120;
const MIN_VIEW_H = 700; // 16:10 썸네일 비율

const clamp = (n: number, min: number, max: number) => Math.min(max, Math.max(min, n));

/** 카드 목록·연결 목록에서 썸네일용 미리보기 스냅샷을 만든다. */
export function buildCanvasPreview(
  cards: Card[],
  links: Link[],
  docOf: (docId: string) => Doc | undefined,
  updatedAt?: string,
): CanvasPreview {
  return {
    updatedAt,
    cards: cards.map((c) => {
      const base: PreviewCard = {
        id: c.id,
        kind: c.kind,
        x: c.x,
        y: c.y,
        memo: c.kind !== "memo" ? c.memo : undefined,
        hasMemo: c.kind !== "memo" && !!c.memo,
      };
      if (c.kind === "table") {
        base.tableId = c.tableId;
        base.rows = [...c.rows];
        base.cols = [...c.cols];
        base.vcol = c.vcol;
        base.edits = { ...c.edits };
        base.rowCount = c.rows.length;
      } else if (c.kind === "doc") {
        const doc = docOf(c.docId);
        base.docId = c.docId;
        base.docKind = doc?.kind;
        base.doc = doc;
      } else if (c.kind === "memo") {
        base.author = c.author;
        base.text = c.text;
        base.textLen = c.text.trim().length;
      } else if (c.kind === "summary") {
        base.text = c.text;
      } else if (c.kind === "dash") {
        base.panel = c.panel;
      } else if (c.kind === "compare" || c.kind === "chart") {
        base.sources = [...c.sources];
      }
      return base;
    }),
    links: links.map((l) => ({ id: l.id, source: l.source, target: l.target, hasMemo: !!l.memo })),
  };
}

/** 카드 종류와 내용량에 맞춰 실제 캔버스 비율에 가까운 크기를 추정한다. */
export function estimateCardSize(card: PreviewCard): { w: number; h: number } {
  switch (card.kind) {
    case "table": {
      const rows = card.rows?.length ?? card.rowCount ?? 5;
      const cols = card.cols?.length ?? 2;
      const w = clamp(360 + cols * 75, 420, 560);
      const h = clamp(128 + Math.min(rows, 8) * 32 + (card.memo || card.hasMemo ? 56 : 0), 220, 440);
      return { w, h };
    }
    case "summary":
      return { w: 380, h: 300 };
    case "compare":
      return { w: 520, h: 360 };
    case "chart":
      return { w: 460, h: 340 };
    case "dash":
      return { w: 560, h: 380 };
    case "doc":
      return { w: 360, h: card.doc?.figures?.length ? 330 : 250 };
    case "memo": {
      const len = card.text?.trim().length ?? card.textLen ?? 30;
      return { w: 300, h: clamp(110 + Math.ceil(Math.max(1, len) / 24) * 22, 145, 250) };
    }
  }
}

/** 카드 성격색 키(style.css의 --c-* 토큰과 짝을 이룸). */
export function previewSrcOf(card: PreviewCard): string {
  if (card.kind === "table") return "dart";
  if (card.kind === "memo") return "memo";
  if (card.kind === "summary") return "ai";
  if (card.kind === "doc") {
    const k = card.doc?.kind ?? card.docKind;
    if (k === "ar" || k === "ir" || k === "prelim") return "ir";
    if (k === "dart") return "dart";
    if (k === "news") return "news";
    if (k === "internal") return "internal";
    return "doc";
  }
  return "viz";
}

function edgeCurve(from: ThumbnailCard, to: ThumbnailCard): { path: string; midX: number; midY: number } {
  const fromCx = from.x + from.w / 2, fromCy = from.y + from.h / 2;
  const toCx = to.x + to.w / 2, toCy = to.y + to.h / 2;
  const dx = toCx - fromCx, dy = toCy - fromCy;
  const halfW = (from.w + to.w) / 2, halfH = (from.h + to.h) / 2;
  const vertical = (Math.abs(dx) < halfW && Math.abs(dy) >= halfH)
    || (Math.abs(dx) < halfW && Math.abs(dy) / Math.max(1, halfH) > Math.abs(dx) / Math.max(1, halfW));
  if (vertical) {
    const topToBottom = dy >= 0;
    const x1 = fromCx;
    const y1 = topToBottom ? from.y + from.h : from.y;
    const x2 = toCx;
    const y2 = topToBottom ? to.y : to.y + to.h;
    const dir = topToBottom ? 1 : -1;
    const offset = Math.max(48, Math.abs(y2 - y1) * 0.42);
    const c1y = y1 + dir * offset;
    const c2y = y2 - dir * offset;
    return {
      path: `M ${x1} ${y1} C ${x1} ${c1y}, ${x2} ${c2y}, ${x2} ${y2}`,
      midX: (x1 + x2) / 2,
      midY: (y1 + y2) / 2,
    };
  }
  const leftToRight = dx >= 0;
  const x1 = leftToRight ? from.x + from.w : from.x;
  const y1 = fromCy;
  const x2 = leftToRight ? to.x : to.x + to.w;
  const y2 = toCy;
  const dir = leftToRight ? 1 : -1;
  const offset = Math.max(48, Math.abs(x2 - x1) * 0.42);
  const c1x = x1 + dir * offset;
  const c2x = x2 - dir * offset;
  return {
    path: `M ${x1} ${y1} C ${c1x} ${y1}, ${c2x} ${y2}, ${x2} ${y2}`,
    midX: (x1 + x2) / 2,
    midY: (y1 + y2) / 2,
  };
}

/** 미리보기 카드·연결선 목록으로부터 캔버스 스테이지 크기(viewBox), 카드 배치, 연결선 경로를 계산한다. */
export function computeThumbnailLayout(preview: CanvasPreview | null | undefined): ThumbnailLayout | null {
  if (!preview || !preview.cards.length) return null;

  const cards: ThumbnailCard[] = preview.cards.map((c) => {
    const { w, h } = estimateCardSize(c);
    return {
      id: c.id,
      kind: c.kind,
      src: previewSrcOf(c),
      x: c.x,
      y: c.y,
      w,
      h,
      card: c,
    };
  });

  const byId = new Map(cards.map((c) => [c.id, c]));
  const edges: ThumbnailEdge[] = [];

  for (const c of preview.cards) {
    if ((c.kind === "compare" || c.kind === "chart") && c.sources?.length) {
      const target = byId.get(c.id);
      if (!target) continue;
      for (const sid of c.sources) {
        const source = byId.get(sid);
        if (!source) continue;
        const curve = edgeCurve(source, target);
        edges.push({ id: `src-${sid}-${c.id}`, kind: "src", hasMemo: false, ...curve });
      }
    }
  }

  for (const l of preview.links) {
    const source = byId.get(l.source);
    const target = byId.get(l.target);
    if (!source || !target) continue;
    const evPair = !l.hasMemo ? matchDashEvidencePair(source.card, target.card) : null;
    if (evPair) {
      const evSource = byId.get(evPair.table.id) ?? source;
      const evTarget = byId.get(evPair.dash.id) ?? target;
      const curve = edgeCurve(evSource, evTarget);
      edges.push({ id: `src-${l.id}`, kind: "src", hasMemo: false, ...curve });
      continue;
    }
    if (isSummaryEvidenceLink({ source: l.source, target: l.target, memo: l.hasMemo ? "m" : undefined }, (id) => byId.get(id)?.kind)) {
      edges.push({ id: `src-${l.id}`, kind: "src", hasMemo: false, ...edgeCurve(source, target) });
      continue;
    }
    const curve = edgeCurve(source, target);
    edges.push({ id: `lnk-${l.id}`, kind: "link", hasMemo: !!l.hasMemo, ...curve });
  }

  const minX = Math.min(...cards.map((c) => c.x));
  const minY = Math.min(...cards.map((c) => c.y));
  const maxX = Math.max(...cards.map((c) => c.x + c.w));
  const maxY = Math.max(...cards.map((c) => c.y + c.h));

  const contentW = Math.max(1, maxX - minX);
  const contentH = Math.max(1, maxY - minY);
  const pad = Math.max(80, Math.round(Math.max(contentW, contentH) * 0.08));

  const boxW = Math.max(MIN_VIEW_W, contentW + pad * 2);
  const boxH = Math.max(MIN_VIEW_H, contentH + pad * 2);
  const cx = (minX + maxX) / 2;
  const cy = (minY + maxY) / 2;
  const boxX = Math.round(cx - boxW / 2);
  const boxY = Math.round(cy - boxH / 2);
  const strokeScale = Math.max(1, Math.max(boxW / MIN_VIEW_W, boxH / MIN_VIEW_H));

  return {
    viewBox: `${boxX} ${boxY} ${Math.round(boxW)} ${Math.round(boxH)}`,
    boxX,
    boxY,
    boxW: Math.round(boxW),
    boxH: Math.round(boxH),
    strokeScale,
    cards,
    edges,
  };
}

/** 비교·시각화 카드 미리보기용 요약 데이터: 원본 표 카드들에서 회사별 주요 계정(십억원 환산)을 동기 추출한다. */
export interface PreviewCompareSummary {
  companies: string[];
  lines: { label: string; values: (number | null)[] }[];
  maxAbs: number;
}

export function buildCompareSummary(
  sourceIds: string[] | undefined,
  allCards: PreviewCard[],
  tableInfoOf: (tableId: string) => SourceTable | null,
): PreviewCompareSummary {
  const srcCards = (sourceIds ?? [])
    .map((id) => allCards.find((c) => c.id === id && c.kind === "table"))
    .filter((c): c is PreviewCard => !!c && !!c.tableId);

  const tables = srcCards
    .map((c) => {
      const t = tableInfoOf(c.tableId!);
      if (!t) return null;
      const factor = UNIT_TO_BIL[t.unit] ?? 1;
      const vcol = c.vcol ?? c.cols?.[0] ?? 0;
      const rows = (c.rows?.length ? c.rows : t.rows.map((r) => r.r))
        .filter((r) => t.rows[r])
        .map((r) => {
          const k = `${r},${vcol}`;
          const raw = c.edits && k in c.edits ? c.edits[k] : t.rows[r].values[vcol];
          return { label: t.rows[r].label.trim(), val: raw == null ? null : raw * factor };
        });
      return { company: t.company, rows };
    })
    .filter((x): x is { company: string; rows: { label: string; val: number | null }[] } => !!x);

  const companies = tables.map((t) => t.company);
  if (!tables.length) return { companies: [], lines: [], maxAbs: 1 };

  const labelOrder: string[] = [];
  const seen = new Set<string>();
  for (const t of tables) {
    for (const r of t.rows) {
      if (!seen.has(r.label)) {
        seen.add(r.label);
        labelOrder.push(r.label);
      }
    }
  }

  const lines = labelOrder
    .map((label) => ({
      label,
      values: tables.map((t) => t.rows.find((r) => r.label === label)?.val ?? null),
    }))
    .filter((l) => l.values.some((v) => v != null))
    .slice(0, 5);

  const maxAbs = Math.max(1, ...lines.flatMap((l) => l.values.map((v) => Math.abs(v ?? 0))));
  return { companies, lines, maxAbs };
}
