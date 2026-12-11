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
/** 찍을 때의 도장 크기(지름, 캔버스 좌표 px). 크기를 바꾼 적 없는 도장은 이 크기로 그린다. 카드와 같은 비율로 커지고 작아진다(#884) */
export const STAMP_SIZE = 72;
/** 도장 크기를 바꿀 수 있는 범위(#888). 서버(canvas CanvasEventService, #886)와 같다 */
export const STAMP_SIZE_MIN = 36, STAMP_SIZE_MAX = 216;
/** 서버가 받는 크기로 맞춘다: 범위 안의 정수 */
export const clampStampSize = (v: number) => Math.round(Math.min(STAMP_SIZE_MAX, Math.max(STAMP_SIZE_MIN, v)));
/** 서버 · 저장본의 크기 값. 바꾼 적 없거나 잘못된 값이면 없음(기본 크기) */
export const stampSizeOf = (v: unknown): { size?: number } => (typeof v === "number" && Number.isFinite(v) ? { size: clampStampSize(v) } : {});
