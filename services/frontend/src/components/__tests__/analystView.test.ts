// #658 애널리스트 의견 카드: 버튼 조건, 대상 회사 후보, 라벨 · 확률 표기, 서버 응답 변환, 근거 선 대상, 고정 예시, 이벤트 반영
import { describe, expect, it, vi } from "vitest";
import type { Doc } from "../../api";
import { ANALYST_VIEW_DISCLAIMER_ANNUAL, analystInputs, analystRegenerateSources, analystViewText, capEvidenceTables, TO_CANVAS_TABLES_MAX, companyChoices, directionHeadline, DIRECTION_FAN_ORDER, fanLabel, opinionHeadline, OPINION_BAR_ORDER, pricePoints, resolveCite, DIRECTION_LABEL, isIrOrNewsCard, linkTargets, missingText, OPINION_LABEL, percent, priceText, probRows } from "../analystView";
import { evidenceChanges, regenerateSources } from "../summaryCard";
import { analystViewRuns, loadAnnualAnalystView, moveInsightToCanvas, toAnalystViewRun, toAnnualRun } from "../../sync/analystView";
import type { ServerAnalystInsightResponse } from "../../sync/http";
import { annualAnalystView, buildLocalAnalystView, loadLocalAnalystView } from "../../local/analystViewMock";
import appSource from "../../App.vue?raw";
import panelSource from "../SourcePanel.vue?raw";
import { applyRemote, type CanvasState } from "../../sync/apply";
import { ADD_TYPES, fromServerEvent, toServerEvent } from "../../sync/protocol";
import { replayEvents, toLocalCard } from "../../sync/snapshot";
import type { AnalystViewCard, Card, Link } from "../../stores/canvas";
import nodeSource from "../nodes/AnalystViewNode.vue?raw";
import bodySource from "../AnalystViewBody.vue?raw";

const docs: Record<string, Partial<Doc>> = { "1": { kind: "ir", company: "SKT" }, "2": { kind: "ir", company: "KT" }, "3": { kind: "dart", company: "SKT" },
  "news:00000000000000aa": { kind: "news", company: "LGU+" }, "news:00000000000000bb": { kind: "news", company: "3사" } };
const docOf = (id: string) => docs[id] as Doc | undefined;
const doc = (id: string, docId: string): Card => ({ id, kind: "doc", docId, x: 0, y: 0 });
const memo = (id: string): Card => ({ id, kind: "memo", author: "이재무", text: "메모", x: 0, y: 0 });
const av = (id: string, runId: number | string = 7): AnalystViewCard => ({ id, kind: "analyst_view", analystViewRunId: runId, text: "의견", x: 0, y: 0 });

describe("버튼 조건과 대상 회사", () => {
  it("IR 문서 카드나 뉴스 카드(docId가 news:)만 애널리스트 의견의 조건이 된다", () => {
    expect(isIrOrNewsCard(doc("a", "1"), docOf)).toBe(true);
    expect(isIrOrNewsCard(doc("n", "news:00000000000000bb"), () => undefined)).toBe(true);  // 뉴스는 문서를 읽지 않아도 안다
    expect(isIrOrNewsCard(doc("l", "news-v01-1"), () => ({ kind: "news" }) as Doc)).toBe(true);  // 로컬 데모 뉴스
    expect(isIrOrNewsCard(doc("d", "3"), docOf)).toBe(false);   // 공시 원문
    expect(isIrOrNewsCard(memo("m"), docOf)).toBe(false);
    expect(isIrOrNewsCard(undefined, docOf)).toBe(false);
  });

  it("회사 후보는 고른 IR · 뉴스 카드의 3사 회사다(3사 순서, 묶음 회사 · 다른 문서는 뺀다)", () => {
    expect(companyChoices([doc("a", "1"), doc("d", "3")], docOf)).toEqual(["SKT"]);
    expect(companyChoices([doc("n", "news:00000000000000aa"), doc("b", "2"), doc("a", "1")], docOf)).toEqual(["SKT", "KT", "LGU+"]);
    expect(companyChoices([doc("n", "news:00000000000000bb")], docOf)).toEqual([]);  // 뉴스가 `3사`면 사용자가 고른다
    expect(companyChoices([doc("d", "3")], docOf)).toEqual([]);
  });
});

