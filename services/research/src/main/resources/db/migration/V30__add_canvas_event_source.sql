-- 캔버스 변경을 보낸 곳(#561): 브라우저(web)·stela(telescope-cli). 표시용이고 권한에 쓰지 않는다. 규약은 docs/backend/canvas.md D29
-- 기본값 'web'은 지우지 않는다. 기존 행을 채우고, 배포 중 이 칸을 모르는 예전 canvas 파드가 쓰는 행도 'web'이 되게 한다.
-- PostgreSQL 11+는 상수 기본값의 ADD COLUMN을 표를 다시 쓰지 않고 바로 끝내므로 큰 이벤트 표에도 잠금이 짧다.
ALTER TABLE canvas.canvas_event   ADD COLUMN source VARCHAR(20) NOT NULL DEFAULT 'web';
ALTER TABLE canvas.canvas_request ADD COLUMN source VARCHAR(20) NOT NULL DEFAULT 'web';
ALTER TABLE canvas.canvas_event   ADD CONSTRAINT ck_canvas_event_source CHECK (source IN ('web', 'stela'));
ALTER TABLE canvas.canvas_request ADD CONSTRAINT ck_canvas_request_source CHECK (source IN ('web', 'stela'));
