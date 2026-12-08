-- 캔버스 변경을 보낸 곳(#561): 브라우저(web)·stela(telescope-cli). 표시용이고 권한에 쓰지 않는다. 규약은 docs/backend/canvas.md D29
-- 기본값 'web'은 지우지 않는다. 기존 행을 채우고, 배포 중 이 칸을 모르는 예전 canvas 파드가 쓰는 행도 'web'이 되게 한다.
-- PostgreSQL 11+는 상수 기본값의 ADD COLUMN을 표를 다시 쓰지 않고 바로 끝내므로 큰 이벤트 표에도 잠금이 짧다.
-- CHECK는 NOT VALID로 건다. 기존 행 전체를 훑는 검사를 ACCESS EXCLUSIVE 잠금 안에서 하지 않기 위해서다(이 표가 커도 편집이 멈추지 않게).
-- 새로 쓰는 행은 바로 검사된다. 기존 행은 위 기본값으로 모두 'web'이라 어길 수 없으므로 VALIDATE CONSTRAINT는 따로 두지 않는다.
ALTER TABLE canvas.canvas_event   ADD COLUMN source VARCHAR(20) NOT NULL DEFAULT 'web';
ALTER TABLE canvas.canvas_request ADD COLUMN source VARCHAR(20) NOT NULL DEFAULT 'web';
ALTER TABLE canvas.canvas_event   ADD CONSTRAINT ck_canvas_event_source CHECK (source IN ('web', 'stela')) NOT VALID;
ALTER TABLE canvas.canvas_request ADD CONSTRAINT ck_canvas_request_source CHECK (source IN ('web', 'stela')) NOT VALID;
