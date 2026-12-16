<script setup lang="ts">
// 화면 아래에 열린 채 고정되는 stella(AI) 입력창(#528). 하단 중앙바 자리를 대신한다.
// 입력창 안에는 빈 칸일 때 흐린 예시 힌트(`예) …` + `Tab`)만 둔다. 값은 비어 있고 Tab을 누르면 예시가 채워진다(#739).
// 질문 · 진행 · 결과 · 오류는 입력창 위 stella 말풍선(App)이 말한다.
// 캔버스 바탕을 눌러도 접히지 않고, Esc나 입력창 밖 오른쪽 × 버튼(App)으로만 닫힌다. 외부 AI 전송 안내도 말풍선이 처음 한 번만 말한다.
// stella는 카드 배치(구성) Agent만 실행한다. 요약 Agent · 애널리스트 Agent 버튼은 하단 중앙바에 있다(#658).
import { computed, nextTick, onMounted, ref, watch } from "vue";
import { caretToEnd } from "./stellaPrompt";
import { changedFromOutside, isImeKey } from "./ime";

const PLAN_MAX = 500;

export interface PromptFeedback {
  kind: "error" | "empty";
  text: string;
}

const props = defineProps<{
  prompt: string;
  busy: boolean;
  /** 말풍선의 말(stella가 지금 하는 말). 입력창이 그 말로 설명되게 잇는다 */
  describedBy?: string;
  /** 빈 입력창에 흐리게 보일 예시 문장(`예)` 없이). Tab을 누르면 이 문장이 채워진다(#739) */
  hint?: string;
}>();

const emit = defineEmits<{
  "update:prompt": [value: string];
  submit: [];
  cancelJob: [];
  close: [restoreFocus: boolean];
  clearFeedback: [];
}>();

const box = ref<HTMLTextAreaElement | null>(null);
const cancelBtn = ref<HTMLButtonElement | null>(null);

const trimmedLen = computed(() => props.prompt.trim().length);
const overLimit = computed(() => trimmedLen.value > PLAN_MAX);
const canSubmit = computed(() => !props.busy && trimmedLen.value >= 1 && !overLimit.value);

function resizeBox() {
  const el = box.value;
  if (!el) return;
  el.style.height = "36px";
  if (props.prompt) el.style.height = `${Math.min(112, Math.max(36, el.scrollHeight))}px`;
}

// 한글 조합 보호(#981): 조합 중에는 커서 · 높이를 건드리지 않는다. 사용자가 마지막으로 친 값을 기억해, 감시가 그 값에는 반응하지 않게 한다
let composing = false;
let typed: string | null = null;

function onInput(e: Event) {
  typed = (e.target as HTMLTextAreaElement).value;
  emit("update:prompt", typed);
  emit("clearFeedback");
  if (!composing) nextTick(resizeBox);
}

function onCompositionStart() { composing = true; }

function onCompositionEnd(e: CompositionEvent) {
  composing = false;
  typed = (e.target as HTMLTextAreaElement).value;
  nextTick(resizeBox);
}

/** 조합 중에 포커스가 빠져 compositionend가 오지 않아도 조합 상태가 남지 않게 되돌린다(#981) */
function onBlur() {
  if (!composing) return;
  composing = false;
  nextTick(resizeBox);
}

/** 완전히 빈 입력창에서만 예시 힌트를 보인다. 공백이라도 있으면 커서가 힌트 글자 위에 겹치므로 숨긴다 */
const showHint = computed(() => !!props.hint && !props.prompt);

/** 예시 문장을 입력창에 채우고 커서를 끝에 둔다 */
function fillHint() {
  if (!props.hint) return;
  emit("update:prompt", props.hint);
  emit("clearFeedback");
  nextTick(() => { resizeBox(); if (box.value) caretToEnd(box.value); });
}

function onKeydown(e: KeyboardEvent) {
  // 빈 입력창의 Tab은 예시를 채운다. 글이 있으면 Tab은 원래대로 다음 버튼으로 간다
  if (e.key === "Tab" && !e.shiftKey && !isImeKey(e) && showHint.value) {
    e.preventDefault();
    fillHint();
    return;
  }
  if (e.key === "Escape" && !isImeKey(e)) {
    e.preventDefault();
    e.stopPropagation();
    emit("close", true);
    return;
  }
  if (e.key === "Enter" && !e.shiftKey && !isImeKey(e)) {
    e.preventDefault();
    if (canSubmit.value) emit("submit");
  }
}

/** 입력창 밖(취소 버튼 등)의 Esc로 닫는다. 한글 조합을 끝내는 Esc(#981)로는 닫지 않는다 */
function onWrapEsc(e: KeyboardEvent) {
  if (isImeKey(e)) return;
  e.preventDefault();
  e.stopPropagation();
  emit("close", true);
}

/** 입력창으로 포커스를 옮기고 커서를 문장 끝에 둔다. 추천 문장을 미리 선택(블록 반전)하지 않는다: 바로 Enter로 실행하거나 이어서 고칠 수 있게 */
function focusBox() {
  nextTick(() => {
    resizeBox();
    const el = box.value;
    if (!el) return;
    el.focus();
    caretToEnd(el);
  });
}
defineExpose({ focusBox });

// 추천으로 문장이 통째로 바뀌어도 선택 없이 커서를 끝에 둔다. 사용자가 치는 중(한글 조합 포함)에는 건드리지 않는다(#981)
watch(() => props.prompt, (v) => nextTick(() => {
  if (!changedFromOutside(v, typed, composing)) return;
  resizeBox();
  const el = box.value;
  if (el && document.activeElement === el && el.value === v && el.selectionStart !== el.selectionEnd) caretToEnd(el);
}));
// 실행 시작(busy=true) 시 취소 버튼으로, 취소·실패 복귀(busy=false) 시 다시 생긴 textarea로 키보드 포커스를 잇는다
watch(() => props.busy, (isBusy) => {
  nextTick(() => { if (isBusy) cancelBtn.value?.focus(); else focusBox(); });
});

