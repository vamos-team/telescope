package com.telescope.research.infra.python;

import java.util.List;

/**
 * 고른 기사 읽기 결과(#758).
 *
 * @param articles 찾은 기사
 * @param missing  못 찾은 기사 ID(고른 적 없음 · 발행일을 알 수 없음 · 기준 시점 뒤)
 */
public record NewsPinnedLookup(List<NewsPinnedArticle> articles, List<String> missing) {

    public NewsPinnedLookup {
        articles = articles == null ? List.of() : List.copyOf(articles);
        missing = missing == null ? List.of() : List.copyOf(missing);
    }
}
