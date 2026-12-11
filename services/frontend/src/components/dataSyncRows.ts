// 적재 관리(C03, #860) 표시 규칙: 적재 실행과 연간 애널리스트 Agent 상태를 화면 문구로 바꾼다. 계약은 backend api-spec 7.4 · 7.11.
import { authErrorMessage, type AnalystInsightStarted, type AnalystInsightStatus, type DataSyncRun, type NotReadyDocument } from "../sync/http";
import { SyncError } from "../sync/outbox";

/** 적재 · 연간 Agent 요청 실패 문구. 사용 중에 관리자 역할이 빠지면(A004) 두 영역이 같은 안내를 보인다 */
export const dataAdminMessage = (e: unknown) =>
  e instanceof SyncError && e.code === "A004" ? "관리자만 적재 관리를 볼 수 있습니다. 다시 로그인해 보세요." : authErrorMessage(e);

/** 아직 끝나지 않은 실행인지. 있으면 화면이 자동으로 다시 읽는다 */
export const isRunning = (r: DataSyncRun) => r.status === "QUEUED" || r.status === "RUNNING";

/** 실패한 단계 이름(backend 7.4 `failedSteps`). 모르는 단계는 받은 이름 그대로 보인다 */
const STEPS: Record<string, string> = { documents: "IR", dart_documents: "공시 원문", repair: "문서 수리", prelim_documents: "잠정실적 글",
  news: "뉴스", market: "시세 · 기업개황", disclosures: "수시공시", links: "공시 연결" };

/** 성공했지만 관리자가 볼 문제가 있는지: 실패한 단계 · 빠진 문서가 있거나, 공시 · IR이 모두 실패해 지난 데이터를 유지함.
 * backend 적재 알림은 판을 유지한 실행을 `변경 없음` · `주의`로 먼저 가르지만, 화면은 바뀐 자료가 없어도 실패한 단계가 있으면 `확인 필요`로 보인다 */
export const needsCheck = (r: DataSyncRun) => r.status === "SUCCEEDED" && !!r.warnings
  && (r.warnings.failedSteps.length > 0 || r.warnings.notReadyDocuments.length > 0 || r.warnings.keptReason === "documents_failed");

export type Tone = "wait" | "ok" | "warn" | "bad" | "none";
export function runBadge(r: DataSyncRun): { label: string; tone: Tone } {
  if (r.status === "QUEUED") return { label: "대기 중", tone: "wait" };
  if (r.status === "RUNNING") return { label: "적재 중", tone: "wait" };
  if (r.status === "FAILED") return { label: "실패", tone: "bad" };
  return needsCheck(r) ? { label: "확인 필요", tone: "warn" } : { label: "완료", tone: "ok" };
}

/** 결과 한 줄: 실패 사유, 유지한 이유, 새 데이터 */
export function runResult(r: DataSyncRun): string {
  if (isRunning(r)) return "—";
  if (r.status === "FAILED") return r.errorMessage || "실패 사유가 남아 있지 않습니다.";
  if (r.warnings?.versionKept) return r.warnings.keptReason === "unchanged"
    ? "바뀐 자료 없음 · 기존 데이터 유지" : "공시 · IR을 모두 적재하지 못함 · 기존 데이터 유지";
  return "새 데이터 반영";
}

/** 결과 아래 덧붙일 경고. 빠진 문서는 목록으로 따로 보인다 */
export function runNotes(r: DataSyncRun): string[] {
  const w = r.warnings;
  if (!w) return [];
  return [
    w.failedSteps.length ? `일부 실패: ${w.failedSteps.map((s) => STEPS[s] ?? s).join(", ")}` : "",
    w.parsePending ? `다시 시도 대기 ${w.parsePending}건` : "",
    w.rawOnly ? `원문만 저장 ${w.rawOnly}건` : "",
  ].filter(Boolean);
}

/** 빠진 문서 한 줄: 문서 키 · 사유. 사유 코드는 아는 것만 우리말로 바꾼다 */
export function notReadyText(d: NotReadyDocument): string {
  const reason = d.reason === "stored_count_mismatch" ? "저장 확인 실패" : d.reason.startsWith("load_failed") ? "적재 실패" : d.reason === "unknown" ? "사유 모름" : d.reason;
  return `${d.documentKey ?? "이름 없는 문서"} · ${reason}`;
}

/** 서버 시각에는 시간대가 없다. 브라우저 시간대(서머타임)가 차이에 끼지 않게 둘 다 UTC로 읽는다 */
const ms = (t: string) => Date.parse(`${t}Z`);
/** 걸린 시간. 시작 · 끝 시각이 모두 있을 때만 */
export function runTook(r: DataSyncRun): string {
  if (!r.startedAt || !r.finishedAt) return "—";
  const s = Math.round((ms(r.finishedAt) - ms(r.startedAt)) / 1000);
  if (!Number.isFinite(s) || s < 0) return "—";
  if (s < 60) return `${s}초`;
  const m = Math.floor(s / 60);
  return m < 60 ? `${m}분${s % 60 ? ` ${s % 60}초` : ""}` : `${Math.floor(m / 60)}시간${m % 60 ? ` ${m % 60}분` : ""}`;
}

/** 연간 애널리스트 Agent를 만드는 연도: 올해 직전 5개 연도(backend 기본값, 최근 순) */
export const insightYears = (now = new Date()) => Array.from({ length: 5 }, (_, i) => now.getFullYear() - 1 - i);

export const INSIGHT: Record<AnalystInsightStatus, { label: string; tone: Tone }> = {
  READY: { label: "있음", tone: "ok" }, PENDING: { label: "만드는 중", tone: "wait" }, FAILED: { label: "실패", tone: "bad" }, NONE: { label: "없음", tone: "none" },
};

/** 실행 결과 안내. 서버는 새로 시작한 것만 돌려주므로 비었으면 만들 것이 없었다는 뜻이다 */
export function startedText(list: AnalystInsightStarted[]): string {
  if (!list.length) return "새로 만들 결과가 없습니다. 이미 있거나 만드는 중입니다.";
  return list.length === 1 ? `${list[0].company} ${list[0].year}년 결과를 만들기 시작했습니다.` : `${list.length}건을 만들기 시작했습니다.`;
}
