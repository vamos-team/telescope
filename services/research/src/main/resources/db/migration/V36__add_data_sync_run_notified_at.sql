ALTER TABLE data_sync_run ADD COLUMN notified_at TIMESTAMP NULL;
ALTER TABLE data_sync_run ADD COLUMN report JSONB NULL;
UPDATE data_sync_run SET notified_at = created_at;
