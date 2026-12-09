-- 둘러보기 연간 애널리스트 Agent 결과를 캔버스로 옮겨 만든 실행(#679)이면 그 연간 실행을 남긴다. 캔버스에서 실행한 것은 비어 있다.
ALTER TABLE analyst_view_run ADD COLUMN source_insight_id BIGINT NULL;
ALTER TABLE analyst_view_run ADD CONSTRAINT fk_analyst_view_run_source_insight
    FOREIGN KEY (source_insight_id) REFERENCES analyst_insight_run (id);
