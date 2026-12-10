// IR·공시 문서 카드를 보고서 형태(목차 · 마크다운/구조화 본문 · 인라인 표 · 근거 강조)로 구성하기 위한 순수 유틸(#494, #524)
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

export interface InlineToken {
  type: "text" | "bold" | "italic" | "code";
  text: string;
}

export interface ListItem {
  marker: string;
  text: string;
}

export type CalloutKind = "chart" | "vision" | "figure" | "note" | "quote";

export type ReportBlock =
  | { type: "heading"; level: 1 | 2 | 3; text: string }
  | { type: "paragraph"; text: string }
  | { type: "list"; ordered: boolean; items: ListItem[] }
  | { type: "mdtable"; headers: string[]; rows: string[][] }
  | { type: "table"; tableId: string; title: string; xbrl: boolean; vlm: boolean }
  | { type: "callout"; kind: CalloutKind; label: string; text: string }
  | { type: "vision"; title: string; subtitle: string; lead: string; chips: string[]; lines: string[] }
  | { type: "footnote"; text: string }
  | { type: "hr" };

export interface ParsedDocCite {
  docId: string;
  figureIdx?: number;
  unitId?: string;
}

export interface ExtraUnitTable {
  tableId: string;
  xbrl: boolean;
}

/** XBRL 공시 표 ID(예: 20260318000532:D210000)인지 판정한다. 원문 표(dart:...#t3)는 제외. */
export function isXbrlTableId(tableId: string): boolean {
  const id = tableId.trim();
  return /^\d{14}:D\d{5,6}$/.test(id);
}

