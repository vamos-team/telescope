import { expect, it } from "vitest";
import { api } from "../../api";
import {
  analysisMd,
  formatCiteBracket,
  formatMissingInputs,
  normalizePredictionResult,
  sortQuestions,
  reportMd,
  stripCiteBrackets,
  type Session,
} from "../ai";

it("근거 ID 대괄호를 정식 스키마와 로컬 목업 양쪽에서 정규화한다", () => {
  expect(stripCiteBrackets("[doc:41]")).toBe("doc:41");
  expect(stripCiteBrackets("doc:41#f2")).toBe("doc:41#f2");
  expect(stripCiteBrackets("[20260318000532:D320000#r5c1]")).toBe("20260318000532:D320000#r5c1");
  expect(formatCiteBracket("[doc:41]")).toBe("[doc:41]");
  expect(formatCiteBracket("doc:41")).toBe("[doc:41]");
});

it("정식 PREDICTION 결과 스키마를 검증하고 missingInputs 중복·영문 키를 정리한다", () => {
  const parsed = normalizePredictionResult({
    schemaVersion: 1,
    report: {
      title: "AI 데이터센터 성장에도 비용 부담 지속",
      summary: "매출은 증가했으나 감가상각비 부담이 이어집니다.",
      sections: [
        { heading: "감가상각 부담", body: "설비투자 확대가 비용에 반영됩니다.", cite: ["[20260318000532:D320000#r5c1]", "[doc:41]"] },
      ],
    },
    questions: [
      { topic: "AI DC 수익성", tags: ["da"], q: "감가상각비 증가가 연간 마진에 미치는 영향은?", why: "투자 회수 시점 확인", level: "높음", cite: ["[20260318000532:D320000#r5c1]"] },
    ],
    assumptions: [
      { tag: "da", name: "감가상각비", value: 590.7, cite: "[20260318000532:D320000#r5c1]", period: "2026Q1", publishedDate: "2026-05-07" },
      { tag: "zero", name: "영값", value: 0, cite: "[x#r0c0]", period: "2026Q1" },
      { tag: "str", name: "문자숫자", value: "123.4", cite: "[x#r1c0]", period: "2026Q1" },
      { tag: "nullv", name: "누락null", value: null, cite: "[x#r2c0]", period: "2026Q1" },
      { tag: "emptyv", name: "빈문자", value: "", cite: "[x#r3c0]", period: "2026Q1" },
      { tag: "spacev", name: "공백문자", value: "   ", cite: "[x#r4c0]", period: "2026Q1" },
      { tag: "bad", name: "깨진값", value: "NaN", cite: "[x#r5c0]", period: "2026Q1" },
    ],
    meta: {
      signals: { missingInputs: ["price", "주가", "prev_report", "잠정실적"] },
    },
  });

  expect(parsed.report?.title).toBe("AI 데이터센터 성장에도 비용 부담 지속");
  expect(parsed.report?.sections).toHaveLength(1);
  expect(parsed.questions).toHaveLength(1);
  expect(parsed.assumptions?.map((a) => [a.tag, a.value])).toEqual([
    ["da", 590.7],
    ["zero", 0],
    ["str", 123.4],
  ]);
  expect(formatMissingInputs(parsed.missingInputs)).toBe("주가 · 직전 리포트 · 잠정실적");
});

it("questions 배열이 없는 잘못된 예측 응답은 거부한다", () => {
  expect(() => normalizePredictionResult(null)).toThrow("예측 응답 형식이 올바르지 않습니다.");
  expect(() => normalizePredictionResult({ report: { title: "제목" } })).toThrow("예측 응답에 예상 질문 목록이 없습니다.");
});

it("reportMd와 analysisMd는 대괄호가 있는 cite를 이중 대괄호 없이 내보낸다", () => {
  const session: Session & { questions: NonNullable<Session["questions"]> } = {
    id: "a1",
    at: "2026-12-01T00:00:00.000Z",
    sig: "s1",
    cards: 3,
    quarter: "2026년 1분기",
    review: { memos: [], claims: [], overall: { verdict: "충분", text: "충분합니다." }, findings: [], insights: [], note: "" },
    report: {
      title: "리포트 제목",
      summary: "투자 요지 본문",
      sections: [{ heading: "핵심 쟁점 1", body: "본문", cite: ["[doc:41]"] }],
    },
    questions: [{ topic: "AI DC", tags: ["da"], q: "질문?", why: "관점", level: "높음", cite: ["[20260318000532:D320000#r5c1]"] }],
    assume: [{ tag: "da", name: "감가상각비", value: 590.7, cite: "[20260318000532:D320000#r5c1]", period: "2026Q1" }],
    eval: null,
    missingInputs: ["주가", "직전 리포트"],
  };

  const rmd = reportMd(api.analysis, session, "SKT 1Q26");
  const amd = analysisMd(api.analysis, session, "SKT 1Q26");
  for (const md of [rmd, amd]) {
    expect(md).toContain("리포트 제목");
    expect(md).toContain("투자 요지 본문");
    expect(md).toContain("[doc:41]");
    expect(md).toContain("[20260318000532:D320000#r5c1]");
    expect(md).not.toContain("[[");
    expect(md).toContain("주가 · 직전 리포트 자료는 이번 분석에 반영되지 않았습니다.");
  }
});

it("Markdown 질문 번호는 화면과 같은 중요도 순서(sortQuestions)를 따른다", () => {
  const q = (topic: string, level: string) => ({ topic, q: `${topic}?`, why: "", level, cite: [] });
  const qs = [q("가", "보통"), q("나", "높음"), q("다", "보통")];
  expect(sortQuestions(qs).map((x) => x.topic)).toEqual(["나", "가", "다"]);
  const md = analysisMd(api.analysis, {
    id: "a2", at: "2026-12-01T00:00:00.000Z", sig: "s", cards: 1, quarter: "1Q26",
    review: { memos: [], claims: [], overall: { verdict: "충분", text: "" }, findings: [], insights: [], note: "" },
    questions: qs, assume: [], eval: null,
  }, "c");
  expect(md.indexOf("> 나?")).toBeLessThan(md.indexOf("> 가?"));
  expect(md).toMatch(/#### Q1\. .*\(중요도 높음\)/);
});
