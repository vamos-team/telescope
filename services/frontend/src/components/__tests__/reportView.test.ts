// #832 보고서 화면 논리(docs/ai/agent-report.md 5장). .vue는 이 함수를 그리기만 한다
import { describe, expect, it } from "vitest";
import { appendixLines, cardName, cellText, docOrder, evidenceMap, kindLabel, calcText, groupBlocks, listLabel, moneyText, opinionBars, opinionMessage, quoteContext, quoteParts, quoteSource, referenceList, segments, tabLabel } from "../reportView";
import type { ReportDoc, ReportOpinion, ReportRunView } from "../report";
import docSource from "../ReportDoc.vue?raw";
import screenSource from "../ReportView.vue?raw";
import blocksSource from "../ReportBlocks.vue?raw";

const viewSource = `${screenSource}\n${docSource}`;

const doc = (over: Partial<ReportDoc> = {}): ReportDoc => ({
  title: "제목", lead: "요약", bundleName: "묶음", quarter: "2026년 1분기", asOfDate: "2026-03-31",
  sections: [{ heading: "장", blocks: [{ id: "b1", type: "text", text: "글" }, { id: "b2", type: "table", evidenceNo: 1 }] }],
  notes: [], opinions: [], opinionsSkippedReason: null, aiCards: [], appendix: [], basis: [], warnings: [], ...over,
});
const run = (over: Partial<ReportRunView> = {}): ReportRunView =>
  ({ runId: "1", jobId: 2, bundleIndex: 0, bundleName: "SKT 영업이익", status: "SUCCEEDED", errorMessage: null, doc: null, ...over });
const opinion = (status: ReportOpinion["status"]): ReportOpinion =>
  ({ company: "SKT", status, opinion: null, targetDirection: null, agenda: [], message: null });

describe("tabs", () => {
  it("tab label is bundle name, failed tab adds mark", () => {
    expect(tabLabel(run())).toBe("SKT 영업이익");
    expect(tabLabel(run({ status: "RUNNING" }))).toBe("SKT 영업이익");
    expect(tabLabel(run({ status: "FAILED" }))).toBe("SKT 영업이익 · 실패");
  });

  it("finished_tab_uses_report_title_not_memo", () => {
    expect(tabLabel(run({ doc: doc({ title: "SKT 영업이익 41.1% 감소" }) }))).toBe("SKT 영업이익 41.1% 감소");
    expect(tabLabel(run({ status: "RUNNING", doc: doc({ title: "SKT 영업이익 41.1% 감소" }) }))).toBe("SKT 영업이익");
  });

  it("finished_tab_with_empty_title_falls_back_to_bundle", () => {
    expect(tabLabel(run({ doc: doc({ title: "  " }) }))).toBe("SKT 영업이익");
  });

  it("list_label_uses_title_when_finished", () => {
    expect(listLabel({ status: "SUCCEEDED", bundleName: "메모", title: "결론 제목" })).toBe("결론 제목");
    expect(listLabel({ status: "SUCCEEDED", bundleName: "메모", title: null })).toBe("메모");
    expect(listLabel({ status: "RUNNING", bundleName: "메모", title: "결론 제목" })).toBe("메모");
  });

  it("header_line_drops_bundle_memo_and_list_uses_listLabel", () => {
    expect(viewSource).not.toMatch(/묶음 \{\{ doc\.bundleName \}\}/);
    expect(viewSource).toMatch(/runs\.map\(listLabel\)/);
  });
});

describe("segments", () => {
  it("evidence refs become links to evidence numbers", () => {
    expect(segments("늘었다 [[b2]].", new Map([["b2", 1]]))).toEqual([
      { t: "text", text: "늘었다 " }, { t: "ref", blockId: "b2", label: "근거 1" }, { t: "text", text: "." }]);
  });

  it("unknown_ref_stays_text", () => {
    expect(segments("글 [[b9]] 끝", new Map())).toEqual([{ t: "text", text: "글 [[b9]] 끝" }]);
  });

  it("evidence map reads every section", () => {
    expect([...evidenceMap(doc())]).toEqual([["b2", 1]]);
  });
});

describe("opinions", () => {
  it("failed opinion shows the fixed message", () => {
    expect(opinionMessage(opinion("FAILED"))).toBe("참고 의견을 받지 못했습니다.");
    expect(opinionMessage(opinion("OK"))).toBeNull();
  });

  it("no data version opinion message", () => {
    expect(opinionMessage(opinion("NO_DATA_VERSION"))).toBe("재무 데이터 판이 없어 참고 의견을 받지 못했습니다.");
  });
});

