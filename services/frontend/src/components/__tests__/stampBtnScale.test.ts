// 도장 모서리 버튼 배율(#884, #888): 화면에서 원래 크기를 지키되, 많이 줄이거나 도장이 작으면 함께 작아져 도장을 덮지 않는다.
import { expect, it } from "vitest";
import { STAMP_SIZE, STAMP_SIZE_MAX, STAMP_SIZE_MIN } from "../../stores/stamps";
import { stampBtnScale } from "../stamps";

it("확대 · 약한 축소에서는 화면 크기를 지키고, 그보다 줄이거나 도장이 작으면 도장 지름의 절반을 넘지 않는다", () => {
  for (const zoom of [2, 1, 0.8]) expect(20 * stampBtnScale(zoom) * zoom).toBeCloseTo(20);
  for (const size of [STAMP_SIZE_MIN, STAMP_SIZE, STAMP_SIZE_MAX]) for (const zoom of [1, 0.5, 0.2]) expect(20 * stampBtnScale(zoom, size)).toBeLessThan(size / 2);
});
