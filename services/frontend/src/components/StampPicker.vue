<script setup lang="ts">
// 하단 중앙바 [도장] 버튼과 도장 고르기 메뉴(#245). 내 캐릭터 · 내 색 도장 10종만 보여 준다(사람 색 = 도장 색, #737).
// 하나를 고르면 메뉴를 닫고 pick을 알린다. 찍을 자리는 부른 쪽(App)이 캔버스 클릭으로 받는다.
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { STAMP_KINDS, STAMP_NAMES, useCanvas, type StampKind } from "../stores/canvas";
import { DOCK_TOOLS, dockTip } from "./dockTools";
import { stampSrc } from "./stamps";

const props = defineProps<{ open: boolean; aiming: StampKind | null }>();
const emit = defineEmits<{ "update:open": [boolean]; pick: [StampKind] }>();

const cv = useCanvas();
const tone = computed(() => cv.toneOf(cv.user?.id ?? -1));
const items = computed(() => STAMP_KINDS.map((k) => ({ k, name: STAMP_NAMES[k], src: stampSrc(tone.value.character, k) })));

const root = ref<HTMLElement | null>(null);
const menu = ref<HTMLElement | null>(null);
function close() { emit("update:open", false); }
function choose(k: StampKind) { emit("pick", k); close(); }
// 메뉴 밖을 누르거나 Esc면 닫는다. 열리면 첫 도장에 포커스(키보드로 바로 고르게)
function outside(e: PointerEvent) { if (!root.value?.contains(e.target as Node)) close(); }
function esc(e: KeyboardEvent) { if (e.key === "Escape") { e.stopPropagation(); close(); } }
watch(() => props.open, (o) => {
  if (o) {
    document.addEventListener("pointerdown", outside, true);
    document.addEventListener("keydown", esc, true);
    nextTick(() => menu.value?.querySelector<HTMLButtonElement>("button")?.focus());
  } else {
    document.removeEventListener("pointerdown", outside, true);
    document.removeEventListener("keydown", esc, true);
  }
});
onBeforeUnmount(() => { document.removeEventListener("pointerdown", outside, true); document.removeEventListener("keydown", esc, true); });
</script>

<template>
  <div ref="root" class="stamp-pick">
    <button type="button" :data-tip="open ? undefined : dockTip('stamp')" aria-label="도장" :aria-keyshortcuts="DOCK_TOOLS.stamp.aria"
      aria-haspopup="menu" :aria-expanded="open" :aria-pressed="!!aiming" @click="emit('update:open', !open)">
      <!-- 찍힌 도장 자국: 두 겹 원 + 가운데 별 -->
      <svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="7.5" /><circle cx="10" cy="10" r="5.4" stroke-width="1" /><path d="M10 7.2l.85 1.75 1.9.25-1.4 1.3.35 1.9L10 11.5l-1.7.9.35-1.9-1.4-1.3 1.9-.25z" stroke-width="1.1" stroke-linejoin="round" /></svg>
    </button>
    <div v-if="open" ref="menu" class="stamp-menu" role="menu" :aria-label="`내 도장 · ${tone.name} ${tone.characterName}`" :style="{ '--c': tone.color }">
      <p class="stamp-menu-head"><span class="sw" aria-hidden="true" />내 도장 · {{ tone.name }} {{ tone.characterName }}</p>
      <div class="stamp-grid">
        <button v-for="it in items" :key="it.k" type="button" role="menuitem" :aria-label="`${it.name} 도장 찍기`" @click="choose(it.k)">
          <img :src="it.src" alt="" draggable="false" /><span>{{ it.name }}</span>
        </button>
      </div>
      <p class="stamp-menu-foot">고른 뒤 캔버스를 누르면 찍혀요 · Esc 취소</p>
    </div>
  </div>
</template>
