// #620 캔버스 UI: 왼쪽 사이드바 묶음 순서 · 기본 접힘, 클릭으로 잇기 방향
import { describe, expect, it } from "vitest";
import { linkEnds, linkOrigin, movedBetween } from "../edgeRouting";
import { AI_GROUPS, GROUP_ORDER, closedGroups, isLeftSidebarShortcut, leftSidebarShortcutAction, openedGroups, openedIn, resetOpenedGroups, toggleGroup } from "../leftPanelGroups";
import appSource from "../../App.vue?raw";
import panelSource from "../LeftPanel.vue?raw";

describe("왼쪽 사이드바 묶음", () => {
  it("비교 묶음이 맨 위, 나머지는 기존 순서, AI 카드는 맨 아래", () => {
    expect(GROUP_ORDER).toEqual(["비교·시각화", "공시 표", "IR·AR", "뉴스", "사내 자료", "AI 요약", "애널리스트 Agent"]);
  });

  it("AI 카드(요약 · 애널리스트)는 각자 묶음에 카드와 같은 배지로 들어가고, 누르면 그 카드로 이동한다(#713)", () => {
    expect(AI_GROUPS.summary).toEqual({ group: "AI 요약", kind: "summary", badge: "AI 요약" });
    expect(AI_GROUPS.analyst_view).toEqual({ group: "애널리스트 Agent", kind: "analyst", badge: "애널리스트" });
    for (const x of Object.values(AI_GROUPS)) expect(GROUP_ORDER).toContain(x.group);
    expect(panelSource).toContain('<span v-if="x.ai" class="kind ly-co" :data-kind="x.ai.kind">');
    expect(panelSource).toContain("emit('focus', x.id)");
  });

  it("처음에는 모두 접혀 있고, 연 묶음은 같은 캔버스에서 유지된다", () => {
    let s = closedGroups("A");
    expect(openedIn(s, "A").size).toBe(0);
    s = toggleGroup(s, "A", "뉴스");
    expect([...openedIn(s, "A")]).toEqual(["뉴스"]);
    s = toggleGroup(s, "A", "뉴스");
    expect(openedIn(s, "A").size).toBe(0);
  });

  it("다른 캔버스를 열면 모두 접힌 채 시작한다", () => {
    const s = toggleGroup(closedGroups("A"), "A", "비교·시각화");
    expect(openedIn(s, "B").size).toBe(0);
    expect([...toggleGroup(s, "B", "공시 표").groups]).toEqual(["공시 표"]);
  });
});

describe("캔버스를 다시 열 때 접힘", () => {
  it("사이드바를 닫은 채 홈에 갔다가 같은 캔버스를 다시 열어도 모두 접힌 채 시작한다", () => {
    resetOpenedGroups("A");
    openedGroups.value = toggleGroup(openedGroups.value, "A", "뉴스");
    expect([...openedIn(openedGroups.value, "A")]).toEqual(["뉴스"]);
    resetOpenedGroups("");   // 홈으로 나감(canvasId 빈 값)
    resetOpenedGroups("A");  // 같은 캔버스를 다시 엶
    expect(openedIn(openedGroups.value, "A").size).toBe(0);
  });
});

describe("선 출발 · 도착", () => {
  it("처음 누른 카드가 출발이 되도록 Vue Flow가 뒤집은 연결을 되돌린다", () => {
    expect(linkEnds({ source: "dash", target: "memo" }, "memo")).toEqual(["memo", "dash"]);
    expect(linkEnds({ source: "memo", target: "dash" }, "memo")).toEqual(["memo", "dash"]);
    expect(linkEnds({ source: "a", target: "b" }, null)).toEqual(["a", "b"]);
  });
});

describe("클릭 대기 중 끌어서 잇기", () => {
  it("끌기 시작한 카드가 클릭 대기 카드보다 먼저 출발이 된다", () => {
    expect(linkOrigin("drag", "click", "last")).toBe("drag");
    expect(linkOrigin(undefined, "click", "last")).toBe("click");
    expect(linkOrigin(null, null, "last")).toBe("last");
    // 클릭 대기(memo) 중 dash 점을 끌어 memo로 이으면 dash → memo
    expect(linkEnds({ source: "memo", target: "dash" }, linkOrigin("dash", "memo", null))).toEqual(["dash", "memo"]);
  });

  it("움직였을 때만 끌기로 보고 클릭 대기를 푼다", () => {
    expect(movedBetween({ x: 0, y: 0 }, { x: 0, y: 2 })).toBe(false);
    expect(movedBetween({ x: 0, y: 0 }, { x: 30, y: 40 })).toBe(true);
    expect(movedBetween(null, { x: 30, y: 40 })).toBe(false);
  });
});

describe("⌘S / Ctrl+S 왼쪽 사이드바", () => {
  const k = (o: Partial<KeyboardEvent>) => ({ key: "s", code: "KeyS", ctrlKey: false, metaKey: false, shiftKey: false, altKey: false, ...o });
  it("⌘S · Ctrl+S만 사이드바 단축키로 본다", () => {
    expect(isLeftSidebarShortcut(k({ metaKey: true }))).toBe(true);
    expect(isLeftSidebarShortcut(k({ ctrlKey: true, key: "S" }))).toBe(true);
    expect(isLeftSidebarShortcut(k({ ctrlKey: true, key: "ㄴ" }))).toBe(true);  // 한글 자판도 물리 키(KeyS)로
    expect(isLeftSidebarShortcut(k({}))).toBe(false);
    expect(isLeftSidebarShortcut(k({ metaKey: true, shiftKey: true }))).toBe(false);
    expect(isLeftSidebarShortcut(k({ ctrlKey: true, key: "z", code: "KeyZ" }))).toBe(false);
  });
});

describe("⌘S 모달 · 반복 입력", () => {
  const k = (o: Partial<KeyboardEvent>) => ({ key: "s", code: "KeyS", ctrlKey: false, metaKey: true, shiftKey: false, altKey: false, repeat: false, ...o });
  it("모달이 떠 있거나 키를 누르고 있으면 저장 창만 막고 토글하지 않는다", () => {
    expect(leftSidebarShortcutAction(k({}), false)).toBe("toggle");
    expect(leftSidebarShortcutAction(k({}), true)).toBe("block");
    expect(leftSidebarShortcutAction(k({ repeat: true }), false)).toBe("block");
    expect(leftSidebarShortcutAction(k({ metaKey: false }), false)).toBeNull();
  });
});

describe("사이드바 우클릭 숨기기 메뉴 삭제", () => {
  it("App.vue에 사이드바 우클릭 메뉴가 남아 있지 않다", () => {
    expect(appSource).not.toMatch(/openSidebarMenu|sidebar-context|hideSidebar/);
  });
});
