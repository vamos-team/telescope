import { expect, it } from "vitest";
import { colLabel, latestPerTable, shown, toSourceTable, type SearchResult } from "../api";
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
    rows: [{ r: 0, label: "투자활동현금흐름", path: "", grp: "", depth: 1, notes: [], values: [-1, 123.4567], acodes: [] },
      { r: 1, label: "유형자산의 취득", path: "", grp: "", depth: 2, notes: [], values: [-1234567, null], acodes: [] }],
  });
  expect(t.cols).toEqual(["3Q26 누적", "3Q25 누적"]);
  expect(t.header_rows).toBe(1);
  expect(t.raw.map((row) => row.map((c) => c[1]))).toEqual([
    ["", "3Q26 누적", "3Q25 누적"], ["투자활동현금흐름", "-1", "123.4567"], ["  유형자산의 취득", "-1,234,567", ""]]);
});

it("같은 표의 여러 공시는 정규화 표 이름으로 한 줄에 묶고, 이전 시점은 versions에 보존", () => {
  const r = (table_id: string, title: string, period: string, basis = "연결"): SearchResult =>
    ({ table_id, company: "SKT", title, basis, period, unit: "원", score: 1, hits: [] });
  const out = latestPerTable([
    r("20250318000001:D520000", "현금흐름표, 간접법", "2025-12-31"),
    r("20260814000001:D210000", "재무상태표, 유동/비유동법", "2026-06-30"),
    r("20261114000001:D520000", "현금흐름표, 간접법", "2026-09-30"),
    r("20260814000002:D520005", "현금흐름표, 간접법", "2026-06-30", "별도"),
    // 시기별 표기 차이("손익계산서, 성격별 분류" vs "손익계산서(성격별) - 연결")도 한 줄로 합침
    r("20260318000003:D320000", "손익계산서, 성격별 분류", "2025-12-31"),
    r("20250318000003:D320000", "손익계산서(성격별) - 연결", "2024-12-31"),
  ]);
  expect(out.map((x) => [x.table_id, x.basis, x.title, x.title_detail])).toEqual([
    ["20261114000001:D520000", "연결", "현금흐름표", "간접법"],
    ["20260814000001:D210000", "연결", "재무상태표", "유동/비유동법"],
    ["20260814000002:D520005", "별도", "현금흐름표", "간접법"],
    ["20260318000003:D320000", "연결", "손익계산서", "성격별 분류"],
  ]);
  expect(out[0].versions?.map((v) => [v.table_id, v.period])).toEqual([
    ["20261114000001:D520000", "2026-09-30"],
    ["20250318000001:D520000", "2025-12-31"],
  ]);
  expect(out[1].versions).toBeUndefined();
  expect(out[3].versions?.map((v) => v.period)).toEqual(["2025-12-31", "2024-12-31"]);
});

it("영어·한글 표 제목을 간결한 이름과 분류 상세로 정규화하고, 시점은 분기 · 연도로", async () => {
  const { companyLabel, parseTableTitle, tableTitle, periodLabel } = await import("../api");
  expect([companyLabel("SK브로드밴드"), companyLabel("SKT"), companyLabel("LGU+")]).toEqual(["SKB", "SKT", "LGU+"]);
  expect(parseTableTitle("20220310000123:D320000", "Income statement, by nature of expense - Consolidated financial statements"))
    .toEqual({ name: "손익계산서", detail: "성격별 분류", shortDetail: "성격별" });
  expect(parseTableTitle("20220310000123:D320005", "Income statement, by nature of expense - Separate financial statements"))
    .toEqual({ name: "손익계산서", detail: "성격별 분류", shortDetail: "성격별" });
  expect(parseTableTitle("20241114000001:D310000", "손익계산서 - 연결"))
    .toEqual({ name: "손익계산서", detail: "기능별 분류", shortDetail: "기능별" });
  expect(parseTableTitle("20260318000001:D210000", "재무상태표, 유동/비유동법"))
    .toEqual({ name: "재무상태표", detail: "유동/비유동법", shortDetail: "유동/비유동법" });
  expect(tableTitle("x:D999990", "Unknown statement")).toBe("Unknown statement");
  expect(tableTitle("SKT_2026Q1:1:1", "연결손익계산서")).toBe("손익계산서");
  expect(tableTitle("KT_2026Q1:0:1", "2-1. 연결 재무상태표")).toBe("2-1. 재무상태표");
  expect(tableTitle("KT_2026Q1:2:1", "22. 영업비용 (연결)")).toBe("22. 영업비용");
  expect([periodLabel("2026-09-30"), periodLabel("2023-12-31"), periodLabel("당분기"), periodLabel("")]).toEqual(["3Q26", "2023", "당분기", ""]);
});

