package com.telescope.research.infra.python;

import lombok.extern.slf4j.Slf4j;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.HttpStatus;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import org.springframework.web.client.RestClientResponseException;

import com.telescope.research.company.service.CompanyInfo;

import java.time.LocalDate;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.function.Function;

/**
 * ingestion-worker 동기 내부 경로({@code /internal/v1/news/…})를 부르는 실제 구현(#686, ai-contract 2.21).
 * 내부 응답의 {@code detail} 문구는 입력 오류({@code 422})일 때만 사용자에게 보인다.
 */
@Slf4j
public class NewsLiveClientHttp implements NewsLiveClient {

    static final String SEARCH_FAILED = "네이버 뉴스 검색에 실패했습니다. 잠시 후 다시 시도해 주세요.";
    static final String PIN_FAILED = "고른 기사를 저장하지 못했습니다. 잠시 후 다시 시도해 주세요.";
    static final String LOOKUP_FAILED = "고른 기사를 읽지 못했습니다. 잠시 후 다시 시도해 주세요.";
    static final String THUMBNAILS_FAILED = "썸네일을 불러오지 못했습니다.";
    static final String UNAVAILABLE = "뉴스 실시간 검색을 지금 쓸 수 없습니다.";

    private final RestClient ingestClient;
    /** 고유번호 → 회사 표의 회사(#913). 찾으면 검색·고르기 요청에 회사 정보를 실어 수집 설정에 없는 회사도 되게 한다. */
    private final Function<String, Optional<CompanyInfo>> companyOf;

    /** 회사 정보 없이 부른다. ingestion-worker는 수집 설정의 회사로 확인한다(#913 이전과 같음). */
    public NewsLiveClientHttp(RestClient ingestClient) {
        this(ingestClient, corpCode -> Optional.empty());
    }

    public NewsLiveClientHttp(RestClient ingestClient, Function<String, Optional<CompanyInfo>> companyOf) {
        this.ingestClient = ingestClient;
        this.companyOf = companyOf;
    }

    /** 회사 표에 그 회사가 있으면 {@code company: {shortName, name}}을 싣는다. 받지 않는 예전 수집 서버는 무시한다. */
    private void putCompany(Map<String, Object> body, String corpCode) {
        companyOf.apply(corpCode).ifPresent(c -> {
            Map<String, Object> company = new LinkedHashMap<>();
            company.put("shortName", c.shortName());
            company.put("name", c.name());
            body.put("company", company);
        });
    }

    /** {@inheritDoc} */
    @Override
    public List<NewsLiveCard> search(String query, String corpCode, int display, String sort) {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("query", query);
        body.put("corpCode", corpCode);
        body.put("display", display);
        body.put("sort", sort);
        putCompany(body, corpCode);
        SearchResponse response = call("/internal/v1/news/live-search", body, SEARCH_FAILED,
                new ParameterizedTypeReference<>() { });
        if (response == null || response.items() == null) {
            throw new NewsLiveException(NewsLiveException.Kind.FAILED, SEARCH_FAILED, null);
        }
        return response.items();
    }

    /** {@inheritDoc} */
    @Override
    public NewsPinned pin(String corpCode, String query, Map<String, Object> item) {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("corpCode", corpCode);
        body.put("query", query);
        body.put("item", item);
        putCompany(body, corpCode);
        PinResponse response = call("/internal/v1/news/pins", body, PIN_FAILED, new ParameterizedTypeReference<>() { });
        if (response == null || response.articleId() == null || response.articleId().isBlank()) {
            throw new NewsLiveException(NewsLiveException.Kind.FAILED, PIN_FAILED, null);
        }
        return new NewsPinned(response.articleId(), response.publishedDate());
    }

    /** {@inheritDoc} */
    @Override
    public List<NewsThumbnail> thumbnails(List<String> urls) {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("urls", urls);
        ThumbnailsResponse response = call("/internal/v1/news/live-thumbnails", body, THUMBNAILS_FAILED,
                new ParameterizedTypeReference<>() { });
        if (response == null || response.items() == null) {
            throw new NewsLiveException(NewsLiveException.Kind.FAILED, THUMBNAILS_FAILED, null);
        }
        return response.items();
    }

    /** {@inheritDoc} */
    @Override
    public NewsPinnedLookup lookup(List<String> articleIds, LocalDate asOfDate) {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("articleIds", articleIds);
        body.put("asOfDate", asOfDate == null ? null : asOfDate.toString());
        NewsPinnedLookup response = call("/internal/v1/news/pins/lookup", body, LOOKUP_FAILED,
                new ParameterizedTypeReference<>() { });
        if (response == null) {
            throw new NewsLiveException(NewsLiveException.Kind.FAILED, LOOKUP_FAILED, null);
        }
        return response;
    }

    private <T> T call(String path, Object body, String failed, ParameterizedTypeReference<T> type) {
        try {
            return ingestClient.post().uri(path).body(body).retrieve().body(type);
        } catch (RestClientResponseException e) {
            int status = e.getStatusCode().value();
            log.warn("뉴스 실시간 내부 호출 거절: path={}, status={}", path, status);
            if (status == HttpStatus.UNPROCESSABLE_ENTITY.value()) {
                ErrorBody error = e.getResponseBodyAs(ErrorBody.class);
                String detail = error != null && error.detail() instanceof String s && !s.isBlank() ? s : failed;
                throw new NewsLiveException(NewsLiveException.Kind.INVALID, detail, e);
            }
            if (status == HttpStatus.NOT_IMPLEMENTED.value() || status == HttpStatus.SERVICE_UNAVAILABLE.value()) {
                throw new NewsLiveException(NewsLiveException.Kind.UNAVAILABLE, UNAVAILABLE, e);
            }
            throw new NewsLiveException(NewsLiveException.Kind.FAILED, failed, e);
        } catch (RestClientException e) {
            log.warn("뉴스 실시간 내부 호출 실패: path={}, reason={}", path, e.getClass().getSimpleName());
            throw new NewsLiveException(NewsLiveException.Kind.FAILED, failed, e);
        }
    }

    record SearchResponse(List<NewsLiveCard> items) {
    }

    record PinResponse(String articleId, String selectedFile, String page, LocalDate publishedDate) {
    }

    record ThumbnailsResponse(List<NewsThumbnail> items) {
    }

    /** 내부 오류 응답. 입력 검증 실패면 {@code detail}이 목록이라 {@code Object}로 받는다. */
    record ErrorBody(Object detail) {
    }
}
