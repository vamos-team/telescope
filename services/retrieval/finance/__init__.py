"""DuckDB 재무 수치 판(XBRL 적재본) 조회. 화면용 HTTP와 agent용 입구가 함께 쓰는 공통 코드다.
모든 함수는 열린 판의 연결(cursor)만 받는다. 어느 판을 열지는 부르는 쪽이 정한다(data_version)."""
