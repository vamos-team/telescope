// 도장 그림(#245): 캐릭터 6 × 종류 10 = 60장. 크기별로 세 벌(src/assets/stamps/<96|160|256>/<캐릭터>_<종류>.png, 캐릭터 색 · 원 안쪽 흰색).
// 한 장을 크게 줄여 보이면(1배율 화면에서 256 → 70px 등) 브라우저가 선을 거칠게 줄이므로, srcset으로 보이는 크기 × 화면 배율에
// 가까운 그림을 고르게 한다. 주소만 미리 모으고, 그림은 화면에 보이는 것만 브라우저가 읽는다.
import type { StampKind } from "../stores/stamps";

const FILES = import.meta.glob<string>("../assets/stamps/*/*.png", { eager: true, import: "default" });
const WIDTHS = [96, 160, 256] as const;

/** 캔버스에 찍히는 도장 크기(캔버스 좌표 px) */
export const STAMP_SIZE = 72;
/** 많이 줄인 화면에서도 도장이 이 크기(화면 px) 아래로 작아지지 않는다. 캐릭터 · 글자를 알아볼 수 있는 크기 */
export const STAMP_MIN_SCREEN = 56;

const file = (w: number, character: string, kind: StampKind) => FILES[`../assets/stamps/${w}/${character}_${kind}.png`] ?? "";

/** 캐릭터 · 종류의 도장 그림 주소(가장 큰 그림). 없으면 "" */
export function stampSrc(character: string, kind: StampKind): string {
  return file(256, character, kind);
}

/** 같은 도장의 크기별 그림(`srcset`, 폭 기준). `sizes`에 화면에 보이는 크기를 함께 주면 화면 배율까지 따져 고른다 */
export function stampSrcset(character: string, kind: StampKind): string {
  return WIDTHS.map((w) => `${file(w, character, kind)} ${w}w`).join(", ");
}
