// 따라가기 영역 계산(#637): 보내는 쪽의 보이는 영역과 받는 쪽의 맞춤이 창 크기가 달라도 같은 범위를 가리키는지 본다.
import { expect, it } from "vitest";
import { fitRect, sameLens, sameRect, sameShared, sharedLens, sharedRect, visibleRect } from "../viewportSync";

it("보이는 영역은 뷰포트 이동 · 확대를 되돌린 캔버스 좌표 사각형이다", () => {
  expect(visibleRect({ x: 100, y: -50, zoom: 2 }, { width: 1600, height: 900 }))
    .toEqual({ x: -50, y: 25, width: 800, height: 450 });
  expect(visibleRect({ x: 0, y: 0, zoom: 1 }, { width: 0, height: 900 })).toBeNull();  // 숨겨진 캔버스
});

it("같은 비율의 창이면 보낸 사람과 같은 뷰포트가 되고, 받은 영역을 다시 재면 원래 영역이다", () => {
  const sender = { x: 100, y: -50, zoom: 2 };
  const rect = visibleRect(sender, { width: 1600, height: 900 })!;

  const same = fitRect(rect, { width: 1600, height: 900 }, 0.2, 2)!;
  expect(same.x).toBeCloseTo(100);
  expect(same.y).toBeCloseTo(-50);
  expect(same.zoom).toBeCloseTo(2);

  const half = fitRect(rect, { width: 800, height: 450 }, 0.2, 2)!;  // 창이 절반이면 확대도 절반, 같은 범위
  expect(half.zoom).toBeCloseTo(1);
  const seen = visibleRect(half, { width: 800, height: 450 })!;
  expect(sameRect(seen, rect)).toBe(true);
});

it("비율이 다르면 영역 전체가 들어오게 맞추고 가운데를 맞춘다", () => {
  const rect = { x: 0, y: 0, width: 1000, height: 500 };
  const v = fitRect(rect, { width: 500, height: 500 }, 0.2, 2)!;  // 세로로 긴 창: 가로에 맞춤

  expect(v.zoom).toBeCloseTo(0.5);
  const seen = visibleRect(v, { width: 500, height: 500 })!;
  expect(seen.x).toBeCloseTo(0);
  expect(seen.width).toBeCloseTo(1000);
  expect(seen.y + seen.height / 2).toBeCloseTo(250);  // 세로 가운데
});

it("확대 비율은 캔버스 허용 범위로 자른다", () => {
  expect(fitRect({ x: 0, y: 0, width: 10, height: 10 }, { width: 1000, height: 1000 }, 0.2, 2)!.zoom).toBe(2);
  expect(fitRect({ x: 0, y: 0, width: 100000, height: 100000 }, { width: 1000, height: 1000 }, 0.2, 2)!.zoom).toBe(0.2);
  expect(fitRect({ x: 0, y: 0, width: 0, height: 10 }, { width: 1000, height: 1000 }, 0.2, 2)).toBeNull();
});

it("0.5 안쪽 차이는 같은 영역으로 본다", () => {
  const a = { x: 0, y: 0, width: 100, height: 100 };
  expect(sameRect(a, { x: 0.3, y: -0.2, width: 100.4, height: 99.7 })).toBe(true);
  expect(sameRect(a, { x: 1, y: 0, width: 100, height: 100 })).toBe(false);
  expect(sameRect(null, null)).toBe(true);
  expect(sameRect(a, null)).toBe(false);
});

it("창 비율이 다른 두 사람이 서로 따라가도 주고받는 영역이 커지지 않는다", () => {
  const A = { width: 1440, height: 900 }, B = { width: 1180, height: 820 };
  const fit = (r: Parameters<typeof fitRect>[0], s: typeof A) => visibleRect(fitRect(r, s, 0.2, 2)!, s);
  // 예전 방식: 내 창 영역을 알리면 한 번 주고받을 때마다 영역이 넓어진다
  let r = { x: 0, y: 0, width: 1440, height: 900 };
  for (let i = 0; i < 6; i++) r = fit(fit(r, B)!, A)!;
  expect(r.width).toBeGreaterThan(1440 * 1.5);
  // 따라가는 중에는 대상 영역을 그대로 알리므로 처음 영역이 유지된다
  const start = { x: 0, y: 0, width: 1440, height: 900 };
  let shared = start;
  for (let i = 0; i < 6; i++) shared = sharedRect(shared, fit(shared, i % 2 ? A : B))!;
  expect(shared).toEqual(start);
  expect(sharedRect(null, start)).toBe(start);  // 따라가지 않으면 내 창 영역
});

it("돋보기 상태(#965): 같은 카드인지 보고, 영역이 같아도 돋보기가 다르면 다른 값이다", () => {
  const r = { x: 0, y: 0, width: 800, height: 600 };
  expect(sameLens(null, undefined)).toBe(true);
  expect(sameLens({ cardId: "a" }, { cardId: "a" })).toBe(true);
  expect(sameLens({ cardId: "a" }, null)).toBe(false);
  expect(sameShared({ ...r, lens: null }, { ...r, lens: null })).toBe(true);
  expect(sameShared({ ...r, lens: null }, { ...r, lens: { cardId: "a" } })).toBe(false);
  expect(sameShared({ ...r, lens: { cardId: "a" } }, { ...r, x: 10, lens: { cardId: "a" } })).toBe(false);
});

it("알릴 돋보기(#965): 따라가는 중이면 대상의 돋보기를 넘기고(없으면 없음), 아니면 내 돋보기다", () => {
  expect(sharedLens(false, null, "6f1d2c3b-4a5e-4f60-8b7c-9d0e1f2a3b4c")).toEqual({ cardId: "6f1d2c3b-4a5e-4f60-8b7c-9d0e1f2a3b4c" });
  expect(sharedLens(false, "x", null)).toBeNull();
  expect(sharedLens(true, "x", "6f1d2c3b-4a5e-4f60-8b7c-9d0e1f2a3b4c")).toEqual({ cardId: "x" });  // 이어 따라가기: C가 A의 돋보기를 본다
  expect(sharedLens(true, null, "6f1d2c3b-4a5e-4f60-8b7c-9d0e1f2a3b4c")).toBeNull();                 // 대상이 끄면 내 것도 알리지 않는다
});

