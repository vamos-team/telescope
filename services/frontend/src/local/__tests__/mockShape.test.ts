import { describe, expect, it } from "vitest";
import { api } from "../../api";
import { normalizeReview } from "../../sync/analysisSessions";
import { evaluate, mockPrediction, normalizeEvaluation, normalizePredictionResult, type Review } from "../ai";

// 목업 결과가 서버 모양이면 서버용 변환을 거쳐도 값이 그대로다(#564)
const ev = [{ tag: "da", company: api.analysis.focus, label: "감가상각비", value: 590.7, unit: "십억원", period: "1Q26",
  cite: "t#r5c1", card_id: "c1", source: "공시" as const, published_date: "2026-05-15" }];
const review = normalizeReview({ overall: { verdict: "충분", text: "" }, claims: [{ id: "m", text: "주장", verdict: "충분", evidence: [{ cite: "[t#r5c1]" }] }] }) as Review;

describe("목업 결과 모양", () => {
  const raw = mockPrediction(api.analysis, review, ev, "2026년 1분기");
  const parsed = normalizePredictionResult(raw);

  it("질문 · 리포트 · 가정은 서버 변환을 거쳐도 같고 인용은 대괄호, 분기는 2026Q1이다", () => {
    expect(parsed.report).toEqual(raw.report);
    expect(parsed.questions[0].cite).toEqual(["[t#r5c1]"]);
    expect(parsed.assumptions?.[0]).toMatchObject({ cite: "[t#r5c1]", period: "2026Q1", publishedDate: "2026-05-15" });
    expect(parsed.missingInputs).toEqual(["price", "prev_report"]);
  });

  it("평가는 서버 변환을 거쳐도 같다", () => {
    const raw = evaluate(api.analysis, parsed.questions, parsed.assumptions!);
    expect(normalizeEvaluation(raw)).toMatchObject({ ...raw, reports: raw.reports.map((r) => ({ ...r, excerpt: undefined })) });
    expect(raw.target).toMatchObject({ quarter: "2026Q2", label: "2Q26", from: "2026-04-01" });
  });
});
