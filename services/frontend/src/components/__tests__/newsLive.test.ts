// 뉴스 실시간 검색 정렬(#734, useNewsLive). 로컬 목업: 관련도순(sim)은 과거 발행일, 최신순(date)은 오늘.
import { expect, it, vi } from "vitest";
import { api } from "../../api";
import { useNewsLive } from "../useNewsLive";

const flush = () => new Promise((r) => setTimeout(r));
const today = new Date().toISOString().slice(0, 10);

it("정렬 기본은 최신순이고 결과에 정렬을 기록한다", async () => {
  const nl = useNewsLive(() => ["SKT"]);
  nl.q.value = "요금 인하";
  await nl.search();
  expect(nl.sort.value).toBe("date");
  expect(nl.shown.value?.sort).toBe("date");
  expect(nl.shown.value?.items.every((x) => x.date === today)).toBe(true);
});

it("관련도순으로 바꾸면 같은 회사·검색어로 다시 검색하고 과거 발행일을 받는다", async () => {
  const nl = useNewsLive(() => ["SKT"]);
  nl.q.value = "유심 해킹";
  await nl.search();

  nl.chooseSort("sim");
  await flush();
  expect(nl.sort.value).toBe("sim");
  expect(nl.shown.value?.sort).toBe("sim");
  expect(nl.shown.value?.q).toBe("유심 해킹");
  expect(nl.shown.value?.items.some((x) => x.date < "2026-01-01")).toBe(true);
});

it("보이는 결과가 없으면 정렬만 바꾸고 검색하지 않는다", () => {
  const nl = useNewsLive(() => ["SKT"]);
  nl.chooseSort("sim");
  expect(nl.sort.value).toBe("sim");
  expect(nl.shown.value).toBeNull();
});

it("같은 정렬을 다시 고르면 아무 일도 하지 않는다", async () => {
  const nl = useNewsLive(() => ["SKT"]);
  nl.q.value = "요금";
  await nl.search();
  const shown = nl.shown.value;
  nl.chooseSort("date");
  await flush();
  expect(nl.shown.value).toBe(shown);  // 다시 검색하지 않아 같은 객체
});

// 판 0건 → 자동 실시간(#734 B안). 로컬 목업은 서버처럼 검색어에 회사 이름이 있으면 그 회사로 정하고, 없으면 company null
it("자동 검색은 회사 없이 관련도순으로 그 검색어를 부르고, 서버가 정한 회사를 기록한다", async () => {
  const nl = useNewsLive(() => ["SKT"]);
  await nl.autoSearch("KT 유심 해킹");
  expect(nl.sort.value).toBe("sim");
  expect(nl.shown.value?.q).toBe("KT 유심 해킹");
  expect(nl.shown.value?.sort).toBe("sim");
  expect(nl.shown.value?.asked).toBeUndefined();  // 캔버스 회사(SKT)를 보내지 않음
  expect(nl.shown.value?.company).toBe("KT");
  expect(nl.shown.value?.items.length).toBeGreaterThan(0);
});

it("검색어에서 회사를 못 찾으면 company null과 빈 목록", async () => {
  const nl = useNewsLive(() => ["SKT"]);
  await nl.autoSearch("유심 해킹");
  expect(nl.shown.value?.company).toBeNull();
  expect(nl.shown.value?.items).toEqual([]);
});

it("자동 검색은 같은 검색어를 다시 부르지 않고, 빈 검색어는 무시한다", async () => {
  const nl = useNewsLive(() => ["SKT"]);
  await nl.autoSearch("요금 인하");
  const shown = nl.shown.value;
  await nl.autoSearch("요금 인하");  // 같은 검색어
  expect(nl.shown.value).toBe(shown);  // 다시 부르지 않음
  await nl.autoSearch(undefined);
  await nl.autoSearch("   ");
  expect(nl.shown.value).toBe(shown);  // 빈 검색어도 무시
});

it("자동 검색 뒤 정렬을 바꾸면 회사 없이 같은 검색어로 다시 찾는다", async () => {
  const nl = useNewsLive(() => ["SKT"]);
  await nl.autoSearch("KT 유심 해킹");
  nl.chooseSort("date");
  await flush();
  expect(nl.sort.value).toBe("date");
  expect(nl.shown.value?.q).toBe("KT 유심 해킹");
  expect(nl.shown.value?.sort).toBe("date");
  expect(nl.shown.value?.asked).toBeUndefined();
  expect(nl.shown.value?.company).toBe("KT");
});

