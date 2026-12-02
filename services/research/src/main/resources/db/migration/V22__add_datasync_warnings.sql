-- #281 통합 적재의 문서 단계 경고. 아직 끝나지 않은 실행과 경고를 수집하지 않았던 기존 이력은 NULL로 둔다.
ALTER TABLE data_sync_run ADD COLUMN warnings JSONB NULL;
