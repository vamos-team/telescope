// #658 하단 중앙바 도구: 단축키 · 툴팁 한 줄 · 입력 중 · 한글 조합 중 · 누를 수 없을 때
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { arrangeShortcut, DOCK_TOOLS, dockShortcut, dockTip, type DockTool } from "../dockTools";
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

  it("L은 자동 배치(#854): 입력 중 · 한글 조합 중 · 꾹 누름 · 조합 키와 함께면 누르지 않고, 하단 바 도구와 겹치지 않는다", () => {
    expect(arrangeShortcut(ev("KeyL"), false)).toBe(true);
    expect(arrangeShortcut(ev("KeyL"), true)).toBe(false);
    expect(arrangeShortcut(ev("KeyK"), false)).toBe(false);
    for (const over of [{ isComposing: true }, { keyCode: 229 }, { repeat: true }, { metaKey: true }, { ctrlKey: true }, { altKey: true }, { shiftKey: true }]) expect(arrangeShortcut(ev("KeyL", over), false)).toBe(false);
    expect(dockShortcut(ev("KeyL"), false)).toBeNull();
    expect(appSource).toContain('aria-keyshortcuts="L" data-tip="카드 자동 배치 (L)"');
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
    expect(fn).toContain("if (reason) { if (!agentBusy.value) showAgentResult(dockTip(t, reason)); return; }");
    expect(fn).toContain('else showAgentResult(dockTip("compare", COMPARE_REASON));');
    expect(appSource).toContain("if (dock) { e.preventDefault(); pressDock(dock); }");
  });
});

