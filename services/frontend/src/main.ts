import { createApp } from "vue";
import { createPinia } from "pinia";
import "@vue-flow/core/dist/style.css";
import "./style.css";
import App from "./App.vue";
import { setFavicon } from "./favicon";
createApp(App).use(createPinia()).mount("#app");
setFavicon();

// 카드의 스크롤바는 스크롤하는 동안만 보인다(CSS에는 "스크롤 중" 상태가 없어 .scrolling을 잠깐 붙인다)
const idle = new WeakMap<Element, number>();
document.addEventListener("scroll", ({ target }) => {
  if (!(target instanceof Element) || !target.matches(".card .tw, .card .periods")) return;
  target.classList.add("scrolling");
  clearTimeout(idle.get(target));
  idle.set(target, window.setTimeout(() => target.classList.remove("scrolling"), 800));
}, { capture: true, passive: true });

// 스크롤 전에도 마우스를 올리거나 안에 포커스가 들어오면 막대를 보인다. Chrome은 부모 :hover만으로는 막대 색을 다시 그리지 않아 클래스로 바꾼다(#553)
const SCROLLER = ".card .tw, .card .periods";
const reveal = (on: boolean) => (e: Event) => {
  const el = (e.target as Element | null)?.closest?.(SCROLLER);
  const to = (e as PointerEvent | FocusEvent).relatedTarget as Node | null;
  if (el && (on || !to || !el.contains(to))) el.classList.toggle("reveal", on);
};
document.addEventListener("pointerover", reveal(true), { passive: true });
document.addEventListener("pointerout", reveal(false), { passive: true });
document.addEventListener("focusin", reveal(true));
document.addEventListener("focusout", reveal(false));
