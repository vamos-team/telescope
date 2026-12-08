// #628 AI 정리 카드: 근거 바뀜 판정, cite 나누기, 놓을 자리, 고정 예시, 이벤트 반영, AI 태그 토큰 대비
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { bodyBlocks, chartsByClaim, citedSegments, claimSegment, evidenceChanges, evidenceLinkChanges, evidenceOf, evidenceScope, evidenceState, isSummaryEvidenceLink, placeBeside, regenerateSources, nextCite, summarySources, summaryText, titleSize, type SummaryCite } from "../summaryCard";
import { buildLocalSummary, localChartSpec } from "../../local/summaryMock";
import { summaryChartView } from "../summaryChart";
import type { ChartSpec } from "../../local/chartSpec";
import chartNodeSource from "../nodes/SummaryChart.vue?raw";
import partsSource from "../nodes/SummaryParts.vue?raw";
import { applyRemote, type CanvasState } from "../../sync/apply";
import { ADD_TYPES, fromServerEvent, toServerEvent } from "../../sync/protocol";
import { replayEvents, toLocalCard } from "../../sync/snapshot";
import { toSummaryRun } from "../../sync/summary";
import type { Card, Link, SummaryCard, TableCard } from "../../stores/canvas";
import nodeSource from "../nodes/SummaryNode.vue?raw";
import aiMarkSource from "../nodes/AiMark.vue?raw";
import configSource from "../../sync/config.ts?raw";
import appSource from "../../App.vue?raw";
import thumbnailSource from "../canvasThumbnail.ts?raw";
import { computeThumbnailLayout, type PreviewCard } from "../canvasThumbnail";

// vitest는 CSS의 ?raw를 빈 문자열로 주므로 파일로 읽는다
const css = (path: string) => readFileSync(new URL(`../../styles/${path}`, import.meta.url), "utf8");
const primitiveCss = css("tokens/primitive.css"), semanticCss = css("tokens/semantic.css"), canvasCss = css("domains/canvas.css");

const table = (id: string, over: Partial<TableCard> = {}): TableCard =>
  ({ id, kind: "table", tableId: "T1", rows: [1, 2], cols: [0, 1], vcol: 0, edits: {}, sort: null, checked: false, x: 0, y: 0, ...over });
const doc = (id: string): Card => ({ id, kind: "doc", docId: "d1", x: 0, y: 0 });
const summary = (id: string, runId: number | string = 7): SummaryCard => ({ id, kind: "summary", summaryRunId: runId, text: "첫 주장", x: 0, y: 0 });
const link = (id: string, source: string, target: string, memo?: string): Link => ({ id, source, target, memo });
const cites: SummaryCite[] = [{ cite: "[a#r1]", cardId: "a", label: "SKT 감가상각비", source: "공시" }, { cite: "[b#f1]", cardId: "b", source: "IR" }];

