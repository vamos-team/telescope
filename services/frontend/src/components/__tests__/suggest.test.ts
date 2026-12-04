import { expect, it, vi } from "vitest";
import { pickSuggestions } from "../suggest";

const SLOTS = [["dart", "공시"], ["irar", "IR·AR"], ["news", "뉴스"]] as const;
type K = (typeof SLOTS)[number][0];
type H = Record<K, number>;
const table = (rows: [string, number, number, number][]) => new Map<string, H>(rows.map(([t, dart, irar, news]) => [t, { dart, irar, news }]));
const fake = (m: Map<string, H>) => vi.fn((t: string, k: K) => Promise.resolve(m.get(t)![k]));
const calls = (f: ReturnType<typeof fake>, k: K) => f.mock.calls.filter(([, x]) => x === k).length;
// 기존 방식: 후보 전부 검사 뒤 칸마다 첫 후보
const allAtOnce = (m: Map<string, H>, cands: string[]) => { const used = new Set<string>();
  return SLOTS.flatMap(([k, kind]) => { const t = cands.find((c) => m.get(c)![k] && !used.has(c)); if (!t) return []; used.add(t); return [{ t, kind }]; }); };

it("첫 묶음에서 세 칸이 다 차면 나머지 후보는 검색하지 않는다(#417)", async () => {
  const cands = Array.from({ length: 16 }, (_, i) => `c${i}`);
  const m = table(cands.map((c) => [c, 1, 1, 1]));
  const countOf = fake(m);
  const out = await pickSuggestions(cands, countOf, SLOTS);
  expect(countOf).toHaveBeenCalledTimes(12);  // 후보 4개 × 3칸
  expect(out).toEqual(allAtOnce(m, cands));
  expect(out.map((x) => x.t)).toEqual(["c0", "c1", "c2"]);
});

it("IR·AR 칸이 끝내 안 차도 공시 검색은 공시 칸이 찬 묶음까지만 부른다(리뷰)", async () => {
  const cands = Array.from({ length: 16 }, (_, i) => `c${i}`);
  const m = table(cands.map((c) => [c, 1, 0, 1]));
  const countOf = fake(m);
  const out = await pickSuggestions(cands, countOf, SLOTS);
  expect(calls(countOf, "dart")).toBe(4);
  expect(calls(countOf, "news")).toBe(4);
  expect(calls(countOf, "irar")).toBe(16);
  expect(out).toEqual(allAtOnce(m, cands));
});

it("결과가 드문 후보는 끝까지 보고, 고르는 결과는 한꺼번에 검사할 때와 같다", async () => {
  const cands = Array.from({ length: 10 }, (_, i) => `c${i}`);
  const m = table(cands.map((c, i) => [c, i === 1 ? 1 : 0, i === 1 || i === 6 ? 1 : 0, 0]));
  const countOf = fake(m);
  const out = await pickSuggestions(cands, countOf, SLOTS);
  expect(calls(countOf, "news")).toBe(10);  // 뉴스 칸이 비어 끝까지
  expect(calls(countOf, "dart")).toBe(4);
  expect(out).toEqual(allAtOnce(m, cands));
  expect(out).toEqual([{ t: "c1", kind: "공시" }, { t: "c6", kind: "IR·AR" }]);
});
