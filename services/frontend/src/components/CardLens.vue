<script setup lang="ts">
// 캔버스 돋보기(#741): 돋보기를 켠 채 누른 카드(공시 · 문서 · 메모 · AI 요약 등)를 캔버스 여백의 창에 크게 비춰 보인다.
// 카드 컴포넌트를 한 번 더 띄우지 않고 캔버스 위 그 카드의 화면을 그대로 복제해 비춘다(미러링):
// 내 편집 · 협업자 편집으로 카드 화면이 바뀌면 MutationObserver가 알아채 다음 프레임에 다시 비추고, 글을 쓰는 중(textarea 값)도 따라간다.
// 비춘 화면은 보기 전용(aria-hidden, 키보드 닿지 않음, 눌러도 아무 일 없음)이다. 낭독기에는 창 이름(카드 종류 · 제목)만 알리고, 내용은 캔버스의 카드에서 읽는다.
// 표를 읽기 쉽게: 카드 높이 제한을 풀어 표 전체를 보이고, 머리글은 창 위에 붙고(sticky), 마우스를 올린 행을 강조한다(CSS).
// 창 머리를 끌면 원하는 곳으로 옮긴다(#866). 자리는 App이 캔버스 안으로 맞춘다(placeLens).
// 고정(핀)을 켜면 다른 카드를 눌러도 이 카드를 계속 비춘다(App이 lensId를 바꾸지 않음).
// 따라가기(#965): 따라가는 사람이 돋보기로 비추는 카드면 머리에 "{이름}님이 보는 카드"를 그 사람 색으로 보이고,
// 고정 · 이동 · 끄기 버튼은 숨긴다(상대 화면을 보는 중이라 내가 바꾸지 않는다. 그만 보려면 따라가기를 멈춘다).
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { toneStyle } from "../stores/canvas";
import { lensNodeSelector, lensScale, lensStrip, lensWidth } from "./cardLens";

const props = defineProps<{
  /** 비출 카드 id. 없으면 안내만 보인다 */
  id: string | null;
  /** 카드 종류 이름(공시 · 메모 · AI 요약 …)과 제목: 창 머리에 쓴다 */
  kind: string;
  title: string;
  /** 카드를 찾을 캔버스 영역(.flow-wrap) */
  root: HTMLElement | null;
  /** 고정(핀): 켜져 있으면 다른 카드를 눌러도 바뀌지 않는다 */
  pinned: boolean;
  /** 이 창에서 카드로 이동해 왔는지(#894): 켜져 있으면 [카드로 이동] 버튼이 [돌아가기]가 된다 */
  away: boolean;
  /** 따라가는 사람의 돋보기를 비추는 중이면 그 사람(#965). 있으면 버튼을 숨기고 이름 표시를 단다 */
  by?: { name: string; color: string } | null;
}>();
const emit = defineEmits<{ close: []; go: [id: string]; back: []; pin: []; move: [x: number, y: number]; resize: [] }>();

