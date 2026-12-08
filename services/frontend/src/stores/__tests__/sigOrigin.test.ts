import { beforeEach, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { useCanvas } from "../canvas";

beforeEach(() => {
  vi.stubGlobal("window", { setTimeout: () => 0 });
  setActivePinia(createPinia());
});

// 출처 표시(createdSource · cardPlanRunId)는 분석 지문에 들어가지 않는다(#569). 들어가면 이전에 저장한 분석이 낡은 것으로 보인다
it("출처 표시는 분석 지문을 바꾸지 않는다", () => {
  const cv = useCanvas();
  cv.cards = [{ id: "d", kind: "doc", docId: "x", x: 0, y: 0 }];
  const before = cv.sig;
  cv.cards = [{ id: "d", kind: "doc", docId: "x", x: 0, y: 0, createdSource: "stela", cardPlanRunId: 3 }];
  expect(cv.sig).toBe(before);
});
