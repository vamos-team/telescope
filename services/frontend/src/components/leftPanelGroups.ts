// 캔버스 왼쪽 사이드바 근거 카드 묶음: 순서와 접힘 상태(#620)
// 비교(비교·시각화) 묶음을 맨 위에, 나머지는 공시 표 · IR·AR · 뉴스 · 사내 자료 순
export const GROUP_ORDER = ["비교·시각화", "공시 표", "IR·AR", "뉴스", "사내 자료"] as const;
export type GroupName = typeof GROUP_ORDER[number];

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
