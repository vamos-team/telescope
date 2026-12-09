package com.telescope.research.infra.python;

import java.util.Map;

/**
 * 네이버 뉴스 실시간 검색 결과 한 건(#686, ai-contract 2.21). 문서 카드 모양({@code kind: news})이고, 고르기에 그대로 넘길
 * 네이버 원본 항목을 {@code item}에 싣는다.
 *
 * @param id          기사 ID({@code news:기사키})
 * @param kind        늘 {@code news}
 * @param company     회사 짧은 이름
 * @param title       제목
 * @param publisher   언론사
 * @param date        발행일({@code YYYY-MM-DD})
 * @param publishedAt 발행 시각(ISO). 없으면 {@code null}
 * @param summary     요약(네이버 설명)
 * @param url         기사 주소
 * @param item        네이버 원본 항목. 고르기 요청에 그대로 보낸다
 */
public record NewsLiveCard(String id, String kind, String company, String title, String publisher, String date,
                           String publishedAt, String summary, String url, Map<String, Object> item) {
}
