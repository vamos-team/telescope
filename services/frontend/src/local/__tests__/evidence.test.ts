import { expect, it } from "vitest";
import { api } from "../../api";
import { askContext, assumptions, contextNote, questions, review, type Claim, type Review } from "../ai";
import { BROWSE_SECTIONS, SOURCE_TABS, dashColumnIndices, dashEvidence, dashPeriod, missingOf, panelEvidenceSources, panelOf, tableOf, v2PanelId } from "../dashboard";
import { quarterIndex } from "../period";
import { checkUpload } from "../validate";
import { DEFAULT_QUARTER } from "../../stores/canvas";

it("KPI 근거 ID가 정리 글의 금액을 가리키고 산점도는 비율과 매출을 구분한다", async () => {
  const sessionId = crypto.randomUUID();
  const cards = [{ id: "k", kind: "dash" as const, panel: "kpis", x: 0, y: 0 }];
  await api.postEvents(sessionId, [
    { type: "add_dash", card_id: "ratio", panel: "capex_ratio" },
    { type: "add_dash", card_id: "scatter", panel: "peer_scatter" },
  ]);
  const context = (await api.context(sessionId, "")).layers.L2_workspace;
  expect(context).toContain("단위 배 | dash:capex_ratio");
  expect(context).toContain("| dash:peer_scatter\n항목\t영업이익률(%)\t부채비율(%)\t매출(억원)");
  const scatter = dashEvidence("peer_scatter").filter((e) => e.company === "KT");
  expect(scatter.map(({ tag, unit, period }) => [tag, unit, period])).toEqual([
    ["opm", "%", "2025"], ["debt_ratio", "%", "2025"], ["rev", "십억원", "2025"],
  ]);
  expect(scatter[2].value).toBeCloseTo(28_244.2);
  // CapEx = 현금흐름표 유형자산 취득 22,066 / 유형자산 감가상각비 27,833 (SKT 연결 2025, financials.json)
  expect(dashEvidence("capex_ratio")[0]).toMatchObject({ tag: "capex_ratio", unit: "배", value: 0.79 });
  expect(dashEvidence("capex").some(({ tag }) => tag === "capex")).toBe(true);
  const result = await review(api.analysis, {
    canvas: "예산", quarter: "2026년 1분기", cards: [...cards, { id: "n", kind: "doc", docId: "news-v01-9", x: 0, y: 0 }],
    sessionId, title: (id) => id, links: [], memos: [], notes: [], ev: [], tags: {},
  });
  const rev = dashEvidence("kpis").find((e) => e.tag === "rev")!;
  expect(result.note).toContain(`매출: 170,992억원 (2025) [${rev.cite}]`);
  expect(result.claims.find(({ cardId }) => cardId === "n")).toMatchObject({ from: expect.stringContaining("뉴스 제목") });
});

it("같은 회사의 두 표에서 반복되는 계정을 빠뜨리지 않는다", async () => {
  const sessionId = crypto.randomUUID();
  const sources = ["KT_2026Q1:2:1", "KT_2026Q1:2:2"];
  await api.postEvents(sessionId, sources.map((tableId) => ({
    type: "add_card", card_id: tableId, table_id: tableId, cols: [0],
    rows: [api.tableInfo(tableId).rows.findIndex((row) => row.label === "종업원급여")],
  })));
  await api.postEvents(sessionId, [{ type: "create_compare", card_id: "compare", sources }]);
  const result = await api.compare(sessionId, "compare");
  const parts = [...result.lines, ...result.unmatched].flatMap(({ values }) => values.flat());
  expect(parts.filter((part) => part?.label.includes("종업원급여")).map((part) => part?.card_id).sort()).toEqual(sources);
});

