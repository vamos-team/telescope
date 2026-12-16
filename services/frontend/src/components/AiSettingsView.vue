<script setup lang="ts">
// AI 설정(C05, 관리자, #987): LLM 제공자 · 모델 · API 키를 바꾸고 연결을 확인한다. 규약은 backend api-spec 6.2.
// API 키 · 비밀번호는 이 화면의 지역 값으로만 들고 있다가(store · 브라우저 저장소에 두지 않음) 저장 · 끄기가 끝나면 비운다
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { disableAiSettings, fetchAiSettings, fetchAiSettingsHistory, fetchMembers, saveAiSettings, testAiSettings,
  type AiSettings, type AiSettingsVersion, type Member } from "../sync/http";
import NoticeBanner from "./NoticeBanner.vue";
import { aiSettingMessage, canSave, DISABLE_CONFIRM, ENV_SOURCE, FEATURE_HINT, FEATURES, featureModels, formError, needsPassword, noKms,
  PROVIDER_NAME, providerName, saveConfirm, testResult, toForm, toRequest, userName, type AiForm } from "./aiSettingRows";
import { formatJoined } from "./memberRows";

const cur = ref<AiSettings | null>(null);
const form = ref<AiForm>(toForm());
const apiKey = ref(""), password = ref("");
const loading = ref(true), saving = ref(false), testing = ref(false), err = ref(""), formErr = ref(""), done = ref("");
const test = ref<{ ok: boolean; text: string } | null>(null);
/** 끄기 확인 칸이 열렸는지. 비밀번호를 받은 뒤 끈다 */
const disabling = ref(false);
/** 바꾼 사람 이름을 찾을 회원 목록. 못 받으면 비어 "알 수 없음"으로 보인다 */
const members = ref<Pick<Member, "id" | "name">[]>([]);
const history = ref<AiSettingsVersion[] | null>(null), historyErr = ref("");

const busy = computed(() => saving.value || testing.value);
const saveBlocked = computed(() => !!cur.value && !canSave(cur.value, form.value, apiKey.value));
/** 비밀번호 칸을 보일지. KMS가 없어 저장이 막혔으면 받을 일이 없어 숨긴다 */
const askPassword = computed(() => !!cur.value && needsPassword(cur.value, form.value, apiKey.value) && !saveBlocked.value);
const keyText = computed(() => {
  const k = cur.value?.apiKey;
  return k ? `끝자리 ${k.last4} · ${userName(members.value, k.registeredBy)} · ${formatJoined(k.registeredAt)} 등록` : "등록된 키 없음";
});

function clearSecrets() { apiKey.value = ""; password.value = ""; }
function show(s: AiSettings) { cur.value = s; form.value = toForm(s); test.value = null; formErr.value = ""; }

async function load() {
  loading.value = true; err.value = "";
  try { show(await fetchAiSettings()); } catch (e) { err.value = aiSettingMessage(e); } finally { loading.value = false; }
  if (history.value) void loadHistory();
}
async function loadMembers() {
  try { members.value = (await fetchMembers()).map(({ id, name }) => ({ id, name })); } catch { /* 이름 대신 "알 수 없음" */ }
}
async function loadHistory() {
  historyErr.value = "";
  try { history.value = await fetchAiSettingsHistory(); } catch (e) { historyErr.value = aiSettingMessage(e); }
}
function onHistory(e: Event) { if ((e.target as HTMLDetailsElement).open && !history.value) void loadHistory(); }

// 입력이 바뀌면 앞선 연결 확인 결과는 지금 값과 맞지 않으므로 지운다
watch([() => form.value.provider, () => form.value.defaultModel, apiKey], () => { test.value = null; });

async function check() {
  if (busy.value || !cur.value) return;
  const model = form.value.defaultModel.trim();
  if (!model) { formErr.value = "연결을 확인할 기본 모델을 입력해 주세요."; return; }
  testing.value = true; formErr.value = ""; test.value = null;
  try {
    const r = await testAiSettings({ provider: form.value.provider, model, ...(apiKey.value.trim() ? { apiKey: apiKey.value.trim() } : {}) });
    test.value = { ok: r.ok, text: testResult(r) };
  } catch (e) { formErr.value = aiSettingMessage(e); } finally { testing.value = false; }
}

