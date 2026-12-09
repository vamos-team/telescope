-- 정리 Agent 재설계(#660, #663): 정리 지시를 받지 않는다. 새 실행은 지시가 비어 있고, 예전 실행의 지시는 그대로 남긴다
-- (결과는 고치지 않고 쌓는다). 결정 이유는 docs/backend/analyst-view.md S2
ALTER TABLE summary_run ALTER COLUMN instruction DROP NOT NULL;
