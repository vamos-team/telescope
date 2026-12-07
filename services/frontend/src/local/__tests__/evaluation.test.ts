import { describe, expect, it } from "vitest";
import { evalSummary, issueReports, normalizeEvaluation } from "../ai";

const server = {
  schemaVersion: 1,
  target: { quarter: "2026Q2", label: "2Q26", company: "SK텔레콤", from: "2026-07-01", to: "2026-09-30", asOfDate: "2026-09-30" },
  issueBasis: "report", summary: "",
  reports: [{ id: "r1", nid: "95120", broker: "삼성증권", publishedDate: "2026-08-08", title: "정상화", url: "https://stock.naver.com/x", targetPrice: 115000 }],
  issues: [{ id: "i1", title: "마케팅비", reports: ["r1"] }, { id: "i2", title: "배당", reports: ["r1"] }],
  matches: [{ questionId: "q1", question: "마케팅비는?", issueId: "i1", verdict: "hit", reason: "" },
    { questionId: "q2", question: "CapEx는?", issueId: null, verdict: "off", reason: "" }],
  missed: [{ issueId: "i2", kind: "not_asked", claims: ["c1"], reason: "" }],
  checks: [{ tag: "rev", name: "매출액", period: "2026Q1", value: 4300.1, actual: 4420.5, diff: -2.7, ok: true }, { tag: "opi", value: null }],
  precision: 50, recall: 50, meta: { warnings: ["경고"] },
};

describe("normalizeEvaluation", () => {
  it("서버 평가 결과를 화면 모양으로 읽는다", () => {
    const e = normalizeEvaluation(server)!;
    expect(e.target.label).toBe("2Q26");
    expect(e.checks).toHaveLength(1);
    expect(e.warnings).toEqual(["경고"]);
    expect(issueReports(e, "i1").map((r) => `${r.broker} ${r.publishedDate}`)).toEqual(["삼성증권 2026-08-08"]);
    expect(evalSummary(e)).toBe("예상 질문 2개 중 1개를 맞혔고 1개는 리포트에서 다루지 않았어요. 리포트 쟁점 2개 중 1개는 예측하지 못했어요.");
  });

  it("예전 데모 모양(matches 없음)은 평가 전으로 본다", () => {
    expect(normalizeEvaluation({ hit: [], off: [], missed: [], checks: [], precision: 0, recall: 0 })).toBeNull();
    expect(normalizeEvaluation(null)).toBeNull();
  });

  it("리포트가 없으면 쟁점 대조 없이 안내한다", () => {
    const e = normalizeEvaluation({ ...server, issueBasis: null, reports: [], issues: [], matches: [], missed: [], precision: null, recall: null })!;
    expect(e.issueBasis).toBeNull();
    expect(evalSummary(e)).toContain("리포트가 없어");
  });
});
