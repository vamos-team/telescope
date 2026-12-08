// 공시 표 카드(TableNode) · 공시 원본 창(SourceOverlay) 공통 표시 단위 환산 테스트(#391).
import { describe, expect, it } from "vitest";
import { shown, toSourceTable, type Row, type SourceTable } from "../../api";
import {
  canConvertTable,
  cellCurrencyUnit,
  cellFactor,
  displayUnitLabel,
  formatAmount,
  formatRawCell,
  formatTableCell,
  isCurrencyUnit,
} from "../tableUnit";

function makeRow(r: number, label: string, values: (number | null)[], extra: Partial<Row> = {}): Row {
  return {
    r,
    label,
    path: "",
    grp: "",
    depth: 1,
    notes: [],
    values,
    acodes: values.map(() => null),
    ...extra,
  };
}

function makeTable(partial: Partial<SourceTable> = {}): SourceTable {
  return {
    table_id: "20260318000001:D320000",
    rcept_no: "20260318000001",
    company: "SKT",
    title: "손익계산서, 성격별 분류",
    note_no: null,
    basis: "연결",
    period: "2025-12-31",
    unit: "원",
    caption: [],
    header_rows: 1,
    label_cols: 1,
    cols: ["2025", "2024"],
    rows: [],
    raw: [],
    ...partial,
  };
}

describe("단위 판별 및 라벨", () => {
  it("원화 금액 단위만 환산 가능으로 판정하고 머리 단위 라벨을 바꾼다", () => {
    for (const u of ["원", "천원", "백만원", "억원", "십억원"]) {
      expect(isCurrencyUnit(u)).toBe(true);
      expect(displayUnitLabel(u, "raw")).toBe(u);
      expect(displayUnitLabel(u, "bil")).toBe("십억원");
      expect(displayUnitLabel(u, "eok")).toBe("억원");
    }
    for (const u of ["%", "주", "원/shares", "USD", "", null, undefined]) {
      expect(isCurrencyUnit(u)).toBe(false);
      expect(displayUnitLabel(u, "bil")).toBe(u ?? "");
    }
  });

  it("표 단위가 비원화여도 셀 단위(row.units)에 원화 금액이 있으면 환산 가능으로 본다", () => {
    const t = makeTable({
      unit: "",
      cols: ["항목값", "비율"],
      rows: [makeRow(0, "매출액", [1_000_000_000, 12.5], { units: ["원", "%"] })],
    });
    expect(canConvertTable(t)).toBe(true);
    expect(displayUnitLabel(t.unit, "bil", canConvertTable(t))).toBe("십억원");

    const pctOnly = makeTable({
      unit: "%",
      cols: ["2025"],
      rows: [makeRow(0, "영업이익률", [10.2])],
    });
    expect(canConvertTable(pctOnly)).toBe(false);
    expect(displayUnitLabel(pctOnly.unit, "bil", canConvertTable(pctOnly))).toBe("%");
  });
});

