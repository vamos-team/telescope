<script setup lang="ts">
// 보고서 화면(#832, docs/ai/agent-report.md 5장 · 9장). 생성 한 번이 왼쪽 목록 한 줄이고, 묶음마다 탭 하나다.
// 진행 중 탭은 스켈레톤, 실패 탭은 작업의 실패 문구를 보인다. 본문 차례는 설계 5.1이다.
import { computed, ref, watch } from "vue";
import { DIRECTION_LABEL, OPINION_LABEL, priceText } from "./analystView";
import ReportBlocks from "./ReportBlocks.vue";
import SkeletonBlock from "./SkeletonBlock.vue";
import type { ReportOpinion, ReportSession, ReportSessionSummary } from "./report";
import { appendixLines, cardName, docOrder, evidenceMap, kindLabel, listLabel, opinionBars, opinionMessage, tabLabel, DIRECTION_ORDER, OPINION_ORDER } from "./reportView";
import { displayQuarter } from "../local/period";

// cardTitle: 캔버스의 카드 이름(스토어 cardTitle). 서버 이름표가 종류 이름뿐일 때 쓴다
const props = defineProps<{ session: ReportSession | null; sessions: ReportSessionSummary[]; loading?: boolean; error?: string; cardTitle?: (cardId: string) => string }>();
const emit = defineEmits<{ open: [reportId: string]; card: [cardId: string] }>();

const tab = ref(0);
const listOpen = ref(true);  // 목록 접기(좁은 화면에서는 본문 위에 뜨는 서랍, analysis.css .alist)
watch(() => props.session?.reportId, () => { tab.value = 0; });
const run = computed(() => props.session?.runs[tab.value] ?? null);
const doc = computed(() => run.value?.doc ?? null);
const evidence = computed(() => (doc.value ? evidenceMap(doc.value) : new Map<string, number>()));
const parts = computed(() => (doc.value ? docOrder(doc.value) : []));
const article = ref<HTMLElement | null>(null);

const day = (iso: string | undefined) => (iso ? iso.slice(0, 10) : "");
const time = (iso: string) => iso.replace("T", " ").slice(0, 16);
const running = (status: string) => status === "QUEUED" || status === "RUNNING";
/** 참고 의견 두 묶음(투자의견 · 목표가 방향). 라벨이 없는 쪽은 뺀다 */
const opinionGroups = (o: ReportOpinion) => [
  ...(o.opinion ? [{ title: "투자의견", pick: OPINION_LABEL[o.opinion.label], bars: opinionBars(o.opinion, OPINION_ORDER) }] : []),
  ...(o.targetDirection ? [{ title: "목표가 방향", pick: DIRECTION_LABEL[o.targetDirection.label], bars: opinionBars(o.targetDirection, DIRECTION_ORDER) }] : []),
];

function goTo(blockId: string) {
  article.value?.querySelector(`[data-block="${CSS.escape(blockId)}"]`)?.scrollIntoView({ behavior: "smooth", block: "center" });
}
</script>

