// 카드 크기 조절 제한(#691). 크기는 현재 화면에만 적용하고 저장 · 동기화 · 되돌리기 대상이 아니다(docs/frontend/design-system.md 5.2).
// 최대 폭은 종류별 상수, 최대 높이는 "내용이 다 보이는 높이"를 재서 `--card-max-h`로 카드에 심는다. 끌기(App.vue resizeCard)는 두 변수를 읽는다.
import type { Directive } from "vue";

export type CardSizeKind = "table" | "doc" | "summary" | "analyst_view" | "memo" | "dash" | "compare";

/** 종류별 최대 폭(px). 보고서형 문서는 따로 넓다 */
export const CARD_MAX_W: Record<CardSizeKind, number> = { table: 900, doc: 520, summary: 560, analyst_view: 560, memo: 480, dash: 760, compare: 640 };
export const DOC_REPORT_MAX_W = 840;
/** 표가 아주 길어도 카드가 끝없이 커지지 않게 하는 높이 상한(px) */
export const CARD_MAX_H_CAP = 1600;
/** 본문(스크롤 영역)이 줄어들 수 있는 최소 높이(px). CSS `.card-body` min-height와 같다 */
export const MIN_BODY_H = 60;

/** 머리 · 꼬리 · 그림처럼 크기 조절 때 줄지 않는 부분의 높이 합(캔버스 좌표). 카드 최소 높이 = 이 값 + MIN_BODY_H */
export const cardFixedHeight = (card: HTMLElement, scale = 1) =>
  [...card.children].filter((k) => k.matches("header, footer, .nimg, .cmemo")).reduce((a, k) => a + k.getBoundingClientRect().height / scale, 0);

export const maxWidthOf = (kind: CardSizeKind, report = false) => (kind === "doc" && report ? DOC_REPORT_MAX_W : CARD_MAX_W[kind]);

/** 끌어 정한 크기를 최소~최대 안으로. 최대가 최소보다 작으면(내용이 아주 짧은 카드) 최소가 이긴다 */
export const clampSize = (value: number, min: number, max: number) => Math.max(min, Math.min(max, value));

/** 내용이 줄어 최대가 현재 크기보다 작아졌으면 최대로 줄인다. 아니면 그대로 둔다(키운 크기를 유지) */
export const fitToMax = (current: number, max: number) => (Number.isFinite(max) && current > max ? max : current);

/** CSS 변수(`--card-max-h` · `--card-max-w`) 값. 없거나 숫자가 아니면 제한 없음 */
export const readMax = (cs: CSSStyleDeclaration, name: "--card-max-h" | "--card-max-w") => {
  const v = parseFloat(cs.getPropertyValue(name));
  return Number.isFinite(v) ? v : Number.POSITIVE_INFINITY;
};

interface Binding { kind: CardSizeKind; report?: boolean }
const cleanups = new WeakMap<HTMLElement, () => void>();
const bindings = new WeakMap<HTMLElement, Binding>();

// 카드 DOM을 보는 지시자: 내용이 바뀌거나 폭이 바뀌면 "본문 상한을 푼 자연 높이"를 재서 최대 높이를 다시 정한다.
// 재는 동안만 .card-measure(높이 · 본문 상한 해제)를 붙였다 떼므로 화면에는 그려지지 않는다.
export const cardSize: Directive<HTMLElement, Binding> = {
  mounted(el, binding) {
    bindings.set(el, binding.value);
    let raf = 0;
    const measure = () => {
      raf = 0;
      const h = el.style.height;
      el.classList.add("card-measure");
      el.style.height = "";
      const natural = el.offsetHeight;
      el.classList.remove("card-measure");
      el.style.height = h;
      if (!natural) return;  // 숨겨진 카드는 잴 수 없다
      const b = bindings.get(el)!, maxH = Math.min(natural, CARD_MAX_H_CAP), maxW = maxWidthOf(b.kind, b.report);
      el.style.setProperty("--card-max-h", `${maxH}px`);
      el.style.setProperty("--card-max-w", `${maxW}px`);
      if (h) el.style.height = `${fitToMax(parseFloat(h), maxH)}px`;
      if (el.style.width) el.style.width = `${fitToMax(parseFloat(el.style.width), maxW)}px`;
    };
    const schedule = () => { if (!raf) raf = requestAnimationFrame(measure); };
    const ro = new ResizeObserver(schedule);
    ro.observe(el);
    // 카드 자신(클래스 · 우리가 쓰는 스타일)의 바뀜은 내용이 아니므로 무시
    const mo = new MutationObserver((rs) => { if (rs.some((r) => r.target !== el)) schedule(); });
    mo.observe(el, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ["style"] });
    el.addEventListener("load", schedule, true);  // 이미지 · 차트가 늦게 뜨는 경우
    void document.fonts?.ready.then(schedule);
    schedule();
    cleanups.set(el, () => { ro.disconnect(); mo.disconnect(); el.removeEventListener("load", schedule, true); cancelAnimationFrame(raf); });
  },
  updated(el, binding) { bindings.set(el, binding.value); },
  unmounted(el) { cleanups.get(el)?.(); cleanups.delete(el); bindings.delete(el); },
};
