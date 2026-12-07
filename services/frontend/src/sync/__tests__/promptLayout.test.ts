import { describe, expect, it, vi } from "vitest";
import type { SourceTable } from "../../api";
import { quarterToAsOfDate, runLocalPromptLayout } from "../../local/promptMock";
import { applyPromptLayout, normalizePromptLayout, type PromptCanvasTarget } from "../promptLayout";

function fakeTable(tableId: string): SourceTable {
  return {
    table_id: tableId,
    rcept_no: "20260318000001",
    company: "SKT",
    title: "손익계산서",
    note_no: null,
    basis: "연결",
    period: "2026Q1",
    unit: "백만원",
    caption: [],
    header_rows: 1,
    label_cols: 1,
    cols: ["2026Q1", "2025Q1"],
    rows: [
      { r: 0, label: "매출액", path: "매출액", grp: "", depth: 0, notes: [], values: [4000, 4200], acodes: [null, null] },
      { r: 1, label: "영업이익", path: "영업이익", grp: "", depth: 0, notes: [], values: [338, 537], acodes: [null, null] },
    ],
    raw: [],
  };
}

describe("promptLayout", () => {
  it("maps canvas quarter strings to quarter-end YYYY-MM-DD dates", () => {
    expect(quarterToAsOfDate("2026년 1분기")).toBe("2026-03-31");
    expect(quarterToAsOfDate("2025년 4분기")).toBe("2025-12-31");
    expect(quarterToAsOfDate("unknown")).toBe("2026-03-31");
  });

  it("normalizes GET /api/v1/card-plans/{id} responses (key, documentId, memo, plan) and filters invalid links", () => {
    const plan = normalizePromptLayout({
      id: 12,
      canvasId: 5,
      jobId: 301,
      status: "SUCCEEDED",
      errorMessage: null,
      asOfDate: "2026-03-31",
      prompt: "SKT 해킹 사태로 …",
      requestedBy: 7,
      canvasLastSeq: 12,
      createdAt: "2026-12-07T17:00:00",
      droppedCount: 1,
      warnings: [],
      plan: {
        cards: [
          { key: "p1", kind: "table", tableId: "20260515000123:D310000", rows: [3, 5], cols: [0, 1], reason: "손익계산서" },
          { key: "p2", kind: "table", tableId: "20250514000456:D310000", rows: [3, 5], cols: [0, 1] },
          { key: "p3", kind: "compare", sources: ["p1", "p2"], reason: "전년 동기 비교" },
          { key: "p4", kind: "doc", documentId: "41", reason: "IR 설명" },
          { key: "p5", kind: "dash", panel: "opm" },
        ],
        links: [
          { source: "p4", target: "p3", memo: "영업이익 감소 원인(해킹 대응 비용)" },
          { source: "p4", target: "missing", memo: "무시되어야 함" },
          { source: "p1", target: "p1", memo: "자기 연결 무시" },
        ],
      },
    });
    expect(plan.asOfDate).toBe("2026-03-31");
    expect(plan.droppedCount).toBe(1);
    expect(plan.cards).toHaveLength(5);
    expect(plan.cards[3]).toMatchObject({ key: "p4", kind: "doc", documentId: "41" });
    expect(plan.links).toEqual([{ source: "p4", target: "p3", memo: "영업이익 감소 원인(해킹 대응 비용)" }]);
  });

  it("places cards -> compare -> links in order with new UUIDs and sets link memos", async () => {
    let seq = 0;
    const calls: string[] = [];
    const positions = new Map<string, { x: number; y: number }>();
    const linkMemos = new Map<string, string>();

    const cv: PromptCanvasTarget = {
      canEdit: true,
      loadServerDocs: vi.fn(async () => {}),
      addTableCard: vi.fn((tableId, _rows, _cols, _vcol, pos) => {
        const id = `uuid-${++seq}`;
        calls.push(`table:${tableId}`);
        if (pos) positions.set(id, pos);
        return id;
      }),
      addDocCard: vi.fn((docId, pos) => {
        const id = `uuid-${++seq}`;
        calls.push(`doc:${docId}`);
        if (pos) positions.set(id, pos);
        return id;
      }),
      addDash: vi.fn((panel, pos) => {
        const id = `uuid-${++seq}`;
        calls.push(`dash:${panel}`);
        if (pos) positions.set(id, pos);
        return id;
      }),
      createCompare: vi.fn((sources, _openChart, pos) => {
        const id = `uuid-${++seq}`;
        calls.push(`compare:${(sources ?? []).join(",")}`);
        if (pos) positions.set(id, pos);
        return id;
      }),
      addLink: vi.fn((source, target) => {
        const id = `link-${++seq}`;
        calls.push(`link:${source}->${target}`);
        return id;
      }),
      setLinkMemo: vi.fn((id, text) => {
        linkMemos.set(id, text);
      }),
    };

    const plan = await runLocalPromptLayout("SKT 영업이익 감소", { delayMs: 0, pageQuarter: "2026년 1분기" });
    const res = await applyPromptLayout(cv, plan, {
      existingRects: [{ x: 40, y: 40, width: 420, height: 300 }],
      fetchTable: async (tid) => fakeTable(tid),
    });

    expect(res.cardIds).toHaveLength(5);
    expect(res.linkIds).toHaveLength(2);
    expect(res.skipped).toBe(0);
    // table/doc/dash -> compare -> link order
    const compareIdx = calls.findIndex((c) => c.startsWith("compare:"));
    const firstLinkIdx = calls.findIndex((c) => c.startsWith("link:"));
    expect(compareIdx).toBeGreaterThan(0);
    expect(firstLinkIdx).toBeGreaterThan(compareIdx);
    expect(calls[compareIdx]).toBe("compare:uuid-1,uuid-2");
    expect(linkMemos.size).toBe(2);
    for (const p of positions.values()) {
      expect(p.x).toBeGreaterThanOrEqual(620);
    }
  });

  it("drops orphan links and compare cards with fewer than 2 remaining sources when partially selecting", async () => {
    let seq = 0;
    const cv: PromptCanvasTarget = {
      canEdit: true,
      loadServerDocs: vi.fn(async () => {}),
      addTableCard: vi.fn(() => `uuid-${++seq}`),
      addDocCard: vi.fn(() => `uuid-${++seq}`),
      addDash: vi.fn(() => `uuid-${++seq}`),
      createCompare: vi.fn(() => `uuid-${++seq}`),
      addLink: vi.fn(() => `link-${++seq}`),
      setLinkMemo: vi.fn(),
    };
    const plan = await runLocalPromptLayout("SKT 영업이익 감소", { delayMs: 0 });
    // Exclude p2 so p3(compare of p1,p2) has <2 sources and link p4->p3 is dropped
    const res = await applyPromptLayout(cv, plan, {
      existingRects: [],
      selectedKeys: new Set(["p1", "p3", "p4", "p5"]),
      fetchTable: async (tid) => fakeTable(tid),
    });
    expect(cv.createCompare).not.toHaveBeenCalled();
    expect(res.cardIds).toHaveLength(3); // p1, p4, p5
    expect(res.linkIds).toHaveLength(1); // only p4->p5 survives
  });

  it("distinguishes empty results (with warnings[0]) and failures in local mock", async () => {
    const empty = await runLocalPromptLayout("빈결과 테스트", { delayMs: 0, pageQuarter: "2026년 1분기" });
    expect(empty.cards).toEqual([]);
    expect(empty.warnings[0]).toContain("2026-03-31");
    await expect(runLocalPromptLayout("실패 테스트", { delayMs: 0 })).rejects.toThrow();
  });
});
