<script setup lang="ts">
// 하단 중앙바(.dockbar) 자리를 대체해 열리는 AI 프롬프트 입력창(#528, #527 PR #532 계약).
// 기준 시점은 서버가 캔버스 분기에서 계산하므로 입력창은 문장(1~500자)만 받는다.
// 아이콘 클릭 또는 / (⌘/ · Ctrl+/)로 즉시 포커스되며, Esc · 바깥 클릭 · 배치 완료 시 원래 도크바로 돌아간다.
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import { EXTERNAL_AI_PROMPT_NOTICE, EXTERNAL_AI_SUMMARY_NOTICE } from "../sync/config";
import { SUMMARY_INSTRUCTION_MAX } from "./summaryCard";
import type { Job } from "../sync/http";
import { formatElapsed } from "./analysisLoading";
import NoticeBanner from "./NoticeBanner.vue";

// 같은 입력창을 AI 카드 구성(plan)과 AI 정리(summary, #628)가 함께 쓴다. 모드에 따라 문구 · 글자 수 상한만 다르다
const MODES = {
  plan: { max: 500, example: "SKT 해킹 사태로 영업이익이 감소한 원인과 관련 재무표를 찾아줘", region: "AI 카드 배치 입력창", input: "AI 카드 배치 문장 입력", send: "카드 배치 실행", unit: "문장은", notice: EXTERNAL_AI_PROMPT_NOTICE },
  summary: { max: SUMMARY_INSTRUCTION_MAX, example: "핵심 주장 세 가지와 근거를 짧게 정리해 줘", region: "AI 정리 지시 입력창", input: "AI 정리 지시 입력", send: "정리 실행", unit: "지시는", notice: EXTERNAL_AI_SUMMARY_NOTICE },
} as const;

export interface PromptFeedback {
  kind: "error" | "empty";
  text: string;
}

const props = defineProps<{
  prompt: string;
  pageQuarter: string;
  busy: boolean;
  jobStatus: Job["status"] | null;
  elapsedSec: number;
  feedback: PromptFeedback | null;
  retryLabel?: string;
  /** 기본은 AI 카드 구성. summary면 고른 근거 카드를 정리한다 */
  mode?: keyof typeof MODES;
  /** summary 모드: 근거 카드 수 */
  sourceCount?: number;
}>();
const m = computed(() => MODES[props.mode ?? "plan"]);

const emit = defineEmits<{
  "update:prompt": [value: string];
  submit: [];
  retry: [];
  cancelJob: [];
  close: [restoreFocus: boolean];
  clearFeedback: [];
}>();

const root = ref<HTMLElement | null>(null);
const box = ref<HTMLTextAreaElement | null>(null);
const cancelBtn = ref<HTMLButtonElement | null>(null);

const trimmedLen = computed(() => props.prompt.trim().length);
const overLimit = computed(() => trimmedLen.value > m.value.max);
const canSubmit = computed(() => !props.busy && trimmedLen.value >= 1 && !overLimit.value);

function resizeBox() {
  const el = box.value;
  if (!el) return;
  if (!props.prompt) {
    el.style.height = "36px";
    return;
  }
  el.style.height = "36px";
  el.style.height = `${Math.min(112, Math.max(36, el.scrollHeight))}px`;
}

function onInput(e: Event) {
  const value = (e.target as HTMLTextAreaElement).value;
  emit("update:prompt", value);
  if (props.feedback) emit("clearFeedback");
  nextTick(resizeBox);
}

function onDocPointerDown(e: PointerEvent) {
  const target = e.target as Node | null;
  if (target && root.value && !root.value.contains(target)) {
    // 바깥 클릭으로 닫을 때는 사용자가 클릭한 대상의 포커스를 덮어쓰지 않는다
    emit("close", false);
  }
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === "Escape") {
    e.preventDefault();
    e.stopPropagation();
    emit("close", true);
    return;
  }
  if (e.key === "Tab" && !e.shiftKey && !e.metaKey && !e.ctrlKey && !e.altKey && !e.isComposing && !props.prompt.trim()) {
    e.preventDefault();
    const example = m.value.example;
    emit("update:prompt", example);
    if (props.feedback) emit("clearFeedback");
    nextTick(() => {
      resizeBox();
      const el = box.value;
      if (el) el.setSelectionRange(example.length, example.length);
    });
    return;
  }
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    if (canSubmit.value) emit("submit");
  }
}

