package com.telescope.research.company.service;

/**
 * 회사 칸 글자 정리(#902, PR #907 리뷰). job-shell(Python)의 앞뒤 공백 판정과 맞춘다.
 *
 * <p>Java {@link String#strip()}은 줄바꿈 없는 공백(NBSP, {@code  }) 같은 유니코드 공백 문자(Zs)를 지우지 않는다.
 * Python {@code str.strip()}(Pydantic {@code strip_whitespace})은 지운다. 그래서 research가 NBSP만 있는 뉴스 검색어를 저장해
 * 보내면 job-shell이 빈 값으로 보고 적재 요청 전체를 거절했다. 두 쪽이 같은 값을 "빈 값"으로 보도록 여기서 함께 지운다.
 */
public final class CompanyText {

    private CompanyText() {
    }

    /** 앞뒤의 공백 문자({@link Character#isWhitespace} 또는 유니코드 공백 {@link Character#isSpaceChar})를 지운다. null은 빈 글자. */
    public static String clean(String value) {
        if (value == null) {
            return "";
        }
        int start = 0;
        int end = value.length();
        while (start < end && isSpace(value.charAt(start))) {
            start++;
        }
        while (end > start && isSpace(value.charAt(end - 1))) {
            end--;
        }
        return value.substring(start, end);
    }

    /** 공백만 있거나 비었는지. */
    public static boolean isBlank(String value) {
        return clean(value).isEmpty();
    }

    private static boolean isSpace(char c) {
        return Character.isWhitespace(c) || Character.isSpaceChar(c);
    }
}
