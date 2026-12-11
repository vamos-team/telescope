// 적재 관리(C03, #860) 문구: 성공했어도 일부 실패 · 판 유지면 알리고, 걸린 시간과 시작 안내를 맞게 쓴다.
import { expect, it, vi } from "vitest";
import type { DataSyncRun, DataSyncWarnings } from "../../sync/http";
import { SyncError } from "../../sync/outbox";
import { dataAdminMessage, insightYears, needsCheck, notReadyText, runBadge, runNotes, runResult, runTook, startedText } from "../dataSyncRows";

const clean: DataSyncWarnings = { failedSteps: [], rawOnly: 0, parsePending: 0, notReadyDocuments: [], versionKept: false, keptReason: null };
const run: DataSyncRun = { id: 7, source: "dart_xbrl", requestedBy: 1, createdAt: "2026-12-11T03:00:00", jobId: 70, status: "SUCCEEDED",
  startedAt: "2026-12-11T03:00:01", finishedAt: "2026-12-11T03:12:31.5", errorMessage: null, dataVersionId: 9, active: true, warnings: clean, forceRebuild: false };

it("문제없이 끝난 실행은 완료 · 새 데이터 반영이다. 경고를 모으기 전의 예전 실행도 같다", () => {
  for (const r of [run, { ...run, warnings: null }]) {
    expect(runBadge(r).label).toBe("완료");
    expect(runResult(r)).toBe("새 데이터 반영");
    expect(runNotes(r)).toEqual([]);
  }
});

it("성공했어도 실패한 단계 · 빠진 문서가 있으면 확인 필요다", () => {
  const failed = { ...run, warnings: { ...clean, failedSteps: ["dart_documents", "news", "new_step"], parsePending: 2, rawOnly: 4 } };
  expect(runBadge(failed)).toEqual({ label: "확인 필요", tone: "warn" });
  expect(runNotes(failed)).toEqual(["일부 실패: 공시 원문, 뉴스, new_step", "다시 시도 대기 2건", "원문만 저장 4건"]);

  const doc = { documentKey: "20250314000111", docVersion: null, docType: "dart", reason: "stored_count_mismatch" };
  expect(needsCheck({ ...run, warnings: { ...clean, notReadyDocuments: [doc] } })).toBe(true);
  expect(notReadyText(doc)).toBe("20250314000111 · 저장 확인 실패");
  expect(notReadyText({ ...doc, documentKey: null, reason: "load_failed:ValueError" })).toBe("이름 없는 문서 · 적재 실패");
});

it("판을 유지한 이유를 가른다: 바뀐 자료 없음은 완료, 공시 · IR 실패는 확인 필요", () => {
  const kept = { ...run, dataVersionId: null, active: false };
  const unchanged = { ...kept, warnings: { ...clean, versionKept: true, keptReason: "unchanged" as const } };
  expect(runBadge(unchanged).label).toBe("완료");
  expect(runResult(unchanged)).toBe("바뀐 자료 없음 · 기존 데이터 유지");
  const failed = { ...kept, warnings: { ...clean, versionKept: true, keptReason: "documents_failed" as const } };
  expect(runBadge(failed).label).toBe("확인 필요");
  expect(runResult(failed)).toBe("공시 · IR을 모두 적재하지 못함 · 기존 데이터 유지");
});

it("바뀐 자료가 없어 판을 유지했어도 실패한 단계가 있으면 확인 필요다", () => {
  expect(needsCheck({ ...run, dataVersionId: null, warnings: { ...clean, versionKept: true, keptReason: "unchanged", failedSteps: ["news"] } })).toBe(true);
});

it("관리자가 아니면(A004) 다시 로그인하라고 안내하고, 그 밖은 서버 문구를 보인다", () => {
  expect(dataAdminMessage(new SyncError(403, "A004", null, "권한이 없습니다."))).toBe("관리자만 적재 관리를 볼 수 있습니다. 다시 로그인해 보세요.");
  expect(dataAdminMessage(new SyncError(409, "P005", null, "재무 데이터가 없습니다."))).toBe("재무 데이터가 없습니다.");
});

it("실패 사유를 그대로 보이고, 진행 중이면 결과를 비운다", () => {
  expect(runResult({ ...run, status: "FAILED", errorMessage: "재무 데이터 판을 저장하지 못했습니다." })).toBe("재무 데이터 판을 저장하지 못했습니다.");
  expect(runBadge({ ...run, status: "QUEUED" }).label).toBe("대기 중");
  expect(runResult({ ...run, status: "RUNNING", warnings: null })).toBe("—");
});

it("걸린 시간을 초 · 분 · 시간으로 쓴다", () => {
  const took = (startedAt: string | null, finishedAt: string | null) => runTook({ ...run, startedAt, finishedAt });
  expect(runTook(run)).toBe("12분 31초");
  expect(took("2026-12-11T03:00:00", "2026-12-11T03:00:42")).toBe("42초");
  expect(took("2026-12-11T03:00:00", "2026-12-11T05:05:10")).toBe("2시간 5분");
  expect(took("2026-12-11T03:00:00", null)).toBe("—");
  expect(took(null, null)).toBe("—");
});

it("걸린 시간은 브라우저 시간대의 서머타임에 흔들리지 않는다", () => {
  vi.stubEnv("TZ", "America/New_York");
  try { expect(runTook({ ...run, startedAt: "2026-03-08T01:59:00", finishedAt: "2026-03-08T03:01:00" })).toBe("1시간 2분"); } finally { vi.unstubAllEnvs(); }
});

it("연간 Agent 연도는 올해 직전 5개이고, 시작한 것이 없으면 만들 것이 없다고 알린다", () => {
  expect(insightYears(new Date(2026, 11, 11))).toEqual([2025, 2024, 2023, 2022, 2021]);
  const one = { analystInsightId: 1, jobId: 2, company: "KT", year: 2025 };
  expect(startedText([])).toBe("새로 만들 결과가 없습니다. 이미 있거나 만드는 중입니다.");
  expect(startedText([one])).toBe("KT 2025년 결과를 만들기 시작했습니다.");
  expect(startedText([one, { ...one, year: 2024 }])).toBe("2건을 만들기 시작했습니다.");
});
