package com.telescope.research.analysis.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.analysis.entity.AnalysisRun;
import com.telescope.research.analysis.repository.AnalysisRunRepository;
import com.telescope.research.infra.canvas.CanvasClient;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobAccessPolicy;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

/**
 * 분석 작업의 상태는 그 분석을 한 캔버스의 보기 권한 이상인 사람이 본다(#151). 분석 결과 조회
 * ({@code GET /analyses/{id}})와 같은 규칙이다.
 */
@Component
@RequiredArgsConstructor
public class AnalysisJobAccessPolicy implements JobAccessPolicy {

    private final AnalysisRunRepository runRepository;
    private final CanvasClient canvasClient;

    /** 분석 작업을 맡는다. */
    @Override
    public JobType jobType() {
        return JobType.ANALYSIS;
    }

    /**
     * 작업에 연결된 분석 실행의 캔버스로 확인한다. 연결된 분석 실행이 없으면 판단할 수 없어 거절한다.
     * 관리자 예외는 없다(캔버스 권한 규칙에 관리자 예외가 없다).
     *
     * @throws BusinessException 캔버스를 볼 수 없으면 {@code K001}, 캔버스가 없으면 {@code C002}, 분석 실행이 없으면 {@code A004}
     */
    @Override
    public void requireView(Long jobId, Long userId, boolean admin) {
        AnalysisRun run = runRepository.findByJobId(jobId)
                .orElseThrow(() -> new BusinessException(ErrorCode.ACCESS_DENIED));
        canvasClient.requireView(run.getCanvasId(), userId);
    }
}
