// 캔버스 카드 종류 표시(#689): 종류 → 색 계열(family) · 탭 이름(label) · 도크 아이콘을 한 곳에서 정한다.
// 색은 계열 7개(공시 · 파생 · IR · 뉴스 · 사내 · 메모 · AI)라 같은 계열 안(표 ↔ 공시 원문, 비교 ↔ 대시보드, 요약 ↔ 애널리스트)은 윗선 탭의 이름으로 가른다.
// 색각 이상에서는 색만으로 못 가르는 쌍이 있으므로 이름(글자)이 1차, 색은 보조다.
export type KindFamily = "fin" | "der" | "ir" | "news" | "int" | "memo" | "ai" | "bad";
export type KindIconName = "table" | "compare" | "dash" | "dart" | "ir" | "news" | "internal" | "memo" | "summary" | "analyst";
export interface KindChip { family: KindFamily; icon: KindIconName; label: string }

/** 문서 `kind`별 칩(공시 원문 · IR · 잠정실적 · AR · 뉴스 · 사내 자료) */
export const DOC_CHIP: Record<string, KindChip> = {
  dart: { family: "fin", icon: "dart", label: "공시 원문" },
  ir: { family: "ir", icon: "ir", label: "IR" },
  prelim: { family: "ir", icon: "ir", label: "잠정실적" },
  ar: { family: "ir", icon: "ir", label: "AR" },
  news: { family: "news", icon: "news", label: "뉴스" },
  internal: { family: "int", icon: "internal", label: "사내 자료" },
};
const DOC_FALLBACK: KindChip = { family: "fin", icon: "dart", label: "문서" };
/** 자료를 찾을 수 없는 문서 카드 */
export const MISSING_CHIP: KindChip = { family: "bad", icon: "dart", label: "자료 없음" };

const CARD_CHIP: Record<string, KindChip> = {
  table: { family: "fin", icon: "table", label: "공시 표" },
  compare: { family: "der", icon: "compare", label: "비교" },
  chart: { family: "der", icon: "compare", label: "비교" },  // 예전 저장본의 시각화 카드는 비교 카드로 보인다
  dash: { family: "der", icon: "dash", label: "대시보드" },
  memo: { family: "memo", icon: "memo", label: "메모" },
  summary: { family: "ai", icon: "summary", label: "AI 요약" },
  analyst_view: { family: "ai", icon: "analyst", label: "애널리스트 Agent" },
};

/** 카드 종류(`card.kind`)와 문서 종류(`doc.kind`, 문서 카드일 때만)에 맞는 칩 */
export function cardChip(cardKind: string | undefined, docKind?: string): KindChip {
  if (cardKind === "doc") return (docKind && DOC_CHIP[docKind]) || DOC_FALLBACK;
  return (cardKind && CARD_CHIP[cardKind]) || CARD_CHIP.compare;
}

// 아이콘(20 × 20, 선): 하단 도크의 [비교] · [요약] · [애널리스트] 버튼이 쓴다(카드 머리에는 아이콘을 두지 않는다). 고정 문자열이라 v-html로 그린다
export const KIND_ICON: Record<KindIconName, string> = {
  table: '<rect x="3" y="4" width="14" height="12" rx="2"/><path d="M3 8.5h14M8 8.5V16"/>',
  compare: '<rect x="2.5" y="5" width="6" height="10" rx="1.5"/><rect x="11.5" y="5" width="6" height="10" rx="1.5"/><path d="M8.5 10h3"/>',
  dash: '<path d="M4 16V9M10 16V4M16 16v-5"/>',
  dart: '<path d="M5.5 3.5h6l3.5 3.5v9.5h-9.5z"/><path d="M11.5 3.5V7H15M8 11h4.5M8 14h3"/>',
  ir: '<rect x="3" y="4" width="14" height="10" rx="1.8"/><path d="M7 17h6M10 14v3M6.5 10.5l2.5-2.5 2 1.5 2.5-3"/>',
  news: '<path d="M4 4.5h9.5v11H5.5a1.5 1.5 0 0 1-1.5-1.5z"/><path d="M13.5 8H16v6a1.5 1.5 0 0 1-1.5 1.5M6.8 7.5h4M6.8 10h4M6.8 12.5h2.5"/>',
  internal: '<path d="M4 16.5V8l6-4 6 4v8.5zM8 16.5v-4h4v4"/>',
  memo: '<path d="M4 3.5h12v9l-4 4H4z"/><path d="M12 16.5v-4h4"/>',
  summary: '<path d="M4 5.5h8M4 9.5h5M4 13.5h4"/><path d="M14.5 8l.9 2.1 2.1.9-2.1.9-.9 2.1-.9-2.1-2.1-.9 2.1-.9z"/>',
  analyst: '<path d="M3.5 14l4-4 3 2.5 6-6"/><path d="M12.5 6.5h4v4"/>',
};
