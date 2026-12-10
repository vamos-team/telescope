<script setup lang="ts">
// 캔버스 도장 층(#245). Vue Flow 확대 층(zoom-pane 슬롯, 카드와 같이 이동 · 확대되는 transformationpane 안)에 캔버스 좌표로 그린다. 카드 노드가 아니라서 카드 고르기 · 선 · 상자 고르기와 섞이지 않는다.
// 도장 색 · 캐릭터는 찍은 사람의 사람 색(#737 toneOf)으로 정한다. 내 도장만 끌어 옮기고 지운다(서버 K005와 같은 규칙).
import { computed, ref } from "vue";
import { useVueFlow } from "@vue-flow/core";
import { STAMP_NAMES, useCanvas, type Stamp } from "../stores/canvas";
import { STAMP_MIN_SCREEN, STAMP_SIZE, stampSrc, stampSrcset } from "./stamps";

const cv = useCanvas();
const flow = useVueFlow("canvas");

/**
 * 도장 하나의 자리(캔버스 좌표. 층이 카드와 같이 확대되므로 이동 · 확대를 따로 곱하지 않는다). 많이 줄인 화면에서도 화면에서
 * {@link STAMP_MIN_SCREEN}px 아래로 작아지지 않게(가운데 기준) 키우고, 툴팁 · × 버튼은 --inv(확대의 역수)로 원래 크기를 지킨다.
 */
function boxOf(p: { x: number; y: number }) {
  const zoom = flow.viewport.value.zoom;
  const size = Math.max(STAMP_SIZE, STAMP_MIN_SCREEN / zoom);
  const off = (size - STAMP_SIZE) / 2;
  return { left: `${p.x - off}px`, top: `${p.y - off}px`, width: `${size}px`, height: `${size}px`, "--inv": String(1 / zoom) };
}

/** 화면에 보이는 도장 크기(sizes). 브라우저가 이것 × 화면 배율에 맞는 그림을 고른다 */
const screenPx = computed(() => `${Math.round(Math.max(STAMP_SIZE * flow.viewport.value.zoom, STAMP_MIN_SCREEN))}px`);

const shown = computed(() => cv.stamps.map((s) => {
  const tone = cv.toneOf(s.authorId ?? -1);
  const mine = cv.ownsStamp(s);
  // 툴팁은 찍은 사람 이름만(도장 종류는 그림에 적혀 있다). 낭독기에는 종류까지 읽어 준다
  return { s, mine, src: stampSrc(tone.character, s.stamp), srcset: stampSrcset(tone.character, s.stamp), tip: s.author, label: `${s.author}님의 도장 · ${STAMP_NAMES[s.stamp]}` };
}));

// 끌어 옮기기: 누른 자리와 도장 왼쪽 위의 차이를 유지한다. 놓을 때 한 번만 보낸다
const drag = ref<{ id: string; dx: number; dy: number; x: number; y: number; moved: boolean } | null>(null);
function toFlow(e: PointerEvent) { return flow.screenToFlowCoordinate({ x: e.clientX, y: e.clientY }); }
function down(e: PointerEvent, s: Stamp) {
  if (e.button !== 0 || cv.readOnly) return;
  if (cv.followingUserId != null) cv.stopFollowing();  // 직접 편집하면 따라가기를 지금 자리에서 멈춘다(useCollaboratorFollow와 같음)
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
      <img :src="v.src" :srcset="v.srcset" :sizes="screenPx" alt="" draggable="false" />
      <button v-if="v.mine && !cv.readOnly" type="button" class="stamp-del" :aria-label="`${STAMP_NAMES[v.s.stamp]} 도장 지우기`"
        @pointerdown.stop @click.stop="cv.removeStamp(v.s.id)">
        <svg viewBox="0 0 12 12" aria-hidden="true"><path d="M3 3l6 6M9 3l-6 6" /></svg>
      </button>
    </div>
  </div>
</template>
