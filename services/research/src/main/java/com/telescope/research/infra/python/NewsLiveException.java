package com.telescope.research.infra.python;

/**
 * 네이버 뉴스 실시간 검색·기사 고르기 내부 호출이 실패했다(#686). 종류에 따라 화면 응답을 가른다.
 */
public class NewsLiveException extends RuntimeException {

    /** 실패 종류. */
    public enum Kind {
        /** 요청 내용이 맞지 않다(목록 밖 언론사·주소 없음 등, 내부 {@code 422}). 메시지를 사용자에게 그대로 보인다 */
        INVALID,
        /** 이 기능을 지금 쓸 수 없다(수집 서버 아님 · 네이버 키 없음, 내부 {@code 501}·{@code 503}) */
        UNAVAILABLE,
        /** 네이버 · 내부 호출이 실패했다(내부 {@code 502}·시간 초과·연결 실패) */
        FAILED
    }

    private final Kind kind;

    public NewsLiveException(Kind kind, String message, Throwable cause) {
        super(message, cause);
        this.kind = kind;
    }

    public Kind kind() {
        return kind;
    }
}
