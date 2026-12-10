import { describe, expect, it } from "vitest";
import type { ReportBlock, ReportDoc } from "../report";
import { pdfFileName, planPages, sourceName, sourceNames } from "../reportPdf";

const doc = (basis: ReportDoc["basis"], blocks: ReportBlock[]): ReportDoc => ({
  title: "t", lead: "", bundleName: "b", quarter: "2026Q3", asOfDate: "2026-12-10", sections: [{ heading: "h", blocks }],
  notes: [], opinions: [], opinionsSkippedReason: null, aiCards: [], appendix: [], basis, warnings: [],
});

describe("reportPdf", () => {
  it("파일 이름은 캔버스_보고서, 묶음 하나면 캔버스_묶음_보고서이고 파일에 못 쓰는 글자는 바꾼다", () => {
    expect(pdfFileName("통신 3사 비교")).toBe("통신_3사_비교_보고서.pdf");
    expect(pdfFileName("통신 3사", "KT/수익성")).toBe("통신_3사_KT_수익성_보고서.pdf");
    expect(pdfFileName("통신", "  ")).toBe("통신_보고서.pdf");
  });

  it("근거는 카드 이름의 회사와 근거 종류로 부르고, 회사를 모르면 카드 이름을 쓴다", () => {
    const blocks: ReportBlock[] = [
      { id: "t", type: "table", evidenceNo: 1, cardId: "c1" },
      { id: "q", type: "quote", evidenceNo: 2, cardId: "c2" },
      { id: "n", type: "quote", evidenceNo: 3, cardId: "c3" },
      { id: "k", type: "calc", evidenceNo: 4, inputs: [{ cardId: "c1", r: 0, c: 0 }] },
      { id: "m", type: "table", evidenceNo: 5, cardId: "c4" },
    ];
    const d = doc([
      { cardId: "c1", kind: "table", label: "KT 손익계산서", usedInBody: true },
      { cardId: "c2", kind: "doc", label: "LG유플러스 3Q26 IR", usedInBody: true },
      { cardId: "c3", kind: "news", label: "SKT AI 데이터센터 기사", usedInBody: true },
      { cardId: "c4", kind: "table", label: "", usedInBody: true },
    ], blocks);
    expect([...sourceNames(d).values()]).toEqual(["KT 공시", "LGU+ 문서", "SKT 뉴스", "KT 공시", "표 카드"]);
    expect(sourceName({ id: "x", type: "table", caption: "영업이익" }, d)).toBe("영업이익");
  });

  it("쪽에 안 들어가는 덩어리는 다음 쪽으로 넘기고, 쪽보다 큰 덩어리는 잘라 이어 싣는다", () => {
    expect(planPages([100, 100, 100], 250, 5)).toEqual([
      [{ page: 0, y: 0, from: 0, h: 100 }],
      [{ page: 0, y: 105, from: 0, h: 100 }],
      [{ page: 1, y: 0, from: 0, h: 100 }],
    ]);
    expect(planPages([50, 600], 250, 0)).toEqual([
      [{ page: 0, y: 0, from: 0, h: 50 }],
      [{ page: 0, y: 50, from: 0, h: 200 }, { page: 1, y: 0, from: 200, h: 250 }, { page: 2, y: 0, from: 450, h: 150 }],
    ]);
  });

  it("묶음마다 새 쪽에서 시작하고, 제목은 다음 덩어리와 떨어지지 않게 넘긴다", () => {
    expect(planPages([10, 10], 250, 0, new Set([0, 1])).map((s) => s[0]!.page)).toEqual([0, 1]);
    expect(planPages([200, 20, 100], 250, 5, new Set(), new Set([1])).map((s) => s[0]!.page)).toEqual([0, 1, 1]);
  });
});
