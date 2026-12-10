// 도장 그림(#245): 캐릭터 6 × 종류 10 = 60장(src/assets/stamps/<캐릭터>_<종류>.png, 256px · 캐릭터 색 · 원 안쪽 흰색).
// 주소만 미리 모으고, 그림은 화면에 보이는 것만 브라우저가 읽는다.
import type { StampKind } from "../stores/stamps";

const FILES = import.meta.glob<string>("../assets/stamps/*.png", { eager: true, import: "default" });

/** 캔버스에 찍히는 도장 크기(캔버스 좌표 px). 확대 2배 · 레티나에서도 그림(256px)이 흐려지지 않는 크기 */
export const STAMP_SIZE = 72;
/** 많이 줄인 화면에서도 도장이 이 크기(화면 px) 아래로 작아지지 않는다. 캐릭터 · 글자를 알아볼 수 있는 크기 */
export const STAMP_MIN_SCREEN = 56;

/** 캐릭터 · 종류의 도장 그림 주소. 없으면 "" */
export function stampSrc(character: string, kind: StampKind): string {
  return FILES[`../assets/stamps/${character}_${kind}.png`] ?? "";
}
