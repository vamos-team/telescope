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
  const fetch = vi.fn(async (_url: string) => ok([{ doc: { ...ir, documentKey: "ir:0159023:2026Q1" }, why: "회사 SKT · 제목: 1분기" }]));
  vi.stubGlobal("fetch", fetch);
  const [x] = await listDocuments({ kind: ["ir", "prelim"], company: "SKT", q: "SKT 1분기" });
  expect(fetch.mock.calls[0][0]).toBe("/api/v1/documents?kind=ir%2Cprelim&company=SKT&q=SKT+1%EB%B6%84%EA%B8%B0");
  expect(x.doc).toMatchObject({ id: "41", summary: "", figures: [], tags: [], documentKey: "ir:0159023:2026Q1" });
  expect(x.why).toBe("회사 SKT · 제목: 1분기");
  expect(docTitle(x.doc)).toBe("SKT 1Q26");
});

it("서버 모드 searchDocs는 결과만 돌려주고 docs를 바꾸지 않으며, 뉴스도 같은 API로 찾는다(#612)", async () => {
  const fetch = vi.fn(async (_url: string) => ok([{ doc: { ...ir, id: 777 }, why: "" }]));
  vi.stubGlobal("fetch", fetch);
  const xs = await api.searchDocs("SKT", ["ir", "prelim", "ar", "dart"]);
  expect(xs.map((x) => x.doc.id)).toEqual(["777"]);
  expect(api.docs.has("777")).toBe(false);  // 캔버스에 올릴 때 등록한다(SourcePanel pkDoc)
  await api.searchDocs("SKT", ["news"]);
  expect(fetch.mock.calls[1][0]).toBe("/api/v1/documents?kind=news&q=SKT");
});

it("같은 문서의 이전 판 응답이 늦게 와도 캔버스가 쓰는 docs의 발행일을 되돌리지 않는다", async () => {
  api.registerDoc({ ...ir, id: "778", summary: "", date: "2026-05-08" });  // 캔버스에 올라간 최신 판
  let lateOld!: (r: Response) => void;
  const fetch = vi.fn()
    .mockImplementationOnce(() => new Promise<Response>((res) => { lateOld = res; }))
    .mockImplementationOnce(async () => ok([{ doc: { ...ir, id: 778, date: "2026-05-08" }, why: "" }]));
  vi.stubGlobal("fetch", fetch);
  const old = api.searchDocs("SKT", ["ir"]), latest = await api.searchDocs("SKT", ["ir"]);
  lateOld(ok([{ doc: { ...ir, id: 778, date: "2026-04-30" }, why: "" }]));
  expect((await old)[0].doc.date).toBe("2026-04-30");
  expect(latest[0].doc.date).toBe("2026-05-08");
  expect(api.docs.get("778")?.date).toBe("2026-05-08");
});

it("실패는 그대로 거부해 화면이 오류로 표시한다", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => Response.json({ error: { code: "C001", message: "x" } }, { status: 400 })));
  await expect(api.searchDocs("SKT", ["ir"])).rejects.toMatchObject({ status: 400 });
});