async function save() {
  const s = cur.value;
  if (!s || busy.value || saveBlocked.value) return;
  formErr.value = formError(s, form.value, apiKey.value, password.value); done.value = "";
  if (formErr.value) return;
  const ask = saveConfirm(s, apiKey.value);
  if (ask && !confirm(ask)) return;
  saving.value = true;
  try {
    show(await saveAiSettings(toRequest(s, form.value, apiKey.value, password.value)));
    clearSecrets();
    done.value = "AI 설정을 저장했습니다. 새로 시작하는 AI 작업부터 적용됩니다.";
    if (history.value) void loadHistory();
  } catch (e) {
    formErr.value = aiSettingMessage(e);
    password.value = "";  // 비밀번호는 실패해도 다시 받는다. 키는 고쳐 보낼 수 있게 둔다
  } finally { saving.value = false; }
}

async function disable() {
  if (busy.value) return;
  if (!password.value) { formErr.value = "끄려면 비밀번호를 다시 입력해 주세요."; return; }
  if (!confirm(DISABLE_CONFIRM)) return;
  saving.value = true; formErr.value = ""; done.value = "";
  try {
    show(await disableAiSettings(password.value));
    clearSecrets(); disabling.value = false;
    done.value = `관리자 AI 설정을 껐습니다. ${ENV_SOURCE}입니다.`;
    if (history.value) void loadHistory();
  } catch (e) { formErr.value = aiSettingMessage(e); password.value = ""; } finally { saving.value = false; }
}
function cancelDisable() { disabling.value = false; password.value = ""; formErr.value = ""; }

onMounted(() => { void load(); void loadMembers(); });
onUnmounted(clearSecrets);
</script>

