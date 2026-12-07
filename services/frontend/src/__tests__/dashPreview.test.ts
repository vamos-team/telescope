import { createSSRApp, h } from "vue";
import { renderToString } from "vue/server-renderer";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ChartSpec } from "../local/chartSpec";
import { SyncError } from "../sync/outbox";

const http = vi.hoisted(() => ({ fetchChartSpec: vi.fn() }));
vi.mock("../sync/config", async (orig) => ({ ...(await orig<typeof import("../sync/config")>()), FILING_SYNC_MODE: "server" }));
vi.mock("../sync/http", async (orig) => ({ ...(await orig<typeof import("../sync/http")>()), ...http }));

import {
  analysisSpecOf,
  clearScopeMismatchSpec,
  ensureAnalysisChartSpec,
  ensureChartSpec,
  resetChartSpecs,
  retryAnalysisChartSpec,
  specOf,
  toAnalysisChartError,
} from "../local/chartSpec";
import { parseDashCite, specToChart, v2PanelId } from "../local/dashboard";
import { serverSession } from "../sync/analysisSessions";
import SvgChart from "../components/dash/SvgChart.vue";
import DashPreviewDialog, { type DashPreviewTarget } from "../components/DashPreviewDialog.vue";

const pt = (value: number | null) => ({ value, cites: value === null ? [] : ["t#r1c1"], publishedDate: "2026-03-10", citesComplete: true });

const makeSpec = (over: Partial<ChartSpec> = {}): ChartSpec => ({
  specVersion: 1,
  kind: "cf_act",
  chartType: "combo",
  title: "SKT 활동별 현금흐름·FCF",
  subtitle: "SKT 연결 · 연간",
  companies: ["SKT"],
  basis: "consolidated",
  period: "y",
  unit: "bil",
  unitLabel: "십억원",
  asOfDate: "2026-03-31",
  labels: ["2024", "2025"],
  series: [
    { name: "영업활동", company: "SKT", format: "amount", mark: "bar", axis: "left", highlight: false, points: [pt(5000), pt(5200)] },
    { name: "FCF", company: "SKT", format: "amount", mark: "line", axis: "left", highlight: false, points: [pt(2500), pt(3000)] },
  ],
  referenceLines: [{ value: 0, label: "0", axis: "left" }],
  missingCount: 0,
  dataset: { dataVersionId: 2 },
  ...over,
});

const flush = () => new Promise((r) => setTimeout(r));

beforeEach(() => {
  http.fetchChartSpec.mockReset();
  resetChartSpecs();
});

describe("parseDashCite", () => {
  it("대괄호·URL 인코딩·기간 라벨을 안전하게 파싱한다", () => {
    const id = v2PanelId("cf_act", { company: "SKT", period: "y", basis: "consolidated", unit: "bil" });
    expect(parseDashCite(`[dash:${id}#FCF@2025]`)).toEqual({ panel: id, row: "FCF", period: "2025" });
    expect(parseDashCite(`dash:${id}#${encodeURIComponent("영업활동")}@2024`)).toEqual({
      panel: id,
      row: "영업활동",
      period: "2024",
    });
    expect(parseDashCite(`dash:${id}`)).toEqual({ panel: id, row: null, period: null });
    expect(parseDashCite(`dash:${id}#%E0%A4%A@2025`)).toEqual({ panel: id, row: "%E0%A4%A", period: "2025" });
    expect(parseDashCite("20260315000123:t1#r1c2")).toBeNull();
    expect(parseDashCite("doc:42#f1")).toBeNull();
  });
});

