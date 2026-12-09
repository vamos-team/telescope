import { describe, expect, it } from "vitest";
import { CARD_MAX_W, DOC_REPORT_MAX_W, clampSize, fitToMax, maxWidthOf, readMax } from "../cardSize";

describe("카드 크기 제한(#691)", () => {
  it("끌어 정한 크기는 최소~최대 안으로 맞춘다", () => {
    expect(clampSize(100, 340, 560)).toBe(340);
    expect(clampSize(450, 340, 560)).toBe(450);
    expect(clampSize(9999, 340, 560)).toBe(560);
  });

  it("최대가 최소보다 작으면 최소가 이긴다", () => {
    expect(clampSize(200, 100, 80)).toBe(100);
  });

  it("최대에 닿은 뒤에는 왼쪽 · 위 변의 위치 보정도 멈춘다", () => {
    // resizeCard: sx = sh0.x - (w - w0). 최대로 맞춘 w를 쓰므로 더 끌어도 보정이 늘지 않는다
    const w0 = 400, max = 560;
    const shift = (drag: number) => -(clampSize(w0 + drag, 340, max) - w0);
    expect(shift(100)).toBe(-100);
    expect(shift(160)).toBe(-160);
    expect(shift(500)).toBe(-160);
  });

  it("내용이 줄어 최대가 작아지면 현재 크기를 최대로 줄이고, 아니면 그대로 둔다", () => {
    expect(fitToMax(700, 500)).toBe(500);
    expect(fitToMax(300, 500)).toBe(300);
    expect(fitToMax(300, Number.POSITIVE_INFINITY)).toBe(300);
  });

  it("종류별 최대 폭: 보고서형 문서만 넓다", () => {
    expect(maxWidthOf("doc")).toBe(CARD_MAX_W.doc);
    expect(maxWidthOf("doc", true)).toBe(DOC_REPORT_MAX_W);
    expect(maxWidthOf("summary", true)).toBe(CARD_MAX_W.summary);
    expect(DOC_REPORT_MAX_W).toBeGreaterThan(CARD_MAX_W.doc);
  });

  it("CSS 변수가 없으면 제한 없음으로 읽는다", () => {
    const fake = (v: string) => ({ getPropertyValue: () => v }) as unknown as CSSStyleDeclaration;
    expect(readMax(fake(""), "--card-max-h")).toBe(Number.POSITIVE_INFINITY);
    expect(readMax(fake(" 420px"), "--card-max-h")).toBe(420);
  });
});
