<script setup lang="ts">
// C02 튜토리얼(#243): 홈의 `튜토리얼`·`튜토리얼 보기`로 여는 가운데 창. 실제 화면 캡처 + 설명을 다음으로 넘겨 봄.
// 닫기는 ✕ · 건너뛰기 · 시작하기 · Esc. ←/→로 이동. 자동으로 뜨지 않고, 본 기록도 남기지 않음.
// 캡처는 local 모드 · 라이트 · 1440×900에서 예시 데이터로 찍음. 강조 상자(hl)는 [x, y, 폭, 높이]를 화면 대비 %로 적어 이미지 위에 얹음
// (화면이 바뀌면 캡처만 다시 찍고, 강조 위치가 달라졌으면 숫자를 고친다)
// 관리자(#1030)에게는 적재 관리 · AI 설정 단계를 뒤에 더 보여 준다. 이 단계는 움직이는 GIF이고, 그 단계를 열 때 처음 받는다
import { computed, onMounted, onUnmounted, ref } from "vue";
import home from "../assets/tutorial/home.webp";
import canvas from "../assets/tutorial/canvas.webp";
import search from "../assets/tutorial/search.webp";
import analysis from "../assets/tutorial/analysis.webp";
import ingest from "../assets/tutorial/ingest.gif";
import aiSettings from "../assets/tutorial/ai-settings.gif";

type Box = [number, number, number, number];
const props = defineProps<{ admin?: boolean }>();
const emit = defineEmits<{ close: [] }>();
type Step = { t: string; d: string; img?: string; hl?: Box[] };
const BASE: Step[] = [
  { t: "Telescope에 오신 것을 환영합니다", d: "페이지 하나는 캔버스와 분석으로 이루어집니다. 홈에서 페이지를 고르고, 캔버스에서 공시 · IR · 리포트 · 뉴스 근거를 모으고, 분석에서 AI로 점검합니다." },
  { t: "홈", img: home, hl: [[0.4, 7.6, 17.5, 13.4], [90.8, 8.8, 7.5, 5]], d: "내가 볼 수 있는 페이지가 모두 모입니다. ① 왼쪽 메뉴에서 최근 · 내가 만든 · 공유받은 페이지로 나눠 보고, ② + 새 페이지에서 이름 · 기준 시점 · 함께할 사람을 정해 시작합니다." },
  { t: "캔버스", img: canvas, hl: [[18.6, 7, 81, 92.6]], d: "① 캔버스에 근거 카드를 자유롭게 배치하고 선으로 이어 관계를 표시합니다. 왼쪽에는 캔버스에 올린 근거 데이터와 메모가 모이고, 초대한 사람과 함께 편집합니다." },
  { t: "자료 검색", img: search, hl: [[50.2, 7, 49.4, 92.6]], d: "① 오른쪽 사이드바의 둘러보기(회사 재무 · 연간 인사이트)와 공시·뉴스(재무제표 · 보고서 · IR · 뉴스)를 보고, 아래 통합 검색으로 찾은 자료를 캔버스로 끌어 놓습니다. 가진 파일은 + 데이터 입력으로 올립니다." },
  { t: "분석", img: analysis, hl: [[84.4, 1, 11.5, 4.6], [36.6, 9.6, 39.3, 6.6]], d: "① 헤더의 [캔버스 | 분석]으로 넘어가 분석하기를 누르면 AI가 근거를 검토합니다. ② 검토 → 질문(애널리스트 질문 예측) → 평가 순서로 진행하며, 기준 시점 이전 자료만 씁니다." },
];
const ADMIN: Step[] = [
  { t: "적재 관리 (관리자)", img: ingest, d: "왼쪽 메뉴의 대상 회사에서 공시 · IR · 뉴스를 모을 회사와 뉴스 검색어를 정하고, 적재 관리에서 지금 적재로 재무 데이터를 바로 쌓습니다. 매일 03시 예약 적재도 돌고, 실행마다 결과와 중단 사유가 남습니다." },
  { t: "AI 설정 (관리자)", img: aiSettings, d: "AI 설정에서 LLM 제공자 · 기본 모델 · 기능별 모델과 API 키를 정하고, 저장 전에 연결 확인으로 시험합니다. 키를 등록하거나 제공자를 바꿀 때는 비밀번호를 다시 묻고, 바꾼 내역은 변경 이력에 남습니다." },
];
const STEPS = computed(() => (props.admin ? [...BASE, ...ADMIN] : BASE));
const FLOW = [{ t: "홈", d: "페이지 고르기 · 만들기" }, { t: "캔버스", d: "근거 모으기 · 연결" }, { t: "분석", d: "AI 검토 · 질문 · 평가" }];
const i = ref(0), nextBtn = ref<HTMLButtonElement>();
const last = computed(() => STEPS.value.length - 1);
/** 번호 자리: 큰 상자는 안쪽 왼쪽 위, 작은 상자는 바깥 왼쪽(화면 왼쪽 끝이면 바깥 오른쪽). 작은 상자 안 글자를 가리지 않게 */
const side = (b: Box) => (b[2] > 30 ? "in" : b[0] < 4 ? "r" : "");
const pos = (b: Box) => ({ left: `${b[0]}%`, top: `${b[1]}%`, width: `${b[2]}%`, height: `${b[3]}%` });

