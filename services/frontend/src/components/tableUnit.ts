// 공시 표 카드(TableNode) · 공시 원본 창(SourceOverlay) 공통 표시 단위 환산 · 포맷 규칙(#391).
// 저장 값과 카드 추가·반영 값은 원본 단위 그대로 두고 화면 표시만 바꾼다.
import { shown, UNIT_TO_BIL, type Row, type SourceTable } from "../api";

export type DisplayUnit = "raw" | "bil" | "eok";
export type RawCell = SourceTable["raw"][number][number];

const EMPTY_DASH_RE = /^[-—–]+$/;
const PLAIN_NUM_RE = /^(?:[+\-△▲]?\s*\d[\d,]*(?:\.\d+)?|\(\s*\d[\d,]*(?:\.\d+)?\s*\))$/;
const NON_MONETARY_UNIT_PAREN_RE =
  /\(\s*(?:단위\s*:\s*)?(?:%|%p|원\/주|원\/shares|주|명|사|년|개월|건|개|배|㎡|m2|mw|gwh|tco2|usd|eur|jpy|cny|달러|유로|엔|위안)\s*\)/i;
const NON_MONETARY_CONCEPT_RE =
  /(?:PerShare|NumberOf[A-Za-z]*Shares|WeightedAverage[A-Za-z]*Shares|Shares(?:Issued|Outstanding|Authorised|Authorized|InIssue)|NumberOfEmployees|UsefulLife|ProportionOfOwnership|InterestRate|DiscountRate|TaxRate|YieldRate|ExchangeRate|ExercisePrice|Percentage|Ratio)(?=[A-Z_]|$)/;
const NON_MONETARY_COL_SEG = new Set(["직원수", "소속외근로자", "평균근속연수", "출자회사수"]);
const NON_MONETARY_COL_LEAF = new Set([
  "주석", "주석번호", "주",
  "연도", "년도", "회계연도", "기준연도", "사업연도", "발행연도",
  "비율", "비중", "구성비",
]);
const NON_MONETARY_ROW_EXACT = new Set(["연결에포함된회사수", "연도", "년도", "주석", "주석번호"]);
const PER_SHARE_ROW_RE =
  /(?:기본|희석|1)?주당(?:순?이익|계속영업이익|중단영업이익|손실|배당|순자산|장부가|액면|가액|매출|현금흐름)|^주당/;
const COUNT_DURATION_SUFFIX_RE = /(?:주식수|주식총수|직원수|인원수|회사수|건수|수량|내용연수|근속연수|액면가|행사가격)$/;
const RATE_SUFFIX_RE = /(?:률|율|비율|비중)$/;

/** 십억원으로 환산 가능한 원화 금액 단위인지 확인한다. */
export const isCurrencyUnit = (unit: string | null | undefined): unit is string =>
  !!unit && Object.prototype.hasOwnProperty.call(UNIT_TO_BIL, unit);

/** 표 전체 또는 일부 셀이 십억원 환산 가능한 금액 단위를 갖는지 확인한다. */
export function canConvertTable(t: Pick<SourceTable, "unit" | "rows">): boolean {
  if (isCurrencyUnit(t.unit)) return true;
  return t.rows.some((row) => row.units?.some((u) => isCurrencyUnit(u)) ?? false);
}

/** 머리 · 바닥에 표시할 단위 라벨. 환산 불가능한 표는 bil 모드에서도 원본 단위를 유지한다. */
export function displayUnitLabel(
  tableUnit: string | null | undefined,
  mode: DisplayUnit,
  convertible = isCurrencyUnit(tableUnit),
): string {
  return mode !== "raw" && convertible ? (mode === "eok" ? "억원" : "십억원") : (tableUnit ?? "");
}

function isNonMonetaryCol(colLabel: string | null | undefined): boolean {
  if (!colLabel) return false;
  if (NON_MONETARY_UNIT_PAREN_RE.test(colLabel) || /%p?\s*$/.test(colLabel)) return true;
  const segments = colLabel.split("/").map((s) => s.replace(/\s+/g, "")).filter(Boolean);
  if (!segments.length) return false;
  if (segments.some((s) => NON_MONETARY_COL_SEG.has(s))) return true;
  const leaf = segments[segments.length - 1];
  return NON_MONETARY_COL_LEAF.has(leaf) || RATE_SUFFIX_RE.test(leaf);
}

function isNonMonetaryRow(row: Pick<Row, "label" | "conceptId" | "stdConceptId"> & Partial<Pick<Row, "grp" | "path">>): boolean {
  if (row.conceptId && NON_MONETARY_CONCEPT_RE.test(row.conceptId)) return true;
  if (row.stdConceptId && NON_MONETARY_CONCEPT_RE.test(row.stdConceptId)) return true;
  if (NON_MONETARY_UNIT_PAREN_RE.test(row.label) || row.label.includes("%")) return true;
  if (row.grp && NON_MONETARY_UNIT_PAREN_RE.test(row.grp)) return true;
  if (row.path && NON_MONETARY_UNIT_PAREN_RE.test(row.path)) return true;
  const norm = row.label.replace(/\s+/g, "");
  return NON_MONETARY_ROW_EXACT.has(norm)
    || PER_SHARE_ROW_RE.test(norm)
    || COUNT_DURATION_SUFFIX_RE.test(norm)
    || RATE_SUFFIX_RE.test(norm);
}