describe("근거 스냅샷과 근거 바뀜", () => {
  it("좌표 · 보는 기간 · 만든 경로처럼 내용이 아닌 값이 바뀌면 그대로다", () => {
    const before = evidenceOf(table("a"));
    const moved = table("a", { x: 400, y: 90, vcol: 1, checked: true, sort: { key: 0, desc: true } });
    expect(evidenceOf({ ...moved, createdSource: "stela", cardPlanRunId: 3 })).toEqual(before);
  });

  it("행 · 수정값 · 카드 메모가 바뀌면 바뀐 카드로 센다", () => {
    const run = { evidenceCards: [evidenceOf(table("a")), evidenceOf(doc("b"))] };
    const same = [table("a"), doc("b")];
    expect(evidenceChanges(run, same, ["a", "b"])).toBe(0);
    expect(evidenceChanges(run, [table("a", { rows: [1] }), doc("b")], ["a", "b"])).toBe(1);
    expect(evidenceChanges(run, [table("a", { edits: { "1,0": 5 } }), doc("b")], ["a", "b"])).toBe(1);
    expect(evidenceChanges(run, [table("a"), { ...doc("b"), memo: "다시 확인" }], ["a", "b"])).toBe(1);
  });

  it("지워진 근거, 끊긴 근거 선, 새로 이은 근거도 바뀜이다", () => {
    const run = { evidenceCards: [evidenceOf(table("a")), evidenceOf(doc("b"))] };
    expect(evidenceChanges(run, [table("a")], ["a"])).toBe(1);                         // b 삭제
    expect(evidenceChanges(run, [table("a"), doc("b")], ["a"])).toBe(1);               // b 선 끊김
    expect(evidenceChanges(run, [table("a"), doc("b"), doc("c")], ["a", "b", "c"])).toBe(1);  // c 새로 이음
  });

  it("비교 카드를 근거로 고르면 스냅샷에 함께 오는 원본 표는 선이 없어도 근거로 본다", () => {
    const cmp: Card = { id: "c", kind: "compare", sources: ["a", "a2"], x: 0, y: 0, version: 0 };
    const cards: Card[] = [table("a"), table("a2"), cmp];
    const run = { evidenceCards: cards.map(evidenceOf) };
    expect(evidenceScope(["c"], cards)).toEqual(["c", "a", "a2"]);
    expect(evidenceChanges(run, cards, ["c"])).toBe(0);
    expect(evidenceChanges(run, [table("a", { rows: [9] }), table("a2"), cmp], ["c"])).toBe(1);
    // 로컬 예시도 같은 범위로 스냅샷을 남긴다
    expect(buildLocalSummary([cmp], "정리", null, (id) => id, "l", cards).evidenceCards.map((e) => e.id)).toEqual(["c", "a", "a2"]);
  });

  it("근거 카드 사이의 연결이 생기거나 없어지거나 선 메모가 바뀌면 바뀜이다(정리 카드로 가는 선은 빼고)", () => {
    const cards: Card[] = [table("a"), doc("b"), summary("s")];
    const run = { evidenceCards: [evidenceOf(table("a")), evidenceOf(doc("b"))], evidenceLinks: [{ source: "a", target: "b", memo: "대조" }] };
    const toS = [link("1", "a", "s"), link("2", "b", "s")];
    expect(evidenceLinkChanges(run, cards, [...toS, link("3", "b", "a", "대조")], ["a", "b"])).toBe(0);  // 방향은 가리지 않는다
    expect(evidenceLinkChanges(run, cards, toS, ["a", "b"])).toBe(1);                                    // 없어짐
    expect(evidenceLinkChanges(run, cards, [...toS, link("3", "a", "b", "다시")], ["a", "b"])).toBe(2);  // 메모 바뀜 = 옛 것 없어짐 + 새 것 생김
    expect(evidenceLinkChanges({ evidenceCards: run.evidenceCards }, cards, toS, ["a", "b"])).toBe(0);   // 스냅샷에 연결이 없는 결과
  });

  it("쓰지 못한 카드(skippedCards)는 근거 선이 없어도 그대로지만, 메모가 바뀌거나 지워지면 바뀜이다", () => {
    const run = { evidenceCards: [evidenceOf(table("a")), evidenceOf(doc("n"))], skippedCardIds: ["n"] };
    expect(evidenceChanges(run, [table("a"), doc("n")], ["a"])).toBe(0);
    expect(evidenceChanges(run, [table("a"), { ...doc("n"), memo: "메모 고침" }], ["a"])).toBe(1);
    expect(evidenceChanges(run, [table("a")], ["a"])).toBe(1);
  });

  it("다시 생성의 근거는 이어진 카드와 지난 실행에서 쓰지 못한 카드(남아 있는 것)다", () => {
    const cards: Card[] = [table("a"), doc("n"), summary("s")];
    const links = [link("1", "a", "s")];
    expect(regenerateSources("s", cards, links, { skippedCardIds: ["n", "지워짐", "a"] })).toEqual(["a", "n"]);
    expect(regenerateSources("s", cards, links, null)).toEqual(["a"]);
    // 쓰지 못한 카드와 근거 카드 사이의 연결도 스냅샷과 같은 범위로 견준다
    const run = { evidenceCards: [evidenceOf(table("a")), evidenceOf(doc("n"))], skippedCardIds: ["n"], evidenceLinks: [{ source: "a", target: "n", memo: "참고" }] };
    expect(evidenceLinkChanges(run, cards, [...links, link("2", "a", "n", "참고")], ["a"])).toBe(0);
    expect(evidenceLinkChanges(run, cards, links, ["a"])).toBe(1);
  });

  it("근거 카드는 메모 없는 선으로 이어진 카드이고 다른 정리 카드는 뺀다", () => {
    const cards: Card[] = [table("a"), doc("b"), doc("c"), summary("s"), summary("s2")];
    const links = [link("1", "a", "s"), link("2", "s", "b"), link("3", "c", "s", "참고"), link("4", "s2", "s"), link("5", "a", "b")];
    expect(summarySources("s", cards, links)).toEqual(["a", "b"]);
  });
});

