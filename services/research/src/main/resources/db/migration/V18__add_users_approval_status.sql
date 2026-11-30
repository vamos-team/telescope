-- 회원가입 관리자 승인(#228). 가입한 사용자는 관리자가 승인해야 로그인할 수 있다. 규약은 docs/backend/auth.md 7장
-- users는 V17에서 auth 스키마로 옮겼다(Flyway 기본 스키마는 app이라 스키마를 붙인다).
-- 이미 가입된 계정은 모두 승인된 것으로 채운다(결정 2026-11-30). 이후 행은 앱이 상태를 정해 넣으므로 기본값을 남기지 않는다.
ALTER TABLE auth.users ADD COLUMN status VARCHAR(20) NOT NULL DEFAULT 'APPROVED';
ALTER TABLE auth.users ALTER COLUMN status DROP DEFAULT;
ALTER TABLE auth.users ADD CONSTRAINT ck_users_status CHECK (status IN ('PENDING', 'APPROVED'));