describe("표기", () => {
  it("확률은 정수 %이고 정해진 순서로 줄을 만들며 결과 라벨 줄을 고른다", () => {
    expect([percent(0.824), percent(1.2), percent(-1), percent(undefined), percent(NaN)]).toEqual([82, 100, 0, 0, 0]);
    expect(probRows({ label: "BUY", probs: { BUY: 0.82, HOLD: 0.17, SELL: 0.01 } }, ["BUY", "HOLD", "SELL"], OPINION_LABEL)).toEqual([
      { key: "BUY", label: "매수", pct: 82, picked: true }, { key: "HOLD", label: "중립", pct: 17, picked: false }, { key: "SELL", label: "매도", pct: 1, picked: false }]);
    expect(probRows(null, ["UP", "KEEP", "DOWN"], DIRECTION_LABEL).map((r) => [r.label, r.pct, r.picked])).toEqual([["상향", 0, false], ["유지", 0, false], ["하향", 0, false]]);
  });

  it("현재 주가는 값과 기준일, 없으면 '현재 주가 없음'. 목표가 금액 · 상승률은 보이지 않는다", () => {
    expect(priceText({ value: 52300, unit: "원", date: "2026-03-31" })).toBe("52,300원 (2026-03-31 기준)");
    expect(priceText(null)).toBe("현재 주가 없음");
    expect(bodySource.slice(bodySource.indexOf("<template>"))).not.toMatch(/목표가 금액|상승률|predicted/);
  });

  it("빠진 입력은 한 줄로 알리고 조사를 받침에 맞춘다", () => {
    expect(missingText(["직전 리포트", "잠정실적"])).toBe("※ 직전 리포트 · 잠정실적은 반영되지 않았습니다.");
    expect(missingText(["주가"])).toBe("※ 주가는 반영되지 않았습니다.");
    expect(missingText([" ", ""])).toBe("");
  });

  it("카드 제목은 에이전트 제목, 없으면 본문 첫 문장, 그것도 없으면 기본 이름", () => {
    expect(analystViewText({ title: " B2B 성장 속 비용 관리 주목 ", body: "" })).toBe("B2B 성장 속 비용 관리 주목");
    expect(analystViewText({ body: "가짜 결과입니다 [doc:41]. 둘째." })).toBe("가짜 결과입니다.");
    expect(analystViewText({ body: "" })).toBe("애널리스트 Agent");
  });

  it("카드에는 투자 권유가 아니라는 표기가 늘 있다", () => {
    expect(bodySource).toContain('<p class="av-note">{{ run.annual ? ANALYST_VIEW_DISCLAIMER_ANNUAL : ANALYST_VIEW_DISCLAIMER }}</p>');
    expect(nodeSource).toContain('<AnalystViewBody v-if="run" :run="run" :alive="alive"');  // 카드와 둘러보기가 같은 본문을 쓴다
  });
});

