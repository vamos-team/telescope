package com.telescope.research.infra.python;

import java.time.LocalDate;

/**
 * 고르기 결과(#758). ingestion-worker가 저장한 원본으로 적재와 같은 규칙(원문 페이지 시각 → 네이버 {@code pubDate}, KST 날짜)으로
 * 발행일을 계산해 돌려준다. 부르는 쪽은 Agent가 보낸 날짜가 아니라 이 값으로 기준 시점을 확인한다.
 *
 * @param articleId     기사 ID(문서 ID의 {@code news:} 뒤, 주소 키)
 * @param publishedDate 발행일. 알 수 없으면 {@code null}
 */
public record NewsPinned(String articleId, LocalDate publishedDate) {
}
