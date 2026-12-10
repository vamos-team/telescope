// #832 보고서 묶음 계산(docs/ai/agent-report.md 4장). research(ReportBundles)·agent(report/bundles.py)와 같은 경우로 시험한다
import { describe, expect, it } from "vitest";
import { MAX_BUNDLES, bundleName, bundlesOf, canCheck } from "../reportBundle";
import type { Card, Link } from "../../stores/canvas";

const card = (id: string, kind: string, over: Record<string, unknown> = {}): Card => {
  const base: Record<string, unknown> = { id, kind, x: 0, y: 0 };
  if (kind === "memo") Object.assign(base, { author: "나", text: "메모" });
  if (kind === "table") Object.assign(base, { tableId: "T", rows: [1], cols: [0], vcol: 0, edits: {}, sort: null, checked: false });
  if (kind === "doc") Object.assign(base, { docId: "17" });
  if (kind === "compare" || kind === "chart") Object.assign(base, { sources: [], version: 1 });
  if (kind === "dash") Object.assign(base, { panel: "plq_op" });
  if (kind === "summary") Object.assign(base, { summaryRunId: 1, text: "요약" });
  if (kind === "analyst_view") Object.assign(base, { analystViewRunId: 1, text: "의견" });
  return { ...base, ...over } as unknown as Card;
};
const link = (source: string, target: string): Link => ({ id: `${source}-${target}`, source, target });

describe("bundlesOf", () => {
  it("two topics make two bundles in first memo order", () => {
    const cards = [card("m2", "memo", { text: "AIDC 계획\n둘째" }), card("t1", "table"),
      card("m1", "memo", { text: "SKT 영업이익" }), card("d1", "doc")];
    const { bundles } = bundlesOf(cards, [link("m1", "t1"), link("d1", "m2")]);

    expect(bundles.map((b) => b.name)).toEqual(["AIDC 계획", "SKT 영업이익"]);
    expect(bundles[0]!.cardIds).toEqual(["m2", "d1"]);
    expect(bundles[1]!.cardIds).toEqual(["t1", "m1"]);
    expect(bundles.every((b) => b.hasEvidence)).toBe(true);
  });

  it("card without memo is left out", () => {
    const cards = [card("m1", "memo"), card("t1", "table"), card("t9", "table")];
    const got = bundlesOf(cards, [link("m1", "t1")]);
    expect(got.bundles.map((b) => b.cardIds)).toEqual([["m1", "t1"]]);
    expect(got.leftOut).toBe(1);
  });

  it("compare sources join the bundle and unknown ids are ignored", () => {
    const cards = [card("m1", "memo"), card("c1", "compare", { sources: ["t1", "t2", "없음"] }),
      card("t1", "table"), card("t2", "table")];
    const { bundles } = bundlesOf(cards, [link("m1", "c1"), link("m1", "사라진카드")]);
    expect(bundles.map((b) => b.cardIds)).toEqual([["m1", "c1", "t1", "t2"]]);
    expect(bundles[0]!.counts).toEqual({ memo: 1, compare: 1, table: 2 });
  });

  it("two memos on one cluster make one", () => {
    const cards = [card("m1", "memo", { text: "첫 메모" }), card("t1", "table"), card("m2", "memo", { text: "둘째" })];
    const [bundle] = bundlesOf(cards, [link("m1", "t1"), link("t1", "m2")]).bundles;
    expect(bundle!.memoIds).toEqual(["m1", "m2"]);
    expect(bundle!.name).toBe("첫 메모");
  });

  it("memo with only ai cards is listed without evidence", () => {
    const cards = [card("m1", "memo"), card("s1", "summary"), card("a1", "analyst_view")];
    const { bundles, leftOut } = bundlesOf(cards, [link("m1", "s1"), link("s1", "a1")]);
    expect(bundles).toHaveLength(1);
    expect(bundles[0]!.hasEvidence).toBe(false);
    expect(leftOut).toBe(0);
  });

  it("counts news docs apart from documents", () => {
    const cards = [card("m1", "memo"), card("d1", "doc"), card("n1", "doc", { docId: "news:0123456789abcdef" })];
    const [bundle] = bundlesOf(cards, [link("m1", "d1"), link("m1", "n1")]).bundles;
    expect(bundle!.counts).toEqual({ memo: 1, doc: 1, news: 1 });
  });

  it("leftOut counts cards outside any memo cluster", () => {
    const cards = [card("m1", "memo"), card("t1", "table"), card("t2", "table"), card("d9", "doc"), card("s9", "summary")];
    expect(bundlesOf(cards, [link("m1", "t1"), link("t2", "d9")]).leftOut).toBe(3);
  });

  it("key is the sorted card ids", () => {
    const cards = [card("m1", "memo"), card("t1", "table")];
    expect(bundlesOf(cards, [link("t1", "m1")]).bundles[0]!.key).toBe("m1\nt1");
  });
});

describe("bundleName", () => {
  it("name is cut at forty chars", () => {
    expect(bundleName("  " + "가".repeat(45) + "\n다음 줄")).toBe("가".repeat(40) + "…");
    expect(bundleName("가".repeat(40))).toBe("가".repeat(40));
    expect(bundleName("\n  \n둘째 줄")).toBe("둘째 줄");
    expect(bundleName("   ")).toBe("제목 없는 묶음");
  });

  it("counts emoji as one character", () => {
    expect(bundleName("😀".repeat(41))).toBe("😀".repeat(40) + "…");
  });
});

describe("canCheck", () => {
  it("only_five_can_be_checked", () => {
    const five = ["a", "b", "c", "d", "e"];
    expect(MAX_BUNDLES).toBe(5);
    expect(canCheck(five, "f")).toBe(false);
    expect(canCheck(five, "c")).toBe(true);
    expect(canCheck(five.slice(0, 4), "f")).toBe(true);
  });
});