describe("docOrder", () => {
  it("doc order follows design 5.1 and drops empty parts", () => {
    expect(docOrder(doc()).map((p) => p.key)).toEqual(["lead", "sections"]);
    const full = doc({ opinions: [opinion("OK")], aiCards: [{ cardId: "s1", kind: "summary", text: "x" }], notes: ["n"],
      appendix: [{ cardId: "t2", kind: "table", label: "표", content: {} }], basis: [{ cardId: "m1", kind: "memo", label: "m", usedInBody: false }] });
    expect(docOrder(full).map((p) => p.title)).toEqual(["결론 요약", "본문", "참고 의견", "AI 카드", "확인하지 못한 것", "참고한 카드"]);
  });

  it("skipped opinions still show the reason", () => {
    expect(docOrder(doc({ opinionsSkippedReason: "묶음에서 회사를 찾지 못해 참고 의견을 싣지 않았습니다." })).map((p) => p.key))
      .toContain("opinions");
  });
});

describe("display helpers", () => {
  it("cell text keeps one decimal and thousands separators", () => {
    expect(cellText(10732)).toBe("10,732");
    expect(cellText(590.7)).toBe("590.7");
    expect(cellText(null)).toBe("–");
  });

  it("kind labels", () => {
    expect(kindLabel("analyst_view")).toBe("애널리스트");
    expect(kindLabel("memo")).toBe("메모");
  });

  it("appendix lines show card content without agent text", () => {
    expect(appendixLines({ cardId: "t2", kind: "table", label: "표", content: { cells: [{ label: "영업이익", period: "2025Q4", value: 10000, unit: "억원" }] } }))
      .toEqual(["2025Q4 영업이익 10,000억원"]);
    expect(appendixLines({ cardId: "c1", kind: "compare", label: "비교", content: { cells: [{ label: "매출액", period: "2025Q2", value: 43387.6, unit: "억원" }, { label: "비율", period: "2025Q2", value: 6.34, unit: "%" }] } }))
      .toEqual(["2025Q2 매출액 43,388억원", "2025Q2 비율 6.3%"]);
    expect(appendixLines({ cardId: "d1", kind: "doc", label: "IR", content: { title: "IR", publishedDate: "2026-02-10", summary: "요약" } }))
      .toEqual(["발행 2026-02-10", "요약"]);
  });
});

describe("cardName", () => {
  const title = (id: string) => ({ d1: "SKT 2025 4Q 실적발표" } as Record<string, string>)[id] ?? id;

  it("server label wins when it is a real name", () => {
    expect(cardName({ cardId: "d1", kind: "doc", label: "IR 자료" }, title)).toBe("IR 자료");
  });

  it("label_equal_to_kind_falls_back_to_canvas_title", () => {
    expect(cardName({ cardId: "d1", kind: "doc", label: "doc" }, title)).toBe("SKT 2025 4Q 실적발표");
    expect(cardName({ cardId: "d1", kind: "doc", label: "" }, title)).toBe("SKT 2025 4Q 실적발표");
  });

  it("card gone from canvas shows the kind name", () => {
    expect(cardName({ cardId: "x9", kind: "doc", label: "doc" }, title)).toBe("문서 카드");
    expect(cardName({ cardId: "x9", kind: "doc", label: "doc" })).toBe("문서 카드");
  });
});