describe("분석 당시 ChartSpec 요청 및 캐시 분리", () => {
  it("POST /dashboard/charts에 analysisId를 보내고 최신 캐시·다른 분석 캐시와 완전히 분리한다", async () => {
    const panelId = v2PanelId("cf_act", { company: "SKT", period: "q", basis: "consolidated", unit: "bil" });
    const latestSpec = makeSpec({ asOfDate: null, dataset: { dataVersionId: 5 }, series: [
      { name: "영업활동", company: "SKT", format: "amount", mark: "bar", axis: "left", highlight: false, points: [pt(5000), pt(5900)] },
      { name: "FCF", company: "SKT", format: "amount", mark: "line", axis: "left", highlight: false, points: [pt(2500), pt(3900)] },
    ] });
    const histSpec10 = makeSpec({ asOfDate: "2026-03-31", dataset: { dataVersionId: 2 } });
    const histSpec11 = makeSpec({ asOfDate: "2025-12-31", dataset: { dataVersionId: 1 }, labels: ["2024"], series: [
      { name: "영업활동", company: "SKT", format: "amount", mark: "bar", axis: "left", highlight: false, points: [pt(5000)] },
      { name: "FCF", company: "SKT", format: "amount", mark: "line", axis: "left", highlight: false, points: [pt(2500)] },
    ] });

    http.fetchChartSpec
      .mockResolvedValueOnce(latestSpec)
      .mockResolvedValueOnce(histSpec10)
      .mockResolvedValueOnce(histSpec11);

    const params = { company: "SKT", period: "q" as const, basis: "consolidated" as const, unit: "bil" as const };
    await ensureChartSpec(panelId, "cf_act", params);
    await ensureAnalysisChartSpec(10, panelId, "cf_act", params);
    await ensureAnalysisChartSpec(10, panelId, "cf_act", params); // 중복 요청 방지
    await ensureAnalysisChartSpec(11, panelId, "cf_act", params);

    expect(http.fetchChartSpec).toHaveBeenCalledTimes(3);
    expect(http.fetchChartSpec.mock.calls[0][0]).toEqual({
      kind: "cf_act", company: "SKT", period: "y", basis: "consolidated", unit: "bil",
    });
    expect(http.fetchChartSpec.mock.calls[1][0]).toEqual({
      kind: "cf_act", company: "SKT", period: "y", basis: "consolidated", unit: "bil", analysisId: 10,
    });
    expect(http.fetchChartSpec.mock.calls[2][0]).toEqual({
      kind: "cf_act", company: "SKT", period: "y", basis: "consolidated", unit: "bil", analysisId: 11,
    });

    // 최신 캐시와 분석 당시 캐시가 서로 덮어쓰지 않음
    expect(specOf(panelId)).toEqual(latestSpec);
    expect(analysisSpecOf(10, panelId)).toEqual({ status: "ok", spec: histSpec10 });
    expect(analysisSpecOf(11, panelId)).toEqual({ status: "ok", spec: histSpec11 });

    // resetChartSpecs는 양쪽 캐시를 모두 비운다
    resetChartSpecs();
    expect(specOf(panelId)).toBeUndefined();
    expect(analysisSpecOf(10, panelId)).toBeUndefined();
  });

  it("오류 코드별로 명확한 문구를 매핑하고 최신 값으로 폴백하지 않는다", async () => {
    expect(toAnalysisChartError(new SyncError(400, "C001", null, "bad"))).toMatchObject({
      code: "C001", retryable: false, message: "잘못된 차트 요청입니다.",
    });
    expect(toAnalysisChartError(new SyncError(403, "K001", null, "denied"))).toMatchObject({
      code: "K001", retryable: false, message: "이 분석을 볼 권한이 없습니다.",
    });
    expect(toAnalysisChartError(new SyncError(404, "C002", null, "not found"))).toMatchObject({
      code: "C002", retryable: false, message: "분석을 찾을 수 없습니다.",
    });
    expect(toAnalysisChartError(new SyncError(410, "F003", null, "no version"))).toMatchObject({
      code: "F003", retryable: false, message: "분석 당시 재무 자료를 볼 수 없습니다.",
    });
    expect(toAnalysisChartError(new SyncError(503, "F002", null, "unavailable"))).toMatchObject({
      code: "F002", retryable: true, message: "차트를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.",
    });
    expect(toAnalysisChartError(new SyncError(500, "C999", null, "contract"))).toMatchObject({
      code: "C999", retryable: false, message: "분석 당시 차트를 불러오지 못했습니다.",
    });
    expect(toAnalysisChartError(new SyncError(0, null, null, "network"))).toMatchObject({
      code: null, retryable: true,
    });
    expect(toAnalysisChartError(new SyncError(502, null, null, ""))).toMatchObject({
      code: null, retryable: true,
    });

    const panelId = v2PanelId("cf_act", { company: "SKT", period: "y", basis: "consolidated", unit: "bil" });
    const params = { company: "SKT", period: "y" as const, basis: "consolidated" as const, unit: "bil" as const };
    http.fetchChartSpec
      .mockRejectedValueOnce(new SyncError(503, "F002", null, "unavailable"))
      .mockResolvedValueOnce(makeSpec());

    await ensureAnalysisChartSpec(20, panelId, "cf_act", params);
    expect(analysisSpecOf(20, panelId)).toMatchObject({ status: "error", code: "F002", retryable: true });
    await retryAnalysisChartSpec(20, panelId, "cf_act", params);
    expect(analysisSpecOf(20, panelId)).toMatchObject({ status: "ok" });
  });
});