const box = ref<HTMLElement | null>(null);
// 창 머리 끌기(#866): 잡은 자리와 창 왼쪽 위의 차이를 지키며 화면 좌표로 알린다. 살짝 눌린 것은 옮기지 않는다
let grab: { dx: number; dy: number; x: number; y: number; on: boolean } | null = null;
const dragging = ref(false);
function grabStart(e: PointerEvent) {
  if (e.button !== 0 || (e.target as Element).closest("button") || !box.value) return;
  const r = box.value.getBoundingClientRect();
  grab = { dx: e.clientX - r.left, dy: e.clientY - r.top, x: e.clientX, y: e.clientY, on: false };
  (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
}
function grabMove(e: PointerEvent) {
  if (!grab) return;
  if (!grab.on && Math.hypot(e.clientX - grab.x, e.clientY - grab.y) < 4) return;
  grab.on = dragging.value = true;
  emit("move", e.clientX - grab.dx, e.clientY - grab.dy);
}
function grabEnd() { grab = null; dragging.value = false; }

const body = ref<HTMLElement | null>(null);
const head = ref<HTMLElement | null>(null);
const stage = ref<HTMLElement | null>(null);
const zoom = ref(1);
const width = ref(0);
const gone = ref(false);
/** 카드 테두리 강조색(--hl): 머리의 종류 점에 써서 어느 카드인지 캔버스와 같은 색으로 잇는다 */
const tone = ref("");

let src: HTMLElement | null = null;
let raf = 0;
let mo: MutationObserver | null = null;
let listMo: MutationObserver | null = null;
let ro: ResizeObserver | null = null;

function findSrc(): HTMLElement | null {
  if (!props.id || !props.root) return null;
  return props.root.querySelector<HTMLElement>(lensNodeSelector(props.id));
}

/** 다음 프레임에 한 번만 다시 비춘다(한 번에 여러 변경이 와도 한 번) */
function schedule() {
  if (!raf) raf = requestAnimationFrame(mirror);
}

// 창 폭은 카드 폭에 맞춰 정하고(lensWidth), 배율은 그 안쪽 폭에 맞춘다(lensScale)
function fit() {
  if (!src || !body.value) return;
  const chrome = (parseFloat(getComputedStyle(body.value).paddingLeft) || 0) * 2 + 2;
  width.value = lensWidth(src.offsetWidth, props.root?.clientWidth ?? 0, chrome);
  zoom.value = lensScale(src.offsetWidth, width.value - chrome);
}

function mirror() {
  raf = 0;
  const next = findSrc();
  if (next !== src) bindSrc(next);
  if (!stage.value) return;
  if (!src) { gone.value = !!props.id; stage.value.replaceChildren(); return; }
  gone.value = false;
  const copy = src.cloneNode(true) as HTMLElement;
  lensStrip(src, copy);
  stage.value.replaceChildren(copy);
  tone.value = getComputedStyle(src).getPropertyValue("--hl").trim();
  fit();
}

// 캔버스에서 그 카드를 옮기거나(위치 style) 고르기 표시(class)만 바뀐 것은 비춘 화면과 상관없으므로 다시 비추지 않는다
function onMutate(records: MutationRecord[]) {
  if (records.every((r) => r.target === src && r.type === "attributes" && (r.attributeName === "style" || r.attributeName === "class"))) return;
  schedule();
}

function bindSrc(next: HTMLElement | null) {
  mo?.disconnect();
  src?.removeEventListener("input", schedule, true);
  src = next;
  if (!src) return;
  mo = new MutationObserver(onMutate);
  mo.observe(src, { subtree: true, childList: true, characterData: true, attributes: true });
  src.addEventListener("input", schedule, true);  // 글을 쓰는 중(textarea 값)은 DOM이 바뀌지 않으므로 입력으로 따라간다
}

onMounted(() => {
  // 카드가 지워지거나 다시 그려지면(노드 목록이 바뀜) 다시 찾는다
  const list = props.root?.querySelector(".vue-flow__nodes");
  if (list) { listMo = new MutationObserver(schedule); listMo.observe(list, { childList: true }); }
  if (typeof ResizeObserver !== "undefined" && body.value) {
    ro = new ResizeObserver(() => { fit(); emit("resize"); });
    ro.observe(body.value);
    if (props.root) ro.observe(props.root);  // 사이드바 · 화면 크기로 캔버스가 좁아지면 옮겨 둔 창도 안으로 들인다
  }
  mirror();
});
// 다른 카드로 넘어가면: 맨 위부터, 새 내용이 살짝 떠오르며 나타난다(창 폭은 CSS가 부드럽게 바꾼다). 동작 줄이기면 바로 바뀐다
const calm = () => typeof matchMedia !== "undefined" && matchMedia("(prefers-reduced-motion: reduce)").matches;
watch(() => props.id, () => nextTick(() => {
  body.value?.scrollTo({ top: 0 });
  mirror();
  if (calm()) return;
  for (const el of [stage.value, head.value?.querySelector(".lens-title")]) {
    el?.animate?.([{ opacity: 0, transform: "translateY(6px)" }, { opacity: 1, transform: "none" }], { duration: 220, easing: "cubic-bezier(.2,0,0,1)" });
  }
}));
onBeforeUnmount(() => {
  cancelAnimationFrame(raf);
  bindSrc(null);
  listMo?.disconnect();
  ro?.disconnect();
});
</script>

<template>
  <section ref="box" class="lens" :class="{ dragging }" :style="width ? { width: width + 'px' } : undefined" role="region"
    :aria-label="by ? `${by.name}님의 돋보기: ${kind} ${title}` : id ? `돋보기: ${kind} ${title}` : '돋보기'">
    <header ref="head" class="lens-head" @pointerdown="grabStart" @pointermove="grabMove" @pointerup="grabEnd" @lostpointercapture="grabEnd">
      <svg class="lens-mark" viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6.5" /><path d="M20 20l-4.2-4.2" /></svg>
      <template v-if="id && !gone">
        <span class="lens-kind" :style="tone ? { '--k': tone } : undefined">{{ kind }}</span>
        <b class="lens-title" :title="title">{{ title }}</b>
        <span v-if="by" class="lens-by" :style="toneStyle(by.color)">{{ by.name }}님이 보는 카드</span>
        <template v-else>
        <button type="button" class="lens-btn" :class="{ on: pinned }" :data-tip="pinned ? '고정 풀기' : '고정'"
          aria-label="이 카드 고정" :aria-pressed="pinned" @click="emit('pin')">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path class="pin-body" d="M9 4h6M10 4v5.2l-2.6 2.9a1 1 0 0 0-.4.8V14h10v-1.1a1 1 0 0 0-.4-.8L14 9.2V4" /><path d="M12 14v6" /></svg></button>
        <button type="button" class="lens-btn" :data-tip="away ? '돌아가기' : '카드로 이동'" :aria-label="away ? '이동하기 전 화면으로 돌아가기' : '캔버스에서 이 카드로 이동'"
          @click="away ? emit('back') : emit('go', id)">
          <svg v-if="away" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 14L4 9l5-5" /><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11" /></svg>
          <svg v-else viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="6.5" /><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3" /></svg></button>
        </template>
      </template>
      <b v-else class="lens-title muted">돋보기</b>
      <button v-if="!by" type="button" class="lens-btn" data-tip="끄기 (Z)" aria-label="돋보기 끄기" @click="emit('close')">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6.5 6.5l11 11M17.5 6.5l-11 11" /></svg></button>
    </header>
    <div ref="body" class="lens-body nowheel">
      <p v-if="!id" class="lens-empty">카드를 누르면 여기에 크게 보여요</p>
      <p v-else-if="gone" class="lens-empty">이 카드는 캔버스에서 지워졌어요</p>
      <!-- 비춘 화면 안의 버튼 · 링크는 눌러도 아무 일이 없게 막는다(행 강조 · 스크롤용 마우스만 받음) -->
      <div v-show="id && !gone" ref="stage" class="lens-stage" :style="{ zoom, '--lz': zoom }" aria-hidden="true" @click.capture.stop.prevent @pointerdown.capture.stop @dblclick.capture.stop.prevent />
    </div>
  </section>
</template>
