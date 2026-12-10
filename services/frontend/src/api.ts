// 백엔드(FastAPI)와 같은 타입. 호출은 브라우저 내 구현으로 대신한다.
export interface Row { r: number; label: string; path: string; grp: string; depth: number; notes: string[];
  values: (number | null)[]; acodes: (string | null)[]; conceptId?: string | null; stdConceptId?: string | null;
  // rowKey: `conceptId|축=멤버|…`(축 이름순, 합계 멤버 제외). 같은 키가 둘이면 r로 구분. negated: 화면에서만 부호 반전(values는 원본)
  // units: 서버가 셀별 단위를 내려줄 때(원 · % · 원/shares 등, #353). 없으면 표 단위(SourceTable.unit)를 따른다
  rowKey?: string | null; negated?: boolean; units?: (string | null)[] }
/** 화면 표시값. negated 행만 부호를 뒤집는다 — 편집 저장 · 비교·차트 합계 · 근거 줄 · Agent 입력은 원본 values를 쓴다(#411, #421) */
export const shown = (row: Pick<Row, "negated">, v: number | null | undefined) => v == null || !row.negated ? v ?? null : -v;
export interface ColPeriod { type?: string | null; start?: string | null; end?: string | null }
export interface SourceTable { table_id: string; rcept_no: string; company: string; title: string; title_detail?: string; note_no: string | null;
  rcept_date?: string | null; basis: string; period: string; unit: string; caption: string[]; header_rows: number; label_cols: number;
  cols: string[]; col_periods?: (ColPeriod | null)[]; rows: Row[]; raw: [string, string, number, number, number][][] }
export interface SearchResult { table_id: string; company: string; title: string; title_detail?: string; basis: string; period: string;
  unit: string; score: number; hits: { r: number; label: string; grp: string; why: string }[]; versions?: SearchResult[] }
// value_bil은 원본 부호. 비교·차트 합계와 Agent 입력 모두 원본 값을 쓴다(#421)
export interface Part { card_id: string; cell_id: string; label: string; value_bil: number | null }
export interface CompareLine { label: string; why: string; values: (Part[] | null)[]; concept_id: string | null;
  note: string | null; totals?: (number | null)[]; confirmed?: boolean; recheck?: boolean }
export interface CompareResult { groups: { company: string; basis: string }[]; lines: CompareLine[];
  unmatched: CompareLine[]; warnings: string[] }
export const UNIT_TO_BIL: Record<string, number> = { 원: 1e-9, 천원: 1e-6, 백만원: 1e-3, 십억원: 1, 억원: 0.1 };
export type CanvasEvent = { type: string; [k: string]: unknown };
// 캔버스에 올리는 비정형 자료 (IR·뉴스·사내 자료). 사내 자료는 파서 모델이 만든 요약본
export interface DocFigure { label: string; value: number; unit: string; period: string }
// dart(공시 원문)·prelim(잠정실적)은 서버 공용 문서(#366)에만 있다. documentKey는 서버 공용 문서 키(#399: dart:<rcept>, ir:<corp>:<YYYY>Q<n>, prelim:<rcept>)
export interface Doc { id: string; kind: "dart" | "ir" | "prelim" | "ar" | "news" | "internal"; company: string; title: string; publisher: string; date: string;
  summary: string; figures: DocFigure[]; url: string; tags: string[]; uploaded?: boolean; img?: string; documentKey?: string | null;
  /** 적재 요약을 만든 버전(`프롬프트 판:모델`, #782). 요약이 없거나 응답에 없으면 비어 있다 */
  summaryVersion?: string | null;
  reportUnits?: DocUnitText[] }
