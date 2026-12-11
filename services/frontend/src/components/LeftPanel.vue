<script setup lang="ts">
// 캔버스 왼쪽 사이드바: 근거 데이터(캔버스에 올라간 자료) / 메모(카드 메모 · 메모 카드 · 선 메모). 헤더 아래 플로팅 버튼으로 열고 닫음
import { ref, computed } from "vue";
import { api, companyLabel, docTitle, KIND_LABEL, parseTableTitle, periodLabel, type Doc } from "../api";
import { toneStyle, useCanvas } from "../stores/canvas";
import CompanyTag from "./CompanyTag.vue";
import { summarySources } from "./summaryCard";
import { endFresh } from "./freshAi";
import { AI_GROUPS, GROUP_ORDER, openedGroups, openedIn, toggleGroup } from "./leftPanelGroups";

defineProps<{ infoOpen?: boolean }>();
const emit = defineEmits<{ focus: [id: string]; link: [id: string]; close: []; info: [] }>();
const cv = useCanvas();
/** 내 사람 색 = 내 도장 색(#737). 협업자에게 보이는 내 커서 · 아바타와 같은 색을 내 프로필에도 쓴다 */
const myTone = computed(() => cv.toneOf(cv.user!.id));
const view = ref<"layers" | "memos">("layers");
// 연 데이터 유형. 캔버스를 열 때마다 모두 접힌 채 시작하고(App.vue canvasId watch가 비움), 같은 캔버스에서 연 묶음은 사이드바를 닫았다 열어도 그대로 둔다(#620)
const opened = computed(() => openedIn(openedGroups.value, cv.canvasId));
function fold(g: string) { openedGroups.value = toggleGroup(openedGroups.value, cv.canvasId, g); }
// 데이터 성격(src): dart 공시 / ir·ar / news / internal / viz(비교·시각화·대시보드). 색은 style.css의 data-src
// 공시 원문·잠정실적 문서는 자료 검색과 같이 IR·AR 묶음에
const SRC_GROUP: Record<Doc["kind"], string> = { dart: "IR·AR", ir: "IR·AR", prelim: "IR·AR", ar: "IR·AR", news: "뉴스", internal: "사내 자료" };
const cardTitle = cv.cardTitle;
type Layer = { id: string; title: string; sub: string; co?: string; src: string; ai?: { kind: string; badge: string } };
const groups = computed(() => {
  const g: Record<string, Layer[]> = Object.fromEntries(GROUP_ORDER.map((k) => [k, []]));
  for (const c of cv.cards) {
    if (c.kind === "table") {
      let t: ReturnType<typeof api.tableInfo> | null = null;
      try { t = api.tableInfo(c.tableId); } catch { /* 원본 없음 또는 불러오는 중 */ }
      if (t) {
        g["공시 표"].push({ id: c.id, title: parseTableTitle(t.table_id, t.title, t.title_detail).name,
          sub: [t.basis, periodLabel(t.period), `${c.rows.length}행`].filter(Boolean).join(" · "), co: companyLabel(t.company), src: "dart" });
      } else {
        const st = api.tableStatus(c.tableId);
        const title = st === "loading" || st === "idle" ? "표 불러오는 중…" : st === "error" ? "조회 실패" : "원본 없음";
        g["공시 표"].push({ id: c.id, title, sub: c.tableId, src: "dart" });
      }
    }
    else if (c.kind === "doc") { const d = api.docs.get(c.docId); if (d) g[SRC_GROUP[d.kind]].push({ id: c.id, title: docTitle(d), sub: `${KIND_LABEL[d.kind]} · ${d.publisher} · ${d.date}`, co: d.company ? companyLabel(d.company) : undefined, src: d.kind }); }
    else if (c.kind === "compare" || c.kind === "chart") g["비교·시각화"].push({ id: c.id, title: "계정 대응 비교", sub: `표 ${c.sources.length}개`, src: "viz" });
    else if (c.kind === "dash") g["비교·시각화"].push({ id: c.id, title: cardTitle(c.id), sub: "대시보드", src: "viz" });
    else if (AI_GROUPS[c.kind]) g[AI_GROUPS[c.kind].group].push({ id: c.id, title: cardTitle(c.id), sub: `근거 ${summarySources(c.id, cv.cards, cv.links).length}장`, src: c.kind, ai: AI_GROUPS[c.kind] });
  }
  return Object.entries(g).filter(([, xs]) => xs.length);
});
// 메모 목록: 카드 메모, 메모 카드, 선 메모. 누르면 그 카드나 선으로 이동
const KIND = { card: "카드 메모", memo: "메모 카드", link: "연결 메모" } as const;
const notes = computed(() => cv.notes.map((n) => ({ ...n, label: KIND[n.kind] + (n.author ? ` · ${n.author}` : ""),
  go: () => (n.linkId ? emit("link", n.linkId) : emit("focus", n.cardId!)) })));
