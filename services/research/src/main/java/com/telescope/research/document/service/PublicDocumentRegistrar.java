package com.telescope.research.document.service;

import com.telescope.research.document.dto.PublicDocument;
import com.telescope.research.document.dto.RegisteredPublicDocument;
import com.telescope.research.document.entity.Document;
import com.telescope.research.document.entity.DocumentSummary;
import com.telescope.research.document.entity.DocumentVersion;
import com.telescope.research.document.repository.DocumentRepository;
import com.telescope.research.document.repository.DocumentSummaryRepository;
import com.telescope.research.document.repository.DocumentVersionRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;

/**
 * 적재 배치가 넣은 공용 문서(공시·IR)를 {@link Document}·{@link DocumentVersion}으로 등록한다(#288).
 * 설계와 결정 이유는 {@code docs/backend/document.md} 8장.
 *
 * <p>문서 키 하나에 문서 하나, 내용 버전 하나에 버전 하나다. 이미 등록된 내용 버전은 다시 만들지 않고 그대로 쓴다
 * (재사용 문서). 버전은 불변이라 다음 배치의 값이 달라도 고치지 않는다. 적재 결과를 저장하는 트랜잭션 안에서만 부른다.
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class PublicDocumentRegistrar {

    /** 문서 종류별 출처. 잠정실적도 DART 공시다. */
    private static final Map<String, String> SOURCES = Map.of(
            "DART", "DART 전자공시",
            "PRELIM", "DART 전자공시",
            "IR", "회사 IR");
    /** 분석의 주된 근거인 공시·IR. 잠정실적 글({@code PRELIM})은 보조 자료라 넣지 않는다. */
    private static final Set<String> FILING_TYPES = Set.of("DART", "IR");
    private static final int TITLE_MAX = 255;

    private final DocumentRepository documentRepository;
    private final DocumentVersionRepository versionRepository;
    private final DocumentSummaryRepository summaryRepository;

    /** 새로 적재한 문서에 공시·IR이 하나도 없는데 이 판에는 있는지. 그대로 판을 바꾸면 분석 근거에서 공시·IR이 모두 빠진다(#339). */
    @Transactional(readOnly = true)
    public boolean wouldLoseFilings(Long dataVersionId, List<PublicDocument> loaded) {
        return loaded.stream().noneMatch(d -> FILING_TYPES.contains(d.documentType()))
                && versionRepository.existsInDataVersion(dataVersionId, FILING_TYPES);
    }

    /**
     * 공용 문서를 등록하고 문서 버전 번호를 돌려준다. 같은 내용 버전이 두 번 오면 하나로 친다. 순서는 받은 순서다.
     *
     * @param jobId 이 문서를 적재한 작업. 새로 만드는 버전에만 남는다
     * @throws IllegalArgumentException 알 수 없는 문서 종류
     */
    @Transactional(propagation = Propagation.MANDATORY)
    public List<RegisteredPublicDocument> register(Long jobId, List<PublicDocument> documents) {
        Map<String, PublicDocument> byVersion = new LinkedHashMap<>();
        documents.forEach(d -> byVersion.putIfAbsent(d.docVersion(), d));
        if (byVersion.isEmpty()) {
            return List.of();
        }
        Map<String, DocumentVersion> versions = versionRepository.findWithDocumentByDocVersionIn(byVersion.keySet())
                .stream().collect(Collectors.toMap(DocumentVersion::getDocVersion, Function.identity()));
        Map<String, Document> owners = documentRepository.findByDocumentKeyIn(byVersion.values().stream()
                        .filter(d -> !versions.containsKey(d.docVersion())).map(PublicDocument::documentKey).toList())
                .stream().collect(Collectors.toMap(Document::getDocumentKey, Function.identity()));
        // 이미 있는 문서의 마지막 버전 번호를 한 번에 읽는다(문서마다 조회하지 않게). 새로 만드는 문서는 0부터다
        Map<Long, Integer> lastVersionNo = new HashMap<>();
        if (!owners.isEmpty()) {
            versionRepository.findLastVersionNos(owners.values().stream().map(Document::getId).toList())
                    .forEach(row -> lastVersionNo.put((Long) row[0], ((Number) row[1]).intValue()));
        }

        List<RegisteredPublicDocument> registered = new ArrayList<>();
        Map<Long, PublicDocument> summarized = new LinkedHashMap<>();
        for (PublicDocument d : byVersion.values()) {
            DocumentVersion version = versions.get(d.docVersion());
            if (version == null) {
                version = create(jobId, d, owners, lastVersionNo);
            } else if (!version.getPublishedDate().equals(d.publishedDate())) {
                // 발행일은 지문에 들어가지 않아 같은 내용 버전에 다른 날이 올 수 있다. 버전은 불변이라 처음 값을 둔다
                log.warn("같은 내용 버전의 발행일이 다름(처음 값 유지): docVersion={}, saved={}, received={}",
                        d.docVersion(), version.getPublishedDate(), d.publishedDate());
            }
            registered.add(new RegisteredPublicDocument(version.getId(), d.validTo()));
            if (d.summary() != null) {
                summarized.put(version.getId(), d);
            }
        }
        saveSummaries(summarized);
        return registered;
    }

    /** 아직 없는 요약 버전만 쌓는다. */
    private void saveSummaries(Map<Long, PublicDocument> summarized) {
        if (summarized.isEmpty()) {
            return;
        }
        Set<String> saved = summaryRepository.findByDocumentVersionIdInOrderById(summarized.keySet()).stream()
                .map(s -> s.getDocumentVersionId() + "|" + s.getSummaryVersion())
                .collect(Collectors.toSet());
        summarized.forEach((versionId, d) -> {
            if (!saved.contains(versionId + "|" + d.summaryVersion())) {
                summaryRepository.save(DocumentSummary.of(versionId, d.summaryVersion(), d.summary()));
            }
        });
    }

    /** 새 내용 버전을 등록한다. 문서가 없으면 먼저 만들고, 버전 번호는 그 문서의 마지막 번호(미리 읽은 값) 다음이다. */
    private DocumentVersion create(Long jobId, PublicDocument d, Map<String, Document> owners,
                                   Map<Long, Integer> lastVersionNo) {
        String source = SOURCES.get(d.documentType());
        if (source == null) {
            throw new IllegalArgumentException("알 수 없는 공용 문서 종류입니다: " + d.documentType());
        }
        Document document = owners.computeIfAbsent(d.documentKey(), key -> documentRepository.save(
                Document.publicOf(d.company(), d.documentType(), truncate(d.title()), key)));
        int versionNo = lastVersionNo.getOrDefault(document.getId(), 0) + 1;
        lastVersionNo.put(document.getId(), versionNo);
        return versionRepository.save(DocumentVersion.publicOf(document, jobId, versionNo, d.publishedDate(), source,
                d.docVersion(), d.sha256()));
    }

    private static String truncate(String title) {
        return title.length() > TITLE_MAX ? title.substring(0, TITLE_MAX) : title;
    }
}
