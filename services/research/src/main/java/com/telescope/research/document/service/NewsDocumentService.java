package com.telescope.research.document.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.datasync.service.DataSyncProperties;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.document.dto.DocumentListItem;
import com.telescope.research.document.dto.NewsDocumentResponse;
import com.telescope.research.infra.python.NewsLiveClient;
import com.telescope.research.infra.python.NewsLiveException;
import com.telescope.research.infra.python.NewsPinnedArticle;
import com.telescope.research.infra.retrieval.NewsUnavailableException;
import com.telescope.research.infra.retrieval.RetrievalClient;
import com.telescope.research.infra.retrieval.RetrievalVersion;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.util.StringUtils;

import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.regex.Pattern;

/**
 * 화면 뉴스 목록과 기사 하나 열기(#611). 뉴스는 PostgreSQL 문서 목록에 없고 활성 판 DuckDB({@code news} 스키마)에만
 * 있어, retrieval 화면용 뉴스 조회를 부른다. 결정 이유는 {@code docs/backend/document.md} 11장.
 *
 * <p>기준 시점 없이 활성 판 전체에서 찾는다(공용 문서 목록과 같다). 판이 없거나 판에 뉴스가 없으면 목록은 빈 결과다.
 * 다른 판으로 대신 찾지 않는다.
 *
 * <p>기사 열기는 판에 없으면 <b>고른 기사</b>(사용자·stella가 골라 저장했지만 새벽 적재 전인 기사)에서 한 번 더 찾아
 * {@code pending: true}로 연다(#760, {@code news-live-agent.md} D7). 요청한 기사 ID 하나만 찾으므로 범위가 넓어지지 않는다(L4).
 * 거기에도 없으면 {@code C002}다. retrieval 장애({@code F002})는 고른 기사로 덮지 않고 그대로 알린다.
 */
@Service
@RequiredArgsConstructor
public class NewsDocumentService {

    /** 목록 한 번에 돌려주는 기사 수. 문서 목록 API에는 쪽 나누기가 없어 최신 기사부터 이만큼만 준다. */
    static final int LIST_LIMIT = 50;
    /** retrieval 검색어 상한(글자). */
    static final int QUERY_MAX = 200;
    /** 적재가 만드는 기사 ID(sha256 앞 16자). 모양이 다르면 retrieval을 부르지 않고 없음으로 둔다. */
    private static final Pattern ARTICLE_ID = Pattern.compile("[0-9a-f]{16}");
    /** 회사 필터 값(소문자) → retrieval 화면 회사 이름. 공용 문서 목록의 {@code company}와 같은 값이다. */
    private static final Map<String, String> COMPANIES = Map.of("skt", "SKT", "skb", "SKB", "kt", "KT", "lgu+", "LGU+");

    private final DataSyncService dataSync;
    private final RetrievalClient retrieval;
    private final NewsLiveClient newsLive;
    private final DataSyncProperties dataSyncProperties;

    /**
     * 뉴스 목록. 발행 최신순이고, 검색어의 낱말은 모두 제목·요약·본문 중 한 곳에 있어야 한다(retrieval 규칙).
     *
     * @param company 회사({@code SKT, SKB, KT, LGU+}). 비어 있으면 전체, 모르는 회사면 빈 목록
     * @param q       검색어. 비어 있으면 전체
     * @throws BusinessException 검색어가 200자를 넘거나 낱말이 너무 많으면 {@code C001}, retrieval 장애면 {@code F002}
     */
    public List<DocumentListItem> list(String company, String q) {
        String query = StringUtils.hasText(q) ? q.strip() : null;
        if (query != null && query.length() > QUERY_MAX) {
            throw new BusinessException(ErrorCode.INVALID_INPUT, "검색어는 " + QUERY_MAX + "자까지 입력할 수 있습니다.");
        }
        List<String> companies = List.of();
        if (StringUtils.hasText(company)) {
            String name = COMPANIES.get(company.strip().toLowerCase(Locale.ROOT));
            if (name == null) {
                return List.of();
            }
            companies = List.of(name);
        }
        Optional<RetrievalVersion> version = version();
        if (version.isEmpty()) {
            return List.of();
        }
        try {
            return retrieval.searchNews(version.get(), query, companies, LIST_LIMIT).data().stream()
                    .map(hit -> new DocumentListItem(hit.doc(), hit.why()))
                    .toList();
        } catch (NewsUnavailableException e) {
            return List.of();
        }
    }

