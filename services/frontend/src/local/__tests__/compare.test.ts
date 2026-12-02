import { afterEach, describe, expect, it } from "vitest";
import { api, toSourceTable, type SourceTable } from "../../api";
import { cacheTable, clearTableCache } from "../server";
import { CONS, finVersion, load as loadDart, type DashboardData } from "../dart";
import { panelOf } from "../dashboard";
import FIN from "../financials.json";

afterEach(() => {
  clearTableCache();
});

describe("비교 계산 (D34 · D36)", () => {
  it("이름 사전으로 맞춘 줄은 lines에, 한쪽만 있는 행은 unmatched에 둔다", async () => {
    const sid = crypto.randomUUID();
    await api.postEvents(sid, [
      { type: "add_card", card_id: "s", table_id: "SKT_2026Q1:1:1", rows: [5], cols: [1] }, // 감가상각비
      { type: "add_card", card_id: "k", table_id: "KT_2026Q1:2:1", rows: [0, 1], cols: [0] }, // 종업원급여, 감가상각비
      { type: "create_compare", card_id: "cmp", sources: ["s", "k"] },
    ]);
    const res = await api.compare(sid, "cmp");
    expect(res.lines).toHaveLength(1);
    expect(res.lines[0]).toMatchObject({ concept_id: "da", why: "계정 사전" });
    expect(res.unmatched.some((u) => u.label === "종업원급여")).toBe(true);
  });

  it("이름이 달라도 stdConceptId가 같으면 '표준 계정'으로 우선 묶는다", async () => {
    const t1: SourceTable = {
      table_id: "TEST_SKT:D320000", rcept_no: "20260318000001", company: "SKT", title: "손익계산서", note_no: null,
      rcept_date: "2026-03-18", basis: "연결", period: "2025", unit: "억원", caption: [], header_rows: 1, label_cols: 1,
      cols: ["2025"],
      rows: [
        { r: 0, label: "영업수익", path: "", grp: "", depth: 0, notes: [], values: [170000], acodes: [null], conceptId: "dart_OperatingRevenue", stdConceptId: "ifrs-full_Revenue" },
        { r: 1, label: "SKT전용항목", path: "", grp: "", depth: 0, notes: [], values: [100], acodes: [null], conceptId: "entity_skt_only", stdConceptId: null },
      ],
      raw: [],
    };
    const t2: SourceTable = {
      table_id: "TEST_KT:D320000", rcept_no: "20260318000002", company: "KT", title: "손익계산서", note_no: null,
      rcept_date: "2026-03-18", basis: "연결", period: "2025", unit: "억원", caption: [], header_rows: 1, label_cols: 1,
      cols: ["2025"],
      rows: [
        { r: 0, label: "매출액", path: "", grp: "", depth: 0, notes: [], values: [280000], acodes: [null], conceptId: "ifrs-full_Revenue", stdConceptId: "ifrs-full_Revenue" },
      ],
      raw: [],
    };
    cacheTable(t1);
    cacheTable(t2);

    const sid = crypto.randomUUID();
    await api.postEvents(sid, [
      { type: "add_card", card_id: "c1", table_id: t1.table_id, rows: [0, 1], cols: [0] },
      { type: "add_card", card_id: "c2", table_id: t2.table_id, rows: [0], cols: [0] },
      { type: "create_compare", card_id: "cmp", sources: ["c1", "c2"] },
    ]);
    const res = await api.compare(sid, "cmp");
    expect(res.lines).toHaveLength(1);
    expect(res.lines[0]).toMatchObject({ why: "표준 계정", concept_id: "ifrs-full_Revenue", totals: [17000, 28000] });
    expect(res.unmatched).toHaveLength(1);
    expect(res.unmatched[0].label).toBe("SKT전용항목");
  });

  it("확인 ✓는 cells 일치 시 confirmed, 불일치 시 recheck, 예전 거부(false)는 무시한다", async () => {
    const sid = crypto.randomUUID();
    await api.postEvents(sid, [
      { type: "add_card", card_id: "s", table_id: "SKT_2026Q1:1:1", rows: [5], cols: [1] },
      { type: "add_card", card_id: "k", table_id: "KT_2026Q1:2:1", rows: [1], cols: [0] },
      { type: "create_compare", card_id: "cmp", sources: ["s", "k"] },
    ]);

    const initial = await api.compare(sid, "cmp");
    const line = initial.lines[0];
    const sktCells = line.values[0]!.map((p) => p.cell_id);
    const ktCells = line.values[1]!.map((p) => p.cell_id);

    // 예전 거부(accepted: false) 기록은 계산과 표시에 영향 없음
    await api.postEvents(sid, [
      { type: "confirm_mapping", concept_id: "da", company: "SKT", cells: sktCells, accepted: false },
    ]);
    const afterFalse = await api.compare(sid, "cmp");
    expect(afterFalse.lines).toHaveLength(1);
    expect(afterFalse.lines[0]).toMatchObject({ confirmed: false, recheck: false });

    // 양쪽 모두 같은 cells로 확인(accepted: true) → confirmed
    await api.postEvents(sid, [
      { type: "confirm_mapping", concept_id: "da", company: "SKT", cells: sktCells, accepted: true },
      { type: "confirm_mapping", concept_id: "da", company: "KT", cells: ktCells, accepted: true },
    ]);
    const afterConfirm = await api.compare(sid, "cmp");
    expect(afterConfirm.lines[0]).toMatchObject({ confirmed: true, recheck: false });

    // 저장된 cells가 현재 셀과 다르면 recheck: true, confirmed: false
    await api.postEvents(sid, [
      { type: "confirm_mapping", concept_id: "da", company: "KT", cells: ["KT_2026Q1:2:1#r99c0"], accepted: true },
    ]);
    const afterDrift = await api.compare(sid, "cmp");
    expect(afterDrift.lines[0]).toMatchObject({ confirmed: false, recheck: true });
  });
});

