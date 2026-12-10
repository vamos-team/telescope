import { describe, expect, it } from "vitest";
import { bezierLabelPoint, handleAnchor, pointsToRoundedSvgPath, routeStepEdge, type Rect } from "../edgeRouting";

function segmentIntersectsRect(a: [number, number], b: [number, number], r: Rect): boolean {
  const [x1, y1] = a, [x2, y2] = b;
  const dx = x2 - x1, dy = y2 - y1;
  const minX = r.x + 0.5, maxX = r.x + r.w - 0.5;
  const minY = r.y + 0.5, maxY = r.y + r.h - 0.5;
  let t0 = 0, t1 = 1;
  for (const [p, q] of [[-dx, x1 - minX], [dx, maxX - x1], [-dy, y1 - minY], [dy, maxY - y1]] as [number, number][]) {
    if (Math.abs(p) < 1e-9) {
      if (q < 0) return false;
    } else {
      const k = q / p;
      if (p < 0) { if (k > t1) return false; if (k > t0) t0 = k; }
      else { if (k < t0) return false; if (k < t1) t1 = k; }
    }
  }
  return t0 <= t1;
}

describe("edgeRouting (변 중앙 앵커 · 직각 장애물 우회 45도 라운드)", () => {
  it("노드 위치·크기에서 상·하·좌·우 각 변의 정중앙 좌표를 계산한다", () => {
    const box = { x: 100, y: 200, w: 400, h: 300 };
    expect(handleAnchor(box, "left")).toEqual([100, 350]);
    expect(handleAnchor(box, "right")).toEqual([500, 350]);
    expect(handleAnchor(box, "top")).toEqual([300, 200]);
    expect(handleAnchor(box, "bottom")).toEqual([300, 500]);
  });

  it("두 카드 사이에 장애물 카드가 있으면 통과하지 않고 45도 라운드로 우회한다", () => {
    const a: Rect = { id: "a", x: 0, y: 100, w: 200, h: 120 };
    const mid: Rect = { id: "mid", x: 300, y: 80, w: 200, h: 160 };
    const b: Rect = { id: "b", x: 600, y: 100, w: 200, h: 120 };
    const res = routeStepEdge({
      sx: 200, sy: 160, sourcePos: "right",
      tx: 600, ty: 160, targetPos: "left",
      obstacles: [a, mid, b], sourceId: "a", targetId: "b",
    });
    expect(res).not.toBeNull();
    expect(res!.points[0]).toEqual([200, 160]);
    expect(res!.points[res!.points.length - 1]).toEqual([600, 160]);
    for (let i = 0; i < res!.points.length - 1; i++) {
      expect(segmentIntersectsRect(res!.points[i], res!.points[i + 1], mid)).toBe(false);
    }
    expect(res!.path).toContain("Q ");
  });

  it("장애물이 없는 Z자 꺾임은 두 카드 중간에서 45도 대각선으로 부드럽게 전환한다", () => {
    const a: Rect = { id: "a", x: 0, y: 0, w: 200, h: 100 };
    const b: Rect = { id: "b", x: 400, y: 80, w: 200, h: 100 };
    const res = routeStepEdge({
      sx: 200, sy: 50, sourcePos: "right",
      tx: 400, ty: 130, targetPos: "left",
      obstacles: [a, b], sourceId: "a", targetId: "b",
    });
    expect(res).not.toBeNull();
    expect(res!.points).toEqual([[200, 50], [260, 50], [340, 130], [400, 130]]);
    expect(res!.path).toContain("Q ");
  });

  it("모서리를 둥근 SVG Q 곡선으로 변환한다", () => {
    const d = pointsToRoundedSvgPath([[0, 0], [100, 0], [100, 100]], 20);
    expect(d).toBe("M 0 0 L 80 0 Q 100 0 100 20 L 100 100");
  });

  it("출발 카드 바로 옆에 중간 카드가 있어 기본 stub이 막혀도 stub을 줄여 우회한다", () => {
    const a: Rect = { id: "a", x: 0, y: 0, w: 400, h: 300 };
    const mid: Rect = { id: "mid", x: 440, y: 100, w: 400, h: 300 };
    const b: Rect = { id: "b", x: 960, y: 100, w: 400, h: 300 };
    const res = routeStepEdge({
      sx: 400, sy: 150, sourcePos: "right",
      tx: 960, ty: 250, targetPos: "left",
      obstacles: [a, mid, b], sourceId: "a", targetId: "b",
      margin: 16, stub: 36,
    });
    expect(res).not.toBeNull();
    for (let i = 0; i < res!.points.length - 1; i++) {
      expect(segmentIntersectsRect(res!.points[i], res!.points[i + 1], mid)).toBe(false);
    }
  });

  it("곡선 메모 자리는 가운데가 사이 카드 안이면 카드 밖의 가장 가까운 점으로 옮긴다", () => {
    // A(0~400) → C(1200~) 가로선, 가운데(800,150)는 B(600~1000) 안
    const b: Rect = { id: "b", x: 600, y: 0, w: 400, h: 300 };
    expect(bezierLabelPoint(400, 150, "right", 1200, 150, "left", [])).toEqual([800, 150]);
    const [x, y] = bezierLabelPoint(400, 150, "right", 1200, 150, "left", [b]);
    expect(y).toBe(150);
    expect(x < b.x - 16 || x > b.x + b.w + 16).toBe(true);
    expect(x).toBeGreaterThan(400);
    // 모든 점이 카드 안이면 가운데
    const all: Rect = { id: "all", x: 0, y: 0, w: 2000, h: 300 };
    expect(bezierLabelPoint(400, 150, "right", 1200, 150, "left", [all])).toEqual([800, 150]);
  });
});
