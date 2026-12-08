import { expect, it } from "vitest";
import { needsNewsLoad } from "../newsBrowse";

it("마지막으로 불러온 회사 키와 다르면(닫힌 사이 회사가 바뀌어도) 다시 부른다", () => {
  expect(needsNewsLoad("SKT", null, false, "")).toBe(true);
  expect(needsNewsLoad("SKT,KT", "SKT", true, "")).toBe(true);
  expect(needsNewsLoad("SKT", "SKT", true, "")).toBe(false);
});

it("같은 회사면 비었거나 실패했을 때만, 불러오는 중이 아니면 다시 부른다", () => {
  expect(needsNewsLoad("SKT", "SKT", false, "error")).toBe(true);
  expect(needsNewsLoad("SKT", "SKT", false, "")).toBe(true);
  expect(needsNewsLoad("SKT", "SKT", false, "loading")).toBe(false);
});
