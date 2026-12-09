// #628 · #658 AI 카드(요약 · 애널리스트 의견)의 근거 선에는 메모를 달 수 없다(다시 잇기 금지와 같은 판정, 연결 해제는 된다)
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

it("메모가 달린 선을 요약 카드로 다시 이으면 끊기 전에 거절해 메모를 잃지 않는다", () => {
  const cv = setup();
  cv.setLinkMemo("user", "대조");
  cv.links = cv.links.filter((l) => l.id !== "old" && l.id !== "ev");
  const before = cv.queue.length;
  expect(cv.relink("user", "a", "s")).toBeUndefined();
  expect(cv.links.find((l) => l.id === "user")).toMatchObject({ source: "a", target: "b", memo: "대조" });
  expect(cv.queue.length).toBe(before);
  expect(cv.error).toBe(SUMMARY_LINK_NO_MEMO);
  // 메모가 없는 선은 요약 카드로 옮길 수 있다(근거 선이 된다)
  cv.setLinkMemo("user", "");
  expect(cv.relink("user", "b", "s")).toBeTruthy();
});

it("AI 카드 실행은 캔버스 저장을 먼저 확인하고, 서버가 거절한 저장은 성공으로 표시하지 않으며, 다시 생성에서 새로 쓴 카드에 근거 선을 긋는다", () => {
  // 저장 전 스냅샷으로 실행하지 않게: 요청 전에 flush하고 실패하면 요청하지 않는다(요약 · 애널리스트 의견 모두)
  expect(appSource).toMatch(/const synced = await cv\.flush\(\);\s*if \(!stillSame\(\)\) return;\s*if \(!synced\) \{ agentFeedback\.value = [^\n]*return; \}[\s\S]*?await requestSummary\([\s\S]*?await requestAnalystView\(/);
  // 4xx로 버려진 묶음은 다시 보내도 저장되지 않는다: 서버 상태로 되돌리고 실패 안내를 유지한다
  expect(appSource).toMatch(/const rejected = cv\.rejectedSeq;\s*const saved = await cv\.flush\(\);\s*if \(cv\.rejectedSeq === rejected\) return saved \? "ok" : "retry";\s*await cv\.reloadFromServer\(\);\s*return "rejected";/);
  expect(appSource).toContain('if (saved === "rejected") { lastAi = { kind, company, regen: r }; agentFeedback.value = { kind: "error", text: aiRejected(kind) }; return; }');
  expect(appSource).toContain('else if (saved === "rejected") { aiSaveFailed.value = null; agentFeedback.value = { kind: "error", text: aiRejected(f.kind) }; }');
  expect(appSource).toContain("for (const id of alive) cv.addLink(id, cardId);");
  // 같은 실행을 가리키는 카드가 이미 있으면 새로 놓지 않는다(중복 실행 응답)
  expect(appSource).toContain("if (same) { finalizeAi(kind, same.id, sid, cid); return; }");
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

it("애널리스트 의견 카드의 근거 선에도 메모를 달 수 없고, add_analyst_view와 근거 선이 같은 묶음으로 간다", () => {
  const cv = setup();
  const id = cv.addAnalystView(3, "B2B 성장 속 비용 관리", ["a", "없음"], { x: 10, y: 20 });
  expect(cv.cards.find((c) => c.id === id)).toMatchObject({ kind: "analyst_view", analystViewRunId: 3, text: "B2B 성장 속 비용 관리", x: 10, y: 20 });
  expect(cv.queue.map((e) => e.type)).toEqual(["add_analyst_view", "add_link"]);  // 없는 카드에는 긋지 않는다
  const ev = cv.links.find((l) => l.source === "a" && l.target === id)!;
  cv.setLinkMemo(ev.id, "설명");
  expect(ev.memo).toBeUndefined();
  expect(cv.error).toBe(SUMMARY_LINK_NO_MEMO);
  cv.updateAnalystView(id, 4, "새 제목");
  expect(cv.queue.at(-1)).toMatchObject({ type: "update_analyst_view", card_id: id, analystViewRunId: 4, text: "새 제목" });
  cv.updateAnalystView("s", 5, "요약 카드는 바꾸지 않음");
  expect(cv.cards.find((c) => c.id === "s")).toMatchObject({ kind: "summary", summaryRunId: 7 });
});

it("연간 인사이트를 옮기면 근거 테이블 카드 · 의견 카드 · 근거 선이 한 묶음이고 되돌리기 한 번에 모두 빠진다(#658)", async () => {
  const cv = setup();
  const before = { cards: cv.cards.length, links: cv.links.length };
  const ids = ["v2:perf_combo:SKT:y:consolidated:eok", "v2:capex_combo:SKT:y:consolidated:eok"].map((p, i) => cv.addDash(p, { x: 0, y: i * 400 }));
  const id = cv.addAnalystView("annual-SKT-2025", "연간", ids, { x: 720, y: 0 });
  expect(cv.links.filter((l) => l.target === id).map((l) => l.source)).toEqual(ids);
  expect(cv.queue.map((e) => e.type)).toEqual(["add_dash", "add_dash", "add_analyst_view", "add_link", "add_link"]);
  await Promise.resolve();  // 같은 동기 실행이 끝나면 되돌리기 한 칸이 닫힌다
  cv.undo();
  expect({ cards: cv.cards.length, links: cv.links.length }).toEqual(before);
});

it("연간 결과 옮기기(#679): 서버에 먼저 알린 카드 ID로 표 카드를 놓는다", () => {
  const cv = setup();
  const id = cv.addTableCard("20250314000111:D320000", [5], [0], 0, { x: 0, y: 0 }, undefined, "11111111-1111-4111-8111-111111111111");
  expect(id).toBe("11111111-1111-4111-8111-111111111111");
  expect(cv.queue.at(-1)).toMatchObject({ type: "add_card", card_id: id, table_id: "20250314000111:D320000", rows: [5], cols: [0] });
});
