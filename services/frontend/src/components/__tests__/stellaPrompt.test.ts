// #628 stella(AI) 입력창: 고른 카드에 맞춘 추천, 말풍선의 말, 선택 창 · 하단 바 · 입력창 동작
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { PLAN_EXAMPLE, STELLA_GREETING, recommendPrompt, stellaSay } from "../stellaPrompt";
import appSource from "../../App.vue?raw";
import barSource from "../CanvasPromptBar.vue?raw";

const css = (path: string) => readFileSync(new URL(`../../styles/${path}`, import.meta.url), "utf8");
const base = { busy: false, mode: "plan" as const, jobStatus: null, elapsedSec: 0, quarter: "2026년 1분기", feedback: null, result: null, recommend: recommendPrompt(0) };

describe("고른 카드에 맞춘 추천", () => {
  it("카드를 고르지 않았으면 카드 구성을 권하고 인사말을 한다", () => {
    expect(recommendPrompt(0)).toEqual({ mode: "plan", text: PLAN_EXAMPLE, say: STELLA_GREETING, runAs: "Enter를 누르면 카드 구성으로 실행해요" });
    expect(STELLA_GREETING).toBe("무엇을 도와드릴까요?");
  });

  it("근거로 쓸 카드를 골랐으면 AI 정리를 권하고 문장을 채운다", () => {
    expect(recommendPrompt(2)).toEqual({ mode: "summary", text: "고른 카드 2장의 주장과 내용을 정리해 줘", say: "고른 카드 2장을 정리해 드릴까요?", runAs: "Enter를 누르면 AI 정리로 실행해요" });
  });

  it("다시 생성으로 열면 지난 지시를 채우고 근거가 바뀌었다고 말한다", () => {
    expect(recommendPrompt(3, "세 줄로")).toMatchObject({ mode: "summary", text: "세 줄로", say: "근거가 바뀌었어요. 근거 카드 3장으로 다시 정리할까요?" });
    expect(recommendPrompt(3, "").text).toBe("근거 카드 3장의 주장과 내용을 다시 정리해 줘");
  });
});

describe("말풍선의 말", () => {
  it("평소에는 추천을 말하고 어떤 기능으로 실행되는지 덧붙인다", () => {
    expect(stellaSay(base)).toEqual({ tone: "ask", text: "무엇을 도와드릴까요?", sub: "Enter를 누르면 카드 구성으로 실행해요" });
    expect(stellaSay({ ...base, mode: "summary", recommend: recommendPrompt(2) })).toEqual({ tone: "ask", text: "고른 카드 2장을 정리해 드릴까요?", sub: "Enter를 누르면 AI 정리로 실행해요" });
    expect(stellaSay({ ...base, notice: "AI 정리는 준비 중이에요. 지금은 카드 구성으로 실행해요" }).sub).toContain("준비 중");
  });

  it("실행 중에는 기능에 맞는 진행 문구와 기준 시점 · 경과 시간을 말한다", () => {
    expect(stellaSay({ ...base, busy: true, jobStatus: "QUEUED" })).toMatchObject({ tone: "busy", text: "카드 구성 요청을 순서대로 준비하는 중…", sub: "기준: 2026년 1분기 · 0초" });
    expect(stellaSay({ ...base, busy: true, mode: "summary", jobStatus: "RUNNING", elapsedSec: 3 }).text).toBe("고른 근거 카드를 읽는 중…");
  });

  it("실패 · 빈 결과 · 결과 안내도 말풍선으로 말하고, 진행 중 > 실패 > 결과 > 추천 순으로 고른다", () => {
    const result = { summary: "카드 3장을 자동 배치했습니다.", reasons: [{ label: "A → B", reason: "대조" }] };
    expect(stellaSay({ ...base, feedback: { kind: "error", text: "서버에 연결할 수 없습니다." }, result })).toEqual({ tone: "error", text: "서버에 연결할 수 없습니다.", retry: "다시 시도" });
    expect(stellaSay({ ...base, feedback: { kind: "error", text: "저장 실패" }, retryLabel: "다시 저장" }).retry).toBe("다시 저장");
    expect(stellaSay({ ...base, feedback: { kind: "empty", text: "자료를 찾지 못했습니다." } })).toEqual({ tone: "warn", text: "자료를 찾지 못했습니다.", retry: undefined });
    expect(stellaSay({ ...base, result })).toEqual({ tone: "info", text: "카드 3장을 자동 배치했습니다.", lines: result.reasons });
    expect(stellaSay({ ...base, busy: true, jobStatus: "QUEUED", feedback: { kind: "error", text: "x" }, result }).tone).toBe("busy");
  });
});

