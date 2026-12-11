-- 회사 업종(#917). 관리자가 정해진 목록(research Industry)에서 고른다. 지금 4곳은 통신
ALTER TABLE company ADD COLUMN industry VARCHAR(30) NOT NULL DEFAULT 'TELECOM';
-- 새 행은 서비스가 값을 정한다. 기본값을 남기면 빠뜨린 값이 통신으로 숨어 들어가므로 지운다
ALTER TABLE company ALTER COLUMN industry DROP DEFAULT;
