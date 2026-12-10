// 도장 종류(#245, #737). 스토어 · 실시간 반영(sync/apply) · 서버 스냅샷(sync/snapshot)이 함께 쓰므로 스토어와 따로 둔다(서로 불러오지 않게).
// 서버(canvas CanvasEventService.STAMP_KINDS, #763)와 같은 10종이다.
export const STAMP_KINDS = ["best", "like", "meh", "important", "review", "attention", "checked", "fix", "idea", "thanks"] as const;
export type StampKind = (typeof STAMP_KINDS)[number];
/** 도장 이름(메뉴 · 툴팁 · 낭독). 원본 도장 그림의 글자와 같다 */
export const STAMP_NAMES: Record<StampKind, string> = {
  best: "최고예요", like: "좋아요", meh: "별로예요", important: "중요", review: "검토 요청",
  attention: "주목", checked: "확인 완료", fix: "수정 필요", idea: "아이디어", thanks: "고마워요",
};
export const isStampKind = (v: unknown): v is StampKind => typeof v === "string" && (STAMP_KINDS as readonly string[]).includes(v);