describe("공통 숫자 포맷 및 표 카드(TableNode)", () => {
  it("양수 · 음수(괄호) · 빈 칸(—) · 단위별 십억원 환산 규칙을 적용한다", () => {
    expect(formatAmount(4_497_280_000_000, "bil", 1e-9)).toBe("4,497.3");
    expect(formatAmount(-48_200, "bil", 1e-3)).toBe("(48.2)");
    expect(formatAmount(-48_200, "raw", 1)).toBe("(48,200)");
    expect(formatAmount(123.4567, "raw", 1)).toBe("123.4567");
    expect(formatAmount(null, "bil", 1e-9)).toBe("—");
    expect(formatAmount(undefined, "raw", 1)).toBe("—");
    expect(formatAmount(0, "bil", 1e-9)).toBe("0.0");
  });

  it("표 카드에서 금액 행은 환산하고 주당이익(EPS) 등 비금액 행은 환산 · 편집 배수에서 제외한다", () => {
    const t = makeTable({
      unit: "원",
      cols: ["2025", "2024"],
      rows: [
        makeRow(0, "영업수익", [4_497_280_000_000, 4_200_000_000_000], { conceptId: "ifrs-full_Revenue" }),
        makeRow(1, "감가상각비", [120_500_000_000, null], { negated: true }),
        makeRow(2, "기본주당이익(손실)", [1449, 1543], { conceptId: "ifrs-full_BasicEarningsLossPerShare" }),
      ],
    });

    expect(formatTableCell(t, 0, 0, shown(t.rows[0], t.rows[0].values[0]), "raw")).toBe("4,497,280,000,000");
    expect(formatTableCell(t, 0, 0, shown(t.rows[0], t.rows[0].values[0]), "bil")).toBe("4,497.3");
    expect(formatTableCell(t, 1, 0, shown(t.rows[1], t.rows[1].values[0]), "bil")).toBe("(120.5)");
    expect(formatTableCell(t, 1, 1, shown(t.rows[1], t.rows[1].values[1]), "bil")).toBe("—");
    // EPS 행은 bil 모드에서도 0.0으로 바뀌지 않고 원본 수치 유지
    expect(formatTableCell(t, 2, 0, shown(t.rows[2], t.rows[2].values[0]), "bil")).toBe("1,449");

    // 편집 시 원본 복원 배수: 금액 셀 1e-9, EPS 셀 1, raw 모드 1
    expect(cellFactor(t, 0, 0, "bil")).toBe(1e-9);
    expect(cellFactor(t, 0, 0, "eok")).toBe(1e-8);
    expect(formatTableCell(t, 0, 0, t.rows[0].values[0], "eok")).toBe("44,972.8");
    expect(formatTableCell(t, 2, 0, t.rows[2].values[0], "eok")).toBe("1,449");
    expect(cellFactor(t, 2, 0, "bil")).toBe(1);
    expect(cellFactor(t, 0, 0, "raw")).toBe(1);
  });

  it("혼합 단위 주석 표(units 미전달)의 발행 보통주식 수 · 내용연수 · 외화 그룹 행은 원화로 환산하지 않는다", () => {
    const t = toSourceTable({
      tableId: "20260318000001:D822100",
      rceptNo: "20260318000001",
      company: "SKT",
      title: "자본금 주석",
      noteNo: "20",
      basis: "연결",
      period: "2025-12-31",
      unit: "원",
      cols: ["당기말"],
      raw: [],
      rows: [
        makeRow(0, "자본금", [30_493_000_000], { conceptId: "ifrs-full_IssuedCapital" }),
        makeRow(1, "발행 보통주식 수", [218_833_144], { conceptId: "ifrs-full_NumberOfOrdinarySharesIssued" }),
        makeRow(2, "가중평균유통보통주식수", [214_790_053]),
        makeRow(3, "건물 내용연수", [40], { conceptId: "ifrs-full_UsefulLifeMeasuredAsPeriodOfTimePropertyPlantAndEquipment" }),
        makeRow(4, "차입금", [500_000_000], { grp: "외화차입금 (USD)", path: "차입금 > 외화차입금 (USD)" }),
      ],
    });

    // 금액 행은 십억원 환산
    expect(formatTableCell(t, 0, 0, t.rows[0].values[0], "bil")).toBe("30.5");
    expect(formatRawCell(t, 1, t.raw[1][1], "bil")).toBe("30.5");
    expect(cellFactor(t, 0, 0, "bil")).toBe(1e-9);

    // 발행 보통주식 수 (218,833,144주): 원본 창 · 카드 모두 0.2십억원이 아니라 원본 값 유지, 편집 배수도 1
    expect(formatTableCell(t, 1, 0, t.rows[1].values[0], "bil")).toBe("218,833,144");
    expect(formatRawCell(t, 2, t.raw[2][1], "bil")).toBe("218,833,144");
    expect(cellFactor(t, 1, 0, "bil")).toBe(1);

    // 주식수 · 내용연수 · 외화 그룹 행 모두 미환산
    expect(formatTableCell(t, 2, 0, t.rows[2].values[0], "bil")).toBe("214,790,053");
    expect(formatRawCell(t, 3, t.raw[3][1], "bil")).toBe("214,790,053");
    expect(formatTableCell(t, 3, 0, t.rows[3].values[0], "bil")).toBe("40");
    expect(formatRawCell(t, 4, t.raw[4][1], "bil")).toBe("40");
    expect(formatTableCell(t, 4, 0, t.rows[4].values[0], "bil")).toBe("500,000,000");
    expect(formatRawCell(t, 5, t.raw[5][1], "bil")).toBe("500,000,000");
    expect(cellFactor(t, 2, 0, "bil")).toBe(1);
    expect(cellFactor(t, 3, 0, "bil")).toBe(1);
    expect(cellFactor(t, 4, 0, "bil")).toBe(1);
  });
});