// 자료 종류 표시 이름. 색은 data-src(공시 회색, IR·AR 초록, 뉴스 주황, 사내 검정)
export const KIND_LABEL: Record<Doc["kind"], string> = { dart: "공시 원문", ir: "IR", prelim: "잠정실적", ar: "AR", news: "뉴스", internal: "사내 자료" };
// 문서 분기 판정(#400): documentKey(#399)가 있으면 우선, 없으면 IR 제목(1Q26 · 2026Q1 · 2026년 1분기)·공시 원문 제목((2026.09))에서 읽는다
export function docQuarter(d: Pick<Doc, "title" | "documentKey">): string | null {
  const fromKey = d.documentKey ? /(?:^|:)(\d{4})Q([1-4])(?=$|[^0-9])/i.exec(d.documentKey) : null;
  if (fromKey) return `${fromKey[2]}Q${fromKey[1].slice(2)}`;
  const t = d.title ?? "";
  const qFirst = /([1-4])Q(\d{2})(?!\d)/i.exec(t);
  if (qFirst) return `${qFirst[1]}Q${qFirst[2]}`;
  const isoQ = /(\d{4})Q([1-4])(?!\d)/i.exec(t);
  if (isoQ) return `${isoQ[2]}Q${isoQ[1].slice(2)}`;
  const koQ = /(?:\d{2})?(\d{2})년\s*([1-4])분기/.exec(t);
  if (koQ) return `${koQ[2]}Q${koQ[1]}`;
  const dartYm = /\((\d{4})\.(0[1-9]|1[0-2])\)/.exec(t);
  if (dartYm) return `${Math.ceil(Number(dartYm[2]) / 3)}Q${dartYm[1].slice(2)}`;
  return null;
}
// 공시 원문(dart) 문서의 14자리 DART 접수번호(#399). 재무제표 표 열기에 쓴다
export function docRceptNo(d: Pick<Doc, "kind" | "documentKey">): string | null {
  if (d.kind !== "dart" || !d.documentKey) return null;
  return /^dart:(\d{14})$/.exec(d.documentKey)?.[1] ?? null;
}
// IR·잠정실적 제목은 회사명 + 분기만 (전체 제목은 title 속성으로). 그 밖은 원래 제목
export const docTitle = (d: Doc) => displayQuarter(d.kind === "ir" || d.kind === "prelim" ? `${d.company} ${docQuarter(d) ?? d.date.slice(0, 7)}` : d.title);
// 근거 한 줄: 표 셀(공시) 또는 문서 수치·요약. cite가 프롬프트·초안에서 쓰는 근거 ID
export interface Evidence { tag: string; company: string; label: string; value: number | null; unit: string; period: string;
  cite: string; card_id: string; source: "공시" | "IR" | "AR" | "뉴스" | "사내"; text?: string; edited?: boolean;
  published_date?: string; quarter?: number }
export interface AnalystReportSection { heading: string; body: string; cite: string[] }
export interface AnalystReport { title: string; summary: string; sections: AnalystReportSection[] }
export interface Deliverable { id: string; name: string; goal: string; sections: { title: string; tags: string[] }[]; assume: string[] }
export interface Insight { id: string; title: string; concepts: string[]; ai: string; news: string[] }
export interface Analysis { focus: string; tag_names: Record<string, string>; deliverables: Deliverable[]; insights: Insight[];
  questions: { topic: string; tags: string[]; level: string; q: string; why: string }[];
  next_quarter: { label: string; date: string; company: string; actuals: Record<string, number>;
    issues: { id: string; topic: string; title: string; publisher: string; url: string }[] } }
export interface Context { layers: Record<string, string>; hashes: Record<string, string>; messages: { role: string; content: string }[] }

// 로컬 모드: src/local/server.ts의 브라우저 내 구현을 쓴다.
// 서버 공시 모드(FILING_SYNC_MODE=server): 공시 검색·표는 research API로 받고 캐시에 넣어 compare·컨텍스트가 그대로 쓴다.
import { shallowReactive } from "vue";
import { displayQuarter, quarterIndex, withinQuarter } from "./local/period";
import * as local from "./local/server";
import { loadPanelSpecs } from "./local/dashboard";
import { FILING_SYNC_MODE } from "./sync/config";
import { fetchDocumentTable, fetchFilingTable, getDocUnit, listDocUnits, listDocuments, pinLiveNews, searchFilings, searchLiveNews, fetchLiveThumbnails, type DocUnit, type LiveNewsResult, type DocUnitText, type LiveNews, type LiveNewsPin, type LiveNewsSort, type ServerDocumentTable, type ServerFilingSearchItem, type ServerFilingTable } from "./sync/http";
import { SyncError } from "./sync/outbox";

// 공시 표 제목 정규화: XBRL role 코드(D2~D5, 별도 끝 5는 연결 끝 0과 동일)와 원문 제목에서
// 간결한 표 이름(재무상태표 · 손익계산서 · 포괄손익계산서 · 현금흐름표)과 회계 분류 상세(성격별 분류 · 유동/비유동법 · 간접법 등)를 분리한다.
// 옛 공시의 영어 제목이나 시기별 표기 차이("손익계산서, 성격별 분류" vs "손익계산서(성격별) - 연결")도 같은 이름으로 합친다.
export interface TableTitleInfo {
  name: string;
  detail: string;
  shortDetail: string;
}

const ROLE_INFO: Record<string, TableTitleInfo> = {
  D210000: { name: "재무상태표", detail: "유동/비유동법", shortDetail: "유동/비유동법" },
  D220000: { name: "재무상태표", detail: "유동성 배열법", shortDetail: "유동성 배열법" },
  D310000: { name: "손익계산서", detail: "기능별 분류", shortDetail: "기능별" },
  D320000: { name: "손익계산서", detail: "성격별 분류", shortDetail: "성격별" },
  D410000: { name: "포괄손익계산서", detail: "", shortDetail: "" },
  D420000: { name: "포괄손익계산서", detail: "", shortDetail: "" },
  D430000: { name: "포괄손익계산서", detail: "", shortDetail: "" },
  D510000: { name: "현금흐름표", detail: "직접법", shortDetail: "직접법" },
  D520000: { name: "현금흐름표", detail: "간접법", shortDetail: "간접법" },
};