describe("입력창 동작", () => {
  it("입력창 안에 안내 문구를 두지 않고, 바탕을 눌러도 접히지 않으며, Esc와 × 버튼으로만 닫힌다", () => {
    expect(barSource).not.toMatch(/placeholder|cpbar-ghost|pointerdown/);
    expect(barSource).toContain('aria-label="AI 입력창 닫기" title="닫기 (Esc)" @click="emit(\'close\', true)"');
    expect(barSource).toMatch(/if \(e\.key === "Escape"\) \{[\s\S]*?emit\("close", true\);/);
    expect(barSource).toMatch(/if \(e\.key === "Enter" && !e\.shiftKey && !e\.isComposing\) \{[\s\S]*?emit\("submit"\)/);
    expect(barSource).toContain(":aria-describedby=\"[describedBy, 'cpbar-ai-note'].filter(Boolean).join(' ')\"");
  });

  it("stella는 말풍선으로 말하고 진행 · 결과 토스트를 따로 띄우지 않는다", () => {
    expect(appSource).toMatch(/<div id="stella-say" :key="stella\.text" class="stella-say" :data-tone="stella\.tone" :role="stella\.tone === 'error' \? 'alert' : 'status'" aria-live="polite"/);
    expect(appSource).not.toMatch(/v-else-if="promptResult"|ph-ask|promptAsk/);
    expect(appSource).toContain('described-by="stella-say"');
  });

  it("열 때와 고른 카드가 바뀔 때 추천을 다시 정하고, 사용자가 고친 문장은 지우지 않는다", () => {
    expect(appSource).toContain("if (force || !promptText.value.trim() || promptText.value === lastRecText) { promptText.value = rec.text; lastRecText = rec.text; }");
    expect(appSource).toContain('watch(() => pickedEvidence.value.join(","), () => { if (promptOpen.value) applyRecommend(); });');
    expect(appSource).toMatch(/function openPrompt\(\) \{[\s\S]*?applyRecommend\(true\);\s*promptOpen\.value = true;/);
    // 추천을 그대로 보내면 그 기능이 실행된다: 정리 대상이 있으면 AI 정리, 없으면 카드 구성(#528 흐름 그대로)
    expect(appSource).toMatch(/async function submitPrompt\(\) \{\s*if \(promptBusy\.value \|\| !cv\.canEdit\) return;\s*if \(summaryJob\.value\) return submitSummary\(\);/);
    expect(appSource).toMatch(/const plan = await requestPromptLayout\(cid, text,/);
    // 다시 생성 아이콘도 같은 입력창을 정리 모드 추천으로 연다
    expect(appSource).toMatch(/function openSummary\([^)]*\) \{[\s\S]*?recommendPrompt\(sources\.length, instruction\)/);
  });
});

describe("선택 창과 하단 바", () => {
  it("선택 창은 고른 카드 목록만 세로로 쌓고 AI 정리 · 비교하기 버튼을 두지 않는다", () => {
    const selbar = appSource.slice(appSource.indexOf('class="selbar"'), appSource.indexOf("<!-- 연결 정보와 메모 입력 -->"));
    expect(selbar).toContain('<ul class="slist" aria-label="선택한 카드">');
    expect(selbar).toContain("전체 해제");
    expect(selbar).not.toMatch(/AI 정리|비교하기|openSummary|makeTable/);
    expect(css("domains/canvas.css")).toMatch(/\.selbar \.slist \{\s*display: grid;[^}]*overflow-y: auto;/);
  });

  it("비교하기는 하단 바 아이콘이고 공시 표를 2장 이상 골랐을 때만 켜진다", () => {
    expect(appSource).toContain("const canCompare = computed(() => pickedTables.value.length >= 2);");
    expect(appSource).toMatch(/class="dock-compare" :data-tip="canCompare \? '비교하기' : '공시 표 카드를 2장 이상 고르면 비교할 수 있어요'"/);
    expect(appSource).toMatch(/:aria-disabled="canCompare \? undefined : 'true'" @click="canCompare && makeTable\(\)"/);
    expect(css("domains/canvas.css")).toMatch(/\.dockbar button\[aria-disabled="true"\] \{\s*color: var\(--text-placeholder\);/);
  });
});
