import { expect, it } from "vitest";
import { mergeSessions, normalizeReview, quarterOfAsOf, serverSession } from "../analysisSessions";
import type { ServerAnalysis } from "../http";
import type { Review, Session } from "../../local/ai";

const review = { overall: { verdict: "보통", text: "총평" }, memos: [], claims: [], findings: [], insights: [], note: "" } as unknown as Review;
const detail = (extra: Partial<ServerAnalysis> = {}): ServerAnalysis => ({
  id: 55, canvasId: 13, jobId: 101, status: "SUCCEEDED", errorMessage: null, asOfDate: "2026-03-31", userInput: null,
  requestedBy: 7, canvasLastSeq: 12, createdAt: "2026-12-01T10:00:00", warnings: [], skippedCards: [], droppedCiteCount: 0,
  review, questions: null, assumptions: null, missingInputs: null, ...extra,
});
const ctx = { sig: "now-sig", currentSeq: 12, creator: "박망" };

it("기준 시점(분기 말일)을 캔버스 분기 표기로 바꾼다", () => {
  expect(quarterOfAsOf("2026-03-31")).toBe("2026년 1분기");
  expect(quarterOfAsOf("2025-12-31")).toBe("2025년 4분기");
  expect(quarterOfAsOf("모름")).toBe("모름");
});

it("검토 결과가 없는 분석(진행 중 · 실패)은 세션이 되지 않는다", () => {
  expect(serverSession(detail({ review: null }), ctx)).toBeNull();
});

it("질문을 만든 적이 없으면 질문 대기(null), 만들었는데 0개면 빈 목록이다", () => {
  const waiting = serverSession(detail(), ctx)!;
  expect(waiting).toMatchObject({ id: "a55", serverId: "55", at: "2026-12-01T10:00:00", quarter: "2026년 1분기", questions: null,
    assume: [], by: "박망", review });

  const empty = serverSession(detail({ questions: [], assumptions: [] }), ctx)!;
  expect(empty.questions).toEqual([]);
});

it("검토 기준(userInput)을 세션에 싣고, 비었거나 공백뿐이면 싣지 않는다", () => {
  expect(serverSession(detail({ userInput: "  5G 가입자 증가가 매출로 이어지는지  " }), ctx)!.userInput).toBe("5G 가입자 증가가 매출로 이어지는지");
  expect(serverSession(detail({ userInput: "   " }), ctx)!.userInput).toBeUndefined();
  expect(serverSession(detail(), ctx)!.userInput).toBeUndefined();
});

it("질문 · 가정 · 빠진 입력을 화면 모양으로 싣는다", () => {
  const s = serverSession(detail({
    questions: [{ id: "q1", topic: "", q: "감가상각비는?", why: "이유", level: "높음", cite: ["[doc:41]"], tags: ["da"] }] as never,
    assumptions: [{ id: "a1", tag: "da", name: "감가상각비", value: 1.5, cite: "[doc:41]", period: "2025Q4", publishedDate: "2026-03-10" }] as never,
    missingInputs: ["price"],
  }), ctx)!;

  expect(s.questions).toEqual([{ topic: "주요 쟁점", q: "감가상각비는?", why: "이유", level: "높음", cite: ["[doc:41]"], tags: ["da"] }]);
  expect(s.assume).toMatchObject([{ tag: "da", name: "감가상각비", value: 1.5 }]);
  expect(s.missingInputs).toEqual(["price"]);
});

it("분석한 캔버스 상태가 지금과 같으면 지금 서명을, 다르거나 모르면 이전 캔버스로 본다", () => {
  expect(serverSession(detail(), ctx)!.sig).toBe("now-sig");
  expect(serverSession(detail({ canvasLastSeq: 9 }), ctx)!.sig).toBe("server:9");
  expect(serverSession(detail(), { ...ctx, currentSeq: null })!.sig).toBe("server:12");
});

it("이 브라우저에서 만든 분석이면 저장해 둔 서명 · 업데이트 묶음 · 분기를 이어 쓴다", () => {
  const local = { id: "a55", serverId: "55", base: "a40", sig: "my-sig", cards: 4, quarter: "2026년 1분기" } as Session;

  expect(serverSession(detail({ canvasLastSeq: 9 }), { ...ctx, local })).toMatchObject({ base: "a40", sig: "my-sig", cards: 4 });
});

it("합칠 때 읽는 동안 만든 세션은 앞에 남기고, 읽는 동안 붙인 질문은 지우지 않는다", () => {
  const base = serverSession(detail(), ctx)!;
  const asked = { ...base, questions: [{ topic: "t", q: "질문", why: "", level: "보통" as const, cite: [] }] };
  const added = { ...base, id: "a77", serverId: "77" };
  const gone = { ...base, id: "a40", serverId: "40" };  // 읽기 전부터 있던 것: 서버 목록에 없으면(숨김 등) 다시 넣지 않음

  const merged = mergeSessions([base], [added, asked, gone], new Set(["a55", "a40"]));

  expect(merged.map((s) => s.id)).toEqual(["a77", "a55"]);
  expect(merged[1].questions).toEqual(asked.questions);
});

it("합칠 때 읽는 동안 끝난 평가는 서버의 평가 전 결과로 덮지 않는다", () => {
  const base = serverSession(detail(), ctx)!;
  const ev = { target: { label: "2Q26" }, issueBasis: null, summary: "", reports: [], issues: [], matches: [], missed: [], checks: [],
    precision: null, recall: null, warnings: [], evaluatedAt: "2026-10-01T00:00:00Z" };

  expect(mergeSessions([base], [{ ...base, eval: ev }], new Set(["a55"]))[0].eval).toBe(ev);
  expect(mergeSessions([{ ...base, eval: { ...ev, evaluatedAt: "2026-10-02T00:00:00Z" } }], [{ ...base, eval: ev }],
    new Set(["a55"]))[0].eval?.evaluatedAt).toBe("2026-10-02T00:00:00Z");
  expect(mergeSessions([{ ...base, eval: { ...ev, evaluatedAt: "2026-10-01T00:00:00Z" } }],
    [{ ...base, eval: { ...ev, evaluatedAt: "2026-10-01T00:00:00.100Z" } }], new Set(["a55"]))[0].eval?.evaluatedAt)
    .toBe("2026-10-01T00:00:00.100Z");
});

it("서버 검토 결과에 빠진 필드(인사이트 news 등)를 기본값으로 채워 화면이 멈추지 않게 한다", () => {
  const r = normalizeReview({
    overall: { verdict: "보통", text: "총평" },
    claims: [{ id: "c1", text: "가짜 주장", source: "사용자 주장", verdict: "충분", evidence: [{ cite: "[doc:41]", publishedDate: "2026-03-10" }] }, "잘못된 값"],
    findings: [{ cardId: "t1", level: "warn", text: "지적" }],
    insights: [{ id: "moves", title: "인사이트", facts: [{ text: "사실", cite: "[doc:41]" }], ai: "" }],
  });

  expect(r.claims).toHaveLength(1);
  expect(r.claims[0]).toMatchObject({ from: "사용자 주장", tags: [], verdict: "충분", evidence: [{ cite: "[doc:41]", label: "[doc:41]", source: "" }] });
  expect(r.findings[0].ref).toBe("");
  expect(r.insights[0].news).toEqual([]);
  expect(r.memos).toEqual([]);
  expect(r.note).toBe("");
  expect(normalizeReview(null)).toMatchObject({ overall: { verdict: "보통", text: "" }, claims: [], insights: [] });
});
