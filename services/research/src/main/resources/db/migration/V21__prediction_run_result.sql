-- #219 질문 생성 실행·결과 저장. 결정은 docs/backend/analysis.md A10·A11·A19~, ai-contract.md 2.14 PREDICTION.
-- prediction_run은 아직 쓰는 코드가 없어 행이 없다. 그래서 NOT NULL 컬럼을 기본값 없이 더한다.

-- 질문 생성에 넘긴 주장 ID 목록(근거가 충분한 주장만, A10). 어떤 주장에서 나온 질문인지 남긴다
ALTER TABLE prediction_run ADD COLUMN selected_claim_ids JSONB   NOT NULL;
-- ai 결과(schemaVersion·questions·assumptions·meta). 질문·가정마다 q1·a1 같은 ID를 붙여 한 번만 채운다(A11)
ALTER TABLE prediction_run ADD COLUMN result             JSONB   NULL;
-- research가 근거 확인으로 뺀 근거 수(질문 cite, 가정 cite·발행일)
ALTER TABLE prediction_run ADD COLUMN dropped_cite_count INTEGER NULL;

-- 분석별 질문 실행 목록(최근 순). V7의 idx_prediction_run_analysis를 대신한다
DROP INDEX idx_prediction_run_analysis;
CREATE INDEX idx_prediction_run_analysis ON prediction_run (analysis_run_id, id DESC);
