<script setup lang="ts">
// 내 프로필(홈 · 캔버스 왼쪽 아래). 관리자는 이름을 누르면 메뉴가 떠 회원 관리로 갈 수 있다(#230).
// 회원 관리는 server 모드에서만 있다(local 목업에는 가입 · 승인이 없음)
import { computed, onBeforeUnmount, ref } from "vue";
import { memberOf, useCanvas } from "../stores/canvas";
import { SYNC_MODE } from "../sync/config";

const cv = useCanvas();
/** 내 직무: 서버 로그인은 응답 값, local은 목업 구성원 */
const myJob = computed(() => cv.user?.job ?? memberOf(cv.user!.name)?.job);
const admin = computed(() => SYNC_MODE === "server" && cv.user?.role === "ADMIN");
const open = ref(false);
const root = ref<HTMLElement | null>(null);

function closeOnOutside(e: PointerEvent) { if (!root.value?.contains(e.target as Node)) open.value = false; }
function toggle() {
  open.value = !open.value;
  if (open.value) document.addEventListener("pointerdown", closeOnOutside);
  else document.removeEventListener("pointerdown", closeOnOutside);
}
function goMembers() { toggle(); void cv.openMembers(); }
onBeforeUnmount(() => document.removeEventListener("pointerdown", closeOnOutside));
</script>

<template>
  <div ref="root" class="who">
    <component :is="admin ? 'button' : 'div'" class="me" :type="admin ? 'button' : undefined"
      :aria-haspopup="admin ? 'menu' : undefined" :aria-expanded="admin ? open : undefined"
      :title="admin ? '내 프로필 메뉴' : undefined" @click="admin && toggle()" @keydown.esc="open && toggle()">
      <span class="av" data-me="true">{{ cv.user!.name[0] }}</span>
      <div><b>{{ cv.user!.name }}</b><small v-if="cv.user!.dept">{{ cv.user!.dept }}</small><small v-if="myJob">{{ myJob }}</small></div>
    </component>
    <button class="lo" @click="cv.logout()">로그아웃</button>
    <div v-if="open" class="who-menu" role="menu" aria-label="내 프로필 메뉴">
      <button type="button" role="menuitem" @click="goMembers">회원 관리</button>
    </div>
  </div>
</template>
