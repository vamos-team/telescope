-- Kafka 작업의 실행 번호 멱등과 시도 횟수(#803, job-queue.md Q5·Q7).
-- current_attempt_id: 지금 반영 중인 실행 번호(job-shell attemptId). 상태 소비자가 현재 실행의 최종 상태만 반영한다.
-- attempts: 서로 다른 실행 번호의 RUNNING 수(독 메시지 한도 판단). HTTP 경로 작업은 둘 다 비어 있거나 0이다.
ALTER TABLE job ADD COLUMN current_attempt_id VARCHAR(64) NULL;
ALTER TABLE job ADD COLUMN attempts INT NOT NULL DEFAULT 0;
