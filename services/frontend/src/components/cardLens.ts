// 캔버스 돋보기(#741)의 계산: 비출 배율, 복제한 카드 화면 정리, 창을 둘 쪽(왼쪽 · 오른쪽).

/** 가장 크게 비추는 배율. 이보다 크면 글자보다 여백이 커져 오히려 읽기 어렵다 */
export const LENS_MAX_ZOOM = 1.6;
/** 카드가 창보다 넓어도 이보다 작게 줄이지 않는다(그때는 가로로 스크롤) */
export const LENS_MIN_ZOOM = 0.6;

/**
 * 카드를 창 안쪽 폭에 맞춰 비출 배율. 0.05 단위로 내림해 창 폭이 조금 바뀔 때마다 글자가 흔들리지 않게 한다.
 *
 * @param cardW 캔버스 배율과 상관없는 카드 본래 폭(px)
 * @param innerW 창 안쪽 폭(px)
 */
export function lensScale(cardW: number, innerW: number): number {
  if (!(cardW > 0) || !(innerW > 0)) return 1;
  const z = Math.floor((innerW / cardW) * 20) / 20;
  return Math.min(LENS_MAX_ZOOM, Math.max(LENS_MIN_ZOOM, z));
}

// 비춘 화면에서 뺄 것: 선 잇는 점 · 메모 달기 · 근거 펼치기 버튼(캔버스에서만 쓰는 손잡이)
const DROP = ".vue-flow__handle, .addmemo, .expandev";
// 캔버스의 고르기 · 끌기 · 흐림 표시. 비춘 화면은 늘 또렷한 기본 모습으로 보인다
const STATE = ["selected", "dragging", "dim", "act", "rel", "picked", "lensed"];

/**
 * 복제한 카드 화면을 창에 넣을 수 있게 정리한다(제자리에서 고침).
 * 위치(style) · 고르기 표시를 지우고, 손잡이를 빼고, 입력 중인 값을 옮기고, 키보드가 닿지 않게 한다.
 * 카드 높이 제한(사용자가 줄인 높이 · 최대 높이)은 풀어 표 · 본문 전체가 한 번에 보이게 한다(창이 스크롤한다).
 * 마우스는 닿게 둔다(행 강조 · 가로 스크롤). 눌러도 아무 일이 없게 막는 것은 창(CardLens)이 한다.
 *
 * @param src 캔버스 위 원래 카드(.vue-flow__node)
 * @param copy src.cloneNode(true)
 */
export function lensStrip(src: Element, copy: HTMLElement): void {
  // 글을 쓰는 중인 값은 DOM 속성에 없으므로 순서대로 옮긴다(손잡이를 빼기 전에 짝을 맞춘다)
  const from = src.querySelectorAll<HTMLTextAreaElement | HTMLInputElement>("textarea, input");
  const to = copy.querySelectorAll<HTMLTextAreaElement | HTMLInputElement>("textarea, input");
  to.forEach((el, i) => {
    const v = from[i]?.value ?? "";
    if (el instanceof HTMLTextAreaElement) el.textContent = v; else el.setAttribute("value", v);
  });
  copy.querySelectorAll(DROP).forEach((el) => el.remove());
  copy.removeAttribute("style");
  // 캔버스 카드를 찾는 표시(data-id)를 지운다. 남기면 원래 카드가 지워진 뒤 창 안의 복제본이 그 카드로 잡힌다(#812 리뷰)
  copy.removeAttribute("data-id");
  copy.classList.remove(...STATE);
  copy.classList.add("lens-node");
  // id가 겹치면 label · aria 참조가 엉킨다. SVG 안 id는 그 안에서 서로 참조하므로 둔다
  for (const el of [copy, ...copy.querySelectorAll<HTMLElement>("[id]")]) if (!(el instanceof SVGElement)) el.removeAttribute("id");
  for (const card of copy.querySelectorAll<HTMLElement>(".card")) { card.style.height = ""; card.style.maxHeight = ""; card.style.removeProperty("--card-max-h"); }
  copy.removeAttribute("tabindex");
  copy.removeAttribute("role");
  copy.removeAttribute("aria-label");
  for (const el of copy.querySelectorAll<HTMLElement>("a, button, input, textarea, select, [tabindex]")) el.tabIndex = -1;
}