it("기준 분기까지 공개된 값만 정리 글과 근거에 사용하고 원래 열 인용을 유지한다", async () => {
  const sessionId = crypto.randomUUID();
  const cards = [{ id: "q", kind: "dash" as const, panel: "plq_op", x: 0, y: 0 }];
  await api.postEvents(sessionId, [{ type: "add_dash", card_id: "q", panel: "plq_op" }]);
  const cutoff = quarterIndex("2026년 1분기");
  expect(cutoff).toBe(quarterIndex("1Q26"));
  expect(cutoff).toBe(quarterIndex("26.1Q"));
  expect(cutoff).toBe(quarterIndex("2026Q1"));
  expect(cutoff).toBe(quarterIndex("2026-03-31"));
  expect(dashEvidence("plq_op")[0].period).toBe("26.3Q");  // 적재 판의 마지막 분기
  const ev = await api.evidence(sessionId, cutoff);
  expect(ev).toHaveLength(1);
  // 26.1Q 분기보고서는 2026년 5월 접수라 기준 시점(1Q26) 이후 → 근거는 사업보고서(2026년 3월)로 계산한 25.4Q
  expect(ev[0]).toMatchObject({ period: "25.4Q", cite: expect.stringMatching(/@25\.4Q$/) });  // 인용 열은 번호가 아니라 기간 라벨
  // 가정(평가 분기 직전 1Q26 값)도 기준 시점 이후 접수된 값으로 만들지 않는다
  expect(assumptions(api.analysis, ev).some((a) => a.period === "26.1Q")).toBe(false);
  const note = await contextNote({ canvas: "예산", quarter: "2026년 1분기", sessionId, cards,
    links: [], memos: [], notes: [], title: (id) => id });
  expect(note).toContain(`(25.4Q) [${ev[0].cite}]`);
  expect(note).not.toMatch(/26\.[12]Q/);
  const context = (await api.context(sessionId, "", cutoff)).layers.L2_workspace;
  expect(context).toContain("25.4Q");
  expect(context).not.toMatch(/26\.[12]Q/);
  expect(await api.evidence(sessionId, quarterIndex("2023년 4분기"))).toEqual([]);
});

it("새 캔버스 기본 기준 분기에서는 평가 분기(2Q26) 값이 질문 근거와 검토 입력에 들어가지 않는다", async () => {
  const sessionId = crypto.randomUUID();
  const cards = [{ id: "q", kind: "dash" as const, panel: "plq_op", x: 0, y: 0 }];
  await api.postEvents(sessionId, [{ type: "add_dash", card_id: "q", panel: "plq_op" }]);
  expect(quarterIndex(DEFAULT_QUARTER)).toBeLessThan(quarterIndex(api.analysis.next_quarter.label)!);
  const ev = await api.evidence(sessionId, quarterIndex(DEFAULT_QUARTER));
  expect(ev.length).toBeGreaterThan(0);
  expect(ev.some((e) => e.period === "26.2Q")).toBe(false);
  const cited = new Set(ev.map((e) => e.cite));
  const late = dashEvidence("plq_op").filter((e) => e.period === "26.2Q").map((e) => e.cite);
  expect(questions(api.analysis, ev).flatMap((q) => q.cite).some((c) => late.includes(c.slice(1, -1)) || !cited.has(c.slice(1, -1)))).toBe(false);
  const result = await review(api.analysis, { canvas: "예산", quarter: DEFAULT_QUARTER, cards, sessionId, title: (id) => id,
    links: [], memos: [], notes: [], ev, tags: {} });
  expect(result.note).not.toContain("26.2Q");
});

