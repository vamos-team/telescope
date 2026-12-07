// IR·공시 문서 카드를 보고서 형태(목차 · 섹션 · 문단 · 표 참조 · 근거 강조)로 구성하기 위한 순수 유틸(#494)
import type { DocUnit } from "../sync/http";

export interface TocEntry {
  index: number;
  unitId: string;
  page: number | null;
  /** 화면 표시용 짧은 제목(장 > 절이면 절 이름, 없으면 전체 제목 또는 unitId) */
  title: string;
  /** 원문 단위 전체 제목 */
  fullTitle: string;
  /** DART 공시처럼 '장 > 절' 구조일 때 장 이름. 없으면 빈 문자열 */
  chapter: string;
}

export interface TocGroup {
  chapter: string;
  items: TocEntry[];
}

export interface TocPreviewItem {
  index: number;
  unitId: string;
  badge: string;
  title: string;
}

export type ReportBlock =
  | { type: "heading"; text: string }
  | { type: "paragraph"; text: string }
  | { type: "table"; tableId: string; title: string; xbrl: boolean }
  | { type: "chart"; text: string };

export interface ParsedDocCite {
  docId: string;
  figureIdx?: number;
  unitId?: string;
}

/** XBRL 공시 표 ID(예: 20260318000532:D210000)인지 판정한다. 원문 표(dart:...#t3)는 제외. */
export function isXbrlTableId(tableId: string): boolean {
  const id = tableId.trim();
  return /^\d{14}:D\d{5,6}$/.test(id);
}

/** 원문 단위 제목에서 '장 > 절'을 나눈다. */
export function splitUnitTitle(rawTitle: string): { chapter: string; section: string } {
  const t = rawTitle.trim();
  if (!t) return { chapter: "", section: "" };
  const idx = t.indexOf(">");
  if (idx < 0) return { chapter: "", section: t };
  const chapter = t.slice(0, idx).trim();
  const section = t.slice(idx + 1).trim();
  return { chapter, section: section || chapter };
}

/** 단위 하나의 표시 라벨(드롭다운 · 헤더용). */
export function unitDisplayLabel(u: Pick<DocUnit, "unitId" | "page" | "title">, index?: number): string {
  const page = u.page != null ? `p.${u.page}` : "";
  const title = u.title.trim();
  const joined = [page, title].filter(Boolean).join(" · ");
  if (joined) return joined;
  return index !== undefined ? `섹션 ${index + 1}` : u.unitId;
}

/**
 * 단위 목록을 보고서 목차 그룹으로 묶는다.
 * - DART 공시처럼 '장 > 절' 제목이 있으면 연속된 같은 장끼리 묶는다.
 * - IR·잠정실적처럼 장 구분이 없으면 단일 그룹(chapter: "")으로 돌려준다.
 */
export function buildDocToc(units: DocUnit[]): TocGroup[] {
  const groups: TocGroup[] = [];
  for (let i = 0; i < units.length; i++) {
    const u = units[i];
    const { chapter, section } = splitUnitTitle(u.title);
    const title = section || (u.page != null ? `${u.page}쪽` : `섹션 ${i + 1}`);
    const entry: TocEntry = {
      index: i,
      unitId: u.unitId,
      page: u.page,
      title,
      fullTitle: u.title.trim() || title,
      chapter,
    };
    const last = groups[groups.length - 1];
    if (last && last.chapter === chapter) {
      last.items.push(entry);
    } else {
      groups.push({ chapter, items: [entry] });
    }
  }
  return groups;
}

/** 접힌 카드에 띄울 보고서 목차 미리보기(상위 limit개 + 나머지 개수). */
export function tocPreview(units: DocUnit[], limit = 4): { items: TocPreviewItem[]; rest: number } {
  const items = units.slice(0, limit).map((u, index) => {
    const { section } = splitUnitTitle(u.title);
    const badge = u.page != null ? `p.${u.page}` : String(index + 1);
    const title = section || (u.page != null ? `${u.page}쪽` : `섹션 ${index + 1}`);
    return { index, unitId: u.unitId, badge, title };
  });
  return { items, rest: Math.max(0, units.length - items.length) };
}

