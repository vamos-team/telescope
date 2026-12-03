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

    /**
     * 자료 준비 작업에 연결된 업로드 문서 버전. 작업 하나에 버전 하나다({@code uk_document_version_job}).
     * 공용 문서는 적재 작업 하나에 버전이 여러 개라(#288) 내용 버전이 없는 것만 본다.
     */
    @Query("select v from DocumentVersion v where v.jobId = :jobId and v.docVersion is null")
    Optional<DocumentVersion> findUploadByJobId(@Param("jobId") Long jobId);

    /** 문서의 가장 최근 버전. */
    Optional<DocumentVersion> findFirstByDocumentIdOrderByVersionNoDesc(Long documentId);

    /**
     * 분석 근거로 쓸 수 있는 업로드 문서 버전 후보: 그 캔버스에 올렸고, 기준 시점까지 발행됐고, 자료 준비 결과가 있는 것.
     * 문서별로 최근 버전부터 정렬한다(문서마다 하나를 고르는 일은 서비스가 한다).
     * 공용 문서(공시·IR)는 판별 목록으로 따로 고른다({@link #findPublicForAnalysis}, #288).
     */
    @Query("""
            select v from DocumentVersion v join fetch v.document d
            where v.canvasId = :canvasId
              and v.publishedDate <= :asOfDate
              and exists (select 1 from DocumentPreparationResult r where r.documentVersionId = v.id)
            order by d.id, v.versionNo desc
            """)
    List<DocumentVersion> findPreparedForAnalysis(@Param("canvasId") Long canvasId,
                                                  @Param("asOfDate") LocalDate asOfDate);

    /** 버전들을 문서와 함께 읽는다. */
    @Query("select v from DocumentVersion v join fetch v.document where v.id in :ids")
    List<DocumentVersion> findWithDocumentByIdIn(@Param("ids") Collection<Long> ids);

    /**
     * 판에 들어간 공용 문서 중 그 기준 시점에 유효한 것: {@code 발행일 ≤ 기준 시점 < 종료일}(종료일 없으면 계속 유효, #325).
     * 정정공시로 대체된 이전 판은 종료일이 기준 시점 이하라 빠진다. 문서별로 최근 버전부터 정렬한다.
     */
    @Query("""
            select v from DataVersionDocument m, DocumentVersion v join fetch v.document d
            where m.documentVersionId = v.id
              and m.dataVersionId = :dataVersionId
              and v.publishedDate <= :asOfDate
              and (m.validTo is null or m.validTo > :asOfDate)
            order by d.id, v.versionNo desc
            """)
    List<DocumentVersion> findPublicForAnalysis(@Param("dataVersionId") Long dataVersionId,
                                                @Param("asOfDate") LocalDate asOfDate);

    /** 문서들의 마지막 버전 번호를 한 번에 읽는다. 행은 {@code [문서 번호, 마지막 버전 번호]}다. */
    @Query("select v.document.id, max(v.versionNo) from DocumentVersion v where v.document.id in :documentIds group by v.document.id")
    List<Object[]> findLastVersionNos(@Param("documentIds") Collection<Long> documentIds);

    /** 판에 이 종류의 공용 문서가 하나라도 있는지. */
    @Query("""
            select count(m) > 0 from DataVersionDocument m, DocumentVersion v
            where m.documentVersionId = v.id and m.dataVersionId = :dataVersionId and v.document.documentType in :types
            """)
    boolean existsInDataVersion(@Param("dataVersionId") Long dataVersionId, @Param("types") Collection<String> types);

    /** 내용 버전으로 이미 등록된 공용 문서 버전을 문서와 함께 읽는다. */
    @Query("select v from DocumentVersion v join fetch v.document where v.docVersion in :docVersions")
    List<DocumentVersion> findWithDocumentByDocVersionIn(@Param("docVersions") Collection<String> docVersions);
}
