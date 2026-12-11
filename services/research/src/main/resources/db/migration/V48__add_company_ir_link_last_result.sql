-- IR 링크의 마지막 수집 결과(#945). 적재가 끝나면 수집기 결과(collected[*].ir.links, #915)로 링크마다 고친다.
-- 관리자 화면(#916)이 "다시 넣어 주세요"를 보여 줄 때 쓴다
ALTER TABLE company_ir_link ADD COLUMN url_set_at TIMESTAMP(6) NULL;              -- 지금 주소를 넣은 시각(새 주소 이전 결과는 무시)
ALTER TABLE company_ir_link ADD COLUMN last_status VARCHAR(10) NULL;            -- OK, FAILED. 아직 받아 보지 않았으면 비어 있다
ALTER TABLE company_ir_link ADD COLUMN last_reason VARCHAR(200) NULL;           -- 실패 이유(수집기 reason 원문)
ALTER TABLE company_ir_link ADD COLUMN last_tried_at TIMESTAMP(6) NULL;         -- 결과를 반영한 시각
ALTER TABLE company_ir_link ADD COLUMN last_data_sync_run_id BIGINT NULL;       -- 결과를 낸 적재 실행
-- 이미 있는 링크는 만든 시각을 주소 시각으로 본다
UPDATE company_ir_link SET url_set_at = created_at;
ALTER TABLE company_ir_link ADD CONSTRAINT ck_company_ir_link_last_status
    CHECK (last_status IS NULL OR last_status IN ('OK', 'FAILED'));
