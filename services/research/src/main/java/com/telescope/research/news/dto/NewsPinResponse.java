package com.telescope.research.news.dto;

/**
 * 기사 고르기 결과(#686).
 *
 * @param articleId 기사 문서 ID({@code news:기사키}). 다음 적재 배치 뒤 {@code GET /api/v1/documents/news:{키}}로 열린다
 * @param note      화면 안내(다음 적재 뒤 보인다는 문구)
 */
public record NewsPinResponse(String articleId, String note) {
}
