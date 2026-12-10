// #713 방금 만든 AI 카드의 글로우 · 스텔라 별: 언제 켜지고 언제 꺼지는지
import { readFileSync } from "node:fs";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { effectScope, reactive } from "vue";
import { FRESH_MS, clearFresh, endFresh, endFreshOnSelect, freshCards, markFresh, noteAiEvent } from "../freshAi";
import appSource from "../../App.vue?raw";
import markSource from "../nodes/AiMark.vue?raw";
import summaryNode from "../nodes/SummaryNode.vue?raw";
import analystNode from "../nodes/AnalystViewNode.vue?raw";
import storeSource from "../../stores/canvas.ts?raw";

const css = readFileSync(new URL("../../styles/domains/canvas.css", import.meta.url), "utf8");

describe("방금 만든 AI 카드", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => { clearFresh(); vi.useRealTimers(); });

  it("처음에는 아무 카드에도 표시가 없다(캔버스를 열 때)", () => {
    expect(Object.keys(freshCards)).toEqual([]);
  });

  it("AI 카드를 놓거나 다시 생성한 조작만 켠다", () => {
    for (const type of ["add_summary", "update_summary", "add_analyst_view", "update_analyst_view"]) noteAiEvent({ type, card_id: type });
    for (const type of ["add_card", "add_memo", "move_card", "remove_card"]) noteAiEvent({ type, card_id: type });
    noteAiEvent({ type: "add_summary" });
    expect(Object.keys(freshCards)).toEqual(["add_summary", "update_summary", "add_analyst_view", "update_analyst_view"]);
  });

  it("8~10초 뒤 꺼지고, 다시 생성하면 시간을 다시 잰다", () => {
    expect(FRESH_MS).toBeGreaterThanOrEqual(8000);
    expect(FRESH_MS).toBeLessThanOrEqual(10000);
    markFresh("a");
    vi.advanceTimersByTime(FRESH_MS - 1);
    expect(freshCards.a).toBe(true);
    markFresh("a");
    vi.advanceTimersByTime(FRESH_MS - 1);
    expect(freshCards.a).toBe(true);
    vi.advanceTimersByTime(1);
    expect(freshCards.a).toBeUndefined();
  });

  it("사용자가 카드를 고르면 바로 꺼지고 다른 카드는 그대로다", () => {
    markFresh("a"); markFresh("b");
    endFresh("a");
    expect(Object.keys(freshCards)).toEqual(["b"]);
  });

  const selection = () => {
    const cv = reactive({ focus: null as string | null, active: null as string | null, selected: [] as string[] });
    const scope = effectScope();
    scope.run(() => endFreshOnSelect(cv, () => "a"));
    return { cv, scope };
  };

  it("드래그 선택 · 키보드 · 근거 이동 어느 쪽이든 그 카드가 골라지거나 강조되면 꺼진다", () => {
    const { cv, scope } = selection();
    for (const pick of [() => { cv.selected = ["b", "a"]; }, () => { cv.active = "a"; }, () => { cv.focus = "a"; }]) {
      cv.focus = null; cv.active = null; cv.selected = [];
      markFresh("a");
      cv.selected = ["b"];  // 다른 카드를 고른 것은 상관없다
      expect(freshCards.a).toBe(true);
      pick();
      expect(freshCards.a).toBeUndefined();
    }
    scope.stop();
  });

  it("만든 직후 앱이 새 카드를 고른 뒤에는 표시가 다시 켜진다", () => {
    const { cv, scope } = selection();
    markFresh("a");
    cv.focus = "a"; cv.selected = ["a"];
    markFresh("a");
    expect(freshCards.a).toBe(true);
    expect(appSource.match(/focusCard\(cardId\); markFresh\(cardId\);/g)).toHaveLength(2);
    scope.stop();
  });

  it("화면: 표시 중일 때만 글로우 · 별을 그리고, 누르면 끝내며, 움직임 줄이기를 따른다", () => {
    for (const node of [summaryNode, analystNode]) {
      expect(node).toContain('<span v-if="card && freshCards[card.id]" class="sm-glow" aria-hidden="true" />');
      expect(node).toContain('@pointerdown.capture="endFresh(card.id)"');
      expect(node).toContain("endFreshOnSelect(cv, () => card.value?.id);");
    }
    expect(markSource).toContain("freshCards[props.card.id]");
    // 실시간으로 받은 조작과 이 화면의 실행이 켜고, 서버에서 읽은 스냅샷은 켜지 않는다
    expect(storeSource).toContain("if (applyRemote(this, e, author, authorId, d.message.source)) { changed = true; noteAiEvent(e); }");
    expect(storeSource.match(/\bmarkFresh\(id\);/g)).toHaveLength(4);
    expect(css).toMatch(/\.sm-glow ~ \.card:is\(\.summary, \.analyst\) \{/);
    expect(css).toMatch(/@media \(prefers-reduced-motion: reduce\) \{\s*\.sm-glow \{\s*animation: none;[^}]*\}\s*\.ai-fresh-leave-active \{\s*animation: none;/);
  });
});
