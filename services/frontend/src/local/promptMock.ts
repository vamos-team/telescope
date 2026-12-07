// 캔버스 AI 프롬프트 카드 배치 로컬(데모) 목업(#528, #527 PR #532 계약 기준).
// 뉴스 카드는 이번 범위에서 제외되며(table · compare · doc(IR/공시) · dash만 반환),
// 서버 응답과 동일한 임시 키(p1…) · documentId · memo · asOfDate · warnings 형식을 반환한다.
import { api } from "../api";
import { FILING_SYNC_MODE } from "../sync/config";
import type { PromptJobProgress, PromptLayoutPlan, PromptPlanCard, PromptPlanLink } from "../sync/promptLayout";

/** 캔버스 분기 문자열(예: "2026년 1분기")을 해당 분기 말일 YYYY-MM-DD로 바꾼다. */
export function quarterToAsOfDate(quarter?: string): string {
  const m = /(\d{4})년\s*([1-4])분기/.exec(quarter ?? "");
  if (!m) return "2026-03-31";
  const year = m[1];
  const endByQ: Record<string, string> = { "1": "03-31", "2": "06-30", "3": "09-30", "4": "12-31" };
  return `${year}-${endByQ[m[2]] ?? "03-31"}`;
}

function sleep(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) { reject(new DOMException("Aborted", "AbortError")); return; }
    const id = window.setTimeout(() => { signal?.removeEventListener("abort", onAbort); resolve(); }, ms);
    const onAbort = () => { clearTimeout(id); reject(new DOMException("Aborted", "AbortError")); };
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

/**
 * 로컬/예시 배치안 생성기.
 * - "실패" 포함: 작업 FAILED 흐름 검증
 * - "빈결과" 또는 "없음" 포함: SUCCEEDED + 빈 cards + warnings[0] 검증
 * - 그 외: 공시 표 · 비교 카드 · IR/공시 문서 · 대시보드 예시 배치안 반환 (뉴스 카드 제외)
 */