/** 창 폭 범위: 좁은 카드도 이만큼은 넓게, 넓은 카드도 캔버스 절반 · 이 폭을 넘지 않게 */
export const LENS_MIN_W = 360;
export const LENS_MAX_W = 640;
/** 기본으로 키워 보이는 배율(창 폭이 남으면) */
export const LENS_GOAL_ZOOM = 1.3;

/**
 * 창 폭: 카드를 1.3배로 비출 만큼. 넓은 카드는 캔버스 절반(최대 640)까지 넓혀 덜 줄어들게 한다.
 *
 * @param cardW 카드 본래 폭(px)
 * @param canvasW 캔버스 영역 폭(px)
 * @param chrome 창 안쪽 여백 · 테두리 합(px)
 */
export function lensWidth(cardW: number, canvasW: number, chrome: number): number {
  const max = Math.max(LENS_MIN_W, Math.min(LENS_MAX_W, canvasW * 0.5));
  if (!(cardW > 0)) return LENS_MIN_W;
  return Math.round(Math.min(max, Math.max(LENS_MIN_W, cardW * LENS_GOAL_ZOOM + chrome)));
}

/** 캔버스 위 원래 카드만 고르는 선택자(창 안 복제본은 노드 목록 밖이라 걸리지 않는다) */
export const lensNodeSelector = (id: string) => `.vue-flow__nodes > .vue-flow__node[data-id="${CSS.escape(id)}"]`;

/** 끌어 옮긴 창을 아래쪽에 두어도 남기는 높이. 이보다 긴 창은 줄어들어 안에서 스크롤한다 */
export const LENS_KEEP_H = 240;

/**
 * 끌어 옮긴 돋보기 창의 자리(#866). 창이 캔버스 밖으로 잘리지 않게 안으로 맞추고, 아래에 남은 만큼을 최대 높이로 준다.
 * 긴 창도 아래로 내릴 수 있게 세로는 창 전체가 아니라 LENS_KEEP_H만큼만 남긴다.
 *
 * @param want 창 왼쪽 위로 바라는 자리(캔버스 영역 기준 px)
 * @param lens 창 폭과, 줄이지 않았을 때의 높이
 * @param area 캔버스 영역 크기
 * @param gap 가장자리 여백
 */
export function lensFree(want: { x: number; y: number }, lens: { w: number; h: number }, area: { w: number; h: number }, gap: number): { x: number; y: number; max: number } {
  const clamp = (v: number, hi: number) => Math.round(Math.max(gap, Math.min(v, hi)));
  const x = clamp(want.x, area.w - lens.w - gap), y = clamp(want.y, area.h - Math.min(lens.h, LENS_KEEP_H) - gap);
  return { x, y, max: Math.max(0, Math.floor(area.h - y - gap)) };
}

export interface LensBox { left: number; top: number; right: number; bottom: number }

const overlap = (a: LensBox, b: LensBox) =>
  Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left)) * Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));

/**
 * 돋보기 창을 둘 쪽. 기본은 왼쪽 아래이고, 비추는 카드를 가리면 오른쪽으로 옮긴다(양쪽 다 가리면 덜 가리는 쪽).
 * 지금 쪽이 가리지 않으면 그대로 둔다(카드를 조금 옮길 때마다 창이 오가지 않게).
 *
 * @param now 지금 쪽
 * @param boxes 쪽마다 창이 차지할 화면 영역
 * @param card 비추는 카드의 화면 영역(없으면 지금 쪽)
 */
export function lensSide(now: "left" | "right", boxes: Record<"left" | "right", LensBox>, card: LensBox | null): "left" | "right" {
  if (!card) return now;
  const here = overlap(boxes[now], card);
  if (!here) return now;
  const other = now === "left" ? "right" : "left";
  return overlap(boxes[other], card) < here ? other : now;
}
