// #658 하단 중앙바 도구: 단축키 · 툴팁 한 줄 · 입력 중 · 한글 조합 중 · 누를 수 없을 때
import { describe, expect, it } from "vitest";
import { DOCK_TOOLS, dockShortcut, dockTip, type DockTool } from "../dockTools";
import appSource from "../../App.vue?raw";

const ev = (code: string, over: Partial<KeyboardEvent> = {}) =>
  ({ code, metaKey: false, ctrlKey: false, altKey: false, shiftKey: false, isComposing: false, keyCode: 0, repeat: false, ...over }) as KeyboardEvent;

describe("단축키", () => {
  it("글자 하나로 도구를 누른다(V 선택 · H 손 · M 메모 · C 비교 · S 요약 · A 애널리스트, 자판 배열과 무관한 e.code)", () => {
    expect(["KeyV", "KeyH", "KeyM", "KeyC", "KeyS", "KeyA"].map((c) => dockShortcut(ev(c), false))).toEqual(["select", "hand", "memo", "compare", "summary", "analyst"]);
    expect(dockShortcut(ev("KeyX"), false)).toBeNull();
  });

  it("입력칸에서 쓰는 중 · 한글 조합 중 · 꾹 누름 · 조합 키와 함께면 누르지 않는다(⌘S 사이드바 · ⌘C 복사 · Shift+1 등과 겹치지 않게)", () => {
    expect(dockShortcut(ev("KeyS"), true)).toBeNull();
    expect(dockShortcut(ev("KeyS", { isComposing: true }), false)).toBeNull();
    expect(dockShortcut(ev("KeyS", { keyCode: 229 }), false)).toBeNull();
    expect(dockShortcut(ev("KeyS", { repeat: true }), false)).toBeNull();
    for (const mod of ["metaKey", "ctrlKey", "altKey", "shiftKey"] as const) expect(dockShortcut(ev("KeyS", { [mod]: true }), false)).toBeNull();
  });

  it("단축키는 서로 겹치지 않고, 앱의 다른 글자 단축키와도 겹치지 않는다", () => {
    const keys = Object.values(DOCK_TOOLS).map((t) => t.key);
    expect(new Set(keys).size).toBe(keys.length);
    // App의 키 처리는 이 함수 하나로 글자 단축키를 받고, 예전 V/H · M 처리는 남지 않는다
    expect(appSource).toContain("const dock = view.value === \"canvas\" ? dockShortcut(e, typing()) : null;");
    expect(appSource).not.toMatch(/e\.key === "v" \|\| e\.key === "h"|e\.key === "m" \|\| e\.key === "M"/);
  });
});

describe("툴팁", () => {
  it("이름 (단축키) · 하는 일, 누를 수 없으면 이름 (단축키) · 이유", () => {
    expect(dockTip("summary")).toBe("요약 (S) · 고른 카드의 내용을 근거와 함께 요약해요");
    expect(dockTip("summary", "요약할 카드를 골라 주세요")).toBe("요약 (S) · 요약할 카드를 골라 주세요");
    expect(dockTip("add")).toBe("자료 추가 (⌘K) · 자료 검색을 열어 카드를 가져와요");
    for (const t of Object.keys(DOCK_TOOLS) as DockTool[]) expect(dockTip(t)).toMatch(/^\S.* \(.+\) · \S/);
  });

  it("모든 하단 바 버튼이 같은 툴팁 함수와 aria-keyshortcuts를 쓴다", () => {
    const dock = appSource.slice(appSource.indexOf('<div class="dockbar">'), appSource.indexOf('aria-label="stella"') + 80);
    for (const t of ["select", "hand", "add", "memo", "compare", "summary", "analyst", "stella"]) {
      expect(dock).toContain(`dockTip('${t}'`);
      expect(dock).toContain(`:aria-keyshortcuts="DOCK_TOOLS.${t}.aria"`);
    }
  });

  it("누를 수 없는 도구는 단축키 · 클릭 모두 실행하지 않고 같은 이유를 말풍선으로 알린다", () => {
    const fn = appSource.slice(appSource.indexOf("function pressDock("), appSource.indexOf("// 하단 바 위 말풍선의 말"));
    expect(fn).toContain("if (reason) { if (agentBusy.value) flashBusyNote(dockTip(t, reason)); else showAgentResult(dockTip(t, reason)); return; }");
    expect(fn).toContain('else showAgentResult(dockTip("compare", COMPARE_REASON));');
    expect(appSource).toContain("if (dock && !hiddenDock) { e.preventDefault(); pressDock(dock); }");
  });
});
