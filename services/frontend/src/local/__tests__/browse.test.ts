import { describe, expect, it } from "vitest";
import { PEERS, formatAmount, hasSeparateData, scaleWon, type DisplayUnit, type FinBasis, type FinPeriod, type Peer } from "../dart";
import {
  BROWSE_SECTIONS,
  calcCurrentRatio,
  calcFcf,
  calcMargin,
  calcYoy,
  dashEvidence,
  panelEvidenceSources,
  panelOf,
  parseV2PanelId,
  tableOf,
  v2PanelId,
  type V2Kind,
} from "../dashboard";

describe("표시 단위 환산과 파생 지표 계산", () => {
  it("원 단위에서 억원 · 십억원 · 조원으로 이중 반올림 없이 환산하고 포맷한다", () => {
    const won = 17_099_240_000_000; // 약 17조 992억 4천만원
    expect(scaleWon(won, "eok")).toBe(170992);
    expect(scaleWon(won, "bil")).toBe(17099.2);
    expect(scaleWon(won, "tril")).toBe(17.1);

    expect(formatAmount(scaleWon(won, "eok"), "eok")).toBe("170,992");
    expect(formatAmount(scaleWon(won, "bil"), "bil")).toBe("17,099.2");
    expect(formatAmount(scaleWon(won, "tril"), "tril")).toBe("17.10");

    expect(formatAmount(-1234.5, "bil")).toBe("−1,234.5");
    expect(formatAmount(NaN, "tril")).toBe("—");
  });

  it("YoY 성장률은 전기 값이 0 이하이거나 누락이면 NaN으로 비운다", () => {
    expect(calcYoy([100, 120, 90, 0, 50], 1).map((x) => (Number.isNaN(x) ? null : +x.toFixed(1)))).toEqual([
      null,
      20,
      -25,
      -100,
      null,
    ]);
    // 분기 lag=4
    const q = calcYoy([100, 110, 120, 130, 125, NaN, 150, 130], 4);
    expect(q.slice(0, 4).every(Number.isNaN)).toBe(true);
    expect(q[4]).toBeCloseTo(25, 5);
    expect(Number.isNaN(q[5])).toBe(true);
    expect(q[6]).toBeCloseTo(25, 5);
  });

  it("유동비율 · FCF · 이익률 계산이 0 나눗셈과 NaN을 안전하게 처리한다", () => {
    expect(calcCurrentRatio([200, 100, 50], [100, 0, NaN]).map((x) => (Number.isNaN(x) ? null : +x.toFixed(1)))).toEqual([
      200,
      null,
      null,
    ]);
    // FCF = 영업현금흐름 − CapEx(유형자산 취득, 양수)
    expect(calcFcf([500, NaN], [200, 100]).map((x) => (Number.isNaN(x) ? null : x))).toEqual([300, null]);
    expect(calcMargin([20, 10], [100, 0]).map((x) => (Number.isNaN(x) ? null : x))).toEqual([20, null]);
  });

  it("별도 재무 데이터 보유 여부를 회사별로 정확히 판정한다", () => {
    expect(hasSeparateData("SKT")).toBe(true);
    expect(hasSeparateData("KT")).toBe(false);
    expect(hasSeparateData("LGU+")).toBe(false);
  });
});

