import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { cardFamily, KIND_ICON } from "../cardKind";

const rd = (rel: string) => readFileSync(new URL(rel, import.meta.url), "utf8");
const css = (path: string) => rd(`../../styles/${path}`);
const node = (n: string) => rd(`../nodes/${n}Node.vue`);

describe("카드 색 계열(#689)", () => {
  it("공시 표 · 공시 원문은 회사색(co), 비교 · 대시보드는 회색, 나머지는 각자 색", () => {
    expect(cardFamily("table")).toBe("co");
    expect(cardFamily("doc", "dart")).toBe("co");
    expect(cardFamily("compare")).toBe("gray");
    expect(cardFamily("chart")).toBe("gray");
    expect(cardFamily("dash")).toBe("gray");
    expect(cardFamily("doc", "ir")).toBe("ir");
    expect(cardFamily("doc", "prelim")).toBe("ir");
    expect(cardFamily("doc", "ar")).toBe("ir");
    expect(cardFamily("doc", "news")).toBe("news");
    expect(cardFamily("doc", "internal")).toBe("int");
    expect(cardFamily("memo")).toBe("memo");
    expect(cardFamily("summary")).toBe("summary");
    expect(cardFamily("analyst_view")).toBe("analyst");
    expect(cardFamily("doc", undefined)).toBe("gray");
  });

  it("요약 · 애널리스트는 서로 다른 색이고 라이트 · 다크 토큰이 모두 있다", () => {
    const sem = css("tokens/semantic.css");
    for (const k of ["summary", "analyst"]) expect(sem.match(new RegExp(`--card-accent-${k}:`, "g"))?.length).toBe(2);
    const prim = css("tokens/primitive.css");
    expect(prim).toContain("--p-teal-650: #0B7285");
    expect(prim).toContain("--p-blue-650: #1F5FCC");
    expect(sem).toMatch(/--card-accent-summary: var\(--p-teal-650\)/);
    expect(sem).toMatch(/--card-accent-analyst: var\(--p-blue-650\)/);
  });

  it("모든 카드 뿌리에 색 계열(data-k)이 붙고 공시 카드는 회사(data-cc)도 붙는다", () => {
    for (const n of ["Table", "Doc", "Compare", "Dash", "Memo", "Summary", "AnalystView"]) expect(node(n), n).toMatch(/<section[^>]*class="card[^"]*"[^>]*data-k=|<section[^>]*class="card[^"]*"[^>]*:data-k=/);
    expect(node("Table")).toContain(':data-cc="t ? companyLabel(t.company) : undefined"');
    expect(node("Doc")).toContain(":data-cc=\"d.kind === 'dart' ? companyLabel(d.company) : undefined\"");
    expect(node("Compare")).toContain('data-k="gray"');
    expect(node("Dash")).toContain('data-k="gray"');
  });

  it("공시 카드 앞 표시는 회사 이름 하나(회사색), 비교 · 대시보드 배지는 회색, 요약 · 애널리스트는 자기 이름 배지", () => {
    expect(node("Table")).toContain('<span class="co" :data-co="companyLabel(t.company)">{{ companyLabel(t.company) }}</span>');
    expect(node("Doc")).toContain('{{ d.kind === "dart" ? companyLabel(d.company) : KIND_LABEL[d.kind] }}');
    expect(css("primitives.css")).toContain('.kind[data-kind="dart"][data-co="KT"] { --src: var(--chart-2);');
    expect(css("domains/canvas.css")).not.toMatch(/\.card\.cmp > header \.co \{[^}]*brand-primary/);
    expect(node("Summary")).toContain('<span class="kind" data-kind="summary">AI 요약</span>');
    expect(node("AnalystView")).toContain('<span class="kind" data-kind="analyst">애널리스트</span>');
  });

  it("윗 힌트 3px는 윗 테두리 1px + 안쪽 2px ::before(카드 색 --k)라 둥근 모서리까지 색이 이어지고, 고른 카드 링은 카드 색이다. 전체 너비 띠 · 탭은 없다", () => {
    const ws = css("domains/workspace.css");
    expect(ws).toMatch(/\.cview \.card\[data-k\] \{\s*position: relative;\s*border-top-color: var\(--k\);/);
    expect(ws).toMatch(/\.cview \.card\[data-k\]::before \{[^}]*height: 2px;[^}]*background: var\(--k\)/);
    expect(ws).not.toMatch(/border-width: 3px 1px 1px/);
    expect(ws).toMatch(/\.card\[data-k\]\.focus::before \{\s*display: none;/);
    expect(ws).toMatch(/\.card\[data-k\]\.focus \{\s*border-color: var\(--k\);\s*box-shadow: 0 0 0 1px var\(--k\)/);
    const all = ws + css("domains/canvas.css");
    expect(all).not.toContain(".ktab");
    expect(all).not.toContain("header::before");
    expect(all).not.toMatch(/linear-gradient\(var\(--k\)/);
    expect(all).not.toMatch(/\.card\.cmp \{\s*border-top/);
    expect(node("Table")).not.toContain("KindTab");
    for (const f of ["fin", "der"]) expect(css("primitives.css")).not.toContain(`[data-k="${f}"]`);
    for (const k of ["gray", "ir", "news", "int", "memo", "summary", "analyst", "co"]) expect(css("primitives.css")).toContain(`[data-k="${k}"]`);
  });

  it("배지 · 알약 글자는 색 50% + 제목색 50%로 어둡게(AA), 윗 힌트는 스크롤 상자에서도 고정(sticky)", () => {
    const prim = css("primitives.css"), canvas = css("domains/canvas.css"), ws = css("domains/workspace.css");
    expect(prim).toContain('.kind[data-kind="dart"][data-co="SKB"] { --src: var(--chart-4); color: color-mix(in srgb, var(--src) 50%, var(--text-strong)); }');
    expect(canvas).toContain('.card > header .co[data-co="KT"] { color: color-mix(in srgb, var(--chart-2) 50%, var(--text-strong)); }');
    expect(canvas).toMatch(/\.lend \.tag\[data-k\] \{[^}]*color: color-mix\(in srgb, var\(--k\) 50%, var\(--text-strong\)\)/);
    expect(ws).toMatch(/\.cview \.card\[data-k\]::before \{[^}]*position: sticky;\s*top: 0;[^}]*margin-bottom: -2px/);
  });

  it("하단 도크 비교 · 요약 · 애널리스트 아이콘은 KIND_ICON을 쓴다", () => {
    const app = rd("../../App.vue");
    for (const k of ["compare", "summary", "analyst"]) {
      expect(app).toContain(`v-html="KIND_ICON.${k}"`);
      expect(KIND_ICON[k as keyof typeof KIND_ICON]).toMatch(/</);
    }
  });
});

describe("고른 카드 목록 · Agent 첫 실행 안내(#689)", () => {
  it("목록은 알약 상자 없이 그라데이션 블러 위에 있고 Agent 안내 → 목록 → 하단 바 순서다", () => {
    const c = css("domains/canvas.css");
    const box = c.slice(c.indexOf(".selchips {"), c.indexOf(".selchips::before"));
    expect(box).not.toMatch(/border-radius|box-shadow|background:/);
    expect(c).toMatch(/\.selchips::before \{[^}]*backdrop-filter: blur\(10px\);[^}]*mask-image: radial-gradient/);
    const app = rd("../../App.vue");
    const slot = app.slice(app.indexOf('class="dock-slot"'));
    expect(slot.indexOf('class="stella-say agent-say"')).toBeLessThan(slot.indexOf("<SelectionChips"));
    expect(slot.indexOf("<SelectionChips")).toBeLessThan(slot.indexOf('<Transition name="dock-morph"'));
  });
  it("고른 카드 알약 태그는 카드 색(공시 = 회사색, 비교 · 대시보드 = 회색)이다", () => {
    expect(css("domains/canvas.css")).toMatch(/\.lend \.tag\[data-k\] \{\s*background: color-mix\(in srgb, var\(--k\) 15%, transparent\);/);
    expect(rd("../SelectionChips.vue")).toContain(':data-cc="it.cc"');
  });
  it("첫 실행 안내는 반투명 블러 패널이고 버튼은 [취소][계속(주 버튼)] 순서다", () => {
    expect(css("domains/workspace.css")).toMatch(/\.stella-say\.agent-say \{[^}]*padding: var\(--space-4\) var\(--space-6\);[^}]*backdrop-filter: blur\(16px\)/);
    expect(rd("../../App.vue")).toMatch(/dismissAgent">취소<\/button>\s*<button v-if="agentAsk\?\.type === 'note'" type="button" class="stella-retry primary" @click="confirmAgentNote">계속/);
  });
});

describe("카드 머리 정렬(#713)", () => {
  it("배지 · 제목 첫 줄 · 버튼이 같은 가운데 선이다: 위를 맞추고 제목 줄 높이를 배지 높이로", () => {
    const c = css("domains/canvas.css");
    expect(c).toMatch(/\n\.card > header \{\s*display: flex;\s*align-items: flex-start;/);
    expect(c).toMatch(/\.card > header \.t b \{[^}]*line-height: var\(--badge-h-md\);/);
    expect(c).toMatch(/\.card > header > :is\(button, label, \.hbtns\) \{\s*margin-block: calc\(\(var\(--badge-h-md\) - var\(--btn-h-sm\)\) \/ 2\);/);
    expect(c).not.toMatch(/\.card:is\(\.summary, \.analyst\) > header \{/);
  });
});
