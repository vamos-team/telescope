// 도장 그림(#245): 캐릭터 6 × 종류 10 = 60장. 크기별로 네 벌(src/assets/stamps/<96|160|256>/<캐릭터>_<종류>.png와 512/….webp, 캐릭터 색 · 원 안쪽 흰색).
// 512는 크게 키운 도장(#888) · 확대 · 레티나용이고, 용량이 커서 webp로 둔다.
// 한 장을 크게 줄여 보이면(1배율 화면에서 256 → 70px 등) 브라우저가 선을 거칠게 줄이므로, srcset으로 보이는 크기 × 화면 배율에
// 가까운 그림을 고르게 한다. 주소만 미리 모으고, 그림은 화면에 보이는 것만 브라우저가 읽는다.
import { STAMP_SIZE, type StampKind } from "../stores/stamps";

const FILES = import.meta.glob<string>("../assets/stamps/*/*.{png,webp}", { eager: true, import: "default" });
const WIDTHS = [96, 160, 256, 512] as const;

/** 모서리 버튼(지우기 · 크기 조절) 배율 상한. 줄인 화면에서 원래 크기를 지키되, 기본 크기 도장 지름의 절반을 넘어 끌 자리를 가리지 않게 한다(#884) */
const BTN_SCALE_MAX = 1.5;

/** 확대 비율과 도장 크기에 맞춘 모서리 버튼 배율(캔버스 좌표 기준). 작은 도장에서는 버튼도 같은 비율로 작아진다(#888) */
export const stampBtnScale = (zoom: number, size = STAMP_SIZE) => Math.min(1 / zoom, (BTN_SCALE_MAX * size) / STAMP_SIZE);

const file = (w: number, character: string, kind: StampKind) => FILES[`../assets/stamps/${w}/${character}_${kind}.${w === 512 ? "webp" : "png"}`] ?? "";

/** 캐릭터 · 종류의 도장 그림 주소(`srcset`을 못 쓸 때의 기본 그림). 없으면 "" */
export function stampSrc(character: string, kind: StampKind): string {
  return file(256, character, kind);
}

/** 같은 도장의 크기별 그림(`srcset`, 폭 기준). `sizes`에 화면에 보이는 크기를 함께 주면 화면 배율까지 따져 고른다 */
export function stampSrcset(character: string, kind: StampKind): string {
  return WIDTHS.map((w) => `${file(w, character, kind)} ${w}w`).join(", ");
}
