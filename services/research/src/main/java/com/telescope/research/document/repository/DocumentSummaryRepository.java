package com.telescope.research.document.repository;

import com.telescope.research.document.entity.DocumentSummary;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.Collection;
import java.util.List;
import java.util.Optional;

/** 문서 요약 저장소. */
public interface DocumentSummaryRepository extends JpaRepository<DocumentSummary, Long> {

    /** 문서 버전의 가장 최근 요약. */
    Optional<DocumentSummary> findFirstByDocumentVersionIdOrderByIdDesc(Long documentVersionId);

    /** 문서 버전들의 요약. 오래된 것부터다. */
    List<DocumentSummary> findByDocumentVersionIdInOrderById(Collection<Long> documentVersionIds);
}
