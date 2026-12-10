package com.telescope.research.report.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.infra.canvas.CanvasClient;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobAccessPolicy;
import com.telescope.research.report.entity.Report;
import com.telescope.research.report.entity.ReportRun;
import com.telescope.research.report.repository.ReportRepository;
import com.telescope.research.report.repository.ReportRunRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

/**
 * 보고서 작업의 상태는 그 보고서를 만든 캔버스의 보기 권한 이상인 사람이 본다(#830). 결과 조회({@code GET /reports/{id}})와
 * 같은 규칙이다.
 */
@Component
@RequiredArgsConstructor
public class ReportJobAccessPolicy implements JobAccessPolicy {

    private final ReportRunRepository runRepository;
    private final ReportRepository reportRepository;
    private final CanvasClient canvasClient;

    /** 보고서 작업을 맡는다. */
    @Override
    public JobType jobType() {
        return JobType.REPORT;
    }

    /**
     * 작업에 연결된 실행 → 보고서의 캔버스로 확인한다. 연결된 실행이 없으면 판단할 수 없어 거절한다. 관리자 예외는 없다.
     *
     * @throws BusinessException 캔버스를 볼 수 없으면 {@code K001}, 캔버스가 없으면 {@code C002}, 실행이 없으면 {@code A004}
     */
    @Override
    public void requireView(Long jobId, Long userId, boolean admin) {
        ReportRun run = runRepository.findByJobId(jobId)
                .orElseThrow(() -> new BusinessException(ErrorCode.ACCESS_DENIED));
        Report report = reportRepository.findById(run.getReportId())
                .orElseThrow(() -> new BusinessException(ErrorCode.ACCESS_DENIED));
        canvasClient.requireView(report.getCanvasId(), userId);
    }
}
