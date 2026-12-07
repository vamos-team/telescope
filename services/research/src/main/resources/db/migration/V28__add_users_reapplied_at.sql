-- 재신청 시각(#535). 거절·강퇴된 사번으로 다시 가입 신청한 마지막 시각이다. 관리자가 승인 대기 목록에서 재신청을 알아보게 한다.
-- created_at과 같은 TIMESTAMP(시간대 없음)로 둔다. 재신청한 적이 없으면 NULL이고, 이 변경 전의 재신청도 NULL이다.
ALTER TABLE auth.users ADD COLUMN reapplied_at TIMESTAMP;
