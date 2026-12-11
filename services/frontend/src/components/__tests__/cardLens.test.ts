// #741 캔버스 돋보기: 배율 · 창 폭 · 창 자리 계산과 툴바 · 캔버스 연결
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { LENS_MAX_W, LENS_MAX_ZOOM, LENS_KEEP_H, LENS_MIN_W, LENS_MIN_ZOOM, lensFree, lensScale, lensSide, lensWidth } from "../cardLens";
import { DOCK_TOOLS, dockShortcut, dockTip } from "../dockTools";
import appSource from "../../App.vue?raw";
import lensSource from "../CardLens.vue?raw";
import helperSource from "../cardLens.ts?raw";

const css = readFileSync(new URL("../../styles/domains/canvas.css", import.meta.url), "utf8");
const ev = (code: string) => ({ code, metaKey: false, ctrlKey: false, altKey: false, shiftKey: false, isComposing: false, keyCode: 0, repeat: false }) as KeyboardEvent;
const box = (left: number, top: number, right: number, bottom: number) => ({ left, top, right, bottom });

describe("배율 · 창 폭", () => {
  it("카드를 창 안쪽 폭에 맞추되 0.6~1.6배, 0.05 단위로 내림한다", () => {
    expect(lensScale(340, 442)).toBe(1.3);
    expect(lensScale(340, 1000)).toBe(LENS_MAX_ZOOM);
    expect(lensScale(1200, 400)).toBe(LENS_MIN_ZOOM);
    expect(lensScale(0, 400)).toBe(1);
  });

  it("창 폭은 카드를 1.3배로 비출 만큼, 360px 이상 · 캔버스 절반과 640px 이하", () => {
    expect(lensWidth(340, 1200, 26)).toBe(468);
    expect(lensWidth(200, 1200, 26)).toBe(LENS_MIN_W);
    expect(lensWidth(700, 2000, 26)).toBe(LENS_MAX_W);
    expect(lensWidth(700, 1000, 26)).toBe(500);
    expect(lensWidth(700, 500, 26)).toBe(LENS_MIN_W);  // 좁은 캔버스도 최소 폭은 지킨다
  });
});

describe("창 자리", () => {
  const sides = { left: box(16, 400, 416, 800), right: box(800, 400, 1200, 800) };
  it("비추는 카드를 가리지 않으면 지금 쪽 그대로", () => {
    expect(lensSide("left", sides, box(500, 100, 700, 300))).toBe("left");
    expect(lensSide("right", sides, null)).toBe("right");
  });
  it("가리면 반대쪽으로, 양쪽 다 가리면 덜 가리는 쪽", () => {
    expect(lensSide("left", sides, box(100, 500, 300, 700))).toBe("right");
    expect(lensSide("left", sides, box(300, 500, 1000, 700))).toBe("left");  // 왼쪽 116 · 오른쪽 200 폭 겹침 → 왼쪽이 덜 가림
    expect(lensSide("left", sides, box(100, 500, 900, 700))).toBe("right");  // 왼쪽 300 · 오른쪽 100
  });
});

