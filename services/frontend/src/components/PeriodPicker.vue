<script setup lang="ts">
// 공시 분기(시점) 선택 토글 팝오버: 검색 결과 줄과 공시 원본 창 툴바에서 공통 사용한다.
import { ref, computed, nextTick, onUnmounted } from "vue";

export interface PeriodOption {
  value: string;
  label: string;
}

const props = withDefaults(defineProps<{
  modelValue: string;
  label: string;
  options: PeriodOption[];
  align?: "left" | "right";
  ariaLabel?: string;
}>(), {
  align: "right",
  ariaLabel: "분기 선택",
});

const emit = defineEmits<{ "update:modelValue": [value: string] }>();

const open = ref(false);
const btn = ref<HTMLButtonElement | null>(null);
const menu = ref<HTMLElement | null>(null);
const pos = ref<Record<string, string>>({});

const multi = computed(() => props.options.length > 1);

function updatePos() {
  const el = btn.value;
  if (!el) return;
  const r = el.getBoundingClientRect();
  const estH = Math.min(props.options.length * 34 + 12, 240);
  const flip = r.bottom + 6 + estH > window.innerHeight && r.top - 6 - estH > 0;
  const style: Record<string, string> = {
    minWidth: `${Math.max(116, Math.round(r.width))}px`,
  };
  if (flip) style.bottom = `${Math.round(window.innerHeight - r.top + 6)}px`;
  else style.top = `${Math.round(r.bottom + 6)}px`;
  if (props.align === "right") style.right = `${Math.round(window.innerWidth - r.right)}px`;
  else style.left = `${Math.round(r.left)}px`;
  pos.value = style;
}

function onDocDown(e: PointerEvent) {
  const target = e.target as Node | null;
  if (btn.value?.contains(target) || menu.value?.contains(target)) return;
  close();
}

function onKey(e: KeyboardEvent) {
  if (e.key === "Escape") {
    e.stopPropagation();
    close();
  }
}

function onScroll(e: Event) {
  const target = e.target as Node | null;
  if (menu.value && target && menu.value.contains(target)) return;
  close();
}

function attach() {
  window.addEventListener("pointerdown", onDocDown, true);
  window.addEventListener("keydown", onKey, true);
  window.addEventListener("scroll", onScroll, true);
  window.addEventListener("resize", close);
}

function detach() {
  window.removeEventListener("pointerdown", onDocDown, true);
  window.removeEventListener("keydown", onKey, true);
  window.removeEventListener("scroll", onScroll, true);
  window.removeEventListener("resize", close);
}

function close() {
  if (!open.value) return;
  open.value = false;
  detach();
}

function toggle() {
  if (!multi.value) return;
  if (open.value) {
    close();
    return;
  }
  updatePos();
  open.value = true;
  attach();
  nextTick(updatePos);
}

function choose(value: string) {
  emit("update:modelValue", value);
  close();
}

onUnmounted(detach);
</script>

<template>
  <span class="per-wrap" @click.stop @mousedown.stop @pointerdown.stop>
    <button
      v-if="multi"
      ref="btn"
      type="button"
      class="per-btn"
      :class="{ open }"
      :aria-expanded="open"
      aria-haspopup="listbox"
      :aria-label="ariaLabel"
      @click="toggle"
    >
      <span>{{ label }}</span>
      <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4.2 6.2 8 10l3.8-3.8" /></svg>
    </button>
    <span v-else class="per-btn static" :aria-label="ariaLabel">{{ label }}</span>
    <Teleport to="body">
      <div
        v-if="open"
        ref="menu"
        class="per-pop"
        role="listbox"
        :aria-label="ariaLabel"
        :style="pos"
        @click.stop
        @mousedown.stop
        @pointerdown.stop
      >
        <button
          v-for="opt in options"
          :key="opt.value"
          type="button"
          role="option"
          :aria-selected="opt.value === modelValue"
          @click="choose(opt.value)"
        >
          <span>{{ opt.label }}</span>
          <svg v-if="opt.value === modelValue" viewBox="0 0 16 16" aria-hidden="true"><path d="M3.5 8.2 6.5 11.2 12.5 4.8" /></svg>
        </button>
      </div>
    </Teleport>
  </span>
</template>