const shortDetailOf = (detail: string) =>
  detail === "성격별 분류" || detail === "성격별" ? "성격별"
  : detail === "기능별 분류" || detail === "기능별" ? "기능별"
  : detail;

function extractTitleDetail(raw: string): { clean: string; detail: string } {
  let s = raw.trim()
    .replace(/\s*[-–]\s*(?:연결|별도)\s*$/, "")
    .replace(/\s*\(\s*(?:연결|별도)\s*\)\s*$/, "")
    .replace(/^(\d+(?:-\d+)?\.\s*)?(?:연결|별도)\s+/, "$1")
    .replace(/^(?:연결|별도)(?=(?:재무상태표|손익계산서|포괄손익계산서|현금흐름표))/, "")
    .trim();
  const comma = s.match(/^(.*?)\s*,\s*(성격별\s*분류|기능별\s*분류|유동\/비유동법|유동성\s*배열법|간접법|직접법|세후|세전)\s*$/);
  if (comma) return { clean: comma[1].trim(), detail: comma[2].replace(/\s+/g, " ") };
  const paren = s.match(/^(.*?)\s*\(\s*(성격별|기능별|성격별\s*분류|기능별\s*분류|세후|세전)\s*\)\s*$/);
  if (paren) {
    const rawDetail = paren[2].replace(/\s+/g, " ");
    const detail = rawDetail === "성격별" ? "성격별 분류" : rawDetail === "기능별" ? "기능별 분류" : rawDetail;
    return { clean: paren[1].trim(), detail };
  }
  return { clean: s, detail: "" };
}

export function parseTableTitle(tableId: string, title: string, fallbackDetail?: string): TableTitleInfo {
  const code = (tableId.split(":")[1] ?? "").replace(/5$/, "0");
  const role = ROLE_INFO[code];
  const { clean, detail } = extractTitleDetail(title);
  if (role) {
    const resolvedDetail = detail || fallbackDetail || role.detail;
    return { name: role.name, detail: resolvedDetail, shortDetail: shortDetailOf(resolvedDetail) };
  }
  const resolvedDetail = detail || fallbackDetail || "";
  return { name: clean || title, detail: resolvedDetail, shortDetail: shortDetailOf(resolvedDetail) };
}

export const tableTitle = (tableId: string, title: string) => parseTableTitle(tableId, title).name;
/** 화면 표시용 회사명 약칭(내부 비교·검색 키는 원본 company 문자열 유지) */
/** 뉴스 목록 API가 한 번에 주는 최대 기사 수(backend NewsDocumentService.LIST_LIMIT) */
export const NEWS_LIST_LIMIT = 50;
export const companyLabel = (co: string) => co === "SK브로드밴드" ? "SKB" : co;
// 공시 시점 표시: 기말 날짜 → 분기(2026-09-30 → 3Q26), 사업보고서(12-31)는 연도(2025). 로컬 예시의 당분기 · 2024Q1 같은 값은 그대로
export const periodLabel = (p: string) => !/^\d{4}-\d{2}-\d{2}$/.test(p) ? displayQuarter(p) : p.endsWith("-12-31") ? p.slice(0, 4) : displayQuarter(quarterLabel(p));
// 검색 결과(공시)가 페이지 기준 시점보다 뒤에 접수·발행되었는지 판정(분석 필터 tableColumnWithinQuarter와 같은 기준).
// 서버 DART 표 ID({rceptNo}:{roleCode})의 14자리 접수번호 앞 8자리가 접수일(YYYYMMDD)이다.
export function filingAfterCutoff(r: Pick<SearchResult, "table_id" | "period">, pageQuarter?: string): boolean {
  const cutoff = quarterIndex(pageQuarter);
  if (cutoff === undefined) return false;
  const rcept = r.table_id.split(":")[0] ?? "";
  const m = /^(\d{4})(\d{2})(\d{2})\d{6}$/.exec(rcept);
  const publishedDate = m ? `${m[1]}-${m[2]}-${m[3]}` : undefined;
  if (publishedDate && !withinQuarter(publishedDate, cutoff)) return true;
  return !withinQuarter(r.period, cutoff);
}

/**
 * 공시 표 묶음(versions)에서 페이지 기준 시점에 맞는 기본 공시 버전을 고른다.
 * 1) 기준 시점 분기와 기간이 일치하고 기준 시점 이전에 공개된 공시
 * 2) 기준 시점 이전에 공개된 가장 최근 공시
 * 3) 모두 기준 시점 이후라면 가장 최근 공시(r.versions[0] 또는 r)
 */
export function defaultFilingVersion(r: SearchResult, pageQuarter?: string): SearchResult {
  const vs = r.versions;
  if (!vs?.length) return r;
  const cutoff = quarterIndex(pageQuarter);
  if (cutoff === undefined) return vs[0];
  const exact = vs.find((v) => !filingAfterCutoff(v, pageQuarter) && quarterIndex(v.period) === cutoff);
  if (exact) return exact;
  const eligible = vs.find((v) => !filingAfterCutoff(v, pageQuarter));
  return eligible ?? vs[0];
}

