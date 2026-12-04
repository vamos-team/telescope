import { expect, it } from "vitest";
import { defaultDocQuarter, filingQuarter, statementOf, docAfterCutoff, docQuarter, docQuarters, docRceptNo, docTitle, groupDocsByKind, type Doc } from "../api";

const makeDoc = (patch: Partial<Doc>): Doc => ({
  id: "1",
  kind: "ir",
  company: "SKT",
  title: "",
  publisher: "회사 IR",
  date: "2026-05-08",
  summary: "",
  figures: [],
  url: "",
  tags: [],
  ...patch,
});

it("문서 분기는 documentKey를 우선하고, 없으면 IR·공시 원문 제목에서 읽는다", () => {
  expect(docQuarter(makeDoc({ documentKey: "ir:0159023:2026Q1", title: "제목에 분기 없음" }))).toBe("1Q26");
  expect(docQuarter(makeDoc({ documentKey: "ir:0159023:2025Q4", title: "1Q26 실적발표" }))).toBe("4Q25");
  expect(docQuarter(makeDoc({ title: "1Q26 실적발표 — 설비투자와 가이던스" }))).toBe("1Q26");
  expect(docQuarter(makeDoc({ title: "SK텔레콤 2026년 1분기 실적발표" }))).toBe("1Q26");
  expect(docQuarter(makeDoc({ title: "26년 3분기 실적" }))).toBe("3Q26");
  expect(docQuarter(makeDoc({ title: "KT 2025Q2 실적" }))).toBe("2Q25");
  expect(docQuarter(makeDoc({ kind: "dart", documentKey: "dart:20261114000123", title: "분기보고서 (2026.09)" }))).toBe("3Q26");
  expect(docQuarter(makeDoc({ kind: "dart", title: "반기보고서 (2026.06)" }))).toBe("2Q26");
  expect(docQuarter(makeDoc({ kind: "dart", title: "사업보고서 (2025.12)" }))).toBe("4Q25");
  expect(docQuarter(makeDoc({ kind: "ar", title: "AI 데이터센터 투자 회수 시점 점검" }))).toBeNull();
  expect(docTitle(makeDoc({ documentKey: "ir:0159023:2026Q2", title: "실적발표" }))).toBe("SKT 2Q26");
});

it("기준 시점 이후 판정은 발행일과 문서 대상 분기를 함께 본다", () => {
  const ir1q = makeDoc({ title: "SKT 1Q26 실적발표", date: "2026-05-08" });
  expect(docAfterCutoff(ir1q, "2026년 1분기")).toBe(true);   // 발행일이 2Q26
  expect(docAfterCutoff(ir1q, "2026년 2분기")).toBe(false);
  const dart3q = makeDoc({ kind: "dart", title: "분기보고서 (2026.09)", date: "2026-03-10" });
  expect(docAfterCutoff(dart3q, "2026년 1분기")).toBe(true); // 대상 분기가 3Q26
  expect(docAfterCutoff(makeDoc({ title: "사업보고서 (2025.12)", date: "2026-03-18" }), "2026년 1분기")).toBe(false);
  expect(docAfterCutoff(ir1q, undefined)).toBe(false);
});

it("공시 원문(dart) documentKey에서 14자리 접수번호를 꺼낸다", () => {
  expect(docRceptNo(makeDoc({ kind: "dart", documentKey: "dart:20260318000532" }))).toBe("20260318000532");
  expect(docRceptNo(makeDoc({ kind: "prelim", documentKey: "prelim:20260428000123" }))).toBeNull();
  expect(docRceptNo(makeDoc({ kind: "ir", documentKey: "ir:0159023:2026Q1" }))).toBeNull();
  expect(docRceptNo(makeDoc({ kind: "dart", documentKey: "dart:1234" }))).toBeNull();
  expect(docRceptNo(makeDoc({ kind: "dart", documentKey: null }))).toBeNull();
});

it("통합 검색 IR·AR 묶기는 회사 + 종류 한 줄로 묶고 최신 분기·발행일 순으로 정렬한다", () => {
  const docs = [
    makeDoc({ id: "a", company: "SKT", kind: "ir", title: "SKT 2025년 4분기 실적발표", date: "2026-02-05" }),
    makeDoc({ id: "b", company: "KT", kind: "dart", title: "사업보고서 (2025.12)", date: "2026-03-15" }),
    makeDoc({ id: "c", company: "SKT", kind: "ir", title: "SKT 2026년 1분기 실적발표", date: "2026-05-08" }),
    makeDoc({ id: "d", company: "SKT", kind: "dart", title: "분기보고서 (2026.03)", date: "2026-05-14" }),
    makeDoc({ id: "c", company: "SKT", kind: "ir", title: "중복 ID", date: "2026-05-08" }),
  ];
  const groups = groupDocsByKind(docs);
  expect(groups.map((g) => g.key)).toEqual(["SKT|ir", "KT|dart", "SKT|dart"]);
  expect(groups[0].doc.id).toBe("c");
  expect(groups[0].versions.map((v) => v.id)).toEqual(["c", "a"]);
  expect(groups[1].versions).toHaveLength(1);
});

it("IR·공시 탭 분기 목록은 최신순 + 기타를 끝에 두고, 기본은 기준 시점 분기 → 그 이하 최신 분기", () => {
  const qs = docQuarters([
    makeDoc({ title: "1Q26 실적발표" }),
    makeDoc({ kind: "dart", title: "분기보고서 (2026.09)" }),
    makeDoc({ title: "4Q25 실적발표" }),
    makeDoc({ kind: "ar", title: "분기 없는 리포트" }),
    makeDoc({ title: "SK텔레콤 2026년 1분기 실적발표" }),
  ]);
  expect(qs).toEqual(["3Q26", "1Q26", "4Q25", "기타"]);
  expect(defaultDocQuarter(qs, "1Q26")).toBe("1Q26");
  expect(defaultDocQuarter(qs, "2Q26")).toBe("1Q26");
  expect(defaultDocQuarter(qs)).toBe("3Q26");
  expect(defaultDocQuarter([], "1Q26")).toBeUndefined();
});

it("공시 탭 재무제표: 공시 표의 분기와 재무제표 종류를 읽고 주석 표는 뺀다", () => {
  expect(filingQuarter({ table_id: "20260515000123:D210000", period: "2026-03-31" })).toBe("1Q26");
  expect(filingQuarter({ table_id: "SKT_2026Q1:2:1", period: "" })).toBe("1Q26");
  expect(filingQuarter({ table_id: "x:1", period: "당분기" })).toBeNull();
  expect(statementOf({ table_id: "20260515000123:D210000", title: "재무상태표" })).toBe("재무상태표");
  expect(statementOf({ table_id: "20260515000123:D320005", title: "손익계산서" })).toBe("손익계산서");
  expect(statementOf({ table_id: "20260515000123:D410000", title: "포괄손익계산서" })).toBe("손익계산서");
  expect(statementOf({ table_id: "20260515000123:D520000", title: "현금흐름표" })).toBe("현금흐름표");
  expect(statementOf({ table_id: "KT_2026Q1:0:1", title: "2-1. 연결 재무상태표" })).toBe("재무상태표");
  expect(statementOf({ table_id: "KT_2026Q1:2:1", title: "22. 영업비용 (연결)" })).toBeNull();
});
