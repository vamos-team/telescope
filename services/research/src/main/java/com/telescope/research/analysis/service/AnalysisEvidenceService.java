package com.telescope.research.analysis.service;

import com.telescope.research.analysis.entity.AnalysisRun;
import com.telescope.research.analysis.entity.AnalysisRunDocument;
import com.telescope.research.analysis.repository.AnalysisRunDocumentRepository;
import com.telescope.research.analysis.repository.AnalysisRunRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

/**
 * 분석 실행의 근거 범위(시작할 때 저장한 캔버스 상태와 허용 문서)를 돌려준다. 질문 생성 결과의 근거 확인(#219)에 쓴다.
 *
 * <p>{@link AnalysisService}와 따로 두는 이유: 결과 저장 처리기는 {@code JobService}가 모아 쓰는데,
 * {@link AnalysisService}가 {@code JobService}를 쓰므로 처리기가 {@link AnalysisService}에 기대면 빈이 서로를 기다린다.
 * 이 서비스는 저장소만 읽어 그 고리를 만들지 않는다. DB만 읽으므로 처리기의 트랜잭션 안에서 불러도 된다.
 */
@Service
@RequiredArgsConstructor
public class AnalysisEvidenceService {

    private final AnalysisRunRepository runRepository;
    private final AnalysisRunDocumentRepository runDocumentRepository;

    /**
     * @throws IllegalStateException 분석 실행이 없을 때(처리기는 다시 시도한다)
     */
    public EvidenceScope evidenceScope(Long analysisId) {
        AnalysisRun run = runRepository.findById(analysisId)
                .orElseThrow(() -> new IllegalStateException("분석 실행이 없습니다: analysisRunId=" + analysisId));
        return EvidenceScope.of(AnalysisJson.read(run.getCanvasSnapshot()).path("cards"),
                runDocumentRepository.findByAnalysisRunId(run.getId()).stream()
                        .map(AnalysisRunDocument::getDocumentVersionId).toList());
    }
}
