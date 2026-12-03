package com.telescope.research.document.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.document.entity.DocumentVersion;
import com.telescope.research.document.repository.DocumentVersionRepository;
import com.telescope.research.infra.canvas.CanvasClient;
import org.junit.jupiter.api.Test;

import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

class DocumentJobAccessPolicyTest {

    DocumentVersionRepository versions = mock(DocumentVersionRepository.class);
    CanvasClient canvas = mock(CanvasClient.class);
    DocumentJobAccessPolicy policy = new DocumentJobAccessPolicy(versions, canvas);

    private void versionOnCanvas(Long canvasId) {
        DocumentVersion version = mock(DocumentVersion.class);
        when(version.getCanvasId()).thenReturn(canvasId);
        when(versions.findUploadByJobId(3L)).thenReturn(Optional.of(version));
    }

    @Test
    void 캔버스에_올린_문서는_그_캔버스의_보기_권한으로_확인한다() {
        versionOnCanvas(5L);

        policy.requireView(3L, 7L, false);

        verify(canvas).requireView(5L, 7L);
    }

    @Test
    void 캔버스를_볼_수_없으면_K001을_그대로_낸다() {
        versionOnCanvas(5L);
        doThrow(new BusinessException(ErrorCode.CANVAS_ACCESS_DENIED)).when(canvas).requireView(5L, 7L);

        assertThatThrownBy(() -> policy.requireView(3L, 7L, false))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
    }

    @Test
    void 관리자도_캔버스_권한이_없으면_볼_수_없다() {
        versionOnCanvas(5L);
        doThrow(new BusinessException(ErrorCode.CANVAS_ACCESS_DENIED)).when(canvas).requireView(5L, 7L);

        assertThatThrownBy(() -> policy.requireView(3L, 7L, true))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
    }

    @Test
    void 공용_문서는_로그인한_사람_모두_본다() {
        versionOnCanvas(null);

        policy.requireView(3L, 7L, false);

        verifyNoInteractions(canvas);
    }

    @Test
    void 연결된_문서_버전이_없으면_거절한다() {
        when(versions.findUploadByJobId(3L)).thenReturn(Optional.empty());

        assertThatThrownBy(() -> policy.requireView(3L, 7L, true))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.ACCESS_DENIED);
    }
}
