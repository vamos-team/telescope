// 관리자 AI 설정(#987) 입력 규칙: 모델만 바꾸면 키 · 비밀번호를 싣지 않고, 키 · 제공자를 바꾸면 비밀번호를 받는지 본다.
import { describe, expect, it } from "vitest";
import type { AiSettings } from "../../sync/http";
import { SyncError } from "../../sync/outbox";
import { aiSettingMessage, canSave, noKms as noKmsText, featureModels, formError, needsKey, needsPassword, saveConfirm, testResult, toForm, toRequest, userName } from "../aiSettingRows";

const on: AiSettings = { source: "admin", version: 12, provider: "anthropic", defaultModel: "claude-sonnet-5-5", models: { report: "claude-opus-5-5" },
  apiKey: { last4: "9999", registeredBy: 1, registeredAt: "2026-12-16T10:00:00" }, updatedBy: 1, updatedAt: "2026-12-16T10:00:00", keyRegistrationAvailable: true };
const off: AiSettings = { source: "env", version: null, provider: null, defaultModel: null, models: null, apiKey: null, updatedBy: null, updatedAt: null, keyRegistrationAvailable: true };

describe("aiSettingRows", () => {
  it("모델만 바꾸면 키 · 비밀번호 없이 보내고 빈 기능 칸은 뺀다", () => {
    const f = toForm(on);
    f.models.summary = " gpt-5.2 "; f.models.report = "";
    expect(needsPassword(on, f, "")).toBe(false);
    expect(formError(on, f, "", "")).toBe("");
    expect(toRequest(on, f, "", "")).toEqual({ provider: "anthropic", defaultModel: "claude-sonnet-5-5", models: { summary: "gpt-5.2" } });
    expect(saveConfirm(on, "")).toBeUndefined();
  });

  it("키를 넣거나 제공자를 바꾸면 비밀번호를 받는다", () => {
    const f = toForm(on);
    expect(needsPassword(on, f, "sk-new")).toBe(true);
    expect(formError(on, f, "sk-new", "")).toMatch("비밀번호");
    expect(toRequest(on, f, " sk-new ", "pw")).toMatchObject({ apiKey: "sk-new", password: "pw" });
    expect(saveConfirm(on, "sk-new")).toMatch("이전 키(끝자리 9999)가 폐기");
    f.provider = "openai";
    expect(needsKey(on, f)).toBe(true);
    expect(formError(on, f, "", "pw")).toMatch("API 키를 입력");
  });

  it("처음 켤 때는 키와 비밀번호가 필요하고 확인 문구는 없다", () => {
    const f = toForm(off);
    expect(f).toMatchObject({ provider: "openai", defaultModel: "" });
    expect(formError(off, f, "", "")).toBe("기본 모델을 입력해 주세요.");
    f.defaultModel = "gpt-5.2";
    expect(formError(off, f, "", "")).toMatch("API 키를 입력");
    expect(formError(off, f, "sk", "")).toMatch("비밀번호");
    expect(formError(off, f, "sk", "pw")).toBe("");
    expect(saveConfirm(off, "sk")).toBeUndefined();
  });

  it("모델 이름은 서버와 같은 규칙으로 막는다", () => {
    const f = toForm(on);
    f.models.analysis = "gpt 5";
    expect(formError(on, f, "", "")).toMatch("모델 이름");
    f.models.analysis = "a".repeat(101);
    expect(formError(on, f, "", "")).toMatch("모델 이름");
    f.models.analysis = "openai/gpt-5.2:latest_v1";
    expect(formError(on, f, "", "")).toBe("");
  });

  it("KMS가 없으면 키를 등록하는 저장만 막는다", () => {
    const noKms = { ...on, keyRegistrationAvailable: false };
    expect(canSave(noKms, toForm(noKms), "")).toBe(true);
    expect(canSave(noKms, toForm(noKms), "sk")).toBe(false);
    expect(canSave({ ...off, keyRegistrationAvailable: false }, toForm(off), "")).toBe(false);
    expect(noKmsText("env")).toMatch("서버 기본 설정(env)으로 동작합니다");
    expect(noKmsText("admin")).not.toMatch("env");
  });

  it("오류 코드별 문구", () => {
    const e = (status: number, code: string, msg = "") => new SyncError(status, code, null, msg);
    expect(aiSettingMessage(e(403, "S001"))).toBe("비밀번호가 올바르지 않습니다.");
    expect(aiSettingMessage(e(429, "A006"))).toMatch("잠시 잠겼습니다");
    expect(aiSettingMessage(e(400, "S003"))).toMatch("API 키를 입력");
    expect(aiSettingMessage(e(503, "S002"))).toMatch("키 암호화 설정이 없어");
    expect(aiSettingMessage(e(503, "S004"))).toMatch("지금 확인할 수 없습니다");
    expect(aiSettingMessage(e(400, "C001"))).toMatch("모델 이름");
    expect(aiSettingMessage(e(400, "C001", "defaultModel: 형식이 올바르지 않습니다"))).toBe("defaultModel: 형식이 올바르지 않습니다");
    expect(aiSettingMessage(e(403, "A004"))).toMatch("관리자만");
    expect(aiSettingMessage(new SyncError(0, null, null, "x"))).toMatch("서버에 연결할 수 없습니다");
  });

  it("이력 표시: 이름 찾기 · 기능별 모델 · 연결 확인 결과", () => {
    expect(userName([{ id: 1, name: "윤혜정" }], 1)).toBe("윤혜정");
    expect(userName([{ id: 1, name: "윤혜정" }], 7)).toBe("알 수 없음");
    expect(userName([], null)).toBe("알 수 없음");
    expect(featureModels({ report: "claude-opus-5-5", prediction: "gpt-5.2" })).toBe("질문 생성: gpt-5.2, 보고서: claude-opus-5-5");
    expect(featureModels(null)).toBe("—");
    expect(testResult({ ok: true, message: null })).toBe("연결됐습니다.");
    expect(testResult({ ok: false, message: "이 ai 서비스는 연결 확인을 지원하지 않습니다." })).toBe("연결하지 못했습니다. 이 ai 서비스는 연결 확인을 지원하지 않습니다.");
  });
});