<template>
  <section class="members aiset" aria-labelledby="aiset-title">
    <header>
      <h1 id="aiset-title">AI 설정</h1>
      <button class="ghost" :disabled="loading || busy" @click="load">새로고침</button>
    </header>
    <NoticeBanner v-if="done" tone="info">{{ done }}</NoticeBanner>
    <NoticeBanner v-if="err" tone="error">{{ err }}</NoticeBanner>
    <p v-if="loading && !cur" class="none">불러오는 중…</p>

    <template v-if="cur">
      <dl class="ai-now">
        <dt>상태</dt>
        <dd><span class="badge" :data-tone="cur.source === 'admin' ? 'ok' : undefined">{{ cur.source === "admin" ? "관리자 설정 켜짐" : "꺼짐" }}</span>
          <small v-if="cur.source === 'env'">{{ ENV_SOURCE }}</small></dd>
        <template v-if="cur.source === 'admin'">
          <dt>제공자</dt><dd>{{ providerName(cur.provider) }}</dd>
          <dt>API 키</dt><dd>{{ keyText }}</dd>
          <dt>마지막 변경</dt><dd>{{ userName(members, cur.updatedBy) }} · {{ cur.updatedAt ? formatJoined(cur.updatedAt) : "—" }}</dd>
        </template>
      </dl>
      <NoticeBanner v-if="!cur.keyRegistrationAvailable" tone="warn">{{ noKms(cur.source) }}</NoticeBanner>

      <form class="ai-form" novalidate @submit.prevent="save">
        <h2>{{ cur.source === "admin" ? "설정 바꾸기" : "관리자 설정 켜기" }}</h2>
        <label class="fld">제공자<select v-model="form.provider" :disabled="busy">
          <option v-for="(name, p) in PROVIDER_NAME" :key="p" :value="p">{{ name }}</option></select></label>
        <label class="fld">기본 모델<input v-model="form.defaultModel" maxlength="100" placeholder="예: gpt-5.2, claude-sonnet-5-5" autocomplete="off" spellcheck="false" :disabled="busy" /></label>
        <fieldset class="ai-models" :disabled="busy">
          <legend>기능별 모델 <small>{{ FEATURE_HINT }}</small></legend>
          <label v-for="[k, label] in FEATURES" :key="k" class="fld">{{ label }}
            <input v-model="form.models[k]" maxlength="100" :placeholder="form.defaultModel.trim() ? `비우면 기본 모델(${form.defaultModel.trim()})` : '비우면 기본 모델'" autocomplete="off" spellcheck="false" /></label>
        </fieldset>
        <label class="fld">API 키
          <input v-model="apiKey" type="password" autocomplete="new-password" data-1p-ignore data-lpignore="true" spellcheck="false" :disabled="busy"
            :placeholder="cur.source === 'admin' && cur.apiKey ? `바꿀 때만 입력 (지금 끝자리 ${cur.apiKey.last4})` : `${PROVIDER_NAME[form.provider]} API 키`" /></label>
        <!-- KMS가 없어도 연결 확인은 키를 저장하지 않으므로 키 칸은 연다. 키를 넣으면 저장만 막힌다 -->
        <p v-if="!cur.keyRegistrationAvailable" class="ai-hint">키 암호화 설정이 없어 입력한 키는 연결 확인에만 쓰고 저장할 수 없습니다.</p>
        <label v-if="askPassword && !disabling" class="fld">비밀번호 확인
          <input v-model="password" type="password" autocomplete="current-password" placeholder="로그인 비밀번호" :disabled="busy" /></label>
        <p v-if="askPassword && !disabling" class="ai-hint">API 키를 등록하거나 제공자를 바꿀 때는 비밀번호를 다시 확인합니다.</p>
        <p v-if="test" class="ai-test" role="status" :data-ok="test.ok">{{ test.text }}</p>
        <NoticeBanner v-if="formErr" tone="error">{{ formErr }}</NoticeBanner>
        <footer>
          <button type="button" class="line" :disabled="busy || disabling" @click="check">{{ testing ? "확인 중…" : "연결 확인" }}</button>
          <button class="primary" :disabled="busy || saveBlocked || disabling">{{ saving && !disabling ? "저장 중…" : "저장" }}</button>
        </footer>
      </form>

      <div v-if="cur.source === 'admin'" class="ai-off">
        <template v-if="!disabling">
          <p>관리자 설정을 끄면 API 키를 폐기하고 서버 기본 설정(env)으로 돌아갑니다.</p>
          <button type="button" class="danger" :disabled="busy" @click="disabling = true; password = ''; formErr = ''">관리자 설정 끄기</button>
        </template>
        <form v-else class="ai-off-form" novalidate @submit.prevent="disable">
          <label class="fld">비밀번호 확인<input v-model="password" type="password" autocomplete="current-password" placeholder="로그인 비밀번호" :disabled="busy" /></label>
          <button type="button" class="line" :disabled="busy" @click="cancelDisable">취소</button>
          <button class="danger" :disabled="busy">{{ saving ? "끄는 중…" : "끄기" }}</button>
        </form>
      </div>

      <details class="ai-history" @toggle="onHistory">
        <summary>변경 이력</summary>
        <NoticeBanner v-if="historyErr" tone="error">{{ historyErr }}</NoticeBanner>
        <p v-else-if="!history" class="none">불러오는 중…</p>
        <p v-else-if="!history.length" class="none">아직 바꾼 적이 없습니다.</p>
        <table v-else>
          <thead><tr><th>바꾼 시각</th><th>바꾼 사람</th><th>상태</th><th>제공자</th><th>기본 모델</th><th>기능별 모델</th><th>키 끝자리</th></tr></thead>
          <tbody>
            <tr v-for="h in history" :key="h.version">
              <td>{{ formatJoined(h.createdAt) }}</td>
              <td>{{ userName(members, h.createdBy) }}</td>
              <td><span class="badge" :data-tone="h.enabled ? 'ok' : undefined">{{ h.enabled ? "켜짐" : "꺼짐" }}</span></td>
              <td>{{ providerName(h.provider) }}</td>
              <td>{{ h.defaultModel ?? "—" }}</td>
              <td class="ai-wrap">{{ featureModels(h.models) }}</td>
              <td>{{ h.keyLast4 ?? "—" }}</td>
            </tr>
          </tbody>
        </table>
      </details>
    </template>
  </section>
</template>
