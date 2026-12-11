// 도장(#245): 카드와 따로 두고, 찍은 사람만 옮기고 지운다(서버 K005와 같음). 생성 컨텍스트 · 활동 로그 · 되돌리기와 무관하다
import { beforeEach, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { STAMP_KINDS, STAMP_NAMES, isStampKind, useCanvas } from "../canvas";
import { applyRemote } from "../../sync/apply";
import { fromServerEvent, toServerEvent } from "../../sync/protocol";
import { fromSnapshot } from "../../sync/snapshot";
import { stampSrc, stampSrcset } from "../../components/stamps";
import type { CanvasSnapshot } from "../../sync/http";

vi.mock("../../sync/config", () => ({ SYNC_MODE: "server", FILING_SYNC_MODE: "local", API_BASE: "", accessToken: () => "jwt", setAccessToken: () => {} }));

beforeEach(() => {
  vi.stubGlobal("window", { setTimeout: () => 0 });
  setActivePinia(createPinia());
});

function setup() {
  const cv = useCanvas();
  Object.assign(cv, { canvasId: "5", serverRole: "owner", author: "이재무", user: { id: 1, employeeNo: "1001", name: "이재무", dept: "" },
    stamps: [{ id: "other", stamp: "like", x: 0, y: 0, author: "박망", authorId: 2 }] });
  return cv;
}

it("내 도장을 찍고 옮기고 지우며, 남의 도장은 소유자여도 건드리지 못한다", () => {
  const cv = setup();
  const id = cv.addStamp("idea", { x: 10, y: 20 });
  expect(cv.stamps.find((s) => s.id === id)).toMatchObject({ stamp: "idea", x: 10, y: 20, author: "이재무", authorId: 1 });
  expect(cv.queue.at(-1)).toMatchObject({ type: "add_stamp", card_id: id, stamp: "idea", x: 10, y: 20 });

  cv.moveStamp(id, 100, 50);
  cv.moveStamp("other", 999, 999);
  cv.removeStamp("other");
  expect(cv.stamps.find((s) => s.id === id)).toMatchObject({ x: 100, y: 50 });
  expect(cv.stamps.find((s) => s.id === "other")).toMatchObject({ x: 0, y: 0 });

  cv.removeStamp(id);
  expect(cv.stamps.map((s) => s.id)).toEqual(["other"]);
  expect(cv.queue.map((e) => e.type)).toEqual(["add_stamp", "move_card", "remove_card"]);
  expect(cv.cards).toEqual([]);  // 카드 목록과 섞이지 않는다
});

it("도장은 생성 컨텍스트 번호 · 활동 로그 · 되돌리기에 들어가지 않는다", () => {
  const cv = setup();
  const rev = cv.rev;
  const id = cv.addStamp("best", { x: 0, y: 0 });
  cv.moveStamp(id, 5, 5);
  cv.removeStamp(id);
  expect(cv.rev).toBe(rev);
  expect(cv.activity).toEqual([]);
  cv.undo();
  expect(cv.stamps.map((s) => s.id)).toEqual(["other"]);
});

it("보기 권한은 도장을 찍지 못하고, 전체 지우기는 도장도 지운다", () => {
  const cv = setup();
  cv.serverRole = "view";
  expect(cv.addStamp("like", { x: 0, y: 0 })).toBe("");
  cv.serverRole = "owner";
  cv.clear();
  expect(cv.stamps).toEqual([]);
});

it("다른 사람의 도장 찍기 · 옮기기 · 지우기를 화면에 반영하고, 모르는 종류는 버린다", () => {
  const s = { cards: [], links: [], stamps: [] as ReturnType<typeof useCanvas>["stamps"] };
  expect(applyRemote(s, fromServerEvent({ type: "add_stamp", cardId: "s1", stamp: "thanks", x: 3, y: 4 }), "박망", 2)).toBe(true);
  expect(applyRemote(s, fromServerEvent({ type: "add_stamp", cardId: "s2", stamp: "love", x: 0, y: 0 }), "박망", 2)).toBe(false);
  expect(s.stamps).toEqual([{ id: "s1", stamp: "thanks", x: 3, y: 4, author: "박망", authorId: 2 }]);
  applyRemote(s, fromServerEvent({ type: "move_card", cardId: "s1", x: 30, y: 40 }), "박망", 2);
  expect(s.stamps[0]).toMatchObject({ x: 30, y: 40 });
  expect(applyRemote(s, fromServerEvent({ type: "remove_card", cardId: "s1" }), "박망", 2)).toBe(true);
  expect(s.stamps).toEqual([]);
  // 서버로는 card_id → cardId, 도장 종류 · 위치를 그대로 보낸다
  expect(toServerEvent({ type: "add_stamp", card_id: "s3", stamp: "fix", x: 1, y: 2 })).toEqual({ type: "add_stamp", cardId: "s3", stamp: "fix", x: 1, y: 2 });
});

it("내 도장의 크기를 범위 안의 정수로 바꾸고, 남의 도장은 건드리지 못한다", () => {
  const cv = setup(), rev = cv.rev;
  const id = cv.addStamp("idea", { x: 10, y: 20 });
  const size = () => cv.stamps.find((s) => s.id === id)?.size;
  expect(size()).toBeUndefined();  // 바꾼 적 없으면 기본 크기
  cv.resizeStamp(id, 72);
  expect(cv.queue.map((e) => e.type)).toEqual(["add_stamp"]);  // 기본 크기 그대로면 보내지 않는다
  cv.resizeStamp(id, 100.4);
  expect(size()).toBe(100);
  expect(cv.queue.at(-1)).toMatchObject({ type: "resize_stamp", card_id: id, size: 100 });
  expect(toServerEvent(cv.queue.at(-1)!)).toEqual({ type: "resize_stamp", cardId: id, size: 100 });
  cv.resizeStamp(id, 999); expect(size()).toBe(216);
  cv.resizeStamp(id, 1); expect(size()).toBe(36);
  expect(cv.stamps.find((s) => s.id === id)).toMatchObject({ x: 10, y: 20 });

  cv.resizeStamp("other", 100);
  expect(cv.stamps.find((s) => s.id === "other")?.size).toBeUndefined();
  expect(cv.rev).toBe(rev);
  expect(cv.activity).toEqual([]);
});

it("다른 사람이 바꾼 도장 크기와 열기 응답의 크기를 반영한다", () => {
  const s = { cards: [], links: [], stamps: [{ id: "s1", stamp: "like" as const, x: 0, y: 0, author: "박망", authorId: 2 }] as ReturnType<typeof useCanvas>["stamps"] };
  expect(applyRemote(s, fromServerEvent({ type: "resize_stamp", cardId: "s1", size: 144 }), "박망", 2)).toBe(true);
  expect(s.stamps[0].size).toBe(144);
  expect(applyRemote(s, fromServerEvent({ type: "resize_stamp", cardId: "s1" }), "박망", 2)).toBe(false);
  expect(applyRemote(s, fromServerEvent({ type: "resize_stamp", cardId: "없음", size: 100 }), "박망", 2)).toBe(false);
  const snap = { meta: {}, links: [], lastSeq: 1, warnings: [], cards: [{ id: "s1", kind: "stamp", stamp: "checked", size: 144, x: 5, y: 6, createdBy: { id: 2, name: "박망" } }] } as unknown as CanvasSnapshot;
  expect(fromSnapshot(snap, (u) => u?.name ?? "?").stamps[0].size).toBe(144);
});

it("서버 스냅숏의 stamp 카드는 카드가 아니라 도장으로 모은다", () => {
  const snap = { meta: {}, links: [], lastSeq: 1, warnings: [], cards: [
    { id: "s1", kind: "stamp", stamp: "checked", x: 5, y: 6, createdBy: { id: 2, name: "박망" } },
    { id: "s2", kind: "stamp", stamp: "nope", x: 0, y: 0 },
    { id: "m", kind: "memo", text: "메모", x: 0, y: 0, createdBy: { id: 1, name: "이재무" } },
  ] } as unknown as CanvasSnapshot;
  const { cards, stamps } = fromSnapshot(snap, (u) => u?.name ?? "?");
  expect(cards.map((c) => c.id)).toEqual(["m"]);
  expect(stamps).toEqual([{ id: "s1", stamp: "checked", x: 5, y: 6, author: "박망", authorId: 2 }]);
});

it("도장 10종 모두 이름과 캐릭터 6명의 그림이 있다", () => {
  expect(STAMP_KINDS).toHaveLength(10);
  for (const k of STAMP_KINDS) {
    expect(STAMP_NAMES[k]).toBeTruthy();
    expect(isStampKind(k)).toBe(true);
    for (const ch of ["penguin", "carrot", "fox", "rabbit", "elephant", "tiger"]) {
      expect(stampSrc(ch, k)).not.toBe("");
      expect(stampSrcset(ch, k).split(", ").map((v) => v.split(" ")).filter(([url, w]) => url && w).map(([, w]) => w)).toEqual(["96w", "160w", "256w", "512w"]);
    }
  }
  expect(isStampKind("love")).toBe(false);
});
