import { afterEach, describe, expect, it, vi } from "vitest";
import { analysisLoadingMessage, formatElapsed, matchesFailedSession, retryAvailability } from "../analysisLoading";
import { waitJob, type Job } from "../../sync/http";

describe("analysisLoadingMessage", () => {
  it("QUEUED 상태에서는 대기 안내 문구를 돌려준다", () => {
    expect(analysisLoadingMessage("review", "QUEUED", 0)).toContain("순서대로 준비");
    expect(analysisLoadingMessage("questions", "QUEUED", 20)).toContain("질문 생성 요청");
  });

  it("검토 진행 중 경과 시간에 따라 안내 문구를 전환한다", () => {
    const m1 = analysisLoadingMessage("review", "RUNNING", 0);
    const m2 = analysisLoadingMessage("review", "RUNNING", 15);
    const m3 = analysisLoadingMessage("review", "RUNNING", 40);
    expect(m1).not.toBe(m2);
    expect(m2).not.toBe(m3);
    expect(m3).toContain("잠시만 기다려 주세요");
  });

  it("질문 생성 진행 중 경과 시간에 따라 안내 문구를 전환한다", () => {
    const m1 = analysisLoadingMessage("questions", null, 3);
    const m2 = analysisLoadingMessage("questions", "RUNNING", 20);
    const m3 = analysisLoadingMessage("questions", "RUNNING", 45);
    expect(m1).not.toBe(m2);
    expect(m2).not.toBe(m3);
    expect(m3).toContain("잠시만 기다려 주세요");
  });
});

describe("formatElapsed", () => {
  it("초와 분·초를 읽기 쉽게 변환한다", () => {
    expect(formatElapsed(-3)).toBe("0초");
    expect(formatElapsed(9.8)).toBe("9초");
    expect(formatElapsed(60)).toBe("1분 0초");
    expect(formatElapsed(125)).toBe("2분 5초");
  });
});

describe("waitJob onStatus", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("폴링마다 작업 상태를 콜백으로 전달한다", async () => {
    vi.useFakeTimers();
    const responses: Job[] = [
      { id: 7, jobType: "ANALYSIS", status: "QUEUED", startedAt: null, finishedAt: null, errorMessage: null },
      { id: 7, jobType: "ANALYSIS", status: "RUNNING", startedAt: new Date().toISOString(), finishedAt: null, errorMessage: null },
      { id: 7, jobType: "ANALYSIS", status: "SUCCEEDED", startedAt: new Date().toISOString(), finishedAt: new Date().toISOString(), errorMessage: null },
    ];
    let idx = 0;
    vi.stubGlobal("fetch", vi.fn(async () => ({
      ok: true,
      status: 200,
      statusText: "OK",
      json: async () => ({ data: responses[idx++] }),
    })));

    const seen: Job["status"][] = [];
    const p = waitJob(7, undefined, (job) => seen.push(job.status));
    await vi.advanceTimersByTimeAsync(2000);
    await vi.advanceTimersByTimeAsync(2000);
    const finalJob = await p;

    expect(finalJob.status).toBe("SUCCEEDED");
    expect(seen).toEqual(["QUEUED", "RUNNING", "SUCCEEDED"]);
  });
});

describe("matchesFailedSession", () => {
  it("질문 생성 · 업데이트 실패는 해당 세션을 보고 있을 때만 일치한다", () => {
    expect(matchesFailedSession({ kind: "questions", sessionId: "a1" }, "a1")).toBe(true);
    expect(matchesFailedSession({ kind: "questions", sessionId: "a1" }, "a2")).toBe(false);
    expect(matchesFailedSession({ kind: "review", mode: "update", userInput: "기준", sessionId: "a1" }, "a1")).toBe(true);
    expect(matchesFailedSession({ kind: "review", mode: "update", userInput: "기준", sessionId: "a1" }, "a2")).toBe(false);
    expect(matchesFailedSession({ kind: "review", mode: "update", userInput: "기준", sessionId: null }, null)).toBe(false);
  });

  it("새 분석 실패는 특정 세션에 묶이지 않는다", () => {
    expect(matchesFailedSession({ kind: "review", mode: "new", userInput: "", sessionId: null }, null)).toBe(true);
    expect(matchesFailedSession({ kind: "review", mode: "new", userInput: "", sessionId: null }, "a1")).toBe(true);
    expect(matchesFailedSession(null, "a1")).toBe(false);
  });
});

describe("retryAvailability", () => {
  const baseCtx = {
    currentSessionId: "a1",
    doing: false,
    hasCards: true,
    hasQuestions: false,
    stale: false,
    canAsk: true,
    canQuestion: true,
  };

  it("질문 생성이 resume 없이 stale 상태면 비활성화하고 업데이트 안내를 돌려준다", () => {
    const res = retryAvailability({ kind: "questions", sessionId: "a1" }, { ...baseCtx, stale: true });
    expect(res.enabled).toBe(false);
    expect(res.reason).toContain("업데이트");
  });

  it("질문 생성이 resume이 있으면 stale 상태여도 재개를 허용한다", () => {
    const res = retryAvailability(
      { kind: "questions", sessionId: "a1", resume: { jobId: 9, jobDone: false } },
      { ...baseCtx, stale: true },
    );
    expect(res.enabled).toBe(true);
    expect(res.reason).toBe("");
  });

  it("이미 질문이 붙었거나 권한·근거가 없으면 비활성화한다", () => {
    expect(retryAvailability({ kind: "questions", sessionId: "a1" }, { ...baseCtx, hasQuestions: true }).enabled).toBe(false);
    expect(retryAvailability({ kind: "questions", sessionId: "a1" }, { ...baseCtx, canAsk: false }).enabled).toBe(false);
    expect(retryAvailability({ kind: "questions", sessionId: "a1" }, { ...baseCtx, canQuestion: false }).enabled).toBe(false);
  });
});
