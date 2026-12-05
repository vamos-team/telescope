import { beforeEach, expect, it, vi } from "vitest";
import type { ChartSpec } from "../local/chartSpec";

const http = vi.hoisted(() => ({ fetchChartSpec: vi.fn() }));
vi.mock("../sync/config", async (orig) => ({ ...(await orig<typeof import("../sync/config")>()), FILING_SYNC_MODE: "server" }));
vi.mock("../sync/http", async (orig) => ({ ...(await orig<typeof import("../sync/http")>()), ...http }));

import { resetChartSpecs, specRequest } from "../local/chartSpec";
import { dashCite, dashEvidence, dashPanelColumns, ensurePanelSpec, panelEvidenceSources, panelOf, retryPanelSpec, specToChart, tableOf, v2PanelId } from "../local/dashboard";
import { quarterIndex } from "../local/period";
import { load as loadDart, type DashboardData } from "../local/dart";
import FIN from "../local/financials.json";

const pt = (value: number | null) => ({ value, cites: value === null ? [] : ["t#r1c1"], publishedDate: "2026-03-10", citesComplete: true });
const spec = (over: Partial<ChartSpec>): ChartSpec => ({
  specVersion: 1, kind: "perf_combo", chartType: "combo", title: "SKT 매출·영업이익·영업이익률", subtitle: "SKT 연결 · 연간",
  companies: ["SKT"], basis: "consolidated", period: "y", unit: "bil", unitLabel: "십억원", asOfDate: null,
  labels: ["2024", "2025"], series: [], referenceLines: [], missingCount: 0, dataset: { dataVersionId: 3 }, ...over,
});
const CF_ACT = spec({
  kind: "cf_act", title: "SKT 활동별 현금흐름·FCF",
  series: [
    { name: "영업활동", company: "SKT", format: "amount", mark: "bar", axis: "left", highlight: false, points: [pt(5000), pt(5200)] },
    { name: "투자활동", company: "SKT", format: "amount", mark: "bar", axis: "left", highlight: false, points: [pt(-3000), pt(-2900)] },
    { name: "재무활동", company: "SKT", format: "amount", mark: "bar", axis: "left", highlight: false, points: [pt(-1500), pt(null)] },
    { name: "FCF", company: "SKT", format: "amount", mark: "line", axis: "left", highlight: false, points: [pt(2500), pt(3000)] },
  ],
  referenceLines: [{ value: 0, label: "0", axis: "left" }], missingCount: 1,
});
const flush = () => new Promise((r) => setTimeout(r));

beforeEach(() => { http.fetchChartSpec.mockReset(); resetChartSpecs(); });

it("combo: FCF 선은 왼쪽(금액) 축, null은 빈 칸(NaN), 기준선 축을 지킨다", () => {
  const c = specToChart(CF_ACT);
  expect(c.type).toBe("combo");
  if (c.type !== "combo") return;
  expect(c.bars.map((s) => s.name)).toEqual(["영업활동", "투자활동", "재무활동"]);
  expect(c.lines).toMatchObject([{ name: "FCF", left: true }]);
  expect(Number.isNaN(c.bars[2].v[1])).toBe(true);
  expect(c.refLeft).toBe(true);
  // 표 행 이름 = 스펙 계열 이름, 열 = labels 순서, FCF 단위는 금액
  const t = tableOf({ id: "x", title: "t", sub: "", span: 12, unit: "십억원", chart: () => c });
  expect(t.cols).toEqual(["2024", "2025"]);
  expect(t.rows.map((r) => [r.n, r.unit])).toEqual([["영업활동", "십억원"], ["투자활동", "십억원"], ["재무활동", "십억원"], ["FCF", "십억원"]]);
  expect(t.rows[2].v).toEqual([-1500, null]);
});

it("hbars: 계열 순서가 순위, highlight 회사는 굵게, 열은 스펙 기간 하나", () => {
  const c = specToChart(spec({
    kind: "peer_opm", chartType: "hbars", companies: ["SKT", "KT", "LGU+"], labels: ["2025"],
    series: (["KT", "SKT", "LGU+"] as const).map((n, i) => ({ name: n, company: n, format: "percent" as const, mark: "bar" as const, axis: "left" as const,
      highlight: n === "SKT", points: [pt(i === 2 ? null : 8 - i)] })), missingCount: 1,
  }));
  expect(c.type).toBe("hbars");
  if (c.type !== "hbars") return;
  expect(c.items.map((x) => [x.n, x.bold])).toEqual([["KT", false], ["SKT", true], ["LGU+", false]]);
  const t = tableOf({ id: "x", title: "t", sub: "", span: 6, unit: "%", chart: () => c });
  expect(t.cols).toEqual(["2025"]);
  expect(t.rows[2].v).toEqual([null]);
});

it("kpis: 전년 값은 기간 라벨로 찾고, 빠진 해가 있으면 증감을 비운다", () => {
  const c = specToChart(spec({ kind: "kpis", chartType: "kpis", labels: ["2023", "2025"],
    series: [{ name: "매출", company: "SKT", format: "amount", mark: "bar", axis: "left", highlight: false, points: [pt(100), pt(150)] }] }));
  expect(c.type === "kpis" && c.items[0].d).toBe("2025 · 전년 대비 —");
});