<template>
  <div class="aview rview">
    <aside v-if="listOpen" class="alist" aria-label="보고서 목록">
      <div class="alh"><b>보고서 <small>{{ sessions.length }}</small></b>
        <button class="pclose" data-tip="목록 접기" aria-label="목록 접기" @click="listOpen = false"><svg viewBox="0 0 20 20" aria-hidden="true"><rect x="2.5" y="3.5" width="15" height="13" rx="2" /><path d="M7.5 3.5v13" /></svg></button></div>
      <p v-if="!sessions.length" class="none">아직 만든 보고서가 없습니다.</p>
      <button v-for="s in sessions" :key="s.reportId" type="button" class="ai rrow" :aria-current="s.reportId === session?.reportId ? 'true' : undefined"
        @click="emit('open', s.reportId)">
        <b>{{ s.runs.map(listLabel).join(" · ") }}</b>
        <small>{{ time(s.createdAt) }}<template v-if="s.runs.some((r) => running(r.status))"> · 만드는 중</template></small>
      </button>
      <p class="own">이 캔버스를 볼 수 있는 사람 모두가 보고서를 봅니다.</p>
    </aside>
    <button v-else class="float fl" data-tip="목록 보기" aria-label="목록 보기" @click="listOpen = true">
      <svg viewBox="0 0 20 20" aria-hidden="true"><rect x="2.5" y="3.5" width="15" height="13" rx="2" /><path d="M7.5 3.5v13" /></svg></button>

    <main class="abody" :class="{ folded: !listOpen }">
      <p v-if="error" class="rerr" role="alert">{{ error }}</p>
      <div v-if="!session && loading" class="rep"><SkeletonBlock :lines="6" /></div>
      <div v-else-if="!session" class="aempty">
        <h2>보고서를 만듭니다</h2>
        <p>캔버스 헤더의 [생성하기]를 누르면 메모와 이어진 카드 묶음마다 보고서 한 편을 만듭니다.</p>
      </div>

      <template v-else>
        <div class="rtabs" role="tablist" aria-label="묶음">
          <button v-for="(r, i) in session.runs" :key="r.runId" type="button" role="tab" :aria-selected="i === tab" :data-st="r.status" @click="tab = i">
            {{ tabLabel(r) }}<small v-if="running(r.status)">만드는 중</small>
          </button>
        </div>

        <div class="rep">
          <div v-if="run && running(run.status)" class="doc" aria-busy="true">
            <p class="cap">보고서를 쓰고 있어요. 묶음 자료를 읽고 숫자를 확인하느라 몇 분 걸릴 수 있어요.</p>
            <SkeletonBlock height="28px" width="70%" />
            <SkeletonBlock :lines="5" />
            <SkeletonBlock :lines="4" />
          </div>
          <div v-else-if="run && run.status === 'FAILED'" class="doc"><p class="rerr" role="alert">{{ run.errorMessage }}</p></div>

          <article v-else-if="doc" ref="article" class="doc rdoc">
            <div class="dtop">
              <h1>{{ doc.title }}</h1>
              <div class="meta"><span class="when">작성 일자 {{ day(session.createdAt) }} · 기준 분기 {{ displayQuarter(doc.quarter) }}</span></div>
              <ul v-if="doc.warnings.length" class="rwarn" role="note"><li v-for="(w, i) in doc.warnings" :key="i">{{ w }}</li></ul>
            </div>

            <template v-for="p in parts" :key="p.key">
              <section v-if="p.key === 'lead'" class="rlead">
                <h2>{{ p.title }}</h2>
                <ReportBlocks :blocks="[{ id: '_lead', type: 'text', text: doc.lead }]" :evidence="evidence" @ref="goTo" />
              </section>

              <template v-else-if="p.key === 'sections'">
                <section v-for="(s, si) in doc.sections" :key="si" class="rsec">
                  <h2>{{ si + 1 }}. {{ s.heading }}</h2>
                  <ReportBlocks :blocks="s.blocks" :evidence="evidence" :card-title="cardTitle" @ref="goTo" @card="emit('card', $event)" />
                </section>
              </template>

              <section v-else-if="p.key === 'opinions'" class="ropin" aria-label="참고 의견">
                <p v-if="doc.opinionsSkippedReason" class="none">{{ doc.opinionsSkippedReason }}</p>
                <div v-for="o in doc.opinions" :key="o.company" class="ropin-box" :data-st="o.status">
                  <div class="ropin-head"><span class="ropin-tag">참고</span><b>모델 기반 애널리스트 의견</b></div>
                  <p class="ropin-sub">{{ o.company }} · 기준 시점 {{ doc.asOfDate }}<template v-if="o.model"> · 예측모델 {{ o.model }}</template></p>
                  <p v-if="opinionMessage(o)" class="none">{{ opinionMessage(o) }}</p>
                  <template v-else>
                    <div v-for="g in opinionGroups(o)" :key="g.title" class="ropin-grp">
                      <p class="ropin-pick">{{ g.title }} <b>{{ g.pick }}</b></p>
                      <ul class="ropin-bars">
                        <li v-for="r in g.bars" :key="r.key" :class="{ picked: r.picked }">
                          <span class="ropin-lb">{{ r.label }}</span>
                          <span class="ropin-bar"><i :style="{ width: `${r.pct}%` }" /></span>
                          <span class="ropin-pct">{{ r.pct }}%</span>
                        </li>
                      </ul>
                    </div>
                    <dl class="ropin-facts">
                      <div v-if="o.currentPrice"><dt>현재 주가</dt><dd>{{ priceText(o.currentPrice) }}</dd></div>
                      <div v-if="o.agenda.length"><dt>쟁점</dt><dd>{{ o.agenda.join(" · ") }}</dd></div>
                      <div v-if="o.evidenceTypes.length"><dt>주로 본 근거</dt><dd>{{ o.evidenceTypes.join(" · ") }}</dd></div>
                      <div v-if="o.missingInputs.length"><dt>입력에 없던 것</dt><dd>{{ o.missingInputs.join(" · ") }}</dd></div>
                    </dl>
                  </template>
                  <p class="ropin-note">모델 추정이며 투자 권유가 아닙니다. 본문의 결론 근거로 쓰지 않고, 목표주가 금액은 싣지 않습니다.</p>
                </div>
              </section>

              <section v-else-if="p.key === 'aiCards'" class="rai">
                <h2>{{ p.title }}</h2>
                <div v-for="c in doc.aiCards" :key="c.cardId" class="rbox" :data-kind="c.kind">
                  <b>{{ c.kind === "summary" ? "AI 요약" : "참고 의견" }}</b>
                  <p>{{ c.text }}</p>
                  <button type="button" class="rcard" @click="emit('card', c.cardId)">카드 보기</button>
                </div>
              </section>

              <section v-else-if="p.key === 'notes'" class="rnotes">
                <h2>{{ p.title }}</h2>
                <ul><li v-for="(n, i) in doc.notes" :key="i">{{ n }}</li></ul>
              </section>

              <section v-else-if="p.key === 'appendix'" class="rappx">
                <h2>{{ p.title }}</h2>
                <p class="cap">본문에서 쓰지 않은 카드입니다. 에이전트의 글 없이 카드 내용만 싣습니다.</p>
                <div v-for="a in doc.appendix" :key="a.cardId" class="rbox">
                  <b>{{ cardName(a, cardTitle) }} <small>{{ kindLabel(a.kind) }}</small></b>
                  <ul><li v-for="(ln, i) in appendixLines(a)" :key="i">{{ ln }}</li></ul>
                  <button type="button" class="rcard" @click="emit('card', a.cardId)">카드 보기</button>
                </div>
              </section>

              <section v-else-if="p.key === 'basis'" class="rbasis">
                <h2>{{ p.title }}</h2>
                <div class="tbl"><table>
                  <thead><tr><th>카드</th><th>종류</th><th>본문에 씀</th></tr></thead>
                  <tbody><tr v-for="c in doc.basis" :key="c.cardId">
                    <td><button type="button" class="rlink" @click="emit('card', c.cardId)">{{ cardName(c, cardTitle) }}</button></td>
                    <td>{{ kindLabel(c.kind) }}</td><td>{{ c.usedInBody ? "✓" : "–" }}</td>
                  </tr></tbody>
                </table></div>
              </section>
            </template>
          </article>
        </div>
      </template>
    </main>
  </div>
</template>
