// 뉴스 실시간 검색 정렬(#734, useNewsLive). 로컬 목업: 관련도순(sim)은 과거 발행일, 최신순(date)은 오늘.
import { expect, it } from "vitest";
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

// 판 0건 → 자동 실시간(#734)
it("자동 검색은 관련도순으로 그 검색어를 불러온다", async () => {
  const nl = useNewsLive(() => ["SKT"]);
  await nl.autoSearch("유심 해킹");
  expect(nl.sort.value).toBe("sim");
  expect(nl.shown.value?.q).toBe("유심 해킹");
  expect(nl.shown.value?.sort).toBe("sim");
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

it("자동 검색 뒤 사용자가 최신순으로 바꾸면 같은 검색어로 다시 검색한다", async () => {
  const nl = useNewsLive(() => ["SKT"]);
  await nl.autoSearch("유심 해킹");
  nl.chooseSort("date");
  await flush();
  expect(nl.sort.value).toBe("date");
  expect(nl.shown.value?.q).toBe("유심 해킹");
  expect(nl.shown.value?.sort).toBe("date");
});