describe("components", () => {
  it("view draws tabs, skeletons and fixed parts", () => {
    expect(viewSource).toMatch(/role="tablist"/);
    expect(viewSource).toMatch(/SkeletonBlock/);
    expect(viewSource).toMatch(/docOrder\(/);
  });

  it("pdf_menu_items_keep_focus_on_press_so_safari_click_reaches_them", () => {
    // Safari는 누른 버튼에 포커스를 주지 않고 지금 포커스를 지운다. 항목이 mousedown 기본 동작을 막아야 onMenuBlur가 메뉴를 먼저 닫지 않는다(#956)
    const items = screenSource.match(/<button[^>]*role="menuitem"[^>]*>/g) ?? [];
    expect(items).toHaveLength(2);
    for (const item of items) expect(item).toMatch(/@mousedown\.prevent[^>]*@click="pick\((true|false)\)"/);
  });

  it("quote paints only the matched phrase", () => {
    expect(blocksSource).toMatch(/<mark[^>]*>\{\{ quoteParts\(quote\(g\.block\)\)\.match \}\}<\/mark>/);
  });
});

describe("money and source text", () => {
  it("money_in_eok_is_whole_and_jo_above_ten_thousand", () => {
    expect(moneyText(10732.2, "억원")).toBe("1조 732억원");
    expect(moneyText(-8414.4, "억원")).toBe("-8,414억원");
    expect(moneyText(9999.6, "억원")).toBe("1조원");
    expect(moneyText(0, "억원")).toBe("0억원");
    expect(moneyText(-175021, "억원")).toBe("-17조 5,021억원");
  });

  it("table_cell_in_eok_drops_decimal_other_units_keep_one", () => {
    expect(cellText(170992.1, "억원")).toBe("170,992");
    expect(cellText(13.85, "%")).toBe("13.9");
    expect(cellText(null, "억원")).toBe("–");
  });

  it("quote_source_hides_internal_document_id", () => {
    const f = { documentVersionId: "v", title: "dart:20260318000532@89c6b70b5bc04b24", publishedDate: "2026-03-18", before: "", match: "", after: "" };
    expect(quoteSource(f, "사업보고서 (2025.12)")).toBe("사업보고서 (2025.12) · 발행 2026-03-18");
    expect(quoteSource({ ...f, title: "SK텔레콤 2025년 2분기 실적발표" }, "x")).toBe("SK텔레콤 2025년 2분기 실적발표 · 발행 2026-03-18");
    expect(quoteSource({ ...f, title: null, publishedDate: null }, "IR 자료")).toBe("IR 자료");
  });

  it("appendix_panel_id_is_not_shown", () => {
    expect(appendixLines({ cardId: "d1", kind: "dash", label: "영업이익", content: { panel: "plq_op" } })).toEqual([]);
  });

  it("blocks_pass_unit_and_use_quoteSource", () => {
    expect(blocksSource).toMatch(/cellText\(v, table\(g\.block\)\.unit\)/);
    expect(blocksSource).toMatch(/quoteSource\(/);
  });
});

describe("calc groups", () => {
  const blk = (id: string, type: string) => ({ id, type }) as never;
  it("neighbor_calcs_merge_into_one_group", () => {
    const g = groupBlocks([blk("c1", "calc"), blk("c2", "calc"), blk("c3", "calc"), blk("q1", "quote")]);
    expect(g.map((x) => x.kind)).toEqual(["calc", "one"]);
    expect(g[0].kind === "calc" && g[0].blocks.map((b) => b.id)).toEqual(["c1", "c2", "c3"]);
  });
  it("text_between_calcs_splits_groups", () => {
    expect(groupBlocks([blk("c1", "calc"), blk("t", "text"), blk("c2", "calc")]).map((x) => x.kind)).toEqual(["calc", "one", "calc"]);
    expect(groupBlocks([])).toEqual([]);
  });
  it("calc_value_in_eok_uses_money_text", () => {
    expect(calcText(-7501.9, "-7,501.9억원")).toBe("-7,502억원");
    expect(calcText(10732.2, "1조 732.2억원")).toBe("1조 732억원");
    expect(calcText(-4.7, "-4.7%")).toBe("-4.7%");
  });
  it("blocks_draw_calc_group_table_with_folded_inputs", () => {
    expect(blocksSource).toMatch(/groupBlocks\(/);
    expect(blocksSource).toMatch(/<details/);
  });
});

describe("opinion bars", () => {
  it("every_choice_gets_a_bar_and_missing_label_is_zero", () => {
    expect(opinionBars({ label: "BUY", probs: { BUY: 0.71, HOLD: 0.29 } }, ["BUY", "HOLD", "SELL"])).toEqual([
      { key: "BUY", label: "매수", pct: 71, picked: true },
      { key: "HOLD", label: "중립", pct: 29, picked: false },
      { key: "SELL", label: "매도", pct: 0, picked: false },
    ]);
  });
  it("bar_width_is_clamped_to_0_100", () => {
    const [up, keep] = opinionBars({ label: "KEEP", probs: { UP: 1.3, KEEP: -0.2, DOWN: 0 } }, ["UP", "KEEP", "DOWN"]);
    expect(up).toMatchObject({ label: "상향", pct: 100 });
    expect(keep).toMatchObject({ label: "유지", pct: 0, picked: true });
  });
  it("opinion_box_draws_bars_and_only_present_rows", () => {
    expect(viewSource).toMatch(/opinionBars\(/);
    expect(viewSource).toMatch(/class="ropin-bar"/);
    expect(viewSource).toMatch(/v-if="o\.currentPrice"/);
    expect(viewSource).toMatch(/v-if="o\.evidenceTypes\.length"/);
    expect(viewSource).toMatch(/v-if="o\.missingInputs\.length"/);
  });
});

describe("end of report", () => {
  it("processing_record_goes_last", () => {
    expect(docOrder(doc({ warnings: ["앞 17개 쪽만 요약에 넣었습니다"], notes: ["n"] })).map((p) => [p.key, p.title])).toEqual([
      ["lead", "결론 요약"], ["sections", "본문"], ["notes", "확인하지 못한 것"], ["warnings", "처리 기록"]]);
  });
  it("reference_list_merges_basis_and_appendix_in_basis_order", () => {
    const d = doc({
      basis: [{ cardId: "m1", kind: "memo", label: "메모", usedInBody: false }, { cardId: "t1", kind: "table", label: "손익", usedInBody: true },
        { cardId: "n1", kind: "news", label: "기사", usedInBody: false }],
      appendix: [{ cardId: "n1", kind: "news", label: "기사", content: { publishedDate: "2025-08-06" } }],
    });
    expect(referenceList(d)).toEqual([
      { cardId: "m1", kind: "memo", label: "메모", inReport: false, lines: [] },
      { cardId: "t1", kind: "table", label: "손익", inReport: true, lines: [] },
      { cardId: "n1", kind: "news", label: "기사", inReport: false, lines: ["발행 2025-08-06"] },
    ]);
  });
  it("appendix_card_missing_from_basis_is_still_listed", () => {
    const d = doc({ appendix: [{ cardId: "x", kind: "doc", label: "IR", content: {} }] });
    expect(referenceList(d).map((r) => r.cardId)).toEqual(["x"]);
  });
  it("view_has_no_top_warning_box_and_one_reference_list", () => {
    expect(viewSource).not.toMatch(/class="rwarn"/);
    expect(viewSource).toMatch(/referenceList\(/);
    expect(viewSource).toMatch(/보고서에 실림/);
    expect(viewSource).not.toMatch(/p\.key === 'appendix'/);
  });
});

describe("quote context markers (#893)", () => {
  it("removes loader markers and keeps plain text", () => {
    expect(quoteContext("감소 영향 | SKB 손익계산서 [원문 표 ir:00159023:2025Q4#t2] Financial R"))
      .toBe("감소 영향 | SKB 손익계산서 Financial R");
    expect(quoteContext("앞 [공시 표 20260318000532:D210000] 뒤")).toBe("앞 뒤");
    expect(quoteContext("[VLM 판독, 확인 필요] 매출 [그림 설명] 막대 [차트 안 글자] 1조 [LLM 주석] 끝")).toBe(" 매출 막대 1조 끝");
    expect(quoteContext("[표 dart:20260318000532#t3] 제목")).toBe(" 제목");
  });

  it("removes half markers cut at the context edges", () => {
    expect(quoteContext("00159023:2025Q4#t2] Financial Report 매출")).toBe(" Financial Report 매출");
    expect(quoteContext("확인 필요] 매출")).toBe(" 매출");
    expect(quoteContext("2025Q3#vp4-5-1] 3Q25 Financial Results")).toBe(" 3Q25 Financial Results");
    expect(quoteContext("영업이익 감소 [원문 표 ir:0015")).toBe("영업이익 감소 ");
    expect(quoteContext("영업이익 감소 [원")).toBe("영업이익 감소 ");
  });

  it("keeps ordinary brackets and spacing next to the phrase", () => {
    expect(quoteContext("[참고] 매출은 ")).toBe("[참고] 매출은 ");
    expect(quoteContext("주석 [1] 참조, [단위: 억원")).toBe("주석 [1] 참조, [단위: 억원");
    expect(quoteContext("")).toBe("");
  });

  it("cleans the phrase too and drops the highlight when only a marker was quoted", () => {
    // 실제 보고서: LLM이 표식 자체를 인용 구절로 골랐다
    expect(quoteParts({ before: "출자하였습니다. (단위 : 백만원, 주, %) ", match: "[원문 표 dart:20260813001728#t503]",
      after: " (기준일 : 2026.06.30 )" }))
      .toEqual({ before: "출자하였습니다. (단위 : 백만원, 주, %) (기준일 : 2026.06.30 )", match: "", after: "" });
    expect(quoteParts({ before: "앞 [원문 표 ir:1#t2] 글 ", match: "영업이익 [LLM 주석] 감소", after: " 뒤" }))
      .toEqual({ before: "앞 글 ", match: "영업이익 감소", after: " 뒤" });
    expect(quoteParts({ before: "", match: "구절", after: "" })).toEqual({ before: "", match: "구절", after: "" });
  });

  it("report blocks render quotes through quoteParts", () => {
    expect(blocksSource).toContain("quoteParts(quote(g.block)).before");
    expect(blocksSource).toContain('<mark v-if="quoteParts(quote(g.block)).match" class="rmatch">');
    expect(blocksSource).not.toContain("{{ quote(g.block).match }}");
  });
});
