// 캔버스 카드 자동 배치 계산 (App.vue의 '자동 배치'와 AI 프롬프트 자동 배치가 동일한 기준을 공유한다)
export const LAYOUT_GAP = 60;
export const LAYOUT_COL_GAP = 160;
export const DEFAULT_ORIGIN = { x: 40, y: 40 } as const;

export interface LayoutNode {
  id: string;
  kind: string;
}

export interface LayoutEdge {
  source: string;
  target: string;
}

export interface LayoutRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface CardSize {
  width: number;
  height: number;
}

/** 카드 종류별 기본 크기(렌더링 전·테스트에서 사용). */
export function defaultCardSize(kind?: string): CardSize {
  if (kind === "dash") return { width: 640, height: 360 };
  if (kind === "compare" || kind === "chart") return { width: 460, height: 300 };
  if (kind === "memo") return { width: 280, height: 180 };
  if (kind === "summary" || kind === "analyst_view") return { width: 380, height: 320 };
  return { width: 420, height: 300 };
}

/**
 * 기존 카드가 있는 캔버스에서 새 카드 묶음을 겹치지 않게 놓을 시작 좌표를 구한다.
 * 빈 캔버스면 기본 원점(40, 40), 기존 카드가 있으면 기존 바운딩 박스 오른쪽 빈 영역을 돌려준다.
 */
export function findOpenOrigin(existing: LayoutRect[]): { x: number; y: number } {
  if (!existing.length) return { ...DEFAULT_ORIGIN };
  let minTop = Number.POSITIVE_INFINITY;
  let maxRight = Number.NEGATIVE_INFINITY;
  for (const r of existing) {
    if (r.y < minTop) minTop = r.y;
    const right = r.x + r.width;
    if (right > maxRight) maxRight = right;
  }
  return {
    x: Math.round(maxRight + LAYOUT_COL_GAP),
    y: Math.round(Number.isFinite(minTop) ? minTop : DEFAULT_ORIGIN.y),
  };
}

/**
 * 연결된 묶음 안에서는 왼쪽→오른쪽(근거 오른쪽 맞춤 · 파생 세로 가운데, 곡선 회피),
 * 서로 연결되지 않은 묶음과 독립 카드는 가로로 나란히 배치한다.
 */
