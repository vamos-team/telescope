package com.telescope.canvas.canvas.dto;

/**
 * 화면이 보내는 내가 보고 있는 영역(`/app/canvases/{id}/viewport`, #636). 캔버스 좌표의 사각형이다(왼쪽 위 + 크기).
 * 창 크기·확대 비율이 달라도 따라가는 사람이 같은 범위를 맞출 수 있게 화면 픽셀이 아니라 캔버스 좌표로 받는다.
 * {@code lens}는 선택 칸인 돋보기 상태다(#966). 돋보기를 끄거나 예전 화면이면 비어 있다.
 */
public record ViewportRect(Double x, Double y, Double width, Double height, ViewportLens lens) {

    /** 좌표 절댓값 상한. 화면이 실제로 쓰는 범위보다 훨씬 넓게 두고, 그 밖은 잘못된 값으로 본다. */
    static final double MAX_COORD = 10_000_000;
    /** 크기 상한. 가장 작게 축소(20%)한 큰 화면도 수만 단위라 넉넉하다. */
    static final double MAX_SIZE = 1_000_000;

    /** 돋보기 없이 만든다(돋보기 칸이 없는 예전 화면과 같은 모양). */
    public ViewportRect(Double x, Double y, Double width, Double height) {
        this(x, y, width, height, null);
    }

    /**
     * 함께 실린 돋보기 상태(#966). 없거나 모양이 틀리면 null이다. 틀린 돋보기 때문에 영역까지 버리지 않는다
     * (따라가기의 화면 맞추기는 계속되어야 한다).
     */
    public ViewportLens validLens() {
        return lens != null && lens.isValid() ? lens : null;
    }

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
