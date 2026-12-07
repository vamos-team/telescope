-- 강퇴 시각(#516). 강퇴 전에 받은 토큰은 다시 승인돼도 쓰지 못하게 토큰 발급 시각(iat)과 견준다. 규약은 docs/backend/auth.md 8장
-- 토큰의 iat(UTC 기준 초)와 바로 견주도록 시간대를 담는 TIMESTAMPTZ로 둔다. 강퇴된 적이 없으면 NULL이다.
-- 이 변경 전에 강퇴된 회원도 NULL이라 이 검사를 받지 않는다(토큰은 길어야 1시간 유효해 따로 채우지 않는다).
ALTER TABLE auth.users ADD COLUMN removed_at TIMESTAMPTZ;
