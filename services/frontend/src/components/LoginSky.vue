<script setup lang="ts">
// 로그인 화면 뒤의 우주(#680): 반짝이는 배경 별 + 스텔라가 변한 빛나는 별 하나.
// 소개 페이지(telescope-introduce)의 로그인 연출은 화면 위 가운데에 이 별을 남기고 끝난다.
// 여기서는 그 자리에서 한 번 반짝인 뒤 TELESCOPE 로고의 별 자리(anchor)로 날아가 로고가 된다(landed 알림).
// 도착한 뒤에는 로고 뒤에 옅은 빛으로만 남아 숨 쉬고, 입력에 따라 밝기가 조금 바뀐다.
// 별 그림은 소개 페이지 STELLA 별 셰이더와 같은 식으로 미리 그린 두 장(평소 · 빛날 때)을 섞는다.
// 배경에서는 가끔 별 하나가 십자 빛으로 반짝이고(glint), 이따금 별똥별이 지나간다(meteor).
// 캔버스 하나에 그리고, 언마운트 때 그리기와 이벤트를 모두 정리한다
import { onBeforeUnmount, onMounted, ref } from "vue";
import calmSrc from "../assets/ai/stella-star-calm.png";
import litSrc from "../assets/ai/stella-star.png";

const props = defineProps<{ anchor: HTMLElement | null }>();
const emit = defineEmits<{ landed: [] }>();
const canvas = ref<HTMLCanvasElement | null>(null);

const REDUCE = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
const SPARKLE_MS = 900;

interface Dust { x: number; y: number; r: number; p: number; s: number; c: string }
/** phase: sparkle(제자리 반짝임) → fly(로고 자리로) → landed(로고 뒤 옅은 빛) */
const st = { phase: "sparkle" as "sparkle" | "fly" | "landed", x: 0, y: 0, size: 300, sizeT: 300, alpha: 1, alphaT: 1, lit: 1, litT: 1, flare: 1.4 };
let W = 0, H = 0, dpr = 1, dust: Dust[] = [], raf = 0, t0 = 0;

/** 배경 이벤트. 시각은 performance.now() 기준 ms */
interface Glint { x: number; y: number; size: number; born: number; life: number; c: string }
interface Meteor { x: number; y: number; vx: number; vy: number; len: number; born: number; life: number }
const glints: Glint[] = [], meteors: Meteor[] = [];
let nextGlint = 0, nextMeteor = 0;
const rand = (a: number, b: number) => a + Math.random() * (b - a);

/** 별 하나가 잠깐 십자 빛으로 반짝인다 */
function spawnGlint(now: number) {
  const s = dust[Math.floor(Math.random() * dust.length)];
  if (!s) return;
  glints.push({ x: s.x, y: s.y, size: rand(7, 15), born: now, life: rand(1100, 1700), c: s.c });
}

/** 화면 위쪽에서 비스듬히 떨어지는 별똥별 하나 */
function spawnMeteor(now: number) {
  const dir = Math.random() < 0.5 ? -1 : 1;
  const ang = rand(0.42, 0.62); // 수평에서 아래로 약 24~36도
  const speed = rand(0.75, 1.05) * Math.max(W, 900) / 1000; // px/ms
  meteors.push({
    x: dir > 0 ? rand(-0.05, 0.55) * W : rand(0.45, 1.05) * W,
    y: rand(0.02, 0.35) * H,
    vx: Math.cos(ang) * speed * dir, vy: Math.sin(ang) * speed,
    len: rand(140, 240), born: now, life: rand(700, 1000),
  });
}

