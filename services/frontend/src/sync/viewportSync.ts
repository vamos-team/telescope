// 협업자 화면 따라가기(Follow, #637)의 영역 계산. 규약: docs/backend/api-spec.md 5.6 "보고 있는 영역"
// - 보내는 쪽: Vue Flow 뷰포트(이동 x · y, 확대 zoom)와 캔버스 창 크기로 "캔버스 좌표의 보이는 사각형"을 만든다.
// - 받는 쪽: 그 사각형이 내 창에 꼭 맞게 들어오는 확대 비율과 이동 값을 구한다(창 크기가 달라도 같은 범위가 보인다).
import type { SharedViewport, ViewportLens, ViewportRect } from "./protocol";

/** Vue Flow 뷰포트: 화면 좌표 = 캔버스 좌표 × zoom + (x, y) */
export interface FlowViewport { x: number; y: number; zoom: number }
export interface Size { width: number; height: number }

/** 지금 창에 보이는 캔버스 영역. 창 크기나 확대 값이 0 이하이면(아직 그려지지 않음) null */
export function visibleRect(v: FlowViewport, size: Size): ViewportRect | null {
  if (!(v.zoom > 0) || !(size.width > 0) || !(size.height > 0)) return null;
  return { x: -v.x / v.zoom, y: -v.y / v.zoom, width: size.width / v.zoom, height: size.height / v.zoom };
}

/**
 * 사각형 전체가 내 창에 들어오도록 맞춘 뷰포트. 가로세로 비율이 다르면 남는 쪽은 여백이 생기고 가운데를 맞춘다.
 * 확대 비율은 캔버스 허용 범위(minZoom ~ maxZoom) 안으로 자른다.
 */
export function fitRect(rect: ViewportRect, size: Size, minZoom: number, maxZoom: number): FlowViewport | null {
  if (!(rect.width > 0) || !(rect.height > 0) || !(size.width > 0) || !(size.height > 0)) return null;
  const zoom = Math.min(maxZoom, Math.max(minZoom, Math.min(size.width / rect.width, size.height / rect.height)));
  const cx = rect.x + rect.width / 2, cy = rect.y + rect.height / 2;
  return { x: size.width / 2 - cx * zoom, y: size.height / 2 - cy * zoom, zoom };
}

/** 두 영역이 사실상 같은지(캔버스 좌표 0.5 이내). 같은 값을 다시 보내지 않으려고 쓴다 */
export function sameRect(a: ViewportRect | null, b: ViewportRect | null, eps = 0.5): boolean {
  if (!a || !b) return a === b;
  return Math.abs(a.x - b.x) < eps && Math.abs(a.y - b.y) < eps
    && Math.abs(a.width - b.width) < eps && Math.abs(a.height - b.height) < eps;
}

/**
 * 다른 사람에게 알릴 영역. 누군가를 따라가는 중이면 그 사람 영역을, 아니면 내 창에 보이는 영역을 알린다.
 * 내 창 영역(fitRect로 넓어진 범위)을 알리면 서로 따라갈 때 주고받을수록 영역이 커져 최소 확대까지 밀려난다.
 */
export function sharedRect(followed: ViewportRect | null, own: ViewportRect | null): ViewportRect | null {
  return followed ?? own;
}

/** 두 돋보기 상태가 같은지(둘 다 없거나 같은 카드). 영역이 그대로여도 돋보기가 바뀌면 보내려고 쓴다(#965) */
export function sameLens(a: ViewportLens | null | undefined, b: ViewportLens | null | undefined): boolean {
  return (a?.cardId ?? null) === (b?.cardId ?? null);
}

/** 보낸 값과 사실상 같은지: 영역과 돋보기가 모두 같을 때 */
export function sameShared(a: SharedViewport | null, b: SharedViewport | null): boolean {
  if (!a || !b) return a === b;
  return sameRect(a, b) && sameLens(a.lens, b.lens);
}

/**
 * 다른 사람에게 알릴 돋보기 상태(#965). 누군가를 따라가는 중이면 그 사람의 돋보기를 그대로 넘기고(영역의 sharedRect와 같이,
 * A→B→C로 이어 따라가도 C가 A의 돋보기를 본다), 아니면 내 돋보기다. 카드 ID가 없으면 null.
 */
export function sharedLens(following: boolean, followedCardId: string | null, ownCardId: string | null): ViewportLens | null {
  const id = following ? followedCardId : ownCardId;
  return id ? { cardId: id } : null;
}

