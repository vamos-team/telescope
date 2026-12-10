package com.telescope.research.document.dto;

import java.time.LocalDate;
import java.util.List;

/**
 * 뉴스 기사 한 건의 {@code Doc}(#611). retrieval 화면용 뉴스 조회의 {@code doc}을 그대로 옮긴다
 * ({@code docs/ai/api-spec.md} 3.9).
 *
 * @param id        {@code news:{articleId}}
 * @param kind      {@code news}
 * @param company   걸린 회사. 여럿이면 검색한 회사 또는 {@code 3사}
 * @param title     제목
 * @param publisher 언론사
 * @param date      발행일(KST)
 * @param summary   기사 요약(description). 없으면 비어 있다
 * @param figures   늘 빈 목록
 * @param tags      늘 빈 목록
 * @param url       원문 주소. 없으면 구글 뉴스 주소
 * @param uploaded  늘 {@code false}
 * @param img       썸네일(og:image). 없으면 비어 있다
 * @param pending   적재 전 기사(#760). 판에는 아직 없고 고른 원본으로 연 기사면 {@code true}. 새벽 적재 뒤에는 판에서 열려 {@code false}
 */
public record NewsDocumentResponse(
        String id,
        String kind,
        String company,
        String title,
        String publisher,
        LocalDate date,
        String summary,
        List<Object> figures,
        List<Object> tags,
        String url,
        boolean uploaded,
        String img,
        Boolean pending
) implements DocumentView {

    /** retrieval의 판 기사에는 {@code pending} 칸이 없다. 비어 있으면 판 기사({@code false})다. */
    public NewsDocumentResponse {
        pending = Boolean.TRUE.equals(pending);
    }

    /** 화면이 쓰는 뉴스 문서 ID 앞머리. */
    public static final String ID_PREFIX = "news:";
}
