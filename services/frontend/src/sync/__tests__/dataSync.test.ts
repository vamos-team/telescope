// 적재 관리(관리자, #860) API: 이력 조회, 새 적재(202)와 진행 중(200)의 구분, 연간 애널리스트 Agent 실행 요청 모양을 본다.
import { afterEach, expect, it, vi } from "vitest";
import { fetchDataSyncRuns, startAnalystInsights, startDataSync } from "../http";

vi.mock("../config", () => ({ SYNC_MODE: "server", FILING_SYNC_MODE: "local", API_BASE: "", accessToken: () => "jwt-admin", setAccessToken: () => {} }));

const run = { id: 7, status: "QUEUED", forceRebuild: false };
const stub = (status: number, body: unknown) => {
  const fetch = vi.fn(async (_url: string, _init: RequestInit) => Response.json(body, { status }));
  vi.stubGlobal("fetch", fetch);
  return fetch;
};
afterEach(() => vi.unstubAllGlobals());

it("이력은 GET /data-sync-runs로 읽는다", async () => {
  const fetch = stub(200, { data: [run] });
  expect(await fetchDataSyncRuns()).toEqual([run]);
  expect(fetch.mock.calls[0][0]).toBe("/api/v1/data-sync-runs");
  expect(fetch.mock.calls[0][1].method).toBe("GET");
});

it("202면 새로 시작한 실행, 200이면 이미 진행 중인 실행이다", async () => {
  const fetch = stub(202, { data: run });
  expect(await startDataSync(true)).toEqual({ started: true, run });
  expect(fetch.mock.calls[0][1].method).toBe("POST");
  expect(JSON.parse(fetch.mock.calls[0][1].body as string)).toEqual({ force: true });

  stub(200, { data: run });
  expect(await startDataSync(false)).toEqual({ started: false, run });
});

it("연간 애널리스트 Agent는 고른 회사 · 연도만 보내고 비우면 전체다", async () => {
  const fetch = stub(202, { data: [] });
  await startAnalystInsights({ company: "LGU+", year: 2025 });
  await startAnalystInsights({});
  expect(fetch.mock.calls[0][0]).toBe("/api/v1/analyst-insights/runs");
  expect(fetch.mock.calls.map(([, init]) => JSON.parse(init.body as string))).toEqual([{ company: "LGU+", year: 2025 }, {}]);
});

it("관리자가 아니면 403 A004, 쓸 데이터가 없으면 409 P005를 그대로 던진다", async () => {
  stub(403, { error: { code: "A004", message: "권한이 없습니다." } });
  await expect(startDataSync(false)).rejects.toMatchObject({ status: 403, code: "A004" });
  stub(409, { error: { code: "P005", message: "재무 데이터가 없습니다." } });
  await expect(startAnalystInsights({})).rejects.toMatchObject({ status: 409, code: "P005" });
});
