package com.telescope.research.infra.python;

import com.fasterxml.jackson.annotation.JsonProperty;

import java.time.LocalDate;
import java.util.List;

/**
 * 판에 들어가기 전의 고른 기사 하나(#758, ingestion-worker {@code POST /internal/v1/news/pins/lookup}). 칸은 retrieval
 * {@code get_news_articles}와 같은 snake_case다.
 *
 * @param articleId     기사 ID(주소 키)
 * @param title         제목
 * @param publisher     언론사
 * @param publishedDate 발행일(적재와 같은 규칙, KST)
 * @param url           기사 주소
 * @param description   요약. 없으면 {@code null}
 * @param bodyText      원문 페이지 본문. 받지 못했으면 {@code null}
 * @param imageUrl      원문 페이지 썸네일({@code og:image} → {@code twitter:image} → JSON-LD {@code image} 순, #778).
 *                      받지 못했거나 없으면 {@code null}. 이 칸이 없는 예전 수집 서버면 {@code null}이다
 * @param corpCodes     고를 때의 회사(DART 고유번호)
 * @param cite          근거 ID {@code [news:기사 ID]}
 */
public record NewsPinnedArticle(
        @JsonProperty("article_id") String articleId,
        String title,
        String publisher,
        @JsonProperty("published_date") LocalDate publishedDate,
        String url,
        String description,
        @JsonProperty("body_text") String bodyText,
        @JsonProperty("image_url") String imageUrl,
        @JsonProperty("corp_codes") List<String> corpCodes,
        String cite
) {
}
