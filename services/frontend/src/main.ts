import { createApp } from "vue";
import { createPinia } from "pinia";
import "@vue-flow/core/dist/style.css";
import "./style.css";
import App from "./App.vue";
import { setFavicon } from "./favicon";
createApp(App).use(createPinia()).mount("#app");
setFavicon();

/** 카드 안에서 가로로 밀어 보는 칸: 표 · 비교 원본 · 대시보드 표 · 보고서 표 */
const SCROLLER = ".card :is(.tw, .periods, .tbl, .docrep-tbl)";
// 카드의 스크롤바는 스크롤하는 동안만 보인다(CSS에는 "스크롤 중" 상태가 없어 .scrolling을 잠깐 붙인다)
const idle = new WeakMap<Element, number>();
document.addEventListener("scroll", ({ target }) => {
  if (!(target instanceof Element) || !target.matches(SCROLLER)) return;
  target.classList.add("scrolling");
  clearTimeout(idle.get(target));
  idle.set(target, window.setTimeout(() => target.classList.remove("scrolling"), 800));
}, { capture: true, passive: true });

// 마지막 입력 방식을 <html data-input>에 남긴다. 텍스트 입력칸은 마우스로 눌러도 :focus-visible이 켜지므로,
// 입력칸의 옅은 포커스 표시는 키보드로 왔을 때(data-input="kbd")만 보인다(#553)
document.addEventListener("keydown", (e) => { if (!e.metaKey && !e.ctrlKey && !e.altKey) document.documentElement.dataset.input = "kbd"; }, true);
document.addEventListener("pointerdown", () => { document.documentElement.dataset.input = "pointer"; }, true);

// 스크롤 전에도 마우스를 올리거나 안에 포커스가 들어오면 막대를 보인다. Chrome은 부모 :hover만으로는 막대 색을 다시 그리지 않아 클래스로 바꾼다(#553)
const reveal = (on: boolean) => (e: Event) => {
  const el = (e.target as Element | null)?.closest?.(SCROLLER);
  const to = (e as PointerEvent | FocusEvent).relatedTarget as Node | null;
  if (el && (on || !to || !el.contains(to))) el.classList.toggle("reveal", on);
};
document.addEventListener("pointerover", reveal(true), { passive: true });
document.addEventListener("pointerout", reveal(false), { passive: true });
document.addEventListener("focusin", reveal(true));
document.addEventListener("focusout", reveal(false));
