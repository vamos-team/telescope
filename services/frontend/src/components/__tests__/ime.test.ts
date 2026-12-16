// #981 한글 조합(IME) 보호: Safari에서 조합 중 커서를 옮기거나, 조합을 끝내는 Enter · Tab으로 실행하지 않는다
import { describe, expect, it } from "vitest";
import { changedFromOutside, isImeKey } from "../ime";
import barSource from "../CanvasPromptBar.vue?raw";
import memoSource from "../MemoEditor.vue?raw";
import pageInfoSource from "../PageInfo.vue?raw";
import newCanvasSource from "../NewCanvasDialog.vue?raw";
import sourcePanelSource from "../SourcePanel.vue?raw";
import signupSource from "../SignupForm.vue?raw";
import newsLiveSource from "../NewsLive.vue?raw";
import criteriaSource from "../AnalyzeCriteria.vue?raw";
import companiesSource from "../CompaniesView.vue?raw";
import irLinksSource from "../CompanyIrLinks.vue?raw";
import analysisSource from "../AnalysisView.vue?raw";

describe("한글 조합 보호(#981)", () => {
  it("조합 중이거나 조합을 끝내는 키(Safari의 keyCode 229)는 IME 키로 본다", () => {
    expect(isImeKey({ isComposing: true, keyCode: 13 })).toBe(true);    // Chrome: 조합을 끝내는 Enter
    expect(isImeKey({ isComposing: false, keyCode: 229 })).toBe(true);  // Safari: 조합을 끝내는 Enter
    expect(isImeKey({ isComposing: false, keyCode: 13 })).toBe(false);  // 조합이 끝난 뒤의 Enter
    expect(isImeKey({ isComposing: false, keyCode: 9 })).toBe(false);
  });

  it("조합 중이거나 사용자가 방금 친 값이면 커서 · 높이를 건드리지 않고, 바깥에서 바뀐 값만 맞춘다", () => {
    expect(changedFromOutside("한", "한", true)).toBe(false);
    expect(changedFromOutside("한", "하", true)).toBe(false);          // 조합 중에는 어떤 값이든 그대로 둔다
    expect(changedFromOutside("한글", "한글", false)).toBe(false);     // 방금 친 값
    expect(changedFromOutside("SKT 해킹 사태로", "", false)).toBe(true);  // Tab 힌트 · 추천 문장
    expect(changedFromOutside("", null, false)).toBe(true);            // 처음 열 때 비운 값
  });

  it("stella 입력창은 조합 시작 · 끝을 기억하고, 감시는 바깥에서 바뀐 값에만 커서를 옮긴다", () => {
    expect(barSource).toContain('@compositionstart="onCompositionStart"');
    expect(barSource).toContain('@compositionend="onCompositionEnd"');
    expect(barSource).toMatch(/function onInput\(e: Event\) \{\s*typed = \(e\.target as HTMLTextAreaElement\)\.value;[\s\S]*?if \(!composing\) nextTick\(resizeBox\);/);
    expect(barSource).toMatch(/function onCompositionEnd\(e: CompositionEvent\) \{\s*composing = false;\s*typed = [^;]+;\s*nextTick\(resizeBox\);/);
    expect(barSource).toMatch(/watch\(\(\) => props\.prompt, \(v\) => nextTick\(\(\) => \{\s*if \(!changedFromOutside\(v, typed, composing\)\) return;\s*resizeBox\(\);[\s\S]*?caretToEnd\(el\);/);
  });

  it("stella 입력창은 조합 중에 포커스가 빠지면 조합 상태를 되돌리고 높이를 맞춘다", () => {
    expect(barSource).toContain('@blur="onBlur"');
    expect(barSource).toMatch(/function onBlur\(\) \{\s*if \(!composing\) return;\s*composing = false;\s*nextTick\(resizeBox\);/);
  });

  it("stella 입력창 Enter · Tab과 메모 Enter는 IME 키로 실행 · 채우기 · 저장하지 않는다", () => {
    expect(barSource).toContain('if (e.key === "Tab" && !e.shiftKey && !isImeKey(e) && showHint.value)');
    expect(barSource).toContain('if (e.key === "Enter" && !e.shiftKey && !isImeKey(e))');
    expect(memoSource).toContain('if (e.key === "Enter" && !e.shiftKey && !isImeKey(e)) { e.preventDefault(); save(); }');
    expect(barSource + memoSource).not.toMatch(/!e\.isComposing/);
  });

  it("한글로 치는 검색 · 이름 칸의 Enter는 조합을 끝내는 키로 고르거나 넘어가지 않는다", () => {
    expect(pageInfoSource).toContain('@keydown.enter="inviteFirst"');
    expect(pageInfoSource).toMatch(/function inviteFirst\(e: KeyboardEvent\) \{\s*if \(isImeKey\(e\)\) return;\s*e\.preventDefault\(\);/);
    expect(newCanvasSource).toContain('@keydown.enter="addFirst"');
    expect(newCanvasSource).toMatch(/function addFirst\(e: KeyboardEvent\) \{\s*if \(isImeKey\(e\)\) return;\s*e\.preventDefault\(\);/);
    expect(signupSource).toContain('@keydown.enter="onEnter($event, i)"');
    expect(signupSource).toMatch(/function onEnter\(e: KeyboardEvent, i: number\) \{\s*if \(isImeKey\(e\)\) return;/);
    expect(sourcePanelSource).toContain("function pickHi(e: KeyboardEvent) { if (isImeKey(e)) return;");
    // 조합 중 Enter를 막는(preventDefault) 수식어를 다시 쓰지 않는다
    expect(pageInfoSource + newCanvasSource + signupSource).not.toMatch(/@keydown\.enter\.prevent="(found|advance)/);
  });

  it("조합을 끝내는 Esc로 입력창 · 창을 닫거나 쓰던 글을 지우지 않는다", () => {
    expect(barSource).toContain('@keydown.esc="onWrapEsc"');
    expect(barSource).toMatch(/function onWrapEsc\(e: KeyboardEvent\) \{\s*if \(isImeKey\(e\)\) return;/);
    expect(memoSource).toContain('else if (e.key === "Escape" && !isImeKey(e)) {');
    expect(newsLiveSource).toContain(`@keydown.esc.stop="isImeKey($event) || (q = '')"`);
    expect(sourcePanelSource).toContain("function esc(e: KeyboardEvent) { e.stopPropagation(); if (isImeKey(e)) return;");
    expect(criteriaSource).toContain('if (e.key === "Escape" && !isImeKey(e)) { e.stopPropagation(); emit("cancel"); }');
    for (const src of [newCanvasSource, companiesSource, irLinksSource]) expect(src).toContain('@keydown.esc="isImeKey($event) || close()"');
  });

  it("Markdown 내려받기는 Safari가 시작할 수 있게 주소를 바로 지우지 않는다", () => {
    expect(analysisSource).toMatch(/a\.click\(\);[\s\S]{0,120}setTimeout\(\(\) => URL\.revokeObjectURL\(url\), 1000\);/);
    expect(analysisSource).not.toMatch(/a\.click\(\); URL\.revokeObjectURL/);
  });
});
