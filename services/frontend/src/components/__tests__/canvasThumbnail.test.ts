// 홈 화면 캔버스 축소 썸네일 레이아웃 · 비율 · 연결선 계산 테스트(#242).
import { describe, expect, it } from "vitest";
import {
  buildCanvasPreview,
  buildCompareSummary,
  computeThumbnailLayout,
  estimateCardSize,
  previewSrcOf,
  type CanvasPreview,
  type PreviewCard,
} from "../canvasThumbnail";
import type { SourceTable } from "../../api";
import { panelEvidenceSources } from "../../local/dashboard";
import type { Card, Link } from "../../stores/canvas";

describe("canvasThumbnail", () => {
  it("빈 미리보기나 카드가 없으면 null을 돌려준다", () => {
    expect(computeThumbnailLayout(null)).toBeNull();
    expect(computeThumbnailLayout(undefined)).toBeNull();
    expect(computeThumbnailLayout({ cards: [], links: [] })).toBeNull();
  });

  it("단일 카드여도 최소 뷰포트 크기(1120x700)로 중앙 정렬해 과도한 확대를 막는다", () => {
    const preview: CanvasPreview = {
      cards: [{ id: "m1", kind: "memo", x: 100, y: 50, textLen: 12 }],
      links: [],
    };
    const layout = computeThumbnailLayout(preview)!;
    expect(layout.boxW).toBeGreaterThanOrEqual(1120);
    expect(layout.boxH).toBeGreaterThanOrEqual(700);
    expect(layout.strokeScale).toBe(1);
    const card = layout.cards[0];
    expect(card.x).toBeGreaterThan(layout.boxX);
    expect(card.y).toBeGreaterThan(layout.boxY);
    expect(card.x + card.w).toBeLessThan(layout.boxX + layout.boxW);
    expect(card.y + card.h).toBeLessThan(layout.boxY + layout.boxH);
  });

  it("음수 좌표와 넓게 퍼진 다수 카드도 패딩을 포함해 viewBox 안에 모두 들어온다", () => {
    const preview: CanvasPreview = {
      cards: [
        { id: "t1", kind: "table", x: -800, y: -400, rowCount: 10 },
        { id: "d1", kind: "dash", x: 2400, y: 1200 },
        { id: "c1", kind: "chart", x: 900, y: 300, sources: ["t1"] },
      ],
      links: [{ id: "l1", source: "c1", target: "d1", hasMemo: true }],
    };
    const layout = computeThumbnailLayout(preview)!;
    for (const c of layout.cards) {
      expect(c.x).toBeGreaterThanOrEqual(layout.boxX + 80);
      expect(c.y).toBeGreaterThanOrEqual(layout.boxY + 80);
      expect(c.x + c.w).toBeLessThanOrEqual(layout.boxX + layout.boxW - 80);
      expect(c.y + c.h).toBeLessThanOrEqual(layout.boxY + layout.boxH - 80);
    }
    expect(layout.strokeScale).toBeGreaterThan(1);
    expect(layout.edges.map((e) => e.kind)).toEqual(["src", "link"]);
    expect(layout.edges[1].hasMemo).toBe(true);
  });

  it("카드 종류별 크기와 성격색을 구분하고, 없는 카드를 가리키는 연결선은 무시한다", () => {
    expect(estimateCardSize({ id: "1", kind: "memo", x: 0, y: 0, textLen: 10 }).w).toBeLessThan(
      estimateCardSize({ id: "2", kind: "doc", x: 0, y: 0 }).w,
    );
    expect(estimateCardSize({ id: "2", kind: "doc", x: 0, y: 0 }).w).toBeLessThan(
      estimateCardSize({ id: "3", kind: "dash", x: 0, y: 0 }).w,
    );
    expect(previewSrcOf({ id: "1", kind: "table", x: 0, y: 0 })).toBe("dart");
    expect(previewSrcOf({ id: "2", kind: "doc", x: 0, y: 0, docKind: "ar" })).toBe("ir");
    expect(previewSrcOf({ id: "3", kind: "doc", x: 0, y: 0, docKind: "news" })).toBe("news");
    expect(previewSrcOf({ id: "4", kind: "doc", x: 0, y: 0, docKind: "internal" })).toBe("internal");
    expect(previewSrcOf({ id: "5", kind: "memo", x: 0, y: 0 })).toBe("memo");
    expect(previewSrcOf({ id: "6", kind: "chart", x: 0, y: 0 })).toBe("viz");

    const layout = computeThumbnailLayout({
      cards: [{ id: "a", kind: "table", x: 500, y: 0 }, { id: "b", kind: "doc", x: 0, y: 0 }],
      links: [
        { id: "ok", source: "a", target: "b" },
        { id: "dangling", source: "a", target: "missing" },
      ],
    })!;
    expect(layout.edges).toHaveLength(1);
    // 오른쪽 카드(a) → 왼쪽 카드(b) 연결이므로 a의 왼쪽 변(x=500)에서 시작
    expect(layout.edges[0].path.startsWith("M 500 ")).toBe(true);
  });

  it("buildCanvasPreview가 실제 카드 렌더링용 데이터와 문서 정보를 미리보기로 뽑는다", () => {
    const cards: Card[] = [
      { id: "t1", kind: "table", tableId: "tbl1", rows: [0, 1, 2], cols: [0], vcol: 0, edits: {}, sort: null, checked: false, x: 10, y: 20, memo: "확인" },
      { id: "d1", kind: "doc", docId: "doc1", x: 500, y: 20 },
      { id: "m1", kind: "memo", author: "이재무", text: "메모 본문", x: 900, y: 40 },
    ];
    const links: Link[] = [{ id: "l1", source: "t1", target: "d1", memo: "근거 연결" }];
    const newsDoc = {
      id: "doc1", kind: "news" as const, company: "SKT", title: "기사 제목", publisher: "매체",
      date: "2026-04-01", summary: "요약", figures: [], url: "", tags: [],
    };

    const preview = buildCanvasPreview(cards, links, (id) => (id === "doc1" ? newsDoc : undefined), "2026-11-30T10:00:00");
    expect(preview).toEqual({
      updatedAt: "2026-11-30T10:00:00",
      cards: [
        { id: "t1", kind: "table", x: 10, y: 20, memo: "확인", hasMemo: true, tableId: "tbl1", rows: [0, 1, 2], cols: [0], vcol: 0, edits: {}, rowCount: 3 },
        { id: "d1", kind: "doc", x: 500, y: 20, memo: undefined, hasMemo: false, docId: "doc1", docKind: "news", doc: newsDoc },
        { id: "m1", kind: "memo", x: 900, y: 40, memo: undefined, hasMemo: false, author: "이재무", text: "메모 본문", textLen: 5 },
      ],
      links: [{ id: "l1", source: "t1", target: "d1", hasMemo: true }],
    });
  });

  it("대시보드 산출 근거 표 링크(출처 일치·무메모)는 점선(src)으로, 비출처·메모 링크는 실선(link)으로 분류한다", () => {
    const evTableId = panelEvidenceSources("pl_rev").tables[0]?.tableId;
    expect(evTableId).toBeTruthy();
    const preview: CanvasPreview = {
      cards: [
        { id: "dash1", kind: "dash", panel: "pl_rev", x: 600, y: 100 },
        { id: "t-ev", kind: "table", tableId: evTableId, x: 100, y: 100 },
        { id: "t-memo", kind: "table", tableId: evTableId, x: 100, y: 340 },
        { id: "t-other", kind: "table", tableId: "OTHER_TABLE:D999999", x: 100, y: 580 },
      ],
      links: [
        { id: "l-ev", source: "dash1", target: "t-ev", hasMemo: false },
        { id: "l-memo", source: "t-memo", target: "dash1", hasMemo: true },
        { id: "l-other", source: "t-other", target: "dash1", hasMemo: false },
      ],
    };
    const layout = computeThumbnailLayout(preview)!;
    expect(layout.edges.find((e) => e.id === "src-l-ev")?.kind).toBe("src");
    expect(layout.edges.find((e) => e.id === "lnk-l-memo")?.kind).toBe("link");
    expect(layout.edges.find((e) => e.id === "lnk-l-other")?.kind).toBe("link");
  });

  it("buildCompareSummary는 negated 행이 섞여도 원본 값(편집값 포함)을 그대로 사용한다(#421)", () => {
    const mkTable = (id: string, company: string, rows: { label: string; value: number; negated?: boolean }[]): SourceTable => ({
      table_id: id, rcept_no: "20260318000001", company, title: "유형자산", note_no: "15-1",
      basis: "연결", period: "2025", unit: "억원", caption: [], header_rows: 1, label_cols: 1,
      cols: ["2025"], raw: [],
      rows: rows.map((row, r) => ({
        r, label: row.label, path: "", grp: "", depth: 0, notes: [], values: [row.value], acodes: [null], negated: row.negated,
      })),
    });
    const tables: Record<string, SourceTable> = {
      "SKT:D822100": mkTable("SKT:D822100", "SKT", [
        { label: "감가상각비", value: 200, negated: true },
        { label: "건물", value: 100, negated: true },
        { label: "토지", value: 50, negated: true },
      ]),
      "KT:D822100": mkTable("KT:D822100", "KT", [
        { label: "감가상각비", value: 150, negated: false },
        { label: "건물", value: 60, negated: true },
        { label: "토지", value: 40, negated: false },
      ]),
    };
    const cards: PreviewCard[] = [
      // edits는 원본 부호로 저장된다(건물 100 → 120, 토지 50 → null)
      { id: "t1", kind: "table", x: 0, y: 0, tableId: "SKT:D822100", rows: [0, 1, 2], cols: [0], vcol: 0, edits: { "1,0": 120, "2,0": null } },
      { id: "t2", kind: "table", x: 300, y: 0, tableId: "KT:D822100", rows: [0, 1, 2], cols: [0], vcol: 0, edits: {} },
    ];

    const summary = buildCompareSummary(["t1", "t2"], cards, (id) => tables[id] ?? null);
    expect(summary.companies).toEqual(["SKT", "KT"]);
    expect(summary.lines).toEqual([
      { label: "감가상각비", values: [20, 15] },
      { label: "건물", values: [12, 6] },
      { label: "토지", values: [null, 4] },
    ]);
    expect(summary.maxAbs).toBe(20);
  });
});
