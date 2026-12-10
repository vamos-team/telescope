// 뉴스 실시간 검색(#734): sort를 URL에 붙여 보낸다. 기본(date)은 서버 기본과 같아 보내지 않는다.
// company는 선택(B안): 자동 호출은 빼고 보내고, 응답 최상위 company(서버가 정한 회사, 없으면 null)를 돌려준다.
import { afterEach, expect, it, vi } from "vitest";
import { fetchLiveThumbnails, searchLiveNews } from "../http";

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

it("썸네일은 POST /news/live/thumbnails { urls }(최대 50개)로 받아 주소별 imageUrl로 돌려준다(#821 · #822)", async () => {
  const fetch = vi.fn(async (_u: string, _i?: RequestInit) => Response.json({ data: { items: [
    { url: "https://a.example/1", imageUrl: "https://img.example/1.jpg" }, { url: "https://a.example/2", imageUrl: null }] } }, { status: 200 }));
  vi.stubGlobal("fetch", fetch);
  const urls = Array.from({ length: 60 }, (_, i) => `https://a.example/${i + 1}`);
  const got = await fetchLiveThumbnails(urls);
  const [url, init] = fetch.mock.calls[0];
  expect(new URL(String(url), "http://x").pathname).toBe("/api/v1/news/live/thumbnails");
  expect(init?.method).toBe("POST");
  expect(JSON.parse(String(init?.body)).urls).toHaveLength(50);
  expect(got).toEqual({ "https://a.example/1": "https://img.example/1.jpg", "https://a.example/2": null });
});
