package com.telescope.research.document.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.document.dto.DocumentListItem;
import com.telescope.research.document.dto.NewsDocumentResponse;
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
 * <p>기준 시점 없이 활성 판 전체에서 찾는다(공용 문서 목록과 같다). 판이 없거나 판에 뉴스가 없으면 목록은 빈 결과,
 * 기사 열기는 {@code C002}다. 다른 판으로 대신 찾지 않는다.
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
     *
     * @param articleId {@code news:}를 뗀 기사 ID
     * @throws BusinessException 없는 기사, 판이 없거나 판에 뉴스가 없으면 {@code C002}, retrieval 장애면 {@code F002}
     */
    public NewsDocumentResponse get(String articleId) {
        if (articleId == null || !ARTICLE_ID.matcher(articleId).matches()) {
            throw new BusinessException(ErrorCode.RESOURCE_NOT_FOUND);
        }
        RetrievalVersion version = version().orElseThrow(() -> new BusinessException(ErrorCode.RESOURCE_NOT_FOUND));
        return retrieval.newsArticle(version, articleId);
    }

    /** 활성 판. DB 조회 트랜잭션은 여기서 끝나고 retrieval 호출 중에는 잡지 않는다. */
    private Optional<RetrievalVersion> version() {
        return dataSync.activeVersion().map(v -> new RetrievalVersion(v.getId(), v.getFilePath()));
    }
}
