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

it("단축키: 입력 중에는 캔버스 되돌리기가 끼어들지 않는다", () => {
  const k = (o: Partial<KeyboardEvent>) => ({ key: "z", code: "KeyZ", ctrlKey: false, metaKey: false, shiftKey: false, altKey: false, ...o });
  expect(undoShortcut(k({ metaKey: true }), false)).toBe("undo");
  expect(undoShortcut(k({ ctrlKey: true, shiftKey: true, key: "Z" }), false)).toBe("redo");
  expect(undoShortcut(k({ ctrlKey: true }), true)).toBeNull();
  expect(undoShortcut(k({}), false)).toBeNull();
});
