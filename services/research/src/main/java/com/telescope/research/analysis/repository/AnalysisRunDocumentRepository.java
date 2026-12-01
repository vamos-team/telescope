package com.telescope.research.analysis.repository;

import com.telescope.research.analysis.entity.AnalysisRunDocument;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;

public interface AnalysisRunDocumentRepository extends JpaRepository<AnalysisRunDocument, Long> {

    List<AnalysisRunDocument> findByAnalysisRunId(Long analysisRunId);
}
