// 방금 만든 AI 카드(#713): 이 화면에서 실행(Agent)이나 실시간으로 받은 조작(stella CLI · 다른 사람)이 AI 카드를 놓거나
// 다시 생성하면 잠깐 노란 글로우와 스텔라 별을 보인다. 저장 상태가 아니라서 새로 열면 아무 카드에도 없다.
import { reactive, watch } from "vue";

/** 표시를 보이는 시간. 그 전에 사용자가 카드를 누르면 바로 끝난다 */
export const FRESH_MS = 9000;
const FRESH_EVENTS = new Set(["add_summary", "update_summary", "add_analyst_view", "update_analyst_view"]);

/** 방금 만든 카드 ID */
export const freshCards = reactive<Record<string, true>>({});
const timers = new Map<string, ReturnType<typeof setTimeout>>();

/** 표시를 끝낸다(시간이 지났거나 사용자가 카드를 고름 · 엶) */
export function endFresh(id: string): void {
  clearTimeout(timers.get(id));
  timers.delete(id);
  delete freshCards[id];
}

/** 카드를 방금 만든 것으로 표시한다. 이미 표시 중이면 시간을 다시 잰다 */
export function markFresh(id: string): void {
  endFresh(id);
  freshCards[id] = true;
  timers.set(id, setTimeout(() => endFresh(id), FRESH_MS));
}

/** 화면에 반영한 조작 하나를 보고, AI 카드를 놓거나 다시 생성한 것이면 표시한다 */
export function noteAiEvent(e: { type: string; card_id?: unknown }): void {
  if (FRESH_EVENTS.has(e.type) && e.card_id) markFresh(String(e.card_id));
}

/**
 * 카드가 어떤 방법으로든(누르기 · 드래그 선택 · 키보드 · 근거 이동) 골라지거나 강조되면 표시를 끝낸다. 카드 컴포넌트가 부른다.
 * 만든 직후 앱이 새 카드로 옮겨 가는 것은 사용자의 선택이 아니므로, 부른 쪽이 그 뒤에 markFresh를 다시 한다.
 * 그 순서가 지켜지게 바로(sync) 반응한다.
 */
export function endFreshOnSelect(cv: { focus: string | null; active: string | null; selected: string[] }, id: () => string | undefined): void {
  watch(() => { const k = id(); return !!k && (cv.focus === k || cv.active === k || cv.selected.includes(k)); },
    (on) => { if (on) endFresh(id()!); }, { flush: "sync" });
}

/** 캔버스를 새로 열 때 모두 지운다 */
export const clearFresh = (): void => Object.keys(freshCards).forEach(endFresh);