describe("SvgChart 강조 렌더링", () => {
  it("combo·bars·lines·hbars에서 인용된 계열과 기간 칸만 강조한다", async () => {
    const comboChart = specToChart(makeSpec());
    const plainHtml = await renderToString(createSSRApp({ render: () => h(SvgChart, { chart: comboChart }) }));
    expect(plainHtml).not.toContain("hl-band");
    expect(plainHtml).not.toContain("hl-dot");

    const hlComboHtml = await renderToString(
      createSSRApp({ render: () => h(SvgChart, { chart: comboChart, highlight: { series: "FCF", period: "2025" } }) }),
    );
    expect(hlComboHtml).toContain("hl-band");
    expect(hlComboHtml).toContain("hl-halo");
    expect(hlComboHtml).toMatch(/<circle[^>]*class="hl-dot"[^>]*><title>2025 · FCF 3,000<\/title><\/circle>/);
    expect(hlComboHtml).toMatch(/<text[^>]*class="hl-val"[^>]*>(?:<!--v-if-->)?3,000<\/text>/);
    expect(hlComboHtml).toMatch(/<text[^>]*class="hl-lbl"[^>]*>(?:<!--v-if-->)?2025<\/text>/);

    const barsChart = specToChart(makeSpec({
      kind: "growth_rev_op",
      chartType: "bars",
      labels: ["2025Q1", "2025Q2"],
      series: [
        { name: "매출 성장률", company: "SKT", format: "percent", mark: "bar", axis: "left", highlight: false, points: [pt(3.2), pt(4.1)] },
      ],
    }));
    const hlBarsHtml = await renderToString(
      createSSRApp({ render: () => h(SvgChart, { chart: barsChart, highlight: { series: "매출 성장률", period: "2025Q1" } }) }),
    );
    expect(hlBarsHtml).toContain("hl-band");
    expect(hlBarsHtml).toMatch(/<rect[^>]*class="hl-bar"[^>]*><title>2025Q1 · 매출 성장률 3\.2%<\/title><\/rect>/);
    expect(hlBarsHtml).toMatch(/<text[^>]*class="hl-val"[^>]*>(?:<!--v-if-->)?3\.2%<\/text>/);
    expect(hlBarsHtml).toMatch(/<text[^>]*class="hl-lbl"[^>]*>(?:<!--v-if-->)?2025Q1<\/text>/);

    const linesChart = specToChart(makeSpec({
      kind: "margin_lines",
      chartType: "lines",
      labels: ["2024", "2025"],
      series: [
        { name: "영업이익률", company: "SKT", format: "percent", mark: "line", axis: "left", highlight: false, points: [pt(9.8), pt(10.2)] },
      ],
    }));
    const hlLinesHtml = await renderToString(
      createSSRApp({ render: () => h(SvgChart, { chart: linesChart, highlight: { series: "영업이익률", period: "2024" } }) }),
    );
    expect(hlLinesHtml).toContain("hl-line");
    expect(hlLinesHtml).toMatch(/<circle[^>]*class="hl-dot"[^>]*><title>2024 · 영업이익률 9\.8%<\/title><\/circle>/);
    expect(hlLinesHtml).toMatch(/<text[^>]*class="hl-val"[^>]*>(?:<!--v-if-->)?9\.8%<\/text>/);
    expect(hlLinesHtml).toMatch(/<text[^>]*class="hl-lbl"[^>]*>(?:<!--v-if-->)?2024<\/text>/);

    const hbarsChart = specToChart(makeSpec({
      kind: "peer_opm",
      chartType: "hbars",
      companies: ["SKT", "KT", "LGU+"],
      labels: ["2025"],
      series: [
        { name: "SKT", company: "SKT", format: "percent", mark: "bar", axis: "left", highlight: true, points: [pt(10.1)] },
        { name: "KT", company: "KT", format: "percent", mark: "bar", axis: "left", highlight: false, points: [pt(7.5)] },
      ],
    }));
    const hlHbarsHtml = await renderToString(
      createSSRApp({ render: () => h(SvgChart, { chart: hbarsChart, highlight: { series: "SKT", period: "2025" } }) }),
    );
    expect(hlHbarsHtml).toMatch(/<rect[^>]*class="hl-bar"[^>]*><title>SKT 10\.1%<\/title><\/rect>/);
    expect(hlHbarsHtml).toMatch(/<text[^>]*class="hl-lbl"[^>]*>(?:<!--v-if-->)?1 {2}SKT<\/text>/);
    expect(hlHbarsHtml).toMatch(/<text[^>]*class="hl-val"[^>]*>(?:<!--v-if-->)?10\.1%<\/text>/);

    const donutHtml = await renderToString(
      createSSRApp({
        render: () => h(SvgChart, {
          chart: {
            type: "donut",
            items: [["지급수수료", 400], ["종업원급여", 600]],
            colors: ["--s1", "--s2"],
          },
          highlight: { series: "지급수수료", period: "2025" },
        }),
      }),
    );
    expect(donutHtml).toMatch(/<circle[^>]*class="donut-seg hl-donut"[^>]*><title>지급수수료 400 \(40\.0%\)<\/title><\/circle>/);
    expect(donutHtml).toMatch(/<text[^>]*class="hl-lbl"[^>]*>(?:<!--v-if-->)?지급수수료<\/text>/);
    expect(donutHtml).toMatch(/<text[^>]*class="hl-val"[^>]*>(?:<!--v-if-->)?40\.0% · 400<\/text>/);
  });
});

