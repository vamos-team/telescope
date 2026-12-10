import { describe, expect, it } from "vitest";
import {
  buildDocToc,
  docSummary,
  docViewOnUpdate,
  initialDocView,
  extraUnitTables,
  isNumericCell,
  isXbrlTableId,
  parseDocCite,
  parseInline,
  parseReportBlocks,
  splitUnitTitle,
  summaryVersionLabel,
  tocPreview,
  unitDisplayLabel,
  visionBlock,
} from "../docReport";

describe("docReport 유틸", () => {
  it("DART '장 > 절' 제목을 분리하고 같은 장끼리 목차 그룹으로 묶는다", () => {
    expect(splitUnitTitle("I. 회사의 개요 > 1. 회사의 개요")).toEqual({
      chapter: "I. 회사의 개요",
      section: "1. 회사의 개요",
    });
    expect(splitUnitTitle("실적 하이라이트")).toEqual({
      chapter: "",
      section: "실적 하이라이트",
    });

    const groups = buildDocToc([
      { unitId: "s1", page: null, title: "I. 회사의 개요 > 1. 회사의 개요", preview: "" },
      { unitId: "s2", page: null, title: "I. 회사의 개요 > 2. 회사의 연혁", preview: "" },
      { unitId: "s3", page: null, title: "II. 사업의 내용 > 1. 사업의 개요", preview: "" },
    ]);
    expect(groups).toHaveLength(2);
    expect(groups[0].chapter).toBe("I. 회사의 개요");
    expect(groups[0].items.map((x) => x.title)).toEqual(["1. 회사의 개요", "2. 회사의 연혁"]);
    expect(groups[1].chapter).toBe("II. 사업의 내용");
    expect(groups[1].items[0].index).toBe(2);
  });

  it("IR 페이지 목록은 단일 그룹으로 묶고 접힘 목차 미리보기를 만든다", () => {
    const units = [
      { unitId: "p1", page: 1, title: "1Q26 실적 하이라이트", preview: "" },
      { unitId: "p2", page: 2, title: "연결 손익 요약", preview: "" },
      { unitId: "p3", page: 3, title: "AI 데이터센터 성장", preview: "" },
      { unitId: "p4", page: 4, title: "CapEx 가이던스", preview: "" },
      { unitId: "p5", page: 5, title: "주주환원 정책", preview: "" },
    ];
    const groups = buildDocToc(units);
    expect(groups).toHaveLength(1);
    expect(groups[0].chapter).toBe("");
    expect(groups[0].items).toHaveLength(5);

    const pv = tocPreview(units, 3);
    expect(pv.items).toEqual([
      { index: 0, unitId: "p1", badge: "p.1", title: "1Q26 실적 하이라이트" },
      { index: 1, unitId: "p2", badge: "p.2", title: "연결 손익 요약" },
      { index: 2, unitId: "p3", badge: "p.3", title: "AI 데이터센터 성장" },
    ]);
    expect(pv.rest).toBe(2);
    expect(unitDisplayLabel(units[0], 0)).toBe("p.1 · 1Q26 실적 하이라이트");
  });

  it("마크다운 헤딩 · 목록 · 인용 · 표 · 구분선 · 인라인 서식을 파싱한다", () => {
    const raw = [
      "## 1. 영업 실적",
      "매출액은 **전년 동기 대비 3.2%** 증가했습니다.",
      "- 무선 가입자 `5G` 비중 확대",
      "- AI 데이터센터 가동률 상승",
      "",
      "| 구분 | 1Q25 | 1Q26 |",
      "|---|---|---|",
      "| 매출액 | 4,400 | 4,540 |",
      "| 영업이익 | 490 | 520 |",
      "",
      "> 연결 기준 잠정 집계치입니다.",
      "---",
      "※ 외부 감사 전 수치로 변경될 수 있습니다.",
    ].join("\n");

    const blocks = parseReportBlocks(raw);
    expect(blocks).toEqual([
      { type: "heading", level: 2, text: "1. 영업 실적" },
      { type: "paragraph", text: "매출액은 **전년 동기 대비 3.2%** 증가했습니다." },
      {
        type: "list",
        ordered: false,
        items: [
          { marker: "•", text: "무선 가입자 `5G` 비중 확대" },
          { marker: "•", text: "AI 데이터센터 가동률 상승" },
        ],
      },
      {
        type: "mdtable",
        headers: ["구분", "1Q25", "1Q26"],
        rows: [
          ["매출액", "4,400", "4,540"],
          ["영업이익", "490", "520"],
        ],
      },
      { type: "callout", kind: "quote", label: "인용", text: "연결 기준 잠정 집계치입니다." },
      { type: "hr" },
      { type: "footnote", text: "※ 외부 감사 전 수치로 변경될 수 있습니다." },
    ]);

    expect(parseInline("매출은 **3.2%** (`5G`) *상승*")).toEqual([
      { type: "text", text: "매출은 " },
      { type: "bold", text: "3.2%" },
      { type: "text", text: " (" },
      { type: "code", text: "5G" },
      { type: "text", text: ") " },
      { type: "italic", text: "상승" },
    ]);
  });

  it("구분선 없는 일반 파이프 행은 표로 오배치하지 않고 안전한 텍스트로 유지하며 VLM 표·그림·차트를 파싱한다", () => {
    const raw = [
      "■ 주요 재무 요약",
      "항목 | 당기 | 전기",
      "매출액 | 200",
      "[VLM 판독, 확인 필요] [원문 표 ir:0159023:2026Q1#vb1-1] 1Q26 실적 요약",
      "[VLM 판독, 확인 필요] [그림 설명] 분기별 AI 매출 추이 막대 그래프",
      "[차트 안 글자] 2025 4.2조 / 2026E 4.5조",
    ].join("\n");

    const blocks = parseReportBlocks(raw);
    expect(blocks).toEqual([
      { type: "heading", level: 2, text: "주요 재무 요약" },
      { type: "paragraph", text: "항목 | 당기 | 전기" },
      { type: "paragraph", text: "매출액 | 200" },
      { type: "table", tableId: "ir:0159023:2026Q1#vb1-1", title: "1Q26 실적 요약", xbrl: false, vlm: true },
      { type: "callout", kind: "figure", label: "그림 설명 · 이미지에서 추출", text: "분기별 AI 매출 추이 막대 그래프" },
      { type: "callout", kind: "chart", label: "차트 텍스트", text: "2025 4.2조 / 2026E 4.5조" },
    ]);
    expect(isNumericCell("1,234.5")).toBe(true);
    expect(isNumericCell("-3.2%")).toBe(true);
    expect(isNumericCell("홍길동")).toBe(false);
  });

  it("이어지는 VLM 판독 문단은 한 묶음으로 합치고 표 · 본문에서 끊는다", () => {
    const v = (t: string) => `[VLM 판독, 확인 필요] ${t}`;
    const raw = [
      v("SK telecom"),
      v("Investor Briefing"),
      "",
      v("2026년 1분기 실적"),
      v("AI 데이터센터 · 유무선 통신 · AI 서비스"),
      "본문 문단입니다.",
      v("다음 판독"),
    ].join("\n");

    expect(parseReportBlocks(raw)).toEqual([
      { type: "vision", title: "SK telecom", subtitle: "Investor Briefing", lead: "", chips: ["2026년 1분기 실적", "AI 데이터센터 · 유무선 통신 · AI 서비스"], lines: [] },
      { type: "paragraph", text: "본문 문단입니다." },
      { type: "vision", title: "", subtitle: "", lead: "", chips: [], lines: ["다음 판독"] },
    ]);
  });

  it("VLM 판독 묶음은 앞 짧은 줄을 제목 · 부제로, 첫 긴 문장을 핵심 문장으로 둔다", () => {
    const v = (t: string) => `[VLM 판독, 확인 필요] ${t}`;
    const lead = "서비스 수익 지속 성장과 구조적 경쟁력 강화를 통한 수익성 제고";
    const raw = [
      v("Key Performance"),
      v("Q3 2026 Highlights"),
      v(lead),
      v("연결 서비스수익"),
      v("연결 영업이익"),
      v("[원문 표 ir:x#vb1-1] 연결 서비스수익"),
      v("[그림 설명] 누적 막대 차트"),
    ].join("\n");

    expect(parseReportBlocks(raw).slice(0, 2)).toEqual([
      { type: "vision", title: "Key Performance", subtitle: "Q3 2026 Highlights", lead, chips: [], lines: ["연결 서비스수익", "연결 영업이익"] },
      { type: "table", tableId: "ir:x#vb1-1", title: "연결 서비스수익", xbrl: false, vlm: true },
    ]);

    const many = Array.from({ length: 10 }, (_, n) => `항목 ${n + 1}`);
    expect(visionBlock(["Key Updates", "Q3 2026 Highlights", lead, ...many], false)).toEqual(
      { type: "vision", title: "Key Updates", subtitle: "Q3 2026 Highlights", lead, chips: [], lines: many },
    );
    expect(visionBlock([lead, "짧은 줄"], false)).toEqual(
      { type: "vision", title: "", subtitle: "", lead: "", chips: [], lines: [lead, "짧은 줄"] },
    );
  });

  it("원문 목록의 비연속 번호(①·③, 3.·4.) marker를 그대로 보존한다", () => {
    const raw = [
      "① 첫째 항목",
      "③ 셋째 항목",
      "",
      "3. 세 번째 정책",
      "4. 네 번째 정책",
    ].join("\n");

    const blocks = parseReportBlocks(raw);
    expect(blocks).toEqual([
      {
        type: "list",
        ordered: true,
        items: [
          { marker: "①", text: "첫째 항목" },
          { marker: "③", text: "셋째 항목" },
        ],
      },
      {
        type: "list",
        ordered: true,
        items: [
          { marker: "3.", text: "세 번째 정책" },
          { marker: "4.", text: "네 번째 정책" },
        ],
      },
    ]);
  });

  it("DART 적재기의 [공시 표 ID]와 IR [원문 표 ID]를 인식하고 tableIds 중복을 제거한다", () => {
    const raw = [
      "당기 연결 손익 개요입니다.",
      "[공시 표 20260318000532:D320000] 연결 손익계산서",
      "[원문 표 ir:0159023:2026Q1#t1] 부문별 매출",
      "영업이익이 전년 대비 개선되었습니다.",
    ].join("\n");

    const blocks = parseReportBlocks(raw);
    expect(blocks).toEqual([
      { type: "paragraph", text: "당기 연결 손익 개요입니다." },
      { type: "table", tableId: "20260318000532:D320000", title: "연결 손익계산서", xbrl: true, vlm: false },
      { type: "table", tableId: "ir:0159023:2026Q1#t1", title: "부문별 매출", xbrl: false, vlm: false },
      { type: "paragraph", text: "영업이익이 전년 대비 개선되었습니다." },
    ]);
    expect(isXbrlTableId("20260318000532:D320000")).toBe(true);
    expect(isXbrlTableId("ir:0159023:2026Q1#t1")).toBe(false);

    expect(extraUnitTables(["20260318000532:D320000", "ir:0159023:2026Q1#t1", "dart:20260318000532#t8"], blocks)).toEqual([
      { tableId: "dart:20260318000532#t8", xbrl: false },
    ]);
  });

  it("로마숫자 장 · 번호 절 · 짧은 독립 소제목 줄을 자동으로 제목 계층(level 1~3)으로 구분한다", () => {
    const raw = [
      "I. 회사의 개요",
      "1. 사업의 개요",
      "(1) 무선 통신 사업",
      "당사는 5G 가입자 확대와 AI 데이터센터 투자에 집중하고 있습니다.",
      "주요 실적 요약",
      "[원문 표 ir:0159023:2026Q1#t1] 연결 손익",
    ].join("\n");

    const blocks = parseReportBlocks(raw);
    expect(blocks).toEqual([
      { type: "heading", level: 1, text: "I. 회사의 개요" },
      { type: "heading", level: 2, text: "1. 사업의 개요" },
      { type: "heading", level: 3, text: "(1) 무선 통신 사업" },
      { type: "paragraph", text: "당사는 5G 가입자 확대와 AI 데이터센터 투자에 집중하고 있습니다." },
      { type: "heading", level: 3, text: "주요 실적 요약" },
      { type: "table", tableId: "ir:0159023:2026Q1#t1", title: "연결 손익", xbrl: false, vlm: false },
    ]);
  });

  it("단일 열 GFM 표와 본문 중간 로마숫자 제목을 정확히 분리한다", () => {
    const raw = [
      "| 항목 |",
      "|---|",
      "| **매출액** |",
      "",
      "매출 증가",
      "II. 사업의 내용",
      "사업 현황입니다.",
    ].join("\n");

    const blocks = parseReportBlocks(raw);
    expect(blocks).toEqual([
      { type: "mdtable", headers: ["항목"], rows: [["**매출액**"]] },
      { type: "paragraph", text: "매출 증가" },
      { type: "heading", level: 1, text: "II. 사업의 내용" },
      { type: "paragraph", text: "사업 현황입니다." },
    ]);
  });

  it("doc 근거 ID에서 문서 ID · 수치 번호 · 단위 ID를 해석한다", () => {
    expect(parseDocCite("[doc:41]")).toEqual({ docId: "41" });
    expect(parseDocCite("[doc:41#f2]")).toEqual({ docId: "41", figureIdx: 2 });
    expect(parseDocCite("doc:41#s12")).toEqual({ docId: "41", unitId: "s12" });
    expect(parseDocCite("doc:ir-skt-1q26#p3")).toEqual({ docId: "ir-skt-1q26", unitId: "p3" });
    expect(parseDocCite("20260318000532:D320000#r1c0")).toBeNull();
    expect(parseDocCite("doc:")).toBeNull();
  });
});