export function computeAutoLayout(
  nodes: LayoutNode[],
  edges: LayoutEdge[],
  sizeOf: (id: string, kind: string) => CardSize = (_id, kind) => defaultCardSize(kind),
  origin: { x: number; y: number } = DEFAULT_ORIGIN,
): Map<string, { x: number; y: number }> {
  const positions = new Map<string, { x: number; y: number }>();
  if (!nodes.length) return positions;

  const nodeById = new Map(nodes.map((n) => [n.id, n]));
  const size = (id: string): CardSize => {
    const k = nodeById.get(id)?.kind ?? "";
    const s = sizeOf(id, k);
    const fb = defaultCardSize(k);
    return { width: s.width > 0 ? s.width : fb.width, height: s.height > 0 ? s.height : fb.height };
  };

  const incoming = new Map<string, string[]>();
  const outgoing = new Map<string, string[]>();
  for (const { source: u, target: v } of edges) {
    if (u === v || !nodeById.has(u) || !nodeById.has(v)) continue;
    const outs = outgoing.get(u) ?? [];
    if (!outs.includes(v)) { outs.push(v); outgoing.set(u, outs); }
    const ins = incoming.get(v) ?? [];
    if (!ins.includes(u)) { ins.push(u); incoming.set(v, ins); }
  }

  // 연결 요소(컴포넌트) 분리
  const visited = new Set<string>();
  const connectedComps: string[][] = [];
  const isolated: string[] = [];
  for (const n of nodes) {
    if (visited.has(n.id)) continue;
    if (!(incoming.get(n.id)?.length || outgoing.get(n.id)?.length)) {
      visited.add(n.id);
      isolated.push(n.id);
      continue;
    }
    const comp: string[] = [];
    const queue = [n.id];
    visited.add(n.id);
    while (queue.length) {
      const u = queue.shift()!;
      comp.push(u);
      for (const nb of [...(outgoing.get(u) ?? []), ...(incoming.get(u) ?? [])]) {
        if (!visited.has(nb)) { visited.add(nb); queue.push(nb); }
      }
    }
    connectedComps.push(comp);
  }

  const baseY = origin.y;
  let curX = origin.x;

  for (const comp of connectedComps) {
    // 위상 컬럼(가로 순서) 계산 — 순환이 있어도 comp.length 이내로 종료
    const col = new Map<string, number>(comp.map((id) => [id, 0]));
    for (let iter = 0; iter < comp.length; iter++) {
      let changed = false;
      for (const u of comp) {
        for (const v of outgoing.get(u) ?? []) {
          const next = (col.get(u) ?? 0) + 1;
          if (next > (col.get(v) ?? 0) && next < comp.length) { col.set(v, next); changed = true; }
        }
      }
      if (!changed) break;
    }
    // 들어오는 선이 없는 근거 카드가 더 깊은 대상 카드로만 이어지면 대상 바로 왼쪽 열로 당겨 세로 줄을 맞춤
    for (const id of comp) {
      if ((incoming.get(id)?.length ?? 0) === 0) {
        const outs = outgoing.get(id) ?? [];
        if (outs.length) col.set(id, Math.max(0, Math.min(...outs.map((v) => col.get(v) ?? 1)) - 1));
      }
    }

    const maxCol = Math.max(...comp.map((id) => col.get(id) ?? 0));
    const cols: string[][] = Array.from({ length: maxCol + 1 }, () => []);
    for (const id of comp) cols[col.get(id) ?? 0].push(id);

    const colX: number[] = [];
    const colW: number[] = [];
    let cxPos = curX;
    let compRight = curX;
    for (let ci = 0; ci <= maxCol; ci++) {
      colX[ci] = cxPos;
      const w = cols[ci].length ? Math.max(...cols[ci].map((id) => size(id).width)) : 400;
      colW[ci] = w;
      compRight = Math.max(compRight, cxPos + w);
      cxPos += w + LAYOUT_COL_GAP;
    }

    const isDerived = (id: string) => {
      const k = nodeById.get(id)?.kind;
      return k === "compare" || k === "chart" || k === "dash";
    };
    const isEvidenceCard = (id: string) => !isDerived(id) && (outgoing.get(id)?.length ?? 0) > 0;

    const span = new Map<string, { top: number; bottom: number }>();
    const colBottom = new Array<number>(maxCol + 1).fill(baseY);
    for (let ci = 0; ci <= maxCol; ci++) {
      const list = [...cols[ci]].sort((a, b) => {
        const avg = (id: string) => {
          const ps = (incoming.get(id) ?? []).map((p) => span.get(p)).filter((x): x is { top: number; bottom: number } => !!x);
          return ps.length ? ps.reduce((acc, s) => acc + (s.top + s.bottom) / 2, 0) / ps.length : Number.MAX_SAFE_INTEGER;
        };
        return avg(a) - avg(b);
      });
      let curY = baseY;
      for (const id of list) {
        const { width: w, height: h } = size(id);
        const ins = incoming.get(id) ?? [];
        const ps = ins.map((p) => span.get(p)).filter((x): x is { top: number; bottom: number } => !!x);
        let skipClearY = baseY;
        for (const p of ins) {
          const pCol = col.get(p) ?? 0;
          if (ci - pCol >= 2) {
            for (let mid = pCol + 1; mid < ci; mid++) skipClearY = Math.max(skipClearY, colBottom[mid] + LAYOUT_GAP);
          }
        }
        const desiredY = ps.length
          ? Math.round((Math.min(...ps.map((s) => s.top)) + Math.max(...ps.map((s) => s.bottom))) / 2 - h / 2)
          : curY;
        const y = Math.max(curY, desiredY, skipClearY);
        const x = isEvidenceCard(id) ? colX[ci] + colW[ci] - w : colX[ci];
        positions.set(id, { x, y });
        span.set(id, { top: y, bottom: y + h });
        colBottom[ci] = Math.max(colBottom[ci], y + h);
        curY = y + h + LAYOUT_GAP;
      }
    }

    if (cols[0].length === 1) {
      const rootId = cols[0][0];
      const chSpans = (outgoing.get(rootId) ?? []).map((v) => span.get(v)).filter((x): x is { top: number; bottom: number } => !!x);
      if (chSpans.length > 1) {
        const { width: w, height: h } = size(rootId);
        const y = Math.max(baseY, Math.round((Math.min(...chSpans.map((s) => s.top)) + Math.max(...chSpans.map((s) => s.bottom))) / 2 - h / 2));
        const x = isEvidenceCard(rootId) ? colX[0] + colW[0] - w : colX[0];
        positions.set(rootId, { x, y });
      }
    }

    curX = compRight + LAYOUT_GAP * 2.5;
  }

  for (const id of isolated) {
    const s = size(id);
    positions.set(id, { x: curX, y: baseY });
    curX += s.width + LAYOUT_GAP;
  }

  return positions;
}

/**
 * 시작 카드: 다른 카드에서 들어오는 선이 없는 카드. 배치 순서를 지킨다.
 * 프롬프트 메모는 이 카드들에만 선을 긋고, 나머지 카드는 시작 카드를 거쳐 이어진다(#677).
 */
export function startCards(nodes: LayoutNode[], edges: LayoutEdge[]): string[] {
  const ids = new Set(nodes.map((n) => n.id));
  const hasIncoming = new Set(edges.filter((e) => e.source !== e.target && ids.has(e.source)).map((e) => e.target));
  return nodes.filter((n) => !hasIncoming.has(n.id)).map((n) => n.id);
}

