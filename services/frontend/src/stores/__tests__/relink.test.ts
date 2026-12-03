import { beforeEach, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { useCanvas } from "../canvas";

vi.mock("../../sync/config", () => ({ SYNC_MODE: "server", FILING_SYNC_MODE: "local", API_BASE: "", accessToken: () => "jwt", setAccessToken: () => {} }));

beforeEach(() => {
  vi.stubGlobal("window", { setTimeout: () => 0 });  // 조작 묶음 전송 타이머는 이 테스트와 무관
  setActivePinia(createPinia());
});

const card = (id: string) => ({ id, kind: "memo" as const, author: "이재무", authorId: 1, text: id, x: 0, y: 0 });
function setup(role: "owner" | "view" = "owner") {
  const cv = useCanvas();
  Object.assign(cv, { canvasId: "5", serverRole: role, author: "이재무", user: { id: 1, employeeNo: "1001", name: "이재무", dept: "" },
    cards: ["a", "b", "c", "d"].map(card),
    links: [
      { id: "mine", source: "a", target: "b", memo: "내 선 메모", memoBy: "이재무", memoById: 1 },
      { id: "other", source: "c", target: "d", memo: "남의 선 메모", memoBy: "박망", memoById: 2 },
      { id: "bare", source: "a", target: "d" },
    ] });
  return cv;
}
const ends = (cv: ReturnType<typeof useCanvas>) => cv.links.map((l) => `${l.source}>${l.target}`);

it("선 다시 잇기: 새 ID를 돌려주고 내 선 메모를 옮긴다", () => {
  const cv = setup();
  const nid = cv.relink("mine", "a", "c");
  expect(nid).toBeTruthy();
  expect(cv.links.find((l) => l.id === "mine")).toBeUndefined();
  const moved = cv.links.find((l) => l.id === nid)!;
  expect([moved.source, moved.target, moved.memo, moved.memoById]).toEqual(["a", "c", "내 선 메모", 1]);
});

it("선 다시 잇기: 남의 선 메모 · 자기 자신 · 이미 있는 연결은 막고, 같은 두 카드의 방향 바꾸기는 허용", () => {
  const cv = setup();
  expect(cv.relink("other", "c", "a")).toBeUndefined();  // 남의 선 메모가 달림
  expect(cv.relink("bare", "a", "a")).toBeUndefined();   // 자기 자신
  expect(cv.relink("bare", "b", "a")).toBeUndefined();   // a-b 연결이 이미 있음(방향 무관)
  expect(ends(cv)).toEqual(["a>b", "c>d", "a>d"]);
  const nid = cv.relink("bare", "d", "a");               // 같은 두 카드, 방향만 바꿈
  expect(nid).toBeTruthy();
  expect(ends(cv)).toEqual(["a>b", "c>d", "d>a"]);
});

it("드래그 중 위치(nudge)는 로컬만 바꾸고 이벤트를 보내지 않는다. 보기 권한은 바꾸지 않음", () => {
  const cv = setup();
  const queued = cv.queue.length;
  cv.nudge("a", 120, 80);
  expect(cv.cards.find((c) => c.id === "a")).toMatchObject({ x: 120, y: 80 });
  expect(cv.queue.length).toBe(queued);

  setActivePinia(createPinia());
  const ro = setup("view");
  ro.nudge("a", 120, 80);
  expect(ro.cards.find((c) => c.id === "a")).toMatchObject({ x: 0, y: 0 });
});
