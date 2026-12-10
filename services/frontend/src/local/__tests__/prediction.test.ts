import { expect, it } from "vitest";
import { api } from "../../api";
import {
  analysisMd,
  formatMissingInputs,
  normalizePredictionResult,
  sessionCiteOf,
  sortQuestions,
  stripCiteBrackets,
  type Session,
} from "../ai";
import { citeFullName, citeGroups, shortCiteName } from "../../components/summaryCard";

it("근거 ID 대괄호를 정식 스키마와 로컬 목업 양쪽에서 정규화한다", () => {
  expect(stripCiteBrackets("[doc:41]")).toBe("doc:41");
  expect(stripCiteBrackets("doc:41#f2")).toBe("doc:41#f2");
  expect(stripCiteBrackets("[20260318000532:D320000#r5c1]")).toBe("20260318000532:D320000#r5c1");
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

it("analysisMd는 근거 ID 대신 출처 태그 링크를 쓰고, 근거 ID는 파일 끝 정의에만 이중 대괄호 없이 남긴다(#743)", () => {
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

  const md = analysisMd(api.analysis, session, "SKT 1Q26", "http://x/#/canvas/1");
  const [body, defs] = md.split("<!-- 근거 목록");
  expect(md).toContain("리포트 제목");
  expect(md).toContain("투자 요지 본문");
  // 본문에는 근거 ID가 없고 출처 태그 이름의 참조식 링크만 있다
  expect(body).not.toMatch(/doc:41|#r5c1/);
  expect(body).toContain("| 감가상각비 | 2026Q1 | 590.7 | [SKT 공시][근거1] |");
  expect(body).toMatch(/- 근거: \[[^\]]+\]\[근거2\]/);
  expect(body).toContain("- 미리 준비할 근거: [SKT 공시][근거3]");
  // 정의(렌더링하면 안 보임)의 제목에 근거 ID가 남는다
  expect(defs).toContain("[doc:41]");
  expect(defs).toContain("[20260318000532:D320000#r5c1]");
  expect(defs).toContain("<http://x/#/canvas/1>");
  expect(md).not.toContain("[[");
  expect(md).toContain("주가 · 직전 리포트 자료는 이번 분석에 반영되지 않았습니다.");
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

it("sessionCiteOf는 주장 근거의 이름을 먼저 쓰고, 모르면 근거 ID 모양으로 출처를 짓는다(#743)", () => {
  const of = sessionCiteOf({ claims: [{ evidence: [{ cite: "[t9#r0c0]", label: "LGU+ 매출 1조원", source: "공시" }] } as never] });
  expect(shortCiteName(of("t9#r0c0"))).toBe("LGU+ 공시");
  expect(of("[dash:none#a@2025]").source).toBe("대시보드");
  expect(of("[doc:nope]").source).toBe("문서");
  expect(shortCiteName(of("[unknown#r1c1]"))).toBe("공시");
});

it("sessionCiteOf는 표가 캐시에 없어도 같은 접수번호의 주장 근거 · 공시 원문에서 회사를 찾는다(#743)", () => {
  const of = sessionCiteOf({ claims: [{ evidence: [{ cite: "[20990101000001:D100000#r0c0]", label: "KT 영업수익 1조원", source: "공시" }] } as never] });
  expect(shortCiteName(of("[20990101000001:D999999#r2c1]"))).toBe("KT 공시");
  api.docs.set("t-dart", { id: "t-dart", kind: "dart", company: "SKT", title: "사업보고서", publisher: "DART", date: "2099-01-02", documentKey: "dart:20990102000002" } as never);
  try { expect(shortCiteName(of("[20990102000002:D999999#r0c0]"))).toBe("SKT 공시"); }
  finally { api.docs.delete("t-dart"); }
  expect(shortCiteName(of("[20990103000003:D999999#r0c0]"))).toBe("공시");
  // 회사를 모르는 근거끼리는 합치지 않고, 툴팁 이름은 근거 ID로 구별한다
  const unknown = ["[20990103000003:D999999#r0c0]", "[20990104000004:D999999#r0c0]"].map(of);
  expect(citeGroups(unknown)).toHaveLength(2);
  expect(unknown.map(citeFullName)).toEqual(["공시 · 20990103000003:D999999#r0c0", "공시 · 20990104000004:D999999#r0c0"]);
});

it("analysisMd의 지적은 카드 ID 대신 카드 이름으로 카드마다 한 줄이다(#743)", () => {
  const session = {
    id: "a2", at: "2026-12-01T00:00:00.000Z", sig: "s", cards: 2, quarter: "2026년 1분기",
    review: { memos: [], claims: [], overall: { verdict: "부족", text: "부족" }, insights: [], note: "",
      findings: [{ cardId: "uuid-1", level: "bad", text: "근거 부족", ref: "x" }, { cardId: "uuid-1", level: "warn", text: "다른 카드와 연결 없음", ref: "check" },
        { cardId: "uuid-gone", level: "warn", text: "다른 카드와 연결 없음", ref: "check" }] },
    questions: null, assume: [], eval: null,
  } as Session;
  const md = analysisMd(api.analysis, session, "p", "#", (id) => (id === "uuid-1" ? "SKT 연결손익계산서" : "삭제된 카드"));
  expect(md).toContain("- SKT 연결손익계산서: 근거 부족 · 다른 카드와 연결 없음");
  expect(md).toContain("- 삭제된 카드: 다른 카드와 연결 없음");
  expect(md).not.toContain("uuid-");
});
