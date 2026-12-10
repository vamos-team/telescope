/**
 * [생성하기] 미리보기 논리(#832, docs/ai/agent-report.md 4.3 · 9장). `ReportPreviewDialog.vue`는 이 함수를 그리기만 한다.
 */
import { MAX_BUNDLES, type BundleCountKind, type BundlePreview } from "./reportBundle";

export const LLM_NOTICE = "보고서를 만들 때 카드 내용과 메모가 외부 LLM(OpenAI)으로 보내집니다.";
export const READ_ONLY_TIP = "보기 전용 계정입니다.";
export const NO_BUNDLE_TIP = "메모와 이어진 근거 카드가 없어요";

const COUNT_ORDER: [BundleCountKind, string][] = [["memo", "메모"], ["table", "표"], ["compare", "비교"], ["chart", "시각화"],
  ["doc", "문서"], ["news", "뉴스"], ["dash", "대시보드"], ["summary", "AI 요약"], ["analyst_view", "애널리스트"]];

export const previewTitle = (checked: number): string => `보고서 ${checked}개를 만듭니다`;

export const leftOutLine = (n: number): string | null => (n > 0 ? `메모와 이어지지 않은 카드 ${n}장은 보고서에 넣지 않습니다.` : null);

/** 묶음의 카드 수 한 줄(정해진 종류 차례, 0장은 뺀다) */
export const countsLine = (b: BundlePreview): string =>
  COUNT_ORDER.flatMap(([k, label]) => (b.counts[k] ? [`${label} ${b.counts[k]}`] : [])).join(" · ");

/** 처음에 고를 묶음: 근거가 있는 묶음 앞 5개 */
export const initialChecked = (bundles: BundlePreview[]): string[] =>
  bundles.filter((b) => b.hasEvidence).slice(0, MAX_BUNDLES).map((b) => b.key);

/** 보낼 묶음: 고른 것만, 미리보기 차례대로 */
export const toSubmit = (bundles: BundlePreview[], checked: string[]): BundlePreview[] =>
  bundles.filter((b) => checked.includes(b.key));

/** 헤더 [생성하기] 상태. 보기 권한이거나 근거 있는 묶음이 없으면 막고 이유를 보인다 */
export function headerState(readOnly: boolean, bundles: BundlePreview[]): { ready: boolean; tip: string } {
  if (readOnly) return { ready: false, tip: READ_ONLY_TIP };
  if (!bundles.some((b) => b.hasEvidence)) return { ready: false, tip: NO_BUNDLE_TIP };
  return { ready: true, tip: `메모와 이어진 카드 묶음마다 보고서를 만들어요. ${LLM_NOTICE}` };
}