// #738 stella 입력창이 열려도 툴바를 숨기지 않고 캔버스 옆에 세로로 옮겨 함께 쓴다
describe("세로 툴바 (#738)", () => {
  const css = (p: string) => readFileSync(new URL(`../../styles/domains/${p}`, import.meta.url), "utf8");

  it("입력창이 열리면 캔버스 왼쪽 세로(자료 검색과 상관없이), 보기 전용 · 닫힘은 하단", () => {
    expect(appSource).toContain(`const dockMode = computed<DockMode>(() => !promptOpen.value || cv.readOnly ? "bottom" : "side");`);
    expect(appSource).toContain(`const DOCK_POS = { bottom: "bottom-center", side: "top-left" } as const;`);
    // 툴바는 늘 그리고(숨기지 않음) 자리만 key로 바꾼다. 스텔라 버튼은 하단에서만
    expect(appSource).toContain(`<div :key="dockMode" :data-mode="dockMode" class="dock-row" :class="{ side: dockMode !== 'bottom' }">`);
    expect(appSource).not.toContain('v-if="!promptOpen || cv.readOnly" key="dock"');
    expect(appSource).toMatch(/<span v-if="!cv\.readOnly && dockMode === 'bottom'" class="star-wrap"[\s\S]*?<button ref="promptBtn" class="ai-star"/);
  });

  it("패널은 이전 툴바가 제자리에서 사라진 뒤 들어오는 툴바가 옮긴다(out-in)", () => {
    expect(appSource).toContain(`<Transition name="dock-morph" mode="out-in" @before-enter="onDockBeforeEnter" @after-enter="onDockAfterEnter">`);
    expect(appSource).toContain(`<Panel :position="DOCK_POS[dockShown]" class="dock-slot" :class="{ side: dockSide }">`);
    expect(appSource).toContain("function onDockBeforeEnter(el: Element) { dockShown.value = (el as HTMLElement).dataset.mode as DockMode; }");
  });

  it("세로 툴바에서 Agent 말풍선에 말할 도구를 누르면 입력창을 닫아 말풍선이 보이게 하고, 자리를 옮기면 도장 메뉴를 닫는다", () => {
    // 포커스는 하단 바가 다시 그려진 뒤 스텔라 버튼으로(closePrompt 기본값), 진행 중에 닫았으면 다시 열어 취소 버튼을 되찾는다
    expect(appSource).toContain(`if (promptOpen.value && (t === "summary" || t === "analyst" || (t === "compare" && !canCompare.value))) closePrompt();`);
    expect(appSource).toContain("if (promptBusy.value) { promptOpen.value = true; return; }");
    expect(appSource).toContain("watch(dockMode, () => { stampMenu.value = false; });");
  });

  it("세로 띠: 위쪽 도구 아래 ~ stella 층 위 가운데, 위 자동 배치 묶음 선에 맞추고(사이드바를 닫으면 따라감) 툴팁 · 도장 메뉴는 캔버스 쪽으로", () => {
    const ws = css("workspace.css");
    expect(ws).toMatch(/\.flow-wrap \.vue-flow__panel\.dock-slot\.side \{[^}]*bottom: calc\(var\(--stella-h, 0px\) \+ var\(--space-3\)\);[^}]*justify-content: safe center;[^\n]*\n\s*margin: calc\(var\(--space-3\) \+ var\(--btn-h-md\) \+ var\(--space-3\)\) 0 0 calc\(var\(--space-5\) \+ var\(--btn-h-md\) \+ var\(--space-2\)\);/);
    expect(ws).toMatch(/\.flow-wrap:has\(\.float\.fl\.open\) \.vue-flow__panel\.dock-slot\.side \{\s*margin-left: calc\(var\(--btn-h-md\) \+ var\(--space-2\)\);/);
    expect(ws).toMatch(/\.dock-slot\.side \.stamp-menu \{\s*top: 50%;\s*bottom: auto;\s*left: calc\(100% \+ var\(--space-2-5\)\);/);
    expect(appSource).toContain(`'--stella-h': dockSide ? stellaBox.h + 'px' : undefined`);
  });

  it("stella 층은 가로 범위를 캔버스 영역에 맞춰 사이드바가 열리고 닫혀도 캔버스 가운데에 온다", () => {
    expect(appSource).toContain(`ref="promptLayer" class="prompt-layer" :style="{ left: stellaBox.left + 'px', right: stellaBox.right + 'px', '--say-max': stellaBox.sayMax ? stellaBox.sayMax + 'px' : undefined }"`);
    expect(appSource).toContain("stellaRO.observe(flowWrap.value);");
    expect(appSource).toContain('<div ref="flowWrap" class="flow-wrap"');
    // 컴포넌트 안 화면 기준 폭보다 앞서야 좁은 캔버스에서 입력창이 칸 밖(자료 검색 위)으로 넘치지 않는다
    expect(css("workspace.css")).toMatch(/\.prompt-layer \.prompt-row > \.cpbar-wrap \{\s*width: auto;/);
  });

  it("세로 패널의 빈 곳은 캔버스로 통과시키고, 긴 말풍선은 세로 툴바가 띠에 다 들어갈 만큼만 자란다", () => {
    const w = css("workspace.css");
    expect(w).toMatch(/\.flow-wrap \.vue-flow__panel\.dock-slot\.side \{\s*pointer-events: none !important;/);
    expect(w).toMatch(/\.dock-slot\.side \.dock-row \{\s*pointer-events: auto;/);
    expect(w).toMatch(/\.prompt-layer \.stella-say \{[^}]*max-height: min\(40vh, max\(4\.5rem, var\(--say-max, 40vh\)\)\);/);
    expect(appSource).toContain("watch(dockShown, () => nextTick(measureStella));");
    // 툴바와 stella 줄이 가로로 떨어져 있으면 줄이지 않는다(리뷰: 겹치지 않는데 1280×720에서 [이유 보기]가 잘림)
    expect(appSource).toContain("if (!row || bar.getBoundingClientRect().right + gap <= row.getBoundingClientRect().left) { stellaBox.sayMax = 0; return; }");
    // 줄여야 할 때도 결과 말풍선은 제목 줄 · [이유 보기]를 남기고 연결 목록만 스크롤
    expect(w).toMatch(/\.stella-say\.list \{[^}]*flex-direction: column;[^}]*overflow: hidden;/);
    expect(w).toMatch(/\.stella-links \{[^}]*min-height: 0;\s*overflow-y: auto;/);
    expect(w).toMatch(/\.prompt-layer \.stella-say\.list \{\s*max-height: min\(40vh, max\(8rem, var\(--say-max, 40vh\)\)\);/);
    expect(w).toMatch(/\.stella-say\.list \.stella-head p \{[^}]*word-break: keep-all;/);
  });

  it("결과 말풍선: 제목 → 기준일 → 연결 목록(출발 → 도착, 앞 3개) → [이유 보기]로 이유와 나머지를 펼치고, 새 말이 오면 다시 접는다", () => {
    expect(appSource).toContain('<svg v-if="stella.tone === \'info\'" class="stella-done"');
    expect(appSource).toMatch(/<small v-if="stella\.meta" class="stella-meta"><svg[\s\S]*?<\/svg>\{\{ stella\.meta \}\}<\/small>/);
    expect(appSource).toContain('<ul id="stella-lines" class="stella-links">');
    expect(appSource).toContain('<span v-if="sayMore" class="lk-why">{{ l.reason }}</span>');
    expect(appSource).toContain("const sayLines = computed(() => { const l = stella.value.lines ?? []; return sayMore.value ? l : l.slice(0, SAY_LINES); });");
    expect(appSource).toContain(':aria-expanded="sayMore" aria-controls="stella-lines" @click="sayMore = !sayMore"');
    expect(appSource).toContain("watch(() => stella.value.text, () => { sayMore.value = false; });");
    // 기준일은 제목 문장에서 떼어 보조 줄로
    expect(appSource).toContain("...(plan.asOfDate ? { meta: `기준 ${plan.asOfDate}` } : {})");
    // stella 계산값이 aiNoteDue를 읽으므로 그 선언 뒤에 둬야 한다(앞에 두면 setup에서 초기화 전 접근 오류)
    expect(appSource.indexOf("const sayMore = ref(false);")).toBeGreaterThan(appSource.indexOf("const aiNoteDue = ref("));
    const w = css("workspace.css");
    expect(w).toMatch(/\.stella-say\.list \{[^}]*text-align: left;/);
    expect(w).toMatch(/\.stella-say p \{[^}]*font-weight: var\(--weight-semibold\);/);
    // 기준일 배지 · 완료 표시는 옅은 브랜드 바탕 + 브랜드 글자색, 연결 화살표는 브랜드색
    // 결과 말풍선 아이콘 · 기준일은 옅은 바탕 없이 진한 브랜드색 선 아이콘 + 본문색 글자(#741에서 돋보기 창과 맞춤)
    expect(w).toMatch(/\.stella-meta \{[^}]*color: var\(--text-primary\);/);
    expect(w).not.toMatch(/\.stella-(meta|done) \{[^}]*background/);
    expect(w).toMatch(/\.stella-done \{[^}]*stroke: var\(--brand-primary\);/);
    expect(w).toMatch(/\.stella-links \.lk-arrow \{[^}]*stroke: var\(--brand-primary\);/);
  });

  it("stella 말풍선은 입력창과 같은 폭이고, 결과를 말하는 동안 빈 입력창은 흐리게 쉰다", () => {
    const w = css("workspace.css");
    expect(w).toMatch(/\.prompt-layer \.stella-say \{\s*width: min\(620px, calc\(100% - 120px\)\);/);
    expect(appSource).toContain("const promptResting = computed(() => !!promptResult.value && !promptBusy.value && !promptText.value.trim());");
    expect(appSource).toContain(`<div class="prompt-row" :class="{ rest: promptResting }">`);
    expect(w).toMatch(/\.prompt-row\.rest > \.cpbar-wrap:not\(:hover\) \{\s*opacity: 0\.45;/);
  });

  it("빈 캔버스 안내는 Vue Flow 안에서 도구 패널(z 5) 아래에 깔린다", () => {
    const flow = appSource.slice(appSource.indexOf("<VueFlow"), appSource.indexOf("</VueFlow>"));
    expect(flow).toContain('<div v-if="!cv.cards.length && cv.canEdit" class="canvas-empty">');
    expect(css("canvas.css")).toMatch(/\.canvas-empty \{\s*position: absolute;\s*inset: 0;\s*z-index: 4;/);
  });
});
