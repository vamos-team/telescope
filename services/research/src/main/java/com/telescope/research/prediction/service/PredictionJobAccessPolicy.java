package com.telescope.research.prediction.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.analysis.service.AnalysisService;
import com.telescope.research.infra.canvas.CanvasClient;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobAccessPolicy;
import com.telescope.research.prediction.entity.PredictionRun;
import com.telescope.research.prediction.repository.PredictionRunRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

/**
 * 질문 생성 작업의 상태는 바탕 분석을 한 캔버스의 보기 권한 이상인 사람이 본다(#151, #219). 분석 결과 조회
 * ({@code GET /analyses/{id}})와 같은 규칙이다. {@code prediction_run}에는 캔버스가 없어 바탕 분석에서 찾는다.
 */
@Component
@RequiredArgsConstructor
public class PredictionJobAccessPolicy implements JobAccessPolicy {

    private final PredictionRunRepository runRepository;
    private final AnalysisService analysisService;
    private final CanvasClient canvasClient;

    /** 질문 생성 작업을 맡는다. */
    @Override
    public JobType jobType() {
        return JobType.PREDICTION;
    }

    /**
     * 작업에 연결된 질문 생성 실행의 바탕 분석 캔버스로 확인한다. 연결된 실행이 없으면 판단할 수 없어 거절한다.
     * 관리자 예외는 없다(캔버스 권한 규칙에 관리자 예외가 없다).
     *
     * @throws BusinessException 캔버스를 볼 수 없으면 {@code K001}, 캔버스·분석이 없으면 {@code C002},
     *                           질문 생성 실행이 없으면 {@code A004}
     */
    @Override
    public void requireView(Long jobId, Long userId, boolean admin) {
        PredictionRun run = runRepository.findByJobId(jobId)
                .orElseThrow(() -> new BusinessException(ErrorCode.ACCESS_DENIED));
        canvasClient.requireView(analysisService.canvasIdOf(run.getAnalysisRunId()), userId);
    }
}
