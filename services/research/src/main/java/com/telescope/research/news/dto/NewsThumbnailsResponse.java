package com.telescope.research.news.dto;

import com.telescope.research.infra.python.NewsThumbnail;

import java.util.List;

/**
 * 실시간 검색 결과 썸네일 조회 응답(#820·#821, api-spec.md 7.3). 요청 주소 순서를 지키고 같은 주소는 한 번만 담는다.
 *
 * @param items 주소마다 {@code imageUrl}. 목록 밖·안전하지 않은 주소나 못 받은 주소는 {@code null}이다(목록은 그대로 쓸 수 있다)
 */
public record NewsThumbnailsResponse(List<NewsThumbnail> items) {
}
