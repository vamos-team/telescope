// 캔버스 왼쪽 사이드바 근거 카드 묶음: 순서와 접힘 상태(#620)
import { ref } from "vue";
// 비교(비교·시각화) 묶음을 맨 위에, 나머지는 공시 표 · IR·AR · 뉴스 · 사내 자료 순. AI 카드(근거로 만든 결과)는 맨 아래(#713)
export const GROUP_ORDER = ["비교·시각화", "공시 표", "IR·AR", "뉴스", "사내 자료", "AI 요약", "애널리스트 Agent"] as const;
export type GroupName = typeof GROUP_ORDER[number];

/** AI 카드가 들어갈 묶음과 카드 머리와 같은 배지(`.kind[data-kind]`). AI 카드가 아니면 undefined */
export const AI_GROUPS: Record<string, { group: GroupName; kind: "summary" | "analyst"; badge: string }> = {
  summary: { group: "AI 요약", kind: "summary", badge: "AI 요약" },
  analyst_view: { group: "애널리스트 Agent", kind: "analyst", badge: "애널리스트" },
};

/** 연 묶음. 어느 캔버스에서 연 것인지 함께 둬서, 다른 캔버스를 열면 모두 접힌 채 시작한다 */
export interface OpenedGroups { canvasId: string | null; groups: Set<string> }

export const closedGroups = (canvasId: string | null = null): OpenedGroups => ({ canvasId, groups: new Set() });

/** 지금 캔버스에서 열려 있는 묶음 */
export const openedIn = (s: OpenedGroups, canvasId: string | null): Set<string> =>
  s.canvasId === canvasId ? s.groups : new Set();

/** 묶음 하나를 열거나 접은 새 상태 */
export function toggleGroup(s: OpenedGroups, canvasId: string | null, g: string): OpenedGroups {
  const groups = new Set(openedIn(s, canvasId));
  if (groups.has(g)) groups.delete(g); else groups.add(g);
  return { canvasId, groups };
}

/** ⌘S / Ctrl+S: 왼쪽 사이드바 열기 · 닫기(#620). 브라우저 '페이지 저장' 대신 쓴다 */
export function isLeftSidebarShortcut(e: Pick<KeyboardEvent, "key" | "code" | "ctrlKey" | "metaKey" | "shiftKey" | "altKey">): boolean {
  return (e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && (e.code === "KeyS" || e.key.toLowerCase() === "s");
}

/**
 * ⌘S를 눌렀을 때 할 일. "toggle": 사이드바 토글 · "block": 브라우저 저장만 막음(모달이 떠 있거나 키를 누르고 있어 반복 입력) · null: 단축키 아님
 */
export function leftSidebarShortcutAction(
  e: Pick<KeyboardEvent, "key" | "code" | "ctrlKey" | "metaKey" | "shiftKey" | "altKey" | "repeat">,
  modalOpen: boolean,
): "toggle" | "block" | null {
  if (!isLeftSidebarShortcut(e)) return null;
  return e.repeat || modalOpen ? "block" : "toggle";
}

/** 지금 연 묶음. 왼쪽 사이드바(v-if)를 닫았다 열어도 남도록 컴포넌트 밖에 둔다 */
export const openedGroups = ref<OpenedGroups>(closedGroups());

/** 캔버스를 열 때(App.vue canvasId watch) 모두 접는다. 사이드바가 닫혀 있어도, 같은 캔버스를 다시 열어도 접힌 채 시작한다 */
export function resetOpenedGroups(canvasId: string | null): void {
  openedGroups.value = closedGroups(canvasId);
}
