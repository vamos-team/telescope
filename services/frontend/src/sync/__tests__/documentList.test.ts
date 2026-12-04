import { afterEach, expect, it, vi } from "vitest";
import { api, docTitle } from "../../api";
import { listDocuments } from "../http";

// #382 자료 검색 IR·AR 묶음을 공용 문서 목록 API(GET /documents, #366)로
vi.mock("../config", () => ({ SYNC_MODE: "server", ANALYSIS_SYNC_MODE: "local", FILING_SYNC_MODE: "server", API_BASE: "", accessToken: () => "t", setAccessToken: vi.fn() }));

const ir = { id: 41, kind: "ir", company: "SKT", title: "SK텔레콤 2026년 1분기 실적발표", publisher: "회사 IR",
  date: "2026-05-08", summary: null, figures: [], tags: [], url: "", uploaded: false };
const ok = (data: unknown) => Response.json({ data, error: null });

afterEach(() => { vi.unstubAllGlobals(); });

it("쿼리를 만들고 서버 문서를 화면 Doc 모양으로 맞춘다", async () => {
  const fetch = vi.fn(async (_url: string) => ok([{ doc: ir, why: "회사 SKT · 제목: 1분기" }]));
  vi.stubGlobal("fetch", fetch);
  const [x] = await listDocuments({ kind: ["ir", "prelim"], company: "SKT", q: "SKT 1분기" });
  expect(fetch.mock.calls[0][0]).toBe("/api/v1/documents?kind=ir%2Cprelim&company=SKT&q=SKT+1%EB%B6%84%EA%B8%B0");
  expect(x.doc).toMatchObject({ id: "41", summary: "", figures: [], tags: [] });
  expect(x.why).toBe("회사 SKT · 제목: 1분기");
  expect(docTitle(x.doc)).toBe("SKT 1Q26");
});

it("서버 모드 searchDocs는 받은 문서를 docs에 등록하고, 뉴스는 예시 데이터로 찾는다", async () => {
  const fetch = vi.fn(async () => ok([{ doc: { ...ir, id: 777 }, why: "" }]));
  vi.stubGlobal("fetch", fetch);
  const xs = await api.searchDocs("SKT", ["ir", "prelim", "ar", "dart"]);
  expect(xs.map((x) => x.doc.id)).toEqual(["777"]);
  expect(api.docs.get("777")?.title).toBe(ir.title);
  await api.searchDocs("SKT", ["news"]);
  expect(fetch).toHaveBeenCalledTimes(1);
});

it("실패는 그대로 거부해 화면이 오류로 표시한다", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => Response.json({ error: { code: "C001", message: "x" } }, { status: 400 })));
  await expect(api.searchDocs("SKT", ["ir"])).rejects.toMatchObject({ status: 400 });
});
