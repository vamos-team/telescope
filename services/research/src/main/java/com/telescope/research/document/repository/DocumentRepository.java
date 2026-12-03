package com.telescope.research.document.repository;

import com.telescope.research.document.entity.Document;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.Collection;
import java.util.List;

/** 문서 저장소. */
public interface DocumentRepository extends JpaRepository<Document, Long> {

    /** 문서 키로 이미 등록된 공용 문서. */
    List<Document> findByDocumentKeyIn(Collection<String> documentKeys);
}
