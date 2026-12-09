<script setup lang="ts">
// 로그인 화면 뒤의 우주(#680): 반짝이는 배경 별 + 스텔라가 변한 빛나는 별 하나.
// 소개 페이지(telescope-introduce)의 로그인 연출은 화면 위 가운데에 이 별을 남기고 끝난다. 여기서 그 자리에서 시작해 카드 위로 옮겨 머문다.
// 별 그림은 소개 페이지 STELLA 별 셰이더와 같은 식으로 미리 그린 두 장(평소·빛날 때)을 섞어 그린다.
// 캔버스 하나에 그리고, 화면을 벗어나면(언마운트) 그리기·이벤트를 모두 정리한다
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import calmSrc from "../assets/ai/stella-star-calm.png";
import litSrc from "../assets/ai/stella-star.png";

const props = defineProps<{ card: HTMLElement | null }>();
const canvas = ref<HTMLCanvasElement | null>(null);

const REDUCE = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
// 카드 기준 쉬는 자리: [카드 가로 비율, 카드 위로 띄우는 정도]
const SPOTS: [number, number][] = [[0.8, 0.62], [0.24, 0.7], [0.56, 0.86]];

interface Dust { x: number; y: number; r: number; p: number; s: number; c: string }
const st = { x: 0, y: 0, tx: 0, ty: 0, size: 300, lit: 1, litT: 0.35, flare: 1.4, gliding: false };
let W = 0, H = 0, dpr = 1, dust: Dust[] = [], spot = 0, nextMove = 0, raf = 0, started = false;
let pointer: { x: number; y: number } | null = null;
const trail: { x: number; y: number; s: number; a: number }[] = [];
const calm = new Image(), lit = new Image();
calm.src = calmSrc; lit.src = litSrc;

function homeOf(k: number) {
  const el = props.card;
  if (!el) return { x: W * 0.62, y: H * 0.18 };
  const r = el.getBoundingClientRect();
  const gap = Math.max(48, Math.min(120, r.top * 0.62));
  return { x: r.left + r.width * SPOTS[k][0], y: r.top - gap * SPOTS[k][1] };
}

function resize() {
  const c = canvas.value;
  if (!c) return;
  W = innerWidth; H = innerHeight; dpr = Math.min(2, devicePixelRatio || 1);
  c.width = W * dpr; c.height = H * dpr;
  dust = Array.from({ length: Math.round((W * H) / 4200) }, () => {
    const h = Math.random();
    return { x: Math.random() * W, y: Math.random() * H * 0.9, r: Math.random() < 0.07 ? 1.2 : 0.35 + Math.random() * 0.6,
      p: Math.random() * 6.28, s: 0.5 + Math.random() * 1.4, c: h < 0.12 ? "#ffe9c8" : h < 0.26 ? "#cfd8ff" : "#fff" };
  });
  st.size = Math.min(380, Math.max(240, W * 0.22));
  if (started) { const h = homeOf(spot); st.tx = h.x; st.ty = h.y; }
}

