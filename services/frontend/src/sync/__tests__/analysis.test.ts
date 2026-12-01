import { afterEach, expect, it, vi } from "vitest";
import { getAnalysis, listAnalyses, predictionErrorMessage, startAnalysis, startPrediction } from "../http";
import { SyncError } from "../outbox";

vi.mock("../config", () => ({
  SYNC_MODE: "server",
  ANALYSIS_SYNC_MODE: "server",
  API_BASE: "",
  accessToken: () => "test-token",
  setAccessToken: vi.fn(),
}));

const ok = (value: unknown, status = 200) => Response.json({ data: value }, { status });

afterEach(() => {
  vi.unstubAllGlobals();
});

it("분석 시작 · 목록 · 단건 · 질문 생성 API가 PR #276(/api/v1/analyses) 규약대로 호출한다", async () => {
  const fetch = vi.fn(async (url: string) => {
    if (url.endsWith("/analyses")) return ok({ jobId: 101, analysisId: 55 }, 202);
    if (url.includes("/analyses?canvasId=")) {
      return ok([{ id: 55, jobId: 101, status: "SUCCEEDED", asOfDate: "2026-03-31", userInput: "CapEx 중심 검토", requestedBy: 1, canvasLastSeq: 12, createdAt: "2026-12-01T00:00:00" }]);
    }
    if (url.endsWith("/analyses/55/questions")) return ok({ jobId: 102 }, 202);
    return ok({
      id: 55, canvasId: 13, jobId: 101, status: "SUCCEEDED", errorMessage: null, asOfDate: "2026-03-31",
      userInput: "CapEx 중심 검토", requestedBy: 1, canvasLastSeq: 12, createdAt: "2026-12-01T00:00:00",
      warnings: [], skippedCards: [], droppedCiteCount: 0, review: null,
      report: { title: "헤드라인", summary: "요지", sections: [] }, questions: [],
    });
  });
  vi.stubGlobal("fetch", fetch);

  await expect(startAnalysis("13", { userInput: "CapEx 중심 검토" })).resolves.toEqual({ jobId: 101, analysisId: 55 });
  await expect(listAnalyses("13")).resolves.toMatchObject([{ id: 55, status: "SUCCEEDED", asOfDate: "2026-03-31", canvasLastSeq: 12 }]);
  await expect(startPrediction(55)).resolves.toEqual({ jobId: 102 });
  await expect(getAnalysis(55)).resolves.toMatchObject({ id: 55, canvasId: 13, droppedCiteCount: 0, report: { title: "헤드라인" } });

  expect(fetch.mock.calls.map(([url, init]) => [url, (init as RequestInit).method])).toEqual([
    ["/api/v1/analyses", "POST"],
    ["/api/v1/analyses?canvasId=13", "GET"],
    ["/api/v1/analyses/55/questions", "POST"],
    ["/api/v1/analyses/55", "GET"],
  ]);
  expect(JSON.parse(String((fetch.mock.calls[0][1] as RequestInit).body))).toEqual({ canvasId: 13, userInput: "CapEx 중심 검토" });
});

it("분석·질문 오류 상태별 사용자 문구를 반환한다", () => {
  expect(predictionErrorMessage(new SyncError(0, null, null, "network"))).toBe("서버에 연결할 수 없습니다. 잠시 후 다시 시도해 주세요.");
  expect(predictionErrorMessage(new SyncError(403, "K002", null, "forbidden"))).toBe("편집 권한이 있어야 분석·질문을 생성할 수 있습니다.");
  expect(predictionErrorMessage(new SyncError(403, "K001", null, "forbidden"))).toBe("이 캔버스를 볼 권한이 없습니다.");
  expect(predictionErrorMessage(new SyncError(403, "A004", null, "forbidden"))).toBe("작업 상태를 확인할 권한이 없습니다.");
  expect(predictionErrorMessage(new SyncError(409, null, null, "근거가 충분한 주장이 없습니다"))).toBe("근거가 충분한 주장이 없습니다");
  expect(predictionErrorMessage(new DOMException("aborted", "AbortError"))).toContain("시간이 초과");
});
