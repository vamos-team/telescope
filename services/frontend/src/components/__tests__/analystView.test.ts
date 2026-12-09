// #658 애널리스트 의견 카드: 버튼 조건, 대상 회사 후보, 라벨 · 확률 표기, 서버 응답 변환, 근거 선 대상, 고정 예시, 이벤트 반영
import { describe, expect, it } from "vitest";
import type { Doc } from "../../api";
import { ANALYST_VIEW_DISCLAIMER_ANNUAL, analystViewText, companyChoices, directionHeadline, DIRECTION_FAN_ORDER, fanLabel, opinionHeadline, OPINION_BAR_ORDER, pricePoints, resolveCite, DIRECTION_LABEL, isIrOrNewsCard, linkTargets, missingText, OPINION_LABEL, percent, priceText, probRows } from "../analystView";
import { evidenceChanges } from "../summaryCard";
import { analystViewRuns, loadAnnualAnalystView, toAnalystViewRun } from "../../sync/analystView";
import { annualAnalystView, buildLocalAnalystView, loadLocalAnalystView } from "../../local/analystViewMock";
import { parseV2PanelId } from "../../local/dashboard";
import appSource from "../../App.vue?raw";
import panelSource from "../SourcePanel.vue?raw";
import { applyRemote, type CanvasState } from "../../sync/apply";
import { ADD_TYPES, fromServerEvent, toServerEvent } from "../../sync/protocol";
import { replayEvents, toLocalCard } from "../../sync/snapshot";
import type { AnalystViewCard, Card } from "../../stores/canvas";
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

describe("둘러보기 연간 인사이트(#658)", () => {
  it("고정 예시는 연간 결과(annual)이고 근거 테이블(대시보드 패널)과 그 패널을 가리키는 근거를 싣는다(확률 · 주가는 예시)", () => {
    const run = annualAnalystView("KT", 2025);
    expect(run).toMatchObject({ id: "annual-KT-2025", company: "KT", annual: true, opinion: { label: "BUY" } });
    expect(run.priceHistory!.at(-1)!.date).toBe("2025-12-31");
    expect(run.evidenceTables!.map((t) => t.panel)).toEqual(["v2:perf_combo:KT:y:consolidated:eok", "v2:capex_combo:KT:y:consolidated:eok"]);
    expect(run.evidenceTables!.every((t) => parseV2PanelId(t.panel))).toBe(true);
    expect(run.cites.map((c) => c.panel)).toEqual(run.evidenceTables!.map((t) => t.panel));
    expect(loadLocalAnalystView("annual-KT-2025")).toEqual(run);  // 캔버스에 놓은 카드가 다시 읽을 수 있다
  });

  it("서버 모드는 연간 결과 API가 없어 결과 없음으로 두고, 로컬은 예시를 읽어 캐시한다", async () => {
    expect(await loadAnnualAnalystView("SKT", 2025, "server")).toBeNull();
    const run = await loadAnnualAnalystView("SKT", 2025, "local");
    expect(analystViewRuns[run!.id]).toEqual(run);
  });

  it("근거 패널은 캔버스의 같은 패널 대시보드 카드로 이동하고, 없으면 그대로 둔다", () => {
    const c = { cite: "[dash:p]", cardId: null, panel: "p" };
    const dash: Card = { id: "d", kind: "dash", panel: "p", x: 0, y: 0 };
    expect(resolveCite(c, [dash]).cardId).toBe("d");
    expect(resolveCite(c, []).cardId).toBeNull();
    expect(resolveCite({ ...c, cardId: "x" }, [doc("x", "1"), dash]).cardId).toBe("x");
  });

  it("끌어 놓으면 근거 테이블 카드와 의견 카드를 같은 동기 실행에서 만들고 근거 → 의견 카드로 잇는다(한 묶음 · 되돌리기 한 번)", () => {
    const fn = appSource.slice(appSource.indexOf("function placeAnalyst("), appSource.indexOf("function onDrop("));
    expect(fn).not.toMatch(/await|setTimeout\(\(\) => cv\./);
    expect(fn).toContain("(run.evidenceTables ?? []).map((tb, i) => cv.addDash(tb.panel,");
    expect(fn).toContain("cv.addAnalystView(");
    expect(appSource).toContain('else if (p.kind === "analyst") x = placeAnalyst(p.runId!, pos) ?? x;');
    expect(panelSource).toContain('<AnalystViewBody :run="insightRun" :alive="() => false" />');
    expect(panelSource).toContain('v-bind="pk(analystPick(insightRun))"');
    expect(panelSource).toMatch(/insight === 'loading'[\s\S]*insight === 'error'[\s\S]*결과가 아직 없어요/);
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
    expect(start.indexOf("if (!agentEnabled(kind))")).toBeLessThan(start.indexOf("if (!regen.value && agentActions"));
    expect(appSource).toContain('const agentEnabled = (kind: AiKind) => (kind === "summary" ? SUMMARY_ENABLED : ANALYST_VIEW_ENABLED);');
    expect(appSource).toContain("if (agentBusy.value || !cv.canEdit || !agentEnabled(kind) ||");
    const regen = appSource.slice(appSource.indexOf("function regenerateAi("), appSource.indexOf("function finalizeAi("));
    expect(regen).toContain("startAgent(c.kind, company);");  // 다시 생성도 startAgent의 검사를 지난다
  });

  it("서버 캔버스에서는 애널리스트 연동이 꺼져 있어도 연간 인사이트 예시를 보이지 않는다(로컬 실행 번호로 놓지 않게)", async () => {
    expect(await loadAnnualAnalystView("SKT", 2025, "local", "server")).toBeNull();
    expect(await loadAnnualAnalystView("SKT", 2025, "server", "server")).toBeNull();
    expect(await loadAnnualAnalystView("SKT", 2025, "local", "local")).not.toBeNull();
  });

  it("연간 결과는 카드를 고르지 않았으므로 '고른 자료'를 빼고 말하고 표기한다", () => {
    expect(opinionHeadline({ label: "BUY", probs: { BUY: 0.6 } }, true).pre).toBe("모델이 추정한 투자의견은 ");
    expect(bodySource).toContain("{{ run.annual ? ANALYST_VIEW_DISCLAIMER_ANNUAL : ANALYST_VIEW_DISCLAIMER }}");
    expect(ANALYST_VIEW_DISCLAIMER_ANNUAL).not.toContain("고른");
  });
});
