<script setup lang="ts">
// 대상 회사(C04, 관리자, #903): 적재 · 화면에 쓰는 회사를 보고 추가 · 수정하고 켜고 끈다. 지우기는 없다. 규약은 backend api-spec 6.0.
// 바꾸면 화면의 회사 목록(companies.ts)도 바로 다시 받는다. 적재에는 다음 실행부터 들어간다
import { computed, nextTick, onMounted, ref } from "vue";
import { isImeKey } from "./ime";
import { useCanvas } from "../stores/canvas";
import { createCompany, fetchAllCompanies, fetchIndustries, updateCompany, type AdminCompany, type Industry } from "../sync/http";
import CompanyIrLinks from "./CompanyIrLinks.vue";
import NoticeBanner from "./NoticeBanner.vue";
import { ADD_CHECK, companyMessage, formError, industryOptions, LOADING_INDUSTRIES, NEXT_SYNC, NO_INDUSTRIES, ONE_INDUSTRY, toForm, toggleConfirm, toNewCompany, toPatch, type CompanyForm } from "./companyRows";
import { formatJoined } from "./memberRows";

const cv = useCanvas();
const list = ref<AdminCompany[]>([]);
const loading = ref(true), err = ref(""), done = ref("");
/** 켜고 끄는 중인 회사. 한 번에 하나만 처리한다 */
const busy = ref<string | null>(null);
/** 열린 입력 창. target이 없으면 추가 */
const editing = ref<{ target?: AdminCompany; form: CompanyForm } | null>(null);
const saving = ref(false), formErr = ref("");
/** 고를 수 있는 업종(#932). 못 받으면 비고, 입력 창을 열 때 다시 받는다 */
const industries = ref<Industry[]>([]), industryErr = ref(false), industryLoading = ref(false);
/** 업종 목록을 받는 중이라 아직 업종이 비어 있음. 이때 저장하면 고르지 않은 기본 업종이 말없이 들어가므로 막는다 */
const industryWait = computed(() => industryLoading.value && !!editing.value && !editing.value.form.industry);
const firstInput = ref<HTMLInputElement>();
let opener: HTMLElement | null = null;
/** IR 링크 창을 연 회사(#916) */
const irTarget = ref<AdminCompany | null>(null);

async function load() {
  loading.value = true; err.value = "";
  try { list.value = await fetchAllCompanies(); } catch (e) { err.value = companyMessage(e); } finally { loading.value = false; }
}

async function loadIndustries() {
  if (industryLoading.value) return;  // 화면을 열 때의 요청이 아직이면 그 결과를 쓴다(늦은 실패가 받은 목록을 가리지 않게)
  industryLoading.value = true; industryErr.value = false;
  try { industries.value = await fetchIndustries(); } catch { industryErr.value = true; } finally { industryLoading.value = false; }
  pickOnly();
}
/** 업종이 하나뿐이면 골라 둔다. 여럿이면 관리자가 고른다 */
function pickOnly() {
  const f = editing.value?.form;
  if (f && !f.industry && industries.value.length === 1) f.industry = industries.value[0].code;
}

function open(target: AdminCompany | undefined, e: MouseEvent) {
  opener = e.currentTarget as HTMLElement;
  editing.value = { target, form: toForm(target) };
  formErr.value = ""; done.value = "";
  if (industries.value.length) pickOnly(); else void loadIndustries();
  void nextTick(() => firstInput.value?.focus());
}
function close() {
  if (saving.value) return;
  editing.value = null;
  void nextTick(() => opener?.focus());
}

function openIr(c: AdminCompany, e: MouseEvent) { opener = e.currentTarget as HTMLElement; irTarget.value = c; done.value = ""; }
function closeIr() { irTarget.value = null; void nextTick(() => opener?.focus()); }

