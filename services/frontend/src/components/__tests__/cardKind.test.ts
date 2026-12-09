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

  it("같은 계열 안은 탭 이름으로 가른다", () => {
    expect(cardChip("table").label).not.toBe(cardChip("doc", "dart").label);
    expect(cardChip("compare").label).not.toBe(cardChip("dash").label);
    expect(cardChip("summary").label).not.toBe(cardChip("analyst_view").label);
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

  it("도크 버튼용 아이콘은 모두 그림이 있다", () => {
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

import { cardCompanies, companyTags, dashCompany, type CompanyDeps } from "../cardCompany";

describe("카드 회사 태그(#689)", () => {
  const cards: Record<string, { kind: string; [k: string]: unknown }> = {
    t1: { kind: "table", tableId: "KT_Q1" }, t2: { kind: "table", tableId: "SKT_Q1" }, t3: { kind: "table", tableId: "LGU_Q1" },
  };
  const deps: CompanyDeps = {
    table: (id) => ({ KT_Q1: "KT", SKT_Q1: "SKT", LGU_Q1: "LGU+", SKB_Q1: "SK브로드밴드" })[id],
    doc: (id) => ({ d1: "SKT", d2: "3사" })[id],
    dash: (id) => (id === "peer" ? "3사" : "SKT"),
    card: (id) => cards[id],
  };
  it("표 · 문서 · 대시보드는 자기 회사, 메모 · AI 카드는 없다", () => {
    expect(cardCompanies({ kind: "table", tableId: "KT_Q1" }, deps)).toEqual(["KT"]);
    expect(cardCompanies({ kind: "doc", docId: "d1" }, deps)).toEqual(["SKT"]);
    expect(cardCompanies({ kind: "dash", panel: "peer" }, deps)).toEqual(["3사"]);
    expect(cardCompanies({ kind: "memo" }, deps)).toEqual([]);
    expect(cardCompanies({ kind: "summary" }, deps)).toEqual([]);
    expect(cardCompanies({ kind: "table", tableId: "없음" }, deps)).toEqual([]);  // 아직 못 받은 표
  });
  it("비교 카드는 근거 표들의 회사를 모은다", () => {
    expect(companyTags(cardCompanies({ kind: "compare", sources: ["t1", "t2"] }, deps))).toEqual([{ label: "SKT", co: "SKT" }, { label: "KT", co: "KT" }]);
    expect(companyTags(cardCompanies({ kind: "compare", sources: ["t1", "t2", "t3"] }, deps))).toEqual([{ label: "3사", co: "" }]);
  });
  it("태그: 순서 SKT · KT · LGU+ · SKB, SK브로드밴드는 SKB, 3사 공통은 중립 `3사`, 없으면 없음", () => {
    expect(companyTags(["KT", "SK브로드밴드", "SKT", "KT"]).map((t) => t.label)).toEqual(["SKT", "KT", "SKB"]);
    expect(companyTags(["3사 공통"])).toEqual([{ label: "3사", co: "" }]);
    expect(companyTags(["업계"])).toEqual([{ label: "3사", co: "" }]);
    expect(companyTags([])).toEqual([]);
  });
  it("대시보드 패널: 3사 비교 · 인사이트는 3사, 회사가 있으면 그 회사, 없으면 SKT", () => {
    expect(dashCompany({ title: "영업이익률 3사 비교 (2025)" })).toBe("3사");
    expect(dashCompany({ title: "2025년 3사 영업이익", insight: true })).toBe("3사");
    expect(dashCompany({ title: "KT 요약 재무상태표", company: "KT" })).toBe("KT");
    expect(dashCompany({ title: "주요 지표 (2025)" })).toBe("SKT");
  });
  it("회사 태그는 자료 검색과 같은 CompanyTag를 그대로 쓰고 따로 색을 두지 않는다", () => {
    const vue = readFileSync(new URL("../nodes/CardCompany.vue", import.meta.url), "utf8");
    expect(vue).toContain("<CompanyTag");
    expect(css("domains/canvas.css")).not.toMatch(/\.kco \.co-tag/);
  });
});

describe("카드 윗선 · 고름 링 색(#689)", () => {
  const nodes = ["Table", "Doc", "Compare", "Dash", "Memo", "Summary", "AnalystView"];
  it("모든 카드 뿌리에 종류 계열(data-k)이 붙는다", () => {
    for (const n of nodes) {
      const src = readFileSync(new URL(`../nodes/${n}Node.vue`, import.meta.url), "utf8");
      expect(src.match(/<section[^>]*class="card[^"]*"[^>]*:data-k=/g)?.length, n).toBeGreaterThanOrEqual(1);
    }
    // 자료 없음 문서 카드도
    expect(readFileSync(new URL("../nodes/DocNode.vue", import.meta.url), "utf8")).toContain(':data-k="MISSING_CHIP.family"');
  });
  it("종류 띠: 머리 맨 위 가로 전체 22px 단색(--k), 종류 이름(.ktab) · 닫기 · 크게 보기는 띠 안, 윗 테두리도 같은 색, 고른 카드 링은 종류색", () => {
    const c = css("domains/canvas.css");
    expect(c).toMatch(/\.ktab \{[^}]*height: 22px;[^}]*color: var\(--card-bg\)/);
    // 닫기 · 크게 보기 버튼은 띠 안의 18px 원형(위 · 오른쪽 가장자리에서 같은 2px 안쪽), 클릭 영역은 ::before로 확장, 글자는 카드 면색
    expect(c).toMatch(/button\.docrep-expand \{\s*position: absolute;\s*top: 2px;[^}]*width: 18px;\s*height: 18px;[^}]*border-radius: 50%;[^}]*color: var\(--card-bg\)/);
    expect(c).toMatch(/button\.docrep-expand::before \{\s*content: "";\s*position: absolute;\s*inset: -2px -2px -8px -5px;/);
    expect(c).toMatch(/\{\s*right: 2px;\s*\}/);
    expect(c).toContain('button[aria-label="카드 닫기"]:focus-visible');
    expect(c).toContain('outline: 2px solid var(--card-bg)');
    // 띠는 카드 배경 그림(23px = 띠 22 + 윗 테두리 1)이라 테두리 · 링과 틈이 없다. 머리는 그라데이션 블러 없이 평평하다
    const ws = css("domains/workspace.css");
    expect(ws).toMatch(/\.cview \.vue-flow__node \.card\[data-k\] \{\s*border-top-color: transparent;\s*background: linear-gradient\(var\(--k\), var\(--k\)\) 0 0 \/ 100% 23px no-repeat, var\(--card-bg\);/);
    expect(ws).toMatch(/\.card\[data-k\] > header \{\s*padding-block: 28px 6px;\s*border-block-end: 0;[^}]*backdrop-filter: none;/);
    expect(c).not.toContain("header::before");
    expect(css("domains/workspace.css")).toMatch(/\.vue-flow__node \.card\.focus \{[^}]*border-color: var\(--k, var\(--brand-primary-text\)\);[^}]*box-shadow: 0 0 0 1px var\(--k,/);
    for (const n of nodes) expect(readFileSync(new URL(`../nodes/${n}Node.vue`, import.meta.url), "utf8"), n).toMatch(/<KindTab :chip=/);
    for (const f of ["fin", "der", "ir", "news", "int", "memo", "ai", "bad"]) expect(c).toContain(`.card[data-k="${f}"]) { outline-color:`);
  });
  it("하단 도크 비교 · 요약 · 애널리스트 아이콘은 카드 칩과 같은 그림이다", () => {
    const app = readFileSync(new URL("../../App.vue", import.meta.url), "utf8");
    for (const k of ["compare", "summary", "analyst"]) expect(app).toContain(`v-html="KIND_ICON.${k}"`);
  });
});

describe("고른 카드 목록 · Agent 첫 실행 안내(#689)", () => {
  it("목록은 알약 상자 없이 그라데이션 블러 위에 있고 Agent 안내는 목록 위, 하단 바 아래로 목록이 놓인다", () => {
    const c = css("domains/canvas.css");
    const box = c.slice(c.indexOf(".selchips {"), c.indexOf(".selchips::before"));
    expect(box).not.toMatch(/border-radius|box-shadow|background:/);
    expect(c).toMatch(/\.selchips::before \{[^}]*backdrop-filter: blur\(10px\);[^}]*mask-image: radial-gradient/);
    const app = readFileSync(new URL("../../App.vue", import.meta.url), "utf8");
    const slot = app.slice(app.indexOf('class="dock-slot"'));
    expect(slot.indexOf('class="stella-say agent-say"')).toBeLessThan(slot.indexOf("<SelectionChips"));
    expect(slot.indexOf("<SelectionChips")).toBeLessThan(slot.indexOf('<Transition name="dock-morph"'));
  });
  it("첫 실행 안내는 반투명 블러 패널이고 버튼은 [취소][계속(주 버튼)] 순서다", () => {
    expect(css("domains/workspace.css")).toMatch(/\.stella-say\.agent-say \{[^}]*padding: var\(--space-4\) var\(--space-6\);[^}]*color-mix\(in srgb, var\(--wts-sidebar-surface\) 68%, transparent\);[^}]*backdrop-filter: blur\(16px\)/);
    const app = readFileSync(new URL("../../App.vue", import.meta.url), "utf8");
    expect(app).toMatch(/dismissAgent">취소<\/button>\s*<button v-if="agentAsk\?\.type === 'note'" type="button" class="stella-retry primary" @click="confirmAgentNote">계속/);
  });
});
