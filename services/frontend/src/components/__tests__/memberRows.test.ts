// 회원 관리 재신청 표시(#536): 거절 · 강퇴 뒤 다시 신청한 승인 대기 회원만 `재신청`으로 보고, 승인 전에 한 번 묻는다.
import { expect, it } from "vitest";
import type { Member } from "../../sync/http";
import { approveConfirm, formatJoined, inheritsOldData, isReapplied, reappliedHint, sortByApplied } from "../memberRows";

const base: Member = { id: 9, employeeNo: "E3001", name: "대기", dept: null, job: null, role: "USER", status: "PENDING",
  createdAt: "2026-11-30T14:05:00", reappliedAt: null, removedAt: null };

it("승인 대기이고 재신청 시각이 있을 때만 재신청이다", () => {
  expect(isReapplied({ ...base, reappliedAt: "2026-12-07T18:48:56.857086" })).toBe(true);
  expect(isReapplied(base)).toBe(false);                                   // 처음 가입
  expect(isReapplied({ ...base, reappliedAt: undefined })).toBe(false);    // 필드가 없는 예전 서버 응답
  // 재신청 시각은 승인 뒤에도 남지만, 승인된 회원은 재신청으로 표시하지 않는다
  expect(isReapplied({ ...base, status: "APPROVED", reappliedAt: "2026-12-07T18:48:56" })).toBe(false);
});

it("강퇴 후 재신청만 예전 기록을 이어받는다고 승인 전에 묻고, 거절 후 재신청 · 처음 가입은 묻지 않는다", () => {
  const removed = { ...base, reappliedAt: "2026-12-07T18:48:56", removedAt: "2026-12-01T03:00:00Z" };
  const rejected = { ...base, reappliedAt: "2026-12-07T18:48:56" };

  expect(inheritsOldData(removed)).toBe(true);
  expect(approveConfirm(removed)).toContain("대기(E3001)");
  expect(approveConfirm(removed)).toContain("예전에 만든 페이지와 공유를 그대로 이어받습니다");
  expect(reappliedHint(removed)).toContain("강퇴된 뒤");

  expect(inheritsOldData(rejected)).toBe(false);
  expect(approveConfirm(rejected)).toBeUndefined();
  expect(reappliedHint(rejected)).toContain("이어받을 예전 페이지는 없습니다");
  expect(approveConfirm({ ...rejected, removedAt: undefined })).toBeUndefined();  // 필드가 없는 예전 서버 응답

  expect(approveConfirm(base)).toBeUndefined();
  // 강퇴 시각은 승인 뒤에도 남지만, 승인된 회원은 승인 대기가 아니므로 묻지 않는다
  expect(inheritsOldData({ ...removed, status: "APPROVED" })).toBe(false);
});

it("승인 대기는 최근 신청순: 오래전에 가입했다가 재신청한 회원은 재신청 시각으로 올라온다", () => {
  const oldReapplied = { ...base, id: 1, createdAt: "2026-10-01T09:00:00", reappliedAt: "2026-12-07T18:48:56.857086" };
  const newSignup = { ...base, id: 20, createdAt: "2026-12-05T10:00:00" };
  const olderSignup = { ...base, id: 15, createdAt: "2026-12-01T10:00:00" };
  const sameTime = { ...base, id: 21, createdAt: "2026-12-05T10:00:00" };

  const sorted = sortByApplied([sameTime, newSignup, olderSignup, oldReapplied]);  // 서버 순서(id 내림차순)

  expect(sorted.map((m) => m.id)).toEqual([1, 21, 20, 15]);  // 같은 시각이면 id 내림차순
});

it("가입 · 재신청 시각은 분까지 점 형식으로 보인다(마이크로초 포함 값도 같다)", () => {
  expect(formatJoined("2026-11-30T14:05:00")).toBe("2026.11.30 14:05");
  expect(formatJoined("2026-12-07T18:48:56.857086")).toBe("2026.12.07 18:48");
});