/** 바뀐 회사를 표와 화면의 회사 목록에 반영한다 */
function applied(c: AdminCompany, message: string) {
  list.value = list.value.some((x) => x.corpCode === c.corpCode) ? list.value.map((x) => (x.corpCode === c.corpCode ? c : x)) : [...list.value, c];
  done.value = message; err.value = "";
  void cv.loadCompanies();
}

async function save() {
  const x = editing.value;
  if (!x || saving.value || industryWait.value) return;
  formErr.value = formError(x.form, !x.target, industries.value);
  if (formErr.value) return;
  const patch = x.target ? toPatch(x.target, x.form) : null;
  if (x.target && !patch) { close(); return; }
  saving.value = true;
  try {
    if (patch) {
      const c = await updateCompany(x.target!.corpCode, patch);
      applied(c, `${c.shortName} 회사를 수정했습니다. 적재에는 다음 실행부터 반영됩니다.`);
    } else {
      const c = await createCompany(toNewCompany(x.form));
      applied(c, `${c.shortName} 회사를 추가했습니다. ${NEXT_SYNC} 지금 적재하려면 적재 관리에서 [지금 적재]를 누르세요.`);
    }
    saving.value = false;
    close();
  } catch (e) { formErr.value = companyMessage(e); } finally { saving.value = false; }
}

async function toggle(c: AdminCompany) {
  if (busy.value !== null || !confirm(toggleConfirm(c, list.value))) return;
  busy.value = c.corpCode; err.value = ""; done.value = "";
  try {
    const next = await updateCompany(c.corpCode, { enabled: !c.enabled });
    applied(next, next.enabled ? `${next.shortName} 회사를 켰습니다. ${NEXT_SYNC}` : `${next.shortName} 회사를 껐습니다. 다음 적재부터 빠집니다.`);
  } catch (e) { err.value = companyMessage(e); } finally { busy.value = null; }
}

onMounted(() => { void load(); void loadIndustries(); });
</script>

