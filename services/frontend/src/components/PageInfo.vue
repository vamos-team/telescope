<script setup lang="ts">
// 페이지 정보 (헤더 페이지 이름 옆 아이콘, #931): 이름 수정 + 내 페이지 정보 + 협업자 편집(초대 · 권한). 일반 액세스(회사 전체)는 없음
// 누른 아이콘 아래에 뜬다. 닫기는 ✕ · 바깥 클릭 · Esc. 이름은 소유자 · 편집 권한, 공유 설정은 소유자만 바꾸고 나머지는 읽기만. 홈으로 가는 건 로고
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import { isImeKey } from "./ime";
import { useCanvas, ALL_MEMBERS, NAME_CHANGED, NAME_MAX, RENAME_FAILED, untitled, shareOf, ROLE, when, type Role } from "../stores/canvas";
import { displayQuarter } from "../local/period";
import { SYNC_MODE } from "../sync/config";
import { usePeopleSearch } from "./usePeopleSearch";
import QuarterPicker from "./QuarterPicker.vue";
import PeriodPicker from "./PeriodPicker.vue";

/** left: 창을 띄울 왼쪽 위치(px). 화면 밖으로 나가면 CSS가 안으로 당긴다 */
defineProps<{ left?: number }>();
const emit = defineEmits<{ close: [] }>();
const cv = useCanvas();
const server = SYNC_MODE === "server";
// server 모드는 열 때 공유 명단을 서버에서 읽는다(GET /shares). 권한자 모두 볼 수 있다
onMounted(() => { if (server) cv.loadShares(); });
const can = computed(() => cv.role === "owner");

