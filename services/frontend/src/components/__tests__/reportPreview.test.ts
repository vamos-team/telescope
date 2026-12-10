// #832 [생성하기] 미리보기 논리(docs/ai/agent-report.md 4.3 · 9장). ReportPreviewDialog.vue는 이 함수를 그리기만 한다
import { describe, expect, it } from "vitest";
import { LLM_NOTICE, countsLine, headerState, initialChecked, leftOutLine, previewTitle, toSubmit } from "../reportPreview";
import type { BundlePreview } from "../reportBundle";
import dialogSource from "../ReportPreviewDialog.vue?raw";

const b = (key: string, over: Partial<BundlePreview> = {}): BundlePreview =>
  ({ key, cardIds: [key], memoIds: [key], name: key, counts: { memo: 1, table: 1 }, hasEvidence: true, ...over });

describe("reportPreview", () => {
  it("title and left-out line", () => {
    expect(previewTitle(2)).toBe("보고서 2개를 만듭니다");
    expect(leftOutLine(2)).toBe("메모와 이어지지 않은 카드 2장은 보고서에 넣지 않습니다.");
    expect(leftOutLine(0)).toBeNull();
  });

  it("counts line", () => {
    expect(countsLine(b("a", { counts: { table: 3, memo: 1, compare: 1 } }))).toBe("메모 1 · 표 3 · 비교 1");
  });

  it("bundle without evidence is not checked", () => {
    expect(initialChecked([b("a"), b("x", { hasEvidence: false }), b("c")])).toEqual(["a", "c"]);
  });

  it("only the first five bundles with evidence start checked", () => {
    expect(initialChecked(["a", "b", "c", "d", "e", "f"].map((k) => b(k)))).toEqual(["a", "b", "c", "d", "e"]);
  });

  it("submit keeps only checked bundles in order", () => {
    expect(toSubmit([b("a"), b("b"), b("c")], ["c", "a", "gone"]).map((x) => x.key)).toEqual(["a", "c"]);
  });

  it("header state", () => {
    expect(headerState(true, [b("a")])).toEqual({ ready: false, tip: "보기 전용 계정입니다." });
    expect(headerState(false, [])).toEqual({ ready: false, tip: "메모와 이어진 근거 카드가 없어요" });
    expect(headerState(false, [b("x", { hasEvidence: false })])).toEqual({ ready: false, tip: "메모와 이어진 근거 카드가 없어요" });
    expect(headerState(false, [b("a")]).ready).toBe(true);
  });

  it("LLM notice text", () => {
    expect(LLM_NOTICE).toBe("보고서를 만들 때 카드 내용과 메모가 외부 LLM(OpenAI)으로 보내집니다.");
  });

  it("dialog shows the notice, the error and the limit", () => {
    expect(dialogSource).toMatch(/LLM_NOTICE/);
    expect(dialogSource).toMatch(/role="alert"/);
    expect(dialogSource).toMatch(/한 번에 5개까지 만들 수 있어요/);
    expect(dialogSource).toMatch(/근거 카드가 없습니다/);
  });
});