export interface ExtraUnitTable {
  tableId: string;
  xbrl: boolean;
}

const TABLE_LINE_RE = /^[-*•]?\s*\[(?:(?:원문|공시)\s*)?표\s+([^\]]+)\]\s*(.*)$/;
const CHART_LINE_RE = /^[-*•]?\s*\[차트\s*안\s*글자\]\s*(.*)$/;
const HEADING_LINE_RE = /^#{1,4}\s+(.+)$/;

/**
 * 원문 단위 본문(text)을 보고서 블록(소제목 · 문단 · 표 참조 · 차트 텍스트)으로 나눈다.
 * - 빈 줄로 문단을 나누고, 그 안의 '[원문 표 <ID>] <제목>' · '[차트 안 글자]' · 마크다운 제목 줄을 별도 블록으로 분리한다.
 */
export function parseReportBlocks(raw: string): ReportBlock[] {
  const text = (raw ?? "").replace(/\r\n?/g, "\n").trim();
  if (!text) return [];
  const blocks: ReportBlock[] = [];
  const paraBuf: string[] = [];

  const flushPara = () => {
    if (!paraBuf.length) return;
    const joined = paraBuf.join("\n").trim();
    if (joined) blocks.push({ type: "paragraph", text: joined });
    paraBuf.length = 0;
  };

  for (const rawLine of text.split("\n")) {
    const line = rawLine.trim();
    if (!line) {
      flushPara();
      continue;
    }
    const tbl = TABLE_LINE_RE.exec(line);
    if (tbl) {
      flushPara();
      const tableId = tbl[1].trim();
      const title = tbl[2].trim() || tableId;
      blocks.push({ type: "table", tableId, title, xbrl: isXbrlTableId(tableId) });
      continue;
    }
    const chart = CHART_LINE_RE.exec(line);
    if (chart) {
      flushPara();
      const body = chart[1].trim();
      if (body) blocks.push({ type: "chart", text: body });
      continue;
    }
    const head = HEADING_LINE_RE.exec(line);
    if (head) {
      flushPara();
      blocks.push({ type: "heading", text: head[1].trim() });
      continue;
    }
    paraBuf.push(line);
  }
  flushPara();
  return blocks;
}

/**
 * 단위 메타데이터(tableIds) 중 본문 블록에 아직 표시되지 않은 표 목록을 돌려준다.
 * XBRL 공시 표뿐 아니라 IR·DART 원문 표도 표 ID 배지로 빠짐없이 보여 주기 위함이다.
 */
export function extraUnitTables(tableIds: string[] | null | undefined, blocks: ReportBlock[]): ExtraUnitTable[] {
  if (!tableIds?.length) return [];
  const inText = new Set(blocks.filter((b) => b.type === "table").map((b) => b.tableId));
  const seen = new Set<string>();
  const out: ExtraUnitTable[] = [];
  for (const raw of tableIds) {
    const tableId = raw.trim();
    if (!tableId || inText.has(tableId) || seen.has(tableId)) continue;
    seen.add(tableId);
    out.push({ tableId, xbrl: isXbrlTableId(tableId) });
  }
  return out;
}

/**
 * 문서 근거 ID를 해석한다.
 * 예: '[doc:41]' → { docId: '41' }
 *     '[doc:41#f2]' → { docId: '41', figureIdx: 2 }
 *     'doc:41#s12' → { docId: '41', unitId: 's12' }
 *     'doc:41#p3' → { docId: '41', unitId: 'p3' }
 */
export function parseDocCite(raw: string): ParsedDocCite | null {
  const clean = raw.trim().replace(/^\[+|\]+$/g, "");
  if (!clean.startsWith("doc:")) return null;
  const body = clean.slice(4);
  const hashIdx = body.indexOf("#");
  if (hashIdx < 0) {
    return body ? { docId: body } : null;
  }
  const docId = body.slice(0, hashIdx);
  const frag = body.slice(hashIdx + 1);
  if (!docId) return null;
  if (!frag) return { docId };
  const fig = /^f(\d+)$/i.exec(frag);
  if (fig) return { docId, figureIdx: Number(fig[1]) };
  return { docId, unitId: frag };
}
