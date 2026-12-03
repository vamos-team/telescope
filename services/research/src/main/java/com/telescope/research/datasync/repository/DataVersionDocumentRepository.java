package com.telescope.research.datasync.repository;

import com.telescope.research.datasync.entity.DataVersionDocument;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;

/** 판별 공용 문서 목록 저장소. */
public interface DataVersionDocumentRepository extends JpaRepository<DataVersionDocument, Long> {

    /** 판에 들어간 공용 문서 목록. */
    List<DataVersionDocument> findByDataVersionId(Long dataVersionId);
}
