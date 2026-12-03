import { expect, it } from "vitest";
import { colLabel, latestPerTable, toSourceTable, type SearchResult } from "../api";
import { quarterIndex } from "../local/period";

// #379 서버(XBRL) 공시 표를 로컬 예시 모양으로: 절대 시점 열 이름, raw 합성, 표당 한 줄
it("열 이름을 날짜로 절대 시점으로 바꾸고 기준 시점 비교가 된다", () => {
  expect(colLabel({ type: "duration", start: "2026-07-01", end: "2026-09-30" }, "당기 3개월")).toBe("3Q26");
  expect(colLabel({ type: "duration", start: "2026-01-01", end: "2026-09-30" }, "당기 누적")).toBe("3Q26 누적");
  expect(colLabel({ type: "duration", start: "2025-01-01", end: "2025-12-31" }, "전기")).toBe("2025");
  expect(colLabel({ type: "instant", end: "2025-12-31" }, "전기말")).toBe("4Q25말");
  expect(colLabel(null, "당기")).toBe("당기");
  expect(quarterIndex("3Q26 누적")).toBe(quarterIndex("2026년 3분기"));
  expect(quarterIndex("4Q25말")).toBe(quarterIndex("2025"));
});

it("raw가 빈 서버 표는 행 · 열로 원본 표를 만든다", () => {
  const t = toSourceTable({
    tableId: "x:D520000", rceptNo: "x", company: "SKT", title: "현금흐름표, 간접법", noteNo: null, basis: "연결", period: "2026-09-30", unit: "원",
    cols: ["당기 누적", "전기 누적"], raw: [],
    colPeriods: [{ type: "duration", start: "2026-01-01", end: "2026-09-30" }, { type: "duration", start: "2025-01-01", end: "2025-09-30" }],
    rows: [{ r: 0, label: "투자활동현금흐름", path: "", grp: "", depth: 1, notes: [], values: [-1, null], acodes: [] },
      { r: 1, label: "유형자산의 취득", path: "", grp: "", depth: 2, notes: [], values: [-1234567, -2000000], acodes: [] }],
  });
  expect(t.cols).toEqual(["3Q26 누적", "3Q25 누적"]);
  expect(t.header_rows).toBe(1);
  expect(t.raw.map((row) => row.map((c) => c[1]))).toEqual([
    ["", "3Q26 누적", "3Q25 누적"], ["투자활동현금흐름", "-1", ""], ["  유형자산의 취득", "-1,234,567", "-2,000,000"]]);
});

it("같은 표의 여러 공시는 가장 최근 하나만, 점수 순서는 그대로", () => {
  const r = (table_id: string, title: string, period: string, basis = "연결"): SearchResult =>
    ({ table_id, company: "SKT", title, basis, period, unit: "원", score: 1, hits: [] });
  const out = latestPerTable([r("a", "현금흐름표, 간접법", "2025-12-31"), r("b", "재무상태표", "2026-06-30"),
    r("c", "현금흐름표, 간접법", "2026-09-30"), r("d", "현금흐름표, 간접법", "2026-06-30", "별도")]);
  expect(out.map((x) => [x.table_id, x.title])).toEqual([["c", "연결 현금흐름표, 간접법"], ["b", "연결 재무상태표"], ["d", "별도 현금흐름표, 간접법"]]);
});

it("영어 제목은 표 코드로 한글, 시점은 분기 · 연도로", async () => {
  const { tableTitle, periodLabel } = await import("../api");
  expect(tableTitle("20220310000123:D320000", "Income statement, by nature of expense - Consolidated financial statements")).toBe("손익계산서, 성격별 분류");
  expect(tableTitle("20220310000123:D320005", "Income statement, by nature of expense - Separate financial statements")).toBe("손익계산서, 성격별 분류");
  expect(tableTitle("x:D999990", "Unknown statement")).toBe("Unknown statement");
  expect(tableTitle("x:D320000", "손익계산서, 성격별 분류")).toBe("손익계산서, 성격별 분류");
  expect([periodLabel("2026-09-30"), periodLabel("2023-12-31"), periodLabel("당분기"), periodLabel("")]).toEqual(["3Q26", "2023", "당분기", ""]);
});

it("대시보드 근거: 같은 표의 연간 공시 5개 → 최근부터 필요한 기간을 채우는 2개만", async () => {
  const { pickEvidenceTables } = await import("../stores/canvas");
  const annual = (y: number) => toSourceTable({
    tableId: `${y + 1}0310000000:D320000`, rceptNo: `${y + 1}0310000000`, rceptDate: `${y + 1}-03-10`, company: "SKT", basis: "연결",
    title: y < 2023 ? "Income statement, by nature of expense - Consolidated financial statements" : "손익계산서, 성격별 분류",
    noteNo: null, period: `${y}-12-31`, unit: "원", cols: ["당기", "전기", "전전기"], raw: [],
    colPeriods: [y, y - 1, y - 2].map((k) => ({ type: "duration", start: `${k}-01-01`, end: `${k}-12-31` })),
    rows: [{ r: 0, label: "영업이익", path: "", grp: "", depth: 1, notes: [], values: [1, 2, 3], acodes: [], conceptId: "op" }],
  });
  const loaded = [2021, 2022, 2023, 2024, 2025].map((y) => ({ src: { tableId: annual(y).table_id, conceptIds: ["op"], periods: [String(y)], exprs: [] }, t: annual(y) }));
  const out = pickEvidenceTables(loaded);
  expect(out.map((x) => [x.t!.period, [...x.src.periods].sort()])).toEqual([["2025-12-31", ["2023", "2024", "2025"]], ["2023-12-31", ["2021", "2022"]]]);
  // 받지 못한 표는 그대로
  expect(pickEvidenceTables([{ src: loaded[0].src, t: null }])).toHaveLength(1);
});
