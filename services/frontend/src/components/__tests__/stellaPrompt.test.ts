// #628 · #658 stella(AI) 입력창: 고른 카드에 맞춘 추천, 말풍선의 말, 선택 창 · 하단 바 · 입력창 동작
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { ANALYST_NOTE_KEY, CHAT_REST_MS, CHAT_SHOW_MS, PLAN_EXAMPLE, STELLA_CHATTER, STELLA_DONE_CHAT, STELLA_GREETING, SUMMARY_NOTE_KEY, aiNoteSeen, caretToEnd, markAiNoteSeen, recommendPrompt, stellaSay } from "../stellaPrompt";
import { EXTERNAL_AI_ANALYST_NOTICE, EXTERNAL_AI_STELLA_NOTICE, EXTERNAL_AI_SUMMARY_NOTICE } from "../../sync/config";
import appSource from "../../App.vue?raw";
import barSource from "../CanvasPromptBar.vue?raw";
import chipsSource from "../SelectionChips.vue?raw";

const css = (path: string) => readFileSync(new URL(`../../styles/${path}`, import.meta.url), "utf8");
const base = { busy: false, jobStatus: null, elapsedSec: 0, quarter: "2026년 1분기", feedback: null, result: null, recommend: recommendPrompt() };

describe("고른 카드에 맞춘 추천", () => {
  it("stella는 카드 구성만 권하고 인사말을 한다(요약 · 애널리스트 Agent는 하단 중앙바, #658)", () => {
    expect(recommendPrompt()).toEqual({ hint: PLAN_EXAMPLE, say: STELLA_GREETING, runAs: "Enter를 누르면 카드 구성으로 실행해요" });
    expect(STELLA_GREETING).toBe("무엇을 도와드릴까요?");
  });
});

describe("말풍선의 말", () => {
  it("평소에는 추천을 말하고 어떤 기능으로 실행되는지 덧붙인다", () => {
    expect(stellaSay(base)).toEqual({ tone: "ask", text: "무엇을 도와드릴까요?", sub: "Enter를 누르면 카드 구성으로 실행해요" });
  });

  it("실행 중에는 기능에 맞는 진행 문구와 기준 시점 · 경과 시간을 말한다", () => {
    expect(stellaSay({ ...base, busy: true, jobStatus: "QUEUED" })).toMatchObject({ tone: "busy", text: "카드 구성 요청을 순서대로 준비하는 중…", sub: "기준: 2026년 1분기 · 0초" });
    expect(stellaSay({ ...base, busy: true, jobStatus: "RUNNING", elapsedSec: 3 }).text).toContain("문장에서");
  });

  it("실패 · 빈 결과 · 결과 안내도 말풍선으로 말하고, 진행 중 > 실패 > 결과 > 추천 순으로 고른다", () => {
    const result = { summary: "카드 3장을 자동 배치했습니다.", reasons: [{ label: "A → B", reason: "대조" }] };
    expect(stellaSay({ ...base, feedback: { kind: "error", text: "서버에 연결할 수 없습니다." }, result })).toEqual({ tone: "error", text: "서버에 연결할 수 없습니다.", retry: "다시 시도" });
    expect(stellaSay({ ...base, feedback: { kind: "error", text: "저장 실패" }, retryLabel: "다시 저장" }).retry).toBe("다시 저장");
    expect(stellaSay({ ...base, feedback: { kind: "empty", text: "자료를 찾지 못했습니다." } })).toEqual({ tone: "warn", text: "자료를 찾지 못했습니다.", retry: undefined });
    expect(stellaSay({ ...base, result })).toEqual({ tone: "info", text: "카드 3장을 자동 배치했습니다.", lines: result.reasons });
    // 기준일 등 보조 줄은 제목과 따로 넘긴다
    expect(stellaSay({ ...base, result: { ...result, meta: "기준 2026-05-15" } }).meta).toBe("기준 2026-05-15");
    expect(stellaSay({ ...base, busy: true, jobStatus: "QUEUED", feedback: { kind: "error", text: "x" }, result }).tone).toBe("busy");
  });
});

