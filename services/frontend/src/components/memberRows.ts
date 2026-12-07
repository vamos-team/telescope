// 회원 관리(C01) 줄 표시 규칙. 재신청 표시(#536)는 backend api-spec 3.6 `reappliedAt`을 따른다.
import type { Member } from "../sync/http";

/** 가입 · 재신청 시각(서버는 시간대 표기 없는 한국 시간) → 2026.11.30 14:05 */
export const formatJoined = (t: string) => t.slice(0, 16).replace(/-/g, ".").replace("T", " ");

/**
 * 거절 · 강퇴 뒤 같은 사번으로 다시 신청해 승인을 기다리는 회원인지.
 * `reappliedAt`은 승인 뒤에도 남으므로 승인 대기일 때만 재신청으로 본다. 필드가 없는 예전 서버 응답은 처음 가입으로 본다.
 */
export const isReapplied = (m: Member) => m.status === "PENDING" && !!m.reappliedAt;

/**
 * 승인하면 예전에 만든 페이지 · 공유를 이어받는 재신청인지(#536 리뷰). 승인된 적이 있다가 강퇴된 사번만 해당한다.
 * 강퇴 시각(`removedAt`)은 재신청 · 승인 뒤에도 남는다. 거절만 됐던 사번은 값이 없고 이어받을 것도 없다.
 * V26 전에 강퇴된 회원도 값이 없어 거절 후 재신청처럼 보인다(서버에 남은 기록이 없음).
 */
export const inheritsOldData = (m: Member) => isReapplied(m) && !!m.removedAt;

/** 재신청 표시에 붙이는 설명. 강퇴 후 재신청이면 예전 기록을 이어받는다고, 거절 후 재신청이면 이어받을 것이 없다고 알린다 */
export function reappliedHint(m: Member): string {
  return inheritsOldData(m)
    ? "강퇴된 뒤 같은 사번으로 다시 신청했습니다. 승인하면 예전에 만든 페이지와 공유를 그대로 이어받습니다."
    : "가입이 거절된 뒤 같은 사번으로 다시 신청했습니다. 이어받을 예전 페이지는 없습니다.";
}

/** 승인 전 확인 문구. 예전 기록을 이어받는 강퇴 후 재신청만 묻고, 처음 가입 · 거절 후 재신청은 바로 승인한다 */
export function approveConfirm(m: Member): string | undefined {
  if (!inheritsOldData(m)) return undefined;
  return `${m.name}(${m.employeeNo}) 님은 강퇴된 뒤 다시 신청했습니다. 승인하면 예전에 만든 페이지와 공유를 그대로 이어받습니다. 승인할까요?`;
}

/** 신청 시각: 재신청했으면 재신청 시각, 아니면 가입 시각(둘 다 시간대 표기 없는 같은 형식이라 문자열로 견준다) */
const appliedAt = (m: Member) => (isReapplied(m) ? m.reappliedAt! : m.createdAt);

/**
 * 승인 대기 탭 정렬: 최근 신청순. 서버 목록은 가입순(id 내림차순)이라 오래전에 가입했다가 재신청한 회원이
 * 아래쪽에 묻히므로, 화면에서 재신청 시각을 신청 시각으로 보고 다시 정렬한다(#536 리뷰). 같으면 id 내림차순
 */
export const sortByApplied = (list: Member[]) =>
  [...list].sort((a, b) => appliedAt(b).localeCompare(appliedAt(a)) || b.id - a.id);