describe("서버 응답과 근거 선", () => {
  const base = { id: 7, canvasId: 5, jobId: 31, status: "SUCCEEDED" as const, errorMessage: null, asOfDate: "2026-03-31", company: "SKT", selectedCardIds: ["a", "n"] };

  it("결과를 화면 모양으로 맞추고, 정해진 라벨이 아니면 그 칸은 없는 것으로 본다", () => {
    const run = toAnalystViewRun({ ...base,
      evidenceCards: [{ id: "a", kind: "doc", docId: "1", x: 5, y: 6 }], evidenceLinks: [{ source: "a", target: "n", memo: null }],
      result: { schemaVersion: 1, company: "SKT",
        opinion: { label: "BUY", probs: { BUY: 0.82, HOLD: 0.17, SELL: 0.01 } }, targetDirection: { label: "SIDEWAYS" as "UP", probs: {} },
        currentPrice: null, agenda: [{ keyword: " 감가상각비 ", weight: 0.155 }, { keyword: "" }],
        summary: { title: " B2B ", body: "문단 [doc:41].", cites: [{ cite: "[doc:41]", cardId: "a", publishedDate: "2026-02-10" }] },
        evidenceCardIds: ["a"], meta: { missingInputs: ["직전 리포트"], warnings: null, skippedCards: [{ cardId: "m", reason: "MEMO_NOT_USED" }, {}] } } });
    expect(run).toMatchObject({ id: "7", company: "SKT", title: "B2B", targetDirection: null, currentPrice: null, agenda: ["감가상각비"],
      evidenceCardIds: ["a"], missingInputs: ["직전 리포트"], warnings: [], skippedCardIds: ["m"], evidenceLinks: [{ source: "a", target: "n" }] });
    expect(run.opinion).toEqual({ label: "BUY", probs: { BUY: 0.82, HOLD: 0.17, SELL: 0.01 } });
    expect(evidenceChanges(run, [doc("a", "1")], ["a"])).toBe(0);  // 스냅샷을 화면 카드와 같은 기준으로 맞춘다
    expect(toAnalystViewRun({ ...base, result: null })).toMatchObject({ opinion: null, body: "", agenda: [], evidenceCardIds: [] });  // 끝나기 전
  });

  it("근거 선은 evidenceCardIds 중 캔버스에 있고 쓰지 못한 카드와 AI 카드가 아닌 카드에만 긋는다", () => {
    const cards = [doc("a", "1"), doc("b", "2"), memo("m"), av("v")];
    expect(linkTargets({ evidenceCardIds: ["a", "a", "b", "m", "v", "없음"], skippedCardIds: ["b"] }, cards)).toEqual(["a", "m"]);
  });

  it("근거 바뀜 · 다시 생성은 인용되지 않아 선이 없는 고른 카드도 입력으로 본다(놓자마자 바뀜으로 뜨지 않는다)", () => {
    // 뉴스 n만 인용되어 선이 있고, 문서 d는 고른 카드지만 인용되지 않아 선이 없다. 메모 m · AI 카드 v는 쓰지 못한 카드
    const cards = [doc("n", "news:00000000000000aa"), memo("m"), av("v"), doc("d", "3")];
    const run = buildLocalAnalystView(cards, "LGU+", "2026년 1분기", (id) => `카드 ${id}`, "local-1");
    const linked = linkTargets(run, cards);
    expect(linked).toEqual(["n"]);
    expect(evidenceChanges(run, cards, linked)).toBe(1);  // 선 카드만 견주면 d가 바뀐 것으로 잡힌다(고친 문제)
    expect(analystInputs(linked, cards, run)).toEqual(["n", "d"]);
    expect(evidenceChanges(run, cards, analystInputs(linked, cards, run))).toBe(0);
    // 인용되지 않은 카드가 지워지거나 내용이 바뀌면 바뀜이다
    const gone = cards.filter((c) => c.id !== "d");
    expect(evidenceChanges(run, gone, analystInputs(linked, gone, run))).toBe(1);
    const edited = cards.map((c) => (c.id === "d" ? { ...c, memo: "새 메모" } : c));
    expect(evidenceChanges(run, edited, analystInputs(linked, edited, run))).toBe(1);
    // 인용된 카드의 선을 끊으면 입력에서 빠져 바뀜이다
    expect(analystInputs([], cards, run)).toEqual(["d"]);
    expect(evidenceChanges(run, cards, analystInputs([], cards, run))).toBe(1);
    // 결과를 불러오기 전에는 이어진 카드만 본다
    expect(analystInputs(linked, cards, null)).toEqual(["n"]);
    // 다시 생성: 요약 규칙(이어진 카드 + 쓰지 못한 카드)에 인용되지 않은 고른 카드를 더해 입력 카드가 줄지 않는다
    const links: Link[] = [{ id: "l1", source: "n", target: "card" }];
    const base = regenerateSources("card", [...cards, av("card")], links, run);
    expect(base).toEqual(["n", "m"]);
    expect(analystRegenerateSources(base, cards, run)).toEqual(["n", "m", "d"]);
    expect(appSource).toContain('const sources = c.kind === "analyst_view" ? analystRegenerateSources(base, cv.cards, last as AnalystViewRun | null) : base;');
    expect(nodeSource).toContain("evidenceChanges(run.value, cv.cards, inputs.value)");
  });
});

