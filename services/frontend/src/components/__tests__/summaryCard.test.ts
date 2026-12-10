// #628 AI 요약 카드(#660 주장 없음): 근거 바뀜 판정, cite 나누기, 놓을 자리, 고정 예시, 이벤트 반영, AI 카드 표시(노란 글로우 · 스텔라 그림)
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { bodyBlocks, citedSegments, insightView, factParts, citeGroups, citeMdLinks, shortCiteName, paragraphHeading, placeInsights, splitFacts, summaryParagraphs, evidenceChanges, evidenceLinkChanges, evidenceOf, evidenceScope, isSummaryEvidenceLink, placeBeside, regenerateSources, nextCite, summarySources, summaryText, titleSize, type SummaryCite } from "../summaryCard";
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
import chipsSource from "../nodes/SummaryCiteChips.vue?raw";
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
    expect(buildLocalSummary([cmp], null, (id) => id, "l", cards).evidenceCards.map((e) => e.id)).toEqual(["c", "a", "a2"]);
  });

  it("근거 카드 사이의 연결이 생기거나 없어지거나 선 메모가 바뀌면 바뀜이다(요약 카드로 가는 선은 빼고)", () => {
    const cards: Card[] = [table("a"), doc("b"), summary("s")];
    const run = { evidenceCards: [evidenceOf(table("a")), evidenceOf(doc("b"))], evidenceLinks: [{ source: "a", target: "b", memo: "대조" }] };
    const toS = [link("1", "a", "s"), link("2", "b", "s")];
    expect(evidenceLinkChanges(run, cards, [...toS, link("3", "b", "a", "대조")], ["a", "b"])).toBe(0);  // 방향은 가리지 않는다
    expect(evidenceLinkChanges(run, cards, toS, ["a", "b"])).toBe(1);                                    // 없어짐
    expect(evidenceLinkChanges(run, cards, [...toS, link("3", "a", "b", "다시")], ["a", "b"])).toBe(1);  // 메모 바뀜: 같은 연결이므로 한 번만 센다
    expect(evidenceLinkChanges(run, cards, [...toS, link("3", "b", "a", "다시")], ["a", "b"])).toBe(1);  // 방향이 달라도 같은 연결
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

  it("근거 카드는 메모 없는 선으로 이어진 카드이고 다른 AI 카드(요약 · 애널리스트 의견)는 뺀다", () => {
    const av: Card = { id: "v", kind: "analyst_view", analystViewRunId: 3, text: "의견", x: 0, y: 0 };
    const cards: Card[] = [table("a"), doc("b"), doc("c"), summary("s"), summary("s2"), av];
    const links = [link("1", "a", "s"), link("2", "s", "b"), link("3", "c", "s", "참고"), link("4", "s2", "s"), link("5", "a", "b"), link("6", "v", "s")];
    expect(summarySources("s", cards, links)).toEqual(["a", "b"]);
    expect(summarySources("v", cards, [...links, link("7", "a", "v")])).toEqual(["a"]);
  });
});

