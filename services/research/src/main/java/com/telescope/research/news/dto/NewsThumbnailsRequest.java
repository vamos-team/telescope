package com.telescope.research.news.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.Size;

import java.util.List;

/**
 * 실시간 검색 결과 썸네일 조회 요청(#820·#821, api-spec.md 7.3). 실시간 검색이 돌려준 기사 주소만 넘긴다.
 *
 * @param urls 기사 주소(1~50개, 각 2048자 이하). 서버가 목록 언론사·안전한 주소만 받아 온다(SSRF 방어). 저장하지 않는다
 */
public record NewsThumbnailsRequest(
        @NotEmpty @Size(max = 50) List<@NotBlank @Size(max = 2048) String> urls
) {
}
