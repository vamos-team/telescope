// 캔버스 하단 중앙바 도구(#658): 이름 · 단축키 · 툴팁 한 줄을 한 곳에 둔다.
// 툴팁은 "이름 (단축키) · 하는 일" 한 줄, 누를 수 없으면 "이름 (단축키) · 이유" 한 줄이다.
// 다른 단축키와 겹치지 않게 고른다: ⌘Z/⌘⇧Z 되돌리기, ⌘S 왼쪽 사이드바, ⌘K 자료 검색, / · ⌘/ stella, Shift+1/2 화면 맞추기,
// Alt+방향키 카드 옮기기, Delete · Backspace 지우기, Esc 해제, Space 끌기 이동, L 자동 배치.

export type DockTool = "select" | "hand" | "lens" | "add" | "memo" | "stamp" | "compare" | "summary" | "analyst" | "stella";

/** 도구별 이름 · 화면에 보일 단축키 · aria-keyshortcuts 값 · 하는 일 */
export const DOCK_TOOLS: Record<DockTool, { name: string; key: string; aria: string; does: string }> = {
  select: { name: "선택", key: "V", aria: "V", does: "카드를 고르고 옮겨요" },
  hand: { name: "손", key: "H", aria: "H", does: "캔버스를 끌어서 움직여요" },
  lens: { name: "돋보기", key: "Z", aria: "Z", does: "누른 카드를 여백에 크게 비춰 보여요" },
  add: { name: "자료 추가", key: "⌘K", aria: "Meta+K Control+K", does: "자료 검색을 열어 카드를 가져와요" },
  memo: { name: "메모", key: "M", aria: "M", does: "메모 카드를 놓아요" },
  stamp: { name: "도장", key: "D", aria: "D", does: "내 도장을 골라 캔버스에 찍어요" },
  compare: { name: "비교", key: "C", aria: "C", does: "고른 공시 표를 나란히 비교해요" },
  summary: { name: "요약", key: "S", aria: "S", does: "고른 카드의 내용을 근거와 함께 요약해요" },
  analyst: { name: "애널리스트", key: "A", aria: "A", does: "고른 IR · 뉴스로 투자의견과 목표주가 방향을 추정해요" },
  stella: { name: "stella", key: "/", aria: "/", does: "문장으로 카드를 찾아 놓아요" },
};

/** 툴팁 한 줄: 이름 (단축키) · 하는 일. 누를 수 없으면 하는 일 대신 이유 */
export function dockTip(tool: DockTool, reason = ""): string {
  const t = DOCK_TOOLS[tool];
  return `${t.name} (${t.key}) · ${reason || t.does}`;
}

/** 글자 하나로 누르는 도구의 키(자판 배열 · 한글 입력 상태와 무관하게 e.code로 본다). */
const LETTER: Record<string, DockTool> = { KeyV: "select", KeyH: "hand", KeyZ: "lens", KeyM: "memo", KeyD: "stamp", KeyC: "compare", KeyS: "summary", KeyA: "analyst" };

type LetterEvent = Pick<KeyboardEvent, "code" | "metaKey" | "ctrlKey" | "altKey" | "shiftKey" | "isComposing" | "keyCode" | "repeat">;
const plainLetter = (e: LetterEvent, typing: boolean) =>
  !(typing || e.isComposing || e.keyCode === 229 || e.repeat || e.metaKey || e.ctrlKey || e.altKey || e.shiftKey);

/**
 * 글자 단축키에 맞는 도구. 조합 키(⌘ · Ctrl · Alt · Shift)와 함께 누르거나, 한글 조합 중이거나, 입력칸에서 쓰는 중이면 null.
 *
 * @param typing 입력칸 · 글 편집 · 대화 상자에 포커스가 있는지
 */
export function dockShortcut(e: LetterEvent, typing: boolean): DockTool | null {
  return plainLetter(e, typing) ? LETTER[e.code] ?? null : null;
}

/** 왼쪽 위 자동 배치 버튼의 단축키 L(#854). 막는 조건은 하단 바 글자 단축키와 같다 */
export const arrangeShortcut = (e: LetterEvent, typing: boolean) => e.code === "KeyL" && plainLetter(e, typing);