/** 검색 결과 공시 목록을 기준 시점 일치 · 기준 시점 이내 · 기준 시점 이후 순으로 안정 정렬한다. */
export function sortFilingsByCutoff(xs: SearchResult[], pageQuarter?: string): SearchResult[] {
  const cutoff = quarterIndex(pageQuarter);
  if (cutoff === undefined) return xs;
  const rank = (r: SearchResult) => {
    const v = defaultFilingVersion(r, pageQuarter);
    if (filingAfterCutoff(v, pageQuarter)) return 2;
    return quarterIndex(v.period) === cutoff ? 0 : 1;
  };
  return xs.map((x, i) => ({ x, i, k: rank(x) })).sort((a, b) => a.k - b.k || a.i - b.i).map((e) => e.x);
}

// 문서가 페이지 기준 시점보다 뒤에 발행되었거나 대상 분기가 뒤인지 판정(분석 필터 withinQuarter와 같은 기준)
export function docAfterCutoff(d: Pick<Doc, "date" | "title" | "documentKey">, pageQuarter?: string): boolean {
  const cutoff = quarterIndex(pageQuarter);
  if (cutoff === undefined) return false;
  if (d.date && !withinQuarter(d.date, cutoff)) return true;
  const q = docQuarter(d);
  return q ? !withinQuarter(q, cutoff) : false;
}

export function toSearchResult(r: ServerFilingSearchItem): SearchResult {
  const info = parseTableTitle(r.tableId, r.title);
  return {
    table_id: r.tableId, company: r.company, title: info.name,
    ...(info.detail ? { title_detail: info.detail } : {}),
    basis: r.basis, period: r.period, unit: r.unit, score: Number(r.score ?? 0),
    hits: (r.hits ?? []).map((h) => ({ r: h.r, label: h.label, grp: h.grp ?? "", why: h.why ?? "" })),
  };
}

