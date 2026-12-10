package com.telescope.research.document.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.datasync.entity.DataVersion;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.document.dto.DocumentListItem;
import com.telescope.research.document.dto.DocumentResponse;
import com.telescope.research.document.entity.DocumentSummary;
import com.telescope.research.document.entity.DocumentVersion;
import com.telescope.research.document.repository.DocumentSummaryRepository;
import com.telescope.research.document.repository.DocumentVersionRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.util.StringUtils;

import java.time.Clock;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Comparator;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

/**
 * 적재된 공용 문서(공시·IR)의 목록과 검색(#366). 결정 이유는 {@code docs/backend/document.md} 9장.
 *
 * <p>활성 데이터 판에 들어 있고 오늘 유효한 문서만 보인다. 사용자가 올린 문서는 캔버스 권한이 있어야 보므로 넣지 않는다.
 * 문서는 수백 건이라 한 번에 읽어 메모리에서 거른다.
 *
 * <p>뉴스({@code kind=news})는 PostgreSQL에 없어 {@link NewsDocumentService}가 retrieval에서 찾는다(#611).
 * 종류를 섞어 요청하면 공용 문서 다음에 뉴스를 붙인다(document.md 11장).
 */
@Service
@RequiredArgsConstructor
public class PublicDocumentListService {

    /** 요청할 수 있는 종류. 애널리스트 리포트는 아직 적재하지 않아 결과가 없다. */
    private static final Set<String> KINDS = Set.of("dart", "ir", "prelim", "ar", "news");
    private static final String NEWS = "news";
    /** 검색어에 쓰는 회사 이름(소문자) → 저장한 회사 이름. */
    private static final Map<String, String> COMPANIES = Map.ofEntries(
            Map.entry("skt", "SKT"), Map.entry("sk텔레콤", "SKT"),
            Map.entry("skb", "SKB"), Map.entry("sk브로드밴드", "SKB"),
            Map.entry("kt", "KT"), Map.entry("케이티", "KT"),
            Map.entry("lgu+", "LGU+"), Map.entry("lgu", "LGU+"), Map.entry("lg유플러스", "LGU+"), Map.entry("유플러스", "LGU+"));

    private final DataSyncService dataSyncService;
    private final DocumentVersionRepository versionRepository;
    private final DocumentSummaryRepository summaryRepository;
    private final NewsDocumentService newsService;
    private final Clock clock;

    /**
     * 공용 문서를 발행일 최신순으로 돌려준다. 검색어가 있으면 맞은 낱말이 많은 순이 먼저다. 적재된 판이 없으면 빈 목록이다.
     * 뉴스를 요청했거나 종류가 없으면 뉴스를 뒤에 붙인다({@link NewsDocumentService#list}).
     *
     * @param kinds   문서 종류. 비어 있으면 전체
     * @param company 회사. 비어 있으면 전체
     * @param q       검색어. 회사 이름이 있으면 그 회사만, 나머지 낱말은 제목에 하나라도 있어야 한다. 비어 있으면 전체
     * @throws BusinessException 모르는 종류({@code C001}), 뉴스 검색어가 너무 김({@code C001}), retrieval 장애({@code F002})
     */
    // 트랜잭션을 두지 않는다: 뉴스는 retrieval HTTP라 그동안 DB 연결을 잡지 않게 한다. 공용 문서 조회는 문서를
    // join fetch로 함께 읽어 트랜잭션 밖에서도 지연 로딩이 없다(findPublicForAnalysis).
    public List<DocumentListItem> list(Collection<String> kinds, String company, String q) {
        Set<String> wanted = new LinkedHashSet<>();
        if (kinds != null) {
            kinds.stream().map(k -> k.strip().toLowerCase(Locale.ROOT)).filter(k -> !k.isEmpty()).forEach(wanted::add);
        }
        if (!KINDS.containsAll(wanted)) {
            throw new BusinessException(ErrorCode.INVALID_INPUT, "문서 종류(kind)는 dart, ir, prelim, ar, news 중에서 고를 수 있습니다.");
        }
        List<DocumentListItem> items = new ArrayList<>();
        if (wanted.isEmpty() || wanted.stream().anyMatch(k -> !NEWS.equals(k))) {
            items.addAll(publicDocuments(wanted, company, q));
        }
        if (wanted.isEmpty() || wanted.contains(NEWS)) {
            items.addAll(newsService.list(company, q));
        }
        return items;
    }

