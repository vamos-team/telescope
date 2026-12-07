-- 가입 거절·회원 강퇴(#515). 거절·강퇴는 행을 지우지 않고 상태만 바꾼다(작성자 이름 유지). 규약은 docs/backend/auth.md 7장
-- users는 V17에서 auth 스키마로 옮겼다(Flyway 기본 스키마는 app이라 스키마를 붙인다).
ALTER TABLE auth.users DROP CONSTRAINT ck_users_status;
ALTER TABLE auth.users ADD CONSTRAINT ck_users_status CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED', 'REMOVED'));
