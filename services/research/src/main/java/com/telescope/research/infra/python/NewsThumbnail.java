package com.telescope.research.infra.python;

/**
 * 실시간 검색 결과 기사 한 건의 썸네일(#820·#821, ai-contract 2.21). ingestion-worker가 원문 페이지에서 찾아 돌려준다.
 *
 * @param url      기사 주소
 * @param imageUrl 썸네일 주소. 목록 밖이거나 못 받았거나 이미지가 없으면 {@code null}
 */
public record NewsThumbnail(String url, String imageUrl) {
}
