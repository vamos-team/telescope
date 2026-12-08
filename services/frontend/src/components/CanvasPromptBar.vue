<script setup lang="ts">
// 화면 아래에 열린 채 고정되는 stella(AI) 입력창(#528, #628). 하단 중앙바 자리를 대신한다.
// 안내 문구는 입력창 안에 두지 않는다: 질문 · 추천 · 진행 · 결과 · 오류는 입력창 위 stella 말풍선(App)이 말한다.
// 캔버스 바탕을 눌러도 접히지 않고, Esc나 오른쪽 × 버튼으로만 닫힌다. 같은 입력창을 AI 카드 구성(plan)과 AI 정리(summary)가 함께 쓴다.
import { computed, nextTick, onMounted, ref, watch } from "vue";
import { EXTERNAL_AI_PROMPT_NOTICE, EXTERNAL_AI_SUMMARY_NOTICE } from "../sync/config";
import { SUMMARY_INSTRUCTION_MAX } from "./summaryCard";

const MODES = {
  plan: { max: 500, region: "AI 카드 구성 입력창", input: "AI 카드 구성 문장 입력", send: "카드 구성 실행", unit: "문장은", notice: EXTERNAL_AI_PROMPT_NOTICE },
  summary: { max: SUMMARY_INSTRUCTION_MAX, region: "AI 정리 지시 입력창", input: "AI 정리 지시 입력", send: "정리 실행", unit: "지시는", notice: EXTERNAL_AI_SUMMARY_NOTICE },
} as const;

export interface PromptFeedback {
  kind: "error" | "empty";
  text: string;
}

const props = defineProps<{
  prompt: string;
  busy: boolean;
  /** 기본은 AI 카드 구성. summary면 고른 근거 카드를 정리한다 */
  mode?: keyof typeof MODES;
  /** summary 모드: 근거 카드 수 */
  sourceCount?: number;
  /** 말풍선의 말(stella가 지금 하는 말). 입력창이 그 말로 설명되게 잇는다 */
  describedBy?: string;
}>();
const m = computed(() => MODES[props.mode ?? "plan"]);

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
const overLimit = computed(() => trimmedLen.value > m.value.max);
const canSubmit = computed(() => !props.busy && trimmedLen.value >= 1 && !overLimit.value);

function resizeBox() {
  const el = box.value;
  if (!el) return;
  el.style.height = "36px";
  if (props.prompt) el.style.height = `${Math.min(112, Math.max(36, el.scrollHeight))}px`;
}

function onInput(e: Event) {
  emit("update:prompt", (e.target as HTMLTextAreaElement).value);
  emit("clearFeedback");
  nextTick(resizeBox);
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === "Escape") {
    e.preventDefault();
    e.stopPropagation();
    emit("close", true);
    return;
  }
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    if (canSubmit.value) emit("submit");
  }
}

/** 입력창으로 포커스를 옮긴다. 추천 문장이 채워져 있으면 전체를 골라 바로 고쳐 쓸 수 있게 한다 */
function focusBox(selectAll = false) {
  nextTick(() => {
    resizeBox();
    const el = box.value;
    if (!el) return;
    el.focus();
    if (selectAll && el.value) el.select();
  });
}
defineExpose({ focusBox });

watch(() => props.prompt, () => nextTick(resizeBox));
// 실행 시작(busy=true) 시 취소 버튼으로, 취소·실패 복귀(busy=false) 시 다시 생긴 textarea로 키보드 포커스를 잇는다
watch(() => props.busy, (isBusy) => {
  nextTick(() => { if (isBusy) cancelBtn.value?.focus(); else focusBox(); });
});

onMounted(() => focusBox(true));
</script>

<template>
  <div class="cpbar-wrap" role="region" :aria-label="m.region" @keydown.esc.stop.prevent="emit('close', true)">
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
            :aria-label="m.input"
            :aria-invalid="overLimit || undefined"
            :aria-describedby="[describedBy, 'cpbar-ai-note'].filter(Boolean).join(' ')"
            @input="onInput"
            @keydown="onKeydown"
          />
        </div>

        <button type="submit" class="cpbar-send" :disabled="!canSubmit" :aria-label="m.send" title="실행 (Enter)">
          <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 15V5M5.5 9.5L10 5l4.5 4.5" /></svg>
        </button>
        <button type="button" class="cpbar-x" aria-label="AI 입력창 닫기" title="닫기 (Esc)" @click="emit('close', true)">
          <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M5.5 5.5l9 9M14.5 5.5l-9 9" /></svg>
        </button>
      </div>
    </form>

    <!-- 글자 수 초과 · 외부 AI 전송 안내는 입력창 아래에 둔다(#553) -->
    <p v-if="overLimit" class="cpbar-over" role="alert">
      {{ m.unit }} 앞뒤 공백 제외 {{ m.max.toLocaleString() }}자 이하로 입력해 주세요. (현재 {{ trimmedLen.toLocaleString() }}자)
    </p>
    <p id="cpbar-ai-note" class="cpbar-note" role="note" :title="m.notice"><template v-if="mode === 'summary'">근거 {{ sourceCount ?? 0 }}장 · </template>{{ m.notice }}</p>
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
.cpbar-field{flex:1;min-width:0;position:relative;display:flex}
.cpbar-send{
  width:34px;height:34px;margin-bottom:1px;flex:none;display:inline-grid;place-items:center;
  border-radius:10px;background:var(--primary);color:var(--on-primary);
}
.cpbar-send:hover:not(:disabled){background:var(--primary-press)}
.cpbar-send:disabled{background:var(--hover);color:var(--t-ph);cursor:not-allowed}
.cpbar-x{
  width:34px;height:34px;margin-bottom:1px;flex:none;display:inline-grid;place-items:center;
  border-radius:10px;color:var(--t-cap);
}
.cpbar-x:hover{background:var(--hover);color:var(--t)}
.cpbar-x svg{width:17px;height:17px;fill:none;stroke:currentColor;stroke-width:1.6;stroke-linecap:round}
.cpbar-send svg{width:17px;height:17px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}

.cpbar-over{
  margin:0;text-align:center;font-size:12px;font-weight:600;line-height:1.35;color:var(--red);
}
/* 외부 AI 전송 안내: 입력창과 화면 아래 사이 한가운데(위 10 + grid gap 6 = 아래 입력창 층 여백 16).
 * 좁아지면 한 줄로 두고 말줄임(…), 전체 문장은 title로 */
.cpbar-note{
  margin:10px 0 0;
  min-width:0;text-align:center;font-size:11.5px;line-height:1.35;color:var(--t-ph);
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis;
}
/* 좁은 화면(모바일)에서는 말줄임 대신 줄바꿈해 외부 AI 전송 안내를 끝까지 보인다(#553) */
@media (max-width: 480px){
  .cpbar-note{white-space:normal;overflow:visible}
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
