<script setup lang="ts">
// 메모 카드 (F-07): 다른 카드에 선으로 이어 다는 메모. 종류 구분 없음 (지시 · 근거 · 의견은 분석에서 에이전트가 가림)
import { computed, useTemplateRef } from "vue";
import { useCanvas, memberOf, type MemoCard } from "../../stores/canvas";
import MemoEditor from "../MemoEditor.vue";
import CardChrome from "./CardChrome.vue";
import SideHandles from "./SideHandles.vue";
import KindChip from "./KindChip.vue";
import { cardChip } from "../cardKind";
import { cardSize as vCardSize } from "../cardSize";

defineOptions({ inheritAttrs: false });  // 장식(CardChrome) + 카드 두 뿌리라 Vue Flow 속성은 넘기지 않음
const props = defineProps<{ data: { cardId: string; onFlag?: (id: string) => void } }>();
const cv = useCanvas();
const editor = useTemplateRef("editor");
const card = computed(() => cv.cards.find((c) => c.id === props.data.cardId) as MemoCard);
const chip = cardChip("memo");
const m = computed(() => memberOf(card.value.author));
/** 내가 이 화면에서 방금 만든 메모인지 */
const mine = computed(() => cv.myNewMemo === props.data.cardId);
/** 내가 단 메모인지. 남의 메모는 고치거나 지울 수 없음 */
const own = computed(() => cv.ownsMemo(card.value.authorId, card.value.author));
</script>

<template>
  <CardChrome v-if="card" :id="card.id" :card="card" memo @flag="(id) => data.onFlag?.(id)" />
  <section v-card-size="{ kind: 'memo' }" v-if="card" class="card memo drag-handle" data-src="memo" :data-k="chip.family" :class="{ focus: cv.focus === card.id }">
    <SideHandles />
    <header class="drag-handle">
      <KindChip :chip="chip" />
      <div class="t"><b>{{ card.author }}</b><small><span class="klbl">{{ chip.label }}</span><template v-if="m"> · {{ m.dept }} · {{ m.job }}</template></small></div>
      <span class="hbtns">
        <button v-if="own && !cv.readOnly" class="nodrag" @click="cv.remove(card.id)" aria-label="메모 닫기">✕</button>
        <button v-if="own && !cv.readOnly && editor && !editor.editing" class="nodrag" @click="editor.edit()" aria-label="메모 수정" title="수정">
          <svg viewBox="0 0 20 20" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" aria-hidden="true"><path d="M13.5 3.5l3 3L7 16H4v-3z" /></svg></button>
      </span></header>
    <!-- 쓰는 중으로 열기 · 자동 포커스는 내가 방금 만든 메모만. 다른 사람이 만든 메모가 내 입력 포커스를 뺏지 않게 -->
    <MemoEditor ref="editor" :key="card.id" :text="card.text" :readonly="cv.readOnly || !own" :autofocus="mine" :start-editing="mine" @save="(t) => cv.editMemo(card.id, t)" />
  </section>
</template>
