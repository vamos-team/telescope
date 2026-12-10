<script setup lang="ts">
// 캔버스 도장 층(#245). Vue Flow 확대 층(zoom-pane 슬롯) 안에 캔버스 좌표로 그린다. 카드 노드가 아니라서 카드 고르기 · 선 · 상자 고르기와 섞이지 않는다.
// 도장 색 · 캐릭터는 찍은 사람의 사람 색(#737 toneOf)으로 정한다. 내 도장만 끌어 옮기고 지운다(서버 K005와 같은 규칙).
import { computed, ref } from "vue";
import { useVueFlow } from "@vue-flow/core";
import { STAMP_NAMES, useCanvas, type Stamp } from "../stores/canvas";
import { STAMP_MIN_SCREEN, STAMP_SIZE, stampSrc } from "./stamps";

const cv = useCanvas();
const flow = useVueFlow("canvas");

/**
 * 도장 하나의 화면 자리(화면 좌표 = 캔버스 좌표 × 확대 + 이동). 층을 통째로 줄이지 않고 도장마다 계산해, 많이 줄인 화면에서도
 * 도장이 {@link STAMP_MIN_SCREEN}px 아래로 작아지지 않고(가운데 기준) 툴팁 글자도 원래 크기로 보인다.
 */
function boxOf(p: { x: number; y: number }) {
  const { x: vx, y: vy, zoom } = flow.viewport.value;
  const size = Math.max(STAMP_SIZE * zoom, STAMP_MIN_SCREEN);
  const cx = (p.x + STAMP_SIZE / 2) * zoom + vx, cy = (p.y + STAMP_SIZE / 2) * zoom + vy;
  return { left: `${cx - size / 2}px`, top: `${cy - size / 2}px`, width: `${size}px`, height: `${size}px` };
}

const shown = computed(() => cv.stamps.map((s) => {
  const tone = cv.toneOf(s.authorId ?? -1);
  const mine = cv.ownsStamp(s);
  // 툴팁은 찍은 사람 이름만(도장 종류는 그림에 적혀 있다). 낭독기에는 종류까지 읽어 준다
  return { s, mine, src: stampSrc(tone.character, s.stamp), tip: s.author, label: `${s.author}님의 도장 · ${STAMP_NAMES[s.stamp]}` };
}));

// 끌어 옮기기: 누른 자리와 도장 왼쪽 위의 차이를 유지한다. 놓을 때 한 번만 보낸다
const drag = ref<{ id: string; dx: number; dy: number; x: number; y: number; moved: boolean } | null>(null);
function toFlow(e: PointerEvent) { return flow.screenToFlowCoordinate({ x: e.clientX, y: e.clientY }); }
function down(e: PointerEvent, s: Stamp) {
  if (e.button !== 0 || cv.readOnly) return;
  const p = toFlow(e);
  drag.value = { id: s.id, dx: p.x - s.x, dy: p.y - s.y, x: s.x, y: s.y, moved: false };
  (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
}
function move(e: PointerEvent) {
  const d = drag.value; if (!d) return;
  const p = toFlow(e);
  d.x = p.x - d.dx; d.y = p.y - d.dy; d.moved = true;
}
function up() {
  const d = drag.value; drag.value = null;
  if (d?.moved) cv.moveStamp(d.id, Math.round(d.x), Math.round(d.y));
}
const posOf = (s: Stamp) => (drag.value?.id === s.id ? { x: drag.value.x, y: drag.value.y } : s);
function key(e: KeyboardEvent, s: Stamp) {
  if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); e.stopPropagation(); cv.removeStamp(s.id); }
}
</script>

<template>
  <div class="stamp-layer">
    <div v-for="v in shown" :key="v.s.id" class="stamp" :class="{ mine: v.mine && !cv.readOnly, nopan: v.mine && !cv.readOnly, dragging: drag?.id === v.s.id }"
      :style="boxOf(posOf(v.s))"
      role="img" :aria-label="v.label" :data-tip="v.tip" :tabindex="v.mine && !cv.readOnly ? 0 : undefined"
      @pointerdown="v.mine && !cv.readOnly && down($event, v.s)" @pointermove="move" @pointerup="up" @pointercancel="drag = null"
      @keydown="v.mine && !cv.readOnly && key($event, v.s)">
      <img :src="v.src" alt="" draggable="false" />
      <button v-if="v.mine && !cv.readOnly" type="button" class="stamp-del" :aria-label="`${STAMP_NAMES[v.s.stamp]} 도장 지우기`"
        @pointerdown.stop @click.stop="cv.removeStamp(v.s.id)">
        <svg viewBox="0 0 12 12" aria-hidden="true"><path d="M3 3l6 6M9 3l-6 6" /></svg>
      </button>
    </div>
  </div>
</template>
