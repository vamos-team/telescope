// 관리자 AI 설정(C05, #987) 입력 · 문구 규칙. 계약은 backend api-spec 6.2, 설계는 docs/backend/admin-ai-settings.md.
// API 키 · 비밀번호는 여기 함수의 인자로만 지나가고 어디에도 담아 두지 않는다
import { authErrorMessage, type AiFeature, type AiProvider, type AiSettings, type AiSettingsUpdate, type Member } from "../sync/http";
import { SyncError } from "../sync/outbox";

/** 화면에 보이는 제공자 이름. 실제 제공자 이름은 이 화면에만 쓰고 다른 화면 안내는 "외부 AI 서비스"로 쓴다 */
export const PROVIDER_NAME: Record<AiProvider, string> = { openai: "OpenAI", anthropic: "Claude(Anthropic)" };
export const providerName = (p: AiProvider | null | undefined) => (p ? PROVIDER_NAME[p] : "—");

/** 기능별 모델 칸(서버의 기능 키 순서) */
export const FEATURES: [AiFeature, string][] = [["prediction", "질문 생성"], ["analysis", "검토"], ["summary", "요약"], ["card_plan", "카드 구성"],
  ["report", "보고서"], ["analyst", "애널리스트"], ["ingest", "적재(VLM · 공시 요약)"]];
const FEATURE_NAME = Object.fromEntries(FEATURES) as Record<AiFeature, string>;

export const ENV_SOURCE = "서버 기본 설정(env)으로 동작 중";
export const NO_KMS = "서버에 키 암호화 설정이 없어 API 키를 등록할 수 없습니다.";
/** KMS 없음 안내. 설정이 꺼져 env로 돌 때만 그 사실을 덧붙인다(켜진 설정의 모델만 바꾸는 저장은 KMS 없이 된다) */
export const noKms = (source: AiSettings["source"]) => (source === "env" ? `${NO_KMS} 지금은 서버 기본 설정(env)으로 동작합니다.` : NO_KMS);
export const FEATURE_HINT = "비워 둔 기능은 기본 모델을 따릅니다.";
export const DISABLE_CONFIRM = "관리자 AI 설정을 끄면 등록한 API 키가 폐기되고 서버 기본 설정(env)으로 돌아갑니다. 지금 설정으로 진행 중인 AI 작업은 실패할 수 있습니다. 끌까요?";
export const UNKNOWN_USER = "알 수 없음";

/** 입력 칸의 값. 키 · 비밀번호는 담지 않는다(화면 지역 값으로 따로 둔다) */
export interface AiForm { provider: AiProvider; defaultModel: string; models: Record<AiFeature, string> }
export const toForm = (s?: AiSettings | null): AiForm => ({
  provider: s?.provider ?? "openai", defaultModel: s?.defaultModel ?? "",
  models: Object.fromEntries(FEATURES.map(([k]) => [k, s?.models?.[k] ?? ""])) as Record<AiFeature, string>,
});

/** 처음 켤 때 · 제공자를 바꿀 때는 키가 꼭 있어야 한다(서버 400 S003과 같은 규칙) */
export const needsKey = (s: AiSettings, f: AiForm) => s.source !== "admin" || !s.apiKey || f.provider !== s.provider;
/** 키를 넣거나 제공자를 바꾸면 비밀번호를 다시 받는다. 모델만 바꾸면 받지 않는다 */
export const needsPassword = (s: AiSettings, f: AiForm, apiKey: string) => !!apiKey.trim() || needsKey(s, f);
/** 저장할 수 있는지. KMS 설정이 없으면 키를 등록하는 저장은 막고, 켜진 설정의 모델만 바꾸는 저장은 둔다 */
export const canSave = (s: AiSettings, f: AiForm, apiKey: string) => s.keyRegistrationAvailable || !needsPassword(s, f, apiKey);