function draw(now: number) {
  const c = canvas.value, g = c?.getContext("2d");
  if (!c || !g) return;
  const t = now / 1000;
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, W, H);
  for (const s of dust) {
    g.globalAlpha = 0.28 + 0.72 * (REDUCE ? 0.7 : Math.sin(t * s.s + s.p) * 0.5 + 0.5);
    g.fillStyle = s.c;
    g.beginPath(); g.arc(s.x, s.y, s.r, 0, 6.283); g.fill();
  }
  g.globalCompositeOperation = "lighter";
  for (let i = trail.length - 1; i >= 0; i--) {
    const p = trail[i]; p.a -= 0.02;
    if (p.a <= 0) { trail.splice(i, 1); continue; }
    g.globalAlpha = p.a * 0.35; g.drawImage(calm, p.x - p.s / 2, p.y - p.s / 2, p.s, p.s);
  }
  const k = st.gliding ? 0.035 : 0.08, ox = st.x, oy = st.y;
  st.x += (st.tx - st.x) * k; st.y += (st.ty - st.y) * k;
  if (st.gliding) {
    if (Math.hypot(st.x - ox, st.y - oy) > 0.6) trail.push({ x: st.x, y: st.y, s: st.size * 0.3, a: 0.6 });
    if (Math.hypot(st.tx - st.x, st.ty - st.y) < 1) st.gliding = false;
  }
  st.lit += (st.litT - st.lit) * 0.045; st.flare *= 0.95;
  const breathe = REDUCE ? 1 : 1 + 0.045 * Math.sin(t * 1.25) + 0.02 * Math.sin(t * 3.3 + 1);
  const px = pointer ? (pointer.x - st.x) * 0.01 : 0, py = pointer ? (pointer.y - st.y) * 0.01 : 0;
  const cx = st.x + (REDUCE ? 0 : Math.sin(t * 0.6) * 3) + px, cy = st.y + (REDUCE ? 0 : Math.sin(t * 0.8 + 1) * 2.5) + py;
  const sz = st.size * breathe * (1 + st.flare * 0.8), a = Math.min(1, Math.max(0, st.lit));
  g.globalAlpha = 1 - a; g.drawImage(calm, cx - sz / 2, cy - sz / 2, sz, sz);
  g.globalAlpha = a; g.drawImage(lit, cx - sz / 2, cy - sz / 2, sz, sz);
  g.globalAlpha = 1; g.globalCompositeOperation = "source-over";
  // 별빛이 카드 윗변 어디에 닿는지 카드에 알려 준다
  const el = props.card;
  if (el) {
    const r = el.getBoundingClientRect();
    el.style.setProperty("--lx", `${Math.max(8, Math.min(92, ((cx - r.left) / r.width) * 100)).toFixed(1)}%`);
    el.style.setProperty("--lit", Math.min(1, 0.4 + st.lit * 0.5 + st.flare * 0.4).toFixed(3));
  }
  // 가끔 다른 자리로 천천히 옮겨 간다
  if (!REDUCE && started && !st.gliding && now > nextMove) {
    spot = (spot + 1 + Math.floor(Math.random() * (SPOTS.length - 1))) % SPOTS.length;
    const h = homeOf(spot); st.tx = h.x; st.ty = h.y; st.gliding = true;
    nextMove = now + 11000 + Math.random() * 7000;
  }
  raf = requestAnimationFrame(draw);
}

const onPointer = (e: PointerEvent) => { pointer = { x: e.clientX, y: e.clientY }; };
let ro: ResizeObserver | null = null;
let settle = 0;

onMounted(() => {
  resize();
  // 소개 페이지 연출이 끝난 자리(화면 위 가운데)에서 시작
  st.x = st.tx = W / 2; st.y = st.ty = H * 0.26;
  settle = window.setTimeout(() => {
    started = true;
    const h = homeOf(spot); st.tx = h.x; st.ty = h.y; st.gliding = true; st.litT = 0.35;
    nextMove = performance.now() + 9000;
  }, REDUCE ? 0 : 650);
  addEventListener("resize", resize);
  addEventListener("pointermove", onPointer, { passive: true });
  // 회원가입처럼 카드 높이가 바뀌면 쉬는 자리를 다시 잡는다(카드는 첫 렌더 뒤에 들어온다)
  if ("ResizeObserver" in window) {
    ro = new ResizeObserver(() => started && resize());
    watch(() => props.card, (el, old) => { if (old) ro?.unobserve(old); if (el) ro?.observe(el); }, { immediate: true });
  }
  raf = requestAnimationFrame(draw);
});

onBeforeUnmount(() => {
  cancelAnimationFrame(raf);
  clearTimeout(settle);
  removeEventListener("resize", resize);
  removeEventListener("pointermove", onPointer);
  ro?.disconnect();
});

defineExpose({
  /** 별 밝기 목표(0 조용히 ~ 1 환하게) */
  setLit(v: number) { st.litT = v; },
  /** 순간 반짝임 */
  bump(v: number) { st.flare = Math.max(st.flare, v); },
  /** 로그인 실패: 잠깐 꺼졌다가 돌아온다 */
  dim() { st.lit = 0.05; },
});
</script>

<template>
  <div class="auth-sky" aria-hidden="true">
    <div class="auth-nebula" />
    <div class="auth-horizon" />
    <canvas ref="canvas" />
  </div>
</template>
