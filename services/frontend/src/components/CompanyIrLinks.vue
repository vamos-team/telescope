<script setup lang="ts">
// 회사 하나의 분기별 IR 링크 창(C04, 관리자, #916): 목록을 보고 추가 · 수정 · 지우기를 한다. 규약은 backend api-spec 6.0.
import { computed, nextTick, onMounted, ref } from "vue";
import { isImeKey } from "./ime";
import { createIrLink, deleteIrLink, fetchIrLinks, updateIrLink, type AdminCompany, type IrLink } from "../sync/http";
import { SyncError } from "../sync/outbox";
import { companyMessage } from "./companyRows";
import { formatJoined } from "./memberRows";
import { IR_GUIDE, IR_NEXT_SYNC, IR_OFF, IR_RETRY, irDeleteConfirm, irFailText, irFormError, irStatus, putIrLink, toIrForm, toIrPatch, toNewIrLink, type IrLinkForm } from "./irLinkRows";
import NoticeBanner from "./NoticeBanner.vue";

const props = defineProps<{ company: AdminCompany }>();
const emit = defineEmits<{ close: [] }>();

/** 받기 전이나 실패면 null. 이때는 입력 칸을 보이지 않는다(이미 있는 분기를 알 수 없음) */
const links = ref<IrLink[] | null>(null);
const loading = ref(false), busy = ref(false), err = ref(""), done = ref("");
/** 고치는 링크. 없으면 추가 */
const target = ref<IrLink | null>(null);
const form = ref<IrLinkForm>(toIrForm());
/** 수정하는 동안 맡아 두는, 추가하려고 쓰던 값 */
let draft: IrLinkForm = toIrForm();
const anyFailed = computed(() => !!links.value?.some((l) => l.lastStatus === "FAILED"));
const box = ref<HTMLElement>(), periodInput = ref<HTMLInputElement>(), urlInput = ref<HTMLInputElement>();

async function load() {
  if (loading.value) return;
  loading.value = true; err.value = "";
  try { links.value = await fetchIrLinks(props.company.corpCode); } catch (e) { links.value = null; err.value = companyMessage(e); } finally { loading.value = false; }
}

function close() { if (!busy.value) emit("close"); }
function edit(l: IrLink) {
  if (!target.value) draft = form.value;
  target.value = l; form.value = toIrForm(l); err.value = ""; done.value = "";
  void nextTick(() => urlInput.value?.focus());
}
function cancelEdit() { target.value = null; form.value = draft; err.value = ""; focusForm(); }
function focusForm() { void nextTick(() => (periodInput.value ?? box.value)?.focus()); }

/** 실패 처리. 다른 관리자가 먼저 추가했거나(C004) 지웠으면(C002) 목록이 낡은 것이므로 다시 받는다. 입력은 지키고 오류 문구도 남긴다 */
async function failed(e: unknown) {
  const message = companyMessage(e);
  if (e instanceof SyncError && (e.code === "C002" || e.code === "C004")) {
    await load();
    if (target.value && links.value && !links.value.some((l) => l.fiscalPeriod === target.value!.fiscalPeriod)) { target.value = null; form.value = draft; }
  }
  err.value = message;
  void nextTick(() => box.value?.focus());
}

async function save() {
  if (busy.value || !links.value) return;
  const t = target.value;
  done.value = ""; err.value = irFormError(form.value, !t, links.value);
  if (err.value) return;
  const patch = t ? toIrPatch(t, form.value) : null;
  if (t && !patch) { cancelEdit(); return; }
  busy.value = true;
  try {
    const l = t ? await updateIrLink(props.company.corpCode, t.fiscalPeriod, patch!) : await createIrLink(props.company.corpCode, toNewIrLink(form.value));
    links.value = putIrLink(links.value, l);
    done.value = `${l.fiscalPeriod} IR 링크를 ${t ? "수정" : "추가"}했습니다. ${props.company.enabled ? IR_NEXT_SYNC : IR_OFF}`;
    target.value = null; form.value = t ? draft : toIrForm();
    focusForm();
  } catch (e) { await failed(e); } finally { busy.value = false; }
}

async function remove(l: IrLink) {
  if (busy.value || !confirm(irDeleteConfirm(props.company.shortName, l))) return;
  busy.value = true; err.value = ""; done.value = "";
  try {
    await deleteIrLink(props.company.corpCode, l.fiscalPeriod);
    links.value = links.value!.filter((x) => x.fiscalPeriod !== l.fiscalPeriod);
    if (target.value?.fiscalPeriod === l.fiscalPeriod) { target.value = null; form.value = draft; }
    done.value = `${l.fiscalPeriod} IR 링크를 지웠습니다. 이미 받은 자료는 남습니다.`;
    void nextTick(() => box.value?.focus());
  } catch (e) { await failed(e); } finally { busy.value = false; }
}

