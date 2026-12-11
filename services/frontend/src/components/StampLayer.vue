<script setup lang="ts">
// 캔버스 도장 층(#245). Vue Flow 확대 층(zoom-pane 슬롯, 카드와 같이 이동 · 확대되는 transformationpane 안)에 캔버스 좌표로 그린다. 카드 노드가 아니라서 카드 고르기 · 선 · 상자 고르기와 섞이지 않는다.
// 도장 색 · 캐릭터는 찍은 사람의 사람 색(#737 toneOf)으로 정한다. 내 도장만 끌어 옮기고, 오른쪽 아래 손잡이로 크기를 바꾸고(#888), 지운다(서버 K005와 같은 규칙).
import { computed, ref } from "vue";
import { useVueFlow } from "@vue-flow/core";
import { STAMP_NAMES, useCanvas, type Stamp } from "../stores/canvas";
import { clampStampSize, STAMP_SIZE } from "../stores/stamps";
import { stampBtnScale, stampSrc, stampSrcset } from "./stamps";

const cv = useCanvas();
const flow = useVueFlow("canvas");

/**
 * 도장 하나의 자리(캔버스 좌표). 층이 카드와 같이 확대되므로 이동 · 확대를 따로 곱하지 않고, 늘 카드와 같은 비율로 보인다(#884).
 * 툴팁은 --inv(확대의 역수)로 원래 크기를 지키고, 모서리 버튼은 작아진 도장을 덮지 않을 만큼만(--btn) 되돌린다.
 */
function boxOf(p: { x: number; y: number; size: number }) {
  const zoom = flow.viewport.value.zoom;
  return { left: `${p.x}px`, top: `${p.y}px`, width: `${p.size}px`, height: `${p.size}px`, "--inv": String(1 / zoom), "--btn": String(stampBtnScale(zoom, p.size)) };
}

/** 화면에 보이는 도장 크기(sizes). 브라우저가 이것 × 화면 배율에 맞는 그림을 고른다 */
const screenPx = (size: number) => `${Math.round(size * flow.viewport.value.zoom)}px`;

const shown = computed(() => cv.stamps.map((s) => {
  const tone = cv.toneOf(s.authorId ?? -1);
  const mine = cv.ownsStamp(s);
  // 툴팁은 찍은 사람 이름만(도장 종류는 그림에 적혀 있다). 낭독기에는 종류까지 읽어 준다
  return { s, mine, src: stampSrc(tone.character, s.stamp), srcset: stampSrcset(tone.character, s.stamp), tip: s.author, label: `${s.author}님의 도장 · ${STAMP_NAMES[s.stamp]}` };
}));

// 끌기: 도장을 끌면 옮기고(누른 자리와 왼쪽 위의 차이를 유지), 손잡이를 끌면 왼쪽 위를 고정하고 크기를 바꾼다. 놓을 때 한 번만 보낸다
const drag = ref<{ id: string; mode: "move" | "size"; dx: number; dy: number; x: number; y: number; from: number; size: number; moved: boolean } | null>(null);
function toFlow(e: PointerEvent) { return flow.screenToFlowCoordinate({ x: e.clientX, y: e.clientY }); }
function down(e: PointerEvent, s: Stamp, mode: "move" | "size" = "move") {
  if (e.button !== 0 || cv.readOnly) return;
  if (cv.followingUserId != null) cv.stopFollowing();  // 직접 편집하면 따라가기를 지금 자리에서 멈춘다(useCollaboratorFollow와 같음)
  const p = toFlow(e);
  const size = s.size ?? STAMP_SIZE;
  drag.value = { id: s.id, mode, dx: p.x - s.x, dy: p.y - s.y, x: s.x, y: s.y, from: size, size, moved: false };
  (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
}
function move(e: PointerEvent) {
  const d = drag.value; if (!d) return;
  const p = toFlow(e);
  const x = p.x - d.dx, y = p.y - d.dy;  // 누른 자리에서 움직인 만큼을 더한 왼쪽 위
  if (d.mode === "move") { d.x = x; d.y = y; }
  else d.size = clampStampSize(d.from + (x - d.x + (y - d.y)) / 2);  // 대각선 방향으로 끈 거리
  d.moved = true;
}
function up() {
  const d = drag.value; drag.value = null;
  if (d?.moved && d.mode === "size") cv.resizeStamp(d.id, d.size);
  else if (d?.moved) cv.moveStamp(d.id, Math.round(d.x), Math.round(d.y));
}
const placeOf = (s: Stamp) => (drag.value?.id === s.id ? drag.value : { x: s.x, y: s.y, size: s.size ?? STAMP_SIZE });
const KEY_STEP = 12;  // 키보드로 한 번에 바꾸는 크기
function key(e: KeyboardEvent, s: Stamp) {
  if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); e.stopPropagation(); cv.removeStamp(s.id); }
  const step = e.metaKey || e.ctrlKey || e.altKey ? 0 : e.key === "+" || e.key === "=" ? KEY_STEP : e.key === "-" ? -KEY_STEP : 0;
  if (step) { e.preventDefault(); e.stopPropagation(); cv.resizeStamp(s.id, (s.size ?? STAMP_SIZE) + step); }
}
</script>

<template>
  <div class="stamp-layer">
    <div v-for="v in shown" :key="v.s.id" class="stamp" :class="{ mine: v.mine && !cv.readOnly, nopan: v.mine && !cv.readOnly, dragging: drag?.id === v.s.id && drag.mode === 'move', sizing: drag?.id === v.s.id && drag.mode === 'size' }"
      :style="boxOf(placeOf(v.s))"
      role="img" :aria-label="v.label" :data-tip="v.tip" :tabindex="v.mine && !cv.readOnly ? 0 : undefined"
      @pointerdown="v.mine && !cv.readOnly && down($event, v.s)" @pointermove="move" @pointerup="up" @pointercancel="drag = null"
      @keydown="v.mine && !cv.readOnly && key($event, v.s)">
      <img :src="v.src" :srcset="v.srcset" :sizes="screenPx(placeOf(v.s).size)" alt="" draggable="false" />
      <button v-if="v.mine && !cv.readOnly" type="button" class="stamp-btn stamp-del" :aria-label="`${STAMP_NAMES[v.s.stamp]} 도장 지우기`"
        @pointerdown.stop @click.stop="cv.removeStamp(v.s.id)">
        <svg viewBox="0 0 12 12" aria-hidden="true"><path d="M3 3l6 6M9 3l-6 6" /></svg>
      </button>
      <span v-if="v.mine && !cv.readOnly" class="stamp-btn stamp-size" aria-hidden="true"
        @pointerdown.stop="down($event, v.s, 'size')">
        <svg viewBox="0 0 12 12"><path d="M3 6V3h3M9 6v3H6M3 3l6 6" /></svg>
      </span>
    </div>
  </div>
</template>