describe("본문의 근거 구간", () => {
  const seg = (text: string, cs: SummaryCite[] = []) => ({ parts: [{ text }], cites: cs });

  it("본문은 근거 ID를 지우고 바로 앞 문장을 근거 구간으로 삼는다. 연달아 붙은 근거는 한 구간에 모은다", () => {
    expect(citedSegments("배경 설명이다. 감가상각비가 줄었다 [a#r1] [b#f1]. [참고] 이익은 늘었다 [b#f1].", cites)).toEqual([
      seg("배경 설명이다. "), seg("감가상각비가 줄었다", [cites[0], cites[1]]), seg(". "), seg("[참고] 이익은 늘었다", [cites[1]]), seg(".")]);
    expect(citedSegments("근거 없는 문장 [모르는 것]", cites)).toEqual([seg("근거 없는 문장 [모르는 것]")]);
    expect(citedSegments("[a#r1]", cites)).toEqual([seg("근거", [cites[0]])]);  // 글 없이 근거만 오면 누를 자리를 만든다
  });

  it("주장이 있던 예전 결과(schemaVersion 1)는 legacy로 표시하고, 본문이 비었을 때만 주장 문장을 근거가 달린 본문 문단으로 옮긴다", () => {
    const base = { id: 9, canvasId: 5, jobId: 1, status: "SUCCEEDED" as const, errorMessage: null, asOfDate: "2026-03-31", instruction: "예전 지시", selectedCardIds: [] };
    const claims = [{ text: "이익이 늘었다", cites: ["[b#f1]"] }, { text: "**핵심** 주장", cites: null }];
    const empty = toSummaryRun({ ...base, result: { summary: { claims, body: "", cites } } });
    expect(empty).toMatchObject({ legacy: true, body: "이익이 늘었다 [b#f1]\n\n**핵심** 주장" });
    expect(bodyBlocks(empty.body, cites)[0]).toEqual({ type: "paragraph", segs: [seg("이익이 늘었다", [cites[1]])] });
    expect(toSummaryRun({ ...base, result: { summary: { claims, body: "본문 [a#r1].", cites } } })).toMatchObject({ legacy: true, body: "본문 [a#r1]." });
    expect(toSummaryRun({ ...base, result: { schemaVersion: 2, summary: { body: "본문", cites } } }).legacy).toBe(false);
    // schemaVersion이 오면 그것을 따른다(주장이 없어도 1이면 예전 형식, 주장이 남아 있어도 2면 새 형식)
    expect(toSummaryRun({ ...base, result: { schemaVersion: 1, summary: { body: "본문", cites } } }).legacy).toBe(true);
    expect(toSummaryRun({ ...base, result: { schemaVersion: 2, summary: { claims, body: "본문", cites } } }).legacy).toBe(false);
    expect(toSummaryRun({ ...base, result: { schemaVersion: 2, summary: { body: "본문", cites } } })).not.toHaveProperty("instruction");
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

  it("카드 제목은 에이전트 제목, 없으면 본문 첫 문장이고 길면 글자 크기 단계를 낮춘다", () => {
    expect(summaryText({ title: " **SKT 수익성** 요약 ", body: "본문" })).toBe("SKT 수익성 요약");
    expect(titleSize("가".repeat(24))).toBe("");
    expect(titleSize("가".repeat(25))).toBe("long");
    expect(titleSize("가".repeat(73))).toBe("xlong");
    // 제목이 없으면 본문에서 근거 ID와 마크다운 머리 기호를 지운 첫 문장(#627 계약 8.1)
    expect(summaryText({ body: "## 요약\n\n- 감가상각비가 줄었다 [a#r1]. 이익은 늘었다." })).toBe("요약");
    expect(summaryText({ body: "1. 감가상각비가 3.5% 줄었다 [a#r1]. 이익은 늘었다." })).toBe("감가상각비가 3.5% 줄었다.");
    expect(summaryText({ body: "" })).toBe("");
    // 500자(코드 포인트)를 넘으면 자른다(canvas.md D32). 이모지처럼 UTF-16 두 칸인 글자를 반으로 가르지 않는다
    expect(summaryText({ title: "가".repeat(500), body: "" })).toHaveLength(500);
    expect(summaryText({ title: "가".repeat(501), body: "" })).toBe("가".repeat(500));
    const emoji = summaryText({ title: "😀".repeat(600), body: "" });
    expect(Array.from(emoji)).toHaveLength(500);
    expect(emoji).toBe("😀".repeat(500));
    expect(Array.from(summaryText({ body: "나".repeat(700) }))).toHaveLength(500);
  });
});

describe("요약 카드 안의 차트", () => {
  const pt = (value: number | null) => ({ value, cites: [], publishedDate: "2026-03-18", citesComplete: true });
  const spec = (over: Partial<ChartSpec> = {}): ChartSpec => ({
    specVersion: 1, kind: "perf_combo", chartType: "combo", title: "SKT 매출·영업이익", subtitle: "연결 · 분기", companies: ["SKT"], basis: "consolidated", period: "q",
    unit: "eok", unitLabel: "억원", asOfDate: "2026-03-31", labels: ["2024Q4", "2025Q4"], referenceLines: [], missingCount: 0,
    series: [
      { name: "영업이익", company: "SKT", format: "amount", mark: "bar", axis: "left", highlight: false, points: [pt(3524), pt(4102)] },
      { name: "영업이익률", company: "SKT", format: "percent", mark: "line", axis: "right", highlight: false, points: [pt(8.1), pt(9.4)] },
    ], ...over });

  it("차트는 본문 뒤에 순서대로 그리고 주장 구역은 없다(#660)", () => {
    expect(nodeSource).toContain('<SummaryChart v-for="c in run.charts ?? []" :key="c.key" :spec="c.spec" />');
    expect(nodeSource).not.toMatch(/<h3>주장<\/h3>|chartsByClaim|claimSegment/);
    expect(nodeSource.indexOf("<SummaryChart v-for")).toBeGreaterThan(nodeSource.indexOf('v-for="(b, i) in body"'));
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
    const base = { id: 9, canvasId: 5, jobId: 1, status: "SUCCEEDED" as const, errorMessage: null, asOfDate: "2026-03-31", selectedCardIds: [] };
    const run = toSummaryRun({ ...base, result: { schemaVersion: 2, summary: { charts: [{ key: "ch1", spec: spec() }, { key: "ch2", spec: { specVersion: 2 } }, {}] } } });
    expect(run.charts).toEqual([{ key: "ch1", spec: spec() }]);
    expect(toSummaryRun({ ...base, result: { summary: {} } }).charts).toEqual([]);  // 가짜 모드
  });

  it("로컬 예시는 고른 대시보드 카드의 패널로만 억원 차트 하나를 넣고, 없으면 넣지 않는다", () => {
    const dash: Card = { id: "d", kind: "dash", panel: "v2:perf_combo:SKT:y:consolidated:bil", x: 0, y: 0 };
    const withDash = buildLocalSummary([table("a"), dash], "2026년 1분기", (id) => id, "l1");
    expect(withDash.charts).toHaveLength(1);
    expect(withDash.charts![0]).toMatchObject({ key: "ch1", spec: { specVersion: 1, kind: "perf_combo", unit: "eok", unitLabel: "억원", companies: ["SKT"], asOfDate: null } });
    expect(summaryChartView(withDash.charts![0].spec)).not.toBeNull();
    expect(buildLocalSummary([table("a"), doc("b")], null, (id) => id, "l2").charts).toEqual([]);
    expect(localChartSpec("v2:kpis:SKT:y:consolidated:eok", null)).toBeNull();
    expect(localChartSpec("capex", null)).toBeNull();
  });
});

describe("AI 카드 놓을 자리", () => {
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
    const run = buildLocalSummary(cards, "2026년 1분기", (id) => `카드 ${id}`, "local-1");
    expect(run).toMatchObject({ id: "local-1", selectedCardIds: ["a", "b"], skippedCardIds: ["s"], evidenceLinks: [] });
    expect(run).not.toHaveProperty("instruction");
    expect(run).not.toHaveProperty("claims");
    expect(run.cites.map((c) => c.cardId)).toEqual(["a", "b"]);
    expect(bodyBlocks(run.body, run.cites).flatMap((b) => (b.type === "list" ? b.items.flatMap((it) => it.segs) : b.segs)).flatMap((x) => x.cites)).toHaveLength(2);
    expect(evidenceChanges(run, cards, ["a", "b"])).toBe(0);
    expect(run.gaps[0]).toContain("고정 예시");
    // 근거 카드끼리 이미 이어져 있으면 그 연결을 스냅샷에 담아, 만들자마자 근거 바뀜이 뜨지 않는다
    const links = [link("1", "a", "b", "대조"), link("2", "a", "s")];
    const linked = buildLocalSummary(cards, null, (id) => id, "local-2", cards, links);
    expect(linked.evidenceLinks).toEqual([{ source: "a", target: "b", memo: "대조" }]);
    expect(evidenceLinkChanges(linked, cards, links, ["a", "b"])).toBe(0);
  });

  it("서버 응답의 근거 카드 스냅샷을 화면 카드와 같은 기준으로 맞춘다", () => {
    const run = toSummaryRun({ id: 9, canvasId: 5, jobId: 1, status: "SUCCEEDED", errorMessage: null, asOfDate: "2026-03-31", instruction: "예전 지시",
      selectedCardIds: ["a"], evidenceCards: [{ id: "a", kind: "table", x: 30, y: 40, tableId: "T1", rows: [1, 2], cols: [0, 1], vcol: 1, edits: {}, createdSource: "web" }],
      evidenceLinks: [{ source: "a", target: "b", memo: null }],
      result: { summary: { claims: [{ text: "주장", cites: null }], body: null, cites: null }, meta: { skippedCards: [{ cardId: "n", reason: "NEWS_NOT_SUPPORTED" }, {}], warnings: null } } });
    expect(run).toMatchObject({ id: "9", legacy: true, body: "주장", gaps: [], cites: [], skippedCardIds: ["n"], evidenceLinks: [{ source: "a", target: "b" }] });
    expect(evidenceChanges(run, [table("a")], ["a"])).toBe(0);
  });
});

