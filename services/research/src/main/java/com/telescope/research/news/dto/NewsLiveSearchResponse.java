package com.telescope.research.news.dto;

import com.telescope.research.infra.python.NewsLiveCard;

import java.util.List;

/**
 * 네이버 뉴스 실시간 검색 결과(#686, api-spec.md 7.3). 저장하지 않은 결과다.
 *
 * @param company 서버가 정한 검색 대상 회사(짧은 이름). 요청에 {@code company}가 있으면 그 값, 없으면 검색어(q)에서 찾은 값이다.
 *                검색어에서 회사를 찾지 못하면 {@code null}이고 {@code items}는 빈 목록이다(#799, #734 B안). 화면은 이 값으로
 *                "회사명을 포함해서 검색하면…" 안내와 "맞는 뉴스가 없습니다"를 가른다
 * @param items   기사 카드(문서 카드 모양, {@code item}은 고르기에 그대로 보낼 네이버 원본 항목)
 */
public record NewsLiveSearchResponse(String company, List<NewsLiveCard> items) {
}