export async function runLocalPromptLayout(
  prompt: string,
  options: { signal?: AbortSignal; onProgress?: (p: PromptJobProgress) => void; delayMs?: number; pageQuarter?: string } = {},
): Promise<PromptLayoutPlan> {
  const { signal, onProgress, delayMs = 650, pageQuarter } = options;
  const asOfDate = quarterToAsOfDate(pageQuarter);
  onProgress?.({ status: "QUEUED" });
  if (delayMs > 0) await sleep(Math.round(delayMs * 0.45), signal);
  onProgress?.({ status: "RUNNING" });
  if (delayMs > 0) await sleep(Math.round(delayMs * 0.55), signal);
  signal?.throwIfAborted();

  const text = prompt.trim();
  if (/실패|오류|error/i.test(text)) {
    throw new Error("카드 배치안을 만드는 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.");
  }
  if (/빈결과|결과없음|없음/.test(text)) {
    return {
      asOfDate,
      droppedCount: 0,
      cards: [],
      links: [],
      warnings: [`기준 시점(${asOfDate}) 이전에 입력과 맞는 자료를 찾지 못했습니다.`],
    };
  }

  // 공시/문서가 실제 서버(skala 등)에 연결된 상태면 실제 서버 검색 결과(공시 표 · IR/공시 문서)로 예시 배치안을 만든다
  if (FILING_SYNC_MODE === "server") {
    const isCapex = /capex|설비투자|감가상각/i.test(text);
    const q = isCapex ? "유형자산 취득" : "영업이익";
    const [tables, docs] = await Promise.all([
      api.searchQuestion(q).catch(() => []),
      api.searchDocs(isCapex ? "CAPEX" : "SKT", ["ir", "prelim", "dart"]).catch(() => []),
    ]);
    signal?.throwIfAborted();
    const cards: PromptPlanCard[] = [];
    const links: PromptPlanLink[] = [];
    const pickedTables = tables.slice(0, 2);
    pickedTables.forEach((t, i) => {
      const hitRows = t.hits.map((h) => h.r);
      cards.push({
        key: `p${i + 1}`,
        kind: "table",
        tableId: t.table_id,
        ...(hitRows.length ? { rows: hitRows } : {}),
        reason: `${t.company} ${t.title}`,
      });
    });
    let nextIdx = pickedTables.length + 1;
    let compareKey: string | null = null;
    if (pickedTables.length >= 2) {
      compareKey = `p${nextIdx++}`;
      cards.push({ key: compareKey, kind: "compare", sources: ["p1", "p2"], reason: "주요 계정 비교" });
    }
    const pickedDoc = docs[0];
    let docKey: string | null = null;
    if (pickedDoc) {
      docKey = `p${nextIdx++}`;
      cards.push({ key: docKey, kind: "doc", documentId: pickedDoc.doc.id, reason: pickedDoc.doc.title });
    }
    const dashKey = `p${nextIdx++}`;
    cards.push({ key: dashKey, kind: "dash", panel: isCapex ? "capex" : "opi" });

    if (docKey && compareKey) {
      links.push({ source: docKey, target: compareKey, memo: `${pickedDoc!.doc.title} 설명과 비교 표 대조` });
    } else if (docKey && pickedTables[0]) {
      links.push({ source: docKey, target: "p1", memo: `${pickedDoc!.doc.title} 설명과 공시 표 대조` });
    }
    if (pickedTables[0]) {
      links.push({ source: "p1", target: dashKey, memo: "공시 원본 표와 대시보드 추세 연결" });
    }
    return { asOfDate, droppedCount: 0, cards, links, warnings: [] };
  }

  if (/capex|설비투자|감가상각/i.test(text)) {
    return {
      asOfDate,
      droppedCount: 0,
      cards: [
        { key: "p1", kind: "table", tableId: "SKT_2026Q1:2:1", cols: [0, 1], vcol: 1, reason: "SKT 현금흐름표" },
        { key: "p2", kind: "table", tableId: "KT_2026Q1:2:1", cols: [0], vcol: 0, reason: "KT 현금흐름표" },
        { key: "p3", kind: "compare", sources: ["p1", "p2"], reason: "SKT · KT 설비투자 비교" },
        { key: "p4", kind: "doc", documentId: "ir-skt-1q26", reason: "SKT 1Q26 실적발표 IR" },
        { key: "p5", kind: "dash", panel: "capex" },
      ],
      links: [
        { source: "p4", target: "p3", memo: "IR 발표 자료의 설비투자 집행 설명과 비교 표 대조" },
        { source: "p1", target: "p5", memo: "SKT 공시 설비투자 원본 표와 추세 대시보드 근거 연결" },
      ],
      warnings: [],
    };
  }

  return {
    asOfDate,
    droppedCount: 0,
    cards: [
      { key: "p1", kind: "table", tableId: "SKT_2026Q1:1:1", cols: [0, 1], vcol: 1, reason: "영업이익이 있는 SKT 손익계산서" },
      { key: "p2", kind: "table", tableId: "KT_2026Q1:1:1", cols: [0, 1], vcol: 0, reason: "동종사 KT 손익계산서" },
      { key: "p3", kind: "compare", sources: ["p1", "p2"], reason: "전년 동기 · 동종사 비교" },
      { key: "p4", kind: "doc", documentId: "ir-skt-1q26", reason: "실적 변동 배경을 설명한 IR" },
      { key: "p5", kind: "dash", panel: "opi" },
    ],
    links: [
      { source: "p4", target: "p3", memo: "영업이익 변동 원인(IR 설명)과 비교 표 연결" },
      { source: "p4", target: "p5", memo: "IR 실적 설명과 통신 3사 영업이익 추세 대시보드 연결" },
    ],
    warnings: [],
  };
}