describe("로컬 고정 예시", () => {
  it("예시 확률 · 예시 주가 흐름을 싣고 예시라고 밝히며, 근거는 고른 IR · 뉴스 카드만 가리키고 메모 · AI 카드는 쓰지 못한 카드다", () => {
    const cards = [doc("n", "news:00000000000000aa"), memo("m"), av("v"), doc("d", "3")];
    const run = buildLocalAnalystView(cards, "LGU+", "2026년 1분기", (id) => `카드 ${id}`, "local-1");
    expect(run.warnings[0]).toContain("예시");
    expect(run.priceHistory).toHaveLength(13);
    expect(run.priceHistory!.at(-1)!.date).toBe("2026-03-31");  // 기준 시점(분기 말)까지
    expect(run.currentPrice).toEqual({ value: run.priceHistory!.at(-1)!.close, unit: "원", date: "2026-03-31" });
    expect(run).toMatchObject({ id: "local-1", company: "LGU+", opinion: { label: "BUY" }, targetDirection: { label: "KEEP" },
      evidenceCardIds: ["n"], skippedCardIds: ["m", "v"], missingInputs: ["직전 리포트", "잠정실적"] });
    expect(run.cites.map((c) => c.cardId)).toEqual(["n"]);
    expect(run.body).toContain("[local:1]");
    expect(run.body).toContain("고정 예시");
    expect(evidenceChanges(run, cards, ["n", "d"])).toBe(0);
  });
});

describe("애널리스트 의견 카드 이벤트", () => {
  it("add_analyst_view는 카드를 한 장만 만들고 update_analyst_view는 같은 카드의 실행만 바꾼다", () => {
    const s: CanvasState = { cards: [], links: [] };
    const add = fromServerEvent({ type: "add_analyst_view", cardId: "v", analystViewRunId: 7, text: "의견", x: 10, y: 20 });
    expect(applyRemote(s, add, "박망")).toBe(true);
    expect(applyRemote(s, add, "박망")).toBe(false);
    expect(s.cards).toEqual([{ id: "v", kind: "analyst_view", analystViewRunId: 7, text: "의견", x: 10, y: 20 }]);
    expect(applyRemote(s, fromServerEvent({ type: "update_analyst_view", cardId: "v", analystViewRunId: 8, text: "새 의견" }), "박망")).toBe(true);
    expect(s.cards[0]).toMatchObject({ analystViewRunId: 8, text: "새 의견", x: 10, y: 20 });
    expect(applyRemote(s, { type: "update_analyst_view", card_id: "없음", analystViewRunId: 9, text: "" }, "박망")).toBe(false);
  });

  it("서버로 보낼 때 위치를 싣고, 서버 카드와 되돌리기 재생에서도 카드가 살아난다", () => {
    expect(ADD_TYPES.has("add_analyst_view")).toBe(true);
    expect(toServerEvent({ type: "add_analyst_view", card_id: "v", analystViewRunId: 7, text: "의견" }, { x: 1, y: 2 }))
      .toEqual({ type: "add_analyst_view", cardId: "v", analystViewRunId: 7, text: "의견", x: 1, y: 2 });
    expect(toLocalCard({ id: "v", kind: "analyst_view", x: 1, y: 2, analystViewRunId: 7, text: "의견" }, () => "")).toMatchObject({ kind: "analyst_view", analystViewRunId: 7, text: "의견" });
    expect(replayEvents([av("v")], [])).toEqual([{ type: "add_analyst_view", card_id: "v", analystViewRunId: 7, text: "의견" }]);
  });
});