const MODEL = /^[A-Za-z0-9._:/-]{1,100}$/;
/** 보내기 전에 막을 문제 한 줄. 없으면 빈 글자. 서버와 같은 규칙이다 */
export function formError(s: AiSettings, f: AiForm, apiKey: string, password: string): string {
  if (!f.defaultModel.trim()) return "기본 모델을 입력해 주세요.";
  for (const m of [f.defaultModel, ...Object.values(f.models)].map((x) => x.trim()).filter(Boolean))
    if (!MODEL.test(m)) return "모델 이름은 영문 · 숫자와 . - _ : / 만 쓸 수 있고 100자 이하입니다.";
  if (needsKey(s, f) && !apiKey.trim()) return "처음 켜거나 제공자를 바꿀 때는 API 키를 입력해 주세요.";
  if (needsPassword(s, f, apiKey) && !password) return "API 키를 등록하거나 제공자를 바꾸려면 비밀번호를 다시 입력해 주세요.";
  return "";
}

/** 저장 본문. 빈 기능 칸은 빼고, 모델만 바꾸면 apiKey · password를 싣지 않는다 */
export function toRequest(s: AiSettings, f: AiForm, apiKey: string, password: string): AiSettingsUpdate {
  const models = Object.fromEntries(Object.entries(f.models).map(([k, v]) => [k, v.trim()]).filter(([, v]) => v));
  const body: AiSettingsUpdate = { provider: f.provider, defaultModel: f.defaultModel.trim(), models };
  if (apiKey.trim()) body.apiKey = apiKey.trim();
  if (needsPassword(s, f, apiKey)) body.password = password;
  return body;
}

/** 저장 전 확인 문구. 쓰던 키를 새 키로 바꾸면 이전 키가 폐기되므로 묻고, 모델만 바꾸거나 처음 켜면 묻지 않는다 */
export function saveConfirm(s: AiSettings, apiKey: string): string | undefined {
  if (!apiKey.trim() || s.source !== "admin" || !s.apiKey) return undefined;
  return `새 키를 저장하면 이전 키(끝자리 ${s.apiKey.last4})가 폐기되어, 이전 설정으로 진행 중인 AI 작업이 실패할 수 있습니다. 저장할까요?`;
}

/** 회원 목록에서 이름을 찾는다. 없는 ID(탈퇴 등) · 목록을 못 받음은 "알 수 없음" */
export function userName(members: Pick<Member, "id" | "name">[], id: number | null | undefined): string {
  return members.find((m) => m.id === id)?.name ?? UNKNOWN_USER;
}

/** 이력 표의 기능별 모델 칸: 지정한 것만 "보고서: claude-opus-5-5"처럼 */
export function featureModels(models: Partial<Record<AiFeature, string>> | null): string {
  return FEATURES.filter(([k]) => models?.[k]).map(([k]) => `${FEATURE_NAME[k]}: ${models![k]}`).join(", ") || "—";
}

/** 연결 확인 결과 한 줄 */
export const testResult = (r: { ok: boolean; message: string | null }) =>
  r.ok ? "연결됐습니다." : `연결하지 못했습니다. ${r.message || "사유를 받지 못했습니다."}`;

/** 오류 코드별 문구. 나머지는 서버 문구 */
export function aiSettingMessage(e: unknown): string {
  if (e instanceof SyncError) {
    if (e.code === "A004") return "관리자만 AI 설정을 볼 수 있습니다. 다시 로그인해 보세요.";
    if (e.code === "S001") return "비밀번호가 올바르지 않습니다.";
    if (e.code === "A006") return "비밀번호를 여러 번 틀려 잠시 잠겼습니다. 잠시 후 다시 시도해 주세요.";
    if (e.code === "S003") return "API 키를 입력해 주세요. 처음 켜거나 제공자를 바꿀 때는 키가 필요합니다.";
    if (e.code === "S002") return NO_KMS;
    if (e.code === "S004") return "지금 확인할 수 없습니다. 잠시 후 다시 시도해 주세요.";
    if (e.code === "C001") return e.message || "입력 형식이 올바르지 않습니다. 모델 이름은 영문 · 숫자와 . - _ : / 만 쓸 수 있고 100자 이하입니다.";
  }
  return authErrorMessage(e).replace(/^[A-Za-z]+: /, "");
}
