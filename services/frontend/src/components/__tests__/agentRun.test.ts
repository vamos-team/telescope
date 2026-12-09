// #674 리뷰: 남은 다시 생성 대상(regen)이 하단 바 버튼 실행을 가로채지 않는다
import { describe, expect, it } from "vitest";
import { regenFor, regenTarget, updateApplied, type Regen } from "../agentRun";
import type { Card } from "../../stores/canvas";
import appSource from "../../App.vue?raw";

const summary: Card = { id: "s", kind: "summary", summaryRunId: 7, text: "", x: 0, y: 0 };
const view: Card = { id: "v", kind: "analyst_view", analystViewRunId: 3, text: "", x: 0, y: 0 };
const rgSummary: Regen = { kind: "summary", cardId: "s", sources: ["a"] };
const fn = (name: string, next: string) => appSource.slice(appSource.indexOf(`function ${name}(`), appSource.indexOf(next));

describe("다시 생성 대상은 같은 Agent의 실행에서만 쓴다", () => {
  it("요약 카드의 다시 생성 대상은 애널리스트 실행에 쓰지 않고, 결과를 다른 종류 카드에 덮어쓰지 않는다", () => {
    expect(regenFor(rgSummary, "summary")).toBe(rgSummary);
    expect(regenFor(rgSummary, "analyst_view")).toBeNull();
    expect(regenFor(null, "summary")).toBeNull();
    expect(regenTarget(rgSummary, "summary", [summary, view])).toBe("s");
    expect(regenTarget(rgSummary, "analyst_view", [summary, view])).toBe("");          // 다른 종류: 새로 놓는다
    expect(regenTarget({ ...rgSummary, cardId: "v" }, "summary", [summary, view])).toBe("");  // 대상 카드 종류가 다르면 쓰지 않는다
    expect(regenTarget(rgSummary, "summary", [view])).toBe("");                         // 대상 카드가 지워짐
  });

  it("카드가 새 실행 번호를 가리키지 않으면 반영되지 않은 것으로 본다(성공으로 알리지 않음)", () => {
    expect(updateApplied([{ ...summary, summaryRunId: 8 }], "s", "8")).toBe(true);
    expect(updateApplied([summary], "s", "8")).toBe(false);
    expect(updateApplied([view], "s", "8")).toBe(false);
    const run = fn("runAi", "async function submitPrompt(");
    expect(run).toContain('if (!updateApplied(cv.cards, cardId, run.id)) { agentFeedback.value = { kind: "error", text:');
    expect(run.indexOf("if (!updateApplied(")).toBeLessThan(run.indexOf("finalizeAi(kind, cardId, sid, cid);"));
  });
});

describe("남은 regen이 버튼 실행을 가로채지 않는다", () => {
  it("하단 바 버튼은 남은 다시 생성 대상 · 묻기 · 저장 실패를 비우고 누른 Agent를 새로 시작한다", () => {
    expect(appSource).toContain(`@click="pressDock('summary')">`);
    expect(appSource).toContain(`@click="pressDock('analyst')">`);
    expect(appSource).toContain(`startFromDock(t === "summary" ? "summary" : "analyst_view");`);
    expect(fn("startFromDock", "function confirmAgentNote(")).toMatch(/regen\.value = null; agentAsk\.value = null; aiSaveFailed\.value = null; agentFeedback\.value = null;\s*startAgent\(kind\);/);
  });

  it("실행은 다시 생성 대상을 꺼내 쓰고 바로 비운다(실패 · 취소 · 저장 실패 뒤에 남지 않음), 놓은 뒤 regen을 다시 채우지 않는다", () => {
    const run = fn("runAi", "async function submitPrompt(");
    expect(run).toMatch(/const r = regenOf\(kind\);\s*regen\.value = null;/);
    expect(run).toContain("const ids = [...(r?.sources ?? pickedEvidence.value)];");
    expect(run).not.toMatch(/regen\.value = \{/);
    expect(run).toContain("(!regenOf(kind) && agentActions.value[");  // 버튼 조건 예외는 같은 종류의 다시 생성일 때만
  });

  it("근거가 없는 다시 생성은 대상을 남기지 않고, 다른 Agent의 대상은 시작할 때 버린다", () => {
    expect(fn("regenerateAi", "function finalizeAi(")).toMatch(/if \(!sources\.length\) \{ regen\.value = null;/);
    const start = fn("startAgent", "function startFromDock(");
    expect(start).toContain("if (regen.value && regen.value.kind !== kind) regen.value = null;");
    expect(start).toContain("if (!rg && agentActions.value[");
  });

  it("실패 뒤 다시 시도는 같은 대상(다시 생성이면 그 카드)으로 다시 실행한다", () => {
    expect(appSource).toMatch(/function retryAgent\(\) \{[\s\S]*?regen\.value = lastAi\.regen;\s*startAgent\(lastAi\.kind, lastAi\.company\);/);
  });
});