describe("문서 카드 요약 먼저 보기(#783)", () => {
  it("비었거나 제목과 같은 요약은 없는 것으로 본다", () => {
    expect(docSummary({ title: "분기보고서", summary: "  매출이 늘었다.\n이익이 줄었다. " })).toBe("매출이 늘었다.\n이익이 줄었다.");
    expect(docSummary({ title: "분기보고서", summary: "" })).toBe("");
    expect(docSummary({ title: "분기보고서", summary: null })).toBe("");
    expect(docSummary({ title: "분기보고서", summary: " 분기보고서 " })).toBe("");
    expect(docSummary(undefined)).toBe("");
  });

  it("요약이 있으면 요약부터, 없거나 근거 이동으로 열면 원문", () => {
    expect(initialDocView("요약")).toBe("summary");
    expect(initialDocView("")).toBe("original");
    expect(initialDocView("요약", "u3")).toBe("original");
  });

  it("같은 문서가 나중에 요약과 함께 들어오면 사용자가 고르지 않았을 때만 요약으로 바꾼다", () => {
    expect(docViewOnUpdate("original", "요약", undefined, false)).toBe("summary");
    expect(docViewOnUpdate("original", "요약", undefined, true)).toBe("original");
    expect(docViewOnUpdate("original", "요약", "u2", false)).toBe("original");
    expect(docViewOnUpdate("summary", "", undefined, false)).toBe("original");
  });

  it("요약 버전은 프롬프트 판만 보인다", () => {
    expect(summaryVersionLabel("dart-summary-1:gpt-6.1-terra")).toBe("dart-summary-1");
    expect(summaryVersionLabel("dart-summary-2")).toBe("dart-summary-2");
    expect(summaryVersionLabel(null)).toBe("");
    expect(summaryVersionLabel(undefined)).toBe("");
  });

  it("줄바꿈으로 나눈 요약 문장은 줄마다 문단이 된다", () => {
    const blocks = parseReportBlocks([
      "SK텔레콤의 2026년 1분기 연결 매출은 전년 동기보다 소폭 늘어난 4조 4천억원 수준이다.",
      "판매수수료가 늘면서 영업이익은 전년 동기 대비 12.9% 줄었고 감가상각비는 감소했다.",
      "AI 데이터센터 사업은 가동률을 높이며 매출이 전년 동기 대비 38% 성장했다.",
    ].join("\n"));
    expect(blocks.map((b) => b.type)).toEqual(["paragraph", "paragraph", "paragraph"]);
  });
});
