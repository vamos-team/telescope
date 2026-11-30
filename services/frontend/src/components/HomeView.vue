<script setup lang="ts">
// 페이지 홈(C00): 내가 볼 수 있는 페이지 전부. 페이지 = 캔버스 + 분석 (Figma 파일 목록처럼). 로그인하면 여기로 옴
import { computed, onMounted, ref } from "vue";
import { useCanvas, memberOf, roleOf, when, ROLE, type CanvasMeta } from "../stores/canvas";
import { SYNC_MODE } from "../sync/config";
import Logo from "./Logo.vue";
import MembersView from "./MembersView.vue";
import TutorialDialog from "./TutorialDialog.vue";

const cv = useCanvas();
/** 관리자(server 모드만): 왼쪽 메뉴에 회원 관리(C01)가 보인다(#230) */
const admin = computed(() => SYNC_MODE === "server" && cv.user?.role === "ADMIN");
// server 모드: 홈에 들어올 때마다 서버 목록을 다시 읽는다(다른 사람이 공유·삭제했을 수 있음).
// 관리자는 승인 대기 인원도 다시 세어 메뉴 옆에 보여 준다
onMounted(() => { if (SYNC_MODE === "server") { cv.loadCanvases(); if (admin.value) cv.loadPendingCount(); } });
/** 내 직무: 서버 로그인은 응답 값, local은 목업 구성원 */
const myJob = computed(() => cv.user?.job ?? memberOf(cv.user!.name)?.job);
const MENU = { recent: "최근", mine: "내가 만든 페이지", shared: "공유받은 페이지" } as const;
const menu = ref<keyof typeof MENU>("recent");
const q = ref("");
const tut = ref(false);  // 튜토리얼 창(#243)
const list = computed(() => cv.canvases.filter((m) => {
  const r = roleOf(m, cv.user);
  if (menu.value === "mine" && r !== "owner") return false;
  if (menu.value === "shared" && r === "owner") return false;
  return !q.value.trim() || m.name.toLowerCase().includes(q.value.trim().toLowerCase());
}));
const count = (k: keyof typeof MENU) => cv.canvases.filter((m) => k === "recent" || (roleOf(m, cv.user) === "owner") === (k === "mine")).length;

// 미리보기: 저장된 카드 좌표를 작은 사각형으로 (카드 크기는 대략값)
const W = 560, H = 360;
function thumb(id: string) {
  const cs = cv.thumb(id); if (!cs.length) return null;
  const x0 = Math.min(...cs.map((c) => c.x)), y0 = Math.min(...cs.map((c) => c.y));
  const x1 = Math.max(...cs.map((c) => c.x + W)), y1 = Math.max(...cs.map((c) => c.y + H));
  return { box: `${x0 - 80} ${y0 - 80} ${x1 - x0 + 160} ${y1 - y0 + 160}`, cs };
}
function del(m: CanvasMeta) { if (confirm(`'${m.name}' 페이지를 지울까요? 공유받은 사람 모두에게서 지워집니다.`)) cv.removeCanvas(m.id); }
</script>

<template>
  <!-- 헤더: 페이지 안 헤더와 같은 높이 · 같은 로고 자리 -->
  <div class="bar">
    <h1 class="logo"><button class="home" title="홈" aria-label="홈"><Logo /></button></h1>
    <b class="ctitle">Telescope</b>
    <div class="acts"><button class="line" @click="tut = true">튜토리얼</button></div>
  </div>
  <div class="home">
    <nav class="hnav" aria-label="페이지 홈 메뉴">
      <button v-for="(t, k) in MENU" :key="k" :aria-current="cv.homePage === 'pages' && menu === k ? 'page' : undefined"
        @click="menu = k; cv.homePage = 'pages'">{{ t }}<small>{{ count(k) }}</small></button>
      <button v-if="admin" :aria-current="cv.homePage === 'members' ? 'page' : undefined" title="승인 대기 인원"
        @click="cv.homePage = 'members'">회원 관리<small :class="{ due: cv.pendingMembers }">{{ cv.pendingMembers ?? "" }}</small></button>
      <div class="who"><span class="av" data-me="true">{{ cv.user!.name[0] }}</span>
        <div><b>{{ cv.user!.name }}</b><small v-if="cv.user!.dept">{{ cv.user!.dept }}</small><small v-if="myJob">{{ myJob }}</small></div>
        <button class="lo" @click="cv.logout()">로그아웃</button></div>
    </nav>
    <main v-if="cv.homePage === 'members'" class="hmain"><MembersView /></main>
    <main v-else class="hmain">
      <header>
        <h1>{{ MENU[menu] }}</h1>
        <input v-model="q" type="search" placeholder="페이지 이름 검색" aria-label="페이지 이름 검색" />
        <button class="primary" @click="cv.creating = true">+ 새 페이지</button>
      </header>
      <!-- 페이지가 하나도 없으면 가운데에 튜토리얼 보기(#243). 자동으로 열지는 않음 -->
      <div v-if="!cv.canvases.length" class="first">
        <p>아직 페이지가 없습니다.</p>
        <button class="primary" @click="tut = true">튜토리얼 보기</button>
      </div>
      <p v-else-if="!list.length" class="none">{{ q ? "검색어와 맞는 페이지가 없습니다." : "볼 수 있는 페이지가 없습니다." }}</p>
      <ul class="tiles">
        <li v-for="m in list" :key="m.id">
          <button class="tile" @click="cv.open(m.id)">
            <span class="th">
              <svg v-if="thumb(m.id)" :viewBox="thumb(m.id)!.box" preserveAspectRatio="xMidYMid meet" aria-hidden="true">
                <rect v-for="(c, i) in thumb(m.id)!.cs" :key="i" :x="c.x" :y="c.y" :width="W" :height="H" rx="24" :data-kind="c.kind" />
              </svg>
              <!-- server 목록에는 카드 위치가 없어 미리보기 대신 카드 수 -->
              <span v-else>{{ m.count ? `카드 ${m.count}장` : "빈 페이지" }}</span>
            </span>
            <b>{{ m.name }}</b>
            <small>{{ m.updatedBy }} · {{ when(m.updated) }} 수정 · 카드 {{ m.count }}</small>
            <small>{{ ROLE[roleOf(m, cv.user)!] }}</small>
          </button>
          <button v-if="roleOf(m, cv.user) === 'owner'" class="x" :aria-label="m.name + ' 지우기'" title="지우기" @click="del(m)">✕</button>
        </li>
      </ul>
    </main>
  </div>
  <TutorialDialog v-if="tut" @close="tut = false" />
</template>
