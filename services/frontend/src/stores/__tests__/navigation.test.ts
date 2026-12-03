// 주소 이동(#360): 서버 캔버스 ID 범위, 저장 중 다른 이동이 앞선 goHome을 무효로 하는지
import { beforeEach, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";

vi.mock("../../sync/config", async (orig) => ({ ...(await orig<typeof import("../../sync/config")>()), SYNC_MODE: "server" }));
import { useCanvas } from "../canvas";

beforeEach(() => setActivePinia(createPinia()));

it("서버 캔버스 ID는 양의 Long 범위만 연다", () => {
  const cv = useCanvas();
  for (const id of ["1", "13", "9223372036854775807", "999999999999999999"]) expect(cv.canOpen(id)).toBe(true);
  for (const id of ["0", "013", "-1", "abc", "9223372036854775808", "10000000000000000000"]) expect(cv.canOpen(id)).toBe(false);
});

it("저장을 기다리는 goHome은 그 사이 같은 캔버스로 돌아오면 화면을 닫지 않는다", async () => {
  const cv = useCanvas();
  cv.canvasId = "13";
  let release!: () => void;
  vi.spyOn(cv, "flush").mockImplementationOnce(() => new Promise((r) => { release = () => r(true); }));
  const home = cv.goHome();       // 뒤로가기: 저장 대기
  await cv.open("13");            // 앞으로가기: 이미 열린 캔버스라 바로 끝남
  release(); await home;
  expect(cv.canvasId).toBe("13");
});
