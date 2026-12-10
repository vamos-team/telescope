package com.telescope.research.infra.python;

import java.util.List;
import java.util.Map;

/**
 * 네이버 뉴스 실시간 검색과 기사 고르기(#686·#687, ai-contract 2.21). ingestion-worker의 동기 내부 경로를 부른다
 * (작업 큐를 거치지 않는다). 네이버 키와 적재 원본 폴더가 ingestion-worker에만 있어서다.
 */
public interface NewsLiveClient {

    /**
     * 네이버 뉴스를 그 자리에서 찾는다. 저장하지 않는다.
     *
     * @param corpCode DART 고유번호(뉴스 수집 대상 회사)
     * @param sort     네이버 정렬 {@code date}(최신순) · {@code sim}(관련도순, #733)
     * @throws NewsLiveException 실패하면
     */
    List<NewsLiveCard> search(String query, String corpCode, int display, String sort);

    /**
     * 고른 기사의 네이버 원본을 적재 원본 폴더에 남긴다. 판에는 다음 적재 배치에서 들어간다.
     *
     * @return 기사 키(문서 ID의 {@code news:} 뒤)
     * @throws NewsLiveException 실패하면
     */
    String pin(String corpCode, String query, Map<String, Object> item);
}
