<script setup lang="ts">
// 헤더의 페이지 이름: 두 번 눌러 바로 고치기 + 옆 아이콘으로 페이지 정보 창(C13) 열기(#931)
// 저장이 끝날 때까지 입력칸을 남겨, 실패해도 쓰던 이름을 잃지 않고 다시 Enter로 저장할 수 있다
import { ref, watch } from "vue";
import { NAME_CHANGED, NAME_MAX, useCanvas } from "../stores/canvas";

defineProps<{ infoOpen?: boolean }>();
/** 누른 아이콘의 왼쪽 위치(px)를 함께 보내 창을 그 아래에 띄운다 */
const emit = defineEmits<{ info: [left: number] }>();
const cv = useCanvas();
const editing = ref(false), saving = ref(false), draft = ref("");
const vFocus = { mounted: (el: HTMLInputElement) => el.select() };

function start() {
  if (!cv.canEdit) return;
  draft.value = cv.canvasName; editing.value = true;
}
/** Enter · 포커스 해제로 저장한다. Esc로 닫으며 생기는 blur는 editing이 이미 꺼져 있어 저장하지 않는다. */
async function save() {
  if (!editing.value || saving.value) return;
  const id = cv.canvasId;
  saving.value = true;
  const ok = await cv.rename(draft.value);
  if (id !== cv.canvasId) return;  // 그 사이 다른 페이지로 갔으면 아래 watch가 이미 닫았다
  saving.value = false;
  if (ok) editing.value = false;
}
function onKey(e: KeyboardEvent) {
  if (e.isComposing || e.keyCode === 229) return;  // 한글 조합을 끝내는 Enter · Esc
  if (e.key === "Enter") void save();
  else if (e.key === "Escape" && !saving.value) { e.stopPropagation(); editing.value = false; }
}
// 고치는 중에 다른 사람이 이름을 바꿈: 손대지 않았으면 새 이름을 따라가(예전 이름으로 되돌리지 않게), 고치던 글이 있으면 두고 알린다
watch(() => cv.canvasName, (now, old) => {
  if (!editing.value || draft.value.trim() === now) return;
  if (draft.value.trim() === old) draft.value = now;
  else if (!saving.value) cv.followNotice = NAME_CHANGED;
});
watch(() => [cv.canvasId, cv.canEdit], () => { editing.value = false; saving.value = false; });
</script>

<template>
  <input v-if="editing" v-focus class="ctitle" :value="draft" :maxlength="NAME_MAX" :readonly="saving" :aria-busy="saving" aria-label="페이지 이름"
    @input="draft = ($event.target as HTMLInputElement).value" @keydown="onKey" @blur="save" />
  <b v-else class="ctitle" :title="cv.canEdit ? `${cv.canvasName} · 두 번 눌러 이름 바꾸기` : cv.canvasName" @dblclick="start">{{ cv.canvasName }}</b>
  <!-- 보기 권한은 고칠 수 있는 것이 없어 연필 대신 정보 아이콘 -->
  <button type="button" class="ibtn tedit" aria-haspopup="dialog" :aria-expanded="!!infoOpen"
    :aria-label="cv.canEdit ? '페이지 정보 수정' : '페이지 정보 보기'" :title="cv.canEdit ? '페이지 정보 수정' : '페이지 정보 보기'"
    @click="emit('info', ($event.currentTarget as HTMLElement).getBoundingClientRect().left)">
    <svg v-if="cv.canEdit" viewBox="0 0 20 20" aria-hidden="true"><path d="M4 16l.8-3.4L13 4.4a1.6 1.6 0 0 1 2.3 0l.3.3a1.6 1.6 0 0 1 0 2.3l-8.2 8.2L4 16zM11.6 5.8l2.6 2.6" /></svg>
    <svg v-else viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="7.5" /><path d="M10 9v5M10 6.2v.1" /></svg>
  </button>
</template>
