// 도장 지우기 버튼 배율(#884): 화면에서 원래 크기를 지키되, 많이 줄이면 도장과 함께 작아져 도장을 덮지 않는다.
import { expect, it } from "vitest";
import { STAMP_SIZE, stampDelScale } from "../stamps";

it("확대 · 약한 축소에서는 화면 크기를 지키고, 그보다 줄이면 도장 지름의 절반을 넘지 않는다", () => {
  for (const zoom of [2, 1, 0.8]) expect(20 * stampDelScale(zoom) * zoom).toBeCloseTo(20);
  for (const zoom of [0.5, 0.2]) expect(20 * stampDelScale(zoom)).toBeLessThan(STAMP_SIZE / 2);
});
