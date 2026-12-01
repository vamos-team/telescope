-- 보낼 시작 요청 (#64). 분석·질문 생성은 ai가 접수했는지 모를 때(응답 유실, 접수 번호 저장 실패) 같은 요청을
-- 그대로 다시 보내려고 저장한다. 다시 조립하면 그사이 바뀐 캔버스가 실릴 수 있어서다. ai가 접수하거나 작업이 끝나면 지운다.
ALTER TABLE job ADD COLUMN start_request JSONB NULL;