/** 표 셀이 숫자 · 비율 · 기호('-') 등 우측 정렬 대상인지 판정한다. */
export function isNumericCell(raw: string): boolean {
  const t = raw.trim();
  if (!t) return false;
  if (/^[-–—−]$/.test(t)) return true;
  return /^[+-]?\(?[\d,]+(?:\.\d+)?\)?(?:\s*(?:%|%p|배|원|천원|백만원|십억원|억원|조원|명|건|주))?$/.test(t);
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

/** 문서 카드 · 원본 창의 보기(#783): 적재 요약 또는 원문 */
export type DocView = "summary" | "original";

/** 화면에 보일 적재 요약(#783). 비었거나 제목과 같으면 요약이 없는 것으로 본다 */
export function docSummary(doc: { title: string; summary?: string | null } | null | undefined): string {
  const s = doc?.summary?.trim() ?? "";
  return s && s !== doc?.title ? s : "";
}

/** 처음 보기(#783): 근거 이동(unitId)으로 열리면 강조할 대목이 있는 원문, 아니면 요약이 있을 때 요약 */
export function initialDocView(summary: string, unitId?: string | null): DocView {
  return summary && !unitId ? "summary" : "original";
}

/**
 * 문서 정보가 다시 들어올 때의 보기(#783). 같은 문서가 나중에 요약과 함께 다시 등록되면(registerDoc · cacheServerDoc)
 * 사용자가 직접 바꾸거나 근거 이동으로 원문을 연 적이 없을 때만 처음 보기 규칙을 다시 따른다
 */
export function docViewOnUpdate(current: DocView, summary: string, unitId: string | null | undefined, userChose: boolean): DocView {
  return userChose ? current : initialDocView(summary, unitId);
}

/** 요약 버전의 프롬프트 판(`dart-summary-1:모델` → `dart-summary-1`). 모델 이름은 툴팁으로만 둔다 */
export function summaryVersionLabel(v?: string | null): string {
  return v?.split(":")[0].trim() ?? "";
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

// 인라인 마크다운(**bold**, __bold__, *italic*, `code`)을 안전한 토큰 배열로 분해한다
const INLINE_RE = /(\*\*[^*\n]+?\*\*|__[^_\n]+?__|`[^`\n]+?`|\*[^*\n]+?\*)/g;

export function parseInline(text: string): InlineToken[] {
  if (!text) return [];
  const tokens: InlineToken[] = [];
  let last = 0;
  for (const m of text.matchAll(INLINE_RE)) {
    const idx = m.index ?? 0;
    if (idx > last) tokens.push({ type: "text", text: text.slice(last, idx) });
    const raw = m[0];
    if ((raw.startsWith("**") && raw.endsWith("**")) || (raw.startsWith("__") && raw.endsWith("__"))) {
      tokens.push({ type: "bold", text: raw.slice(2, -2) });
    } else if (raw.startsWith("`") && raw.endsWith("`")) {
      tokens.push({ type: "code", text: raw.slice(1, -1) });
    } else if (raw.startsWith("*") && raw.endsWith("*")) {
      tokens.push({ type: "italic", text: raw.slice(1, -1) });
    } else {
      tokens.push({ type: "text", text: raw });
    }
    last = idx + raw.length;
  }
  if (last < text.length) tokens.push({ type: "text", text: text.slice(last) });
  return tokens;
}

const VISION_PREFIX_RE = /^\[VLM\s*판독,\s*확인\s*필요\]\s*/;
const TABLE_LINE_RE = /^[-*•]?\s*\[(?:(?:원문|공시)\s*)?표\s+([^\]]+)\]\s*(.*)$/;
const FIGURE_LINE_RE = /^\[그림\s*설명\]\s*(.*)$/;
const CHART_LINE_RE = /^[-*•]?\s*\[차트\s*안\s*글자\]\s*(.*)$/;
const LLM_NOTE_RE = /^\[LLM\s*주석\]\s*(.*)$/;
const MD_HEADING_RE = /^(#{1,4})\s+(.+)$/;
const VISION_SHORT = 30;
const VISION_CHIPS_MAX = 6;
export const VISION_LINES_SHOWN = 8;
const ROMAN_HEADING_RE = /^(?:[IVX]+\.|제\s*\d+\s*[장절편])\s+(.+)$/;
const KO_HEADING_2_RE = /^(?:[■◆▶]|【[^】]+】)\s*(.+)$/;
const KO_HEADING_3_RE = /^□\s+(.+)$/;
const NUM_SECTION_HEAD_RE = /^(\d+(?:\.\d+)*\.)\s+(.+)$/;
const SUB_SECTION_HEAD_RE = /^(\(\d+\)|[가-힣]\.)\s+(.+)$/;
const HR_RE = /^(?:---+|\*\*\*+|===+)$/;
const QUOTE_RE = /^>\s?(.*)$/;
const FOOTNOTE_RE = /^(?:※|주\s*\d*\)|\(주\s*\d*\)|\(?\s*단위\s*[:：])/;
const UNORDERED_RE = /^([-*•▪◦·])\s+(.+)$/;
const ORDERED_RE = /^(\d+\.|\(\d+\)|[가-힣]\.|[①-⑳])\s+(.+)$/;
const MD_TABLE_SEP_RE = /^(?:\|\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)*\||:?-+(?:-):?\s*(?:\|\s*:?-{2,}:?\s*)+)$/;

function splitPipeRow(line: string): string[] {
  let s = line.trim();
  if (s.startsWith("|")) s = s.slice(1);
  if (s.endsWith("|") && !s.endsWith("\\|")) s = s.slice(0, -1);
  return s.split(/(?<!\\)\|/).map((c) => c.replace(/\\\|/g, "|").trim());
}

function isPipeTableLine(line: string): boolean {
  if (!line.includes("|")) return false;
  if (TABLE_LINE_RE.test(line) || VISION_PREFIX_RE.test(line) || CHART_LINE_RE.test(line)) return false;
  const cells = splitPipeRow(line);
  const enclosedSingle = line.startsWith("|") && line.endsWith("|") && cells.length === 1;
  return (cells.length >= 2 || enclosedSingle) && cells.some((c) => c.length > 0);
}

function endsSentence(line: string): boolean {
  return /[.!?。다음함됨임요)\]]$/.test(line.trim());
}

/** 짧은 독립 소제목 줄인지 판별(다음 줄이 본문·표·목록이고, 마침표로 끝나지 않는 짧은 명사형 줄) */
function isStandaloneSubheading(line: string, nextLine: string, nextNextLine = ""): boolean {
  if (!nextLine || line.length < 3 || line.length > 34) return false;
  if (line.includes("|")) return false;
  if (/[.!?。,:;]$/.test(line)) return false;
  if (isNumericCell(line) || /^\d[\d,.\s%-]*$/.test(line)) return false;
  // 다음 줄이 더 긴 본문이거나 표/목록/표식일 때만 소제목으로 승격
  return nextLine.length > line.length + 8
    || TABLE_LINE_RE.test(nextLine)
    || VISION_PREFIX_RE.test(nextLine)
    || UNORDERED_RE.test(nextLine)
    || ORDERED_RE.test(nextLine)
    || (isPipeTableLine(nextLine) && MD_TABLE_SEP_RE.test(nextNextLine));
}

/**
 * 원문 단위 본문(text)을 보고서 마크다운·구조 블록으로 파싱한다.
 * - GFM 마크다운(헤딩 · 목록 · 인용 · 표 · 구분선 · 인라인 서식)
 * - 적재기 표식([원문 표 ID] · [공시 표 ID] · [VLM 판독, 확인 필요] · [그림 설명] · [차트 안 글자] · [LLM 주석])
 * - 적재기 파이프 표(구분선 없는 'a | b | c' 2줄 이상 연속) 및 한국어 보고서 소제목 · 각주
 */
const isShort = (t: string) => [...t].length <= VISION_SHORT;

export function visionBlock(texts: string[], media: boolean): Extract<ReportBlock, { type: "vision" }> {
  const out = { type: "vision" as const, title: "", subtitle: "", lead: "", chips: [] as string[], lines: texts };
  if (texts.length < 2 || !isShort(texts[0])) return out;
  let k = 1;
  out.title = texts[0];
  if (isShort(texts[k])) out.subtitle = texts[k++];
  if (k < texts.length && !isShort(texts[k])) out.lead = texts[k++];
  const rest = texts.slice(k);
  const chips = !media && rest.length > 0 && rest.length <= VISION_CHIPS_MAX && rest.every(isShort);
  return { ...out, chips: chips ? rest : [], lines: chips ? [] : rest };
}

export function parseReportBlocks(raw: string): ReportBlock[] {
  const normalized = (raw ?? "").replace(/\r\n?/g, "\n").trim();
  if (!normalized) return [];
  const lines = normalized.split("\n");
  const blocks: ReportBlock[] = [];

  let i = 0;
  while (i < lines.length) {
    const line = lines[i].trim();
    if (!line) {
      i++;
      continue;
    }

    // 1. 구분선
    if (HR_RE.test(line)) {
      blocks.push({ type: "hr" });
      i++;
      continue;
    }

    // 2. [VLM 판독, 확인 필요] 접두어 처리 (표 · 그림 설명 · 일반 VLM 문단)
    const hasVision = VISION_PREFIX_RE.test(line);
    const body = hasVision ? line.replace(VISION_PREFIX_RE, "").trim() : line;

    // 3. [원문 표 ID] / [공시 표 ID] / [표 ID]
    const tbl = TABLE_LINE_RE.exec(body);
    if (tbl) {
      const tableId = tbl[1].trim();
      const title = tbl[2].trim() || tableId;
      blocks.push({ type: "table", tableId, title, xbrl: isXbrlTableId(tableId), vlm: hasVision });
      i++;
      continue;
    }

    // 4. [그림 설명] / [차트 안 글자] / [LLM 주석] / VLM 일반 문단
    const fig = FIGURE_LINE_RE.exec(body);
    if (fig) {
      if (fig[1].trim()) {
        blocks.push({ type: "callout", kind: "figure", label: hasVision ? "그림 설명 · 이미지에서 추출" : "그림 설명", text: fig[1].trim() });
      }
      i++;
      continue;
    }
    const chart = CHART_LINE_RE.exec(body);
    if (chart) {
      if (chart[1].trim()) {
        blocks.push({ type: "callout", kind: "chart", label: "차트 텍스트", text: chart[1].trim() });
      }
      i++;
      continue;
    }
    const note = LLM_NOTE_RE.exec(body);
    if (note) {
      if (note[1].trim()) {
        blocks.push({ type: "callout", kind: "note", label: "주석", text: note[1].trim() });
      }
      i++;
      continue;
    }
    if (hasVision) {
      const texts = body ? [body] : [];
      i++;
      while (i < lines.length) {
        const next = lines[i].trim();
        if (!next) { i++; continue; }
        const rest = next.replace(VISION_PREFIX_RE, "").trim();
        if (!VISION_PREFIX_RE.test(next) || TABLE_LINE_RE.test(rest) || FIGURE_LINE_RE.test(rest)
          || CHART_LINE_RE.test(rest) || LLM_NOTE_RE.test(rest)) break;
        if (rest) texts.push(rest);
        i++;
      }
      const after = (lines[i] ?? "").trim();
      const afterBody = after.replace(VISION_PREFIX_RE, "").trim();
      const media = VISION_PREFIX_RE.test(after) && (TABLE_LINE_RE.test(afterBody) || FIGURE_LINE_RE.test(afterBody));
      if (texts.length) blocks.push(visionBlock(texts, media));
      continue;
    }

    // 5. 마크다운 헤딩 (# ~ ####) 및 한국어 보고서 제목 계층 (장 > 절 > 소제목)
    const mdHead = MD_HEADING_RE.exec(line);
    if (mdHead) {
      const level = Math.min(3, mdHead[1].length) as 1 | 2 | 3;
      blocks.push({ type: "heading", level, text: mdHead[2].trim() });
      i++;
      continue;
    }
    if (ROMAN_HEADING_RE.test(line) && line.length <= 70 && !/[.!?]$/.test(line)) {
      blocks.push({ type: "heading", level: 1, text: line });
      i++;
      continue;
    }
    const koHead2 = KO_HEADING_2_RE.exec(line);
    if (koHead2 && line.length <= 80 && !/[.!?]$/.test(line)) {
      const text = line.startsWith("【") ? line.replace(/^【|】$/g, "").trim() : koHead2[1].trim();
      blocks.push({ type: "heading", level: 2, text });
      i++;
      continue;
    }
    const koHead3 = KO_HEADING_3_RE.exec(line);
    if (koHead3 && line.length <= 70 && !/[.!?]$/.test(line)) {
      blocks.push({ type: "heading", level: 3, text: koHead3[1].trim() });
      i++;
      continue;
    }
    // '1. 사업의 개요' / '(1) 무선 사업'처럼 바로 다음 줄이 같은 단계 번호 목록이 아니면 소제목으로 승격
    const nextTrimmed = (lines[i + 1] ?? "").trim();
    if (NUM_SECTION_HEAD_RE.test(line) && line.length <= 52 && !/[.!?]$/.test(line) && !NUM_SECTION_HEAD_RE.test(nextTrimmed)) {
      blocks.push({ type: "heading", level: 2, text: line });
      i++;
      continue;
    }
    if (SUB_SECTION_HEAD_RE.test(line) && line.length <= 52 && !/[.!?]$/.test(line) && !SUB_SECTION_HEAD_RE.test(nextTrimmed)) {
      blocks.push({ type: "heading", level: 3, text: line });
      i++;
      continue;
    }

    // 6. 마크다운 인용 (> ...)
    if (QUOTE_RE.test(line)) {
      const qLines: string[] = [];
      while (i < lines.length && QUOTE_RE.test(lines[i].trim())) {
        qLines.push(QUOTE_RE.exec(lines[i].trim())![1].trim());
        i++;
      }
      const qText = qLines.filter(Boolean).join("\n");
      if (qText) blocks.push({ type: "callout", kind: "quote", label: "인용", text: qText });
      continue;
    }

    // 7. GFM 마크다운 표(| a | b | + |---|---|)만 mdtable로 파싱한다.
    // 구분선이 없는 적재기 파이프 행은 빈 셀이 이미 제거돼 열이 밀릴 수 있으므로 억지로 표 재구성하지 않고 안전 텍스트로 유지한다(#524).
    if (isPipeTableLine(line)) {
      const nextLine = (lines[i + 1] ?? "").trim();
      if (MD_TABLE_SEP_RE.test(nextLine)) {
        const headers = splitPipeRow(line);
        i += 2;
        const rows: string[][] = [];
        while (i < lines.length) {
          const cur = lines[i].trim();
          if (!cur || !isPipeTableLine(cur) || MD_TABLE_SEP_RE.test(cur)) break;
          rows.push(splitPipeRow(cur));
          i++;
        }
        const width = Math.max(headers.length, ...rows.map((r) => r.length));
        const pad = (r: string[]) => (r.length < width ? [...r, ...Array(width - r.length).fill("")] : r);
        blocks.push({ type: "mdtable", headers: pad(headers), rows: rows.map(pad) });
        continue;
      }
    }

    // 8. 각주 · 단위 줄 (※, 주1), (주), (단위 : ...))
    if (FOOTNOTE_RE.test(line)) {
      blocks.push({ type: "footnote", text: line });
      i++;
      continue;
    }

    // 9. 순서 목록 / 비순서 목록
    const ord = ORDERED_RE.exec(line);
    if (ord) {
      const items: ListItem[] = [];
      while (i < lines.length) {
        const cur = lines[i].trim();
        const m = ORDERED_RE.exec(cur);
        if (!m) break;
        items.push({ marker: m[1], text: m[2].trim() });
        i++;
      }
      blocks.push({ type: "list", ordered: true, items });
      continue;
    }
    const unord = UNORDERED_RE.exec(line);
    if (unord) {
      const items: ListItem[] = [];
      while (i < lines.length) {
        const cur = lines[i].trim();
        const m = UNORDERED_RE.exec(cur);
        if (!m || TABLE_LINE_RE.test(cur) || CHART_LINE_RE.test(cur)) break;
        items.push({ marker: "•", text: m[2].trim() });
        i++;
      }
      blocks.push({ type: "list", ordered: false, items });
      continue;
    }

    // 10. 짧은 독립 소제목 줄 승격 (예: '매출 및 영업이익 현황' 다음 긴 본문/표가 올 때)
    if (isStandaloneSubheading(line, nextTrimmed, (lines[i + 2] ?? "").trim())) {
      blocks.push({ type: "heading", level: 3, text: line });
      i++;
      continue;
    }

    // 11. 일반 문단: 빈 줄이 없는 적재 텍스트에서도 문장이 끝난 줄은 문단으로 끊어 텍스트 벽을 방지
    // 구분선 없는 파이프 행은 각 행이 독립된 행이므로 서로 합치지 않고 줄마다 유지한다
    const para: string[] = [line];
    i++;
    if (!isPipeTableLine(line)) {
      while (i < lines.length) {
        const cur = lines[i].trim();
        if (!cur) break;
        if (
          HR_RE.test(cur) ||
          VISION_PREFIX_RE.test(cur) ||
          TABLE_LINE_RE.test(cur) ||
          FIGURE_LINE_RE.test(cur) ||
          CHART_LINE_RE.test(cur) ||
          LLM_NOTE_RE.test(cur) ||
          MD_HEADING_RE.test(cur) ||
          (ROMAN_HEADING_RE.test(cur) && cur.length <= 70 && !/[.!?]$/.test(cur)) ||
          (KO_HEADING_2_RE.test(cur) && cur.length <= 80 && !/[.!?]$/.test(cur)) ||
          (KO_HEADING_3_RE.test(cur) && cur.length <= 70 && !/[.!?]$/.test(cur)) ||
          QUOTE_RE.test(cur) ||
          FOOTNOTE_RE.test(cur) ||
          ORDERED_RE.test(cur) ||
          UNORDERED_RE.test(cur) ||
          isPipeTableLine(cur)
        ) {
          break;
        }
        const prev = para[para.length - 1];
        if (endsSentence(prev) && prev.length >= 28) break;
        para.push(cur);
        i++;
      }
    }
    blocks.push({ type: "paragraph", text: para.join(" ") });
  }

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
