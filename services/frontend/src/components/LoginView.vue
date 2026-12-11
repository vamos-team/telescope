<script setup lang="ts">
// 첫 화면: 우주 배경 위 가운데에 TELESCOPE 로고·문구, 그 아래 패널에 로그인 폼과 회원가입 폼을 바꿔 보여 줌(#680).
// 소개 페이지 로그인 연출이 남긴 스텔라 별(LoginSky)이 한 번 반짝인 뒤 로고의 별 자리로 날아와 로고가 된다.
// 도착한 뒤에는 로고 뒤 옅은 빛으로 남아 입력에 따라 은은하게 반응한다.
// server 모드(VITE_CANVAS_SYNC=server)는 backend 로그인·회원가입(docs/backend/api-spec.md 3장),
// local 모드는 목업 구성원으로 들어가고 비밀번호는 검사하지 않음(기본 계정 1001이 미리 입력됨)
import { ref } from "vue";
import { useCanvas } from "../stores/canvas";
import { INTRO_URL, SYNC_MODE } from "../sync/config";
import { authErrorMessage } from "../sync/http";
import SignupForm from "./SignupForm.vue";
import LoginSky from "./LoginSky.vue";
import partnerLogo from "../assets/brand/partner-vamos-skt.png";

const cv = useCanvas();
const card = ref<HTMLElement | null>(null);
/** 로고의 별 자리. 별이 여기 도착하면(landed) 로고 별을 보인다 */
const mark = ref<HTMLElement | null>(null);
const landed = ref(false);
const sky = ref<InstanceType<typeof LoginSky> | null>(null);
/** 비밀번호를 칠 때는 별빛을 낮춘다. 로그인 버튼 위에서는 환하게 */
const calm = () => sky.value?.setLit(document.activeElement?.getAttribute("type") === "password" ? 0.12 : 0.35);
const local = SYNC_MODE !== "server";
const INTRO_LABEL = "서비스 소개";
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

/** 로그인 실패: 카드를 살짝 흔든다(동작 줄이기 설정이면 생략) */
function shake() {
  if (!card.value || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  card.value.animate([{ translate: "0 0" }, { translate: "-6px 0" }, { translate: "5px 0" }, { translate: "-2px 0" }, { translate: "0 0" }], { duration: 340, easing: "ease-in-out" });
}

async function submit() {
  if (busy.value) return;
  if (!id.value.trim() || !pw.value) { err.value = "사번과 비밀번호를 입력하세요"; shake(); return; }
  const n = ++attempt;
  busy.value = true; notice.value = ""; cv.authNotice = "";
  try { await cv.signIn(id.value, pw.value); }
  catch (e) { if (n === attempt) { err.value = authErrorMessage(e); sky.value?.dim(); shake(); } }
  finally { if (n === attempt) busy.value = false; }
}
</script>

<template>
  <main class="auth">
    <LoginSky ref="sky" :anchor="mark" @landed="landed = true" />
    <div class="auth-col">
      <header class="auth-head">
        <div class="auth-brand">
          <!-- 소개 페이지와 같은 별 표지. 스텔라 별이 날아와 앉으면 나타난다 -->
          <span ref="mark" class="auth-mark" :class="{ on: landed }">
            <svg viewBox="0 0 64 64" role="img" aria-label="Telescope">
              <defs>
                <linearGradient id="auth-mark-fill" x1="14" y1="6" x2="50" y2="58" gradientUnits="userSpaceOnUse">
                  <stop offset="0" stop-color="#FFFFFF" />
                  <stop offset=".55" stop-color="#F3E6CC" />
                  <stop offset="1" stop-color="#C9B6FF" />
                </linearGradient>
              </defs>
              <path d="M32 4C34.6 22.6 41.4 29.4 60 32 41.4 34.6 34.6 41.4 32 60 29.4 41.4 22.6 34.6 4 32 22.6 29.4 29.4 22.6 32 4Z" fill="url(#auth-mark-fill)" />
            </svg>
          </span>
          <span class="auth-word">TELESCOPE</span>
        </div>
        <h1 class="auth-title">See the value together</h1>
        <a class="auth-intro auth-intro--desktop" :href="INTRO_URL">
          <span class="auth-intro-star" aria-hidden="true"></span>
          <span class="auth-intro-label">{{ INTRO_LABEL }}</span>
          <span aria-hidden="true">→</span>
        </a>
      </header>

      <div class="auth-panel">
        <section ref="card" class="auth-card">
          <form v-if="view === 'login'" class="auth-form" @submit.prevent="submit">
            <h2>로그인</h2>
            <p class="auth-sub">사번과 비밀번호를 입력하세요</p>
            <p v-if="notice" class="auth-ok" role="status">{{ notice }}</p>
            <!-- 사용 중 강퇴되어 로그아웃된 경우의 안내(#517) -->
            <p v-if="cv.authNotice && !err" class="auth-err" role="alert">{{ cv.authNotice }}</p>
            <label>사번<input v-model="id" autocomplete="username" placeholder="예: 1001" @input="err = ''; sky?.bump(0.12)" /></label>
            <label>비밀번호<input v-model="pw" type="password" autocomplete="current-password" placeholder="비밀번호" @input="err = ''" @focus="sky?.setLit(0.12)" @blur="calm" /></label>
            <p v-if="err" class="auth-err" role="alert">{{ err }}</p>
            <button class="auth-submit" :disabled="busy" @pointerenter="sky?.setLit(0.85)" @pointerleave="calm">{{ busy ? "로그인 중…" : "로그인" }}</button>
            <p v-if="SIGNUP_OPEN" class="auth-switch">계정이 없으신가요? <button type="button" @click="view = 'signup'; err = ''; notice = ''; cv.authNotice = ''">회원가입</button></p>
          </form>
          <SignupForm v-else @back="view = 'login'" @done="signedUp" />
        </section>
        <a class="auth-intro auth-intro--mobile" :href="INTRO_URL">
          <span class="auth-intro-star" aria-hidden="true"></span>
          <span class="auth-intro-label">{{ INTRO_LABEL }}</span>
          <span aria-hidden="true">→</span>
        </a>
      </div>
    </div>
    <!-- 소개 페이지와 같은 VAMOS × SK telecom 로고 -->
    <p class="auth-foot"><img :src="partnerLogo" alt="VAMOS × SK telecom" width="1200" height="182" /></p>
  </main>
</template>