describe("요약 카드 이벤트", () => {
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

  it("서버로 보낼 때 위치를 싣고, 서버 카드와 되돌리기 재생에서도 요약 카드가 살아난다", () => {
    expect(ADD_TYPES.has("add_summary")).toBe(true);
    expect(toServerEvent({ type: "add_summary", card_id: "s", summaryRunId: 7, text: "첫 주장" }, { x: 1, y: 2 }))
      .toEqual({ type: "add_summary", cardId: "s", summaryRunId: 7, text: "첫 주장", x: 1, y: 2 });
    const card = toLocalCard({ id: "s", kind: "summary", x: 1, y: 2, summaryRunId: 7, text: "첫 주장", createdSource: "stela" }, () => "");
    expect(card).toMatchObject({ kind: "summary", summaryRunId: 7, text: "첫 주장", createdSource: "stela" });
    expect(replayEvents([summary("s")], [])).toEqual([{ type: "add_summary", card_id: "s", summaryRunId: 7, text: "첫 주장" }]);
  });
});

describe("AI 카드 표시와 토큰", () => {
  const hex = (name: string) => new RegExp(`${name}:\\s*(#[0-9A-Fa-f]{6})`).exec(primitiveCss)![1];
  const lum = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)).reduce((a, c, i) => a + c * [0.2126, 0.7152, 0.0722][i], 0);
  const contrast = (a: string, b: string) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  const [light, dark] = [...semanticCss.matchAll(/--card-accent-ai:\s*var\((--p-[a-z0-9-]+)\)/g)].map((m) => hex(m[1]));

  it("방금 만든 AI 카드의 노란 글로우는 토큰 색이고 투명도만 바꾼다", () => {
    expect([light, dark]).toEqual([hex("--p-purple-550"), hex("--p-purple-600")]);
    const glow = [...semanticCss.matchAll(/--card-accent-ai-glow:\s*var\((--p-[a-z0-9-]+)\)/g)].map((m) => m[1]);
    expect(glow).toEqual(["--p-amber-450", "--p-amber-300"]);  // 밝은 · 어두운 화면
    expect(semanticCss).not.toMatch(/--card-accent-ai-on/);     // 머리 색 · 태그를 없애 쓰이지 않는 토큰
    const rule = /\.sm-glow ~ \.card:is\(\.summary, \.analyst\) \{([^}]*)\}/.exec(canvasCss)![1];
    expect(rule).toMatch(/border-color: color-mix\(in srgb, var\(--card-accent-ai-glow\) 38%, var\(--card-border\)\);/);
    const glowRule = /\n\.sm-glow \{([^}]*)\}/.exec(canvasCss)![1];
    expect(glowRule).toMatch(/box-shadow:[^;]*var\(--card-accent-ai-glow\) 14%[^;]*var\(--card-accent-ai-glow\) 24%/s);
    expect(glowRule).toMatch(/pointer-events: none;\s*animation: sm-glow-breathe 3s ease-in-out infinite;/);
    expect(/@keyframes sm-glow-breathe \{([\s\S]*?)\n\}/.exec(canvasCss)![1].replace(/opacity: [\d.]+;/g, "")).not.toMatch(/[a-z-]+:\s/);  // opacity만 바꾼다
  });

  it("다시 생성은 카드 맨 아래 회색 아이콘 하나다: 근거가 바뀌었거나 예전 형식일 때만 켜지고 보라색을 쓰지 않는다", () => {
    expect(nodeSource).not.toMatch(/sm-stale|act-btn|>다시 생성</);
    expect(canvasCss).not.toMatch(/\.sm-stale/);
    expect(nodeSource).toMatch(/class="sm-regen nodrag" :class="\{ on: canRegen \}" :aria-disabled="canRegen \? undefined : 'true'"/);
    expect(nodeSource).toContain("const canRegen = computed(() => !!staleText.value || !!run.value?.legacy);");
    expect(nodeSource).toMatch(/:title="regenTip" :aria-label="regenTip" @click="regenerate"/);
    expect(nodeSource).toContain('"예전 형식의 요약이에요 · 다시 생성" : "근거가 바뀌면 다시 생성할 수 있어요"');
    // 꺼져 있을 때는 눌러도 다시 생성 흐름을 타지 않는다
    expect(nodeSource).toContain("function regenerate() { if (canRegen.value && card.value) props.data.onRegenerate?.(card.value.id); }");
    const rules = canvasCss.slice(canvasCss.indexOf(".card:is(.summary, .analyst) .sm-regen {"), canvasCss.indexOf("/* 애널리스트 Agent 결과 칸(#658"));
    expect(rules).not.toMatch(/card-accent-ai|brand-primary|:\s*#[0-9a-fA-F]{3,6}\b/);
    expect(rules).toMatch(/\.sm-regen\.on:hover \{[^}]*color: var\(--text-strong\);/s);
    // 근거 글의 포커스 외곽선(AI 보라 선)은 카드 바탕과 3:1 이상
    const [lightText, darkText] = [...semanticCss.matchAll(/--card-accent-ai-text:\s*var\((--p-[a-z0-9-]+)\)/g)].map((m) => hex(m[1]));
    const darkCard = [...css("domains/workspace.css").matchAll(/--wts-sidebar-surface:\s*(#[0-9A-Fa-f]{6})/g)].map((m) => m[1])[0];
    expect(contrast(lightText, hex("--p-white"))).toBeGreaterThanOrEqual(3);
    expect(contrast(darkText, darkCard)).toBeGreaterThanOrEqual(3);
  });

  it("근거는 칩으로 달지 않고, 근거 구간에 올리면 연보라로 칠하며 키보드와 낭독기 이름을 갖는다", () => {
    expect(nodeSource + partsSource).not.toMatch(/sm-cite/);
    expect(canvasCss).not.toMatch(/\.sm-cite/);
    expect(partsSource).toMatch(/class="sm-ref"[^>]*role="link" :tabindex="usable\(s\) \? 0 : undefined"/);
    expect(partsSource).toMatch(/:aria-label="`\$\{text\(s\)\} \(\$\{tip\(s, i\)\}\)`" @click="go\(s, i\)" @keydown\.enter\.prevent="go\(s, i\)"/);
    expect(partsSource).toContain("캔버스 카드에 없는 근거라 이동할 수 없습니다");
    expect(partsSource).toContain("근거 카드가 지워져 이동할 수 없습니다");
    expect(canvasCss).toMatch(/\.card:is\(\.summary, \.analyst\) \.sm-ref:is\(:hover, :focus-visible\) \{\s*background: var\(--card-accent-ai-weak\);/);
    expect(semanticCss).toMatch(/--card-accent-ai-weak: color-mix\(in srgb, var\(--card-accent-ai\) 16%, transparent\);/);
    // 연보라로 칠한 글도 읽힌다: 본문 글자색과 칠한 바탕의 대비 4.5 이상(밝은 · 어두운 화면)
    const darkCard = [...css("domains/workspace.css").matchAll(/--wts-sidebar-surface:\s*(#[0-9A-Fa-f]{6})/g)].map((m) => m[1])[0];
    const mix = (a: string, b: string, t: number) => "#" + [1, 3, 5].map((i) => Math.round(parseInt(a.slice(i, i + 2), 16) * t + parseInt(b.slice(i, i + 2), 16) * (1 - t)).toString(16).padStart(2, "0")).join("");
    expect(contrast(hex("--p-gray-800"), mix(light, hex("--p-white"), 0.16))).toBeGreaterThanOrEqual(4.5);
    expect(contrast(hex("--p-dark-100"), mix(dark, darkCard, 0.16))).toBeGreaterThanOrEqual(4.5);
    // 누르면 근거 카드로 가고, 문서 근거는 검토와 같은 방식으로 그 대목을 강조한다
    expect(appSource).toMatch(/function focusEvidence\(cardId: string, cite\?: string\) \{[\s\S]*?focusCard\(cardId\);[\s\S]*?cv\.setDocHighlight\(/);
  });

  it("머리는 다른 카드와 같다: 색으로 채우지 않고 태그 · 왼쪽 색 띠를 두지 않는다", () => {
    const block = canvasCss.slice(canvasCss.indexOf("Card Kind 6"), canvasCss.indexOf("Card Kind 5: Memo Card"));
    expect(block).not.toMatch(/\.card:is\(\.summary, \.analyst\) > header(,| \{)[^}]*background/s);
    expect(block).not.toMatch(/header \.co\b|border-left|border-inline-start/);
    // 제목은 말줄임 없이 줄바꿈해 다 보인다
    expect(block).toMatch(/\.card:is\(\.summary, \.analyst\) > header \.t b \{[^}]*white-space: normal;[^}]*text-overflow: clip;/s);
    expect(block).not.toMatch(/:\s*#[0-9a-fA-F]{3,6}\b/);  // 색은 토큰으로만
  });

  it("카드 밖 오른쪽 위에 스텔라 그림을 하나 붙이고, 누가 올렸는지는 문구로 가린다", () => {
    expect(nodeSource).not.toMatch(/class="co"|stella\.png|v-html/);
    expect(nodeSource).toContain('aria-label="AI 요약 카드"');
    expect(nodeSource).toContain('class="docrep-doc card-view"');
    expect(nodeSource).toContain('<CardChrome v-if="card" :id="card.id" :card="card"');  // AiMark는 CardChrome이 그린다
    // AI 카드(요약 · 애널리스트 의견)는 늘(화면 · stella), 다른 카드는 stella가 만들었을 때만
    expect(aiMarkSource).toContain('const AI_TIP: Record<string, string> = { summary: "AI가 요약한 카드", analyst_view: "애널리스트 Agent가 추정한 카드" };');
    expect(aiMarkSource).toContain('? (props.card.createdSource === "stela" ? `${AI_TIP[props.card.kind]} · stella가 만듦` : AI_TIP[props.card.kind])');
    expect(aiMarkSource).toContain(': props.card.createdSource === "stela" ? "stella가 만든 카드" : "");');
    expect(aiMarkSource).toContain('<span v-if="tip" class="aimark" :data-tip="tip">');
  });

  it("근거 선은 사용자 근거 선과 같은 실선이다: AI 카드용 점선(src) 분기를 두지 않는다", () => {
    // 모양은 같지만 다시 잇기는 막는다: AI 카드와 AI 카드가 아닌 카드를 잇는 메모 없는 선만 근거 선이다
    const cards: Card[] = [table("a"), doc("b"), summary("s"), summary("s2"), { id: "v", kind: "analyst_view", analystViewRunId: 1, text: "", x: 0, y: 0 }];
    const kindOf = (id: string) => cards.find((c) => c.id === id)?.kind;
    const is = (source: string, target: string, memo?: string) => isSummaryEvidenceLink({ source, target, memo }, kindOf);
    expect([is("a", "s"), is("s", "b"), is("a", "s", "참고"), is("s2", "s"), is("a", "b"), is("a", "없음"), is("b", "v"), is("v", "s")]).toEqual([true, true, false, false, false, false, true, false]);
    expect(appSource).toMatch(/const summaryEvidence = isSummaryEvidenceLink\(l,/);
    expect(appSource).toMatch(/updatable: !summaryEvidence && !cv\.readOnly/);
    expect(appSource).not.toMatch(/summaryEvidence[^\n]*class: "src"|selectable: false[^\n]*summaryEvidence/);
    expect(thumbnailSource).not.toContain("isSummaryEvidenceLink");
    // 점선(class "src")은 비교 원본과 대시보드 산출 근거 선 두 곳에만 남는다
    expect(appSource.match(/class: "src"/g)).toHaveLength(2);
    const kinds = (cards: PreviewCard[], links: { id: string; source: string; target: string }[]) => computeThumbnailLayout({ cards, links })!.edges.map((e) => e.kind);
    expect(kinds([{ id: "a", kind: "table", x: 0, y: 0 }, { id: "s", kind: "summary", x: 600, y: 0 }], [{ id: "1", source: "a", target: "s" }])).toEqual(["link"]);
  });

  it("AI 요약 · 애널리스트 Agent 실행 여부는 각각 한 곳에서 정하고, 준비 중이면 버튼이 비활성이며 툴팁으로 알린다", () => {
    expect(configSource).toMatch(/export const SUMMARY_ENABLED: boolean = SYNC_MODE === "local" \|\| SUMMARY_SYNC_MODE === "server";/);
    expect(configSource).toMatch(/export const ANALYST_VIEW_ENABLED: boolean = SYNC_MODE === "local" \|\| ANALYST_VIEW_SYNC_MODE === "server";/);
    expect(appSource).toContain('summary: !SUMMARY_ENABLED ? "AI 요약은 준비 중이에요"');
    expect(appSource).toContain('analyst: !ANALYST_VIEW_ENABLED ? "애널리스트 Agent는 준비 중이에요"');
    // 비활성 버튼은 눌러도 실행하지 않는다(실행 함수도 한 번 더 막는다. 다시 생성은 고른 카드와 상관없다)
    expect(appSource).toContain('if (!rg && agentActions.value[kind === "summary" ? "summary" : "analyst"]) return;');
  });
});

describe("AI 해석(#713, 결과 v3)", () => {
  const res = (summaryPart: object, schemaVersion = 3) => toSummaryRun({
    id: 1, canvasId: 1, jobId: 1, status: "COMPLETED", errorMessage: null, asOfDate: null, selectedCardIds: [],
    result: { schemaVersion, summary: { body: "본문", ...summaryPart } },
  });

  it("v3의 insights를 읽고, 글이 빈 항목은 뺀다", () => {
    const run = res({ insights: [{ key: "in1", text: "해석 [a#r1].", cites: ["[a#r1]"] }, { key: "in2", text: " " }] });
    expect(run.insights).toEqual([{ key: "in1", text: "해석 [a#r1].", cites: ["[a#r1]"] }]);
    expect(run.legacy).toBe(false);
  });

  it("칸이 없는 v2 결과는 undefined(구역 없음), 빈 배열은 빈 배열(해석 없음)", () => {
    expect(res({}, 2).insights).toBeUndefined();
    expect(res({ insights: [] }).insights).toEqual([]);
    expect(placeInsights(summaryParagraphs("본문", []), res({}, 2).insights ?? []).rest).toEqual([]);
    expect(nodeSource).toContain('v-if="run.insights && !run.insights.length"');
  });

  it("글에서 근거 ID를 지우고, 칩은 근거 카드마다 하나에 모은다", () => {
    const list: SummaryCite[] = [...cites, { cite: "[a#r2]", cardId: "a", label: "SKT 영업이익", source: "공시" }];
    const v = insightView({ key: "in1", text: "감가상각비가 줄었다 [a#r1] [a#r2]. 이익은 [연결] 기준으로 늘었다 [b#f1].", cites: ["[a#r1]", "[a#r2]", "[b#f1]"] }, list);
    expect(v.parts.map((p) => p.text).join("")).toBe("감가상각비가 줄었다. 이익은 [연결] 기준으로 늘었다.");
    expect(v.chips.map((g) => g.map((c) => c.cite))).toEqual([["[a#r1]", "[a#r2]"], ["[b#f1]"]]);
  });

  it("로컬 예시에는 고른 카드를 근거로 한 해석이 있고, 근거가 없으면 비어 있다", () => {
    const run = buildLocalSummary([table("a"), doc("b")], null, (id) => id, "l");
    expect(run.insights).toHaveLength(2);
    expect(insightView(run.insights![0], run.cites).chips.map((g) => g[0].cardId)).toEqual(["a", "b"]);
    expect(buildLocalSummary([], null, (id) => id, "l").insights).toEqual([]);
  });
});

describe("AI 해석을 본문 문단 아래에 놓기(#713)", () => {
  const list: SummaryCite[] = ["a", "b", "c", "d"].map((k) => ({ cite: `[${k}]`, cardId: k }));
  const blocks = summaryParagraphs("첫 문단이다 [a] [b].\n\n둘째 문단이다 [b] [c].\n\n- 목록이다 [c].", list);
  const ins = (key: string, ...ids: string[]) => ({ key, text: "해석", cites: ids.map((k) => `[${k}]`) });
  const keys = (r: ReturnType<typeof placeInsights>) => [r.under.map((u) => u.map((x) => x.key)), r.rest.map((x) => x.key)];

  it("근거가 가장 많이 겹치는 문단 아래에 둔다", () => {
    expect(keys(placeInsights(blocks, [ins("x", "a", "b", "c")]))).toEqual([[[], ["x"], []], []]);
    expect(keys(placeInsights(blocks, [ins("x", "a")]))).toEqual([[["x"], [], []], []]);
  });

  it("겹친 수가 같으면 뒤 문단(목록 포함)에 둔다", () => {
    expect(keys(placeInsights(blocks, [ins("x", "b")]))).toEqual([[[], ["x"], []], []]);
    expect(keys(placeInsights(blocks, [ins("x", "c")]))).toEqual([[[], [], ["x"]], []]);
  });

  it("겹치는 문단이 없으면 rest, 본문이 없어도 rest", () => {
    expect(keys(placeInsights(blocks, [ins("x", "d"), ins("y")]))).toEqual([[[], [], []], ["x", "y"]]);
    expect(keys(placeInsights([], [ins("x", "a")]))).toEqual([[], ["x"]]);
  });

  it("한 문단에 여럿이면 결과 순서대로 쌓는다", () => {
    expect(keys(placeInsights(blocks, [ins("x", "a"), ins("y", "c"), ins("z", "a")]))).toEqual([[["x", "z"], [], ["y"]], []]);
  });
});

describe("요약 본문의 문단 머리와 글머리표(#775)", () => {
  const list: SummaryCite[] = [
    { cite: "[s1]", label: "SKT 2025년 영업수익 1억원" }, { cite: "[k1]", label: "KT 2025년 영업수익 2억원" },
    { cite: "[l1]", label: "LG유플러스 2025년 영업수익 3억원" }, { cite: "[doc:5#p1]", label: "KT 4분기 실적발표" }, { cite: "[news:9]", label: "SKT 뉴스" },
  ];
  const [s, k, l, d, n] = list;
  const text = (lines: ReturnType<typeof summaryParagraphs>[number]["lines"]) => lines.map((x) => x.flatMap((g) => g.parts.map((p) => p.text)).join(""));

  it("문단 머리는 근거의 회사, 두 곳 이상이면 회사 간 비교, 문서 · 뉴스 근거뿐이면 문서", () => {
    expect(paragraphHeading([s, s])).toBe("SKT");
    expect(paragraphHeading([k, d])).toBe("KT");
    expect(paragraphHeading([l])).toBe("LGU+");
    expect(paragraphHeading([k, s])).toBe("회사 간 비교");
    expect(paragraphHeading([d, n])).toBe("문서");
    expect(paragraphHeading([{ cite: "[x]", label: "메모" }])).toBeNull();
    expect(paragraphHeading([])).toBeNull();
  });

  it("새 형식은 줄마다, 예전 형식은 근거 뒤 문장 부호마다 나눈다", () => {
    expect(splitFacts("매출 1.5억원이다 [s1] [k1]. 이익은 늘었다 [k1].")).toEqual(["매출 1.5억원이다 [s1] [k1].", "이익은 늘었다 [k1]."]);
    expect(splitFacts("Corp. 매출은 [s1] 기준 2.0억원이다 [s1]")).toHaveLength(1);
    const ps = summaryParagraphs("매출이 늘었다 [s1]\n이익이 줄었다 [s1]\n\n매출이 늘었다 [k1]. 이익도 늘었다 [k1].\n\n\n계획을 냈다 [doc:5#p1].", list);
    expect(ps.map((p) => p.heading)).toEqual(["SKT", "KT", "문서"]);
    expect(ps.map((p) => p.lines.length)).toEqual([2, 2, 1]);
    expect(text(ps[1].lines)).toEqual(["매출이 늘었다.", "이익도 늘었다."]);
  });

  it("예전 결과의 글머리표는 지우고 # 줄은 머리로 쓴다", () => {
    const [p] = summaryParagraphs("### 손익\n- 늘었다 [s1]\n- 줄었다", list);
    expect(p.heading).toBe("손익");
    expect(text(p.lines)).toEqual(["늘었다", "줄었다"]);
    expect(summaryParagraphs("", list)).toEqual([]);
  });

  it("해석의 paragraph가 범위 안이면 그 문단, 아니면 근거 겹침으로 놓는다", () => {
    const ps = summaryParagraphs("가 [s1].\n\n나 [k1].", list);
    const ins = (key: string, paragraph?: number) => ({ key, text: "해석", cites: ["[k1]"], paragraph });
    const r = placeInsights(ps, [ins("a", 0), ins("b", 2), ins("c", -1), ins("d")]);
    expect(r.under.map((u) => u.map((x) => x.key))).toEqual([["a"], ["b", "c", "d"]]);
  });

  it("서버 결과의 정수 paragraph만 읽는다", () => {
    const run = toSummaryRun({ id: 1, canvasId: 1, jobId: 1, status: "SUCCEEDED", errorMessage: null, asOfDate: null, selectedCardIds: [],
      result: { schemaVersion: 3, summary: { body: "본문", insights: [{ text: "a", paragraph: 0 }, { text: "b", paragraph: 1.5 }, { text: "c", paragraph: null }] } } });
    expect(run.insights!.map((x) => x.paragraph)).toEqual([0, undefined, undefined]);
  });
});

describe("근거 알약(#713)", () => {
  const kt = (cite: string, cardId: string, source = "공시") => ({ cite, cardId, source, label: `KT ${cite}` });

  it("짧은 이름이 같으면 카드가 달라도 알약 하나로 합치고, 같은 근거 ID는 한 번만 센다", () => {
    const a = kt("[a1]", "table"), d = kt("[d1]", "dash"), ir = kt("[doc:1]", "doc", "IR"), skt = { ...kt("[s]", "s"), label: "SKT 매출" };
    expect(citeGroups([a, ir, d, skt, a])).toEqual([[a, d], [ir], [skt]]);
  });

  it("합친 알약은 카드를 번갈아 놓아, 누를 때마다 다음 카드로 가고 모든 근거에 닿는다", () => {
    const [a1, a2, d1, d2] = [kt("[a1]", "table"), kt("[a2]", "table"), kt("[d1]", "dash"), kt("[d2]", "dash")];
    const [g] = citeGroups([a1, a2, d1, d2]);
    expect(g).toEqual([a1, d1, a2, d2]);
    let i = -1;
    expect([0, 1, 2, 3, 4].map(() => g[(i = nextCite(g, () => true, i))].cardId)).toEqual(["table", "dash", "table", "dash", "table"]);
  });

  it("툴팁 · 접근 이름은 모인 근거를 모두 읽는다", () => {
    expect(chipsSource).toContain("`근거 ${g.length}개: ${g.map(full).join(\", \")}");
    expect(chipsSource).toContain(':aria-label="`${name(g)} (${tip(g)})`"');
  });

  it("본문 알약 이름은 회사와 출처, 없으면 근거 이름", () => {
    expect(shortCiteName({ cite: "[1]", label: "SKT 2025년 영업수익 1억원", source: "공시" })).toBe("SKT 공시");
    expect(shortCiteName({ cite: "[2]", label: "회의록", source: "메모" })).toBe("메모");
    expect(shortCiteName({ cite: "[3]", label: "회의록" })).toBe("회의록");
  });
});

describe("글머리표의 숫자 강조와 ▲▼(#713)", () => {
  const show = (text: string, heading: string | null = null) => factParts([{ text }], heading).map((p) => (p.style === "bold" ? `[${p.text}]` : p.text)).join("").replace(/\u00a0/g, " ");

  it("단위가 있는 숫자만 굵게 하고 연도는 두며, 증감 부호는 세모로 바꾼다", () => {
    expect(show("연결 영업수익 282,441.6억원, 2024년 대비 +18,129.6억원, +6.9%")).toBe("연결 영업수익 [282,441.6억원], 2024년 대비 [▲ 18,129.6억원], [▲ 6.9%]");
    expect(show("연결 영업이익 10,732.2억원, 2024년 대비 -7,501.9억원, -41.1%")).toBe("연결 영업이익 [10,732.2억원], 2024년 대비 [▼ 7,501.9억원], [▼ 41.1%]");
    expect(show("감가상각비 4,592.8십억원, 전년 대비 -18.3%")).toBe("감가상각비 [4,592.8십억원], 전년 대비 [▼ 18.3%]");
    expect(show("2025년 별도 CAPEX 2조 1,439억원 집행, 5년간 1조원")).toBe("2025년 별도 CAPEX [2조 1,439억원] 집행, 5년간 [1조원]");
    expect(show("영업이익률 8.7%, ▲5.6%p")).toBe("영업이익률 [8.7%], [▲5.6%p]");
  });

  it("비교 말이 없는 음수는 값이라 ▼로 바꾸지 않는다", () => {
    expect(show("당기순이익 -500.0억원")).toBe("당기순이익 [-500.0억원]");
  });

  it("회사 머리 아래에서는 줄 앞의 회사 이름을 뺀다. 비교 · 문서 문단은 그대로", () => {
    expect(show("SKT 2025년 연결 영업수익", "SKT")).toBe("2025년 연결 영업수익");
    expect(show("KT의 영업이익", "KT")).toBe("영업이익");
    expect(show("KT가 SKT보다 많음", "KT")).toBe("KT가 SKT보다 많음");
    expect(show("KT 영업수익, SKT 대비 높음", "회사 간 비교")).toBe("KT 영업수익, SKT 대비 높음");
  });

  it("굵게 표시가 있던 글은 그대로 두고 글자를 잃지 않는다", () => {
    expect(factParts([{ text: "매출 " }, { text: "1억원", style: "bold" }, { text: " 증가" }], null).map((p) => p.text).join("")).toBe("매출 1억원 증가");
  });
});

describe("PR 전 리뷰 반영(#713)", () => {
  it("문장 부호 뒤에 근거가 오는 문장도 나눈다(근거 사이는 끊지 않음)", () => {
    expect(splitFacts("SKT 매출은 1조원이다. [a] KT 매출은 2조원이다. [b]")).toEqual(["SKT 매출은 1조원이다. [a]", "KT 매출은 2조원이다. [b]"]);
    expect(splitFacts("늘었다. [a] [b] 줄었다 [c].")).toEqual(["늘었다. [a] [b]", "줄었다 [c]."]);
  });

  it("▼는 같은 구절의 증감만: 다른 구절의 음수 값은 그대로 둔다", () => {
    const show = (text: string) => factParts([{ text }], null).map((p) => p.text).join("").replace(/\u00a0/g, " ");
    expect(show("전년 대비 매출 +3%, 영업손실 -120억원")).toBe("전년 대비 매출 ▲ 3%, 영업손실 -120억원");
    expect(show("2024년 대비 -8,414.0억원, -4.7%")).toBe("2024년 대비 ▼ 8,414.0억원, ▼ 4.7%");
    expect(show("매출 전년 대비 -3%, 당기순이익 -5억원, -1%")).toBe("매출 전년 대비 ▼ 3%, 당기순이익 -5억원, -1%");
  });
});

describe("citeMdLinks: Markdown 내보내기 출처 태그(#743)", () => {
  it("같은 이름은 한 링크로 합치고, 근거 ID는 정의 제목에만 남긴다", () => {
    const refs: string[] = [];
    const out = citeMdLinks([
      { cite: "[t1#r0c0]", label: "KT 영업수익", source: "공시" },
      { cite: "t1#r1c0", label: "KT 영업비용", source: "공시" },
      { cite: "[doc:9]", label: "KT 1Q26", source: "IR" },
    ], refs, "http://x/#/canvas/1");
    expect(out).toBe("[KT 공시][근거1] [KT IR][근거2]");
    expect(refs).toEqual([
      '[근거1]: <http://x/#/canvas/1> "공시 · KT 영업수익 [t1#r0c0]; 공시 · KT 영업비용 [t1#r1c0]"',
      '[근거2]: <http://x/#/canvas/1> "IR · KT 1Q26 [doc:9]"',
    ]);
    // 이어 쓰면 번호가 이어진다
    expect(citeMdLinks([{ cite: "[x]", source: "뉴스" }], refs, "#")).toBe("[뉴스][근거3]");
  });
});
