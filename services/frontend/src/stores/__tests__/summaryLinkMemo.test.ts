// #628 AI 정리 카드의 근거 선에는 메모를 달 수 없다(다시 잇기 금지와 같은 판정, 연결 해제는 된다)
import { beforeEach, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { SUMMARY_LINK_NO_MEMO, useCanvas } from "../canvas";
import appSource from "../../App.vue?raw";

vi.mock("../../sync/config", () => ({ SYNC_MODE: "server", FILING_SYNC_MODE: "local", API_BASE: "", accessToken: () => "jwt", setAccessToken: () => {} }));

beforeEach(() => {
  vi.stubGlobal("window", { setTimeout: () => 0 });  // 조작 묶음 전송 타이머는 이 테스트와 무관
  setActivePinia(createPinia());
});

function setup() {
  const cv = useCanvas();
  Object.assign(cv, { canvasId: "5", serverRole: "owner", author: "이재무", user: { id: 1, employeeNo: "1001", name: "이재무", dept: "" },
    cards: [
      { id: "a", kind: "doc", docId: "d1", x: 0, y: 0 }, { id: "b", kind: "doc", docId: "d2", x: 0, y: 0 },
      { id: "s", kind: "summary", summaryRunId: 7, text: "첫 주장", x: 0, y: 0 },
    ],
    links: [{ id: "ev", source: "a", target: "s" }, { id: "user", source: "a", target: "b" }, { id: "old", source: "b", target: "s", memo: "예전 메모", memoBy: "이재무", memoById: 1 }] });
  return cv;
}

it("근거 선에는 메모를 쓰지 않고 이벤트도 보내지 않는다", () => {
  const cv = setup();
  cv.setLinkMemo("ev", "근거 설명");
  expect(cv.links.find((l) => l.id === "ev")?.memo).toBeUndefined();
  expect(cv.queue.some((e) => e.type === "set_link_memo")).toBe(false);
  expect(cv.error).toBe(SUMMARY_LINK_NO_MEMO);
});

it("메모가 달린 선을 정리 카드로 다시 이으면 끊기 전에 거절해 메모를 잃지 않는다", () => {
  const cv = setup();
  cv.setLinkMemo("user", "대조");
  cv.links = cv.links.filter((l) => l.id !== "old" && l.id !== "ev");
  const before = cv.queue.length;
  expect(cv.relink("user", "a", "s")).toBeUndefined();
  expect(cv.links.find((l) => l.id === "user")).toMatchObject({ source: "a", target: "b", memo: "대조" });
  expect(cv.queue.length).toBe(before);
  expect(cv.error).toBe(SUMMARY_LINK_NO_MEMO);
  // 메모가 없는 선은 정리 카드로 옮길 수 있다(근거 선이 된다)
  cv.setLinkMemo("user", "");
  expect(cv.relink("user", "b", "s")).toBeTruthy();
});

it("정리 실행은 캔버스 저장을 먼저 확인하고, 서버가 거절한 저장은 성공으로 표시하지 않으며, 다시 생성에서 새로 쓴 카드에 근거 선을 긋는다", () => {
  // 저장 전 스냅샷으로 정리하지 않게: 요청 전에 flush하고 실패하면 요청하지 않는다
  expect(appSource).toMatch(/const synced = await cv\.flush\(\);\s*if \(!stillSame\(\)\) return;\s*if \(!synced\) \{ promptFeedback\.value = [^\n]*return; \}[\s\S]*?const run = await requestSummary\(/);
  // 4xx로 버려진 묶음은 다시 보내도 저장되지 않는다: 서버 상태로 되돌리고 실패 안내를 유지한다
  expect(appSource).toMatch(/const rejected = cv\.rejectedSeq;\s*const saved = await cv\.flush\(\);\s*if \(cv\.rejectedSeq === rejected\) return saved \? "ok" : "retry";\s*await cv\.reloadFromServer\(\);\s*return "rejected";/);
  expect(appSource).toContain('if (saved === "rejected") { promptOpen.value = true; promptFeedback.value = { kind: "error", text: SUMMARY_REJECTED }; return; }');
  expect(appSource).toContain('else if (saved === "rejected") { summarySaveFailed.value = false; promptFeedback.value = { kind: "error", text: SUMMARY_REJECTED }; }');
  expect(appSource).toContain("for (const c of alive) cv.addLink(c.id, cardId);");
  expect(appSource).toContain("instructionLength(text) > SUMMARY_INSTRUCTION_MAX");
});

it("다른 선의 메모와, 이미 메모가 달려 있던 선의 메모 지우기는 그대로 된다", () => {
  const cv = setup();
  cv.setLinkMemo("user", "대조");
  cv.setLinkMemo("old", "");
  expect(cv.links.find((l) => l.id === "user")?.memo).toBe("대조");
  expect(cv.links.find((l) => l.id === "old")?.memo).toBe("");
  expect(cv.queue.filter((e) => e.type === "set_link_memo")).toHaveLength(2);
});

it("근거 선의 연결 해제는 지금처럼 된다", () => {
  const cv = setup();
  cv.removeLink("ev");
  expect(cv.links.some((l) => l.id === "ev")).toBe(false);
});

it("화면은 근거 선을 고르면 메모 칸을 보이지 않고, 두 번 눌러도 메모 쓰기로 들어가지 않는다", () => {
  expect(appSource).toMatch(/const linkNoMemo = computed\(\(\) => !!link\.value && isSummaryEvidenceLink\(link\.value,/);
  expect(appSource).toContain('<div v-if="(cv.canEdit || link.memo) && !linkNoMemo" class="lmrow">');
  expect(appSource).toContain("linkEdit.value = cv.canEdit && linkOwn.value && !linkNoMemo.value;");
});
