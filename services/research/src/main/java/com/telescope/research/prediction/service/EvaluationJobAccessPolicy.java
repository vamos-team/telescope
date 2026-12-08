package com.telescope.research.prediction.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.analysis.service.AnalysisService;
import com.telescope.research.infra.canvas.CanvasClient;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobAccessPolicy;
import com.telescope.research.prediction.entity.EvaluationRun;
import com.telescope.research.prediction.repository.EvaluationRunRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

/**
 * 예측 평가 작업의 상태는 바탕 분석을 한 캔버스의 보기 권한 이상인 사람이 본다(#151, #289). 질문 생성 작업
 * ({@link PredictionJobAccessPolicy})과 같은 규칙이다. {@code evaluation_run}에는 캔버스가 없어 바탕 분석에서 찾는다.
 */
@Component
@RequiredArgsConstructor
public class EvaluationJobAccessPolicy implements JobAccessPolicy {

    private final EvaluationRunRepository runRepository;
    private final AnalysisService analysisService;
    private final CanvasClient canvasClient;

    /** 예측 평가 작업을 맡는다. */
    @Override
    public JobType jobType() {
        return JobType.EVALUATION;
    }

    /**
     * 작업에 연결된 평가 실행의 바탕 분석 캔버스로 확인한다. 연결된 실행이 없으면 판단할 수 없어 거절한다. 관리자 예외는 없다.
     *
     * @throws BusinessException 캔버스를 볼 수 없으면 {@code K001}, 캔버스·분석이 없으면 {@code C002},
     *                           평가 실행이 없으면 {@code A004}
     */
    @Override
    public void requireView(Long jobId, Long userId, boolean admin) {
        EvaluationRun run = runRepository.findByJobId(jobId)
                .orElseThrow(() -> new BusinessException(ErrorCode.ACCESS_DENIED));
        canvasClient.requireView(analysisService.canvasIdOf(run.getAnalysisRunId()), userId);
    }
}