describe("주장 · 본문의 근거 구간", () => {
  const seg = (text: string, cs: SummaryCite[] = []) => ({ parts: [{ text }], cites: cs });

  it("본문은 근거 ID를 지우고 바로 앞 문장을 근거 구간으로 삼는다. 연달아 붙은 근거는 한 구간에 모은다", () => {
    expect(citedSegments("배경 설명이다. 감가상각비가 줄었다 [a#r1] [b#f1]. [참고] 이익은 늘었다 [b#f1].", cites)).toEqual([
      seg("배경 설명이다. "), seg("감가상각비가 줄었다", [cites[0], cites[1]]), seg(". "), seg("[참고] 이익은 늘었다", [cites[1]]), seg(".")]);
    expect(citedSegments("근거 없는 문장 [모르는 것]", cites)).toEqual([seg("근거 없는 문장 [모르는 것]")]);
    expect(citedSegments("[a#r1]", cites)).toEqual([seg("근거", [cites[0]])]);  // 글 없이 근거만 오면 누를 자리를 만든다
  });

  it("주장은 문장 전체가 근거 구간이고 아는 근거만 단다", () => {
    expect(claimSegment({ text: "이익이 늘었다", cites: ["[b#f1]", "[없음]"] }, cites)).toEqual(seg("이익이 늘었다", [cites[1]]));
    expect(claimSegment({ text: "**핵심** 주장", cites: ["[a#r1]"] }, cites)).toEqual({ parts: [{ text: "핵심", style: "bold" }, { text: " 주장" }], cites: [cites[0]] });
  });

  it("누를 때마다 다음 근거로 돌아가며 가고, 캔버스에 없는 근거는 건너뛴다", () => {
    const three: SummaryCite[] = [cites[0], { cite: "[c]", cardId: null }, cites[1]];
    const alive = (c: SummaryCite) => !!c.cardId;
    expect(nextCite(three, alive)).toBe(0);
    expect(nextCite(three, alive, 0)).toBe(2);   // 카드 밖 근거(1)는 건너뜀
    expect(nextCite(three, alive, 2)).toBe(0);   // 끝에서 처음으로
    expect(nextCite([cites[0]], alive, 0)).toBe(0);
    expect(nextCite(three, () => false)).toBe(-1);  // 갈 근거가 없음
    expect(nextCite([], alive)).toBe(-1);
  });

  it("본문의 마크다운 머리 · 목록 · 강조는 기호 없이 구조로 나눈다(문서 보고서와 같은 파서)", () => {
    const blocks = bodyBlocks("## 손익\n\n감가상각비가 **줄었다** [a#r1].\n\n- 이익은 늘었다 [b#f1]\n- 매출은 그대로다\n\n1. 첫째\n2. 둘째", cites);
    expect(blocks.map((b) => b.type)).toEqual(["heading", "paragraph", "list", "list"]);
    expect(blocks[0]).toEqual({ type: "heading", segs: [seg("손익")] });
    expect(blocks[1]).toEqual({ type: "paragraph", segs: [{ parts: [{ text: "감가상각비가 " }, { text: "줄었다", style: "bold" }], cites: [cites[0]] }, seg(".")] });
    expect(blocks[2]).toMatchObject({ ordered: false, items: [{ segs: [seg("이익은 늘었다", [cites[1]])] }, { segs: [seg("매출은 그대로다")] }] });
    expect(blocks[3]).toMatchObject({ ordered: true, items: [{ segs: [seg("첫째")] }, { segs: [seg("둘째")] }] });
    expect(JSON.stringify(blocks.map((b) => ("segs" in b ? b.segs : b.items).map((x) => ("parts" in x ? x.parts : x.segs))))).not.toMatch(/#{2}|\*\*|\[a#r1\]/);
  });

  it("카드 제목은 에이전트 제목, 없으면 첫 주장, 그것도 없으면 본문 첫 문장이고 길면 글자 크기 단계를 낮춘다", () => {
    expect(summaryText({ title: " **SKT 수익성** 정리 ", claims: [{ text: "첫 주장", cites: [] }], body: "" })).toBe("SKT 수익성 정리");
    expect(titleSize("가".repeat(24))).toBe("");
    expect(titleSize("가".repeat(25))).toBe("long");
    expect(titleSize("가".repeat(73))).toBe("xlong");
    expect(summaryText({ claims: [{ text: " 첫 주장 ", cites: [] }], body: "본문" })).toBe("첫 주장");
    // 주장이 없으면 본문에서 근거 ID와 마크다운 머리 기호를 지운 첫 문장(#627 계약 8.1)
    expect(summaryText({ claims: [], body: "## 요약\n\n- 감가상각비가 줄었다 [a#r1]. 이익은 늘었다." })).toBe("요약");
    expect(summaryText({ claims: [], body: "1. 감가상각비가 3.5% 줄었다 [a#r1]. 이익은 늘었다." })).toBe("감가상각비가 3.5% 줄었다.");
    expect(summaryText({ claims: [], body: "" })).toBe("");
    // 500자(코드 포인트)를 넘으면 자른다(canvas.md D32). 이모지처럼 UTF-16 두 칸인 글자를 반으로 가르지 않는다
    expect(summaryText({ claims: [{ text: "가".repeat(500), cites: [] }], body: "" })).toHaveLength(500);
    expect(summaryText({ claims: [{ text: "가".repeat(501), cites: [] }], body: "" })).toBe("가".repeat(500));
    const emoji = summaryText({ claims: [{ text: "😀".repeat(600), cites: [] }], body: "" });
    expect(Array.from(emoji)).toHaveLength(500);
    expect(emoji).toBe("😀".repeat(500));
    expect(Array.from(summaryText({ claims: [], body: "나".repeat(700) }))).toHaveLength(500);
  });
});

describe("정리 카드 안의 차트", () => {
  const pt = (value: number | null) => ({ value, cites: [], publishedDate: "2026-03-18", citesComplete: true });
  const spec = (over: Partial<ChartSpec> = {}): ChartSpec => ({
    specVersion: 1, kind: "perf_combo", chartType: "combo", title: "SKT 매출·영업이익", subtitle: "연결 · 분기", companies: ["SKT"], basis: "consolidated", period: "q",
    unit: "eok", unitLabel: "억원", asOfDate: "2026-03-31", labels: ["2024Q4", "2025Q4"], referenceLines: [], missingCount: 0,
    series: [
      { name: "영업이익", company: "SKT", format: "amount", mark: "bar", axis: "left", highlight: false, points: [pt(3524), pt(4102)] },
      { name: "영업이익률", company: "SKT", format: "percent", mark: "line", axis: "right", highlight: false, points: [pt(8.1), pt(9.4)] },
    ], ...over });

  it("차트는 이어진 주장 가운데 가장 앞선 주장 아래에, 이어진 주장이 없으면 주장 목록 뒤에 둔다", () => {
    const a = { key: "ch1", claimIndexes: [2, 1], spec: spec() }, b = { key: "ch2", claimIndexes: [9], spec: spec() }, c = { key: "ch3", claimIndexes: [1], spec: spec() };
    const { under, rest } = chartsByClaim([a, b, c], 3);
    expect([...under.entries()]).toEqual([[1, [a, c]]]);
    expect(rest).toEqual([b]);
    expect(chartsByClaim(undefined, 3)).toEqual({ under: new Map(), rest: [] });  // 차트가 없으면 아무것도 그리지 않는다
  });

  it("스펙의 값 · 제목 · 단위를 그대로 대시보드 차트 모양으로 바꾼다(숫자를 다시 계산하지 않음)", () => {
    const v = summaryChartView(spec())!;
    expect(v).toMatchObject({ title: "SKT 매출·영업이익 (24.4Q–25.4Q)", sub: "연결 · 분기", unit: "억원 · %", legend: [["영업이익", "--s1"], ["영업이익률", "--s2"]] });
    expect(v.chart).toMatchObject({ type: "combo", labels: ["2024Q4", "2025Q4"], bars: [{ name: "영업이익", v: [3524, 4102] }], lines: [{ name: "영업이익률", v: [8.1, 9.4] }] });
  });

  it("그릴 값이 없거나 지표 타일(kpis)이면 그리지 않는다", () => {
    const empty = spec({ series: spec().series.map((s) => ({ ...s, points: [pt(null), pt(null)] })) });
    expect(summaryChartView(empty)).toBeNull();
    expect(summaryChartView(spec({ kind: "kpis", chartType: "kpis" }))).toBeNull();
    expect(chartNodeSource).toContain('<figure v-if="view"');
    expect(chartNodeSource).toContain("<SvgChart");
  });

  it("서버 응답의 charts를 읽고, 스펙 모양이 아니거나 칸이 없으면 뺀다", () => {
    const base = { id: 9, canvasId: 5, jobId: 1, status: "SUCCEEDED" as const, errorMessage: null, asOfDate: "2026-03-31", instruction: "정리", selectedCardIds: [] };
    const run = toSummaryRun({ ...base, result: { summary: { claims: [{ text: "주장" }], charts: [{ key: "ch1", claimIndexes: [0], spec: spec() }, { key: "ch2", claimIndexes: [0], spec: { specVersion: 2 } }, {}] } } });
    expect(run.charts).toEqual([{ key: "ch1", claimIndexes: [0], spec: spec() }]);
    expect(toSummaryRun({ ...base, result: { summary: { claims: [] } } }).charts).toEqual([]);  // 예전 실행 · 가짜 모드
  });

  it("로컬 예시는 고른 대시보드 카드의 패널로만 억원 차트 하나를 넣고, 없으면 넣지 않는다", () => {
    const dash: Card = { id: "d", kind: "dash", panel: "v2:perf_combo:SKT:y:consolidated:bil", x: 0, y: 0 };
    const withDash = buildLocalSummary([table("a"), dash], "정리", "2026년 1분기", (id) => id, "l1");
    expect(withDash.charts).toHaveLength(1);
    expect(withDash.charts![0]).toMatchObject({ key: "ch1", claimIndexes: [1], spec: { specVersion: 1, kind: "perf_combo", unit: "eok", unitLabel: "억원", companies: ["SKT"], asOfDate: null } });
    expect(summaryChartView(withDash.charts![0].spec)).not.toBeNull();
    expect(buildLocalSummary([table("a"), doc("b")], "정리", null, (id) => id, "l2").charts).toEqual([]);
    expect(localChartSpec("v2:kpis:SKT:y:consolidated:eok", null)).toBeNull();
    expect(localChartSpec("capex", null)).toBeNull();
  });
});

describe("정리 카드 놓을 자리", () => {
  it("근거 묶음의 오른쪽에 놓고, 다른 카드와 겹치면 그 아래로 내린다", () => {
    const src = [{ x: 0, y: 100, width: 400, height: 300 }, { x: 100, y: 500, width: 500, height: 200 }];
    const size = { width: 380, height: 320 };
    expect(placeBeside(src, src, size)).toEqual({ x: 680, y: 100 });
    expect(placeBeside(src, [...src, { x: 700, y: 50, width: 300, height: 200 }], size)).toEqual({ x: 680, y: 290 });
  });
});

describe("로컬 고정 예시와 서버 응답", () => {
  it("고정 예시는 결과 계약 모양이고 근거 링크는 모두 고른 카드를 가리킨다", () => {
    const cards: Card[] = [table("a"), doc("b"), summary("s")];
    const run = buildLocalSummary(cards, " 세 줄로 ", "2026년 1분기", (id) => `카드 ${id}`, "local-1");
    expect(run).toMatchObject({ id: "local-1", instruction: "세 줄로", selectedCardIds: ["a", "b"], skippedCardIds: ["s"], evidenceLinks: [] });
    expect(run.claims.length).toBeGreaterThan(0);
    for (const c of run.claims) expect(c.cites.every((k) => run.cites.some((x) => x.cite === k))).toBe(true);
    expect(run.cites.map((c) => c.cardId)).toEqual(["a", "b"]);
    expect(bodyBlocks(run.body, run.cites).flatMap((b) => (b.type === "list" ? b.items.flatMap((it) => it.segs) : b.segs)).flatMap((x) => x.cites)).toHaveLength(2);
    expect(evidenceChanges(run, cards, ["a", "b"])).toBe(0);
    expect(run.gaps[0]).toContain("고정 예시");
    // 근거 카드끼리 이미 이어져 있으면 그 연결을 스냅샷에 담아, 만들자마자 근거 바뀜이 뜨지 않는다
    const links = [link("1", "a", "b", "대조"), link("2", "a", "s")];
    const linked = buildLocalSummary(cards, "정리", null, (id) => id, "local-2", cards, links);
    expect(linked.evidenceLinks).toEqual([{ source: "a", target: "b", memo: "대조" }]);
    expect(evidenceLinkChanges(linked, cards, links, ["a", "b"])).toBe(0);
  });

  it("서버 응답의 근거 카드 스냅샷을 화면 카드와 같은 기준으로 맞춘다", () => {
    const run = toSummaryRun({ id: 9, canvasId: 5, jobId: 1, status: "SUCCEEDED", errorMessage: null, asOfDate: "2026-03-31", instruction: "정리",
      selectedCardIds: ["a"], evidenceCards: [{ id: "a", kind: "table", x: 30, y: 40, tableId: "T1", rows: [1, 2], cols: [0, 1], vcol: 1, edits: {}, createdSource: "web" }],
      evidenceLinks: [{ source: "a", target: "b", memo: null }],
      result: { summary: { claims: [{ text: "주장", cites: null }], body: null, cites: null }, meta: { skippedCards: [{ cardId: "n", reason: "NEWS_NOT_SUPPORTED" }, {}], warnings: null } } });
    expect(run).toMatchObject({ id: "9", claims: [{ text: "주장", cites: [] }], body: "", gaps: [], cites: [], skippedCardIds: ["n"], evidenceLinks: [{ source: "a", target: "b" }] });
    expect(evidenceChanges(run, [table("a")], ["a"])).toBe(0);
  });
});

describe("정리 카드 이벤트", () => {
  it("add_summary는 카드를 한 장만 만들고 update_summary는 같은 카드의 실행만 바꾼다", () => {
    const s: CanvasState = { cards: [], links: [] };
    const add = fromServerEvent({ type: "add_summary", cardId: "s", summaryRunId: 7, text: "첫 주장", x: 10, y: 20 });
    expect(applyRemote(s, add, "박망", 2, "stela")).toBe(true);
    expect(applyRemote(s, add, "박망")).toBe(false);
    expect(s.cards).toEqual([{ id: "s", kind: "summary", summaryRunId: 7, text: "첫 주장", x: 10, y: 20, createdSource: "stela" }]);
    expect(applyRemote(s, fromServerEvent({ type: "update_summary", cardId: "s", summaryRunId: 8, text: "새 주장" }), "박망")).toBe(true);
    expect(s.cards[0]).toMatchObject({ id: "s", summaryRunId: 8, text: "새 주장", x: 10, y: 20 });
    expect(applyRemote(s, { type: "update_summary", card_id: "없음", summaryRunId: 9, text: "" }, "박망")).toBe(false);
  });

  it("서버로 보낼 때 위치를 싣고, 서버 카드와 되돌리기 재생에서도 정리 카드가 살아난다", () => {
    expect(ADD_TYPES.has("add_summary")).toBe(true);
    expect(toServerEvent({ type: "add_summary", card_id: "s", summaryRunId: 7, text: "첫 주장" }, { x: 1, y: 2 }))
      .toEqual({ type: "add_summary", cardId: "s", summaryRunId: 7, text: "첫 주장", x: 1, y: 2 });
    const card = toLocalCard({ id: "s", kind: "summary", x: 1, y: 2, summaryRunId: 7, text: "첫 주장", createdSource: "stela" }, () => "");
    expect(card).toMatchObject({ kind: "summary", summaryRunId: 7, text: "첫 주장", createdSource: "stela" });
    expect(replayEvents([summary("s")], [])).toEqual([{ type: "add_summary", card_id: "s", summaryRunId: 7, text: "첫 주장" }]);
  });
});

describe("AI 태그 토큰과 표시", () => {
  const hex = (name: string) => new RegExp(`${name}:\\s*(#[0-9A-Fa-f]{6})`).exec(primitiveCss)![1];
  const lum = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)).reduce((a, c, i) => a + c * [0.2126, 0.7152, 0.0722][i], 0);
  const contrast = (a: string, b: string) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  const [light, dark] = [...semanticCss.matchAll(/--card-accent-ai:\s*var\((--p-[a-z0-9-]+)\)/g)].map((m) => hex(m[1]));

  it("밝은 · 어두운 화면 모두 AI 태그의 흰 글자 대비 4.5 이상, 태그 바탕은 카드 바탕과 3 이상", () => {
    expect([light, dark]).toEqual([hex("--p-purple-550"), hex("--p-purple-600")]);
    expect(semanticCss).toMatch(/--card-accent-ai-on:\s*var\(--p-white\)/);
    // 캔버스 카드 바탕: 밝은 화면 흰색, 어두운 화면은 workspace.css가 사이드 패널 면(--wts-sidebar-surface)으로 바꾼다
    const darkCard = [...css("domains/workspace.css").matchAll(/--wts-sidebar-surface:\s*(#[0-9A-Fa-f]{6})/g)].map((m) => m[1])[0];
    expect(darkCard).toBeTruthy();
    for (const [head, cardBg] of [[light, hex("--p-white")], [dark, darkCard]]) {
      expect(contrast(hex("--p-white"), head)).toBeGreaterThanOrEqual(4.5);
      expect(contrast(head, cardBg)).toBeGreaterThanOrEqual(3);
    }
  });

  it("근거 바뀜 알림: 옅은 보라 띠 위의 강조 글자 · 아이콘 대비가 밝은 · 어두운 화면 모두 4.5 이상", () => {
    const [lightText, darkText] = [...semanticCss.matchAll(/--card-accent-ai-text:\s*var\((--p-[a-z0-9-]+)\)/g)].map((m) => hex(m[1]));
    const darkCard = [...css("domains/workspace.css").matchAll(/--wts-sidebar-surface:\s*(#[0-9A-Fa-f]{6})/g)].map((m) => m[1])[0];
    const mix = (a: string, b: string, t: number) => "#" + [1, 3, 5].map((i) => Math.round(parseInt(a.slice(i, i + 2), 16) * t + parseInt(b.slice(i, i + 2), 16) * (1 - t)).toString(16).padStart(2, "0")).join("");
    for (const [text, head, card] of [[lightText, light, hex("--p-white")], [darkText, dark, darkCard]]) {
      expect(contrast(text, mix(head, card, 0.08))).toBeGreaterThanOrEqual(4.5);   // 띠 위 강조 낱말
      expect(contrast(text, mix(head, card, 0.18))).toBeGreaterThanOrEqual(4.5);   // 아이콘 타일 위 아이콘
    }
    const block = canvasCss.slice(canvasCss.indexOf(".card.summary .sm-stale {"), canvasCss.indexOf(".card.summary .docrep-doc {"));
    expect(block).toMatch(/flex-wrap: wrap;/);                          // 좁으면 문구가 줄바꿈되고 버튼이 내려간다
    expect(block).toMatch(/background: color-mix\(in srgb, var\(--card-accent-ai\) 8%, var\(--card-bg\)\)/);
    expect(block).not.toMatch(/border-left|:\s*#[0-9a-fA-F]{3,6}\b|status-warning/);
  });

  it("근거 바뀜 알림은 이름과 닫기 버튼을 갖고, 다시 생성은 기존 흐름을 탄다", () => {
    expect(nodeSource).toContain('<div v-if="showStale" class="sm-stale" role="status" aria-label="근거 바뀜 알림">');
    expect(nodeSource).toContain('<p><b>근거 바뀜</b>');
    expect(nodeSource).toMatch(/class="sm-stale-go" @click="data\.onSummary\?\.\(card\.id\)">다시 생성<\/button>/);
    expect(nodeSource).toMatch(/class="sm-stale-x" aria-label="근거 바뀜 알림 닫기"[^>]*@click="dismissed = staleKey"/);
    expect(nodeSource).toContain("const showStale = computed(() => !!staleText.value && dismissed.value !== staleKey.value);");
  });

  it("닫은 알림은 근거가 다시 바뀌면 다시 보인다: 근거 상태 지문은 내용이 바뀔 때만 달라진다", () => {
    const cards: Card[] = [table("a"), doc("b"), summary("s")];
    const links = [link("1", "a", "s"), link("2", "b", "s")];
    const before = evidenceState(cards, links, ["a", "b"]);
    expect(evidenceState([table("a", { x: 500, y: 9, vcol: 1 }), doc("b"), summary("s")], links, ["a", "b"])).toBe(before);  // 옮기기만 함
    expect(evidenceState([table("a", { rows: [1] }), doc("b"), summary("s")], links, ["a", "b"])).not.toBe(before);          // 내용 바뀜
    expect(evidenceState(cards, [...links, link("3", "a", "b", "대조")], ["a", "b"])).not.toBe(before);                      // 근거 사이 연결
    expect(evidenceState(cards, [links[0]], ["a"])).not.toBe(before);                                                        // 근거 선 끊김
  });

  it("카드 안 차트는 상자(바탕 · 테두리 · 안쪽 여백) 없이 본문 바탕 위에 바로 놓는다", () => {
    const rule = /\.card\.summary \.sm-chart \{([^}]*)\}/.exec(canvasCss)![1];
    expect(rule).toMatch(/padding: 0;/);
    expect(rule).not.toMatch(/background|border/);
    // 다른 곳의 차트 모양(대시보드 카드 .dpanel · svg.dchart)은 건드리지 않는다
    expect(canvasCss).not.toMatch(/\.sm-chart[^{]*\{[^}]*(stroke|fill)/);
  });

  it("근거는 칩으로 달지 않고, 근거 구간에 올리면 연보라로 칠하며 키보드와 낭독기 이름을 갖는다", () => {
    expect(nodeSource + partsSource).not.toMatch(/sm-cite/);
    expect(canvasCss).not.toMatch(/\.sm-cite/);
    expect(partsSource).toMatch(/class="sm-ref"[^>]*role="link" :tabindex="usable\(s\) \? 0 : undefined"/);
    expect(partsSource).toMatch(/:aria-label="`\$\{text\(s\)\} \(\$\{tip\(s, i\)\}\)`" @click="go\(s, i\)" @keydown\.enter\.prevent="go\(s, i\)"/);
    expect(partsSource).toContain("캔버스 카드에 없는 근거라 이동할 수 없습니다");
    expect(partsSource).toContain("근거 카드가 지워져 이동할 수 없습니다");
    expect(canvasCss).toMatch(/\.card\.summary \.sm-ref:is\(:hover, :focus-visible\) \{\s*background: var\(--card-accent-ai-weak\);/);
    expect(semanticCss).toMatch(/--card-accent-ai-weak: color-mix\(in srgb, var\(--card-accent-ai\) 16%, transparent\);/);
    // 연보라로 칠한 글도 읽힌다: 본문 글자색과 칠한 바탕의 대비 4.5 이상(밝은 · 어두운 화면)
    const darkCard = [...css("domains/workspace.css").matchAll(/--wts-sidebar-surface:\s*(#[0-9A-Fa-f]{6})/g)].map((m) => m[1])[0];
    const mix = (a: string, b: string, t: number) => "#" + [1, 3, 5].map((i) => Math.round(parseInt(a.slice(i, i + 2), 16) * t + parseInt(b.slice(i, i + 2), 16) * (1 - t)).toString(16).padStart(2, "0")).join("");
    expect(contrast(hex("--p-gray-800"), mix(light, hex("--p-white"), 0.16))).toBeGreaterThanOrEqual(4.5);
    expect(contrast(hex("--p-dark-100"), mix(dark, darkCard, 0.16))).toBeGreaterThanOrEqual(4.5);
    // 누르면 근거 카드로 가고, 문서 근거는 검토와 같은 방식으로 그 대목을 강조한다
    expect(appSource).toMatch(/function focusEvidence\(cardId: string, cite\?: string\) \{[\s\S]*?focusCard\(cardId\);[\s\S]*?cv\.setDocHighlight\(/);
  });

  it("머리는 색으로 채우지 않고 AI 태그만 토큰으로 칠하며 왼쪽 색 띠를 두지 않는다", () => {
    const block = canvasCss.slice(canvasCss.indexOf("Card Kind 6"), canvasCss.indexOf("Card Kind 5: Memo Card"));
    // 머리는 다른 카드와 같은 기본 머리다(색으로 채우지 않음). AI 표시는 제목 앞 태그 하나
    expect(block).not.toMatch(/\.card\.summary > header(,| \{)[^}]*background/s);
    expect(block).toMatch(/\.card\.summary > header \.co \{[^}]*background: var\(--card-accent-ai\);\s*color: var\(--card-accent-ai-on\);/s);
    expect(block).not.toMatch(/border-left|border-inline-start/);
    // 제목은 말줄임 없이 줄바꿈해 다 보인다
    expect(block).toMatch(/\.card\.summary > header \.t b \{[^}]*white-space: normal;[^}]*text-overflow: clip;/s);
    expect(block).not.toMatch(/:\s*#[0-9a-fA-F]{3,6}\b/);  // 색은 토큰으로만
  });

  it("카드 머리는 AI 태그와 제목을 두고, 스텔라 그림과 v-html은 쓰지 않는다(stella 출처 표시는 AiMark 그대로)", () => {
    // AI 카드임은 제목 앞 AI 태그와 접근 이름(AI 정리 카드)으로 알린다
    expect(nodeSource).toContain('<span class="co" aria-hidden="true">AI</span>');
    expect(nodeSource).toContain('aria-label="AI 정리 카드"');
    expect(nodeSource).toContain('class="docrep-doc card-view"');
    expect(nodeSource).not.toMatch(/stella\.png|v-html/);
    expect(aiMarkSource).toContain(`card.createdSource === 'stela'`);
    expect(aiMarkSource).not.toContain("summary");
  });

  it("근거 선은 사용자 근거 선과 같은 실선이다: 정리 카드용 점선(src) 분기를 두지 않는다", () => {
    // 모양은 같지만 다시 잇기는 막는다: 정리 카드와 다른 종류 카드를 잇는 메모 없는 선만 근거 선이다
    const cards: Card[] = [table("a"), doc("b"), summary("s"), summary("s2")];
    const kindOf = (id: string) => cards.find((c) => c.id === id)?.kind;
    const is = (source: string, target: string, memo?: string) => isSummaryEvidenceLink({ source, target, memo }, kindOf);
    expect([is("a", "s"), is("s", "b"), is("a", "s", "참고"), is("s2", "s"), is("a", "b"), is("a", "없음")]).toEqual([true, true, false, false, false, false]);
    expect(appSource).toMatch(/const summaryEvidence = isSummaryEvidenceLink\(l,/);
    expect(appSource).toMatch(/updatable: !summaryEvidence && !cv\.readOnly/);
    expect(appSource).not.toMatch(/summaryEvidence[^\n]*class: "src"|selectable: false[^\n]*summaryEvidence/);
    expect(thumbnailSource).not.toContain("isSummaryEvidenceLink");
    // 점선(class "src")은 비교 원본과 대시보드 산출 근거 선 두 곳에만 남는다
    expect(appSource.match(/class: "src"/g)).toHaveLength(2);
    const kinds = (cards: PreviewCard[], links: { id: string; source: string; target: string }[]) => computeThumbnailLayout({ cards, links })!.edges.map((e) => e.kind);
    expect(kinds([{ id: "a", kind: "table", x: 0, y: 0 }, { id: "s", kind: "summary", x: 600, y: 0 }], [{ id: "1", source: "a", target: "s" }])).toEqual(["link"]);
  });

  it("버튼은 늘 보이고, 실행 여부는 SUMMARY_ENABLED 한 곳에서 정해 준비 중이면 안내만 한다", () => {
    expect(configSource).toMatch(/export const SUMMARY_ENABLED: boolean = SYNC_MODE === "local" \|\| SUMMARY_SYNC_MODE === "server";/);
    expect(appSource).toMatch(/<button v-if="pickedEvidence\.length"[^>]*@click="openSummary\(pickedEvidence\)">AI 정리<\/button>/);
    expect(appSource).toMatch(/if \(!SUMMARY_ENABLED\) \{ showPromptResult\(\{ summary: "AI 정리는 준비 중입니다/);
  });
});
