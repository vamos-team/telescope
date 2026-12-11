// 대상 회사(C04, #903) 입력 규칙: 보내기 전 확인, 바뀐 칸만 보내기, 켜고 끄기 확인 문구
import { describe, expect, it } from "vitest";
import type { AdminCompany } from "../../sync/http";
import { SyncError } from "../../sync/outbox";
import viewSource from "../CompaniesView.vue?raw";
import { ADD_CHECK, companyMessage, formError, toForm, toggleConfirm, toNewCompany, toPatch } from "../companyRows";

const skt: AdminCompany = { corpCode: "00159023", shortName: "SKT", name: "SK텔레콤", stockCode: "017670", listed: true, aliases: ["sk텔레콤"],
  newsQueries: ["SK텔레콤"], enabled: true, displayOrder: 1, updatedAt: "2026-12-11T09:00:00", updatedBy: null };
const form = (x: object) => ({ ...toForm(skt), ...x });

describe("대상 회사 입력", () => {
  it("서버 형식 규칙을 보내기 전에 확인한다", () => {
    expect(formError(toForm(skt), true)).toBe("");
    expect(formError(form({ stockCode: "" }), true)).toBe("");
    expect(formError(toForm(), true)).toContain("고유번호");
    for (const shortName of ["", "S K", "a,b", "a:b", "A#1", "[A", "A]", "가".repeat(21)]) expect(formError(form({ shortName }), true)).toContain("짧은 이름");
    expect(formError(form({ name: "  " }), true)).toContain("정식 이름");
    expect(formError(form({ stockCode: "1767" }), true)).toContain("종목코드");
    expect(formError(form({ aliases: Array.from({ length: 21 }, (_, i) => `a${i}`).join("\n") }), true)).toContain("20개");
    expect(formError(form({ newsQueries: "가".repeat(51) }), true)).toContain("50자");
  });

  it("수정할 때는 바꿀 수 없는 고유번호 · 짧은 이름을 보지 않는다", () => {
    expect(formError(form({ shortName: "A#1" }), false)).toBe("");
    expect(formError(form({ shortName: "A#1", name: "" }), false)).toContain("정식 이름");
  });

  it("별칭 · 검색어는 한 줄에 하나씩 나누고 빈 줄과 중복을 뺀다", () => {
    expect(toNewCompany(form({ aliases: " 에스케이 \n\n에스케이\nsk, t " })).aliases).toEqual(["에스케이", "sk, t"]);
  });

  it("바뀐 칸만 보내고, 바뀐 것이 없으면 보내지 않는다", () => {
    expect(toPatch(skt, toForm(skt))).toBeNull();
    expect(toPatch(skt, form({ name: "SKT㈜", stockCode: "" }))).toEqual({ name: "SKT㈜", stockCode: "" });
    expect(toPatch(skt, form({ aliases: "" }))).toEqual({ aliases: [] });
  });

  it("마지막 켜진 회사를 끌 때는 적재를 못 한다고 알리고, 다시 켤 때는 적재 시간 · CPU를 알린다", () => {
    const off = { ...skt, corpCode: "00190321", shortName: "KT", enabled: false };
    expect(toggleConfirm(skt, [skt, off])).toContain("적재를 시작할 수 없습니다");
    expect(toggleConfirm(skt, [skt, off])).not.toContain("목록에서도 사라집니다");
    expect(toggleConfirm(skt, [skt, { ...off, enabled: true }])).not.toContain("적재를 시작할 수 없습니다");
    expect(toggleConfirm(off, [skt, off])).toContain("CPU");
  });

  it("실패 문구: 권한 · 형식 오류 · 겹침", () => {
    expect(companyMessage(new SyncError(403, "A004", null, "x"))).toContain("관리자만");
    expect(companyMessage(new SyncError(400, "C001", null, "corpCode: DART 고유번호는 숫자 8자리입니다."))).toBe("DART 고유번호는 숫자 8자리입니다.");
    expect(companyMessage(new SyncError(409, "C004", null, "이미 있는 DART 고유번호입니다: 00159023"))).toBe("이미 있는 DART 고유번호입니다: 00159023");
  });

  it("추가 창에는 확인 안내가 늘 보인다", () => {
    expect(ADD_CHECK).toContain("실행 상한(4시간)");
    expect(viewSource).toContain('<NoticeBanner v-if="!editing.target" tone="warn">{{ ADD_CHECK }}</NoticeBanner>');
  });
});