    /** 공용 문서(공시·IR) 목록. 종류·회사·검색어로 거르고 맞은 낱말 수, 발행일 순으로 둔다. */
    private List<DocumentListItem> publicDocuments(Set<String> wanted, String company, String q) {
        Query query = Query.parse(q);
        Collection<DocumentVersion> current = currentDocuments();
        Map<Long, DocumentSummary> summaries = new HashMap<>();
        if (!current.isEmpty()) {
            summaryRepository.findByDocumentVersionIdInOrderById(current.stream().map(DocumentVersion::getId).toList())
                    .forEach(s -> summaries.put(s.getDocumentVersionId(), s));
        }
        return current.stream()
                .map(v -> match(v, summaries.get(v.getId()), query))
                .filter(m -> m != null
                        && (wanted.isEmpty() || wanted.contains(m.doc().kind()))
                        && (!StringUtils.hasText(company) || m.doc().company().equalsIgnoreCase(company.strip())))
                .sorted(Comparator.comparingInt(Match::score).reversed()
                        .thenComparing(m -> m.doc().date(), Comparator.reverseOrder())
                        .thenComparing(m -> m.doc().id(), Comparator.reverseOrder()))
                .map(m -> new DocumentListItem(m.doc(), m.why()))
                .toList();
    }

    /** 활성 판에서 오늘 유효한 공용 문서. 문서마다 가장 최근 버전 하나다. */
    private Collection<DocumentVersion> currentDocuments() {
        Long dataVersionId = dataSyncService.activeVersion().map(DataVersion::getId).orElse(null);
        if (dataVersionId == null) {
            return List.of();
        }
        Map<Long, DocumentVersion> latest = new LinkedHashMap<>();
        versionRepository.findPublicForAnalysis(dataVersionId, LocalDate.now(clock))
                .forEach(v -> latest.putIfAbsent(v.getDocument().getId(), v));
        return latest.values();
    }

    /** 문서가 검색어와 맞으면 이유와 점수를, 맞지 않으면 {@code null}을 돌려준다. */
    private static Match match(DocumentVersion version, DocumentSummary summary, Query query) {
        DocumentResponse doc = DocumentResponse.publicOf(version, summary);
        List<String> why = new ArrayList<>();
        if (!query.companies().isEmpty()) {
            if (!query.companies().contains(doc.company())) {
                return null;
            }
            why.add("회사 " + doc.company());
        }
        String title = doc.title().toLowerCase(Locale.ROOT);
        List<String> found = query.words().stream().filter(title::contains).toList();
        if (found.isEmpty() && !query.words().isEmpty()) {
            return null;
        }
        found.forEach(w -> why.add("제목: " + w));
        return new Match(doc, String.join(" · ", why), found.size());
    }

    private record Match(DocumentResponse doc, String why, int score) {
    }

    /** 검색어를 회사와 낱말(소문자)로 나눈 것. */
    private record Query(Set<String> companies, List<String> words) {

        static Query parse(String q) {
            Set<String> companies = new LinkedHashSet<>();
            List<String> words = new ArrayList<>();
            if (StringUtils.hasText(q)) {
                for (String word : q.strip().toLowerCase(Locale.ROOT).replace("lg u+", "lgu+").split("\\s+")) {
                    String company = COMPANIES.get(word);
                    if (company != null) {
                        companies.add(company);
                    } else {
                        words.add(word);
                    }
                }
            }
            return new Query(companies, words.stream().distinct().toList());
        }
    }
}