function go(n: number) { i.value = Math.max(0, Math.min(last.value, n)); nextBtn.value?.focus(); }
const next = () => (i.value === last.value ? emit("close") : go(i.value + 1));
function key(e: KeyboardEvent) {
  if (e.key === "Escape") emit("close");
  else if (e.key === "ArrowRight") go(i.value + 1);
  else if (e.key === "ArrowLeft") go(i.value - 1);
}
onMounted(() => { window.addEventListener("keydown", key); nextBtn.value?.focus(); });
onUnmounted(() => window.removeEventListener("keydown", key));
</script>

<template>
  <div class="scrim share-scrim">
    <section class="share tut" role="dialog" aria-modal="true" aria-labelledby="tut-t">
      <header><small>{{ i + 1 }} / {{ STEPS.length }}</small><button type="button" class="x" aria-label="튜토리얼 닫기" @click="emit('close')">✕</button></header>

      <div v-if="STEPS[i].img" class="tm">
        <img :key="STEPS[i].img" :src="STEPS[i].img" :alt="`${STEPS[i].t} 화면`" decoding="async" />
        <!-- 강조 상자는 선만(채우기 없음). 번호는 설명의 ①②와 같은 순서 -->
        <span v-for="(b, n) in STEPS[i].hl" :key="n" class="tm-hl" :class="side(b)" :style="pos(b)" aria-hidden="true"><i>{{ n + 1 }}</i></span>
      </div>
      <ol v-else class="tm-flow">
        <li v-for="f in FLOW" :key="f.t"><b>{{ f.t }}</b><small>{{ f.d }}</small></li>
      </ol>

      <h2 id="tut-t">{{ STEPS[i].t }}</h2>
      <p class="tut-d">{{ STEPS[i].d }}</p>

      <footer>
        <button v-if="i < last" type="button" class="skip" @click="emit('close')">건너뛰기</button>
        <ol class="dots" aria-label="튜토리얼 단계">
          <li v-for="(s, n) in STEPS" :key="s.t"><button type="button" :aria-label="`${n + 1}단계 ${s.t}`" :aria-current="n === i ? 'step' : undefined" @click="go(n)" /></li>
        </ol>
        <button v-if="i > 0" type="button" class="line" @click="go(i - 1)">이전</button>
        <button ref="nextBtn" type="button" class="primary" @click="next">{{ i === last ? "시작하기" : "다음" }}</button>
      </footer>
    </section>
  </div>
</template>
