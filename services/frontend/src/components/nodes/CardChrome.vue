<script setup lang="ts">
// 카드 바깥 장식 (카드 위에 띄움): 검토 지적 라벨, 고른 카드의 + (메모 카드 달기), 오른쪽 위 스텔라(stella가 만든 카드, #569)
import { computed, nextTick, onUnmounted, ref, watch } from "vue";
import { useVueFlow } from "@vue-flow/core";
import { useCanvas } from "../../stores/canvas";
import AiMark from "./AiMark.vue";

const props = defineProps<{ id: string; memo?: boolean }>();
const emit = defineEmits<{ flag: [id: string] }>();
const cv = useCanvas();
const flow = useVueFlow("canvas");
const LV = { bad: "근거 부족", warn: "확인 필요" } as const;
// 지적 라벨은 "근거 부족 · 확인 필요"만 짧게 보이고, 누르면 같은 자리에서 무엇이 부족한지 펼친다(#553)
const flags = computed(() => (cv.flags[props.id] ?? []).map((f) => {
  const claim = cv.latest?.review.claims.find((c) => c.id === f.ref);
  return { ...f, detail: f.text === LV[f.level] ? "" : f.text, claim: claim?.text ?? "", need: claim?.need ?? "" };
}));
const level = computed(() => flags.value.some((f) => f.level === "bad") ? "bad" : "warn");
const open = ref(false);
const root = ref<HTMLElement | null>(null);
const flagBtn = ref<HTMLButtonElement | null>(null), closeBtn = ref<HTMLButtonElement | null>(null);
function togglePop() {
  if (open.value) return closePop(false);
  open.value = true;
  nextTick(() => closeBtn.value?.focus());
}
function closePop(restoreFocus: boolean) {
  if (!open.value) return;
  open.value = false;
  if (restoreFocus) nextTick(() => flagBtn.value?.focus());
}
function onDocDown(e: PointerEvent) { if (root.value && !root.value.contains(e.target as Node)) open.value = false; }
watch(open, (v) => v ? document.addEventListener("pointerdown", onDocDown, true) : document.removeEventListener("pointerdown", onDocDown, true));
watch(() => flags.value.length, (n) => { if (!n) open.value = false; });
onUnmounted(() => document.removeEventListener("pointerdown", onDocDown, true));

const card = computed(() => cv.cards.find((c) => c.id === props.id));
const plus = computed(() => !props.memo && cv.canEdit && cv.active === props.id && cv.selected.length <= 1);
function add() {
  const id = cv.addMemoFor(props.id, flow.findNode(props.id)?.dimensions.width ?? 420);
  setTimeout(() => (document.querySelector(`[data-id="${id}"] textarea`) as HTMLElement | null)?.focus(), 80);
}
</script>

<template>
  <!-- 라벨 다음에 상세 창을 두어 Tab 순서가 라벨 → 상세로 이어진다. 열면 상세의 닫기로 포커스, 닫으면 라벨로 돌아온다(#553) -->
  <div v-if="flags.length" ref="root" class="flags nodrag" @keydown.esc.stop="closePop(true)">
    <button ref="flagBtn" type="button" class="flag" :data-lv="level" :aria-expanded="open" :aria-controls="open ? `flagp-${id}` : undefined"
      @click.stop="togglePop">{{ LV[level] }}<small v-if="flags.length > 1">{{ flags.length }}</small></button>
    <div v-if="open" :id="`flagp-${id}`" class="flag-pop nowheel" :data-lv="level" role="dialog" :aria-label="`${LV[level]} 지적`" @click.stop>
      <div class="fp-head"><b>{{ LV[level] }}</b><small v-if="flags.length > 1">{{ flags.length }}건</small>
        <button ref="closeBtn" type="button" class="fp-x" aria-label="닫기" @click="closePop(true)">✕</button></div>
      <ul>
        <li v-for="(f, i) in flags" :key="i" :data-lv="f.level">
          <span class="fp-lv">{{ LV[f.level] }}</span>
          <p v-if="f.detail">{{ f.detail }}</p>
          <p v-if="f.claim"><em>주장</em>{{ f.claim }}</p>
          <p v-if="f.need"><em>보강할 근거</em>{{ f.need }}</p>
          <p v-if="!f.detail && !f.claim && !f.need" class="fp-empty">이 카드의 근거가 주장을 뒷받침하기에 부족합니다. 분석 화면에서 근거를 확인하세요.</p>
        </li>
      </ul>
      <button type="button" class="fp-go" @click="open = false; emit('flag', id)">분석 화면에서 보기</button>
    </div>
  </div>
  <AiMark v-if="card" :card="card" />
  <button v-if="plus" class="addmemo nodrag" data-tip="메모 카드 달기" aria-label="메모 카드 달기" @click.stop="add"><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M4 3.5h12v9l-4 4H4z" /><path d="M12 16.5v-4h4" /></svg></button>
</template>
