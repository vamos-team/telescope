import { afterEach, describe, expect, it, vi } from "vitest";
import { computed } from "vue";
import { createPinia, setActivePinia } from "pinia";
import { api, isTableMissingError, toSourceTable, type SourceTable } from "../../api";
import { SyncError } from "../../sync/outbox";
import { cacheTable, clearTableCache } from "../server";
import { CONS, finVersion, load as loadDart, type DashboardData } from "../dart";
import { matchDashEvidencePair, noTableCountOf, panelEvidenceSources, panelOf } from "../dashboard";
import { useCanvas } from "../../stores/canvas";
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

  it("주석 표 차원 행은 rowKey 축 · 멤버로 따로 묶고, 비교·차트 합계는 negated와 무관하게 원본 값을 쓴다(#411, #421)", async () => {
    const da = "ifrs-full_DepreciationExpense";
    const bld = `${da}|ifrs-full_ClassesOfPropertyPlantAndEquipmentAxis=ifrs-full_BuildingsMember`;
    const note = (co: string, all: number, building: number, negAll: boolean): SourceTable => ({
      table_id: `TEST_${co}:D822105`, rcept_no: "20260318000001", company: co, title: "유형자산", note_no: "15-1",
      rcept_date: "2026-03-18", basis: "연결", period: "2025", unit: "억원", caption: [], header_rows: 1, label_cols: 1,
      cols: ["2025"], raw: [],
      rows: [
        { r: 0, label: "감가상각비", path: "", grp: "", depth: 0, notes: [], values: [all], acodes: [null], conceptId: da, stdConceptId: da, rowKey: da, negated: negAll },
        { r: 1, label: "건물", path: "", grp: "", depth: 1, notes: [], values: [building], acodes: [null], conceptId: da, stdConceptId: da, rowKey: bld, negated: true },
      ],
    });
    // SKT는 감가상각비 전체가 negated: true, KT는 negated: false여도 같은 원본 부호로 비교된다
    cacheTable(note("SKT", 200, 100, true));
    cacheTable(note("KT", 150, 60, false));
    const sid = crypto.randomUUID();
    await api.postEvents(sid, [
      { type: "add_card", card_id: "c1", table_id: "TEST_SKT:D822105", rows: [0, 1], cols: [0] },
      { type: "add_card", card_id: "c2", table_id: "TEST_KT:D822105", rows: [0, 1], cols: [0] },
      { type: "create_compare", card_id: "cmp", sources: ["c1", "c2"] },
      { type: "create_compare", card_id: "cht", sources: ["c1", "c2"], view: "chart" },
    ]);
    const res = await api.compare(sid, "cmp");
    const chartRes = await api.compare(sid, "cht");
    expect(res.lines.map((l) => [l.concept_id, l.totals])).toEqual([[da, [20, 15]], [bld, [10, 6]]]);
    expect(chartRes.lines.map((l) => [l.concept_id, l.totals])).toEqual([[da, [20, 15]], [bld, [10, 6]]]);
    expect(res.lines[0].values[0]![0].value_bil).toBe(20);
  });

  it("한 회사 그룹 안에서 negated 행과 일반 행이 함께 합산될 때도 원본 값 기준으로 더한다(#421)", async () => {
    const exp = "ifrs-full_DepreciationAndAmortisationExpense";
    const skt: SourceTable = {
      table_id: "TEST_SKT_MIX:U801300", rcept_no: "20260318000001", company: "SKT", title: "비용 상세", note_no: "7",
      rcept_date: "2026-03-18", basis: "연결", period: "2025", unit: "억원", caption: [], header_rows: 1, label_cols: 1,
      cols: ["2025"], raw: [],
      rows: [
        { r: 0, label: "유형자산상각", path: "", grp: "", depth: 0, notes: [], values: [120], acodes: [null], conceptId: exp, stdConceptId: exp, rowKey: exp, negated: false },
        { r: 1, label: "무형자산상각", path: "", grp: "", depth: 0, notes: [], values: [80], acodes: [null], conceptId: exp, stdConceptId: exp, rowKey: exp, negated: true },
      ],
    };
    const kt: SourceTable = {
      table_id: "TEST_KT_MIX:D822100", rcept_no: "20260318000002", company: "KT", title: "비용 상세", note_no: "12",
      rcept_date: "2026-03-18", basis: "연결", period: "2025", unit: "억원", caption: [], header_rows: 1, label_cols: 1,
      cols: ["2025"], raw: [],
      rows: [
        { r: 0, label: "감가상각비", path: "", grp: "", depth: 0, notes: [], values: [150], acodes: [null], conceptId: exp, stdConceptId: exp, rowKey: exp, negated: true },
      ],
    };
    cacheTable(skt);
    cacheTable(kt);
    const sid = crypto.randomUUID();
    await api.postEvents(sid, [
      { type: "add_card", card_id: "c1", table_id: skt.table_id, rows: [0, 1], cols: [0] },
      { type: "add_card", card_id: "c2", table_id: kt.table_id, rows: [0], cols: [0] },
      { type: "create_compare", card_id: "cmp", sources: ["c1", "c2"] },
    ]);
    const res = await api.compare(sid, "cmp");
    expect(res.lines).toHaveLength(1);
    expect(res.lines[0].totals).toEqual([20, 15]);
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
      // raw가 없는 XBRL 표는 행 · 열로 원본 표를 만들어 넣는다(#379) → 머리 행 1줄
      header_rows: 1,
      label_cols: 1,
      raw: [
        [["th", "", 1, 1, 0], ["th", "2025", 1, 1, 1], ["th", "2024", 1, 1, 2]],
        [["td", "영업수익", 1, 1, 0], ["td", "17,099,213", 1, 1, 1], ["td", "17,940,600", 1, 1, 2]],
      ],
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

describe("대시보드 근거 표 펼치기 및 누락 표 안내 (D31 · D32)", () => {
  it("capex 패널은 2023~2025 원본 표 6장과 2021~2022 근거 표 없는 값 2개를 계산한다", () => {
    const src = panelEvidenceSources("capex");
    expect(src.tables).toHaveLength(6);
    expect(src.noTableCount).toBe(2);
    expect(noTableCountOf("capex")).toBe(2);
  });

  it("4분기 계산값(derived)의 두 원본 표를 펼치고 기존 표 카드는 재사용한다", async () => {
    setActivePinia(createPinia());
    const tAnnual: SourceTable = {
      table_id: "20250317000684:D320000", rcept_no: "20250317000684", company: "SKT", title: "손익계산서(연간)", note_no: null,
      rcept_date: "2025-03-17", basis: "연결", period: "2024", unit: "백만원", caption: [], header_rows: 1, label_cols: 1,
      cols: ["2024", "2023"],
      rows: [
        { r: 0, label: "영업수익", path: "", grp: "", depth: 0, notes: [], values: [17940609, 17608511], acodes: [null, null], conceptId: "ifrs-full_Revenue", stdConceptId: "ifrs-full_Revenue" },
        { r: 1, label: "영업이익", path: "", grp: "", depth: 0, notes: [], values: [1823400, 1753200], acodes: [null, null], conceptId: "dart_OperatingIncomeLoss", stdConceptId: "dart_OperatingIncomeLoss" },
      ],
      raw: [],
    };
    const tQ3: SourceTable = {
      table_id: "20241114002758:D320000", rcept_no: "20241114002758", company: "SKT", title: "손익계산서(3분기)", note_no: null,
      rcept_date: "2024-11-14", basis: "연결", period: "2024Q3", unit: "백만원", caption: [], header_rows: 1, label_cols: 1,
      cols: ["2024Q1-Q3"],
      rows: [
        { r: 0, label: "영업수익", path: "", grp: "", depth: 0, notes: [], values: [13429088], acodes: [null], conceptId: "ifrs-full_Revenue", stdConceptId: "ifrs-full_Revenue" },
      ],
      raw: [],
    };
    cacheTable(tAnnual);
    cacheTable(tQ3);

    try {
      loadDart({
        values: [
          {
            metric: "rev", company: "SKT", basis: "consolidated", period: "2024Q4", value: 4511521000000, unit: "원",
            conceptId: "ifrs-full_Revenue", tableId: null,
            derived: {
              op: "subtract",
              expr: "연간 − 3분기 누적",
              inputs: [
                { role: "annual", tableId: tAnnual.table_id, conceptId: "ifrs-full_Revenue", period: "2024", value: 17940609000000 },
                { role: "ytd_q3", tableId: tQ3.table_id, conceptId: "ifrs-full_Revenue", period: "2024Q1-Q3", value: 13429088000000 },
              ],
            },
          },
        ],
        missing: [],
      });

      const ls = new Map<string, string>();
      vi.stubGlobal("window", { setTimeout: () => 0 });
      vi.stubGlobal("localStorage", {
        getItem: (k: string) => ls.get(k) ?? null,
        setItem: (k: string, v: string) => { ls.set(k, v); },
        removeItem: (k: string) => { ls.delete(k); },
      });
      const cv = useCanvas();
      cv.login("1001");
      await cv.newCanvas({ name: "테스트" });
      const dashId = cv.addDash("plq_rev", { x: 0, y: 0 });
      const first = await cv.expandDashEvidence(dashId);
      expect(first).toMatchObject({ created: 2, linked: 0, failed: 0 });
      expect(first.cardIds).toHaveLength(2);
      const tableCards = cv.cards.filter((c) => c.kind === "table");
      expect(tableCards).toHaveLength(2);
      expect(tableCards[0].kind === "table" && tableCards[0].rows).toEqual([0]);
      expect(cv.links.filter((l) => l.target === dashId)).toHaveLength(2);

      // 다시 눌러도 중복 표 카드를 만들지 않는다
      const second = await cv.expandDashEvidence(dashId);
      expect(second).toMatchObject({ created: 0, linked: 0, failed: 0 });
      expect(second.cardIds).toHaveLength(2);
      expect(cv.cards.filter((c) => c.kind === "table")).toHaveLength(2);

      // 펼친 직후에는 순수 대시보드 근거 표로 판별된다
      const expandedTableIds = cv.cards.filter((c) => c.kind === "table").map((c) => c.id);
      expect(expandedTableIds.every((id) => cv.isPureDashEvidenceTable(id))).toBe(true);
      expect(matchDashEvidencePair(cv.cards.find((c) => c.id === dashId), cv.cards.find((c) => c.id === expandedTableIds[0]))).toMatchObject({
        table: { id: expandedTableIds[0] },
        dash: { id: dashId },
      });

      // 다른 연결이나 수정이 생기면 순수 근거 표에서 해제되고, 선 메모가 붙은 연결은 접기에서 제외된다
      const firstId = expandedTableIds[0];
      cv.editCell(firstId, 0, 0, 999);
      expect(cv.isPureDashEvidenceTable(firstId)).toBe(false);
      cv.editCell(firstId, 0, 0, 17000);
      delete (cv.cards.find((c) => c.id === firstId) as { edits: Record<string, number | null> }).edits["0,0"];
      expect(cv.isPureDashEvidenceTable(firstId)).toBe(true);

      // 접기를 누르면 펼쳐 둔 근거 표 카드와 연결이 함께 정리된다
      expect(cv.collapseDashEvidence(dashId)).toBe(2);
      expect(cv.cards.filter((c) => c.kind === "table")).toHaveLength(0);
      expect(cv.links.filter((l) => l.target === dashId)).toHaveLength(0);
    } finally {
      vi.unstubAllGlobals();
      loadDart(FIN as unknown as DashboardData);
    }
  });

  it("원본 표를 불러오지 못해도 빈 표 카드를 생성·연결하고 안내 문구를 남긴다", async () => {
    setActivePinia(createPinia());
    const ls = new Map<string, string>();
    vi.stubGlobal("window", { setTimeout: () => 0 });
    vi.stubGlobal("localStorage", {
      getItem: (k: string) => ls.get(k) ?? null,
      setItem: (k: string, v: string) => { ls.set(k, v); },
      removeItem: (k: string) => { ls.delete(k); },
    });
    try {
      loadDart({
        values: [
          { metric: "rev", company: "SKT", basis: "consolidated", period: "2025", value: 17000000000000, unit: "원", conceptId: "ifrs-full_Revenue", tableId: "MISSING_TABLE:D320000" },
        ],
        missing: [],
      });
      const cv = useCanvas();
      cv.login("1001");
      await cv.newCanvas({ name: "테스트" });
      const dashId = cv.addDash("pl_rev", { x: 0, y: 0 });
      const res = await cv.expandDashEvidence(dashId);
      expect(res).toMatchObject({ created: 0, linked: 0, failed: 1 });
      expect(res.cardIds).toHaveLength(1);
      const tableCards = cv.cards.filter((c) => c.kind === "table");
      expect(tableCards).toHaveLength(1);
      expect(tableCards[0].kind === "table" && tableCards[0].tableId).toBe("MISSING_TABLE:D320000");
      expect(tableCards[0].kind === "table" && tableCards[0].rows).toEqual([]);
      expect(cv.links.filter((l) => l.target === dashId)).toHaveLength(1);
      expect(cv.error).toContain("빈 카드로 표시했습니다");
    } finally {
      vi.unstubAllGlobals();
      loadDart(FIN as unknown as DashboardData);
    }
  });

  it("같은 원본 셀을 선택한 카드 두 장은 중복 합산하지 않는다", async () => {
    const t1: SourceTable = {
      table_id: "DUP_SKT:D320000", rcept_no: "20260318000010", company: "SKT", title: "손익계산서", note_no: null,
      rcept_date: "2026-03-18", basis: "연결", period: "2025", unit: "억원", caption: [], header_rows: 1, label_cols: 1,
      cols: ["2025"],
      rows: [{ r: 0, label: "영업수익", path: "", grp: "", depth: 0, notes: [], values: [170000], acodes: [null], conceptId: "dart_OperatingRevenue", stdConceptId: "ifrs-full_Revenue" }],
      raw: [],
    };
    const t2: SourceTable = {
      table_id: "DUP_KT:D320000", rcept_no: "20260318000011", company: "KT", title: "손익계산서", note_no: null,
      rcept_date: "2026-03-18", basis: "연결", period: "2025", unit: "억원", caption: [], header_rows: 1, label_cols: 1,
      cols: ["2025"],
      rows: [{ r: 0, label: "매출액", path: "", grp: "", depth: 0, notes: [], values: [280000], acodes: [null], conceptId: "ifrs-full_Revenue", stdConceptId: "ifrs-full_Revenue" }],
      raw: [],
    };
    cacheTable(t1);
    cacheTable(t2);
    const sid = crypto.randomUUID();
    await api.postEvents(sid, [
      { type: "add_card", card_id: "s1", table_id: t1.table_id, rows: [0], cols: [0] },
      { type: "add_card", card_id: "s2", table_id: t1.table_id, rows: [0], cols: [0] },
      { type: "add_card", card_id: "k1", table_id: t2.table_id, rows: [0], cols: [0] },
      { type: "create_compare", card_id: "cmp", sources: ["s1", "s2", "k1"] },
    ]);
    const res = await api.compare(sid, "cmp");
    expect(res.lines).toHaveLength(1);
    expect(res.lines[0].totals).toEqual([17000, 28000]);
  });

  it("캐시 표에서 찾지 못한 행(rows: [99])이 있어도 postEvents·context·evidence가 실패하지 않는다", async () => {
    const t1: SourceTable = {
      table_id: "SHORT_SKT:D320000", rcept_no: "20260318000020", company: "SKT", title: "손익계산서", note_no: null,
      rcept_date: "2026-03-18", basis: "연결", period: "2025", unit: "억원", caption: [], header_rows: 1, label_cols: 1,
      cols: ["2025"],
      rows: [{ r: 0, label: "감가상각비", path: "", grp: "", depth: 0, notes: [], values: [3000], acodes: [null], conceptId: null, stdConceptId: null }],
      raw: [],
    };
    cacheTable(t1);
    const sid = crypto.randomUUID();
    await expect(api.postEvents(sid, [
      { type: "add_card", card_id: "c1", table_id: t1.table_id, rows: [0, 99], cols: [0] },
      { type: "edit_cell", card_id: "c1", r: 99, c: 0, value: 123 },
    ])).resolves.toBeTruthy();
    const ctx = await api.context(sid, "검토");
    expect(ctx.layers.L2_workspace).toContain("감가상각비");
    const evs = await api.evidence(sid);
    expect(evs.length).toBeGreaterThanOrEqual(0);
  });

  it("재확인이 필요한 대응은 분석 컨텍스트에 사용자 확인 대응으로 전달하지 않는다", async () => {
    const sid = crypto.randomUUID();
    await api.postEvents(sid, [
      { type: "add_card", card_id: "s", table_id: "SKT_2026Q1:1:1", rows: [5], cols: [1] },
      { type: "add_card", card_id: "k", table_id: "KT_2026Q1:2:1", rows: [1], cols: [0] },
      { type: "create_compare", card_id: "cmp", sources: ["s", "k"] },
    ]);
    const initial = await api.compare(sid, "cmp");
    const sktCells = initial.lines[0].values[0]!.map((p) => p.cell_id);
    await api.postEvents(sid, [
      { type: "confirm_mapping", concept_id: "da", company: "SKT", cells: sktCells, accepted: true },
      { type: "confirm_mapping", concept_id: "da", company: "KT", cells: ["KT_2026Q1:2:1#r99c0"], accepted: true },
    ]);
    const ctx = await api.context(sid, "검토");
    expect(ctx.layers.L3_edits).toContain("사용자 확인 대응 da (SKT)");
    expect(ctx.layers.L3_edits).not.toContain("사용자 확인 대응 da (KT)");
  });

  it("같은 회사의 연결·별도 그룹은 회사별 병합 셀로 함께 확인할 수 있다", async () => {
    const tCons: SourceTable = {
      table_id: "SAME_CO_CONS:D320000", rcept_no: "20260318000030", company: "SKT", title: "연결 손익", note_no: null,
      rcept_date: "2026-03-18", basis: "연결", period: "2025", unit: "억원", caption: [], header_rows: 1, label_cols: 1,
      cols: ["2025"],
      rows: [{ r: 0, label: "영업수익", path: "", grp: "", depth: 0, notes: [], values: [170000], acodes: [null], conceptId: null, stdConceptId: "ifrs-full_Revenue" }],
      raw: [],
    };
    const tSep: SourceTable = {
      table_id: "SAME_CO_SEP:D320000", rcept_no: "20260318000031", company: "SKT", title: "별도 손익", note_no: null,
      rcept_date: "2026-03-18", basis: "별도", period: "2025", unit: "억원", caption: [], header_rows: 1, label_cols: 1,
      cols: ["2025"],
      rows: [{ r: 0, label: "매출액", path: "", grp: "", depth: 0, notes: [], values: [120000], acodes: [null], conceptId: null, stdConceptId: "ifrs-full_Revenue" }],
      raw: [],
    };
    cacheTable(tCons);
    cacheTable(tSep);
    const sid = crypto.randomUUID();
    await api.postEvents(sid, [
      { type: "add_card", card_id: "c1", table_id: tCons.table_id, rows: [0], cols: [0] },
      { type: "add_card", card_id: "c2", table_id: tSep.table_id, rows: [0], cols: [0] },
      { type: "create_compare", card_id: "cmp", sources: ["c1", "c2"] },
    ]);
    const initial = await api.compare(sid, "cmp");
    const mergedCells = initial.lines[0].values.flatMap((ps) => (ps ?? []).map((p) => p.cell_id));
    await api.postEvents(sid, [
      { type: "confirm_mapping", concept_id: "ifrs-full_Revenue", company: "SKT", cells: mergedCells, accepted: true },
    ]);
    const confirmed = await api.compare(sid, "cmp");
    expect(confirmed.lines[0]).toMatchObject({ confirmed: true, recheck: false });
  });

  it("근거 펼치기는 필요한 행이 없는 기존 카드를 재사용하지 않고 새 근거 카드를 만든다", async () => {
    setActivePinia(createPinia());
    const ls = new Map<string, string>();
    vi.stubGlobal("window", { setTimeout: () => 0 });
    vi.stubGlobal("localStorage", {
      getItem: (k: string) => ls.get(k) ?? null,
      setItem: (k: string, v: string) => { ls.set(k, v); },
      removeItem: (k: string) => { ls.delete(k); },
    });
    try {
      const tbl: SourceTable = {
        table_id: "REUSE_SKT:D320000", rcept_no: "20260318000040", company: "SKT", title: "손익계산서", note_no: null,
        rcept_date: "2026-03-18", basis: "연결", period: "2025", unit: "억원", caption: [], header_rows: 1, label_cols: 1,
        cols: ["2025"],
        rows: [
          { r: 0, label: "영업수익", path: "", grp: "", depth: 0, notes: [], values: [170000], acodes: [null], conceptId: "ifrs-full_Revenue", stdConceptId: "ifrs-full_Revenue" },
          { r: 1, label: "영업이익", path: "", grp: "", depth: 0, notes: [], values: [18000], acodes: [null], conceptId: "dart_OperatingIncomeLoss", stdConceptId: "dart_OperatingIncomeLoss" },
        ],
        raw: [],
      };
      cacheTable(tbl);
      loadDart({
        values: [
          { metric: "rev", company: "SKT", basis: "consolidated", period: "2025", value: 17000000000000, unit: "원", conceptId: "ifrs-full_Revenue", tableId: tbl.table_id },
        ],
        missing: [],
      });
      const cv = useCanvas();
      cv.login("1001");
      await cv.newCanvas({ name: "테스트" });
      // 영업이익(행 1)만 선택된 기존 카드
      const userCardId = cv.addTableCard(tbl.table_id, [1], [0], 0, { x: 0, y: 0 });
      const dashId = cv.addDash("pl_rev", { x: 600, y: 0 });
      const res = await cv.expandDashEvidence(dashId);
      expect(res.created).toBe(1);
      expect(cv.cards.filter((c) => c.kind === "table")).toHaveLength(2);
      const userCard = cv.cards.find((c) => c.id === userCardId);
      expect(userCard?.kind === "table" && userCard.rows).toEqual([1]);
    } finally {
      vi.unstubAllGlobals();
      loadDart(FIN as unknown as DashboardData);
    }
  });

  it("같은 표준 계정의 기초·기말 잔액은 합산하지 않고 같은 의미의 행끼리 분리 대응한다", async () => {
    const tSkt: SourceTable = {
      table_id: "CF_SKT:D520000", rcept_no: "20260318000050", company: "SKT", title: "현금흐름표", note_no: null,
      rcept_date: "2026-03-18", basis: "연결", period: "2025", unit: "십억원", caption: [], header_rows: 1, label_cols: 1,
      cols: ["2025"],
      rows: [
        { r: 0, label: "기초의 현금및현금성자산", path: "", grp: "", depth: 0, notes: [], values: [10], acodes: [null], conceptId: null, stdConceptId: "ifrs-full_CashAndCashEquivalents" },
        { r: 1, label: "기말의 현금및현금성자산", path: "", grp: "", depth: 0, notes: [], values: [20], acodes: [null], conceptId: null, stdConceptId: "ifrs-full_CashAndCashEquivalents" },
      ],
      raw: [],
    };
    const tKt: SourceTable = {
      table_id: "CF_KT:D520000", rcept_no: "20260318000051", company: "KT", title: "현금흐름표", note_no: null,
      rcept_date: "2026-03-18", basis: "연결", period: "2025", unit: "십억원", caption: [], header_rows: 1, label_cols: 1,
      cols: ["2025"],
      rows: [
        { r: 0, label: "기초 현금", path: "", grp: "", depth: 0, notes: [], values: [15], acodes: [null], conceptId: null, stdConceptId: "ifrs-full_CashAndCashEquivalents" },
        { r: 1, label: "기말 현금", path: "", grp: "", depth: 0, notes: [], values: [25], acodes: [null], conceptId: null, stdConceptId: "ifrs-full_CashAndCashEquivalents" },
      ],
      raw: [],
    };
    cacheTable(tSkt);
    cacheTable(tKt);
    const sid = crypto.randomUUID();
    await api.postEvents(sid, [
      { type: "add_card", card_id: "s", table_id: tSkt.table_id, rows: [0, 1], cols: [0] },
      { type: "add_card", card_id: "k", table_id: tKt.table_id, rows: [0, 1], cols: [0] },
      { type: "create_compare", card_id: "cmp", sources: ["s", "k"] },
    ]);
    const res = await api.compare(sid, "cmp");
    expect(res.lines).toHaveLength(2);
    expect(res.lines[0].totals).toEqual([10, 15]);
    expect(res.lines[1].totals).toEqual([20, 25]);
  });

  it("근거 펼치기는 기존 사용자 표를 재사용하지 않고, 캔버스를 저장·재열기한 뒤에도 자동 생성한 근거 표만 접는다", async () => {
    setActivePinia(createPinia());
    const ls = new Map<string, string>();
    vi.stubGlobal("window", { setTimeout: () => 0 });
    vi.stubGlobal("localStorage", {
      getItem: (k: string) => ls.get(k) ?? null,
      setItem: (k: string, v: string) => { ls.set(k, v); },
      removeItem: (k: string) => { ls.delete(k); },
    });
    try {
      const tbl: SourceTable = {
        table_id: "KEEP_USER_SKT:D320000", rcept_no: "20260318000060", company: "SKT", title: "손익계산서", note_no: null,
        rcept_date: "2026-03-18", basis: "연결", period: "2025", unit: "억원", caption: [], header_rows: 1, label_cols: 1,
        cols: ["2025"],
        rows: [
          { r: 0, label: "영업수익", path: "", grp: "", depth: 0, notes: [], values: [170000], acodes: [null], conceptId: "ifrs-full_Revenue", stdConceptId: "ifrs-full_Revenue" },
        ],
        raw: [],
      };
      cacheTable(tbl);
      loadDart({
        values: [
          { metric: "rev", company: "SKT", basis: "consolidated", period: "2025", value: 17000000000000, unit: "원", conceptId: "ifrs-full_Revenue", tableId: tbl.table_id },
        ],
        missing: [],
      });
      const cv = useCanvas();
      cv.login("1001");
      await cv.newCanvas({ name: "테스트" });
      const cid = cv.canvasId;
      const userCardId = cv.addTableCard(tbl.table_id, [0], [0], 0, { x: 0, y: 0 });
      const dashId = cv.addDash("pl_rev", { x: 600, y: 0 });
      const exp = await cv.expandDashEvidence(dashId);
      expect(exp.created).toBe(1);
      expect(cv.cards.filter((c) => c.kind === "table")).toHaveLength(2);
      // 같은 대시보드에서 다시 펼쳐도 중복 생성하지 않음
      const exp2 = await cv.expandDashEvidence(dashId);
      expect(exp2.created).toBe(0);
      expect(cv.cards.filter((c) => c.kind === "table")).toHaveLength(2);
      // 저장 후 새 Pinia 스토어로 캔버스를 다시 열어도 자동 근거 표만 접히고 사용자 표는 보존됨
      cv.save();
      setActivePinia(createPinia());
      const cv2 = useCanvas();
      cv2.login("1001");
      await cv2.open(cid);
      expect(cv2.cards.filter((c) => c.kind === "table")).toHaveLength(2);
      cv2.collapseDashEvidence(dashId);
      expect(cv2.links).toHaveLength(0);
      expect(cv2.cards.filter((c) => c.kind === "table").map((c) => c.id)).toEqual([userCardId]);
    } finally {
      vi.unstubAllGlobals();
      loadDart(FIN as unknown as DashboardData);
    }
  });

  it("4분기 계산 근거(2025Q1-Q3)는 3개월 열(vcol=0) 기존 표가 있어도 누적 열(vcol=1) 근거 카드를 별도로 만든다", async () => {
    setActivePinia(createPinia());
    const ls = new Map<string, string>();
    vi.stubGlobal("window", { setTimeout: () => 0 });
    vi.stubGlobal("localStorage", {
      getItem: (k: string) => ls.get(k) ?? null,
      setItem: (k: string, v: string) => { ls.set(k, v); },
      removeItem: (k: string) => { ls.delete(k); },
    });
    try {
      const tbl = toSourceTable({
        tableId: "Q3_CUM_SKT:D320000", rceptNo: "20251114000001", company: "SKT", title: "분기 손익계산서", noteNo: null,
        rceptDate: "2025-11-14", basis: "연결", period: "2025Q3", unit: "억원",
        cols: ["당기 3개월", "당기 누적", "전기 3개월", "전기 누적"],
        colPeriods: [
          { type: "duration", start: "2025-07-01", end: "2025-09-30" },
          { type: "duration", start: "2025-01-01", end: "2025-09-30" },
          { type: "duration", start: "2024-07-01", end: "2024-09-30" },
          { type: "duration", start: "2024-01-01", end: "2024-09-30" },
        ],
        rows: [
          { r: 0, label: "영업수익", path: "", grp: "", depth: 0, notes: [], values: [45000, 130000, 44000, 128000], acodes: [null, null, null, null], conceptId: "ifrs-full_Revenue", stdConceptId: "ifrs-full_Revenue" },
        ],
      });
      cacheTable(tbl);
      loadDart({
        values: [
          {
            metric: "rev", company: "SKT", basis: "consolidated", period: "2025Q4", value: 4000000000000, unit: "원",
            conceptId: "ifrs-full_Revenue", tableId: null,
            derived: { expr: "2025 - 2025Q1-Q3", inputs: [{ period: "2025Q1-Q3", conceptId: "ifrs-full_Revenue", tableId: tbl.table_id }] },
          },
        ],
        missing: [],
      });
      const cv = useCanvas();
      cv.login("1001");
      await cv.newCanvas({ name: "테스트" });
      const userCardId = cv.addTableCard(tbl.table_id, [0], [0, 1, 2, 3], 0, { x: 0, y: 0 });
      const dashId = cv.addDash("plq_rev", { x: 600, y: 0 });
      const exp = await cv.expandDashEvidence(dashId);
      expect(exp.created).toBe(1);
      const userCard = cv.cards.find((c) => c.id === userCardId);
      const createdCard = cv.cards.find((c) => c.id === exp.cardIds[0]);
      expect(userCard?.kind === "table" && userCard.vcol).toBe(0);
      expect(createdCard?.kind === "table" && createdCard.vcol).toBe(1);
    } finally {
      vi.unstubAllGlobals();
      loadDart(FIN as unknown as DashboardData);
    }
  });

  it("404·410만 원본 없음(isTableMissingError)으로 구분하고 503·네트워크 오류는 일시 오류로 본다", () => {
    expect(isTableMissingError(new SyncError(404, null, null, "not found"))).toBe(true);
    expect(isTableMissingError(new SyncError(410, null, null, "gone"))).toBe(true);
    expect(isTableMissingError(new SyncError(503, null, null, "unavailable"))).toBe(false);
    expect(isTableMissingError(new SyncError(0, null, null, "network"))).toBe(false);
  });

  it("사용자가 직접 추가해 대시보드에 메모 없이 연결한 표는 근거 접기에서 연결만 끊고 삭제하지 않는다", async () => {
    setActivePinia(createPinia());
    const ls = new Map<string, string>();
    vi.stubGlobal("window", { setTimeout: () => 0 });
    vi.stubGlobal("localStorage", {
      getItem: (k: string) => ls.get(k) ?? null,
      setItem: (k: string, v: string) => { ls.set(k, v); },
      removeItem: (k: string) => { ls.delete(k); },
    });
    try {
      const tbl: SourceTable = {
        table_id: "MANUAL_LINK_SKT:D320000", rcept_no: "20260318000070", company: "SKT", title: "손익계산서", note_no: null,
        rcept_date: "2026-03-18", basis: "연결", period: "2025", unit: "억원", caption: [], header_rows: 1, label_cols: 1,
        cols: ["2025"],
        rows: [
          { r: 0, label: "영업수익", path: "", grp: "", depth: 0, notes: [], values: [170000], acodes: [null], conceptId: "ifrs-full_Revenue", stdConceptId: "ifrs-full_Revenue" },
        ],
        raw: [],
      };
      cacheTable(tbl);
      loadDart({
        values: [
          { metric: "rev", company: "SKT", basis: "consolidated", period: "2025", value: 17000000000000, unit: "원", conceptId: "ifrs-full_Revenue", tableId: tbl.table_id },
        ],
        missing: [],
      });
      const cv = useCanvas();
      cv.login("1001");
      await cv.newCanvas({ name: "테스트" });
      const userCardId = cv.addTableCard(tbl.table_id, [0], [0], 0, { x: 0, y: 0 });
      const dashId = cv.addDash("pl_rev", { x: 600, y: 0 });
      cv.addLink(userCardId, dashId);
      expect(cv.isPureDashEvidenceTable(userCardId)).toBe(false);
      cv.collapseDashEvidence(dashId);
      expect(cv.links).toHaveLength(0);
      expect(cv.cards.some((c) => c.id === userCardId)).toBe(true);
    } finally {
      vi.unstubAllGlobals();
      loadDart(FIN as unknown as DashboardData);
    }
  });

  it("서버 대시보드 값이 비어 있으면 인사이트 패널 제목이 확인 가능한 중립 제목으로 바뀐다", () => {
    try {
      loadDart({ values: [], missing: [] });
      expect(panelOf("ins_op")?.title).toBe("2025년 3사 영업이익");
      expect(panelOf("ins_capex")?.title).toBe("2023–2025년 3사 CapEx");
    } finally {
      loadDart(FIN as unknown as DashboardData);
    }
    expect(panelOf("ins_op")?.title).toContain("SKT");
  });

  it("표 캐시가 반응형이라 cacheTable 호출 시 computed가 자동으로 갱신된다", () => {
    const title = computed(() => {
      try { return api.tableInfo("REACTIVE_SKT:D1").title; } catch { return "없음"; }
    });
    expect(title.value).toBe("없음");
    cacheTable({
      table_id: "REACTIVE_SKT:D1", rcept_no: "20260318000099", company: "SKT", title: "반응형 공시표", note_no: null,
      rcept_date: "2026-03-18", basis: "연결", period: "2025", unit: "억원", caption: [], header_rows: 1, label_cols: 1,
      cols: ["2025"], rows: [], raw: [],
    });
    expect(title.value).toBe("반응형 공시표");
  });
});
