<script setup lang="ts">
// 메모 입력 칸 (메모 카드 · 연결 메모 공용). Enter = 저장, Shift+Enter = 줄바꿈, 입력 완료 버튼 (화면에 사용법 문구는 두지 않음)
// 저장하면 보기 모드가 되고, 머리의 수정 아이콘으로 다시 고친다
import { ref, watch, nextTick, onMounted } from "vue";
import { receiveText } from "./memoDraft";
import { isImeKey } from "./ime";

// startEditing: 글이 비어 있을 때 쓰는 중으로 열지(기본 true). 다른 사람이 만든 빈 메모는 보기로 연다
// editNow: 글이 있어도 쓰는 중으로 연다(선 메모처럼 메모 칸을 직접 열었을 때)
// Vue는 넘기지 않은 Boolean prop을 false로 바꾸므로 startEditing의 기본값(true)을 명시한다. 없으면 빈 연결 메모가 보기 모드로 열려 입력칸이 사라진다(#553)
const props = withDefaults(defineProps<{ text?: string; placeholder?: string; readonly?: boolean; autofocus?: boolean; startEditing?: boolean; editNow?: boolean }>(), { startEditing: true });
const emit = defineEmits<{ save: [text: string] }>();
const editing = ref(!props.readonly && (props.editNow || (!props.text && props.startEditing !== false))), draft = ref(props.text ?? ""), box = ref<HTMLTextAreaElement>();
// 다른 사람이 글을 바꾸면 반영한다. 내가 고치던 중이면 덮어쓰지 않는다(memoDraft.ts)
watch(() => props.text, (t, prev) => { const s = receiveText({ editing: editing.value, draft: draft.value }, t, prev); editing.value = s.editing; draft.value = s.draft; });
// 보던 메모가 원격에서 비워져 내가 쓸 수 있게 되면 바로 입력 모드로(빈 보기 모드에는 수정 진입점이 없다, #553)
watch(() => [props.text, props.readonly] as const, ([t, ro]) => { if (!t && !ro && props.startEditing && !editing.value) { draft.value = ""; editing.value = true; } });
const focus = () => nextTick(() => { box.value?.focus(); box.value?.setSelectionRange(draft.value.length, draft.value.length); });
onMounted(() => { if (props.autofocus && editing.value) focus(); });
function save() { const t = draft.value.trim(); emit("save", t); editing.value = !t; }
function edit() { draft.value = props.text ?? ""; editing.value = true; focus(); }
// 수정 버튼은 쓰는 쪽 머리(✕ 옆)에 둔다
defineExpose({ edit, editing });
function key(e: KeyboardEvent) {
  if (e.key === "Enter" && !e.shiftKey && !isImeKey(e)) { e.preventDefault(); save(); }  // Safari는 조합을 끝내는 Enter를 keyCode 229로 보낸다(#981)
  else if (e.key === "Escape" && !isImeKey(e)) { e.stopPropagation(); draft.value = props.text ?? ""; editing.value = !props.text; (e.target as HTMLElement).blur(); }
}
</script>

<template>
  <div class="medit nowheel" :class="{ on: editing, nodrag: editing }">
    <template v-if="editing && !readonly">
      <textarea ref="box" v-model="draft" rows="2" :placeholder="placeholder ?? '메모'" aria-label="메모" @keydown="key" />
      <div class="mrow"><button class="done nodrag" :disabled="!draft.trim() && !text" @click="save">입력 완료</button></div>
    </template>
    <template v-else>
      <p class="mtext">{{ text }}</p>
    </template>
  </div>
</template>
