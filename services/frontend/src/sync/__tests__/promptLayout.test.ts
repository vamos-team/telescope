import { describe, expect, it, vi } from "vitest";
import type { SourceTable } from "../../api";
import { LAYOUT_COL_GAP, LAYOUT_GAP, type LayoutRect } from "../../components/canvasLayout";
import { LOCAL_DEMO_AS_OF_DATE, quarterToAsOfDate, runLocalPromptLayout } from "../../local/promptMock";
import {
  applyPromptLayout,
  estimatePromptCardSize,
  estimatePromptMemoSize,
  normalizePromptLayout,
  requestPromptLayout,
  type PromptCanvasTarget,
} from "../promptLayout";

function fakeTable(tableId: string, rowCount = 2): SourceTable {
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
    rows: Array.from({ length: rowCount }, (_, i) => ({
      r: i,
      label: `계정 ${i}`,
      path: `계정 ${i}`,
      grp: "",
      depth: 0,
      notes: [],
      values: [4000 - i * 10, 4200 - i * 10],
      acodes: [null, null],
    })),
    raw: [],
  };
}

describe("promptLayout", () => {
  it("maps canvas quarter strings to quarter-end YYYY-MM-DD dates", () => {
    expect(quarterToAsOfDate("2026년 1분기")).toBe("2026-03-31");
    expect(quarterToAsOfDate("2025년 4분기")).toBe("2025-12-31");
    expect(quarterToAsOfDate("unknown")).toBe("2026-03-31");
  });

  it("blocks mock execution on shared server canvases when VITE_PROMPT_SYNC is not server", async () => {
    await expect(
      requestPromptLayout("5", "SKT 영업이익", { syncMode: "server", mode: "local" }),
    ).rejects.toThrow("서버 연동(#527)");
  });

  it("returns empty result with warning for quarters earlier than 1Q26 local fixture (no future tables/compare)", async () => {
    const q1 = await runLocalPromptLayout("SKT 영업이익 감소", { delayMs: 0, pageQuarter: "2026년 1분기" });
    expect(q1.asOfDate).toBe(LOCAL_DEMO_AS_OF_DATE);
    expect(q1.cards.some((c) => c.kind === "doc" && c.documentId === "ir-skt-1q26")).toBe(true);

    const earlier = await runLocalPromptLayout("SKT 영업이익 감소", { delayMs: 0, pageQuarter: "2025년 4분기" });
    expect(earlier.asOfDate).toBe("2025-12-31");
    expect(earlier.cards).toEqual([]);
    expect(earlier.links).toEqual([]);
    expect(earlier.warnings[0]).toContain("2025-12-31");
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
    expect(plan.planId).toBe(12);
    expect(plan.asOfDate).toBe("2026-03-31");
    expect(plan.droppedCount).toBe(1);
    expect(plan.cards).toHaveLength(5);
    expect(plan.cards[3]).toMatchObject({ key: "p4", kind: "doc", documentId: "41" });
    expect(plan.links).toEqual([{ source: "p4", target: "p3", memo: "영업이익 감소 원인(해킹 대응 비용)" }]);
  });

  it("places cards -> compare -> links without saving link memos and returns linkReasons for display", async () => {
    let seq = 0;
    const calls: string[] = [];
    const positions = new Map<string, { x: number; y: number }>();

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
    };

    const plan = await runLocalPromptLayout("SKT 영업이익 감소", { delayMs: 0, pageQuarter: "2026년 1분기" });
    const t15 = fakeTable("SKT_2026Q1:1:1", 15);
    const res = await applyPromptLayout(cv, plan, {
      existingRects: [{ x: 40, y: 40, width: 420, height: 300 }],
      fetchTable: async (tid) => fakeTable(tid, 15),
      hasDoc: () => true,
    });

    expect(res.cardIds).toHaveLength(5);
    expect(res.linkIds).toHaveLength(2);
    expect(res.linkReasons).toHaveLength(2);
    expect(res.linkReasons[0].reason).toContain("영업이익 변동 원인");
    expect(res.skipped).toBe(0);
    // table/doc/dash -> compare -> link order
    const compareIdx = calls.findIndex((c) => c.startsWith("compare:"));
    const firstLinkIdx = calls.findIndex((c) => c.startsWith("link:"));
    expect(compareIdx).toBeGreaterThan(0);
    expect(firstLinkIdx).toBeGreaterThan(compareIdx);
    expect(calls[compareIdx]).toBe("compare:uuid-1,uuid-2");

    // Two 15-row tables in the same column do not overlap vertically; compare card height >= 540
    const p1Pos = positions.get("uuid-1")!;
    const p2Pos = positions.get("uuid-2")!;
    const estH = estimatePromptCardSize(plan.cards[0], t15).height;
    expect(estH).toBeGreaterThanOrEqual(530);
    const compareCard = plan.cards.find((c) => c.kind === "compare")!;
    expect(estimatePromptCardSize(compareCard).height).toBeGreaterThanOrEqual(540);
    expect(Math.abs(p2Pos.y - p1Pos.y)).toBeGreaterThanOrEqual(estH + LAYOUT_GAP);
    for (const p of positions.values()) {
      expect(p.x).toBeGreaterThanOrEqual(40 + 420 + LAYOUT_COL_GAP);
    }
  });

  it("puts the plan run id (planId) on every card it places, and omits it without one (#569)", async () => {
    const runIds: (number | undefined)[] = [];
    let seq = 0;
    const cv: PromptCanvasTarget = {
      canEdit: true,
      loadServerDocs: vi.fn(async () => {}),
      addTableCard: vi.fn((_t, _r, _c, _v, _p, run) => { runIds.push(run); return `u${++seq}`; }),
      addDocCard: vi.fn((_d, _p, run) => { runIds.push(run); return `u${++seq}`; }),
      addDash: vi.fn((_d, _p, run) => { runIds.push(run); return `u${++seq}`; }),
      createCompare: vi.fn((_s, _o, _p, run) => { runIds.push(run); return `u${++seq}`; }),
      addLink: vi.fn(() => `l${++seq}`),
    };
    const plan = await runLocalPromptLayout("SKT 영업이익 감소", { delayMs: 0, pageQuarter: "2026년 1분기" });
    const opts = { existingRects: [], fetchTable: async (tid: string) => fakeTable(tid, 15), hasDoc: () => true };

    await applyPromptLayout(cv, { ...plan, planId: 7 }, opts);
    expect(runIds.length).toBeGreaterThan(0);
    expect(runIds.every((r) => r === 7)).toBe(true);

    runIds.length = 0;
    await applyPromptLayout(cv, plan, opts);
    expect(runIds.every((r) => r === undefined)).toBe(true);
  });

  it("skips table cards whose requested rows or cols do not exist in the source table along with dependent compare/links", async () => {
    let seq = 0;
    const cv: PromptCanvasTarget = {
      canEdit: true,
      loadServerDocs: vi.fn(async () => {}),
      addTableCard: vi.fn(() => `uuid-${++seq}`),
      addDocCard: vi.fn(() => `uuid-${++seq}`),
      addDash: vi.fn(() => `uuid-${++seq}`),
      createCompare: vi.fn(() => `uuid-${++seq}`),
      addLink: vi.fn(() => `link-${++seq}`),
    };

    const res = await applyPromptLayout(
      cv,
      {
        cards: [
          { key: "p1", kind: "table", tableId: "T1", rows: [0], cols: [2] }, // out-of-range col on 2-col table
          { key: "p2", kind: "table", tableId: "T2", rows: [999], cols: [0] }, // out-of-range row on 2-row table
          { key: "p3", kind: "compare", sources: ["p1", "p2"] },
          { key: "p4", kind: "dash", panel: "opi" },
        ],
        links: [{ source: "p1", target: "p4", memo: "제외되어야 할 연결" }],
        warnings: [],
      },
      {
        existingRects: [],
        fetchTable: async (tid) => fakeTable(tid, 2),
      },
    );

    expect(cv.addTableCard).not.toHaveBeenCalled();
    expect(cv.createCompare).not.toHaveBeenCalled();
    expect(cv.addLink).not.toHaveBeenCalled();
    expect(res.cardIds).toHaveLength(1); // only p4(dash) survives
    expect(res.skipped).toBe(3); // p1, p2, p3
  });

  it("skips doc cards whose metadata failed to load and drops their links", async () => {
    let seq = 0;
    const cv: PromptCanvasTarget = {
      canEdit: true,
      loadServerDocs: vi.fn(async () => {}),
      addTableCard: vi.fn(() => `uuid-${++seq}`),
      addDocCard: vi.fn(() => `uuid-${++seq}`),
      addDash: vi.fn(() => `uuid-${++seq}`),
      createCompare: vi.fn(() => `uuid-${++seq}`),
      addLink: vi.fn(() => `link-${++seq}`),
    };
    const plan = await runLocalPromptLayout("SKT 영업이익 감소", { delayMs: 0, pageQuarter: "2026년 1분기" });
    const res = await applyPromptLayout(cv, plan, {
      existingRects: [],
      fetchTable: async (tid) => fakeTable(tid),
      hasDoc: () => false,
    });

    expect(cv.addDocCard).not.toHaveBeenCalled();
    expect(res.cardIds).toHaveLength(4);
    expect(res.linkIds).toHaveLength(0);
    expect(res.skipped).toBe(1);
  });

  it("reads latest existingRects after async metadata fetch so concurrent remote cards are not overlapped", async () => {
    const liveRects: LayoutRect[] = [{ x: 40, y: 40, width: 420, height: 300 }];
    const positions: { x: number; y: number }[] = [];
    const cv: PromptCanvasTarget = {
      canEdit: true,
      loadServerDocs: vi.fn(async () => {
        liveRects.push({ x: 900, y: 40, width: 500, height: 300 });
      }),
      addTableCard: vi.fn((_t, _r, _c, _v, pos) => { if (pos) positions.push(pos); return "u1"; }),
      addDocCard: vi.fn((_d, pos) => { if (pos) positions.push(pos); return "u2"; }),
      addDash: vi.fn((_p, pos) => { if (pos) positions.push(pos); return "u3"; }),
      createCompare: vi.fn(() => null),
      addLink: vi.fn(() => "l1"),
    };
    const plan = await runLocalPromptLayout("SKT 영업이익 감소", { delayMs: 0, pageQuarter: "2026년 1분기" });
    await applyPromptLayout(cv, plan, {
      existingRects: () => [...liveRects],
      fetchTable: async (tid) => fakeTable(tid),
      hasDoc: () => true,
    });
    for (const p of positions) {
      expect(p.x).toBeGreaterThanOrEqual(900 + 500 + LAYOUT_COL_GAP);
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
    };
    const plan = await runLocalPromptLayout("SKT 영업이익 감소", { delayMs: 0, pageQuarter: "2026년 1분기" });
    const res = await applyPromptLayout(cv, plan, {
      existingRects: [],
      selectedKeys: new Set(["p1", "p3", "p4", "p5"]),
      fetchTable: async (tid) => fakeTable(tid),
      hasDoc: () => true,
    });
    expect(cv.createCompare).not.toHaveBeenCalled();
    expect(res.cardIds).toHaveLength(3);
    expect(res.linkIds).toHaveLength(1);
  });

  it("distinguishes empty results (with warnings[0]) and failures in local mock", async () => {
    const empty = await runLocalPromptLayout("빈결과 테스트", { delayMs: 0, pageQuarter: "2026년 1분기" });
    expect(empty.cards).toEqual([]);
    expect(empty.warnings[0]).toContain(LOCAL_DEMO_AS_OF_DATE);
    await expect(runLocalPromptLayout("실패 테스트", { delayMs: 0 })).rejects.toThrow();
  });

  // #612: 배치안의 뉴스 카드(#611)는 문서 카드(news:{articleId})로 올린다
  it("normalizes news cards to doc cards and places them through the doc path", async () => {
    const plan = normalizePromptLayout({
      id: 13, canvasId: 5, jobId: 302, status: "SUCCEEDED", errorMessage: null, asOfDate: "2026-03-31",
      prompt: "SKT 해킹 뉴스", requestedBy: 7, canvasLastSeq: 12, createdAt: "2026-12-08T10:00:00", warnings: [],
      plan: {
        cards: [
          { key: "p1", kind: "news", articleId: "2226f8ed482eee86", reason: "해킹 대응 비용 기사" },
          { key: "p2", kind: "news", articleId: "news:aa11" },
          { key: "p3", kind: "news", articleId: " " },
          { key: "p4", kind: "dash", panel: "opm" },
        ],
        links: [{ source: "p1", target: "p4", memo: "비용 배경" }, { source: "p3", target: "p4" }],
      },
    });
    expect(plan.cards).toEqual([
      { key: "p1", kind: "doc", documentId: "news:2226f8ed482eee86", reason: "해킹 대응 비용 기사" },
      { key: "p2", kind: "doc", documentId: "news:aa11" },
      { key: "p4", kind: "dash", panel: "opm" },
    ]);
    expect(plan.links).toEqual([{ source: "p1", target: "p4", memo: "비용 배경" }]);

    let seq = 0;
    const cv: PromptCanvasTarget = {
      canEdit: true,
      loadServerDocs: vi.fn(async () => {}),
      addTableCard: vi.fn(() => `uuid-${++seq}`),
      addDocCard: vi.fn(() => `uuid-${++seq}`),
      addDash: vi.fn(() => `uuid-${++seq}`),
      createCompare: vi.fn(() => `uuid-${++seq}`),
      addLink: vi.fn(() => `link-${++seq}`),
    };
    // 두 번째 기사는 조회 실패(판에 없음) → 제외
    const res = await applyPromptLayout(cv, plan, { existingRects: [], hasDoc: (id) => id === "news:2226f8ed482eee86" });
    expect(cv.loadServerDocs).toHaveBeenCalledWith(["news:2226f8ed482eee86", "news:aa11"], false);
    expect(cv.addDocCard).toHaveBeenCalledTimes(1);
    expect(vi.mocked(cv.addDocCard).mock.calls[0][0]).toBe("news:2226f8ed482eee86");
    expect(res.skipped).toBe(1);
    expect(res.linkIds).toHaveLength(1);
  });

  // ---- 프롬프트 메모 카드(#677): 사용자 문장을 메모 카드로 올리고 올린 카드마다 선을 긋는다 ----
  function memoCanvas() {
    let seq = 0;
    const calls: string[] = [];
    const positions = new Map<string, { x: number; y: number }>();
    const add = (label: string) => (pos?: { x: number; y: number }) => {
      const id = `uuid-${++seq}`;
      calls.push(`${label}:${id}`);
      if (pos) positions.set(id, pos);
      return id;
    };
    const cv: PromptCanvasTarget = {
      canEdit: true,
      loadServerDocs: vi.fn(async () => {}),
      addTableCard: vi.fn((_t, _r, _c, _v, pos) => add("table")(pos)),
      addDocCard: vi.fn((_d, pos) => add("doc")(pos)),
      addDash: vi.fn((_p, pos) => add("dash")(pos)),
      createCompare: vi.fn((_s, _o, pos) => add("compare")(pos)),
      addMemo: vi.fn((_text, pos) => add("memo")(pos)),
      addLink: vi.fn((source, target) => {
        calls.push(`link:${source}->${target}`);
        return `link-${++seq}`;
      }),
    };
    return { cv, calls, positions };
  }

  const NEWS_PLAN = {
    prompt: "SKT 해킹 사태로 영업이익이 감소한 원인과 관련 뉴스를 찾아줘",
    asOfDate: "2026-12-09",
    cards: [
      { key: "p1", kind: "doc" as const, documentId: "41" },
      { key: "p2", kind: "doc" as const, documentId: "news:2226f8ed482eee86" },
      { key: "p3", kind: "table" as const, tableId: "T1" },
      { key: "p4", kind: "table" as const, tableId: "T2" },
      { key: "p5", kind: "compare" as const, sources: ["p3", "p4"] },
      { key: "p6", kind: "dash" as const, panel: "plq_op" },
    ],
    links: [{ source: "p1", target: "p3" }],
    warnings: [],
  };

  it("normalizes the request prompt into the plan so a retry can place the same memo", () => {
    const plan = normalizePromptLayout({
      id: 14, canvasId: 5, jobId: 303, status: "SUCCEEDED", errorMessage: null, asOfDate: "2026-03-31",
      prompt: "  SKT 영업이익 감소 원인  ", requestedBy: 7, canvasLastSeq: 12, createdAt: "2026-12-09T10:00:00",
      warnings: [], plan: { cards: [{ key: "p1", kind: "dash", panel: "opm" }], links: [] },
    });
    expect(plan.prompt).toBe("SKT 영업이익 감소 원인");
  });

  it("keeps the request prompt on local mock plans", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("window", globalThis); // 목업 대기는 window.setTimeout을 쓴다(테스트 환경은 node)
    try {
      const pending = requestPromptLayout("local-1", " SKT 영업이익 감소 ", { syncMode: "local", mode: "local", pageQuarter: "2026년 1분기" });
      await vi.runAllTimersAsync();
      expect((await pending).prompt).toBe("SKT 영업이익 감소");
    } finally {
      vi.unstubAllGlobals();
      vi.useRealTimers();
    }
  });

  it("adds one prompt memo card and links it only to start cards (no line comes into them)", async () => {
    const { cv, calls } = memoCanvas();
    const res = await applyPromptLayout(cv, NEWS_PLAN, {
      existingRects: [], fetchTable: async (tid) => fakeTable(tid, 3), hasDoc: () => true,
    });

    expect(cv.addMemo).toHaveBeenCalledTimes(1);
    const [text, , author, focus] = vi.mocked(cv.addMemo!).mock.calls[0];
    expect(text).toBe(NEWS_PLAN.prompt);
    expect(author).toBeUndefined(); // 작성자는 요청한 사용자(스토어 기본값)
    expect(focus).toBe(false); // 쓰는 중으로 열지 않는다
    expect(res.memoId).toBeDefined();

    // AI 연결 1개는 그대로. 메모 선은 시작 카드 4장(문서 p1, 뉴스 p2, 표 p4, 시각화 p6)에만.
    // 표 p3(문서에서 옴)와 비교 카드(원본 표에서 옴)는 시작 카드를 거쳐 이어진다
    expect(res.linkIds).toHaveLength(1);
    expect(res.memoLinkIds).toHaveLength(4);
    const idOf = (label: string, n: number) => calls.filter((c) => c.startsWith(`${label}:`))[n].split(":")[1];
    const memoTargets = calls.filter((c) => c.startsWith(`link:${res.memoId}->`)).map((c) => c.split("->")[1]);
    expect(memoTargets).toEqual([idOf("doc", 0), idOf("doc", 1), idOf("table", 1), idOf("dash", 0)]);
    // 카드 수 안내에는 메모 카드를 넣지 않는다
    expect(res.cardIds).toHaveLength(6);
    expect(res.cardIds).not.toContain(res.memoId);
  });

  it("lays the prompt memo out as the leftmost card, left of every placed card", async () => {
    const { cv, positions } = memoCanvas();
    const res = await applyPromptLayout(cv, NEWS_PLAN, {
      existingRects: [{ x: 40, y: 40, width: 420, height: 300 }], fetchTable: async (tid) => fakeTable(tid, 3), hasDoc: () => true,
    });
    const memoPos = positions.get(res.memoId!)!;
    const left = 40 + 420 + LAYOUT_COL_GAP;  // 기존 카드 오른쪽 빈 영역
    expect(memoPos.x).toBeGreaterThanOrEqual(left);
    const memoRight = memoPos.x + estimatePromptMemoSize(NEWS_PLAN.prompt).width;
    for (const id of res.cardIds) expect(positions.get(id)!.x).toBeGreaterThanOrEqual(memoRight + LAYOUT_COL_GAP);
  });

  // ---- 문서 카드 추정 크기(#712): 첫 배치가 실제 크기와 가깝게 ----
  it("estimates report doc cards (dart, ir, prelim) at their real size and news smaller", () => {
    const doc = { key: "p1", kind: "doc" as const, documentId: "41" };
    for (const kind of ["dart", "ir", "prelim"] as const) {
      expect(estimatePromptCardSize(doc, null, kind)).toEqual({ width: 620, height: 640 });
    }
    expect(estimatePromptCardSize(doc, null, "news")).toEqual({ width: 360, height: 360 });
    // 메타를 못 읽어도 뉴스 문서 ID면 뉴스 크기
    expect(estimatePromptCardSize({ ...doc, documentId: "news:abc" })).toEqual({ width: 360, height: 360 });
    expect(estimatePromptCardSize(doc, null, "internal")).toEqual({ width: 360, height: 340 });
    expect(estimatePromptCardSize(doc)).toEqual({ width: 360, height: 340 });
  });

  it("stacks report doc cards by their real height so the first placement does not overlap", async () => {
    const { cv, calls, positions } = memoCanvas();
    const plan = {
      prompt: "SKT 해킹 사태 관련 공시와 뉴스",  // 메모가 세 문서를 이어 한 열에 쌓인다
      cards: [
        { key: "p1", kind: "doc" as const, documentId: "41" },
        { key: "p2", kind: "doc" as const, documentId: "42" },
        { key: "p3", kind: "doc" as const, documentId: "news:abc" },
      ],
      links: [],
      warnings: [],
    };
    const kinds: Record<string, "dart" | "ir" | "news"> = { "41": "dart", "42": "ir", "news:abc": "news" };
    await applyPromptLayout(cv, plan, { existingRects: [], hasDoc: () => true, docKind: (id) => kinds[id] });
    const ys = calls.filter((c) => c.startsWith("doc:")).map((c) => positions.get(c.split(":")[1])!.y);
    expect(ys).toHaveLength(3);
    // 같은 열에 쌓이는 보고서형 문서는 실제 높이(640) 이상 떨어진다
    expect(ys[1] - ys[0]).toBeGreaterThanOrEqual(640 + LAYOUT_GAP);
    expect(ys[2] - ys[1]).toBeGreaterThanOrEqual(640 + LAYOUT_GAP);
  });

  it("does not add a prompt memo when no card could be placed or no prompt is given", async () => {
    const none = memoCanvas();
    const empty = await applyPromptLayout(none.cv, { ...NEWS_PLAN, cards: [NEWS_PLAN.cards[2]], links: [] }, {
      existingRects: [], fetchTable: async () => { throw new Error("없음"); }, hasDoc: () => true,
    });
    expect(empty.cardIds).toEqual([]);
    expect(none.cv.addMemo).not.toHaveBeenCalled();

    const noPrompt = memoCanvas();
    const res = await applyPromptLayout(noPrompt.cv, { ...NEWS_PLAN, prompt: "  " }, {
      existingRects: [], fetchTable: async (tid) => fakeTable(tid, 3), hasDoc: () => true,
    });
    expect(noPrompt.cv.addMemo).not.toHaveBeenCalled();
    expect(res.memoId).toBeUndefined();
    expect(res.memoLinkIds).toEqual([]);
  });
});
