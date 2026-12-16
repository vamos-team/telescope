<script setup lang="ts">
// 분석 시작 전 검토 기준 입력(#220). 이번 실행에만 쓰고 비워도 된다. 서버는 userInput으로 받고 최대 2,000자(docs/backend/analysis.md A15)
// at가 있으면 그 위치(헤더 분석하기 버튼 아래)에 붙고, 없으면 화면 가운데 창으로 뜬다
import { onMounted, onUnmounted, ref } from "vue";
import { isImeKey } from "./ime";
import { EXTERNAL_AI_ANALYZE_NOTICE } from "../sync/config";

const CRITERIA_MAX = 2000;
const props = defineProps<{ initial?: string; at?: { top: number; right: number } | null }>();
const emit = defineEmits<{ submit: [text: string]; cancel: [] }>();
const text = ref(props.initial ?? "");
const box = ref<HTMLTextAreaElement | null>(null);
const form = ref<HTMLFormElement | null>(null);

function submit() { emit("submit", text.value.trim().slice(0, CRITERIA_MAX)); }
// 창이 열려 있는 동안 Tab · Shift+Tab은 창 안에서만 돈다(aria-modal). 배경은 inert로 막아 마우스 · 보조기기도 닿지 않게 한다
function trapTab(e: KeyboardEvent) {
  const items = [...(form.value?.querySelectorAll<HTMLElement>("textarea, button:not([disabled])") ?? [])];
  if (!items.length) return;
  const first = items[0], last = items[items.length - 1], at = document.activeElement;
  if (e.shiftKey && (at === first || !form.value?.contains(at))) { e.preventDefault(); last.focus(); }
  else if (!e.shiftKey && (at === last || !form.value?.contains(at))) { e.preventDefault(); first.focus(); }
}
function onKey(e: KeyboardEvent) {
  if (e.key === "Escape" && !isImeKey(e)) { e.stopPropagation(); emit("cancel"); }
  else if (e.key === "Tab") trapTab(e);
  else if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); submit(); }
}
const appRoot = () => document.getElementById("app");
let wasInert = false;
let opener: HTMLElement | null = null;  // 닫으면 연 버튼으로 포커스를 돌려준다
onMounted(() => {
  opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  const root = appRoot(); wasInert = !!root?.inert; if (root) root.inert = true;
  window.addEventListener("keydown", onKey, true); box.value?.focus();
});
onUnmounted(() => {
  window.removeEventListener("keydown", onKey, true);
  const root = appRoot(); if (root && !wasInert) root.inert = false;
  if (opener?.isConnected) opener.focus();
});
</script>

<template>
  <Teleport to="body">
    <div class="crit-bg" :class="{ dim: !at }" @click.self="emit('cancel')">
      <form ref="form" class="crit" :class="{ pinned: !!at }" role="dialog" aria-modal="true" aria-labelledby="crit-h"
        :style="at ? { top: at.top + 'px', right: at.right + 'px' } : undefined" @submit.prevent="submit">
        <h2 id="crit-h">검토 기준 <small>선택</small></h2>
        <p>이번 분석에서 AI가 특히 확인할 점을 적어 주세요.</p>
        <textarea ref="box" v-model="text" :maxlength="CRITERIA_MAX" rows="4" aria-describedby="crit-n"
          placeholder="예: 5G 가입자 증가가 매출 성장으로 이어지는지 중점적으로 봐 주세요" />
        <div class="cnote" id="crit-n"><span>비워도 됩니다. 이번 실행에만 쓰입니다.</span><span>{{ text.length }}/{{ CRITERIA_MAX }}</span></div>
        <p class="ai-notice" role="note">{{ EXTERNAL_AI_ANALYZE_NOTICE }}</p>
        <footer>
          <button type="button" @click="emit('cancel')">취소</button>
          <button type="submit" class="go">분석 시작</button>
        </footer>
      </form>
    </div>
  </Teleport>
</template>

<style scoped>
.crit-bg {
  position: fixed;
  inset: 0;
  z-index: var(--z-modal);
  display: grid;
  place-items: center;
}
.crit-bg.dim {
  background: var(--surface-scrim);
}
.crit {
  width: min(380px, calc(100vw - var(--space-8)));
  display: grid;
  gap: var(--space-2);
  padding: var(--space-4);
  background: var(--modal-bg);
  border: 1px solid var(--border-default);
  border-radius: var(--radius-xl);
  box-shadow: var(--modal-shadow);
}
.crit.pinned {
  position: fixed;
}
.crit h2 {
  margin: 0;
  font-size: var(--text-md);
  font-weight: var(--weight-bold);
  color: var(--text-strong);
  display: flex;
  align-items: center;
  gap: var(--space-1-5);
}
.crit h2 small {
  font-size: var(--text-2xs);
  font-weight: var(--weight-bold);
  color: var(--brand-primary-text);
  background: var(--brand-primary-weak);
  padding: 1px 7px;
  border-radius: var(--radius-full);
}
.crit p {
  margin: 0;
  font-size: var(--text-xs);
  color: var(--text-secondary);
}
.crit textarea {
  width: 100%;
  box-sizing: border-box;
  resize: vertical;
  min-height: 88px;
  padding: var(--space-2-5) var(--space-3);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-lg);
  font: inherit;
  font-size: var(--text-sm);
  line-height: var(--leading-normal);
  color: var(--text-primary);
  background: var(--surface-page);
}
.crit textarea:focus {
  outline: none;
  border-color: var(--brand-primary);
  box-shadow: 0 0 0 3px var(--brand-primary-weak);
}
.crit textarea::placeholder {
  color: var(--text-placeholder);
}
.cnote {
  display: flex;
  justify-content: space-between;
  gap: var(--space-2);
  font-size: var(--text-xs);
  color: var(--text-caption);
  font-variant-numeric: tabular-nums;
}
.crit .ai-notice {
  margin: 2px 0 0;
  font-size: var(--text-xs);
  line-height: var(--leading-normal);
  color: var(--text-caption);
}
.crit footer {
  display: flex;
  justify-content: flex-end;
  gap: var(--space-1-5);
  margin-top: var(--space-1);
}
.crit footer button {
  height: var(--btn-h-md);
  padding: 0 14px;
  border-radius: var(--btn-radius-md);
  font-size: var(--text-sm);
  font-weight: var(--weight-bold);
  color: var(--text-secondary);
  background: var(--btn-bg-subtle);
}
.crit footer button:hover {
  background: var(--state-hover);
}
.crit footer .go {
  background: var(--btn-bg-primary);
  color: var(--btn-fg-primary);
}
.crit footer .go:hover {
  background: var(--btn-bg-primary-hover);
}
</style>
