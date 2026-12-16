import { describe, expect, it } from "vitest";
import { format, parse } from "../router";

describe("router", () => {
  it("화면 상태와 hash가 서로 바뀐다", () => {
    for (const h of ["#/", "#/members", "#/data", "#/companies", "#/ai", "#/canvas/12", "#/canvas/12/analysis", "#/canvas/12/report", "#/canvas/cv%20x"]) expect(format(parse(h))).toBe(h);
  });
  it("비었거나 모르는 hash는 홈", () => {
    for (const h of ["", "#", "#/nope", "#/canvas", "#/canvas/", "#/canvas/%E0%A4%A", "#/canvas/%E0%A4%A/analysis"]) expect(parse(h)).toEqual({ canvasId: "", view: "canvas", homePage: "pages" });
  });
});
