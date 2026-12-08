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
