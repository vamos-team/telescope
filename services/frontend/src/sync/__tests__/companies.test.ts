// 대상 회사 API(#903) 요청 모양과, 로그인하면 화면 목록을 받고 실패하면 지금 목록을 지키는지 본다.
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { companies, companyNames, setCompanies } from "../../companies";
import { useCanvas } from "../../stores/canvas";
import { createCompany, createIrLink, deleteIrLink, fetchAllCompanies, fetchIndustries, fetchIrLinks, updateCompany, updateIrLink } from "../http";

vi.mock("../config", async (original) => ({ ...(await original<object>()), SYNC_MODE: "server", FILING_SYNC_MODE: "local", API_BASE: "", accessToken: () => "jwt-admin" }));

const base = companies.value;
const stub = (status: number, body: unknown) => {
  const fetch = vi.fn(async (_url: string, _init: RequestInit) => Response.json(body, { status }));
  vi.stubGlobal("fetch", fetch);
  return fetch;
};
beforeEach(() => setActivePinia(createPinia()));
afterEach(() => { vi.unstubAllGlobals(); setCompanies(base); });

it("관리자 목록 · 추가 · 수정 요청", async () => {
  const row = { corpCode: "00126380", shortName: "삼성전자" };
  let fetch = stub(200, { data: [row] });
  expect(await fetchAllCompanies()).toEqual([row]);
  expect(fetch.mock.calls[0][0]).toBe("/api/v1/companies?all=true");

  fetch = stub(201, { data: { company: row, notice: "안내" } });
  const body = { corpCode: "00126380", shortName: "삼성전자", name: "삼성전자", stockCode: "005930", aliases: [], newsQueries: [] };
  expect(await createCompany(body)).toEqual(row);
  expect(JSON.parse(fetch.mock.calls[0][1].body as string)).toEqual(body);

  fetch = stub(200, { data: row });
  await updateCompany("00126380", { enabled: false });
  expect(fetch.mock.calls[0][0]).toBe("/api/v1/companies/00126380");
  expect(fetch.mock.calls[0][1].method).toBe("PATCH");
  expect(JSON.parse(fetch.mock.calls[0][1].body as string)).toEqual({ enabled: false });
});

it("업종 목록 요청(#932)", async () => {
  const fetch = stub(200, { data: [{ code: "TELECOM", name: "통신" }] });
  expect(await fetchIndustries()).toEqual([{ code: "TELECOM", name: "통신" }]);
  expect(fetch.mock.calls[0][0]).toBe("/api/v1/companies/industries");
});

it("IR 링크 목록 · 추가 · 수정 · 지우기 요청(#916)", async () => {
  const link = { fiscalPeriod: "2025Q3", url: "https://ir.example.com/3q.pdf", publishedDate: "2025-10-30" }, base = "/api/v1/companies/00159023/ir-links";
  const sent = (fetch: ReturnType<typeof stub>) => [fetch.mock.calls[0][1].method, fetch.mock.calls[0][0], JSON.parse((fetch.mock.calls[0][1].body as string | undefined) ?? "null")];
  let fetch = stub(200, { data: [link] });
  expect(await fetchIrLinks("00159023")).toEqual([link]);
  expect(sent(fetch)).toEqual(["GET", base, null]);
  fetch = stub(201, { data: link });
  expect(await createIrLink("00159023", link)).toEqual(link);
  expect(sent(fetch)).toEqual(["POST", base, link]);
  fetch = stub(200, { data: link });
  await updateIrLink("00159023", "2025Q3", { publishedDate: "2025-10-31" });
  expect(sent(fetch)).toEqual(["PATCH", `${base}/2025Q3`, { publishedDate: "2025-10-31" }]);
  fetch = stub(200, { data: null });
  await deleteIrLink("00159023", "2025Q3");
  expect(sent(fetch)).toEqual(["DELETE", `${base}/2025Q3`, null]);
});

it("목록을 받으면 화면 회사 목록이 바뀌고, 다음 요청이 실패해도 지금 목록을 지킨다", async () => {
  stub(200, { data: [base[1], base[0]] });
  await useCanvas().loadCompanies();
  expect(companyNames.value).toEqual(["KT", "SKT"]);
  stub(500, { error: { code: "C999", message: "x" } });
  await useCanvas().loadCompanies();
  expect(companyNames.value).toEqual(["KT", "SKT"]);
});

it("늦게 온 앞 응답은 새 목록을 덮지 않는다", async () => {
  const resolves: ((r: Response) => void)[] = [];
  vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((ok) => resolves.push(ok))));
  const cv = useCanvas(), first = cv.loadCompanies(), second = cv.loadCompanies();
  resolves[1](Response.json({ data: [base[2]] }));
  await second;
  resolves[0](Response.json({ data: [base[0]] }));
  await first;
  expect(companyNames.value).toEqual(["LGU+"]);
});

it("빈 목록(모두 꺼짐)을 받으면 앞 목록을 지킨다", async () => {
  setCompanies([base[1]]);
  stub(200, { data: [] });
  await useCanvas().loadCompanies();
  expect(companyNames.value).toEqual(["KT"]);
});

it("로그아웃하면 처음 4곳으로 되돌리고, 진행 중이던 응답은 버린다", async () => {
  setCompanies([base[1]]);
  let resolve!: (r: Response) => void;
  vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((ok) => { resolve = ok; })));
  const cv = useCanvas(), pending = cv.loadCompanies();
  await cv.logout();
  expect(companyNames.value).toEqual(["SKT", "KT", "LGU+", "SKB"]);
  resolve(Response.json({ data: [base[0]] }));
  await pending;
  expect(companyNames.value).toEqual(["SKT", "KT", "LGU+", "SKB"]);
});