describe("서버 응답 변환 및 대시보드 주입 (D36)", () => {
  it("camelCase 서버 표 응답을 SourceTable로 변환한다", () => {
    const tbl = toSourceTable({
      tableId: "20260318000532:D320000",
      rceptNo: "20260318000532",
      rceptDate: "2026-03-18",
      company: "SKT",
      title: "손익계산서",
      noteNo: null,
      basis: "연결",
      period: "2025",
      unit: "백만원",
      cols: ["2025", "2024"],
      headerRows: 2,
      labelCols: 1,
      rows: [
        { r: 0, label: "영업수익", path: "영업수익", grp: "", depth: 0, notes: ["주1"], values: [17099213, 17940600], acodes: [null, null], conceptId: "dart_OperatingRevenue", stdConceptId: "ifrs-full_Revenue" },
      ],
    });
    expect(tbl).toMatchObject({
      table_id: "20260318000532:D320000",
      rcept_no: "20260318000532",
      rcept_date: "2026-03-18",
      header_rows: 2,
      label_cols: 1,
      raw: [],
    });
    expect(tbl.rows[0]).toMatchObject({
      conceptId: "dart_OperatingRevenue",
      stdConceptId: "ifrs-full_Revenue",
      values: [17099213, 17940600],
    });
  });

  it("dart.load()로 서버 대시보드 응답을 넣으면 CONS와 패널 차트 값이 갱신된다", () => {
    const prevVersion = finVersion.value;
    try {
      loadDart({
        values: [
          { metric: "rev", company: "SKT", basis: "consolidated", period: "2025", value: 12345000000000, unit: "원", conceptId: "ifrs-full_Revenue", tableId: "t1" },
        ],
        missing: [],
      });
      expect(finVersion.value).toBe(prevVersion + 1);
      expect(CONS.rev[4]).toBe(123450);
      const revChart = panelOf("pl_rev")!.chart();
      expect(revChart.type === "bars" && revChart.series[0].v[4]).toBe(123450);
    } finally {
      loadDart(FIN as unknown as DashboardData);
    }
  });
});
