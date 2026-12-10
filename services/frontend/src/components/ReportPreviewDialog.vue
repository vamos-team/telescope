<script setup lang="ts">
// [생성하기] 미리보기(#832, docs/ai/agent-report.md 4.3). 묶음을 고르고 보고서를 만든다.
// 서버가 거절하면(400 C001 등) 창을 닫지 않고 문구를 보인다. 묶음은 부모가 다시 계산해 넘긴다.
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { MAX_BUNDLES, canCheck, type BundlePreview } from "./reportBundle";
import { LLM_NOTICE, countsLine, initialChecked, leftOutLine, previewTitle, toSubmit } from "./reportPreview";

const props = defineProps<{ bundles: BundlePreview[]; leftOut: number; busy?: boolean; error?: string }>();
const emit = defineEmits<{ submit: [bundles: BundlePreview[]]; cancel: [] }>();

const checked = ref<string[]>(initialChecked(props.bundles));
// 묶음을 다시 계산하면(캔버스가 바뀜) 사라진 묶음은 고른 목록에서 뺀다
watch(() => props.bundles, (bs) => {
  const keys = new Set(bs.map((b) => b.key));
  checked.value = checked.value.filter((k) => keys.has(k));
  if (!checked.value.length) checked.value = initialChecked(bs);
});
const full = computed(() => checked.value.length >= MAX_BUNDLES);
const note = computed(() => leftOutLine(props.leftOut));
const form = ref<HTMLFormElement | null>(null);

function toggle(b: BundlePreview) {
  if (checked.value.includes(b.key)) checked.value = checked.value.filter((k) => k !== b.key);
  else if (canCheck(checked.value, b.key) && b.hasEvidence) checked.value = [...checked.value, b.key];
}
function submit() {
  const picked = toSubmit(props.bundles, checked.value);
  if (picked.length && !props.busy) emit("submit", picked);
}
function onKey(e: KeyboardEvent) {
  if (e.key === "Escape") { e.stopPropagation(); emit("cancel"); }
}
const appRoot = () => document.getElementById("app");
let wasInert = false;
let opener: HTMLElement | null = null;
onMounted(() => {
  opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  const root = appRoot(); wasInert = !!root?.inert; if (root) root.inert = true;
  window.addEventListener("keydown", onKey, true);
  form.value?.querySelector<HTMLElement>("input:not([disabled]), button")?.focus();
});
onUnmounted(() => {
  window.removeEventListener("keydown", onKey, true);
  const root = appRoot(); if (root && !wasInert) root.inert = false;
  if (opener?.isConnected) opener.focus();
});
</script>

<template>
  <Teleport to="body">
    <div class="rprev-bg" @click.self="emit('cancel')">
      <form ref="form" class="rprev" role="dialog" aria-modal="true" aria-labelledby="rprev-h" @submit.prevent="submit">
        <h2 id="rprev-h">{{ previewTitle(checked.length) }}</h2>
        <p>메모와 이어진 카드를 한 묶음으로 보고, 묶음마다 보고서 한 편을 씁니다.</p>
        <ul class="rbundles">
          <li v-for="b in bundles" :key="b.key" :class="{ off: !b.hasEvidence }">
            <label>
              <input type="checkbox" :checked="checked.includes(b.key)" :disabled="!b.hasEvidence || (full && !checked.includes(b.key))" @change="toggle(b)" />
              <span class="nm">{{ b.name }}</span>
              <small>{{ b.hasEvidence ? countsLine(b) : "근거 카드가 없습니다" }}</small>
            </label>
          </li>
        </ul>
        <p v-if="full && bundles.filter((x) => x.hasEvidence).length > MAX_BUNDLES" class="cap">한 번에 5개까지 만들 수 있어요</p>
        <p v-if="note" class="cap">{{ note }}</p>
        <p v-if="error" class="rprev-err" role="alert">{{ error }}</p>
        <p class="ai-notice" role="note">{{ LLM_NOTICE }}</p>
        <footer>
          <button type="button" @click="emit('cancel')">취소</button>
          <button type="submit" class="go" :disabled="!checked.length || busy">{{ busy ? "요청하는 중…" : "생성" }}</button>
        </footer>
      </form>
    </div>
  </Teleport>
</template>

<style scoped>
/* 검토 기준 입력창(AnalyzeCriteria)과 같은 대화상자 모양. 가운데에 뜨고 묶음 목록만큼 넓다 */
.rprev-bg {
  position: fixed;
  inset: 0;
  z-index: var(--z-modal);
  display: grid;
  place-items: center;
  background: var(--surface-scrim);
}
.rprev {
  width: min(480px, calc(100vw - var(--space-8)));
  max-height: calc(100vh - var(--space-8));
  overflow-y: auto;
  display: grid;
  gap: var(--space-2);
  padding: var(--space-4);
  background: var(--modal-bg);
  border: 1px solid var(--border-default);
  border-radius: var(--radius-xl);
  box-shadow: var(--modal-shadow);
}
.rprev h2 {
  margin: 0;
  font-size: var(--text-md);
  font-weight: var(--weight-bold);
  color: var(--text-strong);
}
.rprev p {
  margin: 0;
  font-size: var(--text-xs);
  color: var(--text-secondary);
}
.rbundles {
  display: grid;
  gap: var(--space-1-5);
  margin: var(--space-1) 0;
  padding: 0;
  list-style: none;
}
.rbundles label {
  display: grid;
  grid-template-columns: auto 1fr;
  column-gap: var(--space-2);
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--border-default);
  border-radius: var(--radius-lg);
  cursor: pointer;
}
.rbundles input {
  grid-row: span 2;
  margin-top: 3px;
}
.rbundles .nm {
  font-size: var(--text-sm);
  font-weight: var(--weight-bold);
  color: var(--text-strong);
}
.rbundles small {
  font-size: var(--text-xs);
  color: var(--text-caption);
}
.rbundles li.off label {
  cursor: default;
  opacity: 0.6;
}
.rprev .cap {
  color: var(--text-caption);
}
.rprev .rprev-err {
  color: var(--status-danger);
  font-weight: var(--weight-bold);
}
.rprev .ai-notice {
  margin-top: 2px;
  line-height: var(--leading-normal);
  color: var(--text-caption);
}
.rprev footer {
  display: flex;
  justify-content: flex-end;
  gap: var(--space-1-5);
  margin-top: var(--space-1);
}
.rprev footer button {
  height: var(--btn-h-md);
  padding: 0 14px;
  border-radius: var(--btn-radius-md);
  font-size: var(--text-sm);
  font-weight: var(--weight-bold);
  color: var(--text-secondary);
  background: var(--btn-bg-subtle);
}
.rprev footer button:hover {
  background: var(--state-hover);
}
.rprev footer .go {
  background: var(--btn-bg-primary);
  color: var(--btn-fg-primary);
}
.rprev footer .go:hover {
  background: var(--btn-bg-primary-hover);
}
.rprev footer .go:disabled {
  opacity: 0.5;
  cursor: default;
}
</style>
