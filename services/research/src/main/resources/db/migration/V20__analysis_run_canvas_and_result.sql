-- #218 분석(검토) 실행·결과 저장. 결정은 docs/backend/analysis.md A7·A13~A15, ai-contract.md 2.14 C4·C7.
-- analysis_run은 아직 쓰는 코드가 없어 행이 없다. 그래서 NOT NULL 컬럼을 기본값 없이 더한다.

-- 어느 캔버스의 어느 상태를 분석했는지. 결과의 근거 확인(C10)은 결과가 올 때의 캔버스가 아니라 이 스냅샷으로 한다(A13)
ALTER TABLE analysis_run ADD COLUMN canvas_id       BIGINT NOT NULL;
ALTER TABLE analysis_run ADD COLUMN canvas_last_seq BIGINT NOT NULL;
ALTER TABLE analysis_run ADD COLUMN canvas_snapshot JSONB  NOT NULL;
-- 캔버스 일부를 복원하지 못한 이유. 있어도 분석은 진행하고 조회 응답에 보인다(A7). 시작할 때 알기에 결과와 따로 둔다(A14)
ALTER TABLE analysis_run ADD COLUMN canvas_warnings JSONB  NOT NULL;
-- ai 결과(schemaVersion·review·meta). 작업이 끝나면 한 번만 채운다. 근거 확인으로 뺀 근거는 들어 있지 않다(C6·C9)
ALTER TABLE analysis_run ADD COLUMN result             JSONB   NULL;
-- research가 근거 확인으로 뺀 근거 수. ai가 뺀 수(meta.droppedCites)와 따로 둔다
ALTER TABLE analysis_run ADD COLUMN dropped_cite_count INTEGER NULL;

-- 활성 재무 데이터 판이 없어도 분석한다(C4)
ALTER TABLE analysis_run ALTER COLUMN data_version_id DROP NOT NULL;

-- 캔버스별 목록(최근 순)
CREATE INDEX idx_analysis_run_canvas ON analysis_run (canvas_id, id DESC);

-- 결과는 JSONB 하나로 저장한다(C7). 쓰는 코드가 없던 테이블이다
DROP TABLE analysis_finding;