// ---- 이름 수정(#931). 저장 버튼 · Enter로만 저장한다 ----
const draft = ref(cv.canvasName), saving = ref(false), saved = ref(false), nameError = ref("");
const overwritten = ref(false);  // 고치는 중에 다른 사람이 이름을 바꿈
const dirty = computed(() => draft.value.trim() !== cv.canvasName);
const nameInput = ref<HTMLInputElement | null>(null), closeBtn = ref<HTMLButtonElement | null>(null);
let gone = false;
watch(() => cv.canvasName, (now, old) => {
  if ([old, now].includes(draft.value.trim())) { draft.value = now; overwritten.value = false; }  // 고치던 글이 없으면 새 이름을 따라간다
  else overwritten.value = true;
});
function onName(e: Event) { draft.value = (e.target as HTMLInputElement).value; saved.value = false; nameError.value = ""; }
async function saveName() {
  if (saving.value || !dirty.value) return;
  saving.value = true; saved.value = false; nameError.value = "";
  const err = await cv.saveName(draft.value);
  if (gone) { if (err) cv.error = `${RENAME_FAILED} ${err}`; return; }  // 저장 중에 창을 닫았으면 실패를 화면 위 안내로 알린다
  saving.value = false;
  if (err) { nameError.value = err; return; }
  draft.value = cv.canvasName; overwritten.value = false; saved.value = true;
}
/** 닫기. 저장하지 않은 이름이 있으면 한 번 묻는다(저장 중이면 저장은 이어진다). */
function close() {
  if (cv.canEdit && dirty.value && !saving.value && !confirm("바꾼 이름을 저장하지 않고 닫을까요?")) return;
  emit("close");
}
function onEsc(e: KeyboardEvent) {
  if (e.isComposing || e.keyCode === 229) return;  // 한글 조합을 끝내는 Esc
  e.stopPropagation(); close();
}
defineExpose({ close });
const downOnBg = ref(false);  // 이름을 끌어 고르다 창 밖에서 놓은 것을 바깥 클릭으로 보지 않게, 누른 자리를 본다
const nameMsg = computed(() => {
  if (nameError.value) return nameError.value;
  if (saving.value) return "";
  if (overwritten.value) return NAME_CHANGED;  // 바뀐 이름은 헤더에 보인다
  if (dirty.value && !draft.value.trim()) return `'${untitled()}'(으)로 저장됩니다.`;
  if (dirty.value && draft.value.length >= NAME_MAX) return `이름은 ${NAME_MAX}자까지 쓸 수 있습니다.`;
  return saved.value ? "저장했습니다." : "";
});
// 열 때 이름 칸(보기 권한은 닫기 버튼)으로, 닫으면 열었던 버튼으로 포커스를 돌려준다
const opener = typeof document === "undefined" ? null : document.activeElement as HTMLElement | null;
onMounted(() => nextTick(() => (nameInput.value ?? closeBtn.value)?.focus()));
onUnmounted(() => { gone = true; if (opener?.isConnected && opener !== document.body) opener.focus(); });
/** 소유자 ID와 초대한 사람별 권한. server 모드는 서버 명단, local 모드는 저장된 공유 정보 */
const s = computed(() => {
  if (!server) return shareOf(cv.meta!);
  const sh = cv.serverShares;
  return { ownerId: sh?.ownerId ?? 0, share: Object.fromEntries((sh?.members ?? []).map((m) => [String(m.userId), m.role])) as Record<string, "edit" | "view"> };
});
const q = ref(""), role = ref<"edit" | "view">("edit"), focused = ref(false);
const open = ref(false);  // 협업자 접기. 열 때는 접혀 있고 제목 옆에 사람 수만 보인다
const INVITE_ROLES = (["edit", "view"] as const).map((value) => ({ value, label: ROLE[value] }));
const MEMBER_ROLES = [...INVITE_ROLES, { value: "remove", label: "권한 삭제" }];
const has = computed(() => new Set([s.value.ownerId, ...Object.keys(s.value.share).map(Number)]));
const { found, hint } = usePeopleSearch(q, () => has.value);  // local은 빈 칸이면 추천, server는 입력해야 찾음
/** Enter로 맨 위 사람을 초대한다. 한글 조합을 끝내는 Enter(#981)는 글자만 확정한다(덜 친 이름으로 엉뚱한 사람을 초대하지 않게) */
function inviteFirst(e: KeyboardEvent) {
  if (isImeKey(e)) return;
  e.preventDefault();
  if (found.value[0]) invite(found.value[0].id);
}
// 후보를 누르기 전에 목록이 닫히지 않게 포커스가 창 안 다른 곳으로 갈 때만 닫음
function blur(e: FocusEvent) { if (!(e.relatedTarget as HTMLElement | null)?.closest(".found")) focused.value = false; }
/** 권한 있는 사람 목록: 소유자와 직접 초대한 사람. 각 사람에 권한(owner / edit / view)을 붙인다. 이름·부서는 server 모드면 서버 명단의 값 */
const people = computed((): { id: number; name: string; detail: string; role: Role }[] => {
  const sh = cv.serverShares;
  if (server) {
    if (!sh) return [];
    const name = (n: string | null | undefined, id: number) => n ?? `사용자 ${id}`;
    return [{ id: sh.ownerId, name: name(sh.owner.name, sh.ownerId), detail: sh.owner.dept ?? "", role: "owner" as const },
      ...sh.members.map((m) => ({ id: m.userId, name: name(m.name, m.userId), detail: m.dept ?? "", role: m.role }))];
  }
  return [...has.value].flatMap((id) => {
    const m = ALL_MEMBERS.find((x) => x.id === id); if (!m) return [];
    return [{ id, name: m.name, detail: `${m.dept} · ${m.job}`, role: id === s.value.ownerId ? "owner" as const : s.value.share[String(id)] }];
  });
});
/** 찾은 사람을 고른 권한으로 초대하고 찾기 칸을 비운다. */
function invite(id: number) { cv.setShare({ share: { ...s.value.share, [String(id)]: role.value } }); q.value = ""; focused.value = false; }
/** 초대한 사람의 권한을 바꾸거나("edit" / "view") 권한을 지운다("remove"). */
function setRole(id: number, v: string) {
  const share = { ...s.value.share };
  if (v === "remove") delete share[String(id)]; else share[String(id)] = v as "edit" | "view";
  cv.setShare({ share });
}
</script>

