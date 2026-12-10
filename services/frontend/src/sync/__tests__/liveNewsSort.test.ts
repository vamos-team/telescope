// 뉴스 실시간 검색 정렬(#734): sort를 URL에 붙여 보낸다. 기본(date)은 서버 기본과 같아 보내지 않는다.
import { afterEach, expect, it, vi } from "vitest";
import { searchLiveNews } from "../http";

vi.mock("../config", () => ({ SYNC_MODE: "server", ANALYSIS_SYNC_MODE: "local", FILING_SYNC_MODE: "local", API_BASE: "", accessToken: () => "t", setAccessToken: vi.fn() }));

const ok = () => Response.json({ data: { items: [] } }, { status: 200 });
afterEach(() => vi.unstubAllGlobals());

it("관련도순은 sort=sim을 붙이고, 최신순(기본)은 sort를 붙이지 않는다", async () => {
  const fetch = vi.fn(async () => ok());
  vi.stubGlobal("fetch", fetch);

  await searchLiveNews("KT", "유심 해킹", "sim");
  await searchLiveNews("KT", "요금 인하", "date");
  await searchLiveNews("KT", "요금 인하");  // 생략하면 최신순

  const urls = fetch.mock.calls.map(([url]) => String(url));
  expect(urls[0]).toContain("sort=sim");
  expect(urls[1]).not.toContain("sort=");
  expect(urls[2]).not.toContain("sort=");
});