describe("입력창 동작", () => {
  it("입력창 안에는 흐린 예시 힌트만 두고, 바탕을 눌러도 접히지 않으며, Esc와 × 버튼으로만 닫힌다", () => {
    expect(barSource).not.toMatch(/cpbar-ghost|pointerdown/);
    // ×는 입력창 밖 오른쪽(App), stella 그림은 입력창 왼쪽에 나란히 둔다
    expect(barSource).not.toMatch(/cpbar-x|AI 입력창 닫기/);
    expect(appSource).toContain('<button type="button" class="prompt-x" aria-label="AI 입력창 닫기" title="닫기 (Esc)" @click="closePrompt(true)">');
    const row = appSource.slice(appSource.indexOf('class="prompt-row"'));
    expect(row.indexOf('class="prompt-star"')).toBeLessThan(row.indexOf("<CanvasPromptBar"));
    expect(row.indexOf("<CanvasPromptBar")).toBeLessThan(row.indexOf('class="prompt-x"'));
    expect(css("domains/workspace.css")).toMatch(/\.prompt-row \{[^}]*grid-template-columns: 52px minmax\(0, 620px\) 52px;/s);
    expect(barSource).toMatch(/if \(e\.key === "Escape" && !isImeKey\(e\)\) \{[\s\S]*?emit\("close", true\);/);
    expect(barSource).toMatch(/if \(e\.key === "Enter" && !e\.shiftKey && !isImeKey\(e\)\) \{[\s\S]*?emit\("submit"\)/);
    // 입력창 아래에 안내 줄을 두지 않는다. 입력칸은 말풍선의 말로 설명된다
    expect(barSource).toContain(':aria-describedby="describedBy"');
    expect(appSource).toContain('described-by="stella-say"');
    expect(appSource + barSource + css("domains/workspace.css")).not.toMatch(/prompt-note|prompt-ai-note|cpbar-note/);
  });

  it("외부 AI 전송 안내는 말풍선이 같은 브라우저에서 처음 한 번만 말한다(카드 구성, 저장소를 못 써도 동작)", () => {
    // stella는 카드 구성만 실행하므로 입력한 문장의 전송만 알린다(요약 · 애널리스트 Agent는 하단 바에서 따로)
    expect(EXTERNAL_AI_STELLA_NOTICE).toBe("입력한 문장은 외부 AI 서비스(OpenAI)로 전송돼요.");
    // 추천을 말할 때(실행 전)만 덧붙이고, 안내할 것이 없으면 note를 두지 않는다
    expect(stellaSay({ ...base, aiNote: EXTERNAL_AI_STELLA_NOTICE })).toEqual({ tone: "ask", text: "무엇을 도와드릴까요?", sub: "Enter를 누르면 카드 구성으로 실행해요", note: EXTERNAL_AI_STELLA_NOTICE });
    expect(stellaSay(base)).not.toHaveProperty("note");
    expect(stellaSay({ ...base, busy: true, jobStatus: "QUEUED", aiNote: EXTERNAL_AI_STELLA_NOTICE })).not.toHaveProperty("note");
    // 한 번 알리면 기록해 다시 띄우지 않는다
    localStorage.removeItem("telescope-stella-ai-note");
    expect(aiNoteSeen()).toBe(false);
    markAiNoteSeen();
    expect(aiNoteSeen()).toBe(true);
    // 저장소가 막혀 있어도 던지지 않는다(알리지 않은 것으로 봄)
    const real = globalThis.localStorage;
    Object.defineProperty(globalThis, "localStorage", { configurable: true, get() { throw new Error("blocked"); } });
    try { expect(aiNoteSeen()).toBe(false); expect(() => markAiNoteSeen()).not.toThrow(); }
    finally { Object.defineProperty(globalThis, "localStorage", { configurable: true, writable: true, value: real }); }
    // 화면: 말한 순간 기록하고, 그 입력창이 닫힐 때까지는 계속 보인다
    expect(appSource).toContain("aiNote: aiNoteDue.value ? EXTERNAL_AI_STELLA_NOTICE : undefined,");
    expect(appSource).toContain("watch(() => promptOpen.value && !!stella.value.note, (shown) => { if (shown) markAiNoteSeen(); });");
    expect(appSource).toContain("watch(promptOpen, (open) => { if (!open && aiNoteSeen()) aiNoteDue.value = false; });");
  });

  it("요약 · 애널리스트 Agent는 처음 누를 때 Agent마다 전송 안내를 확인받고(계속) 따로 기록한다", () => {
    expect(EXTERNAL_AI_SUMMARY_NOTICE).toBe("요약 Agent는 고른 카드 내용 · 메모를 외부 AI 서비스(OpenAI)로 보내 요약을 써요.");
    expect(EXTERNAL_AI_ANALYST_NOTICE).toBe("애널리스트 Agent는 고른 카드 내용과 모델 결과를 외부 AI 서비스(OpenAI)로 보내 의견 글을 써요.");
    localStorage.removeItem(ANALYST_NOTE_KEY); localStorage.removeItem(SUMMARY_NOTE_KEY);
    markAiNoteSeen();
    expect([aiNoteSeen(SUMMARY_NOTE_KEY), aiNoteSeen(ANALYST_NOTE_KEY)]).toEqual([false, false]);  // stella 안내를 봤어도 Agent 안내는 따로
    markAiNoteSeen(ANALYST_NOTE_KEY);
    expect([aiNoteSeen(SUMMARY_NOTE_KEY), aiNoteSeen(ANALYST_NOTE_KEY)]).toEqual([false, true]);
    expect(appSource).toContain('if (!aiNoteSeen(AGENT_NOTE[kind].key)) { agentAsk.value = { type: "note", kind, company }; return; }');
    expect(appSource).toMatch(/function confirmAgentNote\(\) \{[\s\S]*?markAiNoteSeen\(AGENT_NOTE\[a\.kind\]\.key\);/);
    expect(appSource).toContain('<small v-if="stella.note" class="stella-note">{{ stella.note }}</small>');
  });

  it("추천 문장은 선택 반전 없이 채우고 커서를 문장 끝에 둔다", () => {
    const calls: number[][] = [];
    caretToEnd({ value: "고른 카드 2장의 주장과 내용을 요약해 줘", setSelectionRange: (a, b) => calls.push([a, b]) });
    expect(calls).toEqual([[23, 23]]);
    expect(barSource).not.toMatch(/\.select\(\)|selectAll/);
    expect(barSource).toMatch(/el\.focus\(\);\s*caretToEnd\(el\);/);
    expect(appSource).not.toMatch(/focusBox\(true\)/);
  });

  it("stella는 말풍선으로 말하고 진행 · 결과 토스트를 따로 띄우지 않는다", () => {
    expect(appSource).toMatch(/<div id="stella-say" :key="stella\.text" class="stella-say" :class="\{ list: !!stella\.lines \}" :data-tone="stella\.tone" :role="stella\.tone === 'error' \? 'alert' : 'status'" aria-live="polite"/);
    expect(appSource).not.toMatch(/v-else-if="promptResult"|ph-ask|promptAsk/);
    // 위에서부터 고른 카드 목록 → 말풍선(가운데) → [stella · 입력창 · 닫기]
    const layer = appSource.slice(appSource.indexOf('class="prompt-layer"'));
    const order = ['<SelectionChips v-if="showPicked"', 'id="stella-say"', 'class="prompt-row"'].map((k) => layer.indexOf(k));
    expect(order).toEqual([...order].sort((a, b) => a - b));
    expect(order[0]).toBeGreaterThan(0);
    expect(css("domains/workspace.css")).toMatch(/\.stella-say \{[^}]*text-align: center;/s);
  });

  it("열 때 빈 입력창으로 시작하고 예시는 값이 아니라 힌트로 넘긴다(#739)", () => {
    expect(appSource).not.toMatch(/applyRecommend|lastRecText/);
    expect(appSource).toMatch(/function openPrompt\(\) \{[\s\S]*?stellaRec\.value = recommendPrompt\(\); promptText\.value = "";\s*promptOpen\.value = true;/);
    expect(appSource).toContain(':hint="stellaRec.hint"');
    // stella는 카드 구성만 실행한다(#528 흐름 그대로)
    expect(appSource).toMatch(/async function submitPrompt\(\) \{\s*if \(promptBusy\.value \|\| !cv\.canEdit\) return;\s*if \(!PROMPT_ENABLED\)/);
    expect(appSource).toMatch(/const plan = await requestPromptLayout\(cid, text,/);
    // 다시 생성 아이콘은 입력창을 열지 않고 그 카드의 Agent를 바로 실행한다
    expect(appSource).toMatch(/function regenerateAi\(cardId: string\) \{[\s\S]*?startAgent\(c\.kind, company\);/);
  });

  it("[요약] · [애널리스트]는 하단 중앙바에 비교하기와 같은 구역의 따로 떨어진 아이콘 버튼 두 개로 늘 보이고(구분선 · 글자 없음), 조건이 안 맞으면 비교하기처럼 aria-disabled와 툴팁 이유로 막는다. stella 입력창에는 없다", () => {
    const dock = appSource.slice(appSource.indexOf('<div class="dockbar">'), appSource.indexOf("<!-- AI 입력 버튼은 하단바 오른쪽에"));
    expect(dock).toContain(`:data-tip="dockTip('summary', agentActions.summary)" :aria-disabled="agentActions.summary ? 'true' : undefined"`);
    expect(dock).toContain(`:data-tip="dockTip('analyst', agentActions.analyst)" :aria-disabled="agentActions.analyst ? 'true' : undefined"`);
    // 접근 이름은 '요약' · '애널리스트', 누를 수 없는 이유는 aria-description
    expect(dock).toContain('aria-label="요약" :aria-keyshortcuts="DOCK_TOOLS.summary.aria" :aria-description="agentActions.summary || undefined"');
    expect(dock).toContain('aria-label="애널리스트" :aria-keyshortcuts="DOCK_TOOLS.analyst.aria" :aria-description="agentActions.analyst || undefined"');
    // 두 버튼은 묶음 · 구분선 · 글자 없이 아이콘(svg)만
    const agents = dock.slice(dock.indexOf('class="dock-agent"') - 40);
    expect(agents).not.toMatch(/dock-agents|role="group"/);
    expect(agents).toMatch(/pressDock\('summary'\)">\s*<svg[^>]*aria-hidden="true">[\s\S]*?<\/svg><\/button>\s*<button v-if="!cv\.readOnly" class="dock-agent"[\s\S]*?pressDock\('analyst'\)">\s*<svg[^>]*aria-hidden="true">[\s\S]*?<\/svg><\/button>/);
    expect(dock).not.toMatch(/>요약<\/button>|>애널리스트<\/button>/);
    // 비교하기 · 요약 · 애널리스트는 같은 구역: 비교하기와 요약 사이에 구분선이 없다
    const section = dock.slice(dock.indexOf('class="dock-compare"'), dock.indexOf("pressDock('analyst')"));
    expect(section).not.toContain('class="dsep"');
    expect(barSource.slice(barSource.indexOf("<template>"))).not.toMatch(/요약하기|애널리스트|cpbar-pick|SUMMARY_INSTRUCTION_MAX|instructionLength|AI 정리 지시/);
    expect(appSource).toContain('"요약할 카드를 골라 주세요"');
    expect(appSource).toContain('"IR 또는 뉴스 카드를 골라 주세요"');
    // 진행 · 취소 · 회사 고르기 · 실패는 하단 바 위 말풍선(stella 말풍선 모양)이 말한다
    expect(appSource).toContain('class="stella-say agent-say"');
    expect(appSource).toMatch(/<button v-if="agentBusy" type="button" class="stella-retry" @click="cancelAgent">취소<\/button>/);
    expect(appSource).toContain("if (choices.length !== 1) { agentAsk.value = { type: \"company\", choices: choices.length ? choices : [...listedNames.value] }; return; }");
  });
});

describe("선택 창과 하단 바", () => {
  it("고른 카드 목록은 하단 바(열린 stella 입력창) 바로 위에 가로 한 줄이고, n장 선택 · 전체 해제 · AI 요약 · 비교하기를 두지 않는다", () => {
    expect(appSource + chipsSource).not.toMatch(/class="selbar"|전체 해제|장 선택<|>AI 정리<\/button>|>비교하기<\/button>|메모 연결|memoToAll|pickedMemo/);
    // 하단 바 위(입력창이 닫혀 있을 때)와 입력창 층의 말풍선 위(열려 있을 때) 두 자리 중 한 곳에만 보인다.
    // 툴바가 세로 자리에서 하단으로 돌아오는 중(#738)에는 세로 자리에 잠깐 뜨지 않게 하단에 그려진 뒤에 보인다
    const dock = appSource.slice(appSource.indexOf('class="dock-slot"'), appSource.indexOf('class="dock-row"'));
    expect(dock).toContain('<SelectionChips v-if="showPicked && !dockSide && (!promptOpen || cv.readOnly)"');
    expect(dock).toContain('v-if="agentSay && !promptOpen && !dockSide && !cv.readOnly"');
    const layer = appSource.slice(appSource.indexOf('class="prompt-layer"'), appSource.indexOf('class="prompt-row"'));
    expect(layer).toContain('<SelectionChips v-if="showPicked"');
    expect(appSource).toContain("const showPicked = computed(() => cv.selected.length > 1 && cv.canEdit);");
    expect(chipsSource).toMatch(/@click="emit\('unpick', it\.id\)">\s*<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M6 6l8 8M14 6l-8 8" \/><\/svg><\/button>/);
    expect(chipsSource).toContain(':aria-label="`선택한 카드 ${items.length}장`"');
    const rules = css("domains/canvas.css");
    // 칩 정리(#738): 종류는 카드 색 점 + 캡션 글자, 제목은 미디엄, 그림자 없음
    expect(rules).toMatch(/\.selchips \.lend \.tag::before \{[^}]*background: var\(--k, var\(--text-caption\)\);/);
    expect(rules).toMatch(/\.selchips \.slist \{\s*display: flex;[^}]*overflow-x: auto;/);
    expect(rules).not.toMatch(/\.selbar/);
  });

  it("비교하기는 하단 바 아이콘이고 공시 표를 2장 이상 골랐을 때만 켜진다", () => {
    expect(appSource).toContain("const canCompare = computed(() => pickedTables.value.length >= 2);");
    expect(appSource).toContain(`class="dock-compare" :data-tip="dockTip('compare', canCompare ? '' : COMPARE_REASON)"`);
    expect(appSource).toContain(`:aria-disabled="canCompare ? undefined : 'true'" @click="pressDock('compare')"`);
    // 누를 수 없으면 실행하지 않고 이유를 말풍선으로 알린다(단축키 C와 같다)
    expect(appSource).toContain(`if (t === "compare") { if (canCompare.value) makeTable(); else showAgentResult(dockTip("compare", COMPARE_REASON)); return; }`);
    expect(css("domains/canvas.css")).toMatch(/\.dockbar button\[aria-disabled="true"\] \{\s*color: var\(--text-placeholder\);/);
    // 아이콘: 나란히 놓인 두 칸(#689 cardKind.ts KIND_ICON)
    expect(appSource).toContain('v-html="KIND_ICON.compare"');
  });
});

describe("고칠 수 없는 글자의 드래그 선택", () => {
  it("캔버스 화면 루트에서 한 번에 막고, 입력칸 · 편집 중인 글자만 다시 푼다(문서 원문은 예외로 선택된다)", () => {
    const layout = css("domains/layout.css");
    expect(layout).toMatch(/\.cview \{[^}]*user-select: none;\s*-webkit-user-select: none;\s*\}/s);
    expect(layout).toMatch(/\.cview :is\(input, textarea, select, \[contenteditable\]:not\(\[contenteditable="false"\]\)\) \{\s*user-select: text;/);
    expect(css("domains/report.css")).toMatch(/user-select: text;/);   // 문서 보고서 원문(복사 필요)
    expect(appSource).toMatch(/ref="cview" class="cview"/);
  });
});

describe("#739 입력창 예시 힌트", () => {
  it("완전히 빈 입력창에만 `예)` 힌트와 Tab 표시를 흐리게 보이고, 값은 비워 둔다", () => {
    expect(barSource).toMatch(/const showHint = computed\(\(\) => !!props\.hint && !props\.prompt\);/);
    expect(barSource).toMatch(/@media \(forced-colors: active\)\{\.cpbar-hint\{display:none\}\}/);
    expect(barSource).toMatch(/<span v-if="showHint" class="cpbar-hint" aria-hidden="true">\s*<span class="cpbar-hint-t">예\) \{\{ hint \}\}<\/span><kbd>Tab<\/kbd>/);
    expect(barSource).toMatch(/\.cpbar-hint\{[^}]*pointer-events:none;[^}]*color:var\(--t-ph\)/);
    // 읽어 주기용 placeholder는 남기되 화면에는 겹쳐 보이지 않게
    expect(barSource).toMatch(/\.cpbar-in::placeholder\{color:transparent\}/);
  });

  it("빈 입력창의 Tab은 `예)` 없이 예시를 채우고, 글이 있거나 Shift+Tab이면 기본 이동을 막지 않는다", () => {
    expect(barSource).toMatch(/if \(e\.key === "Tab" && !e\.shiftKey && !isImeKey\(e\) && showHint\.value\) \{\s*e\.preventDefault\(\);\s*fillHint\(\);/);
    expect(barSource).toMatch(/function fillHint\(\) \{[\s\S]*?emit\("update:prompt", props\.hint\);/);
  });
});

describe("#740 stella 말 걸기", () => {
  const ws = css("domains/workspace.css");
  it("문구는 stella가 실제로 하는 일(카드 구성)만 알리고, 요약 · 애널리스트(하단 바 버튼 몫)는 말하지 않는다", () => {
    expect(STELLA_CHATTER.length).toBeGreaterThanOrEqual(5);
    expect(STELLA_CHATTER).toContain("궁금한 것이 있으면 물어보세요!");
    expect(STELLA_CHATTER).toContain("말씀만 하시면 제가 대신 카드를 만들어 드릴게요!");
    for (const s of STELLA_CHATTER) expect(s).not.toMatch(/요약|애널리스트|투자의견/);
    expect(new Set(STELLA_CHATTER).size).toBe(STELLA_CHATTER.length);
  });

  it("한 바퀴(보이기 + 쉬기)가 5~10초", () => {
    expect(CHAT_SHOW_MS + CHAT_REST_MS).toBeGreaterThanOrEqual(5000);
    expect(CHAT_SHOW_MS + CHAT_REST_MS).toBeLessThanOrEqual(10000);
  });

  it("작업을 방해하지 않게 조용히 한다: 입력창 · 진행 · 세로 툴바 · Agent 말풍선 · 고른 카드 · 돋보기 · 도장 · 별 hover · 입력 중 · 화면 숨김", () => {
    const q = appSource.slice(appSource.indexOf("const chatQuiet = computed("), appSource.indexOf("let chatTimer"));
    for (const k of ["promptOpen.value", "promptBusy.value", 'dockMode.value !== "bottom"', "!!agentSay.value", "showPicked.value", "lensShown.value", "stampMenu.value", "!!stampAim.value", "chatHover.value", "chatTyping.value", "pageHidden.value", "cv.readOnly", "!PROMPT_ENABLED"]) expect(q).toContain(k);
    expect(appSource).toMatch(/watch\(chatQuiet, \(quiet\) => \{ clearTimeout\(chatTimer\); chatShow\.value = false; if \(!quiet\) chatStep\(true, promptUnseen\.value \? 0 : CHAT_FIRST_MS\); \}, \{ immediate: true \}\);/);
  });

  it("말풍선은 낭독기에 되풀이해 읽히지 않고(aria-hidden), 누르면 stella 입력창을 연다", () => {
    expect(appSource).toContain('<span v-else-if="chatShow" :key="chatIdx" class="star-chat" aria-hidden="true" @click="openPrompt">{{ STELLA_CHATTER[chatIdx] }}</span>');
    expect(appSource).toContain('@pointerenter="chatHover = true" @pointerleave="chatHover = false"');
  });

  it("입력창이 닫힌 동안 끝난 결과(#808): 열 때 지우지 않고 보여 주고, 그때까지 별 위 말풍선이 알린다", () => {
    expect(STELLA_DONE_CHAT).toBe("카드 배치를 마쳤어요. 눌러서 확인해 보세요.");
    const show = appSource.slice(appSource.indexOf("function showPromptResult("), appSource.indexOf("function finalizePromptPlacement("));
    expect(show).toContain("promptUnseen.value = !!result && !promptOpen.value;");
    // 닫힌 동안에는 자동으로 지우는 시간을 세지 않는다
    expect(show).toContain("if (result && !result.reasons.length && !promptUnseen.value) {");
    const open = appSource.slice(appSource.indexOf("function openPrompt()"), appSource.indexOf("function clearPromptFeedback()"));
    expect(open).toContain("const unseen = promptUnseen.value ? promptResult.value : null;");
    expect(open).toMatch(/promptOpen\.value = true;\s*showPromptResult\(unseen\);\s*\}/);
    // 알림은 입력창을 억지로 다시 열지 않고, 열어 볼 때까지 별 위 말풍선에 남는다(낭독기에도 한 번 알림)
    expect(appSource).toContain("if (show) { chatShow.value = true; if (!promptUnseen.value) chatStep(false, CHAT_SHOW_MS); return; }");
    expect(appSource).toContain('<span v-if="chatShow && promptUnseen" key="done" class="star-chat" aria-hidden="true" @click="openPrompt">{{ STELLA_DONE_CHAT }}</span>');
    // 낭독기 알림은 늘 있는 빈 영역에 글만 채워 한 번 읽힌다(내용이 찬 채 끼우면 일부 리더가 건너뜀)
    expect(appSource).toContain('<span class="sr" role="status">{{ promptUnseen ? STELLA_DONE_CHAT : "" }}</span>');
  });

  it("stella 말풍선과 같은 면 · 선 · 그림자 · 반경, 늘 한 줄, 별은 44px로 살짝 줄임", () => {
    expect(ws).toMatch(/\.star-chat \{[^}]*border: 1px solid var\(--border-default\);[^}]*border-radius: var\(--radius-xl\);[^}]*background: var\(--wts-sidebar-surface\);[^}]*box-shadow: var\(--shadow-sm\);/);
    expect(ws).toMatch(/\.star-chat \{[^}]*white-space: nowrap;/);
    expect(ws).toMatch(/\.ai-star \{\s*position: relative;\s*width: 44px;\s*height: 44px;/);
    expect(ws).toMatch(/\.ai-star img \{\s*width: 44px;\s*height: 44px;/);
  });
});
