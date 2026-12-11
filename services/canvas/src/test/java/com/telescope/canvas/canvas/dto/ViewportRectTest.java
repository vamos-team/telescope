package com.telescope.canvas.canvas.dto;

import org.junit.jupiter.api.Test;
import tools.jackson.databind.json.JsonMapper;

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

    @Test
    void 돋보기_상태는_카드_ID가_UUID일_때만_싣고_틀리면_그_칸만_버린다() {
        // #966: 영역은 그대로 쓰고 돋보기만 버린다
        ViewportLens ok = new ViewportLens("6f1d2c3b-4a5e-4f60-8b7c-9d0e1f2a3b4c");
        assertThat(new ViewportRect(0.0, 0.0, 100.0, 100.0, ok).validLens()).isEqualTo(ok);
        assertThat(new ViewportRect(0.0, 0.0, 100.0, 100.0, null).validLens()).isNull();          // 돋보기 끔·예전 화면
        for (String bad : new String[]{null, "", "n1", "6f1d2c3b-4a5e-4f60-8b7c-9d0e1f2a3b4", "x".repeat(36),
                "000000000-000-0000-0000-000000000000"}) {  // 마지막: 36자지만 그룹 길이가 틀림
            ViewportRect rect = new ViewportRect(0.0, 0.0, 100.0, 100.0, new ViewportLens(bad));
            assertThat(rect.validLens()).isNull();
            assertThat(rect.isValid()).isTrue();
        }
        // 대문자 UUID는 표준 모양으로 받는다
        assertThat(new ViewportLens("6F1D2C3B-4A5E-4F60-8B7C-9D0E1F2A3B4C").isValid()).isTrue();
    }

    @Test
    void 객체가_아니거나_카드_ID가_글자가_아닌_돋보기도_영역_변환을_막지_않는다() {
        // #966: 모양이 틀린 lens는 빈 카드 ID로 읽혀 validLens()에서 버려진다
        JsonMapper mapper = JsonMapper.builder().build();
        for (String lens : new String[]{"\"bad\"", "1", "[]", "{}", "{\"cardId\":{}}", "{\"cardId\":1}"}) {
            ViewportRect rect = mapper.readValue("{\"x\":1,\"y\":2,\"width\":3,\"height\":4,\"lens\":" + lens + "}",
                    ViewportRect.class);
            assertThat(rect.isValid()).isTrue();
            assertThat(rect.validLens()).isNull();
        }
        ViewportRect ok = mapper.readValue("{\"x\":1,\"y\":2,\"width\":3,\"height\":4,"
                + "\"lens\":{\"cardId\":\"6f1d2c3b-4a5e-4f60-8b7c-9d0e1f2a3b4c\"}}", ViewportRect.class);
        assertThat(ok.validLens()).isEqualTo(new ViewportLens("6f1d2c3b-4a5e-4f60-8b7c-9d0e1f2a3b4c"));
        assertThat(mapper.readValue("{\"x\":1,\"y\":2,\"width\":3,\"height\":4,\"lens\":null}", ViewportRect.class).lens())
                .isNull();
        // 보낼 때는 그대로 { cardId } 모양이다
        assertThat(mapper.writeValueAsString(new ViewportLens("6f1d2c3b-4a5e-4f60-8b7c-9d0e1f2a3b4c")))
                .isEqualTo("{\"cardId\":\"6f1d2c3b-4a5e-4f60-8b7c-9d0e1f2a3b4c\"}");
    }
}
