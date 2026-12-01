package com.telescope.research.document.repository;

import com.telescope.research.document.entity.DocumentVersion;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.time.LocalDate;
import java.util.Collection;
import java.util.List;
import java.util.Optional;

/** 문서 버전 저장소. */
public interface DocumentVersionRepository extends JpaRepository<DocumentVersion, Long> {

    /** 자료 준비 작업에 연결된 문서 버전. 작업 하나에 버전 하나다({@code uk_document_version_job}). */
    Optional<DocumentVersion> findByJobId(Long jobId);

    /** 문서의 가장 최근 버전. */
    Optional<DocumentVersion> findFirstByDocumentIdOrderByVersionNoDesc(Long documentId);

    /**
     * 분석 근거로 쓸 수 있는 버전 후보: 그 캔버스에 올렸거나 공용이고, 기준 시점까지 발행됐고, 자료 준비 결과가 있는 것.
     * 문서별로 최근 버전부터 정렬한다(문서마다 하나를 고르는 일은 서비스가 한다).
     */
    @Query("""
            select v from DocumentVersion v join fetch v.document d
            where (v.canvasId = :canvasId or v.canvasId is null)
              and v.publishedDate <= :asOfDate
              and exists (select 1 from DocumentPreparationResult r where r.documentVersionId = v.id)
            order by d.id, v.versionNo desc
            """)
    List<DocumentVersion> findPreparedForAnalysis(@Param("canvasId") Long canvasId,
                                                  @Param("asOfDate") LocalDate asOfDate);

    /** 버전들을 문서와 함께 읽는다. */
    @Query("select v from DocumentVersion v join fetch v.document where v.id in :ids")
    List<DocumentVersion> findWithDocumentByIdIn(@Param("ids") Collection<Long> ids);
}
