package com.telescope.canvas.canvas.dto;

/**
 * 화면이 보내는 내가 보고 있는 영역(`/app/canvases/{id}/viewport`, #636). 캔버스 좌표의 사각형이다(왼쪽 위 + 크기).
 * 창 크기·확대 비율이 달라도 따라가는 사람이 같은 범위를 맞출 수 있게 화면 픽셀이 아니라 캔버스 좌표로 받는다.
 */
public record ViewportRect(Double x, Double y, Double width, Double height) {

    /** 좌표 절댓값 상한. 화면이 실제로 쓰는 범위보다 훨씬 넓게 두고, 그 밖은 잘못된 값으로 본다. */
    static final double MAX_COORD = 10_000_000;
    /** 크기 상한. 가장 작게 축소(20%)한 큰 화면도 수만 단위라 넉넉하다. */
    static final double MAX_SIZE = 1_000_000;

    /** 네 값이 모두 유한한 숫자이고, 크기는 0보다 크며, 상한 안인지. 아니면 버린다. */
    public boolean isValid() {
        return coord(x) && coord(y) && size(width) && size(height);
    }

    private static boolean coord(Double v) {
        return v != null && Double.isFinite(v) && Math.abs(v) <= MAX_COORD;
    }

    private static boolean size(Double v) {
        return v != null && Double.isFinite(v) && v > 0 && v <= MAX_SIZE;
    }
}