it("대시보드 근거: 같은 표의 연간 공시 5개 → 최근부터 필요한 기간을 채우는 2개만", async () => {
  const { pickEvidenceTables } = await import("../stores/canvas");
  const annual = (y: number) => toSourceTable({
    tableId: `${y + 1}0310000000:D320000`, rceptNo: `${y + 1}0310000000`, rceptDate: `${y + 1}-03-10`, company: "SKT", basis: "연결",
    title: y < 2023 ? "Income statement, by nature of expense - Consolidated financial statements" : "손익계산서, 성격별 분류",
    noteNo: null, period: `${y}-12-31`, unit: "원", cols: ["당기", "전기", "전전기"], raw: [],
    colPeriods: [y, y - 1, y - 2].map((k) => ({ type: "duration", start: `${k}-01-01`, end: `${k}-12-31` })),
    rows: [{ r: 0, label: "영업이익", path: "", grp: "", depth: 1, notes: [], values: [y, y - 1, y - 2], acodes: [], conceptId: "op" }],
  });
  const loaded = [2021, 2022, 2023, 2024, 2025].map((y) => ({ src: { tableId: annual(y).table_id, conceptIds: ["op"], periods: [String(y)], exprs: [] }, t: annual(y) }));
  const out = pickEvidenceTables(loaded);
  expect(out.map((x) => [x.t!.period, [...x.src.periods].sort()])).toEqual([["2025-12-31", ["2023", "2024", "2025"]], ["2023-12-31", ["2021", "2022"]]]);
  // 받지 못한 표는 그대로
  expect(pickEvidenceTables([{ src: loaded[0].src, t: null }])).toHaveLength(1);
});

it("대시보드 근거: 날짜가 다른 누적 열은 제외하고, 같은 제목이라도 행 구성이 다르면 둘 다 남긴다", async () => {
  const { matchPeriodCol, pickEvidenceTables } = await import("../stores/canvas");
  const cum = (y: number) => toSourceTable({
    tableId: `${y}1114:D520000`, rceptNo: `${y}1114`, rceptDate: `${y}-11-14`, company: "SKT", basis: "연결",
    title: "현금흐름표, 간접법", noteNo: null, period: `${y}-09-30`, unit: "원", cols: ["당기 누적"], raw: [],
    colPeriods: [{ type: "duration", start: `${y}-01-01`, end: `${y}-09-30` }],
    rows: [{ r: 0, label: "유형자산의 취득", path: "", grp: "", depth: 1, notes: [], values: [1], acodes: [], conceptId: "capex" }],
  });
  const t25 = cum(2025), t24 = cum(2024);
  expect(matchPeriodCol(t25, "2024Q1-Q3")).toBe(-1);
  expect(matchPeriodCol(t24, "2024Q1-Q3")).toBe(0);
  // 날짜 없는 표에서는 절대 누적 라벨의 연도 · 분기를 모두 확인
  const noDates = { ...t25, cols: ["3Q25 누적", "2Q24 누적", "3Q24 누적"], col_periods: undefined };
  expect(matchPeriodCol(noDates, "2024Q1-Q3")).toBe(2);
  expect(matchPeriodCol({ ...noDates, cols: ["3Q25 누적", "2Q24 누적"] }, "2024Q1-Q3")).toBe(-1);
  // 3Q25 · 3Q24 누적 표를 둘 다 요청하면 두 장 모두 유지
  const cumOut = pickEvidenceTables([
    { src: { tableId: t25.table_id, conceptIds: ["capex"], periods: ["2025Q1-Q3"], exprs: [] }, t: t25 },
    { src: { tableId: t24.table_id, conceptIds: ["capex"], periods: ["2024Q1-Q3"], exprs: [] }, t: t24 },
  ]);
  expect(cumOut.map((x) => [x.t!.period, x.src.periods])).toEqual([["2025-09-30", ["2025Q1-Q3"]], ["2024-09-30", ["2024Q1-Q3"]]]);
  // 같은 제목이지만 행 개념(rev vs op)이 다르면 두 표 모두 유지
  const tA = toSourceTable({
    tableId: "A:D320000", rceptNo: "A", rceptDate: "2026-03-10", company: "SKT", basis: "연결",
    title: "손익계산서, 성격별 분류", noteNo: null, period: "2025-12-31", unit: "원", cols: ["당기", "전기"], raw: [],
    colPeriods: [2025, 2024].map((y) => ({ type: "duration", start: `${y}-01-01`, end: `${y}-12-31` })),
    rows: [{ r: 0, label: "매출액", path: "", grp: "", depth: 1, notes: [], values: [10, 9], acodes: [], conceptId: "rev" }],
  });
  const tB = toSourceTable({
    tableId: "B:D320000", rceptNo: "B", rceptDate: "2025-03-10", company: "SKT", basis: "연결",
    title: "손익계산서, 성격별 분류", noteNo: null, period: "2024-12-31", unit: "원", cols: ["당기"], raw: [],
    colPeriods: [{ type: "duration", start: "2024-01-01", end: "2024-12-31" }],
    rows: [{ r: 0, label: "영업이익", path: "", grp: "", depth: 1, notes: [], values: [2], acodes: [], conceptId: "op" }],
  });
  const diffOut = pickEvidenceTables([
    { src: { tableId: tA.table_id, conceptIds: ["rev"], periods: ["2025", "2024"], exprs: [] }, t: tA },
    { src: { tableId: tB.table_id, conceptIds: ["op"], periods: ["2024"], exprs: [] }, t: tB },
  ]);
  expect(diffOut.map((x) => [x.src.tableId, x.src.conceptIds, [...x.src.periods].sort()])).toEqual([
    ["A:D320000", ["rev"], ["2024", "2025"]],
    ["B:D320000", ["op"], ["2024"]],
  ]);
});