describe("창 옮기기 (#866)", () => {
  const area = { w: 1160, h: 800 };
  it("바란 자리에 두고, 캔버스 밖이면 안으로 맞춘다", () => {
    expect(lensFree({ x: 420, y: 140 }, { w: 580, h: 396 }, area, 16)).toEqual({ x: 420, y: 140, max: 644 });
    expect(lensFree({ x: -900, y: -900 }, { w: 580, h: 396 }, area, 16)).toEqual({ x: 16, y: 16, max: 768 });
  });
  it("긴 창도 아래로 내릴 수 있게 줄이되 LENS_KEEP_H는 남기고, 짧은 창은 줄이지 않는다", () => {
    expect(lensFree({ x: 5000, y: 5000 }, { w: 580, h: 2000 }, area, 16)).toEqual({ x: 564, y: 800 - LENS_KEEP_H - 16, max: LENS_KEEP_H });
    expect(lensFree({ x: 5000, y: 5000 }, { w: 416, h: 215 }, area, 16)).toEqual({ x: 728, y: 569, max: 215 });
  });
  it("캔버스가 창보다 좁아도 머리가 왼쪽 위에서 벗어나지 않는다", () => {
    expect(lensFree({ x: 300, y: 300 }, { w: 580, h: 396 }, { w: 400, h: 200 }, 16)).toEqual({ x: 16, y: 16, max: 168 });
  });
  it("머리 버튼에서는 끌기를 시작하지 않고, 끄거나 페이지를 바꾸면 기본 자리로 돌아간다", () => {
    expect(lensSource).toContain('if (e.button !== 0 || (e.target as Element).closest("button")');
    expect(appSource).toContain("lensFreeAt.value = null;  // 다시 켜면 기본 자리부터");
    expect(appSource).toMatch(/watch\(\(\) => cv\.canvasId, \(id\) => \{[^\n]*lensFreeAt\.value = null;/);
  });
  it("툴팁은 짧게, 창 안쪽으로 펴서 잘리지 않는다", () => {
    expect(lensSource).toContain(`:data-tip="pinned ? '고정 풀기' : '고정'"`);
    expect(lensSource).toContain(`:data-tip="away ? '돌아가기' : '카드로 이동'"`);
    expect(lensSource).toContain('data-tip="끄기 (Z)"');
    expect(css).toMatch(/\.lens-head \[data-tip\]:focus-visible::after \{\s*right: 0;\s*left: auto;\s*transform: none;/);
  });
});

describe("툴바 · 단축키", () => {
  it("돋보기는 Z, 선택 · 손 옆에 켜짐 상태(aria-pressed)로 두고 보기 전용에서도 쓴다", () => {
    expect(dockShortcut(ev("KeyZ"), false)).toBe("lens");
    expect(dockTip("lens")).toBe(`돋보기 (Z) · ${DOCK_TOOLS.lens.does}`);
    const dock = appSource.slice(appSource.indexOf('<div class="dockbar">'));
    expect(dock.indexOf("dockTip('hand')")).toBeLessThan(dock.indexOf("dockTip('lens')"));
    expect(dock.indexOf("dockTip('lens')")).toBeLessThan(dock.indexOf('<i v-if="!cv.readOnly" class="dsep"'));
    expect(dock).toContain(':aria-pressed="lensOn" @click="pressDock(\'lens\')"');
    const fn = appSource.slice(appSource.indexOf("function pressDock("));
    expect(fn.indexOf('if (t === "lens") { toggleLens(); return; }')).toBeLessThan(fn.indexOf("if (cv.readOnly) return;"));
  });

  it("기본 도구는 손(H): 처음 열 때와 페이지를 바꿀 때 모두", () => {
    expect(appSource).toContain('const tool = ref<"select" | "hand">("hand");');
    expect(appSource).toMatch(/watch\(\(\) => cv\.canvasId, \(id\) => \{[^\n]*tool\.value = "hand";/);
  });
});

describe("카드로 이동 · 돌아가기 (#894)", () => {
  it("이동하기 전 화면을 기억한 뒤 카드로 이동하고, 같은 버튼을 다시 누르면 그 화면으로 돌아간다", () => {
    expect(lensSource).toContain("@click=\"away ? emit('back') : emit('go', id)\"");
    expect(appSource).toContain(':away="!!lensHome"');
    expect(appSource).toContain('@go="lensGo" @back="lensBack"');
    const go = appSource.slice(appSource.indexOf("function lensGo("), appSource.indexOf("function lensBack("));
    expect(go.indexOf("lensHome.value = lensReturning ?? { x, y, zoom };")).toBeGreaterThan(0);
    expect(go.indexOf("lensHome.value = lensReturning ?? { x, y, zoom };")).toBeLessThan(go.indexOf("focusCard(id);"));
    expect(appSource).toContain("flow.setViewport(home, { duration: LENS_BACK_MS });");
  });
  it("비추는 카드가 바뀌거나 돋보기를 끄거나 캔버스를 바꾸면 기억한 화면을 지운다", () => {
    expect(appSource).toContain("watch([lensOn, lensId, () => cv.canvasId], () => { lensHome.value = lensReturning = null; });");
  });
});

describe("이동해 온 동안 창 자리 (#894)", () => {
  it("돌아올 때까지 창이 반대쪽으로 옮겨 가지 않아 같은 버튼을 이어서 누를 수 있고, 돌아온 뒤 자리를 다시 본다", () => {
    expect(appSource).toContain("lensHome.value || lensReturning ? lensAt.value : lensAt.value = lensSide(lensAt.value,");
    expect(appSource).toContain("lensReturning = null; placeLens(); }, LENS_BACK_MS + 50);");
  });
});

describe("비추기 · 고정", () => {
  it("켠 채 누른 카드를 비추고, 고정(핀) 중에는 바꾸지 않는다", () => {
    expect(appSource).toContain("if (lensOn.value && !lensPinned.value) lensId.value = node.id;");
    expect(appSource).toContain('shownLensId.value === c.id ? "lensed" : ""');  // 따라가는 사람의 돋보기 카드도 표시(#965)
    expect(appSource).toContain("const shownLensId = computed(() => followLensId.value ?? (lensOn.value ? lensId.value : null));");
    expect(lensSource).toContain(':aria-pressed="pinned" @click="emit(\'pin\')"');
  });

  it("캔버스의 그 카드 화면을 복제해 비추고, 바뀌면(편집 · 글쓰기 · 다시 그림) 다음 프레임에 다시 비춘다", () => {
    expect(lensSource).toMatch(/mo\.observe\(src, \{ subtree: true, childList: true, characterData: true, attributes: true \}\);/);
    expect(lensSource).toContain('src.addEventListener("input", schedule, true);');
    expect(lensSource).toContain("listMo.observe(list, { childList: true });");
    // 카드를 끌거나 고르기만 한 것(맨 바깥 style · class)은 다시 비추지 않는다
    expect(lensSource).toMatch(/r\.target === src && r\.type === "attributes" && \(r\.attributeName === "style" \|\| r\.attributeName === "class"\)/);
  });

  it("비춘 화면은 보기 전용: 낭독기 숨김, 키보드 닿지 않음, 눌러도 아무 일 없음", () => {
    expect(lensSource).toMatch(/class="lens-stage"[^>]*aria-hidden="true" @click\.capture\.stop\.prevent/);
    expect(helperSource).toContain('for (const el of copy.querySelectorAll<HTMLElement>("a, button, input, textarea, select, [tabindex]")) el.tabIndex = -1;');
    expect(helperSource).toContain('const DROP = ".vue-flow__handle, .addmemo, .expandev";');
  });
});

describe("모습", () => {
  it("카드와 구분되는 도구 창: 툴바와 같은 도구 면 + 캔버스 바탕색 안쪽 칸", () => {
    expect(css).toMatch(/\.lens \{[^}]*background: var\(--surface-elevated\);[^}]*box-shadow: var\(--shadow-lg\);/);
    expect(css).toMatch(/\.lens-body \{[^}]*background: var\(--surface-canvas\);/);
    expect(css).toMatch(/\.vue-flow__node\.lensed \{\s*outline: 1\.5px dashed var\(--brand-primary\);/);
  });

  it("표: 높이 제한을 풀고, 머리글은 위에 붙고, 올린 행을 강조한다", () => {
    expect(helperSource).toContain('card.style.removeProperty("--card-max-h")');
    expect(css).toMatch(/\.lens-stage \.lens-node thead th \{\s*position: sticky;\s*top: calc\(-1 \* var\(--space-3\) \/ var\(--lz, 1\)\);/);
    expect(css).toMatch(/\.lens-stage \.lens-node table \{\s*border-spacing: 0;/);
    expect(css).toMatch(/--row-line: inset 0 1px 0 var\(--brand-primary\), inset 0 -1px 0 var\(--brand-primary\);/);
    expect(css).toMatch(/tr:hover > td:first-child \{\s*box-shadow: var\(--row-line\), inset 1px 0 0 var\(--brand-primary\);/);
    expect(css).toMatch(/tr:hover > td:last-child \{\s*box-shadow: var\(--row-line\), inset -1px 0 0 var\(--brand-primary\);/);
    // 옅은 바탕색(연보라 · 회색)은 쓰지 않는다
    expect(css.slice(css.indexOf("/* --- 돋보기 (#741)"))).not.toMatch(/brand-primary-weak|var\(--hover\)|text-caption/);
  });

  it("넘어갈 때 자연스럽게: 새 내용이 떠오르고, 반대쪽으로 옮기면 옅어진 뒤 새 자리에서 나타난다", () => {
    expect(lensSource).toMatch(/el\?\.animate\?\.\(\[\{ opacity: 0, transform: "translateY\(6px\)" \}/);
    expect(appSource).toMatch(/<Transition name="lens-fade">\s*<CardLens v-if="lensShown" :key="lensAt"/);
    expect(css).toMatch(/\.lens-fade-leave-to \{\s*opacity: 0;/);
    expect(css).toMatch(/prefers-reduced-motion: reduce\) \{\s*\.lens \{\s*animation: none;\s*transition: none;/);
  });
});

describe("비추던 카드를 지웠을 때 (#812 리뷰)", () => {
  it("창 안 복제본을 원래 카드로 잡지 않는다: 복제본의 data-id를 지우고, 캔버스 노드 목록 안에서만 찾는다", () => {
    expect(helperSource).toContain('copy.removeAttribute("data-id");');
    expect(helperSource).toContain("`.vue-flow__nodes > .vue-flow__node[data-id=\"${CSS.escape(id)}\"]`");
    expect(lensSource).toContain("props.root.querySelector<HTMLElement>(lensNodeSelector(props.id))");
    expect(appSource).toContain("wrap.querySelector(lensNodeSelector(shownLensId.value))");
    expect(appSource + lensSource).not.toMatch(/querySelector[^\n]*`\.vue-flow__node\[data-id/);
  });

  it("카드가 없으면 창 머리에 종류 · 제목을 넘기지 않고(없는 카드의 `비교 · id` 방지), 지워졌다고 알린다", () => {
    expect(appSource).toContain(":kind=\"lensCard ? cardKind(lensCard.id) : ''\" :title=\"lensCard ? cv.cardTitle(lensCard.id) : ''\"");
    expect(lensSource).toContain('<p v-else-if="gone" class="lens-empty">이 카드는 캔버스에서 지워졌어요</p>');
    expect(lensSource).toMatch(/if \(!src\) \{ gone\.value = !!props\.id;/);
  });
});

describe("따라가기 중 상대 돋보기 (#965)", () => {
  it("따라가는 사람이 비추는 카드를 먼저 비추고, 내 캔버스에 없는 카드는 띄우지 않는다", () => {
    expect(appSource).toContain("return id && cv.cards.some((c) => c.id === id) ? id : null;");
    expect(appSource).toContain("const lensShown = computed(() => lensOn.value || !!followLensId.value);");
    expect(appSource).toContain(':by="followLensId && cv.followingUser ? { name: cv.followingUser.name, color: cv.followingUser.color } : null"');
  });

  it("상대 돋보기 창에는 누구 화면인지 보이고 고정 · 이동 · 끄기 버튼이 없다", () => {
    expect(lensSource).toContain('<span v-if="by" class="lens-by" :style="toneStyle(by.color)">{{ by.name }}님이 보는 카드</span>');
    expect(lensSource).toContain('<button v-if="!by" type="button" class="lens-btn" data-tip="끄기 (Z)"');
  });

  it("내 돋보기를 켜고 끄면 직접 조작이라 따라가기를 멈추고, 내 돋보기는 영역과 함께 알린다", () => {
    expect(appSource).toMatch(/function toggleLens\(\) \{\s*stopFollowingByUser\(\);/);
    expect(appSource).toContain("() => (lensOn.value ? lensId.value : null));");
  });
});