it("동종사 표는 다섯 지표를 근거로 내보내고 지수·누적액은 원계정과 구분한다", () => {
  const peer = dashEvidence("peer").filter((e) => e.company === "KT");
  expect(peer.map(({ tag, unit, period }) => [tag, unit, period])).toEqual([
    ["rev", "십억원", "2025"], ["opi", "십억원", "2025"], ["opm", "%", "2025"], ["debt_ratio", "%", "2025"], ["capex", "십억원", "2025"],
  ]);
  expect(peer[0].value).toBeCloseTo(28_244.2);
  expect(peer[2].value).toBeCloseTo(peer[1].value / peer[0].value * 100, 2);
  expect(dashEvidence("peer_rev_idx").map((e) => e.tag)).toEqual(["rev_index", "rev_index", "rev_index"]);
  // KT는 2021~22 CapEx 대응 개념이 없어(missing) 누적액을 만들 수 없음 → 근거에서 빠짐
  expect(dashEvidence("cx_cum").map((e) => [e.company, e.tag])).toEqual([["SKT", "capex_cumulative"], ["LGU+", "capex_cumulative"]]);
  expect(dashEvidence("pl_rev")[0].tag).toBe("rev");
  expect(dashEvidence("peer_capex")[0].tag).toBe("capex");
});