    /**
     * 기사 하나의 {@code Doc}. 옛 ID로 찾으면 새 ID로 돌려준다. 공용 자료라 로그인한 사용자면 누구나 본다.
     * 판에 없으면 고른 기사에서 찾아 {@code pending: true}로 준다(#760).
     *
     * @param articleId {@code news:}를 뗀 기사 ID
     * @throws BusinessException 판에도 고른 기사에도 없으면 {@code C002}, retrieval 장애면 {@code F002}
     */
    public NewsDocumentResponse get(String articleId) {
        if (articleId == null || !ARTICLE_ID.matcher(articleId).matches()) {
            throw new BusinessException(ErrorCode.RESOURCE_NOT_FOUND);
        }
        Optional<RetrievalVersion> version = version();
        if (version.isPresent()) {
            try {
                return retrieval.newsArticle(version.get(), articleId);
            } catch (BusinessException e) {
                // 판에 없는 기사·판에 뉴스가 없음(C002)만 고른 기사로 이어 찾는다. 장애(F002 등)는 그대로 알린다
                if (e.getErrorCode() != ErrorCode.RESOURCE_NOT_FOUND) {
                    throw e;
                }
            }
        }
        return pending(articleId).orElseThrow(() -> new BusinessException(ErrorCode.RESOURCE_NOT_FOUND));
    }

    /** 고른 기사(적재 전)로 만든 {@code Doc}. 없거나 수집 서버를 쓸 수 없으면 비어 있다(열기는 없는 기사와 같이 {@code C002}). */
    private Optional<NewsDocumentResponse> pending(String articleId) {
        try {
            return newsLive.lookup(List.of(articleId), null).articles().stream()
                    .filter(a -> articleId.equals(a.articleId()))
                    .findFirst()
                    .map(this::toDoc);
        } catch (NewsLiveException e) {
            return Optional.empty();
        }
    }

    /**
     * 고른 기사를 화면 {@code Doc}으로 옮긴다({@code pending: true}). 썸네일은 고를 때 받은 원문 페이지의 썸네일
     * ({@code og:image} → {@code twitter:image} → JSON-LD {@code image} 순)이라 적재 뒤 판의 썸네일과 같다(#778).
     * 원문 페이지를 못 받았거나 이미지가 없으면 {@code null}이다.
     */
    private NewsDocumentResponse toDoc(NewsPinnedArticle a) {
        Map<String, String> names = dataSyncProperties.companyNames();
        List<String> companies = a.corpCodes() == null ? List.of()
                : a.corpCodes().stream().map(names::get).filter(StringUtils::hasText).distinct().toList();
        String company = companies.size() == 1 ? companies.get(0) : companies.isEmpty() ? "" : "3사";
        return new NewsDocumentResponse(NewsDocumentResponse.ID_PREFIX + a.articleId(), "news", company, a.title(),
                a.publisher(), a.publishedDate(), a.description() == null ? "" : a.description(), List.of(), List.of(),
                a.url(), false, StringUtils.hasText(a.imageUrl()) ? a.imageUrl() : null, true);
    }

    /** 활성 판. DB 조회 트랜잭션은 여기서 끝나고 retrieval 호출 중에는 잡지 않는다. */
    private Optional<RetrievalVersion> version() {
        return dataSync.activeVersion().map(v -> new RetrievalVersion(v.getId(), v.getFilePath()));
    }
}
