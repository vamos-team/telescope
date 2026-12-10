import { afterEach, expect, it, vi } from "vitest";
import { SyncError } from "../sync/outbox";

// #694 뉴스 실시간 검색 · 기사 고르기: 서버 모드는 GET /news/live · POST /news/live/pins(backend api-spec 7.3), 그 밖은 로컬 목업
const mode = vi.hoisted(() => ({ filing: "server" }));
vi.mock("../sync/config", async (orig) => Object.defineProperty({ ...(await orig<object>()), API_BASE: "", accessToken: () => "test-token" },
  "FILING_SYNC_MODE", { get: () => mode.filing, enumerable: true }));

const item = { title: "KT, 5G <b>요금</b>제 개편", originallink: "https://www.etnews.com/1", link: "https://n.news.naver.com/1", description: "…", pubDate: "Tue, 09 Dec 2026 09:12:00 +0900", extra: { keep: true } };
const card = { id: "news:2226f8ed482eee86", kind: "news", company: "KT", title: "KT, 5G 요금제 개편", publisher: "전자신문",
  date: "2026-12-09", publishedAt: "2026-12-09T09:12:00+09:00", summary: "요약", url: "https://www.etnews.com/1", item };

afterEach(() => { vi.unstubAllGlobals(); mode.filing = "server"; });

it("서버 모드: 실시간 검색은 company · q(앞뒤 공백 뺌)로 부르고 서버가 정한 company와 items를 돌려준다", async () => {
  const fetch = vi.fn(async (_u: string, _i?: RequestInit) => Response.json({ data: { company: "LGU+", items: [card] }, error: null }));
  vi.stubGlobal("fetch", fetch);
  const { api } = await import("../api");
  const r = await api.liveNews("  요금 인하 ", "date", "LGU+");
  const url = new URL(fetch.mock.calls[0][0], "http://x");
  expect(url.pathname).toBe("/api/v1/news/live");
  expect(url.searchParams.get("company")).toBe("LGU+");
  expect(url.searchParams.get("q")).toBe("요금 인하");
  expect(r).toEqual({ company: "LGU+", items: [card] });
});

it("서버 모드: 고르기는 카드의 item을 고치지 않고 회사 · 검색어와 함께 보낸다", async () => {
  const fetch = vi.fn(async (_u: string, _i?: RequestInit) =>
    Response.json({ data: { articleId: card.id, note: "고른 기사는 다음 데이터 적재 뒤 …" }, error: null }, { status: 202 }));
  vi.stubGlobal("fetch", fetch);
  const { api } = await import("../api");
  const r = await api.pinNews("KT", "요금 인하", card.item);
  expect(fetch.mock.calls[0][0]).toBe("/api/v1/news/live/pins");
  expect(fetch.mock.calls[0][1]?.method).toBe("POST");
  expect(JSON.parse(String(fetch.mock.calls[0][1]?.body))).toEqual({ company: "KT", query: "요금 인하", item });
  expect(r.articleId).toBe(card.id);
});

it("오류 문구: C001은 서버 문구 그대로, D003 · D002 · 그 밖은 화면 문구", async () => {
  const { liveNewsError } = await import("../api");
  expect(liveNewsError(new SyncError(400, "C001", null, "검색어는 1~100자로 입력해 주세요."))).toBe("검색어는 1~100자로 입력해 주세요.");
  expect(liveNewsError(new SyncError(429, "D003", null, "x"))).toMatch(/잦습니다.*잠시 후/);
  expect(liveNewsError(new SyncError(503, "D002", null, "네이버 뉴스 검색에 실패했습니다."))).toMatch(/지금 쓸 수 없습니다/);
  expect(liveNewsError(new SyncError(0, null, null, "TypeError"))).toBe("뉴스 실시간 검색에 실패했습니다.");
});

it("서버 오류는 SyncError(code)로 올라온다", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => Response.json({ data: null, error: { code: "D003", message: "요청이 너무 잦습니다." } }, { status: 429 })));
  const { api } = await import("../api");
  await expect(api.liveNews("요금", "date", "KT")).rejects.toMatchObject({ status: 429, code: "D003" });
});

it("로컬 모드: 서버를 부르지 않고 예시 기사 두 건, 고르기는 같은 주소면 같은 articleId(= 카드 id)", async () => {
  mode.filing = "local";
  const fetch = vi.fn();
  vi.stubGlobal("fetch", fetch);
  const { api } = await import("../api");
  const { company, items: xs } = await api.liveNews("인터넷", "date", "SKB");
  expect(company).toBe("SKB");
  expect(xs).toHaveLength(2);
  expect(xs[0]).toMatchObject({ kind: "news", company: "SKB" });
  expect(xs[0].id).toMatch(/^news:[0-9a-f]{16}$/);
  expect(new Set(xs.map((x) => x.id)).size).toBe(2);
  const a = await api.pinNews("SKB", "인터넷", xs[0].item);
  const b = await api.pinNews("SKB", "인터넷", xs[0].item);
  expect(a.articleId).toBe(xs[0].id);
  expect(b.articleId).toBe(a.articleId);
  await expect(api.liveNews("  ", "date", "SKB")).rejects.toMatchObject({ code: "C001" });
  await expect(api.liveNews("가".repeat(101), "date", "SKB")).rejects.toMatchObject({ code: "C001" });
  await expect(api.pinNews("SKB", "", {})).rejects.toMatchObject({ code: "C001" });
  expect(fetch).not.toHaveBeenCalled();
});

it("화면 상태: 새 검색은 지난 고르기 안내를 지우고, 회사는 직접 고르기 전까지 캔버스 회사를 따른다", async () => {
  mode.filing = "local";
  vi.stubGlobal("fetch", vi.fn());
  const { nextTick, ref } = await import("vue");
  const { useNewsLive } = await import("../components/useNewsLive");
  const cos = ref(["SK브로드밴드"]);
  const s = useNewsLive(() => cos.value);
  expect(s.company.value).toBe("SKB");
  cos.value = ["KT"]; await nextTick();
  expect(s.company.value).toBe("KT");
  s.q.value = "요금"; await s.search();
  await s.pin(s.shown.value!.items[0]);
  expect(s.note.value).not.toBe("");
  expect(s.picked.value.has(s.shown.value!.items[0].id)).toBe(true);
  s.q.value = "5G"; await s.search();
  expect(s.note.value).toBe("");
  s.choose("LGU+");
  cos.value = ["SKT"]; await nextTick();
  expect(s.company.value).toBe("LGU+");
});