describe("둘러보기 연간 인사이트(#658 · backend #669)", () => {
  const insight = (over: Partial<ServerAnalystInsightResponse> = {}): ServerAnalystInsightResponse => ({
    company: "KT", year: 2025, status: "READY", analystInsightId: 3, jobId: 11, asOfDate: "2025-12-31", errorMessage: null,
    result: { schemaVersion: 1, company: "KT", year: 2025,
      opinion: { label: "BUY", probs: { BUY: 0.8, HOLD: 0.15, SELL: 0.05 } }, targetDirection: { label: "UP", probs: { UP: 0.6, KEEP: 0.3, DOWN: 0.1 } },
      currentPrice: { value: 41250, unit: "원", date: "2025-12-30" }, agenda: [{ keyword: "B2B", weight: 0.2 }],
      summary: { title: "B2B 성장", body: "본문 [doc:41].", cites: [{ cite: "[doc:41]", publishedDate: "2025-11-10" }] },
      evidenceTables: [{ tableId: "20250314000111:D320000", rows: [5], cols: [0] }, { tableId: "빈행", rows: [], cols: [0] }],
      meta: { missingInputs: [], warnings: [] } },
    ...over });

  it("backend 7.11 응답을 화면 결과로 맞춘다: 연간(annual) · 실행 번호 insight-{id} · 근거 표 셀(빈 행 · 열은 뺌)", () => {
    const run = toAnnualRun(insight());
    expect(run).toMatchObject({ id: "insight-3", company: "KT", annual: true, asOfDate: "2025-12-31", opinion: { label: "BUY" }, targetDirection: { label: "UP" },
      currentPrice: { value: 41250, unit: "원", date: "2025-12-30" }, agenda: ["B2B"], title: "B2B 성장" });
    expect(run.evidenceTables).toEqual([{ tableId: "20250314000111:D320000", rows: [5], cols: [0] }]);
    expect(run.priceHistory).toEqual([]);  // 주가 흐름은 아직 계약에 없다
  });

  it("연간 결과를 캔버스로 옮기면(to-canvas) 돌려받은 캔버스 실행을 읽어 둔다", async () => {
    const calls: [string, RequestInit | undefined][] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (url, init) => {
      calls.push([String(url), init]);
      const data = String(url).includes("/to-canvas") ? { jobId: 40, analystViewId: 9 }
        : { id: 9, canvasId: 5, jobId: 40, status: "SUCCEEDED", errorMessage: null, asOfDate: "2026-03-31", company: "KT", selectedCardIds: ["c1"],
          result: { opinion: { label: "BUY", probs: { BUY: 0.8 } }, summary: { title: "옮긴 결과", body: "", cites: [] }, evidenceCardIds: ["c1"] } };
      return new Response(JSON.stringify({ data }), { status: String(url).includes("/to-canvas") ? 201 : 200 });
    });
    const run = await moveInsightToCanvas("insight-3", "5", [{ id: "c1", tableId: "T", rows: [5], cols: [0] }]);
    expect(calls[0][0]).toContain("/api/v1/analyst-insights/3/to-canvas");
    expect(JSON.parse(String(calls[0][1]!.body))).toEqual({ canvasId: 5, cards: [{ id: "c1", tableId: "T", rows: [5], cols: [0] }] });
    expect(calls[1][0]).toContain("/api/v1/analyst-views/9");
    expect(run).toMatchObject({ id: "9", title: "옮긴 결과", evidenceCardIds: ["c1"] });
    expect(run.annual).toBeUndefined();  // 캔버스 실행이라 근거 바뀜 · 다시 생성이 그대로 동작한다
    expect(analystViewRuns["9"]).toEqual(run);
    await expect(moveInsightToCanvas("annual-KT-2025", "5", [])).rejects.toThrow("서버의 연간 결과만");
    vi.restoreAllMocks();
  });

  it("to-canvas로 옮길 근거 표는 결과 순서대로 앞에서부터 50개까지만 보내고, 잘렸으면 알린다", () => {
    const many = Array.from({ length: 53 }, (_, i) => ({ tableId: `T${i}`, rows: [i], cols: [0] }));
    const cut = capEvidenceTables(many);
    expect(TO_CANVAS_TABLES_MAX).toBe(50);
    expect(cut.tables.map((t) => t.tableId)).toEqual(many.slice(0, 50).map((t) => t.tableId));
    expect(cut.notice).toBe("근거 표 53개 중 50개만 옮겼어요.");
    expect(capEvidenceTables(many.slice(0, 50))).toEqual({ tables: many.slice(0, 50), notice: "" });
    const server = appSource.slice(appSource.indexOf("async function placeInsightOnServer("), appSource.indexOf("function onDrop("));
    expect(server).toContain("const { tables, notice } = capEvidenceTables(run.evidenceTables ?? []);");
  });

  it("서버 캔버스는 연동이 켜져 있을 때만 서버에서 읽고 상태(READY · PENDING · FAILED · NONE)를 그대로 돌려준다", async () => {
    const reply = (data: unknown) => vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response(JSON.stringify({ data }), { status: 200 }));
    expect(await loadAnnualAnalystView("KT", 2025, "local", "server")).toEqual({ status: "NONE" });  // 연동 꺼짐: 예시도 서버 요청도 없음
    reply(insight());
    const ready = await loadAnnualAnalystView("KT", 2025, "server", "server");
    expect(ready).toMatchObject({ status: "READY", run: { id: "insight-3" } });
    expect(analystViewRuns["insight-3"]).toMatchObject({ annual: true });
    expect(String(vi.mocked(fetch).mock.calls.at(-1)![0])).toContain("/api/v1/analyst-insights?company=KT&year=2025");
    reply(insight({ status: "PENDING", result: null }));
    expect(await loadAnnualAnalystView("KT", 2025, "server", "server")).toEqual({ status: "PENDING" });
    reply(insight({ status: "FAILED", result: null, errorMessage: "모델 서버 오류" }));
    expect(await loadAnnualAnalystView("KT", 2025, "server", "server")).toEqual({ status: "FAILED", error: "모델 서버 오류" });
    reply(insight({ status: "NONE", analystInsightId: null, result: null }));
    expect(await loadAnnualAnalystView("KT", 2025, "server", "server")).toEqual({ status: "NONE" });
    vi.restoreAllMocks();
  });

  it("로컬 예시는 backend와 같은 모양(근거 표 셀 · 표 셀 cite)이고 로컬 데모 캔버스에서만 READY다", async () => {
    const run = annualAnalystView("KT", 2025);
    expect(run).toMatchObject({ id: "annual-KT-2025", company: "KT", annual: true, opinion: { label: "BUY" } });
    expect(run.priceHistory!.at(-1)!.date).toBe("2025-12-31");
    expect(run.evidenceTables).toEqual([{ tableId: "KT_2026Q1:1:1", rows: [0, 1], cols: [0, 1] }]);
    expect(run.cites.map((c) => c.cite)).toEqual(["[KT_2026Q1:1:1#r0c1]", "[KT_2026Q1:1:1#r1c1]"]);
    expect(annualAnalystView("LGU+", 2025).evidenceTables![0].tableId).toBe("LGU_2026Q1:1:1");
    expect(loadLocalAnalystView("annual-KT-2025")).toEqual(run);  // 캔버스에 놓은 카드가 다시 읽을 수 있다
    const local = await loadAnnualAnalystView("SKT", 2025, "local", "local");
    expect(local.status).toBe("READY");
    if (local.status === "READY") expect(analystViewRuns[local.run.id]).toEqual(local.run);
  });

  it("표 셀 근거는 캔버스의 같은 표 카드로 이동하고, 없으면 그대로 둔다", () => {
    const c = { cite: "[KT_2026Q1:1:1#r0c1]", cardId: null };
    const tb: Card = { id: "t", kind: "table", tableId: "KT_2026Q1:1:1", rows: [0], cols: [0], vcol: 0, edits: {}, sort: null, checked: false, x: 0, y: 0 };
    expect(resolveCite(c, [tb]).cardId).toBe("t");
    expect(resolveCite(c, []).cardId).toBeNull();
    expect(resolveCite({ cite: "[doc:41]", cardId: null }, [tb]).cardId).toBeNull();
    expect(resolveCite({ ...c, cardId: "x" }, [doc("x", "1"), tb]).cardId).toBe("x");
  });

  it("끌어 놓으면 근거 표 카드와 의견 카드를 같은 동기 실행에서 만들고 근거 → 의견 카드로 잇는다(한 묶음 · 되돌리기 한 번). 서버 캔버스는 to-canvas로 실행을 만든 뒤 같은 ID로 놓는다", () => {
    const local = appSource.slice(appSource.indexOf("function placeAnalyst("), appSource.indexOf("async function placeInsightOnServer("));
    expect(local).not.toMatch(/await|setTimeout\(\(\) => cv\./);
    expect(local).toContain("tables.map((tb, i) => cv.addTableCard(tb.tableId, tb.rows, tb.cols, tb.cols[0],");
    expect(local.indexOf('if (SYNC_MODE === "server") { void placeInsightOnServer(run, at); return next; }')).toBeLessThan(local.indexOf("cv.addAnalystView("));
    const server = appSource.slice(appSource.indexOf("async function placeInsightOnServer("), appSource.indexOf("function onDrop("));
    // 표 카드 ID를 먼저 만들어 요청에 싣고, 같은 ID로 add_card. 돌려받은 실행 번호로 add_analyst_view를 같은 동기 실행에서 보낸다
    expect(server).toContain("const cards = tables.map((tb) => ({ id: crypto.randomUUID(), ...tb }));");
    expect(server).toContain("const moved = await moveInsightToCanvas(run.id, cid, cards, ctl.signal);");
    expect(server).toMatch(/cv\.addTableCard\(c\.tableId, c\.rows, c\.cols, c\.cols\[0\], [^\n]*undefined, c\.id\)\)[\s\S]*cv\.addAnalystView\(Number\(moved\.id\)/);
    expect(server.slice(server.indexOf("const size"), server.indexOf("cv.addAnalystView("))).not.toContain("await ");  // 표 카드와 의견 카드 사이에 기다림이 없다(한 묶음)
    expect(server).toContain('agentFeedback.value = { kind: "error", text: analystViewErrorMessage(err) };');
    expect(appSource).toContain('else if (p.kind === "analyst") x = placeAnalyst(p.runId!, pos) ?? x;');
    expect(panelSource).toContain('<AnalystViewBody :run="insightRun" :alive="() => false" />');
    expect(panelSource).toContain('v-bind="pk(analystPick(insightRun))"');
    expect(panelSource).toMatch(/insight === 'loading'[\s\S]*insight === 'error'[\s\S]*insightStatus === 'PENDING'[\s\S]*insightStatus === 'FAILED'[\s\S]*준비 중이에요/);
    // 연간 결과는 캔버스 실행이 아니라 근거 바뀜 · 다시 생성을 끈다
    expect(nodeSource).toContain("run.value && !run.value.annual ? evidenceChanges(");
  });
});