</script>

<template>
  <aside class="lp" aria-label="캔버스와 근거 데이터">
    <div class="lphead">
      <div class="lptabs tabs" role="tablist">
        <button role="tab" :aria-selected="view === 'layers'" @click="view = 'layers'">근거 카드</button>
        <button role="tab" :aria-selected="view === 'memos'" @click="view = 'memos'">메모 <small>{{ notes.length }}</small></button>
      </div>
    </div>

    <section v-if="view === 'memos'" key="memos" class="plist slidein">
      <p v-if="!notes.length" class="none">아직 메모가 없습니다. 카드 오른쪽 위 +로 메모 카드를 달거나, 선을 눌러 메모를 입력하세요.</p>
      <!-- 메모 목록: 사람 · 내용 · 연결 (종류 표시 · 노란 박스 없음) -->
      <button v-for="n in notes" :key="n.key" class="mi" @click="n.go()">
        <span class="av" :data-me="n.mine">{{ n.author ? n.author[0] : "·" }}</span>
        <span class="mt"><b>{{ n.author ?? "작성자 없음" }}</b><span class="tx">{{ n.text }}</span><small>{{ n.where }}</small></span></button>
    </section>

    <section v-else key="layers" class="layers slidein">
      <div v-for="[g, xs] in groups" :key="g" class="lg">
        <!-- 데이터 유형별로 접고 펴기 -->
        <h3><button class="gt" :aria-expanded="opened.has(g)" @click="fold(g)">
          <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M7 5l5 5-5 5" /></svg>{{ g === "비교·시각화" ? "비교" : g }} <small>{{ xs.length }}</small></button></h3>
        <button v-for="x in opened.has(g) ? xs : []" :key="x.id" class="ly" :class="{ on: cv.focus === x.id }" @click="endFresh(x.id); emit('focus', x.id)">
          <span class="dot" :data-src="x.src" /><span class="tt"><b>{{ x.title }}</b><small>{{ x.sub }}</small></span>
          <CompanyTag v-if="x.co" :company="x.co" size="sm" class="ly-co" />
          <span v-if="x.ai" class="kind ly-co" :data-kind="x.ai.kind">{{ x.ai.badge }}</span>
        </button>
      </div>
    </section>

    <div class="who"><span class="av tone" data-me="true" :style="toneStyle(myTone.color)" :title="`내 색 · 도장: ${myTone.name} ${myTone.characterName}`">{{ cv.user!.name[0] }}</span>
      <div><b>{{ cv.user!.name }}</b><small v-if="cv.user!.dept">{{ cv.user!.dept }}</small></div>
      <button class="ibtn" :aria-pressed="infoOpen" aria-label="캔버스 및 사용자 정보" title="캔버스 및 사용자 정보" @click="emit('info')">
        <svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="7.5" /><path d="M10 9v5M10 6.2v.1" /></svg>
      </button>
      <button class="lo" @click="cv.logout(true)">로그아웃</button></div>
  </aside>
</template>