describe("v2 파라미터화 패널 레지스트리와 근거 추적", () => {
  it("v2 패널 ID 직렬화와 파싱이 왕복 일치하고 잘못된 ID는 거부한다", () => {
    const id = v2PanelId("perf_combo", { company: "KT", period: "q", basis: "consolidated", unit: "tril" });
    expect(id).toBe("v2:perf_combo:KT:q:consolidated:tril");
    expect(parseV2PanelId(id)).toEqual({
      kind: "perf_combo",
      params: { company: "KT", period: "q", basis: "consolidated", unit: "tril" },
    });
    expect(parseV2PanelId("v2:unknown:SKT:y:consolidated:eok")).toBeNull();
    expect(parseV2PanelId("v2:kpis:SKB:y:consolidated:eok")).toBeNull();
    expect(parseV2PanelId("kpis")).toBeNull();
  });

  it("모든 섹션의 v2 패널이 3사 · 연간/분기 · 연결/별도 · 3종 단위 조합에서 오류 없이 생성된다", () => {
    const kinds = BROWSE_SECTIONS.flatMap((s) => [...(s.kinds ?? []), ...(s.tableKind ? [s.tableKind] : [])]) as V2Kind[];
    expect(kinds.length).toBe(23);

    const cases: { company: Peer; period: FinPeriod; basis: FinBasis; unit: DisplayUnit }[] = [
      { company: "SKT", period: "y", basis: "consolidated", unit: "eok" },
      { company: "SKT", period: "q", basis: "consolidated", unit: "bil" },
      { company: "SKT", period: "y", basis: "separate", unit: "tril" },
      { company: "KT", period: "y", basis: "consolidated", unit: "bil" },
      { company: "LGU+", period: "q", basis: "consolidated", unit: "tril" },
    ];

    for (const params of cases) {
      for (const kind of kinds) {
        const id = v2PanelId(kind, params);
        const p = panelOf(id);
        expect(p, id).toBeDefined();
        const chart = p!.chart();
        expect(chart.type, id).toBeTruthy();
        const tbl = tableOf(p!);
        expect(Array.isArray(tbl.rows), id).toBe(true);
      }
    }
  });

  it("KT는 fee/pay 없이도 opex_donut · op_bridge · opex_mix가 감가상각비와 기타로 축약 렌더링된다", () => {
    const params = { company: "KT" as const, period: "y" as const, basis: "consolidated" as const, unit: "eok" as const };
    const donut = panelOf(v2PanelId("opex_donut", params))!.chart();
    expect(donut.type).toBe("donut");
    if (donut.type === "donut") {
      expect(donut.items.map(([n]) => n)).toEqual(["감가상각비", "그 밖의 비용"]);
    }
    const bridge = panelOf(v2PanelId("op_bridge", params))!.chart();
    expect(bridge.type).toBe("waterfall");
    if (bridge.type === "waterfall") {
      expect(bridge.steps.map(([n]) => n)).toEqual(["2024 영업이익", "매출", "감가상각비", "그 밖의 비용", "2025 영업이익"]);
    }
    const mix = panelOf(v2PanelId("opex_mix", params))!.chart();
    expect(mix.type).toBe("stack");
    if (mix.type === "stack") {
      expect(mix.series.map((s) => s.name)).toEqual(["감가상각비", "그 밖의 비용"]);
    }
  });

  it("v2 패널의 근거 출처와 dashEvidence가 선택한 회사 · 기간 · 단위를 정확히 따른다", () => {
    const ktId = v2PanelId("perf_combo", { company: "KT", period: "y", basis: "consolidated", unit: "tril" });
    const sktId = v2PanelId("perf_combo", { company: "SKT", period: "y", basis: "consolidated", unit: "tril" });
    const ktEvSrc = panelEvidenceSources(ktId);
    const sktEvSrc = panelEvidenceSources(sktId);
    expect(ktEvSrc.tables.length).toBeGreaterThan(0);
    expect(ktEvSrc.tables.map((t) => t.tableId)).toContain("20260323001553:D320000");
    expect(ktEvSrc.tables.map((t) => t.tableId)).not.toEqual(sktEvSrc.tables.map((t) => t.tableId));

    const ktEv = dashEvidence(ktId);
    expect(ktEv.every((e) => e.company === "KT")).toBe(true);
    const revEv = ktEv.find((e) => e.tag === "rev")!;
    expect(revEv.unit).toBe("십억원");
    expect(revEv.value).toBeCloseTo(28_240, -1); // 28.24조원 -> 28,240십억원

    const sktQId = v2PanelId("perf_combo", { company: "SKT", period: "q", basis: "consolidated", unit: "bil" });
    const qEv = dashEvidence(sktQId);
    expect(qEv.find((e) => e.tag === "rev")?.period).toBe("26.3Q");

    // 성장률 패널은 매출/영업이익 금액 태그와 섞이지 않는다
    const growthId = v2PanelId("growth_rev_op", { company: "LGU+", period: "y", basis: "consolidated", unit: "eok" });
    const gEv = dashEvidence(growthId);
    expect(gEv.map((e) => e.tag)).toEqual(["rev_yoy", "op_yoy"]);
    expect(gEv.every((e) => e.company === "LGU+" && e.unit === "%")).toBe(true);

    // 3사 비교 섹션은 항상 3사 모두를 포함
    for (const co of PEERS) {
      const peerTbl = panelOf(v2PanelId("peer_table", { company: co, period: "y", basis: "consolidated", unit: "bil" }))!.chart();
      expect(peerTbl.type).toBe("table");
      if (peerTbl.type === "table") {
        expect(peerTbl.rows.map((r) => r.n)).toEqual(["SKT", "KT", "LGU+"]);
        expect(peerTbl.rows.find((r) => r.n === co)?.b).toBe(true);
      }
    }
  });
});
