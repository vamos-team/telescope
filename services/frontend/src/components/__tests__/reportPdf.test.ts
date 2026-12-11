import { describe, expect, it } from "vitest";
import type { ReportBlock, ReportDoc } from "../report";
import { pdfFileName, planPages, sourceName, sourceNames } from "../reportPdf";

const doc = (basis: ReportDoc["basis"], blocks: ReportBlock[]): ReportDoc => ({
  title: "t", lead: "", bundleName: "b", quarter: "2026Q3", asOfDate: "2026-12-10", sections: [{ heading: "h", blocks }],
  notes: [], opinions: [], opinionsSkippedReason: null, aiCards: [], appendix: [], basis, warnings: [],
});

describe("reportPdf", () => {
  it("파일 이름은 보고서 제목이고 띄어쓰기를 그대로 둔다. 캔버스 이름은 넣지 않는다", () => {
    expect(pdfFileName([{ title: "SKT 영업이익 41.1% 감소", bundleName: "SKT 해킹" }])).toBe("SKT 영업이익 41.1% 감소.pdf");
  });

  it("여러 편이면 첫 제목 외 N편", () => {
    const runs = [{ title: "SKT 영업이익 감소" }, { title: "SKT 앤트로픽 지분투자" }, { title: "KT 수익성" }];
    expect(pdfFileName(runs)).toBe("SKT 영업이익 감소 외 2편.pdf");
  });

  it("파일에 못 쓰는 글자는 띄어쓰기로 바꾸고 이어진 공백은 하나로 줄인다", () => {
    expect(pdfFileName([{ title: ' KT/수익성: "1분기"  비교? ' }])).toBe("KT 수익성 1분기 비교.pdf");
    expect(pdfFileName([{ title: "줄\n바꿈\t제목" }])).toBe("줄 바꿈 제목.pdf");
  });

  it("제목이 비면 묶음 이름, 그것도 비면 보고서", () => {
    expect(pdfFileName([{ title: "  ", bundleName: "SKT 해킹 사태 원인" }])).toBe("SKT 해킹 사태 원인.pdf");
    expect(pdfFileName([{ title: null, bundleName: "" }])).toBe("보고서.pdf");
    expect(pdfFileName([])).toBe("보고서.pdf");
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
