// 하단 바 Agent 실행(#658)의 다시 생성 대상 판정. 남은 다시 생성 대상(regen)이 다른 실행을 가로채지 않게 하는 규칙을 한 곳에 둔다.
import type { Card } from "../stores/canvas";

export type AiKind = "summary" | "analyst_view";
/** 다시 생성 아이콘으로 실행하는 대상: Agent 종류, 대상 카드, 근거 카드, (애널리스트) 회사 */
export interface Regen { kind: AiKind; cardId: string; sources: string[]; company?: string }

/** 이 Agent의 실행에 쓸 다시 생성 대상. 다른 Agent의 대상이면 쓰지 않는다(null). */
export const regenFor = (regen: Regen | null, kind: AiKind): Regen | null => (regen?.kind === kind ? regen : null);

/** 실행 카드의 실행 번호(문자열). AI 카드가 아니면 빈 문자열. */
export const runIdOf = (c: Card): string => (c.kind === "summary" ? String(c.summaryRunId) : c.kind === "analyst_view" ? String(c.analystViewRunId) : "");

/** 결과를 반영할 기존 카드: 다시 생성 대상이 지금 캔버스에 있고 같은 종류일 때만(다른 종류 카드에 덮어쓰지 않는다). 없으면 빈 문자열(새로 놓음). */
export function regenTarget(r: Regen | null, kind: AiKind, cards: Card[]): string {
  return r && r.kind === kind ? cards.find((c) => c.id === r.cardId && c.kind === kind)?.id ?? "" : "";
}

/** 다시 생성 결과가 카드에 실제로 반영됐는지(카드가 새 실행 번호를 가리키는지). */
export const updateApplied = (cards: Card[], cardId: string, runId: string): boolean => {
  const c = cards.find((x) => x.id === cardId);
  return !!c && runIdOf(c) === runId;
};
