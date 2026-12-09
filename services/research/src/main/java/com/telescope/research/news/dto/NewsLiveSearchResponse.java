package com.telescope.research.news.dto;

import com.telescope.research.infra.python.NewsLiveCard;

import java.util.List;

/**
 * 네이버 뉴스 실시간 검색 결과(#686, api-spec.md 7.3). 저장하지 않은 결과다.
 *
 * @param items 기사 카드(문서 카드 모양, {@code item}은 고르기에 그대로 보낼 네이버 원본 항목)
 */
public record NewsLiveSearchResponse(List<NewsLiveCard> items) {
}