function drawEvents(g: CanvasRenderingContext2D, now: number) {
  if (now > nextGlint) { spawnGlint(now); nextGlint = now + rand(500, 1400); }
  if (now > nextMeteor) { if (nextMeteor) spawnMeteor(now); nextMeteor = now + rand(5000, 11000); }
  g.globalCompositeOperation = "lighter";
  for (let i = glints.length - 1; i >= 0; i--) {
    const e = glints[i];
    const u = (now - e.born) / e.life;
    if (u >= 1) { glints.splice(i, 1); continue; }
    const a = Math.sin(u * Math.PI) ** 2, r = e.size * (0.6 + 0.4 * a);
    const halo = g.createRadialGradient(e.x, e.y, 0, e.x, e.y, r * 0.55);
    halo.addColorStop(0, e.c); halo.addColorStop(1, "rgba(255,255,255,0)");
    g.globalAlpha = a * 0.4; g.fillStyle = halo;
    g.beginPath(); g.arc(e.x, e.y, r * 0.55, 0, 6.283); g.fill();
    // 가운데에서 끝으로 갈수록 가늘고 옅어지는 십자 빛
    g.globalAlpha = a; g.lineWidth = 1; g.lineCap = "round";
    for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
      const ray = g.createLinearGradient(e.x, e.y, e.x + dx * r, e.y + dy * r);
      ray.addColorStop(0, "rgba(255,255,255,.95)"); ray.addColorStop(1, "rgba(255,255,255,0)");
      g.strokeStyle = ray;
      g.beginPath(); g.moveTo(e.x, e.y); g.lineTo(e.x + dx * r, e.y + dy * r); g.stroke();
    }
    g.fillStyle = "#fff"; g.beginPath(); g.arc(e.x, e.y, 1.1, 0, 6.283); g.fill();
  }
  for (let i = meteors.length - 1; i >= 0; i--) {
    const m = meteors[i];
    const dt = now - m.born, u = dt / m.life;
    if (u >= 1) { meteors.splice(i, 1); continue; }
    const hx = m.x + m.vx * dt, hy = m.y + m.vy * dt;
    const k = m.len / Math.hypot(m.vx, m.vy);
    const tx = hx - m.vx * k * Math.min(1, u * 4), ty = hy - m.vy * k * Math.min(1, u * 4);
    const a = Math.min(1, u * 6) * (1 - u) ** 1.5;
    const tail = g.createLinearGradient(hx, hy, tx, ty);
    tail.addColorStop(0, "rgba(255,246,232,.95)"); tail.addColorStop(0.25, "rgba(220,210,255,.45)"); tail.addColorStop(1, "rgba(200,190,255,0)");
    g.globalAlpha = a; g.strokeStyle = tail; g.lineWidth = 1.4; g.lineCap = "round";
    g.beginPath(); g.moveTo(hx, hy); g.lineTo(tx, ty); g.stroke();
    g.fillStyle = "rgba(255,248,236,1)";
    g.beginPath(); g.arc(hx, hy, 1.3, 0, 6.283); g.fill();
  }
  g.globalAlpha = 1; g.globalCompositeOperation = "source-over";
}
const calm = new Image(), lit = new Image();
calm.src = calmSrc; lit.src = litSrc;

function target() {
  const el = props.anchor;
  if (!el) return { x: W / 2, y: H * 0.2, w: 26 };
  const r = el.getBoundingClientRect();
  return { x: r.left + r.width / 2, y: r.top + r.height / 2, w: r.width };
}

function resize() {
  const c = canvas.value;
  if (!c) return;
  W = innerWidth; H = innerHeight; dpr = Math.min(2, devicePixelRatio || 1);
  c.width = W * dpr; c.height = H * dpr;
  dust = Array.from({ length: Math.round((W * H) / 5200) }, () => {
    const h = Math.random();
    return { x: Math.random() * W, y: Math.random() * H * 0.88, r: Math.random() < 0.06 ? 1.1 : 0.3 + Math.random() * 0.55,
      p: Math.random() * 6.28, s: 0.4 + Math.random() * 1.2, c: h < 0.1 ? "#ffe9c8" : h < 0.22 ? "#cfd8ff" : "#fff" };
  });
  if (st.phase === "sparkle") st.size = st.sizeT = Math.min(380, Math.max(240, W * 0.22));
}