describe("투자의견 · 목표주가 방향 차트(디자인 기준 이미지)", () => {
  it("머리 문장은 핵심 말을 따로 돌려주고 매수 · 상향은 빨강, 매도 · 하향은 파랑, 나머지는 진한 글자로 칠한다", () => {
    expect(opinionHeadline({ label: "BUY", probs: { BUY: 0.62 } })).toEqual({ pre: "고른 자료로 모델이 추정한 투자의견은 ", key: "매수", post: "예요(확률 62%).", tone: "up" });
    expect(opinionHeadline({ label: "HOLD", probs: { HOLD: 0.5 } })).toMatchObject({ key: "중립", post: "이에요(확률 50%).", tone: "flat" });
    expect(opinionHeadline({ label: "SELL", probs: {} }).tone).toBe("down");
    expect(directionHeadline({ label: "KEEP", probs: { KEEP: 0.58 } })).toEqual({ pre: "모델은 목표주가가 지금보다 ", key: "유지", post: "될 것으로 봤어요(확률 58%).", tone: "flat" });
    expect(directionHeadline({ label: "UP", probs: {} }).tone).toBe("up");
    expect(opinionHeadline(null).key).toBe("");
  });

  it("부채꼴 이름표는 방향과 확률만 보이고 금액 · 상승률은 없다(#656)", () => {
    expect(DIRECTION_FAN_ORDER.map((d) => fanLabel(d, 30))).toEqual(["상향 30%", "유지 30%", "하향 30%"]);
    expect(OPINION_BAR_ORDER).toEqual(["SELL", "HOLD", "BUY"]);
    expect(bodySource).toContain("부채꼴은 방향과 확률만 보이는 그림이며 목표주가 금액이 아닙니다.");
  });

  it("주가 선의 점은 영역 안에 맞추고, 값이 같으면 가운데 높이, 비면 점이 없다", () => {
    const box = { x: 0, y: 10, w: 100, h: 50 };
    expect(pricePoints([{ close: 10 }, { close: 20 }, { close: 15 }], box)).toEqual([[0, 60], [50, 10], [100, 35]]);
    expect(pricePoints([{ close: 5 }, { close: 5 }], box)).toEqual([[0, 35], [100, 35]]);
    expect(pricePoints([], box)).toEqual([]);
  });

  it("차트는 대시보드와 같은 svg.dchart를 쓰고 새 차트 라이브러리를 쓰지 않으며, 색은 --av-* 토큰이다", () => {
    expect(bodySource).toMatch(/<svg class="dchart av-chart"/);
    expect(bodySource).not.toMatch(/import .*(chart\.js|echarts|d3|apexcharts)/i);
    expect(bodySource).toContain('"var(--av-up)"');
    expect(bodySource).toContain('fill: f.bg');
  });
});

