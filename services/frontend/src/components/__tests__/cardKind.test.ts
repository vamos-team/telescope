import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { cardChip, DOC_CHIP, KIND_ICON, MISSING_CHIP } from "../cardKind";
import { KIND_LABEL } from "../../api";

const css = (path: string) => readFileSync(new URL(`../../styles/${path}`, import.meta.url), "utf8");

describe("카드 종류 칩(#689)", () => {
  it("카드 종류마다 계열 · 아이콘 · 이름이 정해진다", () => {
    expect(cardChip("table")).toMatchObject({ family: "fin", icon: "table", label: "공시 표" });
    expect(cardChip("compare")).toMatchObject({ family: "der", icon: "compare" });
    expect(cardChip("dash")).toMatchObject({ family: "der", icon: "dash" });
    expect(cardChip("memo")).toMatchObject({ family: "memo", icon: "memo" });
    expect(cardChip("summary")).toMatchObject({ family: "ai", icon: "summary" });
    expect(cardChip("analyst_view")).toMatchObject({ family: "ai", icon: "analyst" });
  });

  it("같은 계열 안은 아이콘으로 가른다", () => {
    expect(cardChip("table").icon).not.toBe(cardChip("doc", "dart").icon);
    expect(cardChip("compare").icon).not.toBe(cardChip("dash").icon);
    expect(cardChip("summary").icon).not.toBe(cardChip("analyst_view").icon);
  });

  it("문서는 문서 종류로 정하고 이름이 문서 종류 이름과 같다", () => {
    for (const [kind, label] of Object.entries(KIND_LABEL)) expect(DOC_CHIP[kind].label).toBe(label);
    expect(cardChip("doc", "ir").family).toBe("ir");
    expect(cardChip("doc", "ar").family).toBe("ir");
    expect(cardChip("doc", "prelim").family).toBe("ir");
    expect(cardChip("doc", "news").family).toBe("news");
    expect(cardChip("doc", "internal").family).toBe("int");
    expect(cardChip("doc", "dart").family).toBe("fin");
    expect(cardChip("doc", undefined).family).toBe("fin");
    expect(MISSING_CHIP.family).toBe("bad");
  });

  it("예전 시각화(chart) 카드는 비교 카드로 보인다", () => {
    expect(cardChip("chart")).toEqual(cardChip("compare"));
  });

  it("쓰는 아이콘은 모두 그림이 있다", () => {
    const names = new Set([...Object.values(DOC_CHIP), MISSING_CHIP, ...["table", "compare", "dash", "memo", "summary", "analyst_view"].map((k) => cardChip(k))].map((c) => c.icon));
    for (const n of names) expect(KIND_ICON[n]).toMatch(/</);
  });

  it("계열 7색 + 위험이 라이트 · 다크 토큰으로 모두 정의돼 있다", () => {
    const sem = css("tokens/semantic.css");
    for (const f of ["fin", "der", "ir", "news", "int", "memo", "ai"]) {
      expect(sem.match(new RegExp(`--card-kind-${f}:`, "g"))?.length).toBe(2);
      expect(sem.match(new RegExp(`--card-kind-${f}-fill:`, "g"))?.length).toBe(2);
      expect(css("primitives.css")).toContain(`[data-k="${f}"]`);
    }
  });

  it("카드 종류를 테두리 윗선으로 나타내지 않는다(#560)", () => {
    const canvas = css("domains/canvas.css"), ws = css("domains/workspace.css");
    expect(canvas).not.toMatch(/\.card\[data-src="dart"\]\s*\{/);
    expect(canvas).not.toMatch(/\.card\.doc\[data-kind\]\s*\{/);
    expect(canvas).not.toMatch(/\.card\.cmp\s*\{\s*border-top/);
    expect(ws + canvas).not.toMatch(/\.card\.doc\.missing\s*\{\s*border-top-color/);
  });
});