onMounted(focusBox);
</script>

<template>
  <div class="cpbar-wrap" role="region" aria-label="AI 카드 구성 입력창" @keydown.esc="onWrapEsc">
    <form class="cpbar" @submit.prevent="canSubmit && emit('submit')">
      <!-- 진행 문구 · 경과 시간은 stella 말풍선이 말한다. 여기는 취소만 -->
      <div v-if="busy" class="cpbar-busy">
        <span class="cpbar-spin" aria-hidden="true" />
        <span class="cpbar-btxt" />
        <button ref="cancelBtn" type="button" class="cpbar-act" @click="emit('cancelJob')">취소</button>
      </div>

      <div v-else class="cpbar-row">
        <div class="cpbar-field">
          <textarea
            ref="box"
            class="cpbar-in"
            :value="prompt"
            rows="1"
            aria-label="AI 카드 구성 문장 입력"
            :aria-invalid="overLimit || undefined"
            :aria-describedby="describedBy"
            :placeholder="hint ? `예) ${hint} (Tab을 누르면 채워져요)` : undefined"
            @input="onInput"
            @compositionstart="onCompositionStart"
            @compositionend="onCompositionEnd"
            @blur="onBlur"
            @keydown="onKeydown"
          />
          <!-- 흐린 예시 힌트: 한 줄로 줄이고 끝에 Tab 표시. 읽어 주기는 textarea의 placeholder가 맡는다 -->
          <span v-if="showHint" class="cpbar-hint" aria-hidden="true">
            <span class="cpbar-hint-t">예) {{ hint }}</span><kbd>Tab</kbd>
          </span>
        </div>
        <button type="submit" class="cpbar-send" :disabled="!canSubmit" aria-label="카드 구성 실행" title="실행 (Enter)">
          <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 15V5M5.5 9.5L10 5l4.5 4.5" /></svg>
        </button>
      </div>
    </form>

    <!-- 글자 수 초과만 입력창 아래에 알린다 -->
    <p v-if="overLimit && !busy" class="cpbar-over" role="alert">
      문장은 앞뒤 공백 제외 {{ PLAN_MAX.toLocaleString() }}자 이하로 입력해 주세요. (현재 {{ trimmedLen.toLocaleString() }}자)
    </p>
  </div>
</template>

<style scoped>
.cpbar-wrap{
  width:min(620px,calc(100vw - 48px));
  display:grid;
  gap:6px;
}
.cpbar{
  padding:8px 10px 8px 14px;
  background:var(--surface);
  border:1px solid var(--line);
  border-radius:16px;
  box-shadow:var(--shadow);
}
.cpbar-row{display:flex;align-items:flex-end;gap:8px}

.cpbar-in{
  flex:1;min-width:0;box-sizing:border-box;height:36px;min-height:36px;max-height:112px;resize:none;
  padding:7px 2px;border:none;background:transparent;
  font:inherit;font-size:14px;line-height:22px;color:var(--t);
  overflow-y:auto;
}
.cpbar-in:focus{outline:none}
.cpbar-in::placeholder{color:transparent}
.cpbar-hint{
  position:absolute;inset:0 0 0 2px;display:flex;align-items:center;gap:8px;
  pointer-events:none;font-size:14px;line-height:22px;color:var(--t-ph);
}
.cpbar-hint-t{flex:0 1 auto;min-width:0;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
/* 고대비(강제 색상)에서는 투명 placeholder가 시스템 색으로 보여 힌트와 겹치므로, 힌트를 숨기고 placeholder만 보인다 */
@media (forced-colors: active){.cpbar-hint{display:none}}
.cpbar-hint kbd{
  flex:none;height:20px;padding:0 6px;display:inline-grid;place-items:center;
  font:inherit;font-size:11px;font-weight:500;line-height:1;color:var(--t-cap);
  border:1px solid var(--line);border-radius:5px;background:var(--surface);
}
.cpbar-field{flex:1;min-width:0;position:relative;display:flex}
.cpbar-send{
  width:34px;height:34px;margin-bottom:1px;flex:none;display:inline-grid;place-items:center;
  border-radius:10px;background:var(--primary);color:var(--on-primary);
}
.cpbar-send:hover:not(:disabled){background:var(--primary-press)}
.cpbar-send:disabled{background:var(--hover);color:var(--t-ph);cursor:not-allowed}
.cpbar-send svg{width:17px;height:17px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}

.cpbar-over{
  margin:0;text-align:center;font-size:12px;font-weight:600;line-height:1.35;color:var(--red);
}
.cpbar-busy{display:flex;align-items:center;gap:10px;min-height:36px;padding:0 4px}
.cpbar-spin{
  width:18px;height:18px;flex:none;border-radius:50%;
  border:2px solid var(--primary-weak);border-top-color:var(--primary);
  animation:cpbar-rot .8s linear infinite;
}
@keyframes cpbar-rot{to{transform:rotate(360deg)}}
.cpbar-btxt{flex:1;min-width:0;display:grid;gap:2px}
.cpbar-btxt b{font-size:13.5px;font-weight:700;color:var(--t-strong)}
.cpbar-btxt small{font-size:12px;color:var(--t-cap)}
.cpbar-act{
  height:30px;padding:0 12px;border-radius:8px;font-size:12.5px;font-weight:700;
  color:var(--t-sub);background:var(--bg-grey);
}
.cpbar-act:hover{background:var(--hover);color:var(--t)}

</style>
