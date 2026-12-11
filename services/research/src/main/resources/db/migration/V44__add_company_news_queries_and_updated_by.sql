-- 대상 회사 관리(#902, docs/backend/company-master.md). 관리자가 회사를 추가·수정하므로 뉴스 검색어와 마지막 수정자를 둔다.
-- 뉴스 검색어: 수집기가 네이버 뉴스를 찾을 낱말(비면 정식 이름). 적재 요청에 실려 수집기로 간다
ALTER TABLE company ADD COLUMN news_queries JSONB NOT NULL DEFAULT '[]';
-- 마지막으로 바꾼 관리자(사용자는 auth 소관이라 외래 키 없음, V17). 마이그레이션이 넣은 행은 비어 있다
ALTER TABLE company ADD COLUMN updated_by BIGINT NULL;

-- 지금 4곳의 뉴스 검색어. 수집 설정(services/ingestion-worker/collectors/news_sources.json)의 queries와 같다
UPDATE company SET news_queries = '["SK텔레콤"]'   WHERE corp_code = '00159023';
UPDATE company SET news_queries = '["KT"]'         WHERE corp_code = '00190321';
UPDATE company SET news_queries = '["LG유플러스"]' WHERE corp_code = '00231363';
UPDATE company SET news_queries = '["SK브로드밴드"]' WHERE corp_code = '00243988';
