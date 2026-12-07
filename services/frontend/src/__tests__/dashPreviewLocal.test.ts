import { createSSRApp, h } from "vue";
import { renderToString } from "vue/server-renderer";
import { describe, expect, it, vi } from "vitest";

vi.mock("../sync/config", async (orig) => ({ ...(await orig<typeof import("../sync/config")>()), FILING_SYNC_MODE: "local" }));

import { v2PanelId } from "../local/dashboard";
import DashPreviewDialog, { type DashPreviewTarget } from "../components/DashPreviewDialog.vue";

const localTarget = (panel: string, series: string, period: string): DashPreviewTarget => ({
  cite: `[dash:${panel}#${encodeURIComponent(series)}@${period}]`,
  panel,
  series,
  period,
  analysisId: null,
  asOfDate: "2026-03-31",
  quarter: "2026년 1분기",
});

describe("DashPreviewDialog 로컬 모드 렌더링", () => {
  it("로컬 모드에서는 '현재 로컬 값' 배지만 표시하고 기준 시점은 숨긴다", async () => {
    const panel = v2PanelId("perf_combo", { company: "SKT", period: "y", basis: "consolidated", unit: "eok" });
    const html = await renderToString(
      createSSRApp({ render: () => h(DashPreviewDialog, { target: localTarget(panel, "매출", "2025"), liveCardId: "c1" }) }),
    );
    expect(html).toContain("현재 로컬 값");
    expect(html).not.toContain("분석 당시 값");
    expect(html).not.toContain("기준 시점");
    expect(html).toContain("현재 카드로 이동");
  });

  it("표(pl_table)·히트맵(yoy_heat) 패널을 빈 본문 없이 렌더링하고 인용 셀을 강조한다", async () => {
    const tablePanel = v2PanelId("pl_table", { company: "SKT", period: "y", basis: "consolidated", unit: "eok" });
    const tableHtml = await renderToString(
      createSSRApp({ render: () => h(DashPreviewDialog, { target: localTarget(tablePanel, "매출", "2025"), liveCardId: "c1" }) }),
    );
    expect(tableHtml).toContain("<table class=\"ftbl\">");
    expect(tableHtml).toContain("cited-cell");
    expect(tableHtml).toContain("dpv-cite-val");

    const heatPanel = v2PanelId("yoy_heat", { company: "SKT", period: "y", basis: "consolidated", unit: "eok" });
    const heatHtml = await renderToString(
      createSSRApp({ render: () => h(DashPreviewDialog, { target: localTarget(heatPanel, "매출", "2025"), liveCardId: "c2" }) }),
    );
    expect(heatHtml).toContain("<table class=\"heat\">");
    expect(heatHtml).toContain("cited-cell");
    expect(heatHtml).toContain("dpv-cite-val");
  });

  it("도넛(opex_donut) 패널의 인용 항목을 강조하고 값 요약을 표시한다", async () => {
    const donutPanel = v2PanelId("opex_donut", { company: "SKT", period: "y", basis: "consolidated", unit: "eok" });
    const donutHtml = await renderToString(
      createSSRApp({ render: () => h(DashPreviewDialog, { target: localTarget(donutPanel, "지급수수료", "2025"), liveCardId: "c3" }) }),
    );
    expect(donutHtml).toContain("hl-donut");
    expect(donutHtml).toContain("dpv-cite-val");
  });
});