describe("공시 원본 창(SourceOverlay) 셀 포맷", () => {
  it("XBRL 폴백 raw 표에서 금액 셀은 rows 숫자로 환산하고 음수·빈 칸·negated를 표 카드와 맞춘다", () => {
    const t = toSourceTable({
      tableId: "20260318000001:D320000",
      rceptNo: "20260318000001",
      company: "SKT",
      title: "손익계산서, 성격별 분류",
      noteNo: null,
      basis: "연결",
      period: "2025-12-31",
      unit: "원",
      cols: ["당기", "전기"],
      colPeriods: [
        { type: "duration", start: "2025-01-01", end: "2025-12-31" },
        { type: "duration", start: "2024-01-01", end: "2024-12-31" },
      ],
      raw: [],
      rows: [
        makeRow(0, "영업수익", [4_497_280_000_000, -1_250_000_000]),
        makeRow(1, "감가상각비", [300_000_000_000, null], { negated: true }),
        makeRow(2, "기본주당이익(손실)", [1449, 1543], { conceptId: "ifrs-full_BasicEarningsLossPerShare" }),
      ],
    });

    const rawSnapshot = JSON.stringify(t.raw);
    const valuesSnapshot = JSON.stringify(t.rows.map((r) => r.values));

    // 헤더 행: 좌측 빈 셀은 "계정명", 나머지 헤더와 라벨 열은 그대로
    expect(formatRawCell(t, 0, t.raw[0][0], "raw")).toBe("계정명");
    expect(formatRawCell(t, 0, t.raw[0][0], "bil")).toBe("계정명");
    expect(formatRawCell(t, 0, t.raw[0][1], "bil")).toBe("2025");
    expect(formatRawCell(t, 1, t.raw[1][0], "bil")).toBe("영업수익");

    // 금액 셀: raw 모드에서도 음수 (값) · 빈 칸 — 규칙 통일
    expect(formatRawCell(t, 1, t.raw[1][1], "raw")).toBe("4,497,280,000,000");
    expect(formatRawCell(t, 1, t.raw[1][2], "raw")).toBe("(1,250,000,000)");
    expect(formatRawCell(t, 2, t.raw[2][1], "raw")).toBe("(300,000,000,000)");
    expect(formatRawCell(t, 2, t.raw[2][2], "raw")).toBe("—");

    // 금액 셀: bil 모드 십억원 환산
    expect(formatRawCell(t, 1, t.raw[1][1], "bil")).toBe("4,497.3");
    expect(formatRawCell(t, 1, t.raw[1][2], "bil")).toBe("(1.3)");
    expect(formatRawCell(t, 2, t.raw[2][1], "bil")).toBe("(300.0)");
    expect(formatRawCell(t, 2, t.raw[2][2], "bil")).toBe("—");

    // 비금액 EPS 행은 그대로 유지
    expect(formatRawCell(t, 3, t.raw[3][1], "bil")).toBe("1,449");
    expect(formatRawCell(t, 3, t.raw[3][2], "bil")).toBe("1,543");

    // 원본 표(t.raw, t.rows.values)는 절대 변경되지 않음 (캔버스에 올리기 · 카드에 반영 원본 보존)
    expect(JSON.stringify(t.raw)).toBe(rawSnapshot);
    expect(JSON.stringify(t.rows.map((r) => r.values))).toBe(valuesSnapshot);
  });

  it("라벨 열 · % · 비금액 · 연도 · 주석 · 병합 셀은 환산하지 않고 그대로 둔다", () => {
    const t = makeTable({
      unit: "백만원",
      header_rows: 1,
      label_cols: 1,
      cols: ["주석", "연도", "당기", "증감률 (%)", "직원수 / 전체"],
      rows: [
        makeRow(0, "영업수익", [12, 2025, 4_497_280, 15.2, 4271]),
        makeRow(1, "연결에 포함된 회사 수", [null, 2025, 42, null, null]),
        makeRow(2, "비고 행", [null, null, 1000, null, null]),
      ],
      raw: [
        [
          ["th", "구분", 1, 1, 0],
          ["th", "주석", 1, 1, 1],
          ["th", "연도", 1, 1, 2],
          ["th", "당기", 1, 1, 3],
          ["th", "증감률 (%)", 1, 1, 4],
          ["th", "직원수 / 전체", 1, 1, 5],
        ],
        [
          ["td", "영업수익", 1, 1, 0],
          ["td", "12", 1, 1, 1],
          ["td", "2025", 1, 1, 2],
          ["td", "4,497,280", 1, 1, 3],
          ["td", "15.2%", 1, 1, 4],
          ["td", "4,271", 1, 1, 5],
        ],
        [
          ["td", "연결에 포함된 회사 수", 1, 1, 0],
          ["td", "주석 3", 1, 1, 1],
          ["td", "2025년", 1, 1, 2],
          ["td", "42", 1, 1, 3],
          ["td", "해당없음", 1, 1, 4],
          ["td", "", 1, 1, 5],
        ],
        [
          ["td", "비고 행", 1, 1, 0],
          ["td", "4,415㎡", 1, 2, 1],
          ["td", "1,000", 1, 1, 3],
          ["td", "12, 15", 1, 1, 4],
          ["td", "-", 1, 1, 5],
        ],
      ],
    });

    // 1행: 당기 금액 셀만 환산, 나머지(라벨·주석·연도·%·직원수)는 그대로
    expect(formatRawCell(t, 1, t.raw[1][0], "bil")).toBe("영업수익");
    expect(formatRawCell(t, 1, t.raw[1][1], "bil")).toBe("12");
    expect(formatRawCell(t, 1, t.raw[1][2], "bil")).toBe("2025");
    expect(formatRawCell(t, 1, t.raw[1][3], "bil")).toBe("4,497.3");
    expect(formatRawCell(t, 1, t.raw[1][4], "bil")).toBe("15.2%");
    expect(formatRawCell(t, 1, t.raw[1][5], "bil")).toBe("4,271");

    // 2행: 비금액 서식 행 · 텍스트 셀 보존, 빈 셀은 "—"
    expect(formatRawCell(t, 2, t.raw[2][1], "bil")).toBe("주석 3");
    expect(formatRawCell(t, 2, t.raw[2][2], "bil")).toBe("2025년");
    expect(formatRawCell(t, 2, t.raw[2][3], "bil")).toBe("42");
    expect(formatRawCell(t, 2, t.raw[2][4], "bil")).toBe("해당없음");
    expect(formatRawCell(t, 2, t.raw[2][5], "bil")).toBe("—");

    // 3행: 병합 셀(cs=2) · 복수 주석 텍스트("12, 15") 보존, 대시("-")는 "—"
    expect(formatRawCell(t, 3, t.raw[3][1], "bil")).toBe("4,415㎡");
    expect(formatRawCell(t, 3, t.raw[3][2], "bil")).toBe("1.0");
    expect(formatRawCell(t, 3, t.raw[3][3], "bil")).toBe("12, 15");
    expect(formatRawCell(t, 3, t.raw[3][4], "bil")).toBe("—");
  });

  it("서버가 셀 단위(row.units)를 주면 표 단위 · 제목 추정보다 셀 단위를 우선한다(#353)", () => {
    const t = makeTable({
      unit: "원",
      cols: ["당기", "전기", "비고"],
      rows: [
        makeRow(0, "혼합 항목", [5_000_000_000, 2_500, 12.3], {
          units: ["원", "백만원", "%"],
        }),
        makeRow(1, "비금액 셀", [1449, 42, null], {
          units: ["원/shares", null, null],
        }),
      ],
      raw: [
        [["th", "구분", 1, 1, 0], ["th", "당기", 1, 1, 1], ["th", "전기", 1, 1, 2], ["th", "비고", 1, 1, 3]],
        [["td", "혼합 항목", 1, 1, 0], ["td", "5,000,000,000", 1, 1, 1], ["td", "2,500", 1, 1, 2], ["td", "12.3", 1, 1, 3]],
        [["td", "비금액 셀", 1, 1, 0], ["td", "1,449", 1, 1, 1], ["td", "42", 1, 1, 2], ["td", "", 1, 1, 3]],
      ],
    });

    expect(cellCurrencyUnit(t, 0, 0)).toBe("원");
    expect(cellCurrencyUnit(t, 0, 1)).toBe("백만원");
    expect(cellCurrencyUnit(t, 0, 2)).toBeNull();
    expect(cellCurrencyUnit(t, 1, 0)).toBeNull();
    expect(cellCurrencyUnit(t, 1, 1)).toBeNull();

    expect(formatRawCell(t, 1, t.raw[1][1], "bil")).toBe("5.0");
    expect(formatRawCell(t, 1, t.raw[1][2], "bil")).toBe("2.5");
    expect(formatRawCell(t, 1, t.raw[1][3], "bil")).toBe("12.3");
    expect(formatRawCell(t, 2, t.raw[2][1], "bil")).toBe("1,449");
    expect(formatRawCell(t, 2, t.raw[2][2], "bil")).toBe("42");
    expect(formatRawCell(t, 2, t.raw[2][3], "bil")).toBe("—");
  });
});
