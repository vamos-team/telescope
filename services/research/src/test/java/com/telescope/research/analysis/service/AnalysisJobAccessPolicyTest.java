package com.telescope.research.analysis.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.analysis.entity.AnalysisRun;
import com.telescope.research.analysis.repository.AnalysisRunRepository;
import com.telescope.research.infra.canvas.CanvasClient;
import org.junit.jupiter.api.Test;

import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

class AnalysisJobAccessPolicyTest {

    AnalysisRunRepository runs = mock(AnalysisRunRepository.class);
    CanvasClient canvas = mock(CanvasClient.class);
    AnalysisJobAccessPolicy policy = new AnalysisJobAccessPolicy(runs, canvas);

    private void runOnCanvas(Long canvasId) {
        AnalysisRun run = mock(AnalysisRun.class);
        when(run.getCanvasId()).thenReturn(canvasId);
        when(runs.findByJobId(3L)).thenReturn(Optional.of(run));
    }

    @Test
    void 분석한_캔버스의_보기_권한으로_확인한다() {
        runOnCanvas(5L);

        policy.requireView(3L, 7L, false);

        verify(canvas).requireView(5L, 7L);
    }

    @Test
    void 관리자도_캔버스_권한이_없으면_K001이다() {
        runOnCanvas(5L);
        doThrow(new BusinessException(ErrorCode.CANVAS_ACCESS_DENIED)).when(canvas).requireView(5L, 7L);

        assertThatThrownBy(() -> policy.requireView(3L, 7L, true))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
    }

    @Test
    void 연결된_분석_실행이_없으면_거절한다() {
        when(runs.findByJobId(3L)).thenReturn(Optional.empty());

        assertThatThrownBy(() -> policy.requireView(3L, 7L, true))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.ACCESS_DENIED);
        verifyNoInteractions(canvas);
    }
}
