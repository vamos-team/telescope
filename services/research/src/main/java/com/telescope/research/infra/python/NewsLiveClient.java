package com.telescope.research.infra.python;

import java.time.LocalDate;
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
     * @return 기사 키와 서버가 계산한 발행일(#758)
     * @throws NewsLiveException 실패하면
     */
    NewsPinned pin(String corpCode, String query, Map<String, Object> item);

    /**
     * 실시간 검색 결과 기사 주소에서 썸네일을 찾는다(#820·#821). 저장하지 않는다. 검색 뒤 화면이 따로 부른다.
     *
     * @param urls 기사 주소(검색이 돌려준 목록 언론사 주소). 중복은 부르는 쪽이 미리 뺀다
     * @return 주소마다 {@code imageUrl}(없으면 {@code null}). 요청 순서를 지킨다
     * @throws NewsLiveException 내부 호출이 실패하면(부르는 쪽이 모두 {@code null}로 되돌릴 수 있다)
     */
    List<NewsThumbnail> thumbnails(List<String> urls);

    /**
     * 판에 들어가기 전의 고른 기사를 읽는다(#758).
     *
     * @param articleIds 기사 ID(1~50개)
     * @param asOfDate   기준 시점. 주면 발행일이 그보다 뒤인 기사는 {@code missing}이다. {@code null}이면 거르지 않는다
     * @throws NewsLiveException 실패하면(수집 서버가 아니면 {@code UNAVAILABLE})
     */
    NewsPinnedLookup lookup(List<String> articleIds, LocalDate asOfDate);
}
