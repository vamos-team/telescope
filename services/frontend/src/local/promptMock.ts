// 캔버스 AI 프롬프트 카드 배치 로컬(데모) 목업(#528, #527 PR #532 계약 기준).
// 로컬 데모 모드(SYNC_MODE=local)에서만 사용하며, 서버 공유 캔버스에서는 실행하지 않는다.
// 로컬 목업은 뉴스를 고르지 않으며(table · compare · doc(IR/공시) · dash만 반환. 서버 news 카드는 normalizePromptLayout이 doc으로 바꿈),
// 서버 응답과 동일한 임시 키(p1…) · documentId · memo · asOfDate · warnings 형식을 반환한다.
import { api } from "../api";
import type { PromptJobProgress, PromptLayoutPlan, PromptPlanCard, PromptPlanLink } from "../sync/promptLayout";

/** 로컬 데모 데이터(1Q26 공시·IR, 2026-05-08~15 발행)의 실제 기준일. */
export const LOCAL_DEMO_AS_OF_DATE = "2026-05-15";

/** 캔버스 분기 문자열(예: "2026년 1분기")을 해당 분기 말일 YYYY-MM-DD로 바꾼다. */
export function quarterToAsOfDate(quarter?: string): string {
  const m = /(\d{4})년\s*([1-4])분기/.exec(quarter ?? "");
  if (!m) return "2026-03-31";
  const year = m[1];
  const endByQ: Record<string, string> = { "1": "03-31", "2": "06-30", "3": "09-30", "4": "12-31" };
  return `${year}-${endByQ[m[2]] ?? "03-31"}`;
}

/** 로컬 데모 fixture의 기준일: 기본 2026년 1분기 데모는 실제 1Q26 공시/IR 발행일(2026-05-15)과 맞춘다. */
function localFixtureAsOfDate(pageQuarter?: string): string {
  if (!pageQuarter || pageQuarter === "2026년 1분기") return LOCAL_DEMO_AS_OF_DATE;
  return quarterToAsOfDate(pageQuarter);
}

/** 로컬 fixture 표 ID의 공시 기준일(2026Q1 공시는 2026-05-15 발행). */
function localTableDate(tableId: string): string | null {
  if (/2026Q1/i.test(tableId)) return LOCAL_DEMO_AS_OF_DATE;
  return null;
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
 * 기준일(asOfDate) 이후에 발행된 공시 표 · 문서 카드와
 * 그로 인해 원본이 2개 미만이 된 비교 카드 · 고아 연결을 함께 제외한다.
 */
function filterByAsOfDate(cards: PromptPlanCard[], links: PromptPlanLink[], asOfDate: string) {
  const keptBase = cards.filter((c) => {
    if (c.kind === "compare") return false;
    if (c.kind === "doc") {
      const docDate = api.docs.get(c.documentId)?.date;
      return !docDate || docDate <= asOfDate;
    }
    if (c.kind === "table") {
      const tDate = localTableDate(c.tableId);
      return !tDate || tDate <= asOfDate;
    }
    return true;
  });
  const baseKeys = new Set(keptBase.map((c) => c.key));
  const keptCompare = cards.filter((c) =>
    c.kind === "compare" && c.sources.filter((s) => baseKeys.has(s)).length >= 2,
  );
  const keptCards = [...keptBase, ...keptCompare];
  const keptKeys = new Set(keptCards.map((c) => c.key));
  const keptLinks = links.filter((l) => keptKeys.has(l.source) && keptKeys.has(l.target));
  return {
    cards: keptCards,
    links: keptLinks,
    droppedCount: (cards.length - keptCards.length) + (links.length - keptLinks.length),
  };
}

/**
 * 로컬 데모 배치안 생성기.
 * - "실패" 포함: 작업 FAILED 흐름 검증
 * - "빈결과" 또는 "없음" 포함, 또는 1Q26 fixture 기준일보다 이른 분기: SUCCEEDED + 빈 cards + warnings[0] 검증
 * - 그 외: 공시 표 · 비교 카드 · IR 문서 · 대시보드 고정 예시 배치안 반환 (뉴스 카드 제외, 기준일 필터 준수)
 */
export async function runLocalPromptLayout(
  prompt: string,
  options: { signal?: AbortSignal; onProgress?: (p: PromptJobProgress) => void; delayMs?: number; pageQuarter?: string } = {},
): Promise<PromptLayoutPlan> {
  const { signal, onProgress, delayMs = 650, pageQuarter } = options;
  const asOfDate = localFixtureAsOfDate(pageQuarter);
  onProgress?.({ status: "QUEUED" });
  if (delayMs > 0) await sleep(Math.round(delayMs * 0.45), signal);
  onProgress?.({ status: "RUNNING" });
  if (delayMs > 0) await sleep(Math.round(delayMs * 0.55), signal);
  signal?.throwIfAborted();

  const text = prompt.trim();
  if (/실패|오류|error/i.test(text)) {
    throw new Error("카드 배치안을 만드는 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.");
  }
  if (/빈결과|결과없음|없음/.test(text) || asOfDate < LOCAL_DEMO_AS_OF_DATE) {
    return {
      asOfDate,
      droppedCount: 0,
      cards: [],
      links: [],
      warnings: [`기준 시점(${asOfDate}) 이전에 입력과 맞는 자료를 찾지 못했습니다.`],
    };
  }

  const raw: { cards: PromptPlanCard[]; links: PromptPlanLink[] } = /capex|설비투자|감가상각|재무상태/i.test(text)
    ? {
        cards: [
          { key: "p1", kind: "table", tableId: "SKT_2026Q1:2:1", cols: [0, 1], vcol: 1, reason: "SKT 연결재무상태표" },
          { key: "p2", kind: "table", tableId: "KT_2026Q1:0:1", cols: [0], vcol: 0, reason: "KT 연결재무상태표" },
          { key: "p3", kind: "compare", sources: ["p1", "p2"], reason: "SKT · KT 재무상태 비교" },
          { key: "p4", kind: "doc", documentId: "ir-skt-1q26", reason: "SKT 1Q26 실적발표 IR" },
          { key: "p5", kind: "dash", panel: "capex" },
        ],
        links: [
          { source: "p4", target: "p3", memo: "IR 발표 자료의 투자·재무 설명과 비교 표 대조" },
          { source: "p1", target: "p5", memo: "SKT 연결재무상태표와 설비투자 추세 대시보드 연결" },
        ],
      }
    : {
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
      };

  const filtered = filterByAsOfDate(raw.cards, raw.links, asOfDate);
  return { asOfDate, droppedCount: filtered.droppedCount, cards: filtered.cards, links: filtered.links, warnings: [] };
}
