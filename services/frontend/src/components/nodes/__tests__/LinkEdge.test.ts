import { describe, expect, it, vi } from "vitest";
import { createSSRApp, defineComponent, h } from "vue";
import { renderToString } from "vue/server-renderer";

// A(왼쪽) → C(오른쪽) 사이에 B가 끼어 있는 배치
const box = (id: string, x: number, y: number) => ({ id, computedPosition: { x, y }, dimensions: { width: 400, height: 300 } });
const nodes = [box("a", 0, 0), box("b", 600, 0), box("c", 1200, 0)];

vi.mock("@vue-flow/core", async (orig) => {
  const actual = await orig<typeof import("@vue-flow/core")>();
  return {
    ...actual,
    useVueFlow: () => ({ findNode: (id: string) => nodes.find((n) => n.id === id), getNodes: { value: nodes } }),
    BaseEdge: defineComponent({ props: ["path"], setup: (p) => () => h("path", { d: p.path }) }),
    EdgeLabelRenderer: defineComponent({ setup: (_, { slots }) => () => slots.default?.() }),
  };
});

import { getBezierPath, Position } from "@vue-flow/core";
import LinkEdge from "../LinkEdge.vue";

// 컴포넌트 테스트 도구가 없어 SSR 문자열에서 선 경로(d)를 꺼낸다
const html = (style: "curve" | "step", memo?: string) => renderToString(createSSRApp(LinkEdge, {
  id: "e", source: "a", target: "c",
  sourceX: 0, sourceY: 0, targetX: 0, targetY: 0,
  sourcePosition: Position.Right, targetPosition: Position.Left,
  data: { style, memo },
}));
const render = async (style: "curve" | "step") => {
  const html = await renderToString(createSSRApp(LinkEdge, {
    id: "e", source: "a", target: "c",
    sourceX: 0, sourceY: 0, targetX: 0, targetY: 0,
    sourcePosition: Position.Right, targetPosition: Position.Left,
    data: { style },
  }));
  return /<path d="([^"]*)"/.exec(html)![1];
};

describe("LinkEdge", () => {
  it("곡선은 사이에 카드가 있어도 피하지 않고 두 연결점을 바로 잇는다", async () => {
    const [plain] = getBezierPath({ sourceX: 400, sourceY: 150, sourcePosition: Position.Right, targetX: 1200, targetY: 150, targetPosition: Position.Left });
    expect(await render("curve")).toBe(plain);
  });

  it("직각은 사이 카드를 피해 돌아간다", async () => {
    // 곧은 가로선(y=150)이면 B를 지나므로, 경로에 B 위·아래로 비켜난 y가 있어야 한다
    const ys = [...(await render("step")).matchAll(/[ML]\s*[\d.-]+[ ,]([\d.-]+)/g)].map((m) => Number(m[1]));
    expect(ys.some((y) => y < 0 || y > 300)).toBe(true);
  });

  it("곡선 메모 버튼은 사이 카드 B 위에 놓이지 않는다", async () => {
    const m = /translate\(([\d.-]+)px, ([\d.-]+)px\) scale/.exec(await html("curve", "메모"))!;
    const x = Number(m[1]);
    expect(x < 600 || x > 1000).toBe(true);
  });
});
