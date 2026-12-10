/**
 * 보고서 화면 모양(#832). 서버 결과(ai-contract 2.21)는 `sync/report.ts`가 이 모양으로 맞춘다.
 * 블록의 숫자 · 원문(`filled`)은 agent가 채운 값 그대로다. 화면은 계산하지 않는다.
 */
import type { Direction, LabelProbs, Opinion } from "./analystView";

export type BlockType = "text" | "note" | "table" | "quote" | "chart" | "calc";

export interface TableFilled { tableId: string; unit: string; header: string[]; rows: { r: number; label: string; values: (number | null)[] }[]; rceptDate: string | null }
export interface QuoteFilled { documentVersionId: string; title: string | null; publishedDate: string | null; before: string; match: string; after: string }
export interface CalcFilled { value: number; display: string; inputs: { label: string | null; period: string | null; value: number; display: string }[] }
export interface ChartFilled { panel: string; args: Record<string, unknown>; spec: Record<string, unknown>; cites: string[] }

export interface ReportBlock {
  id: string;
  type: BlockType;
  /** 근거 블록(table · quote · chart · calc)의 근거 번호(1부터) */
  evidenceNo?: number;
  text?: string;
  caption?: string;
  cardId?: string;
  rows?: number[];
  cols?: number[];
  highlight?: { r: number; c: number }[];
  unitId?: string;
  chartId?: string;
  op?: string;
  inputs?: { cardId: string; r: number; c: number }[];
  filled?: Record<string, unknown>;
}

export type OpinionStatus = "OK" | "FAILED" | "NO_DATA_VERSION";
export interface ReportOpinion {
  company: string;
  status: OpinionStatus;
  opinion: LabelProbs<Opinion> | null;
  targetDirection: LabelProbs<Direction> | null;
  agenda: string[];
  /** 아래 넷은 2부(ai) 뒤에 온다. 옛 결과는 null · [] */
  currentPrice: { value: number; unit: string; date: string | null } | null;
  /** 모델이 주로 본 근거 종류 이름(예: 주주환원) */
  evidenceTypes: string[];
  /** 모델 입력에 없던 것(예: 직전 리포트) */
  missingInputs: string[];
  /** 예측모델 이름(예: skala3-telescope/Jupeter-v1.1) */
  model: string | null;
  message: string | null;
}

export interface ReportDoc {
  title: string;
  lead: string;
  bundleName: string;
  quarter: string;
  asOfDate: string;
  sections: { heading: string; blocks: ReportBlock[] }[];
  notes: string[];
  opinions: ReportOpinion[];
  opinionsSkippedReason: string | null;
  aiCards: { cardId: string; kind: "summary" | "analyst_view"; text: string }[];
  appendix: { cardId: string; kind: string; label: string; content: Record<string, unknown> }[];
  basis: { cardId: string; kind: string; label: string; usedInBody: boolean }[];
  warnings: string[];
}

export type RunStatus = "QUEUED" | "RUNNING" | "SUCCEEDED" | "FAILED";
export interface ReportRunView {
  runId: string;
  /** 진행을 볼 작업 번호. 로컬 예시와 목록에서 온 실행은 null */
  jobId: number | null;
  bundleIndex: number;
  bundleName: string;
  status: RunStatus;
  errorMessage: string | null;
  doc: ReportDoc | null;
}

export interface ReportSession { reportId: string; createdAt: string; runs: ReportRunView[] }

export interface ReportSessionSummary {
  reportId: string;
  createdAt: string;
  runs: { runId: string; status: string; bundleName: string; title: string | null }[];
}
