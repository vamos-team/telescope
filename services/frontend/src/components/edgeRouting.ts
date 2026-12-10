// 캔버스 연결선 경로 유틸:
// - handleAnchor: 실시간 노드 위치·크기에서 각 변의 정중앙 좌표를 직접 계산해 출발·도착 점과 항상 100% 일치시킨다.
// - routeStepEdge: 직각(step) 모드에서 카드 장애물을 피해 돌아가는 경로를 A*(중간 지점 꺾임 우선)로 찾고,
//   장애물과 겹치지 않는 범위에서 45도 대각선 + 둥근 코너로 부드럽게 마감한다.

export type Side = "left" | "right" | "top" | "bottom";
export type EdgeRouteMode = "curve" | "step";

export interface NodeBox {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface Rect extends NodeBox {
  id: string;
}

export interface StepRouteInput {
  sx: number;
  sy: number;
  sourcePos: Side;
  tx: number;
  ty: number;
  targetPos: Side;
  obstacles: Rect[];
  sourceId?: string;
  targetId?: string;
  margin?: number;
  stub?: number;
  borderRadius?: number;
}

export interface RouteResult {
  path: string;
  labelX: number;
  labelY: number;
  points: [number, number][];
}

interface Box {
  left: number;
  right: number;
  top: number;
  bottom: number;
}

const EPS = 0.5;
const BEND_PENALTY = 48;

/** 노드의 실시간 위치·크기에서 지정한 변(left/right/top/bottom)의 정중앙 좌표를 계산한다. */
export function handleAnchor(box: NodeBox, side: Side): [number, number] {
  switch (side) {
    case "left": return [box.x, box.y + box.h / 2];
    case "right": return [box.x + box.w, box.y + box.h / 2];
    case "top": return [box.x + box.w / 2, box.y];
    case "bottom": return [box.x + box.w / 2, box.y + box.h];
  }
}

function stubPoint(x: number, y: number, side: Side, len: number): [number, number] {
  switch (side) {
    case "right": return [x + len, y];
    case "left": return [x - len, y];
    case "bottom": return [x, y + len];
    case "top": return [x, y - len];
  }
}

function axisOf(side: Side): 0 | 1 {
  return side === "left" || side === "right" ? 0 : 1;
}

function dedupeSorted(vals: number[], mustKeep: number[]): number[] {
  const sorted = [...vals, ...mustKeep].sort((a, b) => a - b);
  const out: number[] = [];
  for (const v of sorted) {
    if (!out.length) { out.push(v); continue; }
    const prev = out[out.length - 1];
    if (Math.abs(v - prev) > 1) {
      out.push(v);
    } else if (mustKeep.some((m) => Math.abs(m - v) < EPS) && !mustKeep.some((m) => Math.abs(m - prev) < EPS)) {
      out[out.length - 1] = v;
    }
  }
  return out;
}

function hBlocked(x1: number, x2: number, y: number, boxes: Box[]): boolean {
  const lo = Math.min(x1, x2), hi = Math.max(x1, x2);
  for (const b of boxes) {
    if (y > b.top + EPS && y < b.bottom - EPS && hi > b.left + EPS && lo < b.right - EPS) return true;
  }
  return false;
}

function vBlocked(x: number, y1: number, y2: number, boxes: Box[]): boolean {
  const lo = Math.min(y1, y2), hi = Math.max(y1, y2);
  for (const b of boxes) {
    if (x > b.left + EPS && x < b.right - EPS && hi > b.top + EPS && lo < b.bottom - EPS) return true;
  }
  return false;
}

/** Liang-Barsky 알고리즘으로 임의 선분(45도 대각선 포함)이 장애물 박스 내부와 교차하는지 판정한다. */
function segmentBlocked(x1: number, y1: number, x2: number, y2: number, boxes: Box[]): boolean {
  const dx = x2 - x1, dy = y2 - y1;
  for (const b of boxes) {
    const minX = b.left + EPS, maxX = b.right - EPS;
    const minY = b.top + EPS, maxY = b.bottom - EPS;
    if (minX >= maxX || minY >= maxY) continue;
    let t0 = 0, t1 = 1;
    let hit = true;
    for (const [p, q] of [[-dx, x1 - minX], [dx, maxX - x1], [-dy, y1 - minY], [dy, maxY - y1]] as [number, number][]) {
      if (Math.abs(p) < 1e-9) {
        if (q < 0) { hit = false; break; }
      } else {
        const r = q / p;
        if (p < 0) { if (r > t1) { hit = false; break; } if (r > t0) t0 = r; }
        else { if (r < t0) { hit = false; break; } if (r < t1) t1 = r; }
      }
    }
    if (hit && t0 <= t1) return true;
  }
  return false;
}

function simplifyOrthogonal(pts: [number, number][]): [number, number][] {
  if (pts.length <= 2) return pts;
  const dedup: [number, number][] = [pts[0]];
  for (let i = 1; i < pts.length; i++) {
    const prev = dedup[dedup.length - 1];
    if (Math.abs(pts[i][0] - prev[0]) > EPS || Math.abs(pts[i][1] - prev[1]) > EPS) {
      dedup.push(pts[i]);
    }
  }
  if (dedup.length <= 2) return dedup;
  const out: [number, number][] = [dedup[0]];
  for (let i = 1; i < dedup.length - 1; i++) {
    const a = out[out.length - 1], b = dedup[i], c = dedup[i + 1];
    const sameX = Math.abs(a[0] - b[0]) <= EPS && Math.abs(b[0] - c[0]) <= EPS;
    const sameY = Math.abs(a[1] - b[1]) <= EPS && Math.abs(b[1] - c[1]) <= EPS;
    if (!sameX && !sameY) out.push(b);
  }
  out.push(dedup[dedup.length - 1]);
  return out;
}

/** 장애물과 겹치지 않는 범위에서 90도 꺾임을 45도 대각선 및 45도 모따기로 변환한다. */
function applyOctilinear45(pts: [number, number][], boxes: Box[], maxChamfer = 56, minEndStraight = 36): [number, number][] {
  if (pts.length < 3) return pts;
  const work: [number, number][] = pts.map((p) => [p[0], p[1]]);

  for (let i = 0; i <= work.length - 4; i++) {
    const a = work[i], b = work[i + 1], c = work[i + 2], d = work[i + 3];
    const isH = Math.abs(a[1] - b[1]) <= EPS && Math.abs(b[0] - c[0]) <= EPS && Math.abs(c[1] - d[1]) <= EPS;
    const isV = Math.abs(a[0] - b[0]) <= EPS && Math.abs(b[1] - c[1]) <= EPS && Math.abs(c[0] - d[0]) <= EPS;
    const padStart = i === 0 ? minEndStraight : 8;
    const padEnd = i + 3 === work.length - 1 ? minEndStraight : 8;
    if (isH) {
      const dir1 = Math.sign(b[0] - a[0]), dir2 = Math.sign(d[0] - c[0]);
      if (dir1 !== 0 && dir1 === dir2) {
        const dy = Math.abs(c[1] - b[1]);
        const half = Math.min(dy / 2, Math.abs(b[0] - a[0]) - padStart, Math.abs(d[0] - c[0]) - padEnd);
        if (half >= 6) {
          const p1: [number, number] = [b[0] - dir1 * half, b[1]];
          const p2: [number, number] = [c[0] + dir2 * half, c[1]];
          if (!segmentBlocked(p1[0], p1[1], p2[0], p2[1], boxes)) {
            work[i + 1] = p1;
            work[i + 2] = p2;
            i += 1;
          }
        }
      }
    } else if (isV) {
      const dir1 = Math.sign(b[1] - a[1]), dir2 = Math.sign(d[1] - c[1]);
      if (dir1 !== 0 && dir1 === dir2) {
        const dx = Math.abs(c[0] - b[0]);
        const half = Math.min(dx / 2, Math.abs(b[1] - a[1]) - padStart, Math.abs(d[1] - c[1]) - padEnd);
        if (half >= 6) {
          const p1: [number, number] = [b[0], b[1] - dir1 * half];
          const p2: [number, number] = [c[0], c[1] + dir2 * half];
          if (!segmentBlocked(p1[0], p1[1], p2[0], p2[1], boxes)) {
            work[i + 1] = p1;
            work[i + 2] = p2;
            i += 1;
          }
        }
      }
    }
  }

  const out: [number, number][] = [work[0]];
  for (let i = 1; i < work.length - 1; i++) {
    const prev = out[out.length - 1], curr = work[i], next = work[i + 1];
    const v1x = curr[0] - prev[0], v1y = curr[1] - prev[1];
    const v2x = next[0] - curr[0], v2y = next[1] - curr[1];
    const d1 = Math.hypot(v1x, v1y), d2 = Math.hypot(v2x, v2y);
    const isRightAngle = d1 > EPS && d2 > EPS && Math.abs(v1x * v2x + v1y * v2y) / (d1 * d2) < 0.05;
    if (!isRightAngle) {
      out.push(curr);
      continue;
    }
    const max1 = i === 1 ? Math.max(0, d1 - minEndStraight) : d1 * 0.45;
    const max2 = i === work.length - 2 ? Math.max(0, d2 - minEndStraight) : d2 * 0.45;
    const maxCut = Math.min(maxChamfer, max1, max2);
    let applied = false;
    for (let cut = maxCut; cut >= 8; cut *= 0.65) {
      const p1: [number, number] = [curr[0] - (v1x / d1) * cut, curr[1] - (v1y / d1) * cut];
      const p2: [number, number] = [curr[0] + (v2x / d2) * cut, curr[1] + (v2y / d2) * cut];
      if (!segmentBlocked(p1[0], p1[1], p2[0], p2[1], boxes)) {
        out.push(p1, p2);
        applied = true;
        break;
      }
    }
    if (!applied) out.push(curr);
  }
  out.push(work[work.length - 1]);
  return out;
}

export function pointsToRoundedSvgPath(pts: [number, number][], radius = 24): string {
  if (!pts.length) return "";
  if (pts.length === 1) return `M ${pts[0][0]} ${pts[0][1]}`;
  const parts: string[] = [`M ${pts[0][0]} ${pts[0][1]}`];
  for (let i = 1; i < pts.length - 1; i++) {
    const [px, py] = pts[i - 1];
    const [cx, cy] = pts[i];
    const [nx, ny] = pts[i + 1];
    const d1 = Math.hypot(cx - px, cy - py);
    const d2 = Math.hypot(nx - cx, ny - cy);
    const r = Math.min(radius, d1 / 2, d2 / 2);
    if (r <= 0.5) {
      parts.push(`L ${cx} ${cy}`);
      continue;
    }
    const ax = cx - ((cx - px) / d1) * r;
    const ay = cy - ((cy - py) / d1) * r;
    const bx = cx + ((nx - cx) / d2) * r;
    const by = cy + ((ny - cy) / d2) * r;
    parts.push(`L ${ax} ${ay} Q ${cx} ${cy} ${bx} ${by}`);
  }
  const last = pts[pts.length - 1];
  parts.push(`L ${last[0]} ${last[1]}`);
  return parts.join(" ");
}

function pickLabelPos(pts: [number, number][]): [number, number] {
  if (pts.length < 2) return pts[0] ?? [0, 0];
  let bestLen = -1;
  let best: [number, number] = [(pts[0][0] + pts[1][0]) / 2, (pts[0][1] + pts[1][1]) / 2];
  for (let i = 0; i < pts.length - 1; i++) {
    const [x1, y1] = pts[i], [x2, y2] = pts[i + 1];
    const len = Math.hypot(x2 - x1, y2 - y1);
    if (len > bestLen) {
      bestLen = len;
      best = [(x1 + x2) / 2, (y1 + y2) / 2];
    }
  }
  return best;
}

/** 출발·도착 stub이 다른 카드의 패딩 영역에 막히면 장애물 바깥으로 들어올 수 있게 길이를 줄인다. */
function fitStubLength(ax: number, ay: number, side: Side, initialStub: number, obstacles: Rect[], ownId: string | undefined, margin: number): number {
  let stub = initialStub;
  for (const r of obstacles) {
    if (r.id === ownId) continue;
    const left = r.x - margin, right = r.x + r.w + margin, top = r.y - margin, bottom = r.y + r.h + margin;
    if (side === "right" && ay > top && ay < bottom && left >= ax && ax + stub > left) {
      stub = Math.min(stub, Math.max(4, left - ax - 4));
    } else if (side === "left" && ay > top && ay < bottom && right <= ax && ax - stub < right) {
      stub = Math.min(stub, Math.max(4, ax - right - 4));
    } else if (side === "bottom" && ax > left && ax < right && top >= ay && ay + stub > top) {
      stub = Math.min(stub, Math.max(4, top - ay - 4));
    } else if (side === "top" && ax > left && ax < right && bottom <= ay && ay - stub < bottom) {
      stub = Math.min(stub, Math.max(4, ay - bottom - 4));
    }
  }
  return stub;
}

// getBezierPath(@vue-flow/core)와 같은 제어점 계산. t=0.5 점이 getBezierPath의 label 좌표와 같다
function bezierControl(x: number, y: number, side: Side, ox: number, oy: number, curvature = 0.25): [number, number] {
  const offset = (dist: number) => dist >= 0 ? 0.5 * dist : curvature * 25 * Math.sqrt(-dist);
  switch (side) {
    case "left": return [x - offset(x - ox), y];
    case "right": return [x + offset(ox - x), y];
    case "top": return [x, y - offset(y - oy)];
    case "bottom": return [x, y + offset(oy - y)];
  }
}

/**
 * 곡선 위 메모 버튼 자리(#839): 가운데(t=0.5)에서 가장 가까우면서 다른 카드(pad만큼 넓힌 영역) 밖인 점.
 * 그런 점이 없으면 가운데. 곡선은 카드를 피하지 않으므로 버튼이 사이 카드를 가리지 않게 한다.
 */
export function bezierLabelPoint(
  sx: number, sy: number, sourcePos: Side,
  tx: number, ty: number, targetPos: Side,
  others: Rect[], pad = 16,
): [number, number] {
  const [c1x, c1y] = bezierControl(sx, sy, sourcePos, tx, ty);
  const [c2x, c2y] = bezierControl(tx, ty, targetPos, sx, sy);
  const at = (t: number): [number, number] => {
    const u = 1 - t;
    return [
      u * u * u * sx + 3 * u * u * t * c1x + 3 * u * t * t * c2x + t * t * t * tx,
      u * u * u * sy + 3 * u * u * t * c1y + 3 * u * t * t * c2y + t * t * t * ty,
    ];
  };
  const inside = ([x, y]: [number, number]) =>
    others.some((r) => x > r.x - pad && x < r.x + r.w + pad && y > r.y - pad && y < r.y + r.h + pad);
  for (let k = 0; k <= 9; k++) {
    for (const t of k ? [0.5 - k * 0.05, 0.5 + k * 0.05] : [0.5]) {
      const p = at(t);
      if (!inside(p)) return p;
    }
  }
  return at(0.5);
}

/** 직각(step) 모드: 카드 장애물을 우회하고 중간 지점에서 45도 라운드로 꺾이는 경로를 계산한다. */
export function routeStepEdge(input: StepRouteInput): RouteResult | null {
  const { sx, sy, sourcePos, tx, ty, targetPos, obstacles, sourceId, targetId } = input;
  const margin = input.margin ?? 16;
  const baseStub = input.stub ?? 36;
  const borderRadius = input.borderRadius ?? 24;

  let sStub = baseStub;
  let tStub = baseStub;
  if (sourcePos === "right" && targetPos === "left" && tx > sx) {
    sStub = tStub = Math.min(baseStub, Math.max(8, (tx - sx) / 2));
  } else if (sourcePos === "left" && targetPos === "right" && sx > tx) {
    sStub = tStub = Math.min(baseStub, Math.max(8, (sx - tx) / 2));
  } else if (sourcePos === "bottom" && targetPos === "top" && ty > sy) {
    sStub = tStub = Math.min(baseStub, Math.max(8, (ty - sy) / 2));
  } else if (sourcePos === "top" && targetPos === "bottom" && sy > ty) {
    sStub = tStub = Math.min(baseStub, Math.max(8, (sy - ty) / 2));
  }

  sStub = fitStubLength(sx, sy, sourcePos, sStub, obstacles, sourceId, margin);
  tStub = fitStubLength(tx, ty, targetPos, tStub, obstacles, targetId, margin);

  const [psx, psy] = stubPoint(sx, sy, sourcePos, sStub);
  const [ptx, pty] = stubPoint(tx, ty, targetPos, tStub);

  const endPad = Math.max(2, Math.min(margin, Math.min(sStub, tStub) - 2));
  const boxes: Box[] = obstacles.map((r) => {
    const pad = (r.id === sourceId || r.id === targetId) ? endPad : margin;
    return { left: r.x - pad, right: r.x + r.w + pad, top: r.y - pad, bottom: r.y + r.h + pad };
  });

  const midX = (psx + ptx) / 2;
  const midY = (psy + pty) / 2;
  const rawX: number[] = [midX];
  const rawY: number[] = [midY];
  let minX = Math.min(sx, tx, psx, ptx), maxX = Math.max(sx, tx, psx, ptx);
  let minY = Math.min(sy, ty, psy, pty), maxY = Math.max(sy, ty, psy, pty);
  for (const b of boxes) {
    rawX.push(b.left, b.right);
    rawY.push(b.top, b.bottom);
    if (b.left < minX) minX = b.left;
    if (b.right > maxX) maxX = b.right;
    if (b.top < minY) minY = b.top;
    if (b.bottom > maxY) maxY = b.bottom;
  }
  const outer = margin + 12;
  rawX.push(minX - outer, maxX + outer);
  rawY.push(minY - outer, maxY + outer);

  const xs = dedupeSorted(rawX, [psx, ptx]);
  const ys = dedupeSorted(rawY, [psy, pty]);

  const findIdx = (arr: number[], v: number) => {
    let bestI = 0, bestD = Infinity;
    for (let i = 0; i < arr.length; i++) {
      const d = Math.abs(arr[i] - v);
      if (d < bestD) { bestD = d; bestI = i; }
    }
    return bestI;
  };

  const sxi = findIdx(xs, psx), syi = findIdx(ys, psy);
  const txi = findIdx(xs, ptx), tyi = findIdx(ys, pty);
  const nxLen = xs.length, nyLen = ys.length;
  const startAxis = axisOf(sourcePos);
  const endAxis = axisOf(targetPos);

  const totalStates = nxLen * nyLen * 2;
  const gScore = new Float64Array(totalStates).fill(Infinity);
  const parent = new Int32Array(totalStates).fill(-1);
  const closed = new Uint8Array(totalStates);

  const heapState: number[] = [];
  const heapF: number[] = [];
  const push = (state: number, f: number) => {
    let i = heapState.length;
    heapState.push(state);
    heapF.push(f);
    while (i > 0) {
      const p = (i - 1) >> 1;
      if (heapF[p] <= heapF[i]) break;
      [heapState[p], heapState[i]] = [heapState[i], heapState[p]];
      [heapF[p], heapF[i]] = [heapF[i], heapF[p]];
      i = p;
    }
  };
  const pop = (): number => {
    const top = heapState[0];
    const lastS = heapState.pop()!;
    const lastF = heapF.pop()!;
    if (heapState.length) {
      heapState[0] = lastS;
      heapF[0] = lastF;
      let i = 0;
      const n = heapState.length;
      while (true) {
        let best = i;
        const l = i * 2 + 1, r = l + 1;
        if (l < n && heapF[l] < heapF[best]) best = l;
        if (r < n && heapF[r] < heapF[best]) best = r;
        if (best === i) break;
        [heapState[i], heapState[best]] = [heapState[best], heapState[i]];
        [heapF[i], heapF[best]] = [heapF[best], heapF[i]];
        i = best;
      }
    }
    return top;
  };

  const stateOf = (ix: number, iy: number, dir: 0 | 1) => ((iy * nxLen + ix) << 1) | dir;
  const h = (ix: number, iy: number) => Math.abs(xs[txi] - xs[ix]) + Math.abs(ys[tyi] - ys[iy]);

  const initState = stateOf(sxi, syi, startAxis);
  gScore[initState] = 0;
  push(initState, h(sxi, syi));

  let goalState = -1;
  let bestGoalCost = Infinity;

  while (heapState.length) {
    const cur = pop();
    if (closed[cur]) continue;
    closed[cur] = 1;

    const dir = (cur & 1) as 0 | 1;
    const cell = cur >> 1;
    const ix = cell % nxLen;
    const iy = (cell - ix) / nxLen;
    const curG = gScore[cur];

    if (curG >= bestGoalCost) break;

    if (ix === txi && iy === tyi) {
      const finishPenalty = dir === endAxis ? 0 : BEND_PENALTY;
      if (curG + finishPenalty < bestGoalCost) {
        bestGoalCost = curG + finishPenalty;
        goalState = cur;
      }
      continue;
    }

    const cx = xs[ix], cy = ys[iy];
    const hBias = Math.abs(cy - midY) * 0.015;
    const vBias = Math.abs(cx - midX) * 0.015;

    if (ix > 0 && !hBlocked(cx, xs[ix - 1], cy, boxes)) {
      const ns = stateOf(ix - 1, iy, 0);
      if (!closed[ns]) {
        const ng = curG + (cx - xs[ix - 1]) + (dir === 0 ? 0 : BEND_PENALTY + hBias);
        if (ng < gScore[ns]) { gScore[ns] = ng; parent[ns] = cur; push(ns, ng + h(ix - 1, iy)); }
      }
    }
    if (ix + 1 < nxLen && !hBlocked(cx, xs[ix + 1], cy, boxes)) {
      const ns = stateOf(ix + 1, iy, 0);
      if (!closed[ns]) {
        const ng = curG + (xs[ix + 1] - cx) + (dir === 0 ? 0 : BEND_PENALTY + hBias);
        if (ng < gScore[ns]) { gScore[ns] = ng; parent[ns] = cur; push(ns, ng + h(ix + 1, iy)); }
      }
    }
    if (iy > 0 && !vBlocked(cx, cy, ys[iy - 1], boxes)) {
      const ns = stateOf(ix, iy - 1, 1);
      if (!closed[ns]) {
        const ng = curG + (cy - ys[iy - 1]) + (dir === 1 ? 0 : BEND_PENALTY + vBias);
        if (ng < gScore[ns]) { gScore[ns] = ng; parent[ns] = cur; push(ns, ng + h(ix, iy - 1)); }
      }
    }
    if (iy + 1 < nyLen && !vBlocked(cx, cy, ys[iy + 1], boxes)) {
      const ns = stateOf(ix, iy + 1, 1);
      if (!closed[ns]) {
        const ng = curG + (ys[iy + 1] - cy) + (dir === 1 ? 0 : BEND_PENALTY + vBias);
        if (ng < gScore[ns]) { gScore[ns] = ng; parent[ns] = cur; push(ns, ng + h(ix, iy + 1)); }
      }
    }
  }

  if (goalState < 0) return null;

  const gridPts: [number, number][] = [];
  for (let s = goalState; s >= 0; s = parent[s]) {
    const cell = s >> 1;
    const ix = cell % nxLen;
    const iy = (cell - ix) / nxLen;
    gridPts.push([xs[ix], ys[iy]]);
  }
  gridPts.reverse();

  const ortho = simplifyOrthogonal([[sx, sy], [psx, psy], ...gridPts, [ptx, pty], [tx, ty]]);
  const minEnd = Math.min(sStub, tStub);
  const points = applyOctilinear45(ortho, boxes, 56, minEnd);
  const [labelX, labelY] = pickLabelPos(points);
  return {
    path: pointsToRoundedSvgPath(points, borderRadius),
    labelX,
    labelY,
    points,
  };
}

/**
 * 사용자 선의 출발 · 도착. 처음 누른(끌기 시작한) 카드 from이 출발이다(#620).
 * Vue Flow는 들어오는 점에서 시작하거나 클릭으로 이을 때 source · target을 뒤집어 주므로 from 기준으로 되돌린다.
 */
export function linkEnds(c: { source: string; target: string }, from: string | null): [string, string] {
  return c.target === from ? [c.target, c.source] : [c.source, c.target];
}

/**
 * 선 출발 카드. 끌어서 잇는 중이면 끌기 시작한 카드, 아니면 클릭으로 잇기에서 처음 누른 카드(#620).
 * 클릭 대기 중에 다른 점을 끌어 이어도 끌기 시작한 카드가 출발이다.
 */
export function linkOrigin(dragFrom: string | null | undefined, clickFrom: string | null | undefined, last: string | null): string | null {
  return dragFrom ?? clickFrom ?? last;
}

/** 연결점에서 누르고 뗀 사이 포인터가 움직였으면(끌기) true. 제자리에서 떼면 클릭으로 본다 */
export function movedBetween(a: { x: number; y: number } | null, b: { x: number; y: number } | null, threshold = 4): boolean {
  return !!a && !!b && Math.hypot(b.x - a.x, b.y - a.y) > threshold;
}
