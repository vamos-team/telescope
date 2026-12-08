<script setup lang="ts">
// 날짜 선택 팝오버. PeriodPicker와 같은 버튼·팝오버 모양(.per-btn · .per-pop)을 쓴다(#553).
// 값은 input[type=date]와 같은 "YYYY-MM-DD", 비우면 "".
import { computed, nextTick, onUnmounted, ref, watch } from "vue";

const props = defineProps<{ modelValue: string; label: string; disabled?: boolean }>();
const emit = defineEmits<{ "update:modelValue": [value: string] }>();

const open = ref(false);
const btn = ref<HTMLButtonElement | null>(null);
const menu = ref<HTMLElement | null>(null);
const pos = ref<Record<string, string>>({});
const year = ref(0), month = ref(0); // month: 0~11

const pad = (n: number) => String(n).padStart(2, "0");
const iso = (day: number) => `${year.value}-${pad(month.value + 1)}-${pad(day)}`;
const blanks = computed(() => new Date(year.value, month.value, 1).getDay());
const days = computed(() => new Date(year.value, month.value + 1, 0).getDate());

function move(months: number) {
  const d = new Date(year.value, month.value + months, 1);
  year.value = d.getFullYear();
  month.value = d.getMonth();
}

function onDocDown(e: PointerEvent) {
  const t = e.target as Node;
  if (!btn.value?.contains(t) && !menu.value?.contains(t)) close(false);
}
function onKey(e: KeyboardEvent) {
  if (e.key !== "Escape") return;
  e.preventDefault();
  e.stopPropagation();
  close(true);
}
function onFocusOut(e: FocusEvent) {
  const t = e.relatedTarget as Node | null;
  if (t && !menu.value?.contains(t) && t !== btn.value) close(false);
}
const onMove = () => close(false);

function detach() {
  window.removeEventListener("pointerdown", onDocDown, true);
  window.removeEventListener("keydown", onKey, true);
  window.removeEventListener("scroll", onMove, true);
  window.removeEventListener("resize", onMove);
}
function close(restoreFocus: boolean) {
  open.value = false;
  detach();
  if (restoreFocus) nextTick(() => btn.value?.focus());
}
function toggle() {
  if (open.value) return close(true);
  const [y, m] = props.modelValue.split("-").map(Number);
  const now = new Date();
  year.value = y || now.getFullYear();
  month.value = m ? m - 1 : now.getMonth();
  const r = btn.value!.getBoundingClientRect();
  const H = 300; // 6주 달력 높이. 아래가 모자라면 위로 연다
  pos.value = {
    left: `${Math.round(r.left)}px`,
    ...(r.bottom + H > window.innerHeight && r.top > H
      ? { bottom: `${Math.round(window.innerHeight - r.top + 6)}px` }
      : { top: `${Math.round(r.bottom + 6)}px` }),
  };
  open.value = true;
  window.addEventListener("pointerdown", onDocDown, true);
  window.addEventListener("keydown", onKey, true);
  window.addEventListener("scroll", onMove, true);
  window.addEventListener("resize", onMove);
  nextTick(() => (menu.value?.querySelector<HTMLElement>('[aria-pressed="true"]') ?? menu.value?.querySelector<HTMLElement>(".cal-day"))?.focus());
}
function choose(value: string) {
  if (props.disabled) return close(false);
  emit("update:modelValue", value);
  close(true);
}
// 열린 채로 비활성화되면(권한 변경 · 업로드 중) 달력도 닫아 값을 못 바꾸게 한다(#553)
watch(() => props.disabled, (d) => { if (d && open.value) close(false); });

onUnmounted(detach);
</script>

<template>
  <span class="per-wrap">
    <button ref="btn" type="button" class="per-btn" :class="{ open }" :disabled="disabled" aria-haspopup="dialog" :aria-expanded="open"
      :aria-label="`${label}: ${modelValue || '선택 안 함'}`" @click="toggle">
      <span>{{ modelValue ? modelValue.replace(/-/g, ".") : "날짜 선택" }}</span>
      <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4.2 6.2 8 10l3.8-3.8" /></svg>
    </button>
    <Teleport to="body">
      <div v-if="open" ref="menu" class="per-pop cal-pop" role="dialog" :aria-label="label" :style="pos" @focusout="onFocusOut">
        <div class="cal-head">
          <button type="button" aria-label="이전 해" @click="move(-12)">«</button>
          <button type="button" aria-label="이전 달" @click="move(-1)">‹</button>
          <b aria-live="polite">{{ year }}년 {{ month + 1 }}월</b>
          <button type="button" aria-label="다음 달" @click="move(1)">›</button>
          <button type="button" aria-label="다음 해" @click="move(12)">»</button>
        </div>
        <div class="cal-grid">
          <small v-for="w in '일월화수목금토'" :key="w" aria-hidden="true">{{ w }}</small>
          <span v-for="n in blanks" :key="'b' + n" />
          <button v-for="d in days" :key="d" type="button" class="cal-day" :aria-label="iso(d)" :aria-pressed="iso(d) === modelValue" @click="choose(iso(d))">{{ d }}</button>
        </div>
        <button v-if="modelValue" type="button" class="cal-clear" @click="choose('')">지우기</button>
      </div>
    </Teleport>
  </span>
</template>

<style scoped>
.cal-pop{max-height:none;padding:var(--space-2)}
.cal-head{display:flex;align-items:center;gap:2px}
.cal-head b{flex:1;text-align:center;font-size:var(--text-sm);color:var(--text-strong)}
.cal-grid{display:grid;grid-template-columns:repeat(7,30px);gap:2px;text-align:center}
.cal-grid small{font-size:var(--text-2xs);line-height:24px;color:var(--text-caption)}
.cal-pop .cal-head button,.cal-pop .cal-day{width:30px;height:30px;padding:0;justify-content:center}
.cal-pop .cal-day[aria-pressed="true"]{background:var(--brand-primary-weak);color:var(--brand-primary-text);font-weight:var(--weight-bold)}
.cal-pop .cal-clear{justify-content:center}
</style>
