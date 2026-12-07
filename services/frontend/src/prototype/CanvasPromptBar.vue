<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";
import NoticeBanner from "../components/NoticeBanner.vue";

const props = defineProps<{ busy: boolean; feedback: string }>();
const emit = defineEmits<{ submit: [prompt: string]; close: [restoreFocus: boolean]; clearFeedback: [] }>();
const root = ref<HTMLElement>();
const input = ref<HTMLTextAreaElement>();
const prompt = ref("");
const example = "SKT 영업이익 감소와 관련된 재무표를 찾아줘";

function submit() {
  const text = prompt.value.trim();
  if (!props.busy && text) emit("submit", text);
}

function onKeydown(event: KeyboardEvent) {
  if (event.isComposing) return;
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    submit();
  } else if (event.key === "Tab" && !event.shiftKey && !prompt.value.trim()) {
    event.preventDefault();
    prompt.value = example;
    emit("clearFeedback");
  }
}

function onOutside(event: PointerEvent) {
  if (event.target instanceof Node && !root.value?.contains(event.target)) emit("close", false);
}

onMounted(() => {
  input.value?.focus();
  document.addEventListener("pointerdown", onOutside, true);
});
onUnmounted(() => document.removeEventListener("pointerdown", onOutside, true));
</script>

<template>
  <section ref="root" class="cpbar-wrap" aria-label="AI 카드 배치 입력창" @keydown.esc.stop.prevent="emit('close', true)">
    <NoticeBanner v-if="feedback" tone="warn" variant="inline">{{ feedback }}</NoticeBanner>
    <form class="cpbar" :aria-busy="busy" @submit.prevent="submit">
      <div class="cpbar-field">
        <textarea ref="input" v-model="prompt" rows="1" maxlength="500"
          aria-label="AI 카드 배치 문장 입력" aria-keyshortcuts="Tab" @input="emit('clearFeedback')" @keydown="onKeydown" />
        <span v-if="!prompt" class="cpbar-example" aria-hidden="true">{{ example }} <kbd>Tab</kbd></span>
      </div>
      <button v-if="busy" type="button" class="btn grey sm" @click="emit('close', true)">취소</button>
      <button v-else type="submit" class="cpbar-send" :disabled="!prompt.trim()" aria-label="카드 배치 실행">
        <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 15V5M5.5 9.5L10 5l4.5 4.5" /></svg>
      </button>
    </form>
    <p v-if="busy" class="cpbar-note" role="status">관련 예시 자료를 불러오는 중…</p>
  </section>
</template>

<style scoped>
.cpbar-wrap {
  display: grid;
  gap: var(--p-space-1-5);
  width: min(620px, calc(100vw - 48px));
  max-width: 100%;
}

.cpbar {
  display: flex;
  align-items: center;
  gap: var(--p-space-2);
  padding: var(--p-space-2) var(--p-space-2-5) var(--p-space-2) 14px;
  border: 1px solid var(--input-border);
  border-radius: 16px;
  background: var(--input-bg);
  box-shadow: var(--shadow-sm);
}

.cpbar-field {
  position: relative;
  flex: 1;
  min-width: 0;
}

.cpbar textarea {
  display: block;
  width: 100%;
  min-width: 0;
  min-height: 36px;
  max-height: 112px;
  field-sizing: content;
  padding: 7px 2px;
  border: 0;
  outline: none;
  resize: none;
  background: transparent;
  color: var(--text-primary);
  line-height: 22px;
}

.cpbar-example {
  position: absolute;
  inset: 7px 2px auto;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
  line-height: 22px;
  color: var(--text-caption);
  pointer-events: none;
}

.cpbar-example kbd {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 20px;
  padding: 0 5px;
  border-radius: 4px;
  background: var(--state-hover);
  font: inherit;
  font-size: var(--text-xs);
  line-height: 1.2;
  vertical-align: middle;
}

.cpbar-send {
  display: grid;
  flex: none;
  place-items: center;
  width: 34px;
  height: 34px;
  border-radius: var(--radius-lg);
  background: var(--brand-primary);
  color: var(--brand-on-primary);
}

.cpbar button:focus-visible {
  outline-color: var(--input-border-focus);
}

.cpbar-send:disabled {
  background: var(--state-hover);
  color: var(--text-placeholder);
}

.cpbar-send svg {
  width: 17px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.cpbar-note {
  margin: 0;
  color: var(--text-caption);
  text-align: center;
  font-size: var(--text-xs);
}
</style>
