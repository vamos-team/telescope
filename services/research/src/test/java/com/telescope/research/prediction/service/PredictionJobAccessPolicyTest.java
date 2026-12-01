package com.telescope.research.prediction.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.analysis.service.AnalysisService;
import com.telescope.research.infra.canvas.CanvasClient;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.prediction.entity.PredictionRun;
import com.telescope.research.prediction.repository.PredictionRunRepository;
import org.junit.jupiter.api.Test;

import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

class PredictionJobAccessPolicyTest {

    PredictionRunRepository runs = mock(PredictionRunRepository.class);
    AnalysisService analyses = mock(AnalysisService.class);
    CanvasClient canvas = mock(CanvasClient.class);
    PredictionJobAccessPolicy policy = new PredictionJobAccessPolicy(runs, analyses, canvas);

    private void runOfAnalysisOnCanvas(Long analysisId, Long canvasId) {
        PredictionRun run = mock(PredictionRun.class);
        when(run.getAnalysisRunId()).thenReturn(analysisId);
        when(runs.findByJobId(3L)).thenReturn(Optional.of(run));
        when(analyses.canvasIdOf(analysisId)).thenReturn(canvasId);
    }

    @Test
    void 질문_생성_작업을_맡는다() {
        assertThat(policy.jobType()).isEqualTo(JobType.PREDICTION);
    }

    @Test
    void 바탕_분석의_캔버스_보기_권한으로_확인한다() {
        runOfAnalysisOnCanvas(9L, 5L);

        policy.requireView(3L, 7L, false);

        verify(canvas).requireView(5L, 7L);
    }

    @Test
    void 관리자도_캔버스_권한이_없으면_K001이다() {
        runOfAnalysisOnCanvas(9L, 5L);
        doThrow(new BusinessException(ErrorCode.CANVAS_ACCESS_DENIED)).when(canvas).requireView(5L, 7L);

        assertThatThrownBy(() -> policy.requireView(3L, 7L, true))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
    }

    @Test
    void 연결된_질문_생성_실행이_없으면_A004이고_캔버스를_부르지_않는다() {
        when(runs.findByJobId(3L)).thenReturn(Optional.empty());

        assertThatThrownBy(() -> policy.requireView(3L, 7L, true))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.ACCESS_DENIED);
        verifyNoInteractions(canvas);
    }
}