describe("DashPreviewDialog 렌더링", () => {
  const panelId = v2PanelId("cf_act", { company: "SKT", period: "y", basis: "consolidated", unit: "bil" });
  const baseTarget = (over: Partial<DashPreviewTarget> = {}): DashPreviewTarget => ({
    cite: `[dash:${panelId}#FCF@2025]`,
    panel: panelId,
    series: "FCF",
    period: "2025",
    analysisId: 42,
    asOfDate: "2026-03-31",
    quarter: "2026년 1분기",
    ...over,
  });

  it("분석 당시 차트·배지·기준 시점·강조 근거(소수 표기 일치)·현재 카드 이동 버튼을 표시한다", async () => {
    http.fetchChartSpec.mockResolvedValue(makeSpec({
      series: [
        { name: "영업활동", company: "SKT", format: "amount", mark: "bar", axis: "left", highlight: false, points: [pt(5000), pt(5200)] },
        { name: "FCF", company: "SKT", format: "amount", mark: "line", axis: "left", highlight: false, points: [pt(2500), pt(3000.4)] },
      ],
    }));
    await ensureAnalysisChartSpec(42, panelId, "cf_act", { company: "SKT", period: "y", basis: "consolidated", unit: "bil" }, "2026-03-31");
    const html = await renderToString(
      createSSRApp({ render: () => h(DashPreviewDialog, { target: baseTarget(), liveCardId: "c-dash-1" }) }),
    );
    expect(html).toContain("분석 당시 값");
    expect(html).toContain("기준 시점 2026-03-31");
    expect(html).toContain("데이터 판 #2");
    expect(html).toContain("3,000.4십억원");
    expect(html).toMatch(/<text[^>]*class="hl-val"[^>]*>(?:<!--v-if-->)?3,000\.4<\/text>/);
    expect(html).toContain("현재 카드로 이동");
    expect(html).toContain("hl-dot");
  });

  it("캔버스에서 카드가 삭제됐어도 당시 차트를 보여 주고 이동 버튼은 숨긴다", async () => {
    http.fetchChartSpec.mockResolvedValue(makeSpec());
    await ensureAnalysisChartSpec(42, panelId, "cf_act", { company: "SKT", period: "y", basis: "consolidated", unit: "bil" });
    const html = await renderToString(
      createSSRApp({ render: () => h(DashPreviewDialog, { target: baseTarget(), liveCardId: null }) }),
    );
    expect(html).toContain("3,000십억원");
    expect(html).not.toContain("현재 카드로 이동");
    expect(html).toContain("현재 캔버스에 이 카드가 없거나 삭제되었습니다.");
  });

  it("오류 시 최신 차트가 캐시에 있더라도 폴백하지 않고 오류 문구를 표시한다", async () => {
    const latestSpec = makeSpec({ asOfDate: null, dataset: { dataVersionId: 9 } });
    http.fetchChartSpec
      .mockResolvedValueOnce(latestSpec)
      .mockRejectedValueOnce(new SyncError(410, "F003", null, "분석 당시 재무 자료를 볼 수 없습니다."));

    const params = { company: "SKT", period: "y" as const, basis: "consolidated" as const, unit: "bil" as const };
    await ensureChartSpec(panelId, "cf_act", params);
    await ensureAnalysisChartSpec(42, panelId, "cf_act", params);
    await flush();

    const html = await renderToString(
      createSSRApp({ render: () => h(DashPreviewDialog, { target: baseTarget(), liveCardId: "c-dash-1" }) }),
    );
    expect(html).toContain("분석 당시 재무 자료를 볼 수 없습니다.");
    expect(html).toContain("최신 값으로 대신 표시하지 않습니다.");
    expect(html).not.toContain("다시 시도");
    expect(html).not.toContain("데이터 판 #9");
    expect(html).not.toContain("svg class=\"dchart\"");
  });

  it("백엔드가 analysisId를 무시하고 asOfDate가 없거나 다른 차트를 주면 성공으로 캐시하지 않고 재요청 시 복구한다", async () => {
    const params = { company: "SKT", period: "y" as const, basis: "consolidated" as const, unit: "bil" as const };
    http.fetchChartSpec
      .mockResolvedValueOnce(makeSpec({ asOfDate: null, dataset: { dataVersionId: 9 } }))
      .mockResolvedValueOnce(makeSpec({ asOfDate: "2026-03-31", dataset: { dataVersionId: 2 } }))
      .mockResolvedValueOnce(makeSpec({ asOfDate: "2025-12-31", dataset: { dataVersionId: 1 } }));

    await ensureAnalysisChartSpec(51, panelId, "cf_act", params, "2026-03-31");
    expect(analysisSpecOf(51, panelId)).toMatchObject({ status: "error", scopeMismatch: true });
    const nullAsOfHtml = await renderToString(
      createSSRApp({ render: () => h(DashPreviewDialog, { target: baseTarget({ analysisId: 51, asOfDate: null }), liveCardId: "c-dash-1" }) }),
    );
    expect(nullAsOfHtml).toContain("분석 당시 차트를 확인할 수 없습니다.");
    // asOfDate가 없을 때 quarter(페이지 분기)를 기준 시점으로 대신 표시하지 않는다
    expect(nullAsOfHtml).not.toContain("기준 시점");
    expect(nullAsOfHtml).not.toContain("svg class=\"dchart\"");

    // 모달을 닫을 때 scopeMismatch 오류를 비우면 서버가 준비된 뒤 재요청 시 복구된다
    clearScopeMismatchSpec(51, panelId);
    await ensureAnalysisChartSpec(51, panelId, "cf_act", params, "2026-03-31");
    expect(http.fetchChartSpec).toHaveBeenCalledTimes(2);
    expect(analysisSpecOf(51, panelId)).toMatchObject({ status: "ok" });

    await ensureAnalysisChartSpec(52, panelId, "cf_act", params, "2026-03-31");
    expect(analysisSpecOf(52, panelId)).toMatchObject({ status: "error", scopeMismatch: true });
    const mismatchHtml = await renderToString(
      createSSRApp({ render: () => h(DashPreviewDialog, { target: baseTarget({ analysisId: 52, asOfDate: "2026-03-31" }), liveCardId: "c-dash-1" }) }),
    );
    expect(mismatchHtml).toContain("분석 당시 차트를 확인할 수 없습니다.");
    expect(mismatchHtml).not.toContain("svg class=\"dchart\"");
  });

  it("serverSession이 asOfDate를 보존한다", () => {
    const session = serverSession({
      id: 42,
      jobId: 100,
      canvasId: 1,
      status: "COMPLETED",
      asOfDate: "2026-03-31",
      userInput: null,
      requestedBy: 1,
      canvasLastSeq: 5,
      createdAt: "2026-04-01T00:00:00Z",
      errorMessage: null,
      warnings: [],
      skippedCards: [],
      droppedCiteCount: 0,
      review: { overall: { verdict: "충분", text: "ok" }, memos: [], claims: [], findings: [], insights: [], note: "" },
    }, { sig: "s", currentSeq: 5, creator: "테스터" });
    expect(session?.asOfDate).toBe("2026-03-31");
  });
});
