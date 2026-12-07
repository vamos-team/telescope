<script setup lang="ts">
// 첫 화면: 왼쪽은 로고와 우주 배경, 오른쪽은 로그인 폼(아래 작은 회원가입 링크)과 회원가입 폼을 바꿔 보여 줌.
// server 모드(VITE_CANVAS_SYNC=server)는 backend 로그인·회원가입(docs/backend/api-spec.md 3장),
// local 모드는 목업 구성원으로 들어가고 비밀번호는 검사하지 않음(기본 계정 1001이 미리 입력됨)
import { ref } from "vue";
import { useCanvas } from "../stores/canvas";
import { SYNC_MODE } from "../sync/config";
import { authErrorMessage } from "../sync/http";
import SignupForm from "./SignupForm.vue";

const cv = useCanvas();
const local = SYNC_MODE !== "server";
// 회원가입 링크. hotfix로 숨겼다가 관리자 승인(#228)이 생겨 다시 엶(#229). 가입하면 승인 대기 안내를 보여 주고 로그인은 승인 뒤에 됨
const SIGNUP_OPEN = true;
const view = ref<"login" | "signup">("login");
const id = ref(local ? "1001" : ""), pw = ref(local ? "demo" : ""), err = ref(""), busy = ref(false);
/** 가입 신청 뒤 로그인 폼에 띄우는 안내. 입력을 바꾸거나 다시 가입 화면으로 가면 지움 */
const notice = ref("");
/**
 * 로그인 요청 번호. 응답 전에 가입하고 돌아오면 그 요청의 진행 상태를 버린다(스토어도 늦게 온 응답을 버림).
 * 예전 요청의 finally가 새 요청의 진행 상태를 풀지 않도록 가장 최근 요청만 busy를 끈다
 */
let attempt = 0;

function signedUp(employeeNo: string) {
  view.value = "login";
  attempt++; busy.value = false;
  id.value = employeeNo; pw.value = ""; err.value = "";
  notice.value = "가입 신청이 완료되었습니다. 관리자 승인 후 같은 사번으로 로그인해 주세요.";
}

async function submit() {
  if (busy.value) return;
  if (!id.value.trim() || !pw.value) { err.value = "사번과 비밀번호를 입력하세요"; return; }
  const n = ++attempt;
  busy.value = true; notice.value = ""; cv.authNotice = "";
  try { await cv.signIn(id.value, pw.value); }
  catch (e) { if (n === attempt) err.value = authErrorMessage(e); }
  finally { if (n === attempt) busy.value = false; }
}
</script>

<template>
  <main class="auth">
    <section class="auth-hero">
      <div class="auth-stars" aria-hidden="true"><i /><i /><i /></div>
      <div class="auth-brand">
        <div class="auth-logo">
          <!-- 로그인 화면 전용 표지: 로고와 같은 별 모양에 밤하늘과 어울리는 은은한 그라데이션 -->
          <svg class="auth-mark" viewBox="0 0 64 64" role="img" aria-label="Telescope">
            <defs>
              <linearGradient id="auth-mark-fill" x1="14" y1="6" x2="50" y2="58" gradientUnits="userSpaceOnUse">
                <stop offset="0" stop-color="#FFFFFF" />
                <stop offset=".55" stop-color="#E4DDFF" />
                <stop offset="1" stop-color="#A996FF" />
              </linearGradient>
            </defs>
            <path d="M32 4C34.6 22.6 41.4 29.4 60 32 41.4 34.6 34.6 41.4 32 60 29.4 41.4 22.6 34.6 4 32 22.6 29.4 29.4 22.6 32 4Z" fill="url(#auth-mark-fill)" />
          </svg>
          <h1>TELESCOPE</h1>
        </div>
        <div class="auth-copy">
          <p class="auth-tagline">See the value together</p>
          <p class="auth-desc">The collaborative canvas for earnings analysis</p>
        </div>
      </div>
    </section>

    <section class="auth-panel">
      <form v-if="view === 'login'" class="auth-form" @submit.prevent="submit">
        <h2>로그인</h2>
        <p class="auth-sub">사번과 비밀번호를 입력하세요</p>
        <p v-if="notice" class="auth-ok" role="status">{{ notice }}</p>
        <!-- 사용 중 강퇴되어 로그아웃된 경우의 안내(#517) -->
        <p v-if="cv.authNotice && !err" class="auth-err" role="alert">{{ cv.authNotice }}</p>
        <label>사번<input v-model="id" autocomplete="username" placeholder="예: 1001" @input="err = ''" /></label>
        <label>비밀번호<input v-model="pw" type="password" autocomplete="current-password" placeholder="비밀번호" @input="err = ''" /></label>
        <p v-if="err" class="auth-err" role="alert">{{ err }}</p>
        <button class="auth-submit" :disabled="busy">{{ busy ? "로그인 중…" : "로그인" }}</button>
        <p v-if="SIGNUP_OPEN" class="auth-switch">계정이 없으신가요? <button type="button" @click="view = 'signup'; err = ''; notice = ''; cv.authNotice = ''">회원가입</button></p>
      </form>
      <SignupForm v-else @back="view = 'login'" @done="signedUp" />
    </section>
  </main>
</template>