function land() {
  st.phase = "landed";
  st.alphaT = 0.32; // 로고 뒤에 옅은 빛만 남긴다
  st.litT = 0.4;
  emit("landed");
}

function draw(now: number) {
  const c = canvas.value, g = c?.getContext("2d");
  if (!c || !g) return;
  const t = now / 1000;
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, W, H);
  for (const s of dust) {
    g.globalAlpha = 0.25 + 0.6 * (REDUCE ? 0.7 : Math.sin(t * s.s + s.p) * 0.5 + 0.5);
    g.fillStyle = s.c;
    g.beginPath(); g.arc(s.x, s.y, s.r, 0, 6.283); g.fill();
  }
  if (!REDUCE) drawEvents(g, now);

  const p = target();
  if (st.phase === "sparkle") {
    // 제자리에서 두 번 반짝인다
    const u = (now - t0) / SPARKLE_MS;
    if (u < 1) st.flare = Math.max(st.flare * 0.96, 0.55 * Math.max(0, Math.sin(u * Math.PI * 2)) ** 2);
    else { st.phase = "fly"; st.sizeT = p.w * 6; }
  } else {
    // 로고 자리로 날아가며 작아진다. 도착한 뒤에도 배치가 바뀌면(회원가입 등) 따라간다
    const k = st.phase === "fly" ? 0.085 : 0.2;
    st.x += (p.x - st.x) * k; st.y += (p.y - st.y) * k;
    if (st.phase === "fly" && Math.hypot(p.x - st.x, p.y - st.y) < 1.5) land();
  }
  st.size += (st.sizeT - st.size) * 0.08;
  st.alpha += (st.alphaT - st.alpha) * 0.06;
  st.lit += (st.litT - st.lit) * 0.045; st.flare *= 0.95;

  const breathe = REDUCE ? 1 : 1 + 0.04 * Math.sin(t * 1.1) + 0.015 * Math.sin(t * 2.9 + 1);
  const sz = st.size * breathe * (1 + st.flare * 0.8), a = Math.min(1, Math.max(0, st.lit));
  g.globalCompositeOperation = "lighter";
  g.globalAlpha = st.alpha * (1 - a); g.drawImage(calm, st.x - sz / 2, st.y - sz / 2, sz, sz);
  g.globalAlpha = st.alpha * a; g.drawImage(lit, st.x - sz / 2, st.y - sz / 2, sz, sz);
  g.globalAlpha = 1; g.globalCompositeOperation = "source-over";
  raf = requestAnimationFrame(draw);
}

onMounted(() => {
  resize();
  // 소개 페이지 연출이 끝난 자리(화면 위 가운데)에서 환하게 시작
  st.x = W / 2; st.y = H * 0.26; t0 = performance.now();
  if (REDUCE) {
    const p = target(); st.x = p.x; st.y = p.y; st.size = st.sizeT = p.w * 6; st.flare = 0; st.alpha = 0.32; land();
  }
  addEventListener("resize", resize);
  raf = requestAnimationFrame(draw);
});

onBeforeUnmount(() => {
  cancelAnimationFrame(raf);
  removeEventListener("resize", resize);
});

defineExpose({
  /** 로고 뒤 빛의 밝기 목표(0 조용히 ~ 1 환하게) */
  setLit(v: number) { st.litT = v; if (st.phase === "landed") st.alphaT = 0.2 + v * 0.35; },
  /** 순간 반짝임 */
  bump(v: number) { st.flare = Math.max(st.flare, v); },
  /** 로그인 실패: 잠깐 꺼졌다가 돌아온다 */
  dim() { st.lit = 0.05; st.alpha = Math.min(st.alpha, 0.08); },
});
</script>

<template>
  <div class="auth-sky" aria-hidden="true">
    <div class="auth-nebula" />
    <div class="auth-horizon" />
    <canvas ref="canvas" />
  </div>
</template>