<template>
  <div class="pinfo-bg" :style="{ '--pinfo-x': (left ?? 0) + 'px' }" @mousedown="downOnBg = $event.target === $event.currentTarget" @click.self="downOnBg && close()" @keydown.esc="onEsc">
    <section class="share pinfo" role="dialog" aria-modal="true" aria-label="페이지 정보">
      <header><h2>페이지 정보</h2><button ref="closeBtn" class="x" aria-label="닫기" @click="close">✕</button></header>
      <template v-if="cv.meta && cv.user">
        <dl class="pmeta">
          <dt :class="{ pnamet: cv.canEdit }">이름</dt>
          <dd v-if="cv.canEdit">
            <form class="pname" @submit.prevent="saveName">
              <input ref="nameInput" :value="draft" :maxlength="NAME_MAX" :placeholder="untitled()" :readonly="saving" aria-label="페이지 이름"
                :aria-invalid="!!nameError" aria-describedby="pname-msg" autocomplete="off" @input="onName"
                @keydown.enter="($event.isComposing || $event.keyCode === 229) && $event.preventDefault()" />
              <button class="primary" :disabled="!dirty || saving">{{ saving ? "저장 중" : "저장" }}</button>
            </form>
            <p id="pname-msg" class="note" :class="{ err: nameError }" role="status">{{ nameMsg }}</p>
          </dd>
          <dd v-else>{{ cv.canvasName }}</dd>
          <dt>기준 시점</dt><dd><QuarterPicker v-if="cv.isOwner" /><template v-else>{{ displayQuarter(cv.pageQuarter) }}</template></dd>
          <dt>내 권한</dt><dd>{{ cv.role ? ROLE[cv.role] : '확인할 수 없음' }}</dd>
          <dt>수정</dt><dd>{{ cv.meta.updatedBy }} · {{ when(cv.meta.updated) }} · 카드 {{ cv.cards.length }}</dd>
        </dl>
        <h3>사용자 정보</h3>
        <dl class="pmeta">
          <dt>이름</dt><dd>{{ cv.user.name }}</dd>
          <template v-if="cv.user.dept"><dt>부서</dt><dd>{{ cv.user.dept }}</dd></template>
          <template v-if="cv.user.job"><dt>직무</dt><dd>{{ cv.user.job }}</dd></template>
        </dl>
        <h3><button class="gt" :aria-expanded="open" @click="open = !open">
          <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M7 5l5 5-5 5" /></svg>협업자 <small v-if="people.length">{{ people.length }}</small></button></h3>
        <template v-if="open">
          <div v-if="can" class="inv">
            <input v-model="q" placeholder="사번, 이름, 부서로 사내 사람 찾기" aria-label="초대할 사람 찾기" @keydown.enter="inviteFirst" @focus="focused = true" @click="focused = true" @input="focused = true" @blur="blur" />
            <PeriodPicker :model-value="role" :label="ROLE[role]" :options="INVITE_ROLES" aria-label="초대 권한" @update:model-value="role = $event as 'edit' | 'view'" />
            <ul v-if="focused" class="found">
              <li v-if="!q.trim() && found.length" class="cap">추천</li>
              <li v-for="m in found" :key="m.id"><button @mousedown.prevent @click="invite(m.id)">
                <span class="av">{{ m.name[0] }}</span><b>{{ m.name }}</b><small>{{ [m.employeeNo, m.dept, m.job].filter(Boolean).join(' · ') }}</small></button></li>
              <li v-if="hint" class="none">{{ hint }}</li>
              <li v-else-if="!found.length" class="none">찾는 사람이 없거나 이미 권한이 있습니다.</li>
            </ul>
          </div>
          <p v-else class="note">공유 설정은 소유자만 바꿀 수 있습니다.</p>

          <h3>권한 있는 사람</h3>
          <p v-if="server && !cv.serverShares" class="note">명단을 불러오는 중입니다.</p>
          <ul class="ppl">
            <li v-for="m in people" :key="m.id">
              <span class="av" :data-me="m.id === cv.user!.id">{{ m.name[0] }}</span>
              <span class="nm"><b>{{ m.name }}<template v-if="m.id === cv.user!.id"> (나)</template></b><small>{{ m.detail }}</small></span>
              <span v-if="m.role === 'owner' || !can" class="rl">{{ ROLE[m.role] }}</span>
              <PeriodPicker v-else :model-value="m.role" :label="ROLE[m.role]" :options="MEMBER_ROLES" :aria-label="m.name + ' 권한'"
                @update:model-value="$event !== m.role && setRole(m.id, $event)" />
            </li>
          </ul>
        </template>
      </template>
      <p v-else class="note">페이지 정보를 확인할 수 없습니다.</p>
    </section>
  </div>
</template>
