// 뉴스 실시간 검색(#734): sort를 URL에 붙여 보낸다. 기본(date)은 서버 기본과 같아 보내지 않는다.
// company는 선택(B안): 자동 호출은 빼고 보내고, 응답 최상위 company(서버가 정한 회사, 없으면 null)를 돌려준다.
import { afterEach, expect, it, vi } from "vitest";
import { searchLiveNews } from "../http";

vi.mock("../config", () => ({ SYNC_MODE: "server", ANALYSIS_SYNC_MODE: "local", FILING_SYNC_MODE: "local", API_BASE: "", accessToken: () => "t", setAccessToken: vi.fn() }));

const ok = () => Response.json({ data: { items: [] } }, { status: 200 });
afterEach(() => vi.unstubAllGlobals());

it("관련도순은 sort=sim을 붙이고, 최신순(기본)은 sort를 붙이지 않는다", async () => {
  const fetch = vi.fn(async () => ok());
  vi.stubGlobal("fetch", fetch);

  await searchLiveNews("유심 해킹", "sim", "KT");
  await searchLiveNews("요금 인하", "date", "KT");
  await searchLiveNews("요금 인하");  // 생략하면 최신순

  const urls = fetch.mock.calls.map(([url]) => String(url));
  expect(urls[0]).toContain("sort=sim");
  expect(urls[1]).not.toContain("sort=");
  expect(urls[2]).not.toContain("sort=");
});

it("회사를 주면 company를 붙이고, 빼면 붙이지 않는다", async () => {
  const fetch = vi.fn(async () => ok());
  vi.stubGlobal("fetch", fetch);

  await searchLiveNews("KT 유심 해킹", "sim");
  await searchLiveNews("유심 해킹", "sim", "KT");

  const urls = fetch.mock.calls.map(([url]) => new URL(String(url), "http://x"));
  expect(urls[0].searchParams.has("company")).toBe(false);
  expect(urls[0].searchParams.get("q")).toBe("KT 유심 해킹");
  expect(urls[1].searchParams.get("company")).toBe("KT");
});

it("응답 최상위 company를 돌려주고, 없으면 null", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => Response.json({ data: { company: "KT", items: [] } }, { status: 200 })));
  expect(await searchLiveNews("KT 유심 해킹", "sim")).toEqual({ company: "KT", items: [] });

  vi.stubGlobal("fetch", vi.fn(async () => Response.json({ data: { company: null, items: [] } }, { status: 200 })));
  expect(await searchLiveNews("유심 해킹", "sim")).toEqual({ company: null, items: [] });

  vi.stubGlobal("fetch", vi.fn(async () => ok()));  // company 필드가 없는 예전 응답
  expect((await searchLiveNews("요금", "date", "SKT")).company).toBeNull();
});
