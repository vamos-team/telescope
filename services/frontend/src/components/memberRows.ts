// 회원 관리(C01) 줄 표시 규칙. 재신청 표시(#536)는 backend api-spec 3.6 `reappliedAt`을 따른다.
import type { Member } from "../sync/http";

/** 가입 · 재신청 시각(서버는 시간대 표기 없는 한국 시간) → 2026.11.30 14:05 */
export const formatJoined = (t: string) => t.slice(0, 16).replace(/-/g, ".").replace("T", " ");

/**
 * 거절 · 강퇴 뒤 같은 사번으로 다시 신청해 승인을 기다리는 회원인지.
 * `reappliedAt`은 승인 뒤에도 남으므로 승인 대기일 때만 재신청으로 본다. 필드가 없는 예전 서버 응답은 처음 가입으로 본다.
 */
export const isReapplied = (m: Member) => m.status === "PENDING" && !!m.reappliedAt;

/** 재신청 표시에 붙이는 설명. 승인하면 그 사번의 예전 기록을 이어받는다는 것을 알린다 */
export const REAPPLIED_HINT = "거절 · 강퇴된 뒤 같은 사번으로 다시 신청했습니다. 승인하면 예전에 만든 페이지와 공유를 그대로 이어받습니다.";

/** 승인 전 확인 문구. 재신청한 회원만 묻고, 처음 가입은 바로 승인한다 */
export function approveConfirm(m: Member): string | undefined {
  if (!isReapplied(m)) return undefined;
  return `${m.name}(${m.employeeNo}) 님은 거절 · 강퇴된 뒤 다시 신청했습니다. 승인하면 예전에 만든 페이지와 공유를 그대로 이어받습니다. 승인할까요?`;
}
