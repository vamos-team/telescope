import { beforeEach, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { undoShortcut, useCanvas } from "../canvas";
import { applyPromptLayout } from "../../sync/promptLayout";

vi.mock("../../sync/config", () => ({ SYNC_MODE: "server", FILING_SYNC_MODE: "local", API_BASE: "", accessToken: () => "jwt", setAccessToken: () => {} }));

beforeEach(() => {
  vi.stubGlobal("window", { setTimeout: () => 0 });  // 조작 묶음 전송 타이머는 이 테스트와 무관
  setActivePinia(createPinia());
});

const tick = () => Promise.resolve();  // 같은 동기 실행의 조작만 한 묶음
function setup() {
  const cv = useCanvas();
  cv.closeServer();  // 앞 테스트의 기록을 비움
  Object.assign(cv, { canvasId: "5", serverRole: "owner", author: "이재무", user: { id: 1, employeeNo: "1001", name: "이재무", dept: "" },
    cards: [{ id: "a", kind: "memo", author: "이재무", authorId: 1, text: "처음", x: 0, y: 0 }], links: [] });
  return cv;
}
const sent = (cv: ReturnType<typeof useCanvas>) => cv.queue.map((e) => e.type);

it("되돌리기는 반대 이벤트를 보낸다: 올리기 → remove_card, 옮기기 → 이전 좌표, 메모 → 이전 글, 연결 → remove_link", async () => {
  const cv = setup();
  const id = cv.addDash("opi", { x: 10, y: 10 }); await tick();
  cv.nudge("a", 50, 50); cv.move("a", 100, 100); await tick();
  cv.editMemo("a", "고침"); await tick();
  const lid = cv.addLink("a", id)!; await tick();
  cv.queue = [];

  cv.undo();
  expect(cv.queue.at(-1)).toMatchObject({ type: "remove_link", link_id: lid });
  cv.undo();
  expect(cv.queue.at(-1)).toMatchObject({ type: "edit_memo", card_id: "a", text: "처음" });
  cv.undo();
  expect(cv.queue.at(-1)).toMatchObject({ type: "move_card", card_id: "a", x: 0, y: 0 });  // 끌기 전 좌표
  cv.undo();
  expect(cv.queue.at(-1)).toMatchObject({ type: "remove_card", card_id: id });
  expect(cv.cards.map((c) => c.id)).toEqual(["a"]);
  expect(sent(cv)).toEqual(["remove_link", "edit_memo", "move_card", "remove_card"]);
});

it("다시 실행은 되돌린 조작을 같은 ID로 다시 보내고, 새 조작을 하면 다시 실행 기록은 사라진다", async () => {
  const cv = setup();
  const id = cv.addDash("opi", { x: 10, y: 10 }); await tick();
  cv.undo(); cv.queue = [];
  cv.redo();
  expect(cv.queue).toMatchObject([{ type: "add_dash", card_id: id, panel: "opi" }]);
  expect(cv.cards.find((c) => c.id === id)).toMatchObject({ x: 10, y: 10 });

  cv.undo();
  cv.move("a", 5, 5); await tick();
  cv.queue = [];
  cv.redo();
  expect(cv.queue).toEqual([]);
});

it("AI 카드 구성으로 놓은 카드·연결은 한 번의 되돌리기로 모두 지운다", async () => {
  const cv = setup();
  const res = await applyPromptLayout(cv, {
    cards: [{ key: "p1", kind: "dash", panel: "opi" }, { key: "p2", kind: "dash", panel: "rev" }],
    links: [{ source: "p1", target: "p2" }], warnings: [],
  }, { existingRects: [] });
  await tick();
  expect(res.cardIds).toHaveLength(2);
  cv.queue = [];
  cv.undo();
  expect(sent(cv)).toEqual(["remove_link", "remove_card", "remove_card"]);
  expect(cv.cards.map((c) => c.id)).toEqual(["a"]);
});

it("프롬프트 메모 카드와 그 선, 저장 뒤 정렬(settle)까지 한 번의 되돌리기로 지운다(#677)", async () => {
  const cv = setup();
  const res = await applyPromptLayout(cv, {
    prompt: "SKT 영업이익 감소 원인",
    cards: [{ key: "p1", kind: "dash", panel: "opi" }, { key: "p2", kind: "dash", panel: "rev" }],
    links: [], warnings: [],
  }, { existingRects: [] });
  await tick();
  expect(res.memoId).toBeDefined();
  expect(cv.myNewMemo).toBeNull();  // 쓰는 중으로 열지 않는다
  for (const id of [res.memoId!, ...res.cardIds]) cv.settle(id, 500, 500);
  await tick();
  expect(cv.queue.filter((e) => e.type === "move_card")).toHaveLength(3);  // 정렬은 다른 사람에게도 보낸다
  cv.queue = [];
  cv.undo();
  expect(sent(cv)).toEqual(["remove_link", "remove_link", "remove_card", "remove_card", "remove_card"]);
  expect(cv.cards.map((c) => c.id)).toEqual(["a"]);
  cv.redo();
  expect(cv.cards.find((c) => c.id === res.memoId)).toMatchObject({ kind: "memo", x: 500, y: 500 });  // 정렬한 자리로
});

it("그사이 다른 사람이 바꿨으면 되돌리지 않고 안내한 뒤 기록에서 뺀다", async () => {
  const cv = setup();
  cv.move("a", 100, 100); await tick();
  cv.cards[0].x = 300;  // 다른 사람이 옮김(applyRemote)
  cv.queue = [];
  cv.undo();
  expect(cv.queue).toEqual([]);
  expect(cv.error).toContain("되돌릴 수 없습니다");
  cv.error = "";
  cv.undo();  // 항목이 빠져 더 되돌릴 것이 없다
  expect(cv.error).toBe("");
});

it("올린 카드에 기록에 없는 선이 닿았거나 다른 비교 카드가 원본으로 쓰면 지우지 않는다", async () => {
  const cv = setup();
  const id = cv.addDash("opi"); await tick();
  cv.links.push({ id: "other", source: "a", target: id });  // 다른 사람이 이음
  cv.queue = [];
  cv.undo();
  expect(cv.queue).toEqual([]);
  expect(cv.error).toContain("되돌릴 수 없습니다");

  const id2 = cv.addDash("rev"); await tick();
  cv.cards.push({ id: "cmp", kind: "compare", sources: [id2, "a"], x: 0, y: 0, version: 0 });  // 다른 사람의 비교 카드
  cv.queue = [];
  cv.undo();
  expect(cv.cards.some((c) => c.id === id2)).toBe(true);
  expect(cv.queue).toEqual([]);
});

it("묶음 중 하나라도 맞지 않으면 아무것도 되돌리지 않는다", async () => {
  const cv = setup();
  cv.addDash("opi"); cv.move("a", 100, 100); await tick();  // 한 묶음
  cv.cards[0].x = 300;  // 다른 사람이 a를 옮김
  cv.queue = [];
  cv.undo();
  expect(cv.queue).toEqual([]);
  expect(cv.cards).toHaveLength(2);
});

it("크기 조절 위치를 합친 nudge(track=false)는 끌기 전 좌표로 남지 않는다", async () => {
  const cv = setup();
  cv.nudge("a", 30, 30, false);
  cv.move("a", 100, 100); await tick();
  cv.queue = [];
  cv.undo();
  expect(cv.queue.at(-1)).toMatchObject({ type: "move_card", x: 30, y: 30 });
});

it("비교 카드에서 원본 표 빼기는 기록하지 않아 앞 조작이 되돌려진다", async () => {
  const cv = setup();
  cv.move("a", 100, 100); await tick();
  cv.cards.push(...["t1", "t2", "t3"].map((id) => ({ id, kind: "table" as const, tableId: id, rows: [], cols: [0], vcol: 0, edits: {}, sort: null, checked: false, x: 0, y: 0 })));
  cv.cards.push({ id: "cmp", kind: "compare", sources: ["t1", "t2", "t3"], x: 0, y: 0, version: 0 });
  cv.replaceCompareSources("cmp", ["t1", "t2"], { x: 0, y: 0 }); await tick();
  cv.queue = [];
  cv.undo();
  expect(sent(cv)).toEqual(["move_card"]);  // 새 비교 카드를 지우지 않고 앞의 이동을 되돌림
});

it("내가 지운 카드를 되돌리려 하면 원인을 단정하지 않는 문구로 안내한다", async () => {
  const cv = setup();
  const id = cv.addDash("opi"); await tick();
  cv.remove(id);
  cv.undo();
  expect(cv.error).toBe("캔버스가 그사이 바뀌어 되돌릴 수 없습니다. 이 항목은 되돌리기 기록에서 뺐습니다.");
});

it("다시 실행은 카드 구성 배치안 번호(cardPlanRunId)도 다시 보낸다", async () => {
  const cv = setup();
  const id = cv.addDash("opi", { x: 0, y: 0 }, 7); await tick();
  cv.undo(); cv.queue = [];
  cv.redo();
  expect(cv.queue).toMatchObject([{ type: "add_dash", card_id: id, cardPlanRunId: 7 }]);
});

it("단축키: 입력 중에는 캔버스 되돌리기가 끼어들지 않는다", () => {
  const k = (o: Partial<KeyboardEvent>) => ({ key: "z", code: "KeyZ", ctrlKey: false, metaKey: false, shiftKey: false, altKey: false, ...o });
  expect(undoShortcut(k({ metaKey: true }), false)).toBe("undo");
  expect(undoShortcut(k({ ctrlKey: true, shiftKey: true, key: "Z" }), false)).toBe("redo");
  expect(undoShortcut(k({ ctrlKey: true }), true)).toBeNull();
  expect(undoShortcut(k({}), false)).toBeNull();
});

it("자동 저장을 미루는 동안에는 조작마다 저장 타이머를 잡지 않고, 풀면 남은 조작을 한 번 보낸다(#712)", () => {
  const timers: number[] = [];
  vi.stubGlobal("window", { setTimeout: (_fn: () => void, ms: number) => { timers.push(ms); return timers.length; } });
  const cv = setup();
  cv.holdAutoFlush();
  cv.addDash("opi", { x: 10, y: 10 });
  cv.settle("a", 30, 30);
  expect(timers).toEqual([]);  // 놓기 · 정렬 중에는 자동 저장이 나가지 않는다
  cv.releaseAutoFlush();
  expect(timers).toEqual([150]);  // 남은 조작은 평소처럼 한 번 보낸다
  cv.queue = [];
  cv.holdAutoFlush();
  cv.releaseAutoFlush();
  expect(timers).toEqual([150]);  // 보낼 조작이 없으면 타이머를 잡지 않는다
  cv.move("a", 40, 40);
  expect(timers).toEqual([150, 150]);  // 푼 뒤에는 평소대로
});
