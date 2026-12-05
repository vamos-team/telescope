// 공시 표 카드의 복원 상태 (api-spec 4.2 행 위치 안정성 · 8장). 서버는 표가 있는지 확인하지 않으므로(#266) 화면이 판단한다.
// 행 식별자(rowKeys, `conceptId|축=멤버|…`, 같은 키가 둘이면 r 순서로 짝지음)를 아직 저장하지 않아 표 행 범위를 벗어난 행만 "찾지 못한 행"으로 본다. 저장된 rows · edits는 지우지 않는다.
import type { SourceTable } from "../api";
import type { TableCard } from "../stores/canvas";

export interface TableCardStatus { lostRows: number; lostEdits: number; missingCells: number }

export function cardStatus(table: Pick<SourceTable, "rows">, card: Pick<TableCard, "rows" | "cols" | "edits">): TableCardStatus {
  const has = (r: number) => r >= 0 && r < table.rows.length;
  const kept = card.rows.filter(has);
  const value = (r: number, c: number) => { const k = `${r},${c}`; return k in card.edits ? card.edits[k] : table.rows[r].values[c]; };
  return {
    lostRows: card.rows.length - kept.length,
    lostEdits: Object.keys(card.edits).filter((k) => !has(+k.split(",")[0])).length,
    missingCells: kept.reduce((n, r) => n + card.cols.filter((c) => value(r, c) == null).length, 0),
  };
}
