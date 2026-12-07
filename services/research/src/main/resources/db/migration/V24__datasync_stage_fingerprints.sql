-- 바뀌지 않은 적재 단계 건너뛰기(#487, #488).
-- 판마다 그 판을 만든 단계별 입력 지문을 남긴다. 다음 적재는 활성 판의 지문과 비교해 바뀐 단계만 다시 만든다.
-- 기존 판은 NULL이고, 지문이 없으면 워커는 전체를 다시 만든다.
ALTER TABLE data_version ADD COLUMN stage_fingerprints JSONB NULL;

-- 실행을 만들 때 비교 기준이 된 활성 판과 강제 다시 만들기 여부를 고정한다.
-- 시작 요청을 다시 보낼 때도 같은 값을 보내고, "변경 없음" 결과가 어느 판과 같다는 뜻인지 확인한다.
ALTER TABLE data_sync_run ADD COLUMN base_data_version_id BIGINT NULL;
ALTER TABLE data_sync_run ADD COLUMN force_rebuild BOOLEAN NOT NULL DEFAULT FALSE;