describe("pre-PR 리뷰 반영(#658)", () => {
  it("다시 생성도 연동 스위치를 본다: 꺼져 있으면 실행하지 않고 준비 중이라고 알린다(서버 캔버스에 로컬 실행 번호를 보내지 않게)", () => {
    const start = appSource.slice(appSource.indexOf("function startAgent("), appSource.indexOf("function confirmAgentNote("));
    // 연동 스위치 검사가 regen 예외보다 먼저 온다
    expect(start.indexOf("if (!agentEnabled(kind))")).toBeGreaterThan(0);
    expect(start.indexOf("if (!agentEnabled(kind))")).toBeLessThan(start.indexOf("if (!rg && agentActions"));
    expect(appSource).toContain('const agentEnabled = (kind: AiKind) => (kind === "summary" ? SUMMARY_ENABLED : ANALYST_VIEW_ENABLED);');
    expect(appSource).toContain("if (agentBusy.value || !cv.canEdit || !agentEnabled(kind) ||");
    const regen = appSource.slice(appSource.indexOf("function regenerateAi("), appSource.indexOf("function finalizeAi("));
    expect(regen).toContain("startAgent(c.kind, company);");  // 다시 생성도 startAgent의 검사를 지난다
  });

  it("서버 캔버스에서는 애널리스트 연동이 꺼져 있어도 연간 인사이트 예시를 보이지 않는다(로컬 실행 번호로 놓지 않게)", async () => {
    expect(await loadAnnualAnalystView("SKT", 2025, "local", "server")).toEqual({ status: "NONE" });
    expect((await loadAnnualAnalystView("SKT", 2025, "local", "local")).status).toBe("READY");
  });

  it("연간 결과는 카드를 고르지 않았으므로 '고른 자료'를 빼고 말하고 표기한다", () => {
    expect(opinionHeadline({ label: "BUY", probs: { BUY: 0.6 } }, true).pre).toBe("모델이 추정한 투자의견은 ");
    expect(bodySource).toContain("{{ run.annual ? ANALYST_VIEW_DISCLAIMER_ANNUAL : ANALYST_VIEW_DISCLAIMER }}");
    expect(ANALYST_VIEW_DISCLAIMER_ANNUAL).not.toContain("고른");
  });
});

