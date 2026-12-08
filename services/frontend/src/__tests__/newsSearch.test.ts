import { afterEach, expect, it, vi } from "vitest";

// #612 뉴스 조회: 서버 모드는 GET /documents?kind=news, 로컬 모드는 news.json 예시. 응답은 api-spec 3.9 Doc 모양(목)
const mode = vi.hoisted(() => ({ filing: "server" }));
vi.mock("../sync/config", async (orig) => Object.defineProperty({ ...(await orig<object>()), API_BASE: "", accessToken: () => "test-token" },
  "FILING_SYNC_MODE", { get: () => mode.filing, enumerable: true }));

const article = (id: string, company: string, date: string) => ({
  doc: { id: `news:${id}`, kind: "news", company, title: `${company} 기사 ${id}`, publisher: "연합뉴스", date,
    summary: null, figures: [], url: `https://news.example/${id}`, tags: [], uploaded: false, img: `https://img.example/${id}.jpg` },
  why: `회사 ${company}`,
});
const data = (value: unknown) => Response.json({ data: value });

afterEach(() => { vi.unstubAllGlobals(); mode.filing = "server"; });

it("서버 모드: 통합 검색 뉴스는 kind=news&q=로 부르고 Doc 모양으로 맞춘다", async () => {
  const noImg = article("b0b0b0b0b0b0b0b0", "SKT", "2026-03-10");
  noImg.doc.img = null as unknown as string;  // 썸네일 없는 기사는 img가 null(#611)
  const fetch = vi.fn(async (_url: string) => data([article("2226f8ed482eee86", "SKT", "2026-03-11"), noImg]));
  vi.stubGlobal("fetch", fetch);
  const { api } = await import("../api");
  const xs = await api.searchDocs("SKT 해킹", ["news"]);
  const url = new URL(fetch.mock.calls[0][0], "http://x");
  expect(url.pathname).toBe("/api/v1/documents");
  expect(url.searchParams.get("kind")).toBe("news");
  expect(url.searchParams.get("q")).toBe("SKT 해킹");
  expect(xs[0].doc).toMatchObject({ id: "news:2226f8ed482eee86", kind: "news", summary: "", img: "https://img.example/2226f8ed482eee86.jpg" });
  expect(xs[1].doc.img).toBeUndefined();
});

it("서버 모드: 둘러보기 뉴스는 회사마다 불러 같은 기사를 한 번만, 최신순으로", async () => {
  const fetch = vi.fn(async (u: string) => {
    const co = new URL(u, "http://x").searchParams.get("company");
    return data(co === "SKT"
      ? [article("a", "SKT", "2026-03-01"), article("c", "SKT", "2026-03-10")]
      : [article("c", "KT", "2026-03-10"), article("b", "KT", "2026-03-05")]);
  });
  vi.stubGlobal("fetch", fetch);
  const { api } = await import("../api");
  const xs = await api.newsByCompany(["SKT", "KT"]);
  expect(fetch).toHaveBeenCalledTimes(2);
  expect(xs.docs.map((d) => d.id)).toEqual(["news:c", "news:b", "news:a"]);
  expect(xs.docs[0].company).toBe("SKT");  // 두 회사에 걸린 기사는 처음 검색한 회사의 것을 남긴다
  expect(xs.capped).toBe(false);
});

it("서버 모드: 어느 회사든 50건이 차면 capped로 알린다", async () => {
  const full = Array.from({ length: 50 }, (_, i) => article(`k${i}`, "KT", "2026-03-01"));
  vi.stubGlobal("fetch", vi.fn(async (u: string) => data(new URL(u, "http://x").searchParams.get("company") === "KT" ? full : [])));
  const { api } = await import("../api");
  expect((await api.newsByCompany(["SKT", "KT"])).capped).toBe(true);
});

it("로컬 모드: 서버를 부르지 않고 news.json 예시를 쓴다", async () => {
  mode.filing = "local";
  const fetch = vi.fn();
  vi.stubGlobal("fetch", fetch);
  const { api } = await import("../api");
  const xs = await api.searchDocs("", ["news"]);
  expect(fetch).not.toHaveBeenCalled();
  expect(xs.length).toBeGreaterThan(0);
  expect(xs.every((x) => x.doc.kind === "news" && x.doc.id.startsWith("news-"))).toBe(true);
});
