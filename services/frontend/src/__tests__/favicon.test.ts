// 정적 파비콘(#365). 테스트 환경에 DOM이 없어 document만 필요한 만큼 가짜로 둔다.
import { afterEach, beforeEach, expect, it, vi } from "vitest";

type Link = { id: string; rel: string; type: string; href: string };

let links: Link[];

beforeEach(() => {
  vi.useFakeTimers();
  vi.resetModules();
  links = [];
  vi.stubGlobal("document", {
    getElementById: (id: string) => links.find((l) => l.id === id) ?? null,
    createElement: () => ({ id: "", rel: "", type: "", href: "" }),
    head: { appendChild: (l: Link) => { links.push(l); } },
  });
});
afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers(); });

it("아이콘 링크 하나를 스텔라 첫 그림으로 걸고 시간이 지나도 바뀌지 않는다", async () => {
  (await import("../favicon")).setFavicon();

  expect(links).toHaveLength(1);
  expect(links[0]).toMatchObject({ id: "app-favicon", rel: "icon", type: "image/png" });
  expect(links[0]!.href).toMatch(/stella-00/);
  const href = links[0]!.href;
  vi.advanceTimersByTime(5000);
  expect(links[0]!.href).toBe(href);
  expect(vi.getTimerCount()).toBe(0);
});

it("여러 번 불러도 링크는 하나다", async () => {
  const { setFavicon } = await import("../favicon");
  setFavicon();
  setFavicon();

  expect(links).toHaveLength(1);
});