describe("#674 리뷰: 숨은 하단 바 단축키 · 옮기기 중복", () => {
  it("stella 입력창이 열려 있으면 비교 · 요약 · 애널리스트 단축키를 받지 않는다(숨은 말풍선으로 실행하지 않게)", () => {
    expect(appSource).toContain('const hiddenDock = promptOpen.value && (dock === "compare" || dock === "summary" || dock === "analyst");');
    expect(appSource).toContain("if (dock && !hiddenDock) { e.preventDefault(); pressDock(dock); }");
  });

  it("연간 결과 옮기기는 바쁜 동안 받지 않고 이유를 알리며, 옮기는 동안 바쁨으로 표시해 두 번 불리지 않는다(취소 가능)", () => {
    const fn = appSource.slice(appSource.indexOf("async function placeInsightOnServer("), appSource.indexOf("function onDrop("));
    expect(fn).toContain('if (agentBusy.value) { flashBusyNote("지금 실행 중이라 끝난 뒤에 다시 옮겨 주세요"); return; }');
    expect(fn.indexOf("agentBusy.value = true;")).toBeLessThan(fn.indexOf("await moveInsightToCanvas("));
    expect(fn).toContain("const ctl = agentCtl = new AbortController();");
    expect(fn).toMatch(/finally \{[\s\S]*agentBusy\.value = false;/);
  });
});