it("대시보드 근거: 비교 열 셀이 비거나 값 · 단위가 다르면 원래 공시를 보존한다", async () => {
  const { pickEvidenceTables } = await import("../stores/canvas");
  const mk = (id: string, y: number, vals: (number | null)[], unit = "원") => toSourceTable({
    tableId: id, rceptNo: id.split(":")[0], rceptDate: `${y + 1}-03-10`, company: "SKT", basis: "연결",
    title: "손익계산서, 성격별 분류", noteNo: null, period: `${y}-12-31`, unit, cols: vals.length === 2 ? ["당기", "전기"] : ["당기"], raw: [],
    colPeriods: (vals.length === 2 ? [y, y - 1] : [y]).map((k) => ({ type: "duration", start: `${k}-01-01`, end: `${k}-12-31` })),
    rows: [{ r: 0, label: "영업이익", path: "", grp: "", depth: 1, notes: [], values: vals, acodes: [], conceptId: "op" }],
  });
  const t24 = mk("20250310000001:D320000", 2024, [100]);
  const pair = (t25: ReturnType<typeof mk>) => pickEvidenceTables([
    { src: { tableId: t25.table_id, conceptIds: ["op"], periods: ["2025"], exprs: [] }, t: t25 },
    { src: { tableId: t24.table_id, conceptIds: ["op"], periods: ["2024"], exprs: [] }, t: t24 },
  ]);
  // 비교 셀이 null이면 2024 공시 유지
  expect(pair(mk("20260310000001:D320000", 2025, [110, null])).map((x) => x.src.tableId)).toEqual([
    "20260310000001:D320000", "20250310000001:D320000",
  ]);
  // 비교 셀 값이 재작성(120 ≠ 100)됐으면 2024 공시 유지
  expect(pair(mk("20260310000001:D320000", 2025, [110, 120])).map((x) => x.src.tableId)).toEqual([
    "20260310000001:D320000", "20250310000001:D320000",
  ]);
  // 단위가 다르면 2024 공시 유지
  expect(pair(mk("20260310000001:D320000", 2025, [110, 100], "백만원")).map((x) => x.src.tableId)).toEqual([
    "20260310000001:D320000", "20250310000001:D320000",
  ]);
  // 기간 · 개념 · 단위 · 값이 모두 일치하면 2025 공시 한 장으로 대체
  expect(pair(mk("20260310000001:D320000", 2025, [110, 100])).map((x) => [x.src.tableId, [...x.src.periods].sort()])).toEqual([
    ["20260310000001:D320000", ["2024", "2025"]],
  ]);
  // 기준 시점(2025년 1분기) 안의 원본 공시(2025-03-10 접수)는 값이 같더라도 기준 시점 이후 공시(2026-03-10 접수)로 대체하지 않는다
  const t25Same = mk("20260310000001:D320000", 2025, [110, 100]);
  const withCutoff = (q: string) => pickEvidenceTables([
    { src: { tableId: t25Same.table_id, conceptIds: ["op"], periods: ["2025"], exprs: [] }, t: t25Same },
    { src: { tableId: t24.table_id, conceptIds: ["op"], periods: ["2024"], exprs: [] }, t: t24 },
  ], quarterIndex(q));
  expect(withCutoff("2025년 1분기").map((x) => [x.src.tableId, x.src.periods])).toEqual([
    ["20260310000001:D320000", ["2025"]],
    ["20250310000001:D320000", ["2024"]],
  ]);
  // 기준 시점이 2026년 1분기면 2025년 사업보고서도 기준 시점 안이므로 한 장으로 합칠 수 있다
  expect(withCutoff("2026년 1분기").map((x) => [x.src.tableId, [...x.src.periods].sort()])).toEqual([
    ["20260310000001:D320000", ["2024", "2025"]],
  ]);
});