onMounted(() => { box.value?.focus(); void load(); });
</script>

<template>
  <div class="scrim share-scrim" @keydown.esc="isImeKey($event) || close()">
    <div ref="box" class="share newcv co-form co-ir" role="dialog" aria-modal="true" aria-labelledby="co-ir-title" tabindex="-1">
      <header><h2 id="co-ir-title">{{ company.shortName }} IR 링크</h2>
        <button type="button" class="x" aria-label="닫기" :disabled="busy" @click="close">✕</button></header>
      <NoticeBanner tone="info">{{ IR_GUIDE }} 넣은 링크는 {{ IR_NEXT_SYNC }}</NoticeBanner>
      <NoticeBanner v-if="!company.enabled" tone="warn">{{ IR_OFF }}</NoticeBanner>
      <NoticeBanner v-else-if="anyFailed" tone="warn">{{ IR_RETRY }}</NoticeBanner>
      <p v-if="loading && !links" class="none" role="status">불러오는 중…</p>
      <p v-else-if="links && !links.length" class="none">등록한 IR 링크가 없습니다.</p>
      <table v-else-if="links">
        <thead><tr><th>분기</th><th>PDF 주소</th><th>발표일</th><th>상태</th><th><span class="sr">처리</span></th></tr></thead>
        <tbody>
          <template v-for="l in links" :key="l.fiscalPeriod">
          <tr :aria-current="target?.fiscalPeriod === l.fiscalPeriod || undefined">
            <td><b>{{ l.fiscalPeriod }}</b></td>
            <td class="co-url"><a :href="l.url" :title="l.url" target="_blank" rel="noopener noreferrer">{{ l.url }}</a></td>
            <td>{{ l.publishedDate }}</td>
            <td><span class="badge" :data-tone="irStatus(l).tone">{{ irStatus(l).label }}</span>
              <small v-if="l.lastTriedAt">{{ formatJoined(l.lastTriedAt) }} 확인</small></td>
            <td><div class="acts">
              <button type="button" class="ghost" :disabled="busy" :aria-label="`${l.fiscalPeriod} 수정`" @click="edit(l)">수정</button>
              <button type="button" class="danger" :disabled="busy" :aria-label="`${l.fiscalPeriod} 지우기`" @click="remove(l)">지우기</button>
            </div></td>
          </tr>
          <tr v-if="l.lastStatus === 'FAILED'" class="co-ir-fail"><td colspan="5">{{ irFailText(l.lastReason) }}</td></tr>
          </template>
        </tbody>
      </table>
      <NoticeBanner v-if="done" tone="info">{{ done }}</NoticeBanner>
      <NoticeBanner v-if="err" tone="error">{{ err }}<template v-if="!links" #actions><button type="button" class="nb-close" :disabled="loading" @click="load">다시 시도</button></template></NoticeBanner>
      <form v-if="links" novalidate @submit.prevent="save">
        <h3>{{ target ? `${target.fiscalPeriod} 링크 수정` : "링크 추가" }}</h3>
        <div class="co-ir-row">
          <label v-if="!target" class="fld">분기<input ref="periodInput" v-model="form.fiscalPeriod" maxlength="6" placeholder="예: 2025Q3" :disabled="busy" /></label>
          <label class="fld">발표일<input v-model="form.publishedDate" type="date" max="9999-12-31" :disabled="busy" /></label>
        </div>
        <label class="fld">PDF 주소<input ref="urlInput" v-model="form.url" type="url" inputmode="url" placeholder="https://… (자료 목록 페이지가 아닌 PDF 파일 주소)" aria-describedby="co-ir-hint" :disabled="busy" /></label>
        <p id="co-ir-hint" class="co-hint">{{ target ? "분기는 바꿀 수 없습니다. 다른 분기는 새로 추가해 주세요." : "PDF인지는 적재할 때 확인합니다." }}</p>
        <footer><button v-if="target" type="button" class="line" :disabled="busy" @click="cancelEdit">수정 취소</button>
          <button class="primary" :disabled="busy">{{ busy ? "처리 중…" : target ? "저장" : "추가" }}</button></footer>
      </form>
    </div>
  </div>
</template>