it("수동 검색은 고른 회사를 보내고 고르기도 그 회사로 보낸다", async () => {
  const nl = useNewsLive(() => ["SKT"]);
  nl.choose("LGU+");
  nl.q.value = "요금 인하";
  await nl.search();
  expect(nl.shown.value?.asked).toBe("LGU+");
  expect(nl.shown.value?.company).toBe("LGU+");
  await nl.pin(nl.shown.value!.items[0]);
  expect(nl.picked.value.size).toBe(1);
});

it("카드 누르기로 고르므로 이미 고른 기사를 다시 눌러도 다시 보내지 않는다", async () => {
  const spy = vi.spyOn(api, "pinNews");
  const nl = useNewsLive(() => ["SKT"]);
  nl.q.value = "요금";
  await nl.search();
  const x = nl.shown.value!.items[0];
  await nl.pin(x);
  await nl.pin(x);
  expect(spy).toHaveBeenCalledTimes(1);
  expect(nl.picked.value.has(x.id)).toBe(true);
  spy.mockRestore();
});

it("한 기사를 고르는 중에 다른 기사를 골라도 빠지지 않고 둘 다 보낸다(#823 리뷰)", async () => {
  const nl = useNewsLive(() => ["SKT"]);
  nl.q.value = "요금";
  await nl.search();
  const [a, b] = nl.shown.value!.items;
  let release!: () => void;
  const gate = new Promise<void>((r) => { release = r; });
  const real = api.pinNews;
  const spy = vi.spyOn(api, "pinNews").mockImplementation(async (...args) => { await gate; return real(...args); });
  const pa = nl.pin(a);             // A는 응답을 기다리는 중
  expect(nl.pinning.value.has(a.id)).toBe(true);
  const pb = nl.pin(b);             // 그 사이 B(끌어 놓기 등)
  expect(nl.pinning.value.has(b.id)).toBe(true);
  void nl.pin(a);                   // 고르는 중인 같은 기사는 다시 보내지 않음
  release();
  await Promise.all([pa, pb]);
  expect(spy).toHaveBeenCalledTimes(2);
  expect(nl.picked.value.has(a.id) && nl.picked.value.has(b.id)).toBe(true);
  expect(nl.pinning.value.size).toBe(0);
  spy.mockRestore();
});

// 썸네일(#822): 목록을 먼저 보인 뒤 기사 주소로 따로 받아 채운다(로컬 목업: 첫 기사만 그림, 나머지 null)
it("검색 결과가 뜨면 썸네일을 한 번 받아 주소별로 채운다", async () => {
  const spy = vi.spyOn(api, "liveThumbs");
  const nl = useNewsLive(() => ["SKT"]);
  nl.q.value = "요금";
  await nl.search();
  await flush();
  const [a, b] = nl.shown.value!.items;
  expect(spy).toHaveBeenCalledTimes(1);
  expect(spy.mock.calls[0][0]).toEqual([a.url, b.url]);
  expect(nl.thumbs.value[a.url]).toMatch(/^data:image\/svg/);
  expect(nl.thumbs.value[b.url]).toBeNull();
  spy.mockRestore();
});

it("새 결과가 뜨면 늦게 온 이전 검색의 썸네일은 버린다", async () => {
  let release!: () => void;
  const gate = new Promise<void>((r) => { release = r; });
  const spy = vi.spyOn(api, "liveThumbs").mockImplementationOnce(async (urls) => { await gate; return Object.fromEntries(urls.map((u) => [u, "https://img.example/old.jpg"])); });
  const nl = useNewsLive(() => ["SKT"]);
  nl.q.value = "요금";
  await nl.search();                     // 첫 검색: 썸네일 응답이 늦음
  nl.chooseSort("sim");                  // 새 결과(관련도순)
  await flush(); await flush();
  release(); await flush();
  expect(Object.values(nl.thumbs.value)).not.toContain("https://img.example/old.jpg");
  expect(nl.shown.value?.sort).toBe("sim");
  expect(spy).toHaveBeenCalledTimes(2);
  spy.mockRestore();
});

it("썸네일 받기에 실패하면 목록은 그대로, 썸네일은 비운 채(언론사 첫 글자)", async () => {
  const spy = vi.spyOn(api, "liveThumbs").mockRejectedValueOnce(new Error("429"));
  const nl = useNewsLive(() => ["SKT"]);
  nl.q.value = "요금";
  await nl.search();
  await flush();
  expect(nl.shown.value?.items.length).toBe(2);
  expect(nl.thumbs.value).toEqual({});
  expect(nl.err.value).toBe("");
  spy.mockRestore();
});

it("회사를 못 찾아 결과가 없으면 썸네일을 부르지 않는다", async () => {
  const spy = vi.spyOn(api, "liveThumbs");
  const nl = useNewsLive(() => ["SKT"]);
  await nl.autoSearch("위성 6G 시범망");
  await flush();
  expect(spy).not.toHaveBeenCalled();
  spy.mockRestore();
});
