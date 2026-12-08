<script setup lang="ts">
import { displayQuarter } from "../../local/period";
// 대시보드 SVG 차트 (v01-stella 데모의 bars · lines · waterfall · 산점도 · 누적 막대 · 순위 막대 · 트리맵을 옮김). 의존성 없이 SVG 요소 목록을 만들어 그린다
// 툴팁은 SVG <title>. 색은 시리즈 토큰(--s1~--s4)
import { computed } from "vue";
import { com, type Chart } from "../../local/dashboard";

const props = defineProps<{ chart: Chart; highlight?: { series?: string | null; period?: string | null } | null }>();
type El = { t: string; a: Record<string, string | number>; x?: string | number; tip?: string };

function niceMax(v: number) { if (v <= 0) return 1; const p = Math.pow(10, Math.floor(Math.log10(v))), n = v / p; return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p; }
function ticks(min: number, max: number, n = 4) { const step = niceMax((max - min) / n), lo = Math.floor(min / step) * step, hi = Math.ceil(max / step) * step;
  const out: number[] = []; for (let v = lo; v <= hi + step / 2; v += step) out.push(+v.toFixed(6)); return out; }
const fmtAx = (v: number) => Math.abs(v) >= 10000 ? (v / 10000).toFixed(Math.abs(v) % 10000 ? 1 : 0) + "만" : Number.isInteger(v) ? com(v) : String(+v.toFixed(2));
const fill = (c: string, op = 1) => `fill:var(${c});opacity:${op}`;
// 없는 값(NaN, api-spec 4.4 missing)은 축 범위 계산에서 빼고 그 칸은 그리지 않는다
const ok = Number.isFinite, finite = (xs: number[]) => xs.filter(ok);
const text = (x: number, y: number, s: string | number, cls = "", anchor = "start"): El => ({ t: "text", a: { x, y, class: cls, "text-anchor": anchor }, x: s });
function frame(W: number, pl: number, pr: number, tk: number[], Y: (v: number) => number, ax: (v: number) => string = fmtAx): El[] {
  return [...tk.map((t): El => ({ t: "line", a: { x1: pl, x2: W - pr, y1: Y(t), y2: Y(t), class: "gl" } })), ...tk.map((t) => text(pl - 6, Y(t) + 4, ax(t), "", "end"))];
}

