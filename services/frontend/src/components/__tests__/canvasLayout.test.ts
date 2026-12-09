import { describe, expect, it } from "vitest";
import { computeAutoLayout, DEFAULT_ORIGIN, defaultCardSize, findOpenOrigin, LAYOUT_COL_GAP, LAYOUT_GAP, startCards } from "../canvasLayout";

describe("canvasLayout", () => {
  it("returns default origin on an empty canvas and right-side open origin when cards exist", () => {
    expect(findOpenOrigin([])).toEqual(DEFAULT_ORIGIN);
    const origin = findOpenOrigin([
      { x: 40, y: 120, width: 420, height: 300 },
      { x: 600, y: 40, width: 460, height: 300 },
    ]);
    expect(origin).toEqual({ x: 600 + 460 + LAYOUT_COL_GAP, y: 40 });
  });

  it("lays out connected evidence -> derived cards left-to-right without overlap", () => {
    const nodes = [
      { id: "t1", kind: "table" },
      { id: "t2", kind: "table" },
      { id: "cmp", kind: "compare" },
      { id: "doc", kind: "doc" },
      { id: "iso", kind: "dash" },
    ];
    const edges = [
      { source: "t1", target: "cmp" },
      { source: "t2", target: "cmp" },
      { source: "doc", target: "t1" },
    ];
    const pos = computeAutoLayout(nodes, edges);
    const doc = pos.get("doc")!;
    const t1 = pos.get("t1")!;
    const t2 = pos.get("t2")!;
    const cmp = pos.get("cmp")!;
    const iso = pos.get("iso")!;

    // doc -> t1 -> cmp left-to-right column order
    expect(doc.x).toBeLessThan(t1.x);
    expect(t1.x).toBeLessThan(cmp.x);
    // t2 has no incoming and only targets cmp, so it aligns with t1's column
    expect(t2.x).toBe(t1.x);
    // t1 and t2 do not overlap vertically
    expect(t2.y).toBeGreaterThanOrEqual(t1.y + defaultCardSize("table").height + LAYOUT_GAP);
    // isolated card placed to the right of the connected component
    expect(iso.x).toBeGreaterThan(cmp.x + defaultCardSize("compare").width);
  });

  it("respects custom origin so newly placed prompt cards never overlap existing cards", () => {
    const existing = [{ x: 40, y: 40, width: 640, height: 360 }];
    const origin = findOpenOrigin(existing);
    const pos = computeAutoLayout(
      [{ id: "a", kind: "doc" }, { id: "b", kind: "table" }],
      [{ source: "a", target: "b" }],
      (_id, kind) => defaultCardSize(kind),
      origin,
    );
    for (const p of pos.values()) {
      expect(p.x).toBeGreaterThanOrEqual(existing[0].x + existing[0].width + LAYOUT_COL_GAP);
    }
  });

  // ---- 프롬프트 메모가 선을 긋는 시작 카드(#677) ----
  const START_NODES = [
    { id: "d1", kind: "doc" }, { id: "d2", kind: "doc" }, { id: "t1", kind: "table" }, { id: "t2", kind: "table" },
    { id: "c1", kind: "compare" }, { id: "n1", kind: "doc" },
  ];
  const START_EDGES = [
    { source: "d1", target: "t1" }, { source: "d2", target: "t2" }, { source: "t1", target: "c1" }, { source: "t2", target: "c1" },
  ];

  it("finds start cards: cards no line comes into", () => {
    expect(startCards(START_NODES, START_EDGES)).toEqual(["d1", "d2", "n1"]);
    expect(startCards(START_NODES, [...START_EDGES, { source: "x", target: "n1" }, { source: "d1", target: "d1" }])).toEqual(["d1", "d2", "n1"]);
  });
});