it("kpis: 표 열 = 기간 전부 + 전년 대비, 비율은 %p 증감", () => {
  const c = specToChart(spec({
    kind: "kpis", chartType: "kpis",
    series: [
      { name: "매출", company: "SKT", format: "amount", mark: "bar", axis: "left", highlight: false, points: [pt(17000), pt(17500)] },
      { name: "영업이익률", company: "SKT", format: "percent", mark: "bar", axis: "left", highlight: false, points: [pt(10), pt(9.5)] },
    ],
  }));
  const t = tableOf({ id: "x", title: "t", sub: "", span: 12, unit: "", chart: () => c });
  expect(t.cols).toEqual(["2024", "2025", "전년 대비"]);
  expect(t.rows).toEqual([
    { n: "매출", v: [17000, 17500, "+2.9%"], unit: "십억원" },
    { n: "영업이익률", v: [10, 9.5, "−0.5%p"], unit: "%" },
  ]);
});

it("서버 모드 9종 패널은 POST /dashboard/charts 스펙으로 그리고, 인용은 dash:{패널}#{계열}@{기간 순서}", async () => {
  http.fetchChartSpec.mockResolvedValue(CF_ACT);
  const id = v2PanelId("cf_act", { company: "SKT", period: "q", basis: "consolidated", unit: "bil" });
  expect(panelOf(id)!.state?.()).toBe("loading");
  ensurePanelSpec(id);
  ensurePanelSpec(id);
  await flush();
  // 연간 전용 패널은 카드 period가 q여도 연간으로 요청하고, 같은 패널은 한 번만 요청한다
  expect(http.fetchChartSpec).toHaveBeenCalledTimes(1);
  expect(http.fetchChartSpec.mock.calls[0][0]).toEqual({ kind: "cf_act", company: "SKT", period: "y", basis: "consolidated", unit: "bil" });
  const p = panelOf(id)!;
  expect(p.state?.()).toBeUndefined();
  expect(p.title).toBe("SKT 활동별 현금흐름·FCF (2024–2025)");
  const ev = dashEvidence(id);
  expect(ev.map((e) => [e.tag, e.cite])).toEqual([["fcf", dashCite(id, "FCF", 1)]]);
  expect(dashCite(id, "FCF", 1)).toBe(`dash:${id}#FCF@1`);
});

it("요청 실패는 오류 상태로 두고 로컬 계산으로 되돌아가지 않는다", async () => {
  http.fetchChartSpec.mockRejectedValue(new Error("503"));
  const id = v2PanelId("perf_combo", { company: "KT", period: "q", basis: "consolidated", unit: "eok" });
  ensurePanelSpec(id);
  await flush();
  const p = panelOf(id)!;
  expect(p.state?.()).toBe("error");
  expect(tableOf(p).rows).toEqual([]);
  expect(specRequest("perf_combo", { company: "KT", period: "q", basis: "consolidated", unit: "eok" }).period).toBe("q");
});

it("9종이 아닌 패널은 서버 모드에서도 지금 계산을 쓰고 스펙을 요청하지 않는다", () => {
  const id = v2PanelId("yoy_heat", { company: "SKT", period: "y", basis: "consolidated", unit: "eok" });
  ensurePanelSpec(id);
  expect(http.fetchChartSpec).not.toHaveBeenCalled();
  expect(panelOf(id)!.state).toBeUndefined();
});

it("스펙 패널: 기준 시점 필터는 스펙 점의 접수일, 실패한 패널만 다시 시도한다", async () => {
  const late = { ...CF_ACT, series: CF_ACT.series.map((s) => ({ ...s, points: [pt(1), { ...pt(2), publishedDate: "2026-05-15" }] })) };
  http.fetchChartSpec.mockRejectedValueOnce(new Error("503")).mockResolvedValue(late);
  const id = v2PanelId("cf_act", { company: "SKT", period: "y", basis: "consolidated", unit: "bil" });
  ensurePanelSpec(id);
  await flush();
  expect(panelOf(id)!.state?.()).toBe("error");
  ensurePanelSpec(id);
  expect(http.fetchChartSpec).toHaveBeenCalledTimes(1);
  retryPanelSpec(id);
  await flush();
  expect(http.fetchChartSpec).toHaveBeenCalledTimes(2);
  const t = tableOf(panelOf(id)!);
  // 2025 값은 2026-05-15 접수 → 기준 시점 2026년 1분기면 빠지고, 2분기면 남는다
  expect(dashPanelColumns(id, t, quarterIndex("1Q26"))).toEqual([0]);
  expect(dashPanelColumns(id, t, quarterIndex("2Q26"))).toEqual([0, 1]);
});

it("성장률 스펙 패널의 근거는 전년 같은 기간 입력 표도 포함한다", async () => {
  const growth = spec({ kind: "growth_rev_op", chartType: "bars", labels: ["2025"],
    series: [{ name: "매출 성장률", company: "SKT", format: "percent", mark: "bar", axis: "left", highlight: false, points: [pt(3)] }] });
  http.fetchChartSpec.mockResolvedValue(growth);
  loadDart(FIN as unknown as DashboardData);  // 서버 모드 기본은 빈 지표 값. 근거 표를 찾도록 로컬 적재 값을 넣는다
  const id = v2PanelId("growth_rev_op", { company: "SKT", period: "y", basis: "consolidated", unit: "eok" });
  ensurePanelSpec(id);
  await flush();
  const periods = panelEvidenceSources(id).tables.flatMap((t) => t.periods);
  expect(periods).toContain("2024");
  expect(periods).toContain("2025");
});