const view = computed(() => {
  const c = props.chart, E: El[] = [];
  const hlSeries = props.highlight?.series ?? null;
  const hlPeriod = props.highlight?.period ?? null;
  if (c.type === "bars") {
    const W = c.W ?? 560, H = 220, pl = 48, pr = 8, pt = 18, pb = 26, n = c.labels.length, k = c.series.length, f = c.fmt ?? com;
    const all = finite(c.series.flatMap((s) => s.v));
    if (!n || !k || !all.length) return null;
    const tk = ticks(Math.min(0, ...all), Math.max(0, ...all)), mn = tk[0], mx = tk[tk.length - 1] === tk[0] ? tk[0] + 1 : tk[tk.length - 1];
    const Y = (v: number) => pt + (mx - v) / (mx - mn) * (H - pt - pb), gw = (W - pl - pr) / n, bw = Math.min(c.bw ?? 40, Math.max(4, (gw - 16) / k - 3));
    const hlCol = hlPeriod ? c.labels.indexOf(hlPeriod) : -1;
    const hasHlSeries = !!hlSeries && c.series.some((s) => s.name === hlSeries);
    const activeHl = (hasHlSeries && hlCol >= 0) || (hasHlSeries && !hlPeriod) || (!hlSeries && hlCol >= 0);
    E.push(...frame(W, pl, pr, tk, Y, c.axfmt ?? fmtAx));
    if (activeHl && hlCol >= 0) {
      E.push({ t: "rect", a: { x: pl + hlCol * gw + 2, y: pt, width: Math.max(4, gw - 4), height: H - pt - pb, rx: 6, class: "hl-band" } });
    }
    const callouts: El[] = [];
    c.labels.forEach((L, i) => {
      const gx = pl + i * gw + (gw - (bw * k + 2 * (k - 1))) / 2, lastI = i === n - 1;
      const colMatch = hlCol < 0 || i === hlCol;
      c.series.forEach((s, j) => {
        const v = s.v[i], y0 = Y(0), y1 = Y(v); if (!ok(v)) return;
        const hit = activeHl && colMatch && (!hasHlSeries || s.name === hlSeries);
        const op = activeHl ? (hit ? 1 : 0.3) : (s.fade && !lastI ? 0.45 : 1);
        const bx = gx + j * (bw + 3);
        E.push({ t: "rect", a: { x: bx, y: Math.min(y0, y1), width: bw, height: Math.max(1, Math.abs(y1 - y0)), rx: 4, ...(hit ? { class: "hl-bar" } : {}), style: fill(s.c, op) }, tip: `${L} · ${s.name} ${f(v)}` });
        if (hit) callouts.push(text(bx + bw / 2, v >= 0 ? y1 - 6 : y1 + 14, f(v), "hl-val", "middle"));
        else if (!activeHl && ((c.labelLast && lastI && j === 0) || (k === 1 && n <= 6))) E.push(text(gx + j * (bw + 2) + bw / 2, v >= 0 ? y1 - 6 : y1 + 14, f(v), lastI ? "b" : "m", "middle"));
      });
      if (i === hlCol || n <= 6 || i % 2 === 0 || i === n - 1) E.push(text(pl + i * gw + gw / 2, H - 8, L, i === hlCol ? "hl-lbl" : "", "middle"));
    });
    E.push({ t: "line", a: { x1: pl, x2: W - pr, y1: Y(0), y2: Y(0), class: "axis" } }, ...callouts);
    return { W, H, E };
  }
  if (c.type === "lines") {
    const W = c.W ?? 560, H = 220, pl = 48, pr = c.pr ?? 96, pt = 18, pb = 26, n = c.labels.length, f = c.fmt ?? com;
    const all = finite(c.series.flatMap((s) => s.v));
    if (!n || !all.length) return null;
    const rawLo = c.min ?? Math.min(...all), rawHi = c.max ?? Math.max(...all);
    const tk = ticks(rawLo === rawHi ? rawLo - 1 : rawLo, rawLo === rawHi ? rawHi + 1 : rawHi);
    const mn = tk[0], mx = tk[tk.length - 1] === tk[0] ? tk[0] + 1 : tk[tk.length - 1];
    const X = (i: number) => pl + (n === 1 ? 0 : i * (W - pl - pr) / (n - 1)), Y = (v: number) => pt + (mx - v) / (mx - mn) * (H - pt - pb);
    const hlCol = hlPeriod ? c.labels.indexOf(hlPeriod) : -1;
    const hasHlSeries = !!hlSeries && c.series.some((s) => s.name === hlSeries);
    const activeHl = (hasHlSeries && hlCol >= 0) || (hasHlSeries && !hlPeriod) || (!hlSeries && hlCol >= 0);
    E.push(...frame(W, pl, pr, tk, Y, c.axfmt ? (v) => c.axfmt!(+v.toFixed(2)) : fmtAx));
    if (activeHl && hlCol >= 0) E.push({ t: "line", a: { x1: X(hlCol), x2: X(hlCol), y1: pt, y2: H - pb, class: "hl-line" } });
    if (c.ref !== undefined) E.push({ t: "line", a: { x1: pl, x2: W - pr, y1: Y(c.ref), y2: Y(c.ref), class: "ref" } }, text(W - pr + 6, Y(c.ref) + 4, c.refLabel ?? c.ref));
    const ends: { y: number; t: string; bold?: boolean }[] = [];
    const callouts: El[] = [];
    for (const s of c.series) {
      const pts = s.v.map((v, i) => [X(i), Y(v)]), ps = pts.map((p) => p.join(",")).join(" ");
      const seriesMatch = !hasHlSeries || s.name === hlSeries;
      const lineOp = activeHl ? (seriesMatch ? 1 : 0.25) : 1;
      // 빈 칸에서 선을 끊는다. 면 채우기는 빈 칸이 없을 때만
      const segs: string[][] = [[]]; s.v.forEach((v, i) => ok(v) ? segs[segs.length - 1].push(pts[i].join(",")) : segs.push([]));
      if (s.bold && s.v.every(ok)) E.push({ t: "polygon", a: { points: `${X(0)},${Y(mn)} ${ps} ${X(n - 1)},${Y(mn)}`, style: fill(s.c, activeHl && !seriesMatch ? 0.03 : 0.08) } });
      for (const g of segs) if (g.length) E.push({ t: "polyline", a: { points: g.join(" "), style: `fill:none;stroke:var(${s.c});stroke-width:${s.bold || (activeHl && seriesMatch) ? 3 : 2.2};stroke-linejoin:round;stroke-linecap:round;opacity:${lineOp}` } });
      pts.forEach((p, i) => {
        if (!ok(s.v[i])) return;
        const hit = activeHl && seriesMatch && (hlCol < 0 || i === hlCol);
        if (hit) {
          callouts.push(
            { t: "circle", a: { cx: p[0], cy: p[1], r: 8.5, class: "hl-halo", style: `fill:var(${s.c})` } },
            { t: "circle", a: { cx: p[0], cy: p[1], r: 5.2, class: "hl-dot", style: `fill:var(${s.c})` }, tip: `${c.labels[i]} · ${s.name ? s.name + " " : ""}${f(s.v[i])}` },
            text(p[0], Math.max(pt + 10, p[1] - 10), f(s.v[i]), "hl-val", "middle"),
          );
        } else {
          E.push({ t: "circle", a: { cx: p[0], cy: p[1], r: i === n - 1 ? 4.5 : 3, style: `fill:var(${s.c});stroke:var(--surface);stroke-width:1.5;opacity:${lineOp}` }, tip: `${c.labels[i]} · ${s.name ? s.name + " " : ""}${f(s.v[i])}` });
        }
      });
      const lastValid = s.v.map((v, i) => (ok(v) ? i : -1)).filter((i) => i >= 0).pop();
      if (lastValid !== undefined) ends.push({ y: pts[lastValid][1], t: `${s.name ? s.name + " " : ""}${f(s.v[lastValid])}`, bold: s.bold || (activeHl && seriesMatch) });
    }
    ends.sort((a, b) => a.y - b.y); for (let i = 1; i < ends.length; i++) if (ends[i].y - ends[i - 1].y < 14) ends[i].y = ends[i - 1].y + 14;
    for (const e of ends) E.push(text(X(n - 1) + 9, e.y + 4, e.t, e.bold ? "b" : "m"));
    c.labels.forEach((L, i) => { if (i === hlCol || n <= 6 || i % 2 === 0 || i === n - 1) E.push(text(X(i), H - 8, L, i === hlCol ? "hl-lbl" : "", "middle")); });
    E.push(...callouts);
    return { W, H, E };
  }
  if (c.type === "stack") {
    const W = c.W ?? 560, H = 230, pl = 48, pr = 8, pt = 16, pb = 26, n = c.labels.length, gw = (W - pl - pr) / n, bw = Math.min(60, gw - 30);
    const f = c.fmt ?? com;
    const tot = c.labels.map((_, i) => c.series.reduce((a, s) => a + s.v[i], 0)), finTot = finite(tot);
    if (!n || !finTot.length) return null;
    const tk = c.norm ? [0, 25, 50, 75, 100] : ticks(0, niceMax(Math.max(...finTot) * 1.05)), mx = tk[tk.length - 1] || 1, Y = (v: number) => pt + (mx - v) / mx * (H - pt - pb);
    const hlCol = hlPeriod ? c.labels.indexOf(hlPeriod) : -1;
    const hasHlSeries = !!hlSeries && c.series.some((s) => s.name === hlSeries);
    const activeHl = (hasHlSeries && hlCol >= 0) || (hasHlSeries && !hlPeriod) || (!hlSeries && hlCol >= 0);
    E.push(...frame(W, pl, pr, tk, Y, c.norm ? (v) => v + "%" : (c.axfmt ?? fmtAx)));
    if (activeHl && hlCol >= 0) E.push({ t: "rect", a: { x: pl + hlCol * gw + 2, y: pt, width: Math.max(4, gw - 4), height: H - pt - pb, rx: 6, class: "hl-band" } });
    c.labels.forEach((L, i) => {
      let acc = 0; const x = pl + i * gw + (gw - bw) / 2;
      E.push(text(x + bw / 2, H - 8, L, i === hlCol ? "hl-lbl" : "", "middle"));
      if (!ok(tot[i]) || (c.norm && tot[i] <= 0)) return;  // 한 칸이라도 없으면 그 해 막대를 비움 (합계·구성비가 틀리지 않게)
      const colMatch = hlCol < 0 || i === hlCol;
      for (const s of c.series) {
        const v = c.norm ? s.v[i] / tot[i] * 100 : s.v[i], y1 = Y(acc + v), y0 = Y(acc); acc += v;
        const hit = activeHl && colMatch && (!hasHlSeries || s.name === hlSeries);
        E.push({ t: "rect", a: { x, y: y1 + 1, width: bw, height: Math.max(0, y0 - y1 - 2), rx: 2, ...(hit ? { class: "hl-bar" } : {}), style: fill(s.c, activeHl ? (hit ? 1 : 0.3) : 1) }, tip: `${L} · ${s.name} ${c.norm ? v.toFixed(1) + "% (" + f(s.v[i]) + ")" : f(v)}` });
      }
      if (!c.norm) E.push(text(x + bw / 2, Y(tot[i]) - 6, f(tot[i]), i === n - 1 ? "b" : "m", "middle"));
    });
    return { W, H, E };
  }
  if (c.type === "combo") {
    const W = c.W ?? 640, H = 230, pl = 48, pr = 50, pt = 20, pb = 26, n = c.labels.length, k = c.bars.length;
    const lf = c.leftFmt ?? com, rf = c.rightFmt ?? ((v: number) => v.toFixed(1) + "%");
    // 왼쪽 축: 막대 + 왼쪽 선(FCF 등) + 왼쪽 기준선. 오른쪽 축: 나머지 선 + 오른쪽 기준선
    const leftLines = c.lines.filter((s) => s.left), rightLines = c.lines.filter((s) => !s.left);
    const allL = finite([...c.bars, ...leftLines].flatMap((s) => s.v));
    if (!n || !k || !allL.length) return null;
    const lPool = c.ref !== undefined && c.refLeft ? [...allL, c.ref] : allL;
    const ltk = ticks(Math.min(0, ...lPool), Math.max(0, ...lPool)), lmn = ltk[0], lmx = ltk[ltk.length - 1] === ltk[0] ? ltk[0] + 1 : ltk[ltk.length - 1];
    const Yl = (v: number) => pt + (lmx - v) / (lmx - lmn) * (H - pt - pb);
    const gw = (W - pl - pr) / n, bw = Math.min(c.bw ?? 32, Math.max(4, (gw - 16) / k - 3));
    const hlCol = hlPeriod ? c.labels.indexOf(hlPeriod) : -1;
    const hasHlSeries = !!hlSeries && ([...c.bars, ...c.lines].some((s) => s.name === hlSeries));
    const activeHl = (hasHlSeries && hlCol >= 0) || (hasHlSeries && !hlPeriod) || (!hlSeries && hlCol >= 0);
    E.push(...frame(W, pl, pr, ltk, Yl, c.leftAxFmt ?? fmtAx));
    if (activeHl && hlCol >= 0) {
      E.push({ t: "rect", a: { x: pl + hlCol * gw + 2, y: pt, width: Math.max(4, gw - 4), height: H - pt - pb, rx: 6, class: "hl-band" } });
    }

    const allR = finite(rightLines.flatMap((s) => s.v));
    const rPool = c.ref !== undefined && !c.refLeft ? [...allR, c.ref] : allR;
    let Yr = (v: number) => Yl(v);
    if (rPool.length) {
      let rLo = Math.min(...rPool), rHi = Math.max(...rPool);
      if (rLo === rHi) { rLo -= 1; rHi += 1; }
      const rtk = ticks(rLo, rHi, 4), rmn = rtk[0], rmx = rtk[rtk.length - 1] === rtk[0] ? rtk[0] + 1 : rtk[rtk.length - 1];
      Yr = (v: number) => pt + (rmx - v) / (rmx - rmn) * (H - pt - pb);
      const rAx = c.rightAxFmt ?? ((v: number) => (+v.toFixed(1)) + "%");
      for (const t of rtk) E.push(text(W - pr + 6, Yr(t) + 4, rAx(t)));
    }

    const callouts: El[] = [];
    c.labels.forEach((L, i) => {
      const gx = pl + i * gw + (gw - (bw * k + 3 * (k - 1))) / 2, lastI = i === n - 1;
      const colMatch = hlCol < 0 || i === hlCol;
      c.bars.forEach((s, j) => {
        const v = s.v[i]; if (!ok(v)) return;
        const y0 = Yl(0), y1 = Yl(v);
        const hit = activeHl && colMatch && (!hasHlSeries || s.name === hlSeries);
        const op = activeHl ? (hit ? 1 : 0.3) : (s.fade && !lastI ? 0.45 : 1);
        const bx = gx + j * (bw + 3);
        E.push({ t: "rect", a: { x: bx, y: Math.min(y0, y1), width: bw, height: Math.max(1, Math.abs(y1 - y0)), rx: 4, ...(hit ? { class: "hl-bar" } : {}), style: fill(s.c, op) }, tip: `${L} · ${s.name} ${lf(v)}` });
        if (hit) callouts.push(text(bx + bw / 2, v >= 0 ? y1 - 6 : y1 + 14, lf(v), "hl-val", "middle"));
      });
      if (i === hlCol || n <= 6 || i % 2 === 0 || i === n - 1) E.push(text(pl + i * gw + gw / 2, H - 8, L, i === hlCol ? "hl-lbl" : "", "middle"));
    });
    E.push({ t: "line", a: { x1: pl, x2: W - pr, y1: Yl(0), y2: Yl(0), class: "axis" } });

    if (c.ref !== undefined && (c.refLeft || rPool.length)) {
      const Yref = c.refLeft ? Yl : Yr;
      E.push({ t: "line", a: { x1: pl, x2: W - pr, y1: Yref(c.ref), y2: Yref(c.ref), class: "ref" } });
      E.push(text(W - pr - 4, Yref(c.ref) - 4, c.refLabel ?? String(c.ref), "m", "end"));
    }

    {
      const Xc = (i: number) => pl + (i + 0.5) * gw;
      for (const s of c.lines) {
        const Y = s.left ? Yl : Yr, f = s.left ? lf : rf;
        const pts = s.v.map((v, i) => [Xc(i), Y(v)]);
        const seriesMatch = !hasHlSeries || s.name === hlSeries;
        const lineOp = activeHl ? (seriesMatch ? 1 : 0.25) : 1;
        const segs: string[][] = [[]];
        s.v.forEach((v, i) => ok(v) ? segs[segs.length - 1].push(pts[i].join(",")) : segs.push([]));
        for (const g of segs) if (g.length) E.push({ t: "polyline", a: { points: g.join(" "), style: `fill:none;stroke:var(${s.c});stroke-width:${s.bold || (activeHl && seriesMatch) ? 2.8 : 2.2};stroke-linejoin:round;stroke-linecap:round;opacity:${lineOp}` } });
        const lastIdx = s.v.map((v, i) => (ok(v) ? i : -1)).filter((i) => i >= 0).pop();
        pts.forEach((p, i) => {
          if (!ok(s.v[i])) return;
          const hit = activeHl && seriesMatch && (hlCol < 0 || i === hlCol);
          if (hit) {
            callouts.push(
              { t: "circle", a: { cx: p[0], cy: p[1], r: 8.5, class: "hl-halo", style: `fill:var(${s.c})` } },
              { t: "circle", a: { cx: p[0], cy: p[1], r: 5.2, class: "hl-dot", style: `fill:var(${s.c})` }, tip: `${c.labels[i]} · ${s.name ? s.name + " " : ""}${f(s.v[i])}` },
              text(p[0], Math.max(pt + 10, p[1] - 10), f(s.v[i]), "hl-val", "middle"),
            );
          } else {
            E.push({ t: "circle", a: { cx: p[0], cy: p[1], r: i === lastIdx ? 4.5 : 3.2, style: `fill:var(${s.c});stroke:var(--surface);stroke-width:1.5;opacity:${lineOp}` }, tip: `${c.labels[i]} · ${s.name ? s.name + " " : ""}${f(s.v[i])}` });
          }
        });
      }
    }
    E.push(...callouts);
    return { W, H, E };
  }
  if (c.type === "donut") {
    const W = c.W ?? 460, H = 210, cx = 104, cy = 105, r = 64, sw = 24, circ = 2 * Math.PI * r;
    const f = c.fmt ?? com;
    const items = c.items.filter(([, v]) => ok(v) && v > 0);
    const tot = items.reduce((a, x) => a + x[1], 0);
    if (!items.length || tot <= 0) return null;
    const activeHl = !!hlSeries && items.some(([name]) => name === hlSeries);
    let acc = 0;
    items.forEach(([name, v], i) => {
      const col = c.colors[i % c.colors.length];
      const seg = (v / tot) * circ;
      const drawLen = items.length > 1 ? Math.max(1, seg - 1.8) : circ;
      const p = (v / tot) * 100;
      const hit = activeHl && name === hlSeries;
      E.push({
        t: "circle",
        a: {
          cx, cy, r,
          class: hit ? "donut-seg hl-donut" : "donut-seg",
          fill: "none",
          stroke: `var(${col})`,
          "stroke-width": hit ? sw + 4 : sw,
          "stroke-dasharray": `${drawLen} ${circ}`,
          "stroke-dashoffset": -acc,
          transform: `rotate(-90 ${cx} ${cy})`,
          ...(activeHl ? { style: `opacity:${hit ? 1 : 0.28}` } : {}),
        },
        tip: `${name} ${f(v)} (${p.toFixed(1)}%)`,
      });
      acc += seg;
    });
    if (c.centerLabel) E.push(text(cx, cy - 6, c.centerLabel, "m", "middle"));
    if (c.centerValue) E.push(text(cx, cy + 14, c.centerValue, "b", "middle"));
    const rowH = Math.min(34, Math.max(24, Math.floor((H - 28) / items.length)));
    const sy = Math.max(14, (H - items.length * rowH) / 2);
    items.forEach(([name, v], i) => {
      const y = sy + i * rowH, col = c.colors[i % c.colors.length], p = (v / tot) * 100;
      const hit = activeHl && name === hlSeries;
      const dim = activeHl && !hit;
      E.push(
        { t: "rect", a: { x: 198, y: y + 4, width: 10, height: 10, rx: 3, style: fill(col, dim ? 0.35 : 1) } },
        { t: "text", a: { x: 214, y: y + 13, class: hit ? "hl-lbl" : "m", ...(dim ? { style: "opacity:0.45" } : {}) }, x: name },
        { t: "text", a: { x: W - 4, y: y + 13, class: hit ? "hl-val" : "b", "text-anchor": "end", ...(dim ? { style: "opacity:0.45" } : {}) }, x: `${p.toFixed(1)}% · ${f(v)}` },
      );
    });
    return { W, H, E };
  }
  if (c.type === "waterfall") {
    if (!c.steps.length || c.steps.some(([, v]) => !ok(v))) return null;
    const W = 720, H = 250, pl = 48, pr = 8, pt = 24, pb = 34, n = c.steps.length, f = c.fmt ?? com; let acc = 0;
    const bars = c.steps.map(([l, v, t]) => { let a, b; if (t) { a = 0; b = v; acc = v; } else { a = acc; b = acc + v; acc = b; } return { l, v, t, a, b }; });
    const lo = Math.min(0, ...bars.map((b) => Math.min(b.a, b.b))), hi = Math.max(...bars.map((b) => Math.max(b.a, b.b)));
    const tk = ticks(lo, niceMax(hi * 1.08)), bot = tk[0], top = tk[tk.length - 1] === tk[0] ? tk[0] + 1 : tk[tk.length - 1];
    const Y = (v: number) => pt + (top - v) / (top - bot) * (H - pt - pb), gw = (W - pl - pr) / n, bw = Math.min(54, gw - 18);
    E.push(...frame(W, pl, pr, tk, Y, c.axfmt ?? fmtAx));
    bars.forEach((b, i) => {
      const x = pl + i * gw + (gw - bw) / 2, y = Math.min(Y(b.a), Y(b.b)), h = Math.max(1, Math.abs(Y(b.a) - Y(b.b))), lab = b.t ? f(b.v) : (b.v > 0 ? "+" : "") + f(b.v);
      E.push({ t: "rect", a: { x, y, width: bw, height: h, rx: 4, style: fill(b.t ? "--s1" : b.v < 0 ? "--s2" : "--s3") }, tip: `${b.l} ${lab}` },
        text(x + bw / 2, y - 6, lab, b.t ? "b" : "m", "middle"), text(x + bw / 2, H - 14, b.l, "", "middle"));
      if (i < n - 1) { const yc = Y(b.t ? b.v : b.b); E.push({ t: "line", a: { x1: x + bw, x2: x + gw, y1: yc, y2: yc, class: "ref" } }); }
    });
    return { W, H, E };
  }
  if (c.type === "scatter") {
    const pts = c.points.filter((p) => ok(p.x) && ok(p.y) && ok(p.r) && p.r >= 0);
    if (!pts.length) return null;
    const W = 420, H = 250, pl = 44, pr = 16, pt = 16, pb = 34, [x0, x1] = c.xr, [y0, y1] = c.yr;
    const X = (v: number) => pl + (v - x0) / ((x1 - x0) || 1) * (W - pl - pr), Y = (v: number) => pt + (y1 - v) / ((y1 - y0) || 1) * (H - pt - pb);
    const yt = ticks(y0, y1, 3), xt = ticks(x0, x1, 3), rmax = Math.max(...pts.map((p) => p.r)) || 1;
    const rf = c.rFmt ?? ((v: number) => `${com(v)}억원`);
    E.push(...frame(W, pl, pr, yt, Y, (v) => v + "%"), ...xt.map((t) => text(X(t), H - 16, t + "%", "", "middle")), text(W - pr, H - 2, c.xl, "", "end"), text(pl, pt - 4, c.yl));
    for (const p of pts) { const r = 6 + Math.sqrt(p.r / rmax) * 16;
      E.push({ t: "circle", a: { cx: X(p.x), cy: Y(p.y), r, style: `fill:var(${p.c});opacity:${p.bold === false ? 0.55 : 0.88};stroke:var(--surface);stroke-width:2` }, tip: `${p.n} · ${c.xl} ${p.x.toFixed(1)}%, ${c.yl} ${p.y.toFixed(1)}%, 매출 ${rf(p.r)}` },
        text(X(p.x) + r + 5, Y(p.y) + 4, p.n, (p.bold ?? p.n === "SKT") ? "b" : "m")); }
    return { W, H, E };
  }
  if (c.type === "hbars") {
    const items = c.items.filter((it) => ok(it.v));
    if (!items.length || c.max <= 0) return null;
    const W = 420, H = 40 + items.length * 56;
    const periodOk = !hlPeriod || !c.label || c.label === hlPeriod;
    const activeHl = periodOk && !!hlSeries && items.some((it) => it.n === hlSeries);
    items.forEach((it, i) => {
      const y = 24 + i * 56, bw = Math.max(0, (W - 170) * it.v / c.max), hit = activeHl && it.n === hlSeries, b = hit || (!activeHl && (it.bold ?? it.n === "SKT"));
      E.push(text(0, y + 18, `${i + 1}  ${it.n}`, hit ? "hl-lbl" : b ? "b" : "m"),
        { t: "rect", a: { x: 110, y, width: Math.max(1, bw), height: 28, rx: 4, ...(hit ? { class: "hl-bar" } : {}), style: fill(it.c, activeHl ? (hit ? 1 : 0.32) : 1) }, tip: `${it.n} ${c.fmt(it.v)}` },
        text(116 + bw, y + 18, c.fmt(it.v), hit ? "hl-val" : b ? "b" : "m"));
    });
    return { W, H, E };
  }
  if (c.type === "treemap") {
    // 1등은 왼쪽 열, 2·3등은 오른쪽 위 행, 나머지는 오른쪽 아래를 나눔 (v01 배치)
    // 색은 필터 전 원래 순번으로 붙인다(빠진 항목이 있어도 범례 DashPanel과 같은 색). 다섯째부터는 마지막 색
    const items = c.items.map(([n, v], i) => ({ n, v, col: c.colors[Math.min(i, c.colors.length - 1)] })).filter((it) => ok(it.v) && it.v > 0);
    const W = 420, H = 250, tot = items.reduce((a, x) => a + x.v, 0);
    if (!items.length || tot <= 0) return null;
    const [first, ...rest] = items;
    const box = (x: number, y: number, w: number, h: number, it: { n: string; v: number; col: string }) => {
      E.push({ t: "rect", a: { x: x + 1, y: y + 1, width: Math.max(0, w - 2), height: Math.max(0, h - 2), rx: 4, style: fill(it.col) }, tip: `${it.n} ${com(it.v)}억원 (${(it.v / tot * 100).toFixed(1)}%)` });
      if (w > 70 && h > 34) E.push(text(x + 10, y + 20, it.n, "tw b"), text(x + 10, y + 36, `${(it.v / tot * 100).toFixed(1)}%`, "tw"));
    };
    const w0 = W * first.v / tot; box(0, 0, w0, H, first);
    const rw = W - w0, rt = tot - first.v; let y = 0;
    if (rt > 0) rest.slice(0, 2).forEach((it) => { const h = H * it.v / rt; box(w0, y, rw, h, it); y += h; });
    const rem = rest.slice(2), remT = rem.reduce((a, x) => a + x.v, 0); let x = w0;
    if (remT > 0) rem.forEach((it) => { const ww = rw * it.v / remT; box(x, y, ww, H - y, it); x += ww; });
    return { W, H, E };
  }
  return null;
});
</script>

<template>
  <svg v-if="view" class="dchart" :viewBox="`0 0 ${view.W} ${view.H}`" role="img">
    <component :is="e.t" v-for="(e, i) in view.E" :key="i" v-bind="e.a"><title v-if="e.tip">{{ displayQuarter(e.tip) }}</title>{{ typeof e.x === "string" ? displayQuarter(e.x) : e.x }}</component>
  </svg>
</template>
