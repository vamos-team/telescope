// 회원 관리 재신청 표시(#536): 거절 · 강퇴 뒤 다시 신청한 승인 대기 회원만 `재신청`으로 보고, 승인 전에 한 번 묻는다.
import { expect, it } from "vitest";
import type { Member } from "../../sync/http";
import { approveConfirm, formatJoined, isReapplied } from "../memberRows";

const base: Member = { id: 9, employeeNo: "E3001", name: "대기", dept: null, job: null, role: "USER", status: "PENDING",
  createdAt: "2026-11-30T14:05:00", reappliedAt: null };

it("승인 대기이고 재신청 시각이 있을 때만 재신청이다", () => {
  expect(isReapplied({ ...base, reappliedAt: "2026-12-07T18:48:56.857086" })).toBe(true);
  expect(isReapplied(base)).toBe(false);                                   // 처음 가입
  expect(isReapplied({ ...base, reappliedAt: undefined })).toBe(false);    // 필드가 없는 예전 서버 응답
  // 재신청 시각은 승인 뒤에도 남지만, 승인된 회원은 재신청으로 표시하지 않는다
  expect(isReapplied({ ...base, status: "APPROVED", reappliedAt: "2026-12-07T18:48:56" })).toBe(false);
});

it("재신청한 회원은 승인 전에 예전 기록을 이어받는다고 묻고, 처음 가입은 묻지 않는다", () => {
  const question = approveConfirm({ ...base, reappliedAt: "2026-12-07T18:48:56" });
  expect(question).toContain("대기(E3001)");
  expect(question).toContain("예전에 만든 페이지와 공유를 그대로 이어받습니다");
  expect(approveConfirm(base)).toBeUndefined();
});

it("가입 · 재신청 시각은 분까지 점 형식으로 보인다(마이크로초 포함 값도 같다)", () => {
  expect(formatJoined("2026-11-30T14:05:00")).toBe("2026.11.30 14:05");
  expect(formatJoined("2026-12-07T18:48:56.857086")).toBe("2026.12.07 18:48");
});
