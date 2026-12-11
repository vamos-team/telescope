import { afterEach, describe, expect, it, vi } from "vitest";
import { CARD_MAX_H_CAP, CARD_MAX_W, DOC_REPORT_MAX_W, cardFixedHeight, cardMinHeight, clampSize, fitToMax, maxHeightOf, maxWidthFor, maxWidthOf, overflows, readMax } from "../cardSize";

describe("카드 크기 제한(#691)", () => {
  afterEach(() => vi.unstubAllGlobals());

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

  it("내용이 아주 짧아도 최대 높이는 최소 높이보다 작아지지 않는다(끌 때 깜빡이지 않게)", () => {
    const minH = 190;  // 머리 + 꼬리 + 본문 최소 60
    const max = maxHeightOf(120, minH);
    expect(max).toBe(minH);
    expect(clampSize(150, minH, max)).toBe(minH);
    expect(fitToMax(minH, max)).toBe(minH);  // 지시자가 현재 높이(최소)를 다시 줄이지 않는다
  });

  it("최대 높이는 내용 높이를 따르되 상한을 넘지 않는다", () => {
    expect(maxHeightOf(400, 190)).toBe(400);
    expect(maxHeightOf(5000, 190)).toBe(CARD_MAX_H_CAP);
  });

  it("처음부터 상수보다 넓은 카드(열이 많은 표)는 그 폭까지 허용한다", () => {
    expect(maxWidthFor(900, 700)).toBe(900);
    expect(maxWidthFor(900, 1100)).toBe(1100);
    expect(clampSize(1100, 340, maxWidthFor(900, 1100))).toBe(1100);  // 끌기 시작해도 줄지 않는다
  });

  it("고정 부분 높이는 머리 · 꼬리 · 카드 메모 · 보고서 문서의 수치 표 묶음만 바깥 여백까지 센다", () => {
    const part = (cls: string, h: number) => ({ offsetHeight: h, matches: (sel: string) => sel.split(", ").some((q) => q.replace(/^\./, "").replace(":not(.card-body)", "") === cls) && !(cls === "card-body") });
    const card = { children: [part("header", 40), part("card-body", 300), part("doc-rest", 70), part("footer", 30), part("cmemo", 20)], offsetHeight: 500, clientHeight: 498 } as unknown as HTMLElement;
    const memo = card.children[4];
    vi.stubGlobal("getComputedStyle", (el: unknown) => (el === memo ? { marginTop: "8px", marginBottom: "10px" } : {}));
    // .card-body는 본문이라 세지 않는다. .doc-rest는 :not(.card-body)로 세고, .cmemo · header · footer도 센다
    expect(cardFixedHeight(card)).toBe(40 + 70 + 30 + 20 + 18);
    // 최소 높이에는 카드 테두리(2)와 본문 최소 높이(60)가 더해진다. 빠지면 맨 아래가 잘린다
    expect(cardMinHeight(card)).toBe(2 + 178 + 60);
  });

  it("칸이 넘칠 때만 카드 안 스크롤 대상으로 본다", () => {
    const box = { scrollWidth: 300, clientWidth: 300, scrollHeight: 200, clientHeight: 200 };
    expect(overflows(box)).toBe(false);
    expect(overflows({ ...box, scrollHeight: 201 })).toBe(false);  // 소수점 반올림 오차
    expect(overflows({ ...box, scrollHeight: 260 })).toBe(true);
    expect(overflows({ ...box, scrollWidth: 400 })).toBe(true);
  });
});
