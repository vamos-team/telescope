package com.telescope.research.filing.dto;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

/**
 * 공용 문서 내용 검색 쿼리(#539).
 *
 * @param q        질문 문장. 앞뒤 공백을 뺀 뒤 1~200자
 * @param limit    돌려줄 조각 수. 없으면 {@value #DEFAULT_LIMIT}, 1~{@value #MAX_LIMIT}
 * @param corpCode 이 회사 문서만(DART 고유번호 또는 회사 이름). 없으면 전부
 */
public record DocumentSearchQuery(
        @NotBlank @Size(max = 200) String q,
        @Min(1) @Max(DocumentSearchQuery.MAX_LIMIT) Integer limit,
        @Size(max = 50) String corpCode
) {
    public static final int DEFAULT_LIMIT = 8;

    /** 길이 검사 전에 질문의 앞뒤 공백을 지운다(1~200자는 지운 뒤 기준). 빠진 값은 그대로 두어 검증이 거절하게 한다. */
    public DocumentSearchQuery {
        q = q == null ? null : q.strip();
    }

    public static final int MAX_LIMIT = 50;

    /** 비어 있으면 기본값을 쓴 조각 수. */
    public int limitOrDefault() {
        return limit == null ? DEFAULT_LIMIT : limit;
    }

    /** 앞뒤 공백을 지운 회사. 비었으면 {@code null}. */
    public String corpCodeOrNull() {
        return corpCode == null || corpCode.isBlank() ? null : corpCode.strip();
    }
}
