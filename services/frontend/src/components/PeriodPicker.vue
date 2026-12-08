<script setup lang="ts">
// 공시 분기(시점) 선택 토글 팝오버: 검색 결과 줄과 공시 원본 창 툴바에서 공통 사용한다.
// 키보드 접근성: 열면 선택된 옵션으로 포커스를 옮기고 방향키·Home·End 탐색, Enter/Space 선택, Esc/Tab 닫기 시 트리거로 복귀한다.
import { ref, computed, nextTick, onBeforeUpdate, onUnmounted, useId, watch } from "vue";

import { displayQuarter } from "../local/period";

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
  disabled?: boolean;
  /** 트리거 버튼 class. 주면 기본 모양(.per-btn·화살표) 대신 이 class로 그린다(헤더 기준 시점 칩) */
  triggerClass?: string;
}>(), {
  align: "right",
  ariaLabel: "분기 선택",
});

const emit = defineEmits<{ "update:modelValue": [value: string] }>();

const listId = `per-pop-${useId()}`;
const open = ref(false);
const activeIdx = ref(0);
const btn = ref<HTMLButtonElement | null>(null);
const menu = ref<HTMLElement | null>(null);
const optEls = ref<HTMLButtonElement[]>([]);
const pos = ref<Record<string, string>>({});

const multi = computed(() => props.options.length > 1);
const selectedIdx = computed(() => {
  const i = props.options.findIndex((o) => o.value === props.modelValue);
  return i >= 0 ? i : 0;
});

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

function focusOption(idx: number) {
  const n = props.options.length;
  if (!n) return;
  const next = ((idx % n) + n) % n;
  activeIdx.value = next;
  nextTick(() => {
    const el = optEls.value[next];
    el?.focus();
    el?.scrollIntoView?.({ block: "nearest" });
  });
}

function onDocDown(e: PointerEvent) {
  const target = e.target as Node | null;
  if (btn.value?.contains(target) || menu.value?.contains(target)) return;
  close(false);
}

function onDocKey(e: KeyboardEvent) {
  if (e.key === "Escape") {
    e.preventDefault();
    e.stopPropagation();
    close(true);
  }
}

function onScroll(e: Event) {
  const target = e.target as Node | null;
  if (menu.value && target && menu.value.contains(target)) return;
  close(false);
}

const onResize = () => close(false);

function detach() {
  window.removeEventListener("pointerdown", onDocDown, true);
  window.removeEventListener("keydown", onDocKey, true);
  window.removeEventListener("scroll", onScroll, true);
  window.removeEventListener("resize", onResize);
}

onBeforeUpdate(() => { optEls.value = []; });

function close(restoreFocus = false) {
  if (!open.value) return;
  open.value = false;
  detach();
  if (restoreFocus) nextTick(() => btn.value?.focus());
}

function openMenu(initialIdx = selectedIdx.value) {
  if (!multi.value) return;
  updatePos();
  open.value = true;
  window.addEventListener("pointerdown", onDocDown, true);
  window.addEventListener("keydown", onDocKey, true);
  window.addEventListener("scroll", onScroll, true);
  window.addEventListener("resize", onResize);
  nextTick(() => {
    updatePos();
    focusOption(initialIdx);
  });
}

function toggle() {
  if (!multi.value) return;
  if (open.value) close(true);
  else openMenu();
}

function onTriggerKey(e: KeyboardEvent) {
  if (!multi.value) return;
  if (e.key === "ArrowDown") {
    e.preventDefault();
    openMenu(selectedIdx.value);
  } else if (e.key === "ArrowUp") {
    e.preventDefault();
    openMenu(selectedIdx.value);
  } else if (e.key === "Home") {
    e.preventDefault();
    openMenu(0);
  } else if (e.key === "End") {
    e.preventDefault();
    openMenu(props.options.length - 1);
  }
}

function onMenuKey(e: KeyboardEvent) {
  if (e.key === "ArrowDown") {
    e.preventDefault();
    focusOption(activeIdx.value + 1);
  } else if (e.key === "ArrowUp") {
    e.preventDefault();
    focusOption(activeIdx.value - 1);
  } else if (e.key === "Home") {
    e.preventDefault();
    focusOption(0);
  } else if (e.key === "End") {
    e.preventDefault();
    focusOption(props.options.length - 1);
  } else if (e.key === "Tab") {
    e.preventDefault();
    close(true);
  } else if (e.key === "Escape") {
    e.preventDefault();
    e.stopPropagation();
    close(true);
  }
}

function choose(value: string) {
  if (props.disabled) return close();
  emit("update:modelValue", value);
  close(true);
}
// 열린 채로 비활성화되면 목록도 닫아 값을 못 바꾸게 한다(#553)
watch(() => props.disabled, (d) => { if (d) close(); });

onUnmounted(detach);
</script>

<template>
  <span class="per-wrap" @click.stop @mousedown.stop @pointerdown.stop>
    <button
      v-if="multi"
      ref="btn"
      type="button"
      :class="[triggerClass ?? 'per-btn', { open }]"
      :disabled="disabled"
      :aria-expanded="open"
      :aria-controls="open ? listId : undefined"
      aria-haspopup="listbox"
      :aria-label="ariaLabel"
      @click="toggle"
      @keydown="onTriggerKey"
    >
      <span>{{ displayQuarter(label) }}</span>
      <svg v-if="!triggerClass" viewBox="0 0 16 16" aria-hidden="true"><path d="M4.2 6.2 8 10l3.8-3.8" /></svg>
    </button>
    <span v-else class="per-btn static" :aria-label="ariaLabel">{{ displayQuarter(label) }}</span>
    <Teleport to="body">
      <div
        v-if="open"
        :id="listId"
        ref="menu"
        class="per-pop"
        role="listbox"
        :aria-label="ariaLabel"
        :style="pos"
        @click.stop
        @mousedown.stop
        @pointerdown.stop
        @keydown="onMenuKey"
      >
        <button
          v-for="(opt, idx) in options"
          :key="opt.value"
          :ref="(el) => { if (el) optEls[idx] = el as HTMLButtonElement; }"
          type="button"
          role="option"
          :tabindex="idx === activeIdx ? 0 : -1"
          :aria-selected="opt.value === modelValue"
          @click="choose(opt.value)"
          @focus="activeIdx = idx"
        >
          <span>{{ displayQuarter(opt.label) }}</span>
          <svg v-if="opt.value === modelValue" viewBox="0 0 16 16" aria-hidden="true"><path d="M3.5 8.2 6.5 11.2 12.5 4.8" /></svg>
        </button>
      </div>
    </Teleport>
  </span>
</template>
