package com.telescope.canvas.canvas.dto;

import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;

/** 화면이 보낸 보고 있는 영역 확인(#636). 틀린 값은 컨트롤러가 조용히 버린다. */
class ViewportRectTest {

    @Test
    void 네_값이_유한하고_크기가_0보다_크면_받는다() {
        assertThat(new ViewportRect(-120.5, 40.0, 1600.0, 900.0).isValid()).isTrue();
        assertThat(new ViewportRect(0.0, 0.0, 0.001, 0.001).isValid()).isTrue();
    }

    @Test
    void 값이_없거나_유한하지_않거나_크기가_0_이하이거나_상한을_넘으면_버린다() {
        assertThat(new ViewportRect(null, 0.0, 100.0, 100.0).isValid()).isFalse();
        assertThat(new ViewportRect(0.0, Double.NaN, 100.0, 100.0).isValid()).isFalse();
        assertThat(new ViewportRect(0.0, 0.0, Double.POSITIVE_INFINITY, 100.0).isValid()).isFalse();
        assertThat(new ViewportRect(0.0, 0.0, 0.0, 100.0).isValid()).isFalse();
        assertThat(new ViewportRect(0.0, 0.0, 100.0, -1.0).isValid()).isFalse();
        assertThat(new ViewportRect(ViewportRect.MAX_COORD + 1, 0.0, 100.0, 100.0).isValid()).isFalse();
        assertThat(new ViewportRect(0.0, 0.0, ViewportRect.MAX_SIZE + 1, 100.0).isValid()).isFalse();
    }
}
