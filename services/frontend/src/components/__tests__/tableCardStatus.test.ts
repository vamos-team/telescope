// 공시 표 카드 복원 상태: 찾지 못한 행 · 옮기지 못한 수정값 · 값 없는 칸을 따로 센다(#263, #266).
import { expect, it } from "vitest";
import { cardStatus } from "../tableCardStatus";

const table = { rows: [{ values: [1, null] }, { values: [3, 4] }] } as never;

it("표에서 사라진 행과 그 행의 수정값을 값 없는 칸과 따로 센다", () => {
  // 행 5는 표에 없음(적재 판 변경), 그 행 수정값 1개. 행 0의 1열은 값 없음, 행 1의 1열은 수정값으로 비움
  expect(cardStatus(table, { rows: [0, 1, 5], cols: [0, 1], edits: { "1,1": null, "5,0": 9 } }))
    .toEqual({ lostRows: 1, lostEdits: 1, missingCells: 2 });
});

it("수정값으로 채운 칸은 값 없음으로 세지 않고, 모두 있으면 0이다", () => {
  expect(cardStatus(table, { rows: [0, 1], cols: [0, 1], edits: { "0,1": 2 } })).toEqual({ lostRows: 0, lostEdits: 0, missingCells: 0 });
});