function isNonMonetaryRawText(rawText: string): boolean {
  const trimmed = rawText.trim();
  if (!trimmed || EMPTY_DASH_RE.test(trimmed)) return false;
  return !PLAIN_NUM_RE.test(trimmed);
}

/**
 * 지정한 본문 셀(rowIdx, colIdx)의 환산 가능한 원화 금액 단위를 돌려준다.
 * 비금액(% · 주당 지표 · 연도 · 주석 · 서식 비금액 등) 셀이면 null을 반환한다.
 * 서버가 셀 단위(row.units[colIdx])를 보내면 그 값을 최우선으로 신뢰한다(#353).
 */
export function cellCurrencyUnit(
  t: Pick<SourceTable, "unit" | "cols" | "rows">,
  rowIdx: number,
  colIdx: number,
  rawText?: string,
): string | null {
  const row = t.rows[rowIdx];
  if (!row || colIdx < 0) return null;
  if (rawText !== undefined && isNonMonetaryRawText(rawText)) return null;
  if (row.units && colIdx < row.units.length) {
    const cellUnit = row.units[colIdx];
    return isCurrencyUnit(cellUnit) ? cellUnit : null;
  }
  if (!isCurrencyUnit(t.unit)) return null;
  if (isNonMonetaryCol(t.cols[colIdx])) return null;
  if (isNonMonetaryRow(row)) return null;
  return t.unit;
}

/** 지정한 본문 셀의 표시 환산 배율. raw 모드이거나 비금액 셀이면 1. */
export function cellFactor(
  t: Pick<SourceTable, "unit" | "cols" | "rows">,
  rowIdx: number,
  colIdx: number,
  mode: DisplayUnit,
  rawText?: string,
): number {
  if (mode === "raw") return 1;
  const unit = cellCurrencyUnit(t, rowIdx, colIdx, rawText);
  return unit ? UNIT_TO_BIL[unit] * (mode === "eok" ? 10 : 1) : 1;
}

/**
 * 표 카드 · 원본 창 공통 숫자 포맷.
 * - null / undefined / NaN → "—"
 * - 음수 → "(값)" (회계 괄호 표기)
 * - bil → 소수 첫째 자리 고정, raw → 원본 정밀도 유지
 */
export function formatAmount(
  v: number | null | undefined,
  mode: DisplayUnit,
  factor = 1,
): string {
  if (v == null || Number.isNaN(v)) return "—";
  const abs = Math.abs(v * factor);
  const s = mode !== "raw"
    ? abs.toLocaleString("ko-KR", { minimumFractionDigits: 1, maximumFractionDigits: 1 })
    : abs.toLocaleString("ko-KR", { maximumFractionDigits: 20 });
  return v < 0 ? `(${s})` : s;
}

/** 표 카드(TableNode) 본문 셀 포맷. 비금액 셀은 bil 모드에서도 환산하지 않고 원본 정밀도로 그린다. */
export function formatTableCell(
  t: Pick<SourceTable, "unit" | "cols" | "rows">,
  rowIdx: number,
  colIdx: number,
  v: number | null | undefined,
  mode: DisplayUnit,
): string {
  const unit = mode === "raw" ? null : cellCurrencyUnit(t, rowIdx, colIdx);
  return unit ? formatAmount(v, mode, UNIT_TO_BIL[unit] * (mode === "eok" ? 10 : 1)) : formatAmount(v, "raw");
}

/**
 * 공시 원본 창(SourceOverlay) 셀 포맷.
 * - 헤더 행 · th · 라벨 열 · 병합 셀(rs>1 또는 cs>1)은 원본 문자열 그대로 둔다.
 * - 금액 셀은 t.raw 문자열 대신 t.rows[br].values[ci](negated는 shown 적용)를 써서 환산 · 포맷한다.
 * - 비금액(% · 주당 지표 · 연도 · 주석 · 텍스트) 셀은 원본 문자열 그대로 둔다.
 * - 빈 금액 셀(null)은 표 카드와 같은 "—"로, 음수는 "(값)"으로 표시한다.
 */
export function formatRawCell(
  t: Pick<SourceTable, "unit" | "header_rows" | "label_cols" | "cols" | "rows">,
  rawRowIdx: number,
  cell: RawCell,
  mode: DisplayUnit,
): string {
  const [tag, v, rs, cs, c] = cell;
  if (rawRowIdx === 0 && c === 0 && c < t.label_cols && !v.trim()) return "계정명";
  if (rawRowIdx < t.header_rows || tag === "th" || c < t.label_cols || rs > 1 || cs > 1) return v;
  const br = rawRowIdx - t.header_rows;
  const ci = c - t.label_cols;
  const row = t.rows[br];
  if (!row || ci < 0 || ci >= row.values.length) return v;

  const numVal = shown(row, row.values[ci]);
  const trimmed = v.trim();
  if (numVal == null) {
    return !trimmed || EMPTY_DASH_RE.test(trimmed) ? "—" : v;
  }

  const unit = cellCurrencyUnit(t, br, ci, v);
  if (!unit) return v;
  return formatAmount(numVal, mode, mode === "raw" ? 1 : UNIT_TO_BIL[unit] * (mode === "eok" ? 10 : 1));
}
