// 관리자 AI 설정 API(#987, backend api-spec 6.2) 요청 모양을 본다.
import { afterEach, expect, it, vi } from "vitest";
import { disableAiSettings, fetchAiSettings, fetchAiSettingsHistory, saveAiSettings, testAiSettings } from "../http";

vi.mock("../config", async (original) => ({ ...(await original<object>()), SYNC_MODE: "server", API_BASE: "", accessToken: () => "jwt-admin" }));

const stub = (body: unknown, status = 200) => {
  const fetch = vi.fn(async (_url: string, _init: RequestInit) => Response.json(body, { status }));
  vi.stubGlobal("fetch", fetch);
  return fetch;
};
const sent = (fetch: ReturnType<typeof stub>) => [fetch.mock.calls[0][1].method, fetch.mock.calls[0][0], JSON.parse((fetch.mock.calls[0][1].body as string | undefined) ?? "null")];
afterEach(() => vi.unstubAllGlobals());

it("조회 · 저장 · 끄기 · 연결 확인 · 이력 요청", async () => {
  const s = { source: "env", keyRegistrationAvailable: true };
  let fetch = stub({ data: s });
  expect(await fetchAiSettings()).toEqual(s);
  expect(sent(fetch)).toEqual(["GET", "/api/v1/admin/ai-settings", null]);

  fetch = stub({ data: s });
  const body = { provider: "openai" as const, defaultModel: "gpt-5.2", models: {}, apiKey: "sk-x", password: "pw" };
  await saveAiSettings(body);
  expect(sent(fetch)).toEqual(["PUT", "/api/v1/admin/ai-settings", body]);

  fetch = stub({ data: s });
  await disableAiSettings("pw");
  expect(sent(fetch)).toEqual(["POST", "/api/v1/admin/ai-settings/disable", { password: "pw" }]);

  fetch = stub({ data: { ok: false, message: "이 ai 서비스는 연결 확인을 지원하지 않습니다." } });
  expect(await testAiSettings({ provider: "anthropic", model: "claude-sonnet-5-5" })).toEqual({ ok: false, message: "이 ai 서비스는 연결 확인을 지원하지 않습니다." });
  expect(sent(fetch)).toEqual(["POST", "/api/v1/admin/ai-settings/test", { provider: "anthropic", model: "claude-sonnet-5-5" }]);

  fetch = stub({ data: [] });
  expect(await fetchAiSettingsHistory()).toEqual([]);
  expect(sent(fetch)).toEqual(["GET", "/api/v1/admin/ai-settings/history", null]);
});

it("비밀번호 틀림은 코드와 함께 던진다", async () => {
  stub({ data: null, error: { code: "S001", message: "비밀번호가 올바르지 않습니다." } }, 403);
  await expect(disableAiSettings("bad")).rejects.toMatchObject({ status: 403, code: "S001" });
});