// 서버(XBRL) 공시 표를 로컬 예시 표 모양으로 맞춘다 (#379).
// 서버 열 이름은 공시 기준 상대 표기(당기 누적 · 전기말)라 어느 분기인지 모르고 기준 시점으로 거를 수 없다 → 날짜로 절대 시점(3Q26 · 3Q26 누적 · 4Q25말 · 2025)
export const quarterLabel = (iso: string) => `${Math.ceil(Number(iso.slice(5, 7)) / 3)}Q${iso.slice(2, 4)}`;
// 공시 표의 분기(1Q26): 기말 날짜(서버) 또는 표 ID의 2026Q1(로컬 예시)에서 읽는다(#400 공시 탭 재무제표)
export function filingQuarter(r: Pick<SearchResult, "table_id" | "period">): string | null {
  if (/^\d{4}-\d{2}-\d{2}$/.test(r.period)) return quarterLabel(r.period);
  const m = /(\d{4})Q([1-4])/.exec(r.table_id);
  return m ? `${m[2]}Q${m[1].slice(2)}` : null;
}
// 공시 표가 어느 재무제표인지(재무상태표 · 손익계산서 · 현금흐름표). 포괄손익계산서는 손익계산서로 본다. 그 밖의 표(주석 등)는 null
export const STATEMENT_NAMES = ["재무상태표", "손익계산서", "현금흐름표"] as const;
export function statementOf(r: Pick<SearchResult, "table_id" | "title" | "title_detail">): typeof STATEMENT_NAMES[number] | null {
  const name = parseTableTitle(r.table_id, r.title, r.title_detail).name;
  if (/주석|\d+\.\s*\(?주/.test(name)) return null;
  return STATEMENT_NAMES.find((s) => name.includes(s) || (s === "손익계산서" && name.includes("포괄손익"))) ?? null;
}
export function colLabel(p: ColPeriod | null | undefined, fallback: string): string {
  if (!p?.end) return fallback;
  if (p.type !== "duration" || !p.start) return `${quarterLabel(p.end)}말`;
  const days = (Date.parse(p.end) - Date.parse(p.start)) / 864e5;
  if (days < 100) return quarterLabel(p.end);
  if (days > 360 && p.end.endsWith("-12-31")) return p.end.slice(0, 4);
  return `${quarterLabel(p.end)} 누적`;
}
// 원본 셀 위치(raw)가 없는 XBRL 표는 행 · 열로 원본 표를 만든다. 원본 표 창(SourceOverlay)은 raw만 그린다
type RawCell = SourceTable["raw"][number][number];
function rawFromRows(cols: string[], rows: Row[]): SourceTable["raw"] {
  const num = (v: number | null) => v == null ? "" : v.toLocaleString("ko-KR", { maximumFractionDigits: 20 });
  return [
    [["th", "", 1, 1, 0], ...cols.map((c, i): RawCell => ["th", c, 1, 1, i + 1])],
    ...rows.map((row) => [["td", "  ".repeat(Math.max(0, row.depth - 1)) + row.label, 1, 1, 0] as RawCell,
      ...cols.map((_, i): RawCell => ["td", num(shown(row, row.values[i])), 1, 1, i + 1])]),
  ];
}

export function toSourceTable(r: ServerFilingTable): SourceTable {
  const colPeriods = r.colPeriods?.map((p) => p ? { type: p.type ?? null, start: p.start ?? null, end: p.end ?? null } : null);
  const cols = (r.cols ?? []).map((c, i) => colLabel(colPeriods?.[i], c));
  const rows = (r.rows ?? []).map((row) => ({
    r: row.r, label: row.label, path: row.path ?? "", grp: row.grp ?? "", depth: row.depth ?? 0,
    notes: row.notes ?? [], values: (row.values ?? []).map((v) => v == null ? null : Number(v)),
    acodes: row.acodes ?? [], conceptId: row.conceptId ?? null, stdConceptId: row.stdConceptId ?? null,
    rowKey: row.rowKey ?? null, negated: !!row.negated,
    ...(row.units ? { units: row.units } : {}),
  }));
  const raw = r.raw?.length ? r.raw : rawFromRows(cols, rows);
  const info = parseTableTitle(r.tableId, r.title);
  return {
    table_id: r.tableId, rcept_no: r.rceptNo, company: r.company, title: info.name,
    ...(info.detail ? { title_detail: info.detail } : {}),
    note_no: r.noteNo ?? null,
    rcept_date: r.rceptDate ?? null, basis: r.basis, period: r.period, unit: r.unit,
    caption: r.caption ?? [], header_rows: r.raw?.length ? r.headerRows ?? 1 : 1, label_cols: r.raw?.length ? r.labelCols ?? 1 : 1,
    cols, col_periods: colPeriods, rows, raw,
  };
}

// 서버 검색은 공시마다 같은 표를 따로 돌려준다(SKT 현금흐름표 × 분기). 표당 한 줄로 묶되(회사 · 연결/별도 · 정규화 표 이름 기준),
// 시기별 표기 차이("손익계산서, 성격별 분류" vs "손익계산서(성격별) - 연결")도 한 줄로 합쳐 versions(최신 순)에 보존한다.
// 연결/별도는 제목에 붙이지 않고 화면에서 태그로 표시한다.
export function latestPerTable(xs: SearchResult[]): SearchResult[] {
  const groups = new Map<string, SearchResult[]>();
  for (const x of xs) {
    const info = parseTableTitle(x.table_id, x.title, x.title_detail);
    const item: SearchResult = { ...x, title: info.name, ...(info.detail ? { title_detail: info.detail } : {}) };
    const k = `${item.company}|${item.basis}|${item.title}`;
    const list = groups.get(k);
    if (!list) groups.set(k, [item]);
    else if (!list.some((y) => y.table_id === item.table_id)) list.push(item);
  }
  return [...groups.values()].map((list) => {
    const sorted = [...list].sort((a, b) => b.period.localeCompare(a.period));
    return sorted.length > 1 ? { ...sorted[0], versions: sorted } : sorted[0];
  });
}

// 통합 검색 IR·AR 묶기(#400): 회사 + 종류 한 줄로 묶고, 묶음 안은 최신 분기 · 발행일 순으로 정렬해 versions에 보존한다.
export interface DocGroup { key: string; doc: Doc; versions: Doc[] }
export function groupDocsByKind(xs: Doc[]): DocGroup[] {
  const groups = new Map<string, Doc[]>();
  for (const d of xs) {
    const k = `${d.company}|${d.kind}`;
    const list = groups.get(k);
    if (!list) groups.set(k, [d]);
    else if (!list.some((y) => y.id === d.id)) list.push(d);
  }
  const qOf = (d: Doc) => quarterIndex(docQuarter(d) ?? undefined) ?? -1;
  return [...groups.entries()].map(([key, list]) => {
    const versions = [...list].sort((a, b) => qOf(b) - qOf(a) || b.date.localeCompare(a.date));
    return { key, doc: versions[0], versions };
  });
}

// IR·공시 탭 분기 구획(#400): 문서에 있는 분기를 최신순으로, 분기를 모르는 문서가 있으면 끝에 "기타"
export function docQuarters(xs: Pick<Doc, "title" | "documentKey">[]): string[] {
  const qs = new Set(xs.map((d) => docQuarter(d) ?? "기타"));
  const known = [...qs].filter((q) => q !== "기타").sort((a, b) => (quarterIndex(b) ?? 0) - (quarterIndex(a) ?? 0));
  return qs.has("기타") ? [...known, "기타"] : known;
}
// 기본 분기: 페이지 기준 시점과 같은 분기 → 기준 시점 이하 최신 분기 → 가장 최신 분기
export function defaultDocQuarter(qs: string[], pageQuarter?: string): string | undefined {
  const cutoff = quarterIndex(pageQuarter);
  const known = qs.filter((q) => q !== "기타");
  if (cutoff === undefined) return qs[0];
  return known.find((q) => quarterIndex(q) === cutoff) ?? known.find((q) => (quarterIndex(q) ?? 0) <= cutoff) ?? qs[0];
}

// 문서 카드 원문(#400): 로컬에서는 함께 제공된 원문 단위만 사용한다.
export const SOURCE_TEXT_KINDS: Doc["kind"][] = ["dart", "ir", "prelim"];
const unitLists = new Map<string, Promise<DocUnit[]>>();
const unitTexts = new Map<string, Promise<DocUnitText>>();
const docTables = new Map<string, Promise<ServerDocumentTable>>();
// 원문 API나 문서 JSON이 없으면 빈 목록을 반환한다.
const noUnits = (err: unknown) => err instanceof SyncError && [404, 405, 501].includes(err.status);
function docUnits(d: Doc): Promise<DocUnit[]> {
  if (!SOURCE_TEXT_KINDS.includes(d.kind)) return Promise.resolve([]);
  if (FILING_SYNC_MODE !== "server")
    return Promise.resolve((d.reportUnits ?? []).map(({ unitId, page, title, text }) => ({ unitId, page, title, preview: text.slice(0, 120) })));
  let req = unitLists.get(d.id);
  if (!req) {
    req = listDocUnits(d.id).catch((err) => { if (noUnits(err)) return []; unitLists.delete(d.id); throw err; });
    unitLists.set(d.id, req);
  }
  return req;
}
function docUnitText(d: Doc, unitId: string): Promise<DocUnitText> {
  if (FILING_SYNC_MODE !== "server") {
    const unit = d.reportUnits?.find((candidate) => candidate.unitId === unitId);
    return unit ? Promise.resolve(unit) : Promise.reject(new SyncError(404, "C002", null, "보고서 원문을 찾을 수 없습니다."));
  }
  const k = `${d.id}|${unitId}`;
  let req = unitTexts.get(k);
  if (!req) {
    req = getDocUnit(d.id, unitId).catch((err) => { unitTexts.delete(k); throw err; });
    unitTexts.set(k, req);
  }
  return req;
}
function documentTable(tableId: string): Promise<ServerDocumentTable> {
  if (FILING_SYNC_MODE !== "server") return Promise.reject(new SyncError(404, "C002", null, "로컬 모드에서는 원문 표를 지원하지 않습니다."));
  let req = docTables.get(tableId);
  if (!req) {
    req = fetchDocumentTable(tableId).catch((err) => { docTables.delete(tableId); throw err; });
    docTables.set(tableId, req);
  }
  return req;
}

export type TableFetchStatus ="ready" | "loading" | "missing" | "error" | "idle";
export const isTableMissingError = (err: unknown): boolean =>
  err instanceof SyncError && (err.status === 404 || err.status === 410);
const inFlightTables = new Map<string, Promise<SourceTable>>();
const tableFetchStates = shallowReactive(new Map<string, "loading" | "missing" | "error">());
// 404·410 난 표는 새로고침(또는 resetTableStatus) 전까지 다시 요청하지 않고 같은 오류로 끝낸다. 일시 오류(error)는 다시 시도
const missingTables = new Map<string, unknown>();
async function fetchServerTable(id: string): Promise<SourceTable> {
  try { return local.getCachedTable(id); } catch { /* 캐시 미스 */ }
  if (missingTables.has(id)) throw missingTables.get(id);
  const existing = inFlightTables.get(id);
  if (existing) return existing;
  tableFetchStates.set(id, "loading");
  const req = fetchFilingTable(id).then((res) => {
    const tbl = toSourceTable(res);
    local.cacheTable(tbl);
    tableFetchStates.delete(id);
    return tbl;
  }, (err) => {
    const missing = isTableMissingError(err);
    tableFetchStates.set(id, missing ? "missing" : "error");
    if (missing) missingTables.set(id, err);
    throw err;
  }).finally(() => { inFlightTables.delete(id); });
  inFlightTables.set(id, req);
  return req;
}

function getTableStatus(id: string): TableFetchStatus {
  if (FILING_SYNC_MODE !== "server") return local.tryTable(id) ? "ready" : "missing";
  try { local.getCachedTable(id); return "ready"; } catch { return tableFetchStates.get(id) ?? "idle"; }
}

// 뉴스 실시간 검색(#694): 회사는 서버 뉴스 수집 대상과 같다. 오류는 C001만 서버 문구 그대로, 그 밖은 화면 문구
export const LIVE_NEWS_COMPANIES = ["SKT", "KT", "LGU+", "SKB"] as const;
export const LIVE_NEWS_QUERY_MAX = 100;
export function liveNewsError(err: unknown): string {
  const code = err instanceof SyncError ? err.code : null;
  if (code === "C001" && err instanceof SyncError) return err.message;
  if (code === "D003") return "요청이 너무 잦습니다. 잠시 후 다시 시도해 주세요.";
  if (code === "D002") return "뉴스 실시간 검색을 지금 쓸 수 없습니다. 잠시 후 다시 시도해 주세요.";
  return "뉴스 실시간 검색에 실패했습니다.";
}
// 로컬 목업(서버 모드가 아닐 때): research 가짜 모드처럼 검색어로 예시 기사 두 건, 고르기는 저장 없이 주소로 만든 ID
// ponytail: 주소 키는 FNV 해시 두 번(서버는 SHA-256 앞 16자리). 목업 안에서만 같은 주소 → 같은 ID면 된다
const mockKey = (url: string) => [0x811c9dc5, 0x01000193].map((seed) => {
  let h = seed;
  for (const ch of url) h = Math.imul(h ^ ch.codePointAt(0)!, 0x01000193);
  return (h >>> 0).toString(16).padStart(8, "0");
}).join("");
const mockError = (message: string) => new SyncError(400, "C001", null, message);
// 서버 흉내(목업 전용): company를 안 주면 검색어에 회사 이름이 있을 때 그 회사로 정하고, 없으면 null + 빈 목록.
// 화면 쪽 회사 파싱이 아니라 로컬에서 서버 응답을 대신 만드는 것뿐이다(서버 모드는 서버가 정함)
const MOCK_DETECT: [RegExp, string][] = [[/SKT|SK텔레콤/i, "SKT"], [/SKB|SK브로드밴드/i, "SKB"], [/LGU\+|LG유플러스|유플러스/i, "LGU+"], [/KT/i, "KT"]];
// 썸네일 목업(#822): 첫 기사는 예시 그림(인라인 SVG), 그 밖은 null(언론사 첫 글자). 서버처럼 목록이 뜬 뒤 따로 받는다
const MOCK_THUMB = "data:image/svg+xml," + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 180"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#3a4660"/><stop offset="1" stop-color="#8b98b4"/></linearGradient></defs><rect width="320" height="180" fill="url(#g)"/><circle cx="236" cy="52" r="20" fill="#e9edf5" opacity=".8"/><path d="M0 150l90-70 70 50 50-34 110 74v10H0z" fill="#1f2738" opacity=".7"/></svg>');
function mockLiveThumbs(urls: string[]): Record<string, string | null> {
  if (!urls.length || urls.length > 50) throw mockError(urls.length ? "기사 주소는 50개 이하로 넣어 주세요." : "기사 주소를 1개 이상 넣어 주세요.");
  return Object.fromEntries(urls.map((u) => [u, /\/1\?/.test(u) ? MOCK_THUMB : null]));
}
function mockLiveNews(q: string, sort: LiveNewsSort = "date", company?: string): LiveNewsResult {
  const s = q.trim();
  if (!s || [...s].length > LIVE_NEWS_QUERY_MAX) throw mockError(`검색어는 1~${LIVE_NEWS_QUERY_MAX}자로 입력해 주세요.`);
  const co = company ?? MOCK_DETECT.find(([re]) => re.test(s))?.[1] ?? null;
  if (!co) return { company: null, items: [] };
  const today = new Date().toISOString().slice(0, 10);
  // 관련도순(sim)은 과거 기사까지 찾는 용도라 예시도 지난 발행일을 섞는다(기준 시점 이후 표시·과거 기사 확인용). 최신순(date)은 오늘로 둔다
  const dateOf = (n: number) => sort === "sim" ? `${2025 + (n - 1)}-0${n}-15` : today;
  return { company: co, items: [1, 2].map((n) => {
    const url = `https://news.example/${encodeURIComponent(co)}/${n}?q=${encodeURIComponent(s)}&sort=${sort}`;
    const title = `${s} 관련 예시 기사 ${n}`;
    const date = dateOf(n);
    return { id: `news:${mockKey(url)}`, kind: "news" as const, company: co, title, publisher: "예시 언론사", date, publishedAt: `${date}T09:00:00`,
      summary: "로컬 예시 결과입니다. 실제 네이버 검색이 아닙니다.", url, item: { title, originallink: url } };
  }) };
}
function mockPin(item: Record<string, unknown>): LiveNewsPin {
  const url = item.originallink || item.link;
  if (typeof url !== "string" || !url) throw mockError("기사 주소가 없습니다");
  return { articleId: `news:${mockKey(url)}`, note: "고른 기사는 캔버스에 놓을 수 있고, 다음 데이터 적재 뒤 자료 검색에도 나와요." };
}

const p = <T>(f: () => T) => new Promise<T>((ok, no) => { try { ok(f()); } catch (e) { no(e); } });
export const api = {
  search: (q: string) => FILING_SYNC_MODE === "server" ? searchFilings(q).then((xs) => xs.map(toSearchResult)) : p(() => local.search(q)),
  table: (id: string) => FILING_SYNC_MODE === "server" ? fetchServerTable(id) : p(() => local.table(id)),
  tableInfo: (id: string) => FILING_SYNC_MODE === "server" ? local.getCachedTable(id) : local.table(id),  // 동기 조회 (목록 표시용)
  tableStatus: (id: string): TableFetchStatus => getTableStatus(id),
  resetTableStatus: () => { tableFetchStates.clear(); missingTables.clear(); },
  postEvents: (sid: string, events: CanvasEvent[]) => p(() => local.postEvents(sid, events)),
  compare: (sid: string, cardId: string) => p(() => local.compare(sid, cardId)),
  meta: FILING_SYNC_MODE === "server" ? { ...local.meta, example: null } : local.meta,
  noteTable: (rcept: string, note: string) => FILING_SYNC_MODE === "server" ? null : local.noteTable(rcept, note),
  warmup: (_sid: string) => Promise.resolve(null),  // LLM 없음
  docs: local.docs,
  registerDoc: local.registerDoc,
  docUnits,
  docUnitText,
  documentTable,
  // 서버 공시 모드: 공용 문서 목록 API(#382). 결과만 돌려주고 docs에는 넣지 않는다(늦게 온 이전 응답이 카드 문서를 덮지 않게).
  // 캔버스에 올릴 때 고른 문서만 등록한다(SourcePanel pkDoc). 뉴스도 같은 API(kind=news, #612)
  searchDocs: (q: string, kinds: Doc["kind"][]) => FILING_SYNC_MODE === "server"
    ? listDocuments({ kind: kinds, q })
    : p(() => local.searchDocs(q, kinds)),
  searchQuestion: (q: string) => FILING_SYNC_MODE === "server" ? searchFilings(q).then((xs) => latestPerTable(xs.map(toSearchResult))) : p(() => local.searchQuestion(q)),
  recommend: local.recommend,
  // 서버 모드 둘러보기 뉴스(#612): 회사마다 kind=news&company=를 불러 합친다(같은 기사는 한 번, 최신순). 뉴스 API는 태그를 받지 않는다
  // 같은 기사는 처음 나온 회사의 것을 남긴다(Map은 마지막 값을 남기므로 뒤집어 넣는다). capped: 어느 회사든 서버 상한(50건)이 찼다
  // ponytail: 회사당 서버 최신 50건까지만(화면은 "최근 50건 기준" 안내), 오래된 분기까지 보려면 offset 페이지 넘기기 추가
  newsByCompany: (companies: string[]) => Promise.all(companies.map((company) => listDocuments({ kind: ["news"], company: companyLabel(company) })))
    .then((xs) => ({
      docs: [...new Map(xs.flat().reverse().map((x) => [x.doc.id, x.doc])).values()].sort((a, b) => b.date.localeCompare(a.date)),
      capped: xs.some((x) => x.length >= NEWS_LIST_LIMIT),
    })),
  // 뉴스 실시간 검색 · 기사 고르기(#694). 결과는 저장되지 않고 적재 전에는 문서로 열리지 않는다(404 C002)
  // company를 빼면 서버가 검색어에서 회사를 정한다(#734 B안, 판 0건 자동 호출). 응답 company로 화면 안내를 가른다
  liveNews: (q: string, sort: LiveNewsSort = "date", company?: string) => FILING_SYNC_MODE === "server" ? searchLiveNews(q.trim(), sort, company) : p(() => mockLiveNews(q, sort, company)),
  // 실시간 검색 썸네일(#821 · #822): 목록을 먼저 보인 뒤 기사 주소로 따로 받는다. { 주소: 썸네일 | null }
  liveThumbs: (urls: string[]) => FILING_SYNC_MODE === "server" ? fetchLiveThumbnails(urls) : p(() => mockLiveThumbs(urls)),
  pinNews: (company: string, query: string, item: Record<string, unknown>) =>
    FILING_SYNC_MODE === "server" ? pinLiveNews(company, query, item) : p(() => mockPin(item)),
  tagName: local.tagName,
  conceptsFor: local.conceptsFor,
  // 서버 모드 대시보드 카드는 스펙을 다 받은 뒤 읽는다(받기 전·실패면 근거가 조용히 빠지므로 기다리고 실패는 그대로 던짐)
  context: (sid: string, task: string, cutoff?: number) => loadPanelSpecs(local.dashPanelsOf(sid)).then(() => local.context(sid, task, cutoff)),
  evidence: (sid: string, cutoff?: number) => loadPanelSpecs(local.dashPanelsOf(sid)).then(() => local.evidence(sid, cutoff)),
  cardTags: (sid: string) => loadPanelSpecs(local.dashPanelsOf(sid)).then(() => local.cardTags(sid)),
  analysis: local.analysis,
  ask: (_sid: string, _q: string) => Promise.reject(new Error("정적 HTML 버전에서는 LLM 질의를 지원하지 않습니다")),
};