<template>
  <section class="members companies" aria-labelledby="companies-title">
    <header>
      <h1 id="companies-title">대상 회사</h1>
      <button class="ghost" :disabled="loading" @click="load">새로고침</button>
      <button class="primary" :disabled="loading" @click="open(undefined, $event)">회사 추가</button>
    </header>
    <NoticeBanner v-if="done" tone="info">{{ done }}</NoticeBanner>
    <NoticeBanner v-if="err" tone="error">{{ err }}</NoticeBanner>
    <p v-if="loading && !list.length" class="none">불러오는 중…</p>
    <p v-else-if="!list.length && !err" class="none">대상 회사가 없습니다.</p>
    <table v-else-if="list.length">
      <thead><tr><th>회사</th><th>DART 고유번호</th><th>종목코드</th><th>업종</th><th>별칭</th><th>뉴스 검색어</th><th>상태</th><th>수정</th><th><span class="sr">처리</span></th></tr></thead>
      <tbody>
        <tr v-for="c in list" :key="c.corpCode">
          <td><b>{{ c.shortName }}</b><small v-if="c.name !== c.shortName">{{ c.name }}</small></td>
          <td>{{ c.corpCode }}</td>
          <td>{{ c.stockCode ?? "비상장" }}</td>
          <td>{{ c.industryName }}</td>
          <td class="co-words">{{ c.aliases.join(", ") || "—" }}</td>
          <td class="co-words">{{ c.newsQueries.join(", ") || "—" }}</td>
          <td><span class="badge" :data-tone="c.enabled ? 'ok' : undefined">{{ c.enabled ? "켜짐" : "꺼짐" }}</span></td>
          <td>{{ formatJoined(c.updatedAt) }}</td>
          <td><div class="acts">
            <button class="ghost" :disabled="busy !== null" :aria-label="`${c.shortName} 수정`" @click="open(c, $event)">수정</button>
            <button class="ghost" :disabled="busy !== null" :aria-label="`${c.shortName} IR 링크`" @click="openIr(c, $event)">IR 링크</button>
            <button :class="c.enabled ? 'danger' : 'primary'" :disabled="busy !== null" :aria-label="`${c.shortName} ${c.enabled ? '끄기' : '켜기'}`"
              @click="toggle(c)">{{ busy === c.corpCode ? "처리 중…" : c.enabled ? "끄기" : "켜기" }}</button>
          </div></td>
        </tr>
      </tbody>
    </table>

    <div v-if="editing" class="scrim share-scrim" @keydown.esc="isImeKey($event) || close()">
      <form class="share newcv co-form" role="dialog" aria-modal="true" aria-labelledby="co-form-title" novalidate @submit.prevent="save">
        <header><h2 id="co-form-title">{{ editing.target ? `${editing.target.shortName} 수정` : "회사 추가" }}</h2>
          <button type="button" class="x" aria-label="닫기" :disabled="saving" @click="close">✕</button></header>
        <NoticeBanner v-if="!editing.target" tone="warn">{{ ADD_CHECK }}</NoticeBanner>
        <template v-if="!editing.target">
          <label class="fld">DART 고유번호<input ref="firstInput" v-model="editing.form.corpCode" inputmode="numeric" maxlength="8" placeholder="숫자 8자리" :disabled="saving" /></label>
          <label class="fld">짧은 이름<input v-model="editing.form.shortName" maxlength="20" placeholder="화면에 보이는 이름 (예: SKT)" :disabled="saving" /></label>
          <p class="co-hint">고유번호와 짧은 이름은 추가한 뒤 바꿀 수 없습니다.</p>
          <label class="fld">정식 이름<input v-model="editing.form.name" maxlength="100" placeholder="예: SK텔레콤" :disabled="saving" /></label>
        </template>
        <label v-else class="fld">정식 이름<input ref="firstInput" v-model="editing.form.name" maxlength="100" :disabled="saving" /></label>
        <label class="fld">종목코드<input v-model="editing.form.stockCode" inputmode="numeric" maxlength="6" placeholder="숫자 6자리, 비상장이면 비움" :disabled="saving" /></label>
        <label class="fld">업종<select v-model="editing.form.industry" aria-describedby="co-industry-hint" :disabled="saving || !industryOptions(industries, editing.target).length">
          <option v-if="!editing.form.industry" value="" disabled>업종 선택</option>
          <option v-for="x in industryOptions(industries, editing.target)" :key="x.code" :value="x.code">{{ x.name }}</option></select></label>
        <p v-if="industryWait" id="co-industry-hint" class="co-hint" role="status">{{ LOADING_INDUSTRIES }}</p>
        <p v-else-if="industryErr" id="co-industry-hint" class="co-hint">{{ NO_INDUSTRIES }}{{ editing.target ? "" : " 이대로 추가하면 서버의 기본 업종으로 저장됩니다." }}</p>
        <p v-else-if="industries.length === 1" id="co-industry-hint" class="co-hint">{{ ONE_INDUSTRY }}</p>
        <label class="fld">별칭<textarea v-model="editing.form.aliases" rows="3" placeholder="검색어에서 이 회사를 찾을 이름, 한 줄에 하나씩" :disabled="saving" /></label>
        <label class="fld">뉴스 검색어<textarea v-model="editing.form.newsQueries" rows="3" placeholder="한 줄에 하나씩, 비우면 정식 이름으로 검색" :disabled="saving" /></label>
        <NoticeBanner v-if="formErr" tone="error">{{ formErr }}</NoticeBanner>
        <footer><button type="button" class="line" :disabled="saving" @click="close">취소</button>
          <button class="primary" :disabled="saving || industryWait">{{ saving ? "저장 중…" : editing.target ? "저장" : "추가" }}</button></footer>
      </form>
    </div>
    <CompanyIrLinks v-if="irTarget" :company="irTarget" @close="closeIr" />
  </section>
</template>