// 2024년 사업보고서는 2025년 3월 접수라, 2024 열을 쓰려면 기준 시점이 2025년 1분기 이상이어야 한다
it("2025년 1분기 정리 글은 연간 인사이트의 2025년 증감과 해석을 숨긴다", async () => {
  const quarter = "2025년 1분기", cutoff = quarterIndex(quarter), sid = crypto.randomUUID();
  const panels = ["ins_op", "ins_capex"];
  const cards = panels.map((panel) => ({ id: panel, panel, kind: "dash" as const, x: 0, y: 0 }));
  const [op, capex] = panels.map((id) => tableOf(panelOf(id)!));
  expect(op.cols.map((_, i) => dashPeriod(op, i))).toEqual(["2024", "2025", "2025"]);
  expect(capex.cols.map((_, i) => dashPeriod(capex, i))).toEqual(["2023", "2025", "2025"]);
  expect(dashColumnIndices(op, cutoff)).toEqual([0]);
  expect(dashColumnIndices(capex, cutoff)).toEqual([0]);
  await api.postEvents(sid, cards.map((c) => ({ type: "add_dash", card_id: c.id, panel: c.panel })));
  const context = (await api.context(sid, "", cutoff)).layers.L2_workspace;
  expect(context).toContain("항목\t2024\n");
  expect(context).toContain("항목\t2023\n");
  expect(context).not.toMatch(/2025|증감/);
  const note = await contextNote({ canvas: "예산", quarter, sessionId: sid, cards, links: [], memos: [], notes: [], title: (id) => id });
  expect(note).toMatch(/\(2024\).*\[dash:ins_op#/);
  expect(note).toMatch(/\(2023\).*\[dash:ins_capex#/);
  expect(note).not.toMatch(/\(2025\)|증감|AI 해석|2년째/);
});

it("과거 실적 열도 해당 공시가 공개된 분기부터 근거에 포함한다", async () => {
  const sid = crypto.randomUUID(), tableId = "SKT_2026Q1:1:1";
  const cards = [{ id: "s", kind: "table" as const, tableId, rows: [5], cols: [0], vcol: 0,
    edits: {}, sort: null, checked: false, x: 0, y: 0 }];
  await api.postEvents(sid, [{ type: "add_card", card_id: "s", table_id: tableId, rows: [5], cols: [0] }]);
  const before = quarterIndex("2026년 1분기"), after = quarterIndex("2026년 2분기");
  expect(await api.evidence(sid, before)).toEqual([]);
  expect(await api.evidence(sid, after)).toContainEqual(expect.objectContaining({ period: "1Q25", source: "공시" }));
  expect((await api.context(sid, "", before)).messages.every(({ content }) => !content.includes(tableId))).toBe(true);
  const note = await contextNote({ canvas: "예산", quarter: "2026년 1분기", sessionId: sid, cards,
    links: [], memos: [], notes: [], title: (id) => id });
  expect(note).not.toContain(tableId);
  expect(note).not.toContain("1Q25");
});

it("로컬에서 파일 헤더를 확인하고 비교 대상 언급으로 회사를 추정하지 않는다", () => {
  expect(checkUpload("SKT.pdf", null, new Uint8Array([1, 2])).code).toBe("FORMAT_MISMATCH");
  expect(checkUpload("SKT.pdf", null, new TextEncoder().encode("%PDF-")).company).toBe("SKT");
  expect(checkUpload("삼성전자 설비.txt", "SKT와 비교").code).toBe("COMPANY_MISMATCH");
  expect(checkUpload("설비.txt", "SKT와 비교").code).toBe("COMPANY_MISMATCH");
  expect(checkUpload("설비.txt", "대상 회사: KT\nSKT와 비교").company).toBe("KT");
});

it("질문 컨텍스트는 근거 충분 주장이 쓴 근거만 남기고, 없으면 질문을 만들지 않는다", () => {
  const ev = (cite: string, tag: string) => ({ tag, company: "KT", label: cite, value: 1, unit: "억원", period: "1Q26", cite, card_id: "c", source: "공시" as const });
  const claim = (verdict: Claim["verdict"], cite: string): Claim => ({ id: cite, text: "", from: "", source: "공시", tags: [], verdict,
    evidence: [{ cite, label: cite, source: "공시" }] });
  const evs = [ev("a", "rev"), ev("b", "opm"), ev("c", "capex")];
  const r = (...claims: Claim[]) => ({ claims } as Review);
  expect(askContext(r(claim("충분", "a"), claim("보통", "b"), claim("부족", "c")), evs).map((e) => e.cite)).toEqual(["a"]);
  const none = askContext(r(claim("보통", "b")), evs);
  expect(none).toEqual([]);
  expect(questions(api.analysis, none)).toEqual([]);
});

it("적재 자료에 없는 칸은 비워 두고 개수를 세며 근거에서 뺀다", () => {
  // 이동전화수익은 XBRL 차원 값이라 5년 모두 없음(not_in_xbrl), 감가상각비는 2021~22 대응 개념 없음(no_concept)
  const pl = panelOf("pl_table")!;
  expect(missingOf(pl)).toBe(7);
  expect(tableOf(pl).rows.find((r) => r.n === "이동전화수익")!.v).toEqual([null, null, null, null, null]);
  expect(dashEvidence("pl_table").some((e) => e.label === "이동전화수익")).toBe(false);
  expect(missingOf(panelOf("pl_rev")!)).toBe(0);
});

it("자료 검색 탭은 둘러보기·공시·뉴스 두 개이고, 둘러보기 요약 섹션에 히트맵이 있고 섹션 사이에 패널이 겹치지 않는다", () => {
  expect(SOURCE_TABS).toEqual([["browse", "둘러보기"], ["docs", "공시·뉴스"]]);
  expect(BROWSE_SECTIONS.find((s) => s.id === "overview")?.kinds).toContain("yoy_heat");

  const kinds = BROWSE_SECTIONS.flatMap((s) => [...(s.kinds ?? []), ...(s.tableKind ? [s.tableKind] : [])]);
  expect(new Set(kinds).size).toBe(kinds.length);
  const params = { company: "SKT", period: "y", basis: "consolidated", unit: "eok" } as const;
  for (const k of kinds) expect(panelOf(v2PanelId(k, params))).toBeDefined();

  // 히트맵 패널이 회사 재무 탭으로 옮겨진 뒤에도 근거 추출·출처 추적이 유지된다
  const heatEv = dashEvidence("yoy_heat");
  expect(heatEv.map((e) => e.tag)).toEqual(["rev", "opi", "opm", "ni", "debt_ratio"]);
  expect(panelEvidenceSources("yoy_heat").tables.length).toBeGreaterThan(0);
});

it("정리 글의 IR · AR 절은 공시 원문·잠정실적 문서도 개수와 본문에 함께 넣는다 (#382)", async () => {
  const base = { company: "SKT", publisher: "DART 전자공시", summary: "", figures: [], tags: [], url: "" };
  api.registerDoc({ ...base, id: "9901", kind: "dart", title: "분기보고서 (2026.03)", date: "2026-05-15" });
  api.registerDoc({ ...base, id: "9902", kind: "prelim", title: "연결재무제표기준영업(잠정)실적", date: "2026-05-08" });
  const cards = ["9901", "9902"].map((docId) => ({ id: "c" + docId, kind: "doc" as const, docId, x: 0, y: 0 }));
  const note = await contextNote({ canvas: "예산", quarter: "2026년 2분기", sessionId: crypto.randomUUID(), cards,
    links: [], memos: [], notes: [], title: (id) => id });
  expect(note).toContain("IR·AR 2");
  expect(note).toContain("[doc:9901]");
  expect(note).toContain("[doc:9902]");
});

it("둘러보기 근거: 활동별 현금흐름은 FCF 계열만 fcf로, 산점도 매출은 고른 단위로 환산, KPI 성장률은 단위와 무관", () => {
  const P = (unit: "eok" | "bil" | "tril") => ({ company: "SKT", period: "y", basis: "consolidated", unit } as const);
  const cf = dashEvidence(v2PanelId("cf_act", P("eok")));
  expect(cf.every((e) => e.tag === "fcf")).toBe(true);
  expect(cf.map((e) => e.label)).toEqual(["FCF"]);

  const revOf = (unit: "eok" | "bil" | "tril") => dashEvidence(v2PanelId("peer_scatter", P(unit))).filter((e) => e.tag === "rev").map((e) => e.value);
  const eok = revOf("eok"), bil = revOf("bil"), tril = revOf("tril");
  expect(eok.length).toBeGreaterThan(0);
  bil.forEach((v, i) => expect(Math.abs(v - eok[i]) / eok[i]).toBeLessThan(0.01));
  tril.forEach((v, i) => expect(Math.abs(v - eok[i]) / eok[i]).toBeLessThan(0.01));

  const deltas = (unit: "eok" | "bil" | "tril") => {
    const c = panelOf(v2PanelId("kpis", P(unit)))!.chart();
    return c.type === "kpis" ? c.items.map((k) => k.d) : [];
  };
  expect(deltas("tril")).toEqual(deltas("eok"));
});

it("연간 인사이트는 고른 표시 단위로 금액을 보여 준다", () => {
  const P = (unit: "eok" | "tril") => ({ company: "SKT", period: "y", basis: "consolidated", unit } as const);
  const eok = panelOf(v2PanelId("ins_op", P("eok")))!, tril = panelOf(v2PanelId("ins_op", P("tril")))!;
  expect(eok.unit).toBe("억원");
  expect(tril.unit).toBe("조원");
  const cell = (p: typeof eok) => { const c = p.chart(); return c.type === "table" ? c.rows[0].v[1] : null; };
  expect(cell(eok)).not.toEqual(cell(tril));
  expect(tril.sub).toContain("조원");
});

it("둘러보기 근거는 기준 시점 이후에 접수된 원본 공시의 값을 넣지 않는다", () => {
  // KT 2025 매출 원본은 2026-03-23 접수 → 기준 시점 4Q25이면 2025 열은 근거에서 빠지고, 2024 열(2025-03-21 접수)은 남는다
  const id = v2PanelId("perf_combo", { company: "KT", period: "y", basis: "consolidated", unit: "bil" });
  const ev = dashEvidence(id, quarterIndex("4Q25"));
  expect(ev.some((e) => e.period === "2025")).toBe(false);
  expect(dashEvidence(id, quarterIndex("1Q26")).some((e) => e.period === "2025")).toBe(true);
});

it("히트맵 금액 행의 증감률은 표시 단위와 관계없이 원 단위 값으로 계산한다", () => {
  const P = (unit: "eok" | "tril") => ({ company: "KT", period: "y", basis: "consolidated", unit } as const);
  const rows = (unit: "eok" | "tril") => { const c = panelOf(v2PanelId("yoy_heat", P(unit)))!.chart(); return c.type === "heat" ? c.rows : []; };
  const ni = (unit: "eok" | "tril") => rows(unit).find((r) => r.n === "당기순이익")!;
  expect(ni("eok").base).toEqual(ni("tril").base);
});
