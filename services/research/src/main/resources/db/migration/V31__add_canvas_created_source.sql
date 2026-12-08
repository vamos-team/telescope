-- 캔버스를 만든 요청을 보낸 곳(#570): 브라우저(web)·stela(telescope-cli). 표시용이고 권한에 쓰지 않는다. 규약은 docs/backend/canvas.md D30
-- 만들기는 이벤트·요청 기록 행을 만들지 않아(V30·#561) 캔버스 행에 둔다. 기본값 'web'은 기존 행을 채우고,
-- 배포 중 이 칸을 모르는 예전 canvas 파드가 만드는 캔버스도 'web'이 되게 지우지 않는다(V30과 같은 이유).
ALTER TABLE canvas.canvas ADD COLUMN created_source VARCHAR(20) NOT NULL DEFAULT 'web';
ALTER TABLE canvas.canvas ADD CONSTRAINT ck_canvas_created_source CHECK (created_source IN ('web', 'stela'));
