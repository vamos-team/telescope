/**
 * 보고서 생성 로컬(데모) 예시(#832). 서버 없이 화면을 확인하도록 묶음마다 같은 모양의 고정 보고서를 만든다.
 * 숫자는 예시 값이고, 가짜임을 경고(`warnings`)에 밝힌다. 블록은 text · table · quote · calc 하나씩, 참고 의견은 OK 하나다.
 */
import type { BundlePreview } from "../components/reportBundle";
import type { ReportDoc, ReportSession, ReportSessionSummary } from "../components/report";

export const LOCAL_REPORT_WARNING = "로컬 예시 보고서입니다. 실제 자료로 쓴 결과가 아닙니다.";

export function localReportDoc(bundle: BundlePreview, asOfDate: string, quarter: string): ReportDoc {
  const [memo] = bundle.memoIds;
  const evidence = bundle.cardIds.filter((id) => !bundle.memoIds.includes(id));
  const tableCard = evidence[0] ?? memo ?? "";
  return {
    title: `${bundle.name}: 영업이익이 전년보다 늘었습니다`,
    lead: "4분기 영업이익은 1조원으로 전년 같은 분기보다 4.2% 늘었습니다 [[b2]] [[b4]]. IR 자료는 비용 효율화를 이유로 듭니다 [[b3]].",
    bundleName: bundle.name,
    quarter,
    asOfDate,
    sections: [
      { heading: "영업이익 흐름", blocks: [
        { id: "b1", type: "text", text: "영업이익은 1조원으로 기록됐습니다 [[b2]]. 전년 같은 분기의 9,596억원보다 늘었습니다 [[b2]]." },
        { id: "b2", type: "table", evidenceNo: 1, cardId: tableCard, rows: [5], cols: [0, 1], highlight: [{ r: 5, c: 0 }], caption: "연결 영업이익(예시)",
          filled: { tableId: "예시", unit: "억원", header: ["2025Q4", "2024Q4"], rows: [{ r: 5, label: "영업이익", values: [10000, 9596] }], rceptDate: asOfDate } },
        { id: "b4", type: "calc", evidenceNo: 2, op: "growth", caption: "전년 같은 분기 대비 증가율",
          inputs: [{ cardId: tableCard, r: 5, c: 0 }, { cardId: tableCard, r: 5, c: 1 }],
          filled: { value: 4.2, display: "+4.2%", inputs: [{ label: "영업이익", period: "2025Q4", value: 10000, display: "1조원" },
            { label: "영업이익", period: "2024Q4", value: 9596, display: "9,596억원" }] } },
      ] },
      { heading: "회사 설명", blocks: [
        { id: "b3", type: "quote", evidenceNo: 3, cardId: evidence[1] ?? tableCard, unitId: "p4", caption: "IR 자료 4쪽(예시)",
          filled: { documentVersionId: "예시", title: "IR 자료(예시)", publishedDate: asOfDate, before: "4분기에는 ",
            match: "비용 효율화로 영업이익이 개선되었습니다", after: ". 무선 가입자도 늘었습니다." } },
        { id: "b5", type: "note", text: "다음 분기 전망은 묶음 자료에 없어 다루지 않았습니다." },
      ] },
    ],
    notes: [],
    opinions: [{ company: "SKT", status: "OK", opinion: { label: "BUY", probs: { BUY: 0.72, HOLD: 0.23, SELL: 0.05 } },
      targetDirection: { label: "UP", probs: { UP: 0.55, KEEP: 0.38, DOWN: 0.07 } }, agenda: ["비용 효율화", "가입자"], message: null,
      currentPrice: { value: 53500, unit: "원", date: "2026-03-30" }, evidenceTypes: ["주주환원", "실적"], missingInputs: ["직전 리포트"],
      model: "skala3-telescope/Jupeter-v1.1" }],
    opinionsSkippedReason: null,
    aiCards: [],
    appendix: [],
    basis: bundle.cardIds.map((id) => {
      const memo = bundle.memoIds.includes(id);
      const n = (memo ? bundle.memoIds : evidence).indexOf(id) + 1;
      return { cardId: id, kind: memo ? "memo" : "card", label: memo ? `메모 ${n}` : `근거 카드 ${n}`, usedInBody: id === tableCard || id === evidence[1] };
    }),
    warnings: [LOCAL_REPORT_WARNING],
  };
}

const sessions = new Map<string, ReportSession[]>();

/** 로컬 예시 보고서를 만들고 캔버스별 목록에 넣는다(새로 고치면 사라진다). */
export function addLocalReport(canvasId: string, session: ReportSession): void {
  sessions.set(canvasId, [session, ...(sessions.get(canvasId) ?? [])]);
}

export const localReport = (reportId: string): ReportSession | undefined =>
  [...sessions.values()].flat().find((s) => s.reportId === reportId);

export const localReportList = (canvasId: string): ReportSessionSummary[] =>
  (sessions.get(canvasId) ?? []).map((s) => ({ reportId: s.reportId, createdAt: s.createdAt,
    runs: s.runs.map((r) => ({ runId: r.runId, status: r.status, bundleName: r.bundleName, title: r.doc?.title ?? null })) }));
