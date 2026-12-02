package com.telescope.canvas.canvas.service;

import com.telescope.canvas.canvas.entity.Canvas;
import com.telescope.canvas.canvas.entity.CanvasRole;
import com.telescope.canvas.canvas.entity.CanvasShare;
import com.telescope.canvas.canvas.repository.CanvasRepository;
import com.telescope.canvas.canvas.repository.CanvasShareRepository;
import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.Optional;
import java.util.Set;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/** 구독 권한 재확인(#294, canvas.md 11.1 M7)이 권한을 잃은 사람을 고르는지. */
class CanvasAccessLostAccessTest {

    CanvasRepository canvases = mock(CanvasRepository.class);
    CanvasShareRepository shares = mock(CanvasShareRepository.class);
    CanvasAccessService service = new CanvasAccessService(canvases, shares);

    @Test
    void 소유자와_공유받은_사람을_빼고_나머지를_돌려준다() {
        when(canvases.findById(10L)).thenReturn(Optional.of(Canvas.create("c", "2026년 1분기", 1L)));
        when(shares.findByCanvasIdOrderByIdAsc(10L)).thenReturn(List.of(CanvasShare.of(10L, 2L, CanvasRole.VIEW)));

        CanvasAccessService.AccessLoss loss = service.lostAccess(10L, Set.of(1L, 2L, 3L));

        assertThat(loss.userIds()).containsExactly(3L);
        assertThat(loss.deleted()).isFalse();
    }

    @Test
    void 캔버스가_없거나_삭제됐으면_모두_잃는다() {
        when(canvases.findById(10L)).thenReturn(Optional.empty());

        CanvasAccessService.AccessLoss loss = service.lostAccess(10L, Set.of(1L, 2L));

        assertThat(loss.userIds()).containsExactlyInAnyOrder(1L, 2L);
        assertThat(loss.deleted()).isTrue();
    }
}
