// 캔버스 카드 색 계열(#689): 카드 맨 위 얇은 색 힌트 · 고른 카드 링 · 고른 카드 알약 태그가 같은 색을 쓰도록 종류 → 계열을 한 곳에서 정한다.
// co = 공시 표 · 공시 원문(회사색: SKT · KT · LGU+ · SKB, 회사는 카드의 data-cc), gray = 비교 · 대시보드, ir · news · int = 문서, memo, summary · analyst = AI 카드 각자 색.
export type KindFamily = "co" | "gray" | "ir" | "news" | "int" | "memo" | "summary" | "analyst";

const DOC_FAMILY: Record<string, KindFamily> = { dart: "co", ir: "ir", prelim: "ir", ar: "ir", news: "news", internal: "int" };
const CARD_FAMILY: Record<string, KindFamily> = {
  table: "co", compare: "gray", chart: "gray", dash: "gray", memo: "memo", summary: "summary", analyst_view: "analyst",
};

/** 카드 종류(`card.kind`)와 문서 종류(`doc.kind`, 문서 카드일 때만)의 색 계열. 모르면 gray */
export function cardFamily(cardKind: string | undefined, docKind?: string): KindFamily {
  if (cardKind === "doc") return DOC_FAMILY[docKind ?? ""] ?? "gray";
  return CARD_FAMILY[cardKind ?? ""] ?? "gray";
}

// 하단 도크 [비교] · [요약] · [애널리스트] 버튼 아이콘(20 × 20, 선). 고정 문자열이라 v-html로 그린다
export const KIND_ICON = {
  compare: '<rect x="2.5" y="5" width="6" height="10" rx="1.5"/><rect x="11.5" y="5" width="6" height="10" rx="1.5"/><path d="M8.5 10h3"/>',
  summary: '<path d="M4 5.5h8M4 9.5h5M4 13.5h4"/><path d="M14.5 8l.9 2.1 2.1.9-2.1.9-.9 2.1-.9-2.1-2.1-.9 2.1-.9z"/>',
  analyst: '<path d="M3.5 14l4-4 3 2.5 6-6"/><path d="M12.5 6.5h4v4"/>',
} as const;
