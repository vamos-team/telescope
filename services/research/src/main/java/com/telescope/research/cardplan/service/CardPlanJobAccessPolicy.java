package com.telescope.research.cardplan.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.cardplan.entity.CardPlanRun;
import com.telescope.research.cardplan.repository.CardPlanRunRepository;
import com.telescope.research.infra.canvas.CanvasClient;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobAccessPolicy;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

/** 카드 구성 작업의 조회 권한(#527): 그 실행의 캔버스를 볼 수 있으면 된다(job.md 4.3). */
@Component
@RequiredArgsConstructor
public class CardPlanJobAccessPolicy implements JobAccessPolicy {

    private final CardPlanRunRepository runRepository;
    private final CanvasClient canvasClient;

    /** 카드 구성 작업을 맡는다. */
    @Override
    public JobType jobType() {
        return JobType.CARD_PLAN;
    }

    /**
     * 작업에 연결된 실행의 캔버스로 확인한다. 연결된 실행이 없으면 판단할 수 없어 거절한다. 관리자 예외는 없다.
     *
     * @throws BusinessException 캔버스를 볼 수 없으면 {@code K001}, 캔버스가 없으면 {@code C002}, 실행이 없으면 {@code A004}
     */
    @Override
    public void requireView(Long jobId, Long userId, boolean admin) {
        CardPlanRun run = runRepository.findByJobId(jobId)
                .orElseThrow(() -> new BusinessException(ErrorCode.ACCESS_DENIED));
        canvasClient.requireView(run.getCanvasId(), userId);
    }
}
