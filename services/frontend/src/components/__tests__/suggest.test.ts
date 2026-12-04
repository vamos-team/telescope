import { expect, it, vi } from "vitest";
import { pickSuggestions } from "../suggest";

const SLOTS = [["dart", "공시"], ["irar", "IR·AR"], ["news", "뉴스"]] as const;
type H = { t: string; dart: number; irar: number; news: number };
const table = (rows: [string, number, number, number][]) => new Map(rows.map(([t, dart, irar, news]) => [t, { t, dart, irar, news }]));
const fake = (m: Map<string, H>) => vi.fn((t: string) => Promise.resolve(m.get(t)!));
// 기존 방식: 후보 전부 검사 뒤 칸마다 첫 후보
const allAtOnce = (m: Map<string, H>, cands: string[]) => { const used = new Set<string>();
  return SLOTS.flatMap(([k, kind]) => { const h = cands.map((c) => m.get(c)!).find((x) => x[k] && !used.has(x.t)); if (!h) return []; used.add(h.t); return [{ t: h.t, kind }]; }); };

it("첫 묶음에서 세 칸이 다 차면 나머지 후보는 검색하지 않는다(#417)", async () => {
  const cands = Array.from({ length: 16 }, (_, i) => `c${i}`);
  const m = table(cands.map((c) => [c, 1, 1, 1]));
  const hitsOf = fake(m);
  const out = await pickSuggestions(cands, hitsOf, SLOTS);
  expect(hitsOf).toHaveBeenCalledTimes(4);
  expect(out).toEqual(allAtOnce(m, cands));
  expect(out.map((x) => x.t)).toEqual(["c0", "c1", "c2"]);
});

it("결과가 드문 후보는 끝까지 보고, 고르는 결과는 한꺼번에 검사할 때와 같다", async () => {
  const cands = Array.from({ length: 10 }, (_, i) => `c${i}`);
  const m = table(cands.map((c, i) => [c, i === 1 ? 1 : 0, i === 1 || i === 6 ? 1 : 0, 0]));
  const hitsOf = fake(m);
  const out = await pickSuggestions(cands, hitsOf, SLOTS);
  expect(hitsOf).toHaveBeenCalledTimes(10);  // 뉴스 칸이 비어 끝까지
  expect(out).toEqual(allAtOnce(m, cands));
  expect(out).toEqual([{ t: "c1", kind: "공시" }, { t: "c6", kind: "IR·AR" }]);
});