it("검색 결과 기준 시점 이후 경고는 공시 접수일(tableId 앞 8자리)을 기준으로 판정한다", async () => {
  const { filingAfterCutoff, defaultFilingVersion, sortFilingsByCutoff } = await import("../api");
  const annual2024 = { table_id: "20250310000123:D320000", period: "2024-12-31" };
  expect(filingAfterCutoff(annual2024, "2024년 4분기")).toBe(true);
  expect(filingAfterCutoff(annual2024, "2025년 1분기")).toBe(false);
  // 로컬 표(14자리 접수번호 아님)는 보고기간 기준
  expect(filingAfterCutoff({ table_id: "SKT_2026Q1_PL", period: "당분기" }, "2026년 1분기")).toBe(false);

  // 기준 시점 우선 버전 선택 및 목록 정렬
  const v = (table_id: string, period: string, title = "손익계산서"): SearchResult =>
    ({ table_id, company: "SKT", title, basis: "연결", period, unit: "원", score: 1, hits: [] });
  const grouped: SearchResult = {
    ...v("20261114000001:D320000", "2026-09-30"),
    versions: [
      v("20261114000001:D320000", "2026-09-30"),
      v("20260515000001:D320000", "2026-03-31"),
      v("20260318000001:D320000", "2025-12-31"),
    ],
  };
  // 2026년 1분기 기준: 3Q26 · 1Q26(5월 접수)은 기준 시점 이후이므로 2025 사업보고서(3월 접수)가 기본
  expect(defaultFilingVersion(grouped, "2026년 1분기").table_id).toBe("20260318000001:D320000");
  // 2026년 2분기 기준: 1Q26(5월 접수)이 기준 시점 이내 최신이므로 기본
  expect(defaultFilingVersion(grouped, "2026년 2분기").table_id).toBe("20260515000001:D320000");

  const futureOnly = v("20261114000002:D210000", "2026-09-30", "재무상태표");
  const exactMatch = v("20260318000003:D520000", "2026-03-31", "현금흐름표");
  const sorted = sortFilingsByCutoff([futureOnly, grouped, exactMatch], "2026년 1분기");
  expect(sorted.map((x) => x.title)).toEqual(["현금흐름표", "손익계산서", "재무상태표"]);
});

// #411 주석 표: 차원 있는 행 · 같은 rowKey 두 행 · negated 행
it("주석 표 행의 rowKey는 그대로, 같은 키 두 행은 r로 구분, negated는 표시만 뒤집는다", () => {
  const ppe = "ifrs-full_PropertyPlantAndEquipment";
  const land = `${ppe}|ifrs-full_ClassesOfPropertyPlantAndEquipmentAxis=ifrs-full_LandMember`;
  const row = (r: number, label: string, rowKey: string, values: number[], negated?: boolean) =>
    ({ r, label, path: "", grp: "", depth: 1, notes: [], values, acodes: [], conceptId: ppe, rowKey, negated });
  const t = toSourceTable({
    tableId: "x:D822105", rceptNo: "x", company: "SKT", title: "유형자산", noteNo: "15-1", basis: "연결", period: "2026-09-30", unit: "원",
    cols: ["당기"], raw: [],
    rows: [row(0, "기초", land, [100]), row(1, "감가상각", land, [30], true), row(2, "기말", land, [70])],
  });
  expect(t.note_no).toBe("15-1");
  expect(t.rows.map((x) => [x.r, x.rowKey])).toEqual([[0, land], [1, land], [2, land]]);
  expect(t.rows[1].values).toEqual([30]);  // 원본 값 유지
  expect(t.rows.map((x) => shown(x, x.values[0]))).toEqual([100, -30, 70]);
  expect(shown(t.rows[1], null)).toBeNull();
  expect(t.raw.slice(1).map((x) => x[1][1])).toEqual(["100", "-30", "70"]);  // 원본 창 폴백도 표시 부호
});

it("비교 합계는 negated 셀을 표시 부호로 더하고, Part 값(Agent 입력)은 원본 부호를 유지한다", async () => {
  const { total } = await import("../local/server");
  const ps = [{ card_id: "a", cell_id: "x#r0c0", label: "기초", value_bil: 10 },
    { card_id: "a", cell_id: "x#r1c0", label: "감가상각", value_bil: 3, negated: true }];
  expect(total(ps)).toBe(7);
  expect(ps.reduce((a, p) => a + p.value_bil, 0)).toBe(13);  // ai.ts 계정 대응 비교 합산
  expect(total([{ card_id: "a", cell_id: "c", label: "x", value_bil: null, negated: true }])).toBeNull();
});