watch(() => props.prompt, () => nextTick(resizeBox));
// 실행 시작(busy=true) 시 취소 버튼으로, 취소·실패 복귀(busy=false) 시 다시 생긴 textarea로 키보드 포커스를 잇는다
watch(() => props.busy, (isBusy) => {
  nextTick(() => {
    if (isBusy) {
      // 키보드 흐름은 취소 버튼으로 잇는다. 포커스 표시는 옅은 토큰(--focus-ring-soft)(#553)
      cancelBtn.value?.focus();
    } else {
      resizeBox();
      box.value?.focus();
    }
  });
});

onMounted(() => {
  document.addEventListener("pointerdown", onDocPointerDown, true);
  nextTick(() => {
    resizeBox();
    box.value?.focus();
  });
});

onUnmounted(() => {
  document.removeEventListener("pointerdown", onDocPointerDown, true);
});
</script>

<template>
  <div ref="root" class="cpbar-wrap" role="region" :aria-label="m.region" @keydown.esc.stop.prevent="emit('close', true)">
    <NoticeBanner
      v-if="feedback"
      :tone="feedback.kind === 'error' ? 'error' : 'warn'"
      variant="inline"
      class="cpbar-fb"
      dismissible
      @dismiss="emit('clearFeedback')"
    >
      {{ feedback.text }}
      <template v-if="feedback.kind === 'error'" #actions>
        <button type="button" class="cpbar-retry" :disabled="!retryLabel && !canSubmit" @click="emit('retry')">{{ retryLabel || "다시 시도" }}</button>
      </template>
    </NoticeBanner>

    <form class="cpbar" @submit.prevent="canSubmit && emit('submit')">
      <!-- 진행 문구는 입력창 위 스텔라 아래(질문 자리)에 뜬다(App prompt-host, #553). 여기는 기준 시점 · 경과 시간 · 취소만 -->
      <div v-if="busy" class="cpbar-busy">
        <span class="cpbar-spin" aria-hidden="true" />
        <div class="cpbar-btxt">
          <small>기준: {{ pageQuarter }} · {{ formatElapsed(elapsedSec) }}</small>
        </div>
        <button ref="cancelBtn" type="button" class="cpbar-act" @click="emit('cancelJob')">취소</button>
      </div>

      <div v-else class="cpbar-row">
        <div class="cpbar-field">
          <textarea
            ref="box"
            class="cpbar-in"
            :value="prompt"
            rows="1"
            :aria-placeholder="`${m.example} (Tab으로 입력)`"
            :aria-label="m.input"
            :aria-invalid="overLimit || undefined"
            aria-describedby="cpbar-ai-note"
            @input="onInput"
            @keydown="onKeydown"
          />
          <!-- 예시 문장 끝에 Tab 태그를 붙여 보여 준다(#553). placeholder는 태그를 못 넣어 겹쳐 그린다 -->
          <span v-if="!prompt" class="cpbar-ghost" aria-hidden="true"><span>{{ m.example }}</span><kbd>Tab</kbd></span>
        </div>

        <button
          type="submit"
          class="cpbar-send"
          :disabled="!canSubmit"
          :aria-label="m.send"
          title="실행 (Enter)"
        >
          <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 15V5M5.5 9.5L10 5l4.5 4.5" /></svg>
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
.cpbar-fb{margin:0}
.cpbar-retry{
  height:26px;padding:0 10px;border-radius:var(--r-sm);font-size:12px;font-weight:700;
  background:var(--surface);color:var(--t);border:1px solid var(--line-2);
}
.cpbar-retry:hover:not(:disabled){background:var(--bg-grey)}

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
.cpbar-ghost{
  position:absolute;left:2px;right:2px;top:7px;display:flex;align-items:center;gap:6px;
  font-size:14px;line-height:22px;color:var(--t-ph);pointer-events:none;
}
.cpbar-ghost > span{min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.cpbar-ghost kbd{
  flex:none;padding:0 6px;border:1px solid var(--line-2);border-radius:5px;background:var(--bg-grey);
  font:inherit;font-size:11px;font-weight:700;line-height:18px;color:var(--t-sub);
}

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
