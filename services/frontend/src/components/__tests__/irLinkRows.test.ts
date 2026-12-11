// 회사 분기 IR 링크(C04, #916) 입력 규칙: 보내기 전 확인, 바뀐 칸만 보내기, 분기 순서, 안내 문구
import { describe, expect, it } from "vitest";
import type { IrLink } from "../../sync/http";
import viewSource from "../CompanyIrLinks.vue?raw";
import { IR_GUIDE, IR_NEXT_SYNC, irDeleteConfirm, irFormError, putIrLink, toIrForm, toIrPatch, toNewIrLink } from "../irLinkRows";

const q3: IrLink = { fiscalPeriod: "2025Q3", url: "https://ir.example.com/3q.pdf", publishedDate: "2025-10-30", updatedAt: "2026-12-11T09:00:00", updatedBy: 1 };
const form = (x: object) => ({ ...toIrForm(q3), ...x });

describe("IR 링크 입력", () => {
  it("서버 형식 규칙을 보내기 전에 확인한다", () => {
    expect(irFormError(toIrForm(q3), true, [])).toBe("");
    expect(irFormError(form({ fiscalPeriod: " 2025q3 " }), true, [])).toBe("");
    for (const fiscalPeriod of ["", "2025", "2025Q5", "25Q3", "2025-3"]) expect(irFormError(form({ fiscalPeriod }), true, [])).toContain("분기");
    for (const url of ["", "ir.example.com/a.pdf", "ftp://a/b.pdf", "https://", "https:///a.pdf", "https://a b/c.pdf", "javascript:alert(1)"]) expect(irFormError(form({ url }), true, [])).toContain("PDF 주소");
    expect(irFormError(form({ url: `https://a.kr/${"x".repeat(2048)}` }), true, [])).toContain("2,048자");
    for (const publishedDate of ["", "20255-01-01"]) expect(irFormError(form({ publishedDate }), true, [])).toContain("발표일");
  });

  it("확장자가 없는 주소도 받는다(PDF인지는 수집기가 확인)", () => {
    expect(irFormError(form({ url: "https://ir.example.com/download?id=3" }), true, [])).toBe("");
  });

  it("이미 있는 분기는 추가할 때만 막는다", () => {
    expect(irFormError(form({ fiscalPeriod: "2025q3" }), true, [q3])).toContain("이미 있습니다");
    expect(irFormError(toIrForm(q3), false, [q3])).toBe("");
  });

  it("분기는 대문자로, 주소는 앞뒤 공백을 떼고 보낸다", () => {
    expect(toNewIrLink(form({ fiscalPeriod: "2025q3 ", url: ` ${q3.url} ` }))).toEqual({ fiscalPeriod: "2025Q3", url: q3.url, publishedDate: q3.publishedDate });
  });

  it("수정은 바뀐 칸만 보내고 분기는 보내지 않는다", () => {
    expect(toIrPatch(q3, toIrForm(q3))).toBeNull();
    expect(toIrPatch(q3, form({ publishedDate: "2025-10-31" }))).toEqual({ publishedDate: "2025-10-31" });
    expect(toIrPatch(q3, form({ fiscalPeriod: "2025Q4", url: "https://a.kr/b" }))).toEqual({ url: "https://a.kr/b" });
  });

  it("저장한 링크는 분기 순서 자리에 들어가고 같은 분기는 바뀐다", () => {
    const q1 = { ...q3, fiscalPeriod: "2025Q1" }, q4 = { ...q3, fiscalPeriod: "2024Q4" }, next = { ...q3, url: "https://a.kr/b" };
    expect(putIrLink([q1, q3], q4).map((l) => l.fiscalPeriod)).toEqual(["2024Q4", "2025Q1", "2025Q3"]);
    expect(putIrLink([q1, q3], next)).toEqual([q1, next]);
  });

  it("발표일과 다음 적재 안내가 늘 보이고, 지울 때 받은 자료는 남는다고 알린다", () => {
    expect(IR_GUIDE).toContain("기준 시점 필터");
    expect(IR_NEXT_SYNC).toContain("다음 예약 적재(03:00)");
    expect(viewSource).toContain('<NoticeBanner tone="info">{{ IR_GUIDE }} 넣은 링크는 {{ IR_NEXT_SYNC }}</NoticeBanner>');
    expect(irDeleteConfirm("SKT", q3)).toContain("이미 받은 자료는 남습니다");
  });
});
