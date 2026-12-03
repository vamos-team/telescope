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
