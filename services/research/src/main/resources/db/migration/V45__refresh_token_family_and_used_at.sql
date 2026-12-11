-- 리프레시 토큰 재발급 유예와 재사용 감지(#920). 규약은 docs/backend/auth.md 9장
-- 쓴 토큰을 지우지 않고 used_at만 남긴다. 잠깐(기본 1분) 안에 다시 오면 응답을 못 받은 것으로 보고 받아 주고, 그 뒤에 오면 탈취로 본다.
-- family_id: 한 번의 로그인에서 재발급으로 이어진 토큰 묶음. 로그아웃 · 재사용 감지 때 묶음째 지운다.
-- 기본값은 이미 있는 행(행마다 다른 묶음)과, 배포 중 함께 도는 예전 auth가 넣는 행을 위한 것이다.
-- V44는 대상 회사(#902)가 쓴다. #902가 먼저 머지돼야 번호 순서가 맞는다.
ALTER TABLE auth.refresh_token
    ADD COLUMN family_id UUID        NOT NULL DEFAULT gen_random_uuid(),
    ADD COLUMN used_at   TIMESTAMPTZ;
CREATE INDEX ix_refresh_token_family ON auth.refresh_token (family_id);
